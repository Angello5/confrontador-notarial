"""F78 · El segundo lector en el ERP: encolar, leer y marcar, con un lector simulado.

Datos ficticios. El modelo real no corre en las pruebas.
"""

# ruff: noqa: F811  (fixtures reutilizados como parámetros)

from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from adaptadores import segunda_lectura as lector
from expedientes import segunda_lectura
from expedientes.models import Corrida, SegundaLectura
from nucleo.segunda_lectura import VERIFICAR
from tests.test_expedientes_confrontacion import (  # noqa: F401 fixtures reutilizados
    crear_documento_listo,
    expediente_confrontacion,
)
from tests.test_manifiesto_auditoria import BORRADOR, RENIEC

HASH = "a" * 64
CALIDAD = {"paginas": [{"pagina": 1}, {"pagina": 2, "requiere_revision": True}]}
DOS_DUDOSAS = {
    "paginas": [
        {"pagina": 1, "requiere_revision": True},
        {"pagina": 2, "requiere_revision": True},
    ]
}


def _pdf(carpeta: Path) -> Path:
    pdf = carpeta / "escaneo-ficticio.pdf"
    if not pdf.exists():
        with pymupdf.open() as doc:
            for texto in ("primera", "segunda"):
                doc.new_page().insert_text((72, 72), texto)
            doc.save(pdf)
    return pdf


@pytest.fixture
def encendido(settings, tmp_path):
    settings.SEGUNDA_LECTURA_ACTIVA = True
    settings.EXPEDIENTES_TEMP_DIR = tmp_path / "temporales"
    return tmp_path


def test_apagado_no_encola_nada(settings, tmp_path):
    settings.SEGUNDA_LECTURA_ACTIVA = False
    assert segunda_lectura.encolar(HASH, _pdf(tmp_path), CALIDAD) == 0


@pytest.mark.django_db
def test_encendido_encola_solo_las_paginas_dudosas_una_vez(encendido):
    assert segunda_lectura.encolar(HASH, _pdf(encendido), CALIDAD) == 1
    fila = SegundaLectura.objects.get()
    assert (fila.pagina, fila.estado) == (2, SegundaLectura.EN_ESPERA)
    assert fila.version == segunda_lectura.version()
    assert Path(fila.imagen).is_file()
    assert segunda_lectura.encolar(HASH, _pdf(encendido), CALIDAD) == 0


@pytest.mark.django_db
def test_las_paginas_en_espera_no_se_leen(encendido):
    segunda_lectura.encolar(HASH, _pdf(encendido), CALIDAD)
    assert segunda_lectura.leer_pendientes(leer=lambda ruta: "ALBA ROSA") == 0
    assert SegundaLectura.objects.get().estado == SegundaLectura.EN_ESPERA


def _corrida(estado=Corrida.RESULTADO):
    return SimpleNamespace(pk=1, estado=estado, entradas=[{"hash_archivo": HASH}])


@pytest.mark.django_db
def test_elegir_deja_por_leer_solo_lo_que_pide_una_observacion(encendido, monkeypatch):
    segunda_lectura.encolar(HASH, _pdf(encendido), DOS_DUDOSAS)
    imagenes = dict(SegundaLectura.objects.values_list("pagina", "imagen"))
    monkeypatch.setattr(segunda_lectura, "_por_leer", lambda corrida: {(HASH, 2)})
    assert segunda_lectura.elegir(_corrida()) == 1
    fila = SegundaLectura.objects.get()
    assert (fila.pagina, fila.estado) == (2, SegundaLectura.PENDIENTE)
    assert Path(imagenes[2]).is_file()
    assert not Path(imagenes[1]).exists()


@pytest.mark.django_db
def test_elegir_respeta_el_tope_por_confrontacion(encendido, settings, monkeypatch):
    segunda_lectura.encolar(HASH, _pdf(encendido), DOS_DUDOSAS)
    settings.SEGUNDA_LECTURA_MAX_PAGINAS = 1
    monkeypatch.setattr(
        segunda_lectura, "_por_leer", lambda corrida: {(HASH, 1), (HASH, 2)}
    )
    assert segunda_lectura.elegir(_corrida()) == 1
    assert SegundaLectura.objects.get().pagina == 1


@pytest.mark.django_db
@pytest.mark.parametrize("estado", [Corrida.ERROR, Corrida.NO_DISPONIBLE])
def test_elegir_espera_a_que_haya_resultado(encendido, estado):
    segunda_lectura.encolar(HASH, _pdf(encendido), CALIDAD)
    assert segunda_lectura.elegir(_corrida(estado)) == 0
    assert SegundaLectura.objects.get().estado == SegundaLectura.EN_ESPERA


