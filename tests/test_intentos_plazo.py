"""F84: intentos y plazo de lectura del worker. Solo datos ficticios."""

import ctypes
import subprocess
import sys
from contextlib import contextmanager, suppress
from datetime import timedelta
from io import StringIO
from pathlib import Path
from threading import Event
from time import monotonic

import pytest
from django.core.management import call_command
from django.db import OperationalError, connection
from django.db.models.functions import Now
from django.utils import timezone

from adaptadores import extraccion
from expedientes import latido, services
from expedientes.bloqueos import exclusivo
from expedientes.management.commands import procesar_documentos
from tests.test_procesamiento_concurrente import otra_conexion

pytestmark = pytest.mark.django_db(transaction=True)

RAIZ = Path(__file__).resolve().parents[1]
MENSAJE = "No se pudo procesar el archivo."
LECTURA = {"texto": "texto ficticio", "calidad": {}}


class WorkerMuerto(BaseException):
    """La muerte del proceso: ningún `except Exception` del worker la captura."""


@pytest.fixture
def roles(db):
    from django.contrib.auth.models import Group

    Group.objects.get_or_create(name="Usuario")


@pytest.fixture
def documento(roles, usuario_ficticio, tmp_path):
    from expedientes.models import Documento, Expediente

    temporal = tmp_path / "f84.tmp"
    temporal.write_bytes(b"contenido ficticio")
    return Documento.objects.create(
        expediente=Expediente.objects.create(
            codigo="FICTICIO-F84", creado_por=usuario_ficticio
        ),
        rol="CLIENTE",
        nombre_original="recaudo-ficticio.txt",
        hash_archivo="e" * 64,
        tamano_bytes=18,
        ruta_temporal=str(temporal),
        subido_por=usuario_ficticio,
    )


def _actualizar(documento, **campos):
    type(documento).objects.filter(pk=documento.pk).update(**campos)


def _vida_del_worker(documento, monkeypatch, muertes):
    """Lee el documento hasta que sale de la cola; las primeras `muertes`
    lecturas matan al worker. Devuelve cuántas veces se leyó."""
    lecturas = []

    def leer(_ruta):
        lecturas.append(1)
        if len(lecturas) <= muertes:
            raise WorkerMuerto
        return LECTURA

    monkeypatch.setattr(extraccion, "leer_con_calidad", leer)
    while (tomado := services.tomar_pendiente()) and len(lecturas) < 10:
        with suppress(WorkerMuerto):
            services.procesar_documento(tomado)
        # Pasa el tiempo de recuperación y otro worker revisa los abandonados.
        _actualizar(documento, procesando_el=Now() - timedelta(minutes=16))
        services.recuperar_documentos_vencidos()
    documento.refresh_from_db()
    return len(lecturas)


# --- intentos (US1) ---


def test_una_lectura_que_siempre_tumba_al_worker_termina_en_error(
    documento, monkeypatch, caplog
):
    temporal = Path(documento.ruta_temporal)

    assert _vida_del_worker(documento, monkeypatch, muertes=99) == 3

    assert (documento.estado, documento.error) == ("ERROR", MENSAJE)
    assert documento.procesando_el is None
    assert documento.procesado_el is not None
    assert documento.ruta_temporal == ""
    assert not temporal.exists()
    assert f"id={documento.pk}" in caplog.text
    assert "recaudo-ficticio" not in caplog.text


def test_un_documento_interrumpido_dos_veces_se_lee_a_la_tercera(
    documento, monkeypatch
):
    assert _vida_del_worker(documento, monkeypatch, muertes=2) == 3
    assert documento.estado == "LISTO"


def test_reutilizar_un_texto_ya_leido_no_cuenta_como_intento(documento):
    from expedientes.models import TextoExtraido

    TextoExtraido.objects.create(
        hash_archivo=documento.hash_archivo,
        version_extractor=extraccion.version_extractor(),
        texto="texto ficticio",
        ultimo_uso_el=timezone.now(),
    )

    services.procesar_documento(documento.pk)

    documento.refresh_from_db()
    assert (documento.estado, documento.intentos) == ("LISTO", 0)


def test_esperar_a_otro_worker_no_cuenta_como_intento(documento):
    """Dos kardex con el mismo archivo: el segundo se toma una y otra vez
    mientras el primero se lee."""
    entrada = f"{documento.hash_archivo}:{extraccion.version_extractor()}"
    with exclusivo("texto", entrada):
        assert otra_conexion(lambda: services.procesar_documento(documento.pk)) is None

    documento.refresh_from_db()
    assert (documento.estado, documento.intentos) == ("PENDIENTE", 0)


