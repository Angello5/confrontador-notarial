"""F78 · Segundo lector: comparación pura entre lo que leyó el OCR y la segunda lectura.

Datos ficticios. El modelo nunca fija un valor: solo confirma, pide verificar o no
concluye, y lo que dice haber leído sale siempre de su propia lectura.
"""

import pytest

from nucleo.segunda_lectura import (
    CONFIRMADA,
    DISCREPANTE,
    EN_CURSO,
    NO_CONCLUYENTE,
    VERIFICAR,
    comparar,
    marcar,
    paginas_del_valor,
    paginas_por_leer,
)

DNI_NUEVO = "Apellidos\nLUMARIA ZAFIRO\nPrenombres\nALBA ROSA\nSexo F\nCUI 90000011 - 5"


def test_valor_leido_igual_por_el_segundo_lector_queda_confirmado():
    assert comparar("ALBA ROSA LUMARIA ZAFIRO", DNI_NUEVO) == {
        "resultado": CONFIRMADA,
        "leido": "ALBA ROSA LUMARIA ZAFIRO",
    }


def test_confirma_sin_importar_tildes_mayusculas_ni_espacios():
    assert (
        comparar("ALBA ROSA LUMÁRIA", "alba  rosa\nLumaria")["resultado"] == CONFIRMADA
    )


def test_confirma_aunque_el_segundo_lector_parta_una_palabra():
    assert comparar("LUMARIA ZAFIRO", "LUMARIA ZAFI RO")["resultado"] == CONFIRMADA


def test_una_letra_distinta_pide_verificar_y_muestra_lo_que_leyo_el_modelo():
    assert comparar("ALBA ROSA LUMARIS ZAFIRO", DNI_NUEVO) == {
        "resultado": DISCREPANTE,
        "leido": "ALBA ROSA LUMARIA ZAFIRO",
    }


def test_un_digito_distinto_del_documento_pide_verificar():
    assert comparar("90000017", DNI_NUEVO) == {
        "resultado": DISCREPANTE,
        "leido": "90000011",
    }


def test_si_falta_parte_del_valor_no_concluye():
    assert comparar("ALBA ROSA LUMARIA ZAFIRO", "Apellidos LUMARIA") == {
        "resultado": NO_CONCLUYENTE,
        "leido": None,
    }


@pytest.mark.parametrize("lectura", ["", "   ", None])
def test_sin_lectura_no_concluye(lectura):
    assert comparar("LUMARIA ZAFIRO", lectura)["resultado"] == NO_CONCLUYENTE


def test_las_palabras_cortas_solo_valen_si_coinciden_exactas():
    assert comparar("ANA DE LUZ", "ANA DA LUZ")["resultado"] == NO_CONCLUYENTE
    assert comparar("ANA DE LA LUZ", "ana de la luz")["resultado"] == CONFIRMADA


def test_lo_leido_sale_siempre_de_la_lectura_del_modelo():
    lectura = "Apellidos LUMARIA ZAFIRO Prenombres ALBA ROSE"
    resultado = comparar("ALBA ROSA LUMARIA ZAFIRO", lectura)
    assert resultado["resultado"] == DISCREPANTE
    assert set(resultado["leido"].split()) <= set(lectura.upper().split())


def test_paginas_del_valor_devuelve_las_paginas_donde_el_ocr_leyo_el_valor():
    paginas = ["Apellidos LUMARIS ZAFIRO", "otra cosa", "LUMARIS  zafiro, peruana"]
    assert paginas_del_valor("LUMARIS ZAFIRO", paginas) == [1, 3]
    assert paginas_del_valor("BRUNO TELURIO", paginas) == []


def test_solo_se_releen_las_paginas_dudosas_de_las_que_sale_un_dato_duro():
    documento = {
        "paginas": ["LUMARIS ZAFIRO", "otra cosa", "LUMARIS ZAFIRO, peruana"],
        "dudosas": {2, 3},
    }
    assert paginas_por_leer([("NOMBRE", "LUMARIS ZAFIRO")], documento) == {3}
    assert paginas_por_leer([("PARRAFO", "LUMARIS ZAFIRO")], documento) == set()
    assert paginas_por_leer([("NOMBRE", ""), ("DNI", "90000011")], documento) == set()


def _dni(dudosas, lecturas):
    return {
        "nombre": "dni-ficticio.jpeg",
        "paginas": ["Apellidos LUMARIS ZAFIRO Prenombres ALBA ROSA CUI 90000011 - 5"],
        "dudosas": dudosas,
        "lecturas": lecturas,
    }


def test_marcar_pide_verificar_si_el_segundo_lector_lee_otro_valor():
    marcas = marcar(
        [("NOMBRE", "ALBA ROSA LUMARIS ZAFIRO")],
        [_dni({1}, {1: DNI_NUEVO})],
    )
    assert marcas == [
        {
            "estado": VERIFICAR,
            "documento": "dni-ficticio.jpeg",
            "pagina": 1,
            "ocr": "ALBA ROSA LUMARIS ZAFIRO",
            "segundo_lector": "ALBA ROSA LUMARIA ZAFIRO",
        }
    ]


def test_marcar_confirma_si_el_segundo_lector_lee_lo_mismo():
    marca = marcar([("DNI", "90000011")], [_dni({1}, {1: DNI_NUEVO})])[0]
    assert marca["estado"] == CONFIRMADA
    assert marca["segundo_lector"] == "90000011"


def test_marcar_no_toca_paginas_leidas_sin_dudas_ni_otros_campos():
    assert marcar(
        [("NOMBRE", "ALBA ROSA LUMARIS ZAFIRO"), ("PARRAFO", "ALBA ROSA")],
        [_dni(set(), {})],
    ) == [None, None]
    assert marcar([("PARRAFO", "ALBA ROSA")], [_dni({1}, {1: DNI_NUEVO})]) == [None]


def test_marcar_avisa_en_curso_mientras_falta_la_lectura():
    marca = marcar([("NOMBRE", "ALBA ROSA LUMARIS ZAFIRO")], [_dni({1}, {})])[0]
    assert marca["estado"] == EN_CURSO


def test_marcar_no_concluye_si_la_lectura_fallo():
    marca = marcar([("NOMBRE", "ALBA ROSA LUMARIS ZAFIRO")], [_dni({1}, {1: None})])[0]
    assert marca["estado"] == NO_CONCLUYENTE