@pytest.mark.django_db
def test_si_no_se_puede_elegir_la_confrontacion_sigue(encendido, monkeypatch):
    segunda_lectura.encolar(HASH, _pdf(encendido), CALIDAD)

    def fallar(corrida):
        raise KeyError("dato")

    monkeypatch.setattr(segunda_lectura, "_por_leer", fallar)
    assert segunda_lectura.elegir(_corrida()) == 0
    assert SegundaLectura.objects.get().estado == SegundaLectura.EN_ESPERA


def test_elegir_apagado_no_hace_nada(settings):
    settings.SEGUNDA_LECTURA_ACTIVA = False
    assert segunda_lectura.elegir(_corrida()) == 0


def _encolar_y_elegir(carpeta):
    segunda_lectura.encolar(HASH, _pdf(carpeta), CALIDAD)
    SegundaLectura.objects.update(estado=SegundaLectura.PENDIENTE)


@pytest.mark.django_db
def test_leer_pendientes_guarda_el_texto_y_borra_la_imagen(encendido):
    _encolar_y_elegir(encendido)
    imagen = Path(SegundaLectura.objects.get().imagen)
    assert segunda_lectura.leer_pendientes(leer=lambda ruta: "ALBA ROSA") == 1
    fila = SegundaLectura.objects.get()
    assert (fila.estado, fila.texto, fila.imagen) == (
        SegundaLectura.LISTA,
        "ALBA ROSA",
        "",
    )
    assert fila.segundos is not None
    assert not imagen.exists()


@pytest.mark.django_db
def test_si_el_lector_falla_queda_en_error_y_borra_la_imagen(encendido):
    _encolar_y_elegir(encendido)
    imagen = Path(SegundaLectura.objects.get().imagen)

    def fallar(ruta):
        raise lector.LectorNoDisponible("sin modelo")

    assert segunda_lectura.leer_pendientes(leer=fallar) == 1
    assert SegundaLectura.objects.get().estado == SegundaLectura.ERROR
    assert not imagen.exists()


@pytest.mark.django_db
def test_suprimir_borra_las_lecturas_del_archivo(encendido):
    segunda_lectura.encolar(HASH, _pdf(encendido), CALIDAD)
    imagen = Path(SegundaLectura.objects.get().imagen)
    assert segunda_lectura.suprimir([HASH]) == 1
    assert not SegundaLectura.objects.exists()
    assert not imagen.exists()


DOCUMENTOS = [
    {
        "nombre": "dni-ficticio.jpeg",
        "paginas": ["Apellidos LUMARIS ZAFIRO Prenombres ALBA ROSA"],
        "dudosas": {1},
        "lecturas": {1: "Apellidos LUMARIA ZAFIRO Prenombres ALBA ROSA"},
    }
]
RESULTADO = {
    "regla": [
        {
            "campo": "NOMBRE",
            "hallado": "ALBA ROSA LUMARIA ZAFIRO",
            "esperado": "ALBA ROSA LUMARIS ZAFIRO",
        },
        {"campo": "PARRAFO", "hallado": "x", "esperado": "ALBA ROSA"},
    ],
    "correcciones": [
        {
            "id": "c1",
            "campo": "NOMBRE",
            "erroneo": "ALBA ROSA LUMARIA ZAFIRO",
            "correcto": "ALBA ROSA LUMARIS ZAFIRO",
        },
        {"id": "c2", "campo": "MONTO", "erroneo": "90", "correcto": "100"},
    ],
}
CORRIDA = SimpleNamespace(estado=Corrida.RESULTADO)


def test_por_leer_sale_de_las_observaciones_de_la_corrida(monkeypatch):
    from expedientes import services

    documento = {
        "hash_archivo": HASH,
        "paginas": ["sin dato", "Apellidos LUMARIS ZAFIRO Prenombres ALBA ROSA"],
        "dudosas": {1, 2},
        "lecturas": {},
    }
    monkeypatch.setattr(segunda_lectura, "_documentos", lambda c: [documento])
    monkeypatch.setattr(services, "resultado_de_corrida", lambda c: RESULTADO)
    assert segunda_lectura._por_leer(CORRIDA) == {(HASH, 2)}