def test_releer_un_documento_empieza_la_cuenta_de_nuevo(documento, settings, tmp_path):
    settings.EXPEDIENTES_TEMP_DIR = tmp_path / "temporales"
    original = tmp_path / "original-ficticio.txt"
    original.write_bytes(b"contenido ficticio")
    _actualizar(documento, estado="LISTO", intentos=3)

    assert services.reencolar(documento, original) == 1

    documento.refresh_from_db()
    assert (documento.estado, documento.intentos) == ("PENDIENTE", 0)


def test_no_da_por_perdido_un_documento_que_otro_worker_acaba_de_tomar(
    documento, monkeypatch
):
    _actualizar(
        documento,
        estado="PROCESANDO",
        intentos=3,
        procesando_el=Now() - timedelta(minutes=16),
    )

    @contextmanager
    def otro_se_adelanta(*_identidad):
        _actualizar(documento, procesando_el=Now())
        yield True

    monkeypatch.setattr(services, "exclusivo", otro_se_adelanta)

    assert services.recuperar_documentos_vencidos() == 0

    documento.refresh_from_db()
    assert documento.estado == "PROCESANDO"
    assert Path(documento.ruta_temporal).exists()


# --- plazo (US2) ---

# El hilo que vigila acaba con SystemExit: es el fin del proceso, simulado.
fin_simulado = pytest.mark.filterwarnings(
    "ignore::pytest.PytestUnhandledThreadExceptionWarning"
)


@pytest.fixture
def lectura_colgada(monkeypatch, settings):
    """La lectura no vuelve hasta que el worker termina. Devuelve si quedaba
    latido en ese momento, que es lo que mira el respaldo."""
    from expedientes.models import LatidoWorker

    terminado, quedaba_latido = Event(), []

    def leer(_ruta):
        assert terminado.wait(10), "el plazo no terminó el worker"
        raise WorkerMuerto

    def terminar():
        quedaba_latido.append(LatidoWorker.objects.exists())
        connection.close()
        terminado.set()
        sys.exit()  # el proceso acaba aquí: nada de lo que sigue se ejecuta

    monkeypatch.setattr(extraccion, "leer_con_calidad", leer)
    monkeypatch.setattr(extraccion, "terminar", terminar, raising=False)
    # Un latido y ninguno más: el hilo real podría repetirlo tras borrarlo.
    monkeypatch.setattr(
        latido, "latir_en_segundo_plano", lambda: latido.latir() or (lambda: None)
    )
    monkeypatch.setattr(latido, "INTERVALO", 0.01)
    settings.EXPEDIENTES_PLAZO_LECTURA = 0.05
    return quedaba_latido


@fin_simulado
@pytest.mark.parametrize(
    ("rol", "queda_latido"), [("principal", False), ("respaldo", True), ("", True)]
)
def test_al_vencer_el_plazo_el_documento_queda_en_error_y_el_worker_termina(
    documento, lectura_colgada, monkeypatch, caplog, rol, queda_latido
):
    from expedientes.models import LatidoWorker

    LatidoWorker.objects.create(
        rol="principal",
        equipo="PC-FICTICIA",
        actualizado_el=Now() - timedelta(minutes=5),
    )
    monkeypatch.setenv("WORKER_ROL", rol)

    with pytest.raises(WorkerMuerto):
        call_command("procesar_documentos", stdout=StringIO())

    documento.refresh_from_db()
    assert (documento.estado, documento.error) == ("ERROR", MENSAJE)
    assert documento.ruta_temporal == ""
    assert lectura_colgada == [queda_latido]
    assert f"id={documento.pk}" in caplog.text
    assert "recaudo-ficticio" not in caplog.text


@fin_simulado
def test_al_vencer_el_plazo_termina_aunque_la_base_no_responda(
    documento, lectura_colgada, monkeypatch
):
    def sin_base(_documentos):
        raise OperationalError("conexión cortada (ficticio)")

    monkeypatch.setattr(procesar_documentos, "dejar_en_error", sin_base)

    with pytest.raises(WorkerMuerto):
        call_command("procesar_documentos", stdout=StringIO())

    # Queda para `recuperar_documentos_vencidos`, con un intento contado.
    documento.refresh_from_db()
    assert (documento.estado, documento.intentos) == ("PROCESANDO", 1)


