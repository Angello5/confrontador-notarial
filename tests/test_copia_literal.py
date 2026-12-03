"""F80: copia literal de SUNARP contra el borrador, con datos ficticios."""

import pytest

from nucleo.copia_literal import leer, revisar

# Formato resumen («Certificado literal» con titular y medidas en la primera hoja).
_RESUMEN = """CERTIFICADO LITERAL
sunarp
PARA TODO TIPO DE TRÁMITE
PASAJE ZELVA MZ 9Z LOTE 99 UNIDAD INMOBILIARIA N° 9  Código de Verificación Digital (CVD)
99999999
P99000011
Uso: VIVIENDA  Situación: NO CARG/GRAV  01/01/2026 10:00:00
Titular(es) Actual
QUIRVANTA OLMEDA ZELDA IRENE Est. Civil SOLTERO(A) D.N.I. 90000011
Medidas y colindancias
TERCER PISO  Area: 99.50 M2
Asiento(s) Registral(es):
PREDIOS
Descripción :  INSCRIPCION DE DONACION
Porcentaje de cuota ideal :  {cuota} %
"""

# Formato de asientos (copia literal completa, leída por OCR).
_ASIENTOS = """CERTIFICADO LITERAL DE
REGISTRO DE PROPIEDAD
INMUEBLE
Partida Registral N°: 99000022  01/01/2026 10:00:00
UBICACIÓN:  UNIDAD INMOBILIARIA N° 01 - Primer Piso
ÁREA:  Ocupada: 80.25m2  Techada: 75.00m2.
RUBRO : TITULOS DE DOMINIO
C00002
DONACIÓN
TERESA LUMARIA ZAFIRO, soltera, identificada con D.N.I.
N°90000022, adquiere el dominio del inmueble inscrito en esta partida por DONACIÓN
"""

_PERSONAS = """CERTIFICADO LITERAL DE
REGISTRO DE PERSONAS
NATURALES
Partida Registral N°: 99000033
SEPARACION DE PATRIMONIOS de ZELDO QUIRO, D.N.I. 90000033
"""


def test_lee_el_formato_resumen():
    inmueble = leer("copia.pdf", _RESUMEN.format(cuota="100"))
    assert inmueble.partida == "P99000011"
    assert inmueble.ubicacion == "PASAJE ZELVA MZ 9Z LOTE 99 UNIDAD INMOBILIARIA N° 9"
    assert inmueble.titulares == (("QUIRVANTA OLMEDA ZELDA IRENE", "90000011"),)
    assert (inmueble.cuota, inmueble.areas, inmueble.cargas) == (
        "100",
        ("99.50",),
        "NO CARG/GRAV",
    )


def test_lee_el_formato_de_asientos():
    inmueble = leer("copia.pdf", _ASIENTOS)
    assert inmueble.partida == "99000022"
    assert inmueble.ubicacion == "UNIDAD INMOBILIARIA N° 01 - PRIMER PISO"
    assert inmueble.titulares == (("TERESA LUMARIA ZAFIRO", "90000022"),)
    assert inmueble.areas == ("80.25", "75.00")


@pytest.mark.parametrize(
    "texto",
    [_PERSONAS, "APELLIDO PATERNO: QUIMERA\nNOMBRES: IRENE\nDNI 90000061", "MINUTA."],
)
def test_lo_que_no_es_copia_literal_de_un_inmueble_no_se_lee(texto):
    assert leer("otro.pdf", texto) is None


_BORRADOR = (
    "DONA A ZELDA IRENE QUIRVANTA OLMEDA, CON DNI N° 90000011, EL INMUEBLE INSCRITO "
    "EN LA PARTIDA ELECTRONICA N° {partida}, CON UN AREA DE {area} M2, {objeto}."
)


def _avisos(cuota="100", partida="P99000011", area="99.50", objeto="EN SU TOTALIDAD"):
    inmueble = leer("copia.pdf", _RESUMEN.format(cuota=cuota))
    return revisar(
        [inmueble], _BORRADOR.format(partida=partida, area=area, objeto=objeto)
    )


def test_borrador_que_concuerda_no_tiene_avisos():
    assert _avisos() == []


def test_partida_distinta_de_la_inscrita():
    (aviso,) = _avisos(partida="P99000017")
    assert aviso.startswith("[COPIA_LITERAL] «P99000017» debe decir «P99000011»")


def test_otra_partida_del_borrador_no_es_la_del_inmueble():
    """La partida de un poder no se corrige con la del inmueble."""
    (aviso,) = _avisos(partida="15550000")
    assert aviso.startswith("[COPIA_LITERAL] «Sin la partida de la copia literal»")


def test_titular_registral_que_no_interviene():
    inmueble = leer("copia.pdf", _RESUMEN.format(cuota="100"))
    borrador = _BORRADOR.format(
        partida="P99000011", area="99.50", objeto="EN SU TOTALIDAD"
    ).replace("90000011", "90000099")
    (aviso,) = revisar([inmueble], borrador)
    assert aviso.startswith(
        "[COPIA_LITERAL] «Sin el titular registral» debe decir "
        "«QUIRVANTA OLMEDA ZELDA IRENE (DNI 90000011)»"
    )


def test_acciones_y_derechos_de_un_inmueble_inscrito_al_cien_por_ciento():
    (aviso,) = _avisos(objeto="SUS ACCIONES Y DERECHOS")
    assert aviso.startswith(
        "[COPIA_LITERAL] «ACCIONES Y DERECHOS» debe decir «LA TOTALIDAD DEL INMUEBLE»"
    )
    assert _avisos(cuota="50", objeto="SUS ACCIONES Y DERECHOS") == []


def test_area_distinta_de_la_inscrita():
    (aviso,) = _avisos(area="95.50")
    assert aviso.startswith("[COPIA_LITERAL] «95.50 M2» debe decir «99.50 M2»")
    assert _avisos(area="99,5") == []
