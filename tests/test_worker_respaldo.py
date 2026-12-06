"""F81: worker principal y respaldo, con datos ficticios."""

import hashlib
import socket
import threading
import time
from datetime import timedelta
from io import BytesIO, StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError
from django.db.models.functions import Now

from expedientes import latido
from expedientes.management.commands import descargar_modelos, procesar_documentos

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def roles():
    from django.contrib.auth.models import Group

    Group.objects.get_or_create(name="Usuario")
    Group.objects.get_or_create(name="Administrador")


def _pendiente(usuario, codigo="FICTICIO-F81"):
    from expedientes.models import Documento, Expediente

    expediente = Expediente.objects.create(codigo=codigo, creado_por=usuario)
    return Documento.objects.create(
        expediente=expediente,
        rol="CLIENTE",
        nombre_original="ficticio-f81.txt",
        hash_archivo="b" * 64,
        tamano_bytes=1,
        subido_por=usuario,
    )


def _latido(hace=timedelta(0)):
    from expedientes.models import LatidoWorker

    return LatidoWorker.objects.create(
        rol="principal", equipo="PC-FICTICIA", actualizado_el=Now() - hace
    )


def _procesados(monkeypatch):
    procesados = []

    def procesar(documento):
        procesados.append(documento.pk)
        return documento

    monkeypatch.setattr(procesar_documentos, "procesar_documento", procesar)
    return procesados


def test_respaldo_espera_mientras_el_principal_late(
    usuario_ficticio, monkeypatch, caplog
):
    _pendiente(usuario_ficticio)
    _latido()
    monkeypatch.setenv("WORKER_ROL", "respaldo")

    def no_debe_llamarse(*_args, **_kwargs):
        raise AssertionError("el respaldo en espera no hace nada")

    for nombre in (
        "recuperar_documentos_vencidos",
        "releer_borradores_desactualizados",
        "confrontar_automaticamente",
        "preparar_vistas",
        "tomar_pendiente",
        "analizar_pendientes",
    ):
        monkeypatch.setattr(procesar_documentos, nombre, no_debe_llamarse)

    with caplog.at_level("INFO"):
        call_command("procesar_documentos", stdout=StringIO())

    assert "principal activo, respaldo en espera" in caplog.text


def test_respaldo_toma_la_cola_con_el_latido_vencido(
    usuario_ficticio, monkeypatch, caplog
):
    documento = _pendiente(usuario_ficticio)
    _latido(hace=timedelta(minutes=5))
    monkeypatch.setenv("WORKER_ROL", "respaldo")
    procesados = _procesados(monkeypatch)

    with caplog.at_level("INFO"):
        call_command("procesar_documentos", stdout=StringIO())

    assert procesados == [documento.pk]
    assert "principal sin latido, respaldo procesa" in caplog.text


def test_sin_rol_procesa_como_antes_y_no_toca_el_latido(usuario_ficticio, monkeypatch):
    from expedientes.models import LatidoWorker

    documento = _pendiente(usuario_ficticio)
    _latido()
    monkeypatch.delenv("WORKER_ROL", raising=False)
    procesados = _procesados(monkeypatch)

    call_command("procesar_documentos", stdout=StringIO())

    assert procesados == [documento.pk]
    assert LatidoWorker.objects.get().equipo == "PC-FICTICIA"


@pytest.mark.parametrize(
    ("variable", "valor"),
    [
        ("WORKER_ROL", "secundario"),
        ("WORKER_RESPALDO_ESPERA", "0"),
        ("WORKER_RESPALDO_ESPERA", "un minuto"),
    ],
)
def test_valor_invalido_detiene_el_arranque(monkeypatch, variable, valor):
    monkeypatch.setenv("WORKER_ROL", "respaldo")
    monkeypatch.setenv(variable, valor)

    with pytest.raises(CommandError, match=variable):
        call_command("procesar_documentos", stdout=StringIO())


@pytest.mark.django_db(transaction=True)
def test_el_principal_late_durante_un_documento_largo_y_lo_borra_al_terminar(
    usuario_ficticio, monkeypatch
):
    from expedientes.models import LatidoWorker

    documento = _pendiente(usuario_ficticio)
    monkeypatch.setenv("WORKER_ROL", "principal")
    monkeypatch.setattr(latido, "INTERVALO", 0.05)
    vistos = []

    def leer_largo(actual):
        for _ in range(2):
            time.sleep(0.3)
            vistos.append(LatidoWorker.objects.get(rol="principal"))
        return actual

    monkeypatch.setattr(procesar_documentos, "procesar_documento", leer_largo)

    call_command("procesar_documentos", stdout=StringIO())

    assert vistos[0].equipo == socket.gethostname()
    assert vistos[1].actualizado_el > vistos[0].actualizado_el
    assert not LatidoWorker.objects.exists()
    documento.refresh_from_db()
    assert documento.estado == "PROCESANDO"  # el doble de prueba no lo termina


@pytest.mark.django_db(transaction=True)
def test_ctrl_c_devuelve_a_pendiente_el_documento_a_medias(
    usuario_ficticio, monkeypatch
):
    from expedientes.models import LatidoWorker

    documento = _pendiente(usuario_ficticio)
    monkeypatch.setenv("WORKER_ROL", "principal")

    def interrumpir(_documento):
        raise KeyboardInterrupt

    monkeypatch.setattr(procesar_documentos, "procesar_documento", interrumpir)

    call_command("procesar_documentos", "--continuo", stdout=StringIO())

    documento.refresh_from_db()
    assert (documento.estado, documento.procesando_el) == ("PENDIENTE", None)
    assert not LatidoWorker.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_el_latido_sigue_tras_un_corte_de_la_base(monkeypatch):
    llamadas = []
    segunda = threading.Event()

    def latir():
        llamadas.append(1)
        if len(llamadas) == 1:
            raise OperationalError("conexión cortada (ficticio)")
        segunda.set()

    monkeypatch.setattr(latido, "latir", latir)
    monkeypatch.setattr(latido, "INTERVALO", 0.01)

    parar = latido.latir_en_segundo_plano()
    try:
        assert segunda.wait(5)
    finally:
        parar()