@pytest.mark.parametrize("corte", [False, True])
def test_el_plazo_deja_de_correr_al_terminar_la_lectura(
    documento, monkeypatch, settings, corte
):
    terminado = Event()

    def procesar(tomado):
        if corte:
            raise OperationalError("conexión cortada (ficticio)")
        return tomado

    monkeypatch.setattr(extraccion, "terminar", terminado.set, raising=False)
    monkeypatch.setattr(procesar_documentos, "procesar_documento", procesar)
    monkeypatch.setattr(latido, "INTERVALO", 0.01)
    settings.EXPEDIENTES_PLAZO_LECTURA = 0.1

    with suppress(OperationalError):
        call_command("procesar_documentos", stdout=StringIO())

    assert not terminado.wait(0.5)


def _llamada_nativa(milisegundos):
    """`PyDLL` no suelta el intérprete durante la llamada, igual que PyMuPDF:
    ningún hilo de Python puede avanzar."""
    if sys.platform == "win32":
        ctypes.PyDLL("kernel32").Sleep(milisegundos)
    else:
        ctypes.PyDLL(None).usleep(milisegundos * 1000)


@pytest.fixture
def vencido(monkeypatch):
    """Se activa al vencer el plazo, sin tocar la base ni terminar el proceso."""
    aviso = Event()
    monkeypatch.setattr(procesar_documentos, "dejar_en_error", lambda _: aviso.set())
    monkeypatch.setattr(extraccion, "terminar", lambda: None)
    monkeypatch.setattr(procesar_documentos.Command, "rol", "", raising=False)
    monkeypatch.setattr(latido, "INTERVALO", 0.01)
    return aviso


def test_el_plazo_incluye_lo_que_duran_las_llamadas_nativas(vencido, settings):
    """Muchas páginas pesadas: cada llamada alarga la espera del hilo que vigila."""
    settings.EXPEDIENTES_PLAZO_LECTURA = 0.2
    paginas = 0

    with procesar_documentos.Command().plazo(1):
        while not vencido.is_set() and paginas < 20:
            _llamada_nativa(100)
            paginas += 1

    # En 0,2 s caben 2 páginas de 0,1 s. Contando esperas de 0,01 s serían 20.
    assert paginas < 10


def test_suspender_el_equipo_no_agota_el_plazo(vencido, monkeypatch):
    suspendido = Event()

    def reloj():
        """A mitad de la lectura avanza diez horas de golpe."""
        return monotonic() + (36_000 if suspendido.is_set() else 0)

    monkeypatch.setattr(procesar_documentos, "monotonic", reloj)

    with procesar_documentos.Command().plazo(1):
        assert not vencido.wait(0.1)
        suspendido.set()
        assert not vencido.wait(0.3)


def test_el_plazo_sigue_aunque_no_se_pueda_renovar_el_temporizador(
    vencido, monkeypatch, settings
):
    """Sin memoria para otro hilo, `faulthandler` lanza `RuntimeError`."""

    def sin_memoria(*_args, **_opciones):
        raise RuntimeError("unable to start watchdog thread")

    monkeypatch.setattr(
        procesar_documentos.faulthandler, "dump_traceback_later", sin_memoria
    )
    settings.EXPEDIENTES_PLAZO_LECTURA = 0.05

    with procesar_documentos.Command().plazo(1):
        assert vencido.wait(5)


def test_una_llamada_nativa_que_detiene_todo_el_proceso_lo_termina():
    """`PyDLL` no suelta el intérprete durante la llamada, igual que PyMuPDF:
    ningún hilo de Python puede avanzar. Antes, ni una lectura más larga que el
    límite que sí avanza ni el rato sin lecturas que la sigue terminan nada."""
    guion = """
import ctypes, sys, time
import django
django.setup()
from expedientes import latido
from expedientes.management.commands import procesar_documentos
latido.INTERVALO = 0.1
procesar_documentos.SIN_AVANCE = 2
worker = procesar_documentos.Command()
with worker.plazo(1):
    time.sleep(3)
time.sleep(3)
print("sigue vivo", flush=True)
with worker.plazo(1):
    if sys.platform == "win32":
        ctypes.PyDLL("kernel32").Sleep(60_000)
    else:
        ctypes.PyDLL(None).sleep(60)
"""
    resultado = subprocess.run(  # noqa: S603 intérprete propio y guion fijo, sin shell
        [sys.executable, "-c", guion],
        cwd=RAIZ,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert "sigue vivo" in resultado.stdout, resultado.stderr
    assert resultado.returncode == 1, resultado.stderr
    assert "Timeout" in resultado.stderr