def test_anotar_marca_y_retiene_la_correccion_por_verificar(settings, monkeypatch):
    settings.SEGUNDA_LECTURA_ACTIVA = True
    monkeypatch.setattr(segunda_lectura, "_documentos", lambda corrida: DOCUMENTOS)
    anotado = segunda_lectura.anotar(CORRIDA, RESULTADO)
    assert anotado["regla"][0]["segunda_lectura"]["estado"] == VERIFICAR
    assert anotado["regla"][0]["segunda_lectura"]["segundo_lector"] == (
        "ALBA ROSA LUMARIA ZAFIRO"
    )
    assert "segunda_lectura" not in anotado["regla"][1]
    assert [c["id"] for c in anotado["correcciones"]] == ["c2"]
    assert [c["id"] for c in anotado["correcciones_por_verificar"]] == ["c1"]
    assert anotado["segunda_lectura"] == {
        "en_curso": False,
        "verificar": 1,
        "confirmadas": 0,
    }
    assert segunda_lectura.ids_por_verificar(CORRIDA, RESULTADO) == {"c1"}


def test_anotar_no_cambia_lo_que_decidieron_las_reglas(settings, monkeypatch):
    settings.SEGUNDA_LECTURA_ACTIVA = True
    monkeypatch.setattr(segunda_lectura, "_documentos", lambda corrida: DOCUMENTOS)
    anotado = segunda_lectura.anotar(CORRIDA, RESULTADO)
    for original, fila in zip(RESULTADO["regla"], anotado["regla"], strict=True):
        assert {k: fila[k] for k in original} == original


def test_anotar_apagado_devuelve_el_mismo_resultado(settings):
    settings.SEGUNDA_LECTURA_ACTIVA = False
    assert segunda_lectura.anotar(CORRIDA, RESULTADO) is RESULTADO


def test_el_valor_de_estado_civil_se_compara_sin_la_referencia():
    fila = {"campo": "ESTADO_CIVIL_DISCREPANTE", "esperado": "RENIEC: CASADO"}
    assert segunda_lectura._valor_de(fila) == "CASADO"


# ── Comando de verificación (sin base de datos) ──────────────────────────────

TARJETA_LEIDA = "Apellidos LUMARIA ZAFIRO Prenombres ALBA ROSA CUI 90000011 - 5"


def test_verificar_informa_huellas_y_lectura_de_prueba(monkeypatch):
    monkeypatch.setattr(lector, "comprobar", lambda carpeta, modelo: None)
    monkeypatch.setattr(lector, "leer_imagen", lambda *a, **k: TARJETA_LEIDA)
    salida = StringIO()
    call_command("verificar_segunda_lectura", stdout=salida)
    assert "2 de 2 datos confirmados" in salida.getvalue()


def test_verificar_falla_si_faltan_archivos(monkeypatch):
    def faltan(carpeta, modelo):
        raise lector.LectorNoDisponible("Falta el archivo modelo.gguf")

    monkeypatch.setattr(lector, "comprobar", faltan)
    with pytest.raises(CommandError, match="modelo.gguf"):
        call_command("verificar_segunda_lectura")


def test_verificar_falla_si_no_lee_bien_la_tarjeta(monkeypatch):
    monkeypatch.setattr(lector, "comprobar", lambda carpeta, modelo: None)
    monkeypatch.setattr(lector, "leer_imagen", lambda *a, **k: "ilegible")
    with pytest.raises(CommandError, match="tarjeta"):
        call_command("verificar_segunda_lectura")


def test_verificar_falla_claro_si_la_lectura_de_prueba_falla(monkeypatch):
    def fallar(*a, **k):
        raise lector.LectorNoDisponible("La segunda lectura superó su tiempo máximo")

    monkeypatch.setattr(lector, "comprobar", lambda carpeta, modelo: None)
    monkeypatch.setattr(lector, "leer_imagen", fallar)
    with pytest.raises(CommandError, match="tiempo"):
        call_command("verificar_segunda_lectura")


# ── Pantalla, sondeo y aplicación (con base de datos) ─────────────────────────


@pytest.fixture
def corrida(expediente_confrontacion, crear_documento_listo):  # noqa: F811
    from expedientes.models import Documento
    from expedientes.services import confrontar_automaticamente

    crear_documento_listo(
        expediente_confrontacion, Documento.CLIENTE, "reniec-ficticio.pdf", RENIEC
    )
    # Un kardex que no es vehicular confronta con recaudos, minuta y proyecto.
    crear_documento_listo(
        expediente_confrontacion,
        Documento.MINUTA,
        "minuta-ficticia.txt",
        "ALBA LUMARIA ZAFIRO",
    )
    crear_documento_listo(
        expediente_confrontacion, Documento.BORRADOR, "borrador-ficticio.txt", BORRADOR
    )
    confrontar_automaticamente()
    corrida = Corrida.objects.get()
    assert corrida.estado == Corrida.RESULTADO
    return corrida