def test_recuperar_vencidos_usa_la_hora_de_la_base(usuario_ficticio):
    from expedientes.models import Documento
    from expedientes.services import recuperar_documentos_vencidos, tomar_pendiente

    documento = _pendiente(usuario_ficticio)
    tomado = tomar_pendiente()
    assert tomado.pk == documento.pk
    assert tomado.procesando_el is not None
    assert recuperar_documentos_vencidos() == 0
    Documento.objects.filter(pk=documento.pk).update(
        procesando_el=Now() - timedelta(minutes=16)
    )
    assert recuperar_documentos_vencidos() == 1


def test_las_metricas_guardan_equipo_y_rol(usuario_ficticio, monkeypatch, tmp_path):
    from expedientes.models import Documento, Expediente
    from expedientes.services import procesar_documento

    expediente = Expediente.objects.create(
        codigo="EXP-FICTICIO-F81-METRICAS", creado_por=usuario_ficticio
    )
    ruta = tmp_path / "f81-ficticio.tmp"
    ruta.write_bytes(b"contenido ficticio")
    documento = Documento.objects.create(
        expediente=expediente,
        rol="CLIENTE",
        nombre_original="f81-ficticio.pdf",
        hash_archivo="c" * 64,
        tamano_bytes=ruta.stat().st_size,
        ruta_temporal=str(ruta),
        subido_por=usuario_ficticio,
    )
    monkeypatch.setenv("WORKER_ROL", "principal")
    monkeypatch.setattr(
        "expedientes.services.extraccion.version_extractor",
        lambda *_: "ocr-ficticio-f81",
    )
    monkeypatch.setattr(
        "expedientes.services.extraccion.leer_con_calidad",
        lambda _: {"texto": "texto ficticio", "calidad": {"version": 4}},
    )

    procesar_documento(documento.pk)
    documento.refresh_from_db()

    assert documento.metricas["equipo"] == socket.gethostname()
    assert documento.metricas["rol"] == "principal"


def _sha(contenido):
    return hashlib.sha256(contenido).hexdigest()


def test_descargar_modelos_rechaza_un_sha_incorrecto(monkeypatch, tmp_path):
    destino = tmp_path / "modelo-ficticio.onnx"
    monkeypatch.setattr(
        descargar_modelos,
        "archivos",
        lambda: [(destino, "https://ficticio.invalid/modelo", _sha(b"bueno"))],
    )
    monkeypatch.setattr(
        descargar_modelos, "urlopen", lambda *_a, **_k: BytesIO(b"malo")
    )

    with pytest.raises(CommandError, match="SHA-256"):
        call_command("descargar_modelos", stdout=StringIO())

    assert not destino.exists()


def test_descargar_modelos_no_repite_lo_que_ya_esta_bien(monkeypatch, tmp_path):
    listo = tmp_path / "listo.onnx"
    listo.write_bytes(b"bueno")
    nuevo = tmp_path / "sub" / "nuevo.aff"
    monkeypatch.setattr(
        descargar_modelos,
        "archivos",
        lambda: [
            (listo, "https://ficticio.invalid/listo", _sha(b"bueno")),
            (nuevo, "https://ficticio.invalid/nuevo", _sha(b"nuevo")),
        ],
    )
    pedidos = []

    def abrir(url, **_kwargs):
        pedidos.append(url)
        return BytesIO(b"nuevo")

    monkeypatch.setattr(descargar_modelos, "urlopen", abrir)

    call_command("descargar_modelos", stdout=StringIO())

    assert pedidos == ["https://ficticio.invalid/nuevo"]
    assert nuevo.read_bytes() == b"nuevo"


def test_descargar_modelos_cubre_ocr_y_diccionario():
    from adaptadores.extraccion import _OCR_FILES

    nombres = {destino.name for destino, _url, _sha in descargar_modelos.archivos()}
    assert nombres == set(_OCR_FILES) | {"es_PE.aff", "es_PE.dic"}


def test_la_espera_por_defecto_es_un_minuto(monkeypatch):
    monkeypatch.delenv("WORKER_RESPALDO_ESPERA", raising=False)
    assert latido.espera() == 60


def test_si_el_principal_vuelve_el_respaldo_deja_la_vuelta(
    usuario_ficticio, monkeypatch
):
    primero = _pendiente(usuario_ficticio, codigo="FICTICIO-F81-A")
    _pendiente(usuario_ficticio, codigo="FICTICIO-F81-B")
    _latido(hace=timedelta(minutes=5))
    monkeypatch.setenv("WORKER_ROL", "respaldo")
    procesados = []

    def procesar_y_volver_el_principal(documento):
        procesados.append(documento.pk)
        latido.latir()  # la PC vuelve a dar señal de vida
        return documento

    def no_debe_llamarse(*_args, **_kwargs):
        raise AssertionError("el respaldo en espera no corre la capa de sentido")

    monkeypatch.setattr(
        procesar_documentos, "procesar_documento", procesar_y_volver_el_principal
    )
    monkeypatch.setattr(procesar_documentos, "analizar_pendientes", no_debe_llamarse)

    call_command("procesar_documentos", stdout=StringIO())

    assert procesados == [primero.pk]
