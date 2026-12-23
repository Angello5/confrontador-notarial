"""F19: errores del borrador fuera de la comparecencia (datos ficticios)."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from nucleo.verificar import Catalogo, Persona, Procedencia, revisar

_ORIGEN = (Procedencia("ficticio.pdf", 1),)
_CAT = Catalogo(
    (
        Persona("ALBA LUMARIA ZAFIRO", "90000011", _ORIGEN),
        Persona("BRUNO TELURIO NEBULOSA", "90000022", _ORIGEN),
    )
)


def _discrepancias(cat, borrador, campo):
    return [o for o in revisar(cat, borrador, 88) if o.startswith(f"[{campo}] «")]


# --- A: DNI de longitud incorrecta tras rótulo -------------------------------


def test_dni_con_un_digito_de_menos_tras_rotulo_largo():
    (obs,) = _discrepancias(
        _CAT, "IDENTIFICADA CON DOCUMENTO NACIONAL DE IDENTIDAD NUMERO 9000011.", "DNI"
    )
    assert obs.startswith("[DNI] «9000011» debe decir «90000011»")


def test_dni_con_digito_de_mas_y_rotulo_corto():
    (obs,) = _discrepancias(_CAT, "CON DNI N°900000222, DOMICILIADO", "DNI")
    assert obs.startswith("[DNI] «900000222» debe decir «90000022»")


def test_dni_lejano_de_otra_longitud_debe_tener_ocho_digitos():
    (obs,) = _discrepancias(_CAT, "CON D.N.I. NRO 123456", "DNI")
    assert obs.startswith("[DNI] «123456» debe tener 8 dígitos")


def test_numero_suelto_sin_rotulo_no_es_dni():
    assert _discrepancias(_CAT, "EN UN PLAZO DE 9000011 SEGUNDOS", "DNI") == []


def test_dni_correcto_no_genera_observacion():
    borrador = "CON D.N.I. N° 90000011 Y DNI NRO 90000022"
    assert _discrepancias(_CAT, borrador, "DNI") == []
    assert not any(o.startswith("[DNI] FALTA") for o in revisar(_CAT, borrador, 88))


# --- B: nombre mal escrito en cualquier cláusula -----------------------------


def test_nombre_mal_escrito_en_representacion():
    borrador = (
        "LA SOCIEDAD REPRESENTADA POR ALBA LUMARIA ZAFIRO Y EN REPRESENTACION DE "
        "BRUNO TELURIA NEBULOSA, SEGUN PODER INSCRITO."
    )
    assert _discrepancias(_CAT, borrador, "NOMBRE") == [
        "[NOMBRE] «BRUNO TELURIA NEBULOSA» debe decir «BRUNO TELURIO NEBULOSA»"
    ]


def test_nombre_mal_escrito_aunque_aparezca_bien_en_otra_clausula():
    borrador = (
        "BRUNO TELURIO NEBULOSA, DE NACIONALIDAD PERUANA. ALBA LUMARIA ZAFIRO, "
        "DE NACIONALIDAD PERUANA. EN REPRESENTACION DE BRUNO TELURIA NEBULOSA."
    )
    assert _discrepancias(_CAT, borrador, "NOMBRE") == [
        "[NOMBRE] «BRUNO TELURIA NEBULOSA» debe decir «BRUNO TELURIO NEBULOSA»"
    ]


def test_nombres_identicos_no_generan_observacion():
    borrador = "REPRESENTADA POR ALBA LUMARIA ZAFIRO Y POR BRUNO TELURIO NEBULOSA."
    assert _discrepancias(_CAT, borrador, "NOMBRE") == []


def test_dos_personas_parecidas_una_exacta_no_genera_observacion():
    cat = Catalogo(
        (
            Persona("CARLOS RUBIO MENDEZ", "90000033", _ORIGEN),
            Persona("CARLOS RUBIO MENDES", "90000044", _ORIGEN),
        )
    )
    borrador = "EN REPRESENTACION DE CARLOS RUBIO MENDEZ, SEGUN PODER."
    assert _discrepancias(cat, borrador, "NOMBRE") == []


def test_ventana_ya_observada_por_nacionalidad_no_se_repite():
    borrador = "BRUNO TELURIA NEBULOSA, DE NACIONALIDAD PERUANA, Y ALBA LUMARIA ZAFIRO."
    assert _discrepancias(_CAT, borrador, "NOMBRE") == [
        "[NOMBRE] «BRUNO TELURIA NEBULOSA» debe decir «BRUNO TELURIO NEBULOSA»"
    ]


# --- C: número en letras distinto de su cifra --------------------------------

_VACIO = Catalogo(())


def test_letras_distintas_de_la_cifra():
    assert _discrepancias(
        _VACIO, "EN EL PLAZO DE TREINTA Y SIETE (36) MESES.", "NUMERO_EN_LETRAS"
    ) == ["[NUMERO_EN_LETRAS] «TREINTA Y SIETE (36)» debe decir «36»"]


def test_cifra_distinta_de_las_letras():
    assert _discrepancias(
        _VACIO, "EN EL PLAZO DE TREINTA Y SEIS (37) MESES.", "NUMERO_EN_LETRAS"
    ) == ["[NUMERO_EN_LETRAS] «TREINTA Y SEIS (37)» debe decir «37»"]


def test_palabra_numerica_mal_escrita():
    assert _discrepancias(
        _VACIO, "EN EL PLAZO DE TREINTA Y SEIZ (36) MESES.", "NUMERO_EN_LETRAS"
    ) == [
        "[NUMERO_EN_LETRAS] «TREINTA Y SEIZ (36)» debe decir «36»   "
        "(letras mal escritas; se sugiere «TREINTA Y SEIS (36)»)"
    ]


def test_palabra_numerica_corta_mal_escrita():
    assert _discrepancias(
        _VACIO, "EN EL PLAZO DE TREINTA Y SES (36) MESES.", "NUMERO_EN_LETRAS"
    ) == [
        "[NUMERO_EN_LETRAS] «TREINTA Y SES (36)» debe decir «36»   "
        "(letras mal escritas; se sugiere «TREINTA Y SEIS (36)»)"
    ]


def test_palabras_cortas_comunes_no_se_toman_por_numeros():
    assert (
        _discrepancias(
            _VACIO, "A LOS DIAS DEL MES (12) Y SUS ANEXOS (3).", "NUMERO_EN_LETRAS"
        )
        == []
    )


def test_centimos_distintos():
    assert _discrepancias(
        _VACIO, "LA SUMA DE MIL QUINIENTOS Y 50/100 (S/ 1,500.00).", "NUMERO_EN_LETRAS"
    ) == [
        "[NUMERO_EN_LETRAS] «MIL QUINIENTOS Y 50/100 (S/ 1,500.00)» debe decir «1,500.00»"
    ]


def test_letras_y_cifra_coincidentes_no_generan_observacion():
    borrador = (
        "EN EL PLAZO DE TREINTA Y SEIS (36) MESES. LA SUMA DE MIL QUINIENTOS Y "
        "00/100 (1,500.00). EL AÑO DOS MIL VEINTISEIS (2026). CIENTO VEINTITRES MIL "
        "CUATROCIENTOS CINCUENTA Y SEIS (123,456). UN MIL (1,000.00). "
        "DOSCIENTAS UNA (201). CERO (0). CLAUSULA PRIMERA (1). ASIENTO (2)."
    )
    assert _discrepancias(_VACIO, borrador, "NUMERO_EN_LETRAS") == []


def test_adaptador_interpreta_las_nuevas_observaciones():
    from expedientes.services import adaptar_observaciones_regla

    borrador = "PRIMERA LINEA\nEN EL PLAZO DE TREINTA Y SIETE (36) MESES."
    (fila,) = adaptar_observaciones_regla(revisar(_VACIO, borrador, 88), borrador)
    assert (fila["campo"], fila["hallado"], fila["esperado"]) == (
        "NUMERO_EN_LETRAS",
        "TREINTA Y SIETE (36)",
        "36",
    )
    assert fila["ubicacion"]["linea"] == 2


def test_signos_del_ocr_en_el_nombre_de_la_fuente_no_son_error():
    cat = Catalogo((Persona("ALBA LUMARIA ZAFIRO:", "90000011", _ORIGEN),))
    borrador = "COMPARECE ALBA LUMARIA ZAFIRO, CON DNI N° 90000011."
    assert _discrepancias(cat, borrador, "NOMBRE") == []


# --- D: dos valores de las fuentes igual de parecidos -------------------------

_HERMANOS = Catalogo(
    (
        Persona("ALBA LUMARIA ZAFIRO", "90000051", _ORIGEN),
        Persona("ALMA LUMARIA ZAFIRO", "90000052", _ORIGEN),
        Persona("BRUNO LUMARIA ZAFIRO", "90000053", _ORIGEN),
    )
)


@pytest.mark.parametrize("hermano", _HERMANOS.personas, ids=lambda p: p.documento)
def test_dni_igual_de_parecido_a_tres_es_el_de_quien_nombra_el_borrador(hermano):
    """90000057 está a un dígito de los tres hermanos: decide el nombre."""
    borrador = f"{hermano.nombre}, DE NACIONALIDAD PERUANA, CON DNI 90000057."
    (obs,) = _discrepancias(_HERMANOS, borrador, "DNI")
    assert obs.startswith(f"[DNI] «90000057» debe decir «{hermano.documento}»")


@pytest.mark.parametrize(
    "borrador",
    [
        "EL APODERADO, CON DNI 90000057.",
        # El mismo DNI errado junto a dos hermanos: no se sabe de cuál es.
        "ALBA LUMARIA ZAFIRO, DE NACIONALIDAD PERUANA, CON DNI 90000057.\n"
        "ALMA LUMARIA ZAFIRO, DE NACIONALIDAD PERUANA, CON DNI 90000057.",
    ],
)
def test_dni_igual_de_parecido_a_tres_sin_titular_no_sugiere_ninguno(borrador):
    observaciones = _discrepancias(_HERMANOS, borrador, "DNI")
    assert observaciones
    for obs in observaciones:
        assert obs.startswith("[DNI] «90000057» no coincide con ninguna fuente")


@pytest.mark.parametrize(
    ("documento", "nombre"),
    [("90000051", "ALBA LUMARIA ZAFIRO"), ("90000052", "ALMA LUMARIA ZAFIRO")],
)
def test_nombre_igual_de_parecido_a_dos_es_el_de_su_dni(documento, nombre):
    """«ALGA» está a una letra de «ALBA» y de «ALMA»: decide su DNI."""
    borrador = f"ALGA LUMARIA ZAFIRO, DE NACIONALIDAD PERUANA, CON DNI {documento}."
    assert _discrepancias(_HERMANOS, borrador, "NOMBRE") == [
        f"[NOMBRE] «ALGA LUMARIA ZAFIRO» debe decir «{nombre}»"
    ]


def test_nombre_igual_de_parecido_a_dos_sin_dni_no_sugiere_ninguno():
    borrador = "ALGA LUMARIA ZAFIRO, DE NACIONALIDAD PERUANA."
    assert _discrepancias(_HERMANOS, borrador, "NOMBRE") == [
        "[NOMBRE] «ALGA LUMARIA ZAFIRO» no coincide con ninguna fuente"
    ]


@pytest.mark.parametrize("hermano", _HERMANOS.personas, ids=lambda p: p.documento)
def test_nombre_fuera_de_la_comparecencia_es_el_que_mas_se_parece(hermano):
    """«ALMA LUMARIO» también se parece a «ALBA LUMARIA», pero menos."""
    escrito = hermano.nombre.replace("LUMARIA", "LUMARIO")
    borrador = f"EN REPRESENTACION DE {escrito}, SEGUN PODER INSCRITO."
    assert _discrepancias(_HERMANOS, borrador, "NOMBRE") == [
        f"[NOMBRE] «{escrito}» debe decir «{hermano.nombre}»"
    ]


def test_nombre_fuera_de_la_comparecencia_igual_de_parecido_a_dos_no_sugiere():
    borrador = "EN REPRESENTACION DE ALGA LUMARIA ZAFIRO, SEGUN PODER INSCRITO."
    assert _discrepancias(_HERMANOS, borrador, "NOMBRE") == [
        "[NOMBRE] «ALGA LUMARIA ZAFIRO» no coincide con ninguna fuente"
    ]


@pytest.mark.parametrize("escrito", ["9000005", "900000505"])
@pytest.mark.parametrize("hermano", _HERMANOS.personas, ids=lambda p: p.documento)
def test_dni_de_otra_longitud_es_el_de_quien_nombra_el_borrador(hermano, escrito):
    """Con un dígito de menos o de más queda igual de cerca de los tres hermanos."""
    borrador = f"{hermano.nombre}, DE NACIONALIDAD PERUANA, CON DNI {escrito}."
    (obs,) = _discrepancias(_HERMANOS, borrador, "DNI")
    assert obs.startswith(f"[DNI] «{escrito}» debe decir «{hermano.documento}»")


def test_dni_de_otra_longitud_sin_titular_no_sugiere_ninguno():
    (obs,) = _discrepancias(_HERMANOS, "EL APODERADO, CON DNI 9000005.", "DNI")
    assert obs.startswith("[DNI] «9000005» debe tener 8 dígitos")


def test_caratula_igual_de_parecida_a_dos_no_sugiere_ninguno():
    assert _discrepancias(_HERMANOS, "ALGA LUMARIA ZAFIRO\n", "NOMBRE") == [
        "[NOMBRE] «ALGA LUMARIA ZAFIRO» no coincide con ninguna fuente   (caratula)"
    ]


def test_sin_ficha_no_cita_la_minuta_si_dos_nombres_se_parecen_igual():
    minutas = {"minuta-ficticia.txt": "ALBA LUMARIA ZAFIRO Y ALMA LUMARIA ZAFIRO"}
    borrador = "ALGA LUMARIA ZAFIRO, DE NACIONALIDAD PERUANA."
    assert "[SIN_FICHA] «ALGA LUMARIA ZAFIRO» sin ficha RENIEC en los recaudos" in (
        revisar(_VACIO, borrador, 88, minutas=minutas)
    )


def _salida_con_empates():
    borrador = "\n".join(
        ["ALGA LUMARIA ZAFIRO"]
        + [f"EL APODERADO, CON DNI 9000005{n}." for n in range(4, 10)]
    )
    return revisar(_HERMANOS, borrador, 88)


def test_la_salida_no_depende_del_proceso():
    """P-01: un conjunto cambia de orden en cada proceso; la salida, no."""
    codigo = (
        "import tests.test_errores_borrador as t; print(ascii(t._salida_con_empates()))"
    )
    procesos = [
        subprocess.Popen(  # noqa: S603 intérprete propio y código fijo de la prueba
            [sys.executable, "-c", codigo],
            cwd=Path(__file__).resolve().parents[1],
            env={**os.environ, "PYTHONHASHSEED": str(semilla)},
            stdout=subprocess.PIPE,
            text=True,
        )
        for semilla in range(4)
    ]
    salidas = {proceso.communicate(timeout=60)[0] for proceso in procesos}
    assert salidas == {f"{ascii(_salida_con_empates())}\n"}