def _ruta(corrida, final):
    return f"/expedientes/{corrida.expediente_id}/documentos/{corrida.id_borrador}/{final}/"


def _estado(client, usuario, corrida):
    client.force_login(usuario)
    respuesta = client.get(_ruta(corrida, "segunda-lectura"), {"corrida": corrida.pk})
    assert respuesta["Cache-Control"] == "no-store"
    return respuesta.json()["estado"]


@pytest.mark.django_db
def test_al_guardar_el_resultado_se_eligen_las_paginas(
    corrida, monkeypatch, django_capture_on_commit_callbacks
):
    from expedientes.services import confrontar_borrador, registrar_corrida

    elegidas = []
    monkeypatch.setattr(segunda_lectura, "elegir", elegidas.append)
    borrador = corrida.expediente.documentos.get(pk=corrida.id_borrador)
    with django_capture_on_commit_callbacks(execute=True):
        registrada = registrar_corrida(
            corrida.expediente,
            borrador,
            corrida.usuario,
            confrontar_borrador(corrida.expediente, borrador),
        )
    assert [elegida.pk for elegida in elegidas] == [registrada["corrida_id"]]


@pytest.mark.django_db
def test_sondeo_inactivo_con_el_interruptor_apagado(client, usuario_ficticio, corrida):
    assert _estado(client, usuario_ficticio, corrida) == "INACTIVA"


@pytest.mark.django_db
def test_sondeo_pendiente_hasta_que_se_lee_la_pagina(
    client, usuario_ficticio, corrida, settings
):
    settings.SEGUNDA_LECTURA_ACTIVA = True
    fuente = next(e for e in corrida.entradas if e["rol"] != "BORRADOR")
    fila = SegundaLectura.objects.create(
        hash_archivo=fuente["hash_archivo"], pagina=1, version=segunda_lectura.version()
    )
    for estado in (SegundaLectura.EN_ESPERA, SegundaLectura.PENDIENTE):
        SegundaLectura.objects.filter(pk=fila.pk).update(estado=estado)
        assert _estado(client, usuario_ficticio, corrida) == "PENDIENTE"
    SegundaLectura.objects.filter(pk=fila.pk).update(estado=SegundaLectura.LISTA)
    assert _estado(client, usuario_ficticio, corrida) == "LISTO"


@pytest.mark.django_db
def test_la_pantalla_marca_la_lectura_dudosa(
    client, usuario_ficticio, corrida, settings, monkeypatch
):
    from expedientes import views

    settings.SEGUNDA_LECTURA_ACTIVA = True
    monkeypatch.setattr(views.segunda_lectura, "_documentos", lambda c: DOCUMENTOS)
    original = views.resultado_de_corrida
    monkeypatch.setattr(
        views,
        "resultado_de_corrida",
        lambda c: {**original(c), "regla": RESULTADO["regla"], "correcciones": []},
    )
    client.force_login(usuario_ficticio)
    pagina = client.get(_ruta(corrida, "resultado")).content.decode()
    assert "Verificar lectura" in pagina
    assert "un segundo lector leyó «ALBA ROSA LUMARIA ZAFIRO»" in pagina


@pytest.mark.django_db
def test_aplicar_excluye_lo_que_el_segundo_lector_pide_verificar(
    client, usuario_ficticio, corrida, monkeypatch
):
    from expedientes import views
    from expedientes.services import CorreccionNoAplicable

    vistos = {}

    def aplicar(expediente, borrador, corrida_id, ids, usuario):
        vistos["ids"] = ids
        raise CorreccionNoAplicable("prueba")

    monkeypatch.setattr(
        views.segunda_lectura, "ids_por_verificar", lambda corrida, resultado: {"c1"}
    )
    monkeypatch.setattr(views, "aplicar_correcciones", aplicar)
    client.force_login(usuario_ficticio)
    client.post(
        _ruta(corrida, "corregir"),
        {"confirmado": "1", "corrida": corrida.pk, "aplicar": ["c1", "c2"]},
    )
    assert vistos["ids"] == ["c2"]
