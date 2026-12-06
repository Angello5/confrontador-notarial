"""F79 · Incongruencias con reglas y nombres propios en la ortografía, con datos ficticios."""

import pytest

from nucleo.correccion import correcciones
from nucleo.ortografia import revisar as revisar_ortografia
from nucleo.verificar import Catalogo, Persona, Procedencia, revisar

_VACIO = Catalogo(())
_ORIGEN = (Procedencia("ficticio.pdf", 1),)
_SOCIOS = Catalogo(
    tuple(
        Persona(nombre, documento, _ORIGEN)
        for nombre, documento in (
            ("ALBA ROSA LUMARIA", "90000011"),
            ("BRUNO LUIS TERRAL", "90000022"),
            ("CARLA INES MONTE", "90000033"),
        )
    )
)


def _obs(borrador, campo, cat=_VACIO):
    salidas = revisar(cat, borrador, 88, minutas={"minuta-ficticia.txt": "MINUTA."})
    return [o for o in salidas if o.startswith(f"[{campo}]")]


# --- Historia 1: un nombre propio no es una errata ------------------------------


class _Diccionario:
    """Castellano mínimo de los textos ficticios."""

    COMUNES = frozenset(
        """
        ante mi notario notaria publica publico de la ciudad don doña señora el otorgante
        identificado con domicilio en calle avenida empresa denominada banco vehiculo marca
        modelo color azul y que da fe abogada registro departamento venta inmueble clausula
        constancia medio sociedad distrito los las del conste su minuta
        """.split()
    )

    def lookup(self, palabra):
        return palabra.lower() in self.COMUNES


_LEMAS = ["departamento", "constancia", "medio", "clausula", "inmueble", "alado"]


def _ortografia(texto):
    return revisar_ortografia(texto, _Diccionario(), _LEMAS, set())


@pytest.mark.parametrize(
    "texto",
    [
        "ANTE MI, ZELDO QUIRVANTA, NOTARIO DE LA CIUDAD",
        "EL NOTARIO ZELDO QUIRVANTA DA FE",
        "NOTARIA PUBLICA ZELDA QUIRVANTA",
        "DON ZELDO QUIRVANTA OLMEDA, IDENTIFICADO",
        "LA SEÑORA ZELDA DE LA QUIRVANTA, CON DOMICILIO",
        "ABOGADA ZELDA QUIRVANTA, CON REGISTRO",
        "LA EMPRESA DENOMINADA ZELMOR TRANZIT S.A.C.",
        "ZELMOR TRANZIT E.I.R.L., CON DOMICILIO",
        "VEHICULO MARCA ZELMOTO, MODELO ZX RIDERO, COLOR AZUL",
        "CON DOMICILIO EN CALLE ZELVANDRA 100, DISTRITO DE QUIRVANTA",
    ],
)
def test_nombre_propio_por_contexto_no_es_errata(texto):
    assert _ortografia(texto) == []


def test_errata_en_el_mismo_texto_se_señala():
    texto = "DON ZELDO QUIRVANTA VENTA DEL INMUEBLLE, CONSTACIA DE LA CLAUSULA"
    assert [(w, s) for w, _, s in _ortografia(texto)] == [
        ("INMUEBLLE", "inmueble"),
        ("CONSTACIA", "constancia"),
    ]


def test_palabra_larga_casi_igual_a_una_real_se_señala_aunque_este_en_contexto():
    texto = "CON DOMICILIO EN CALLE ZELVANDRA DEPARTAMENO 100"
    assert [w for w, *_ in _ortografia(texto)] == ["DEPARTAMENO"]


@pytest.mark.parametrize(
    ("palabra", "sugerencia"),
    [("MEIO", "medio"), ("ZELDO", "?"), ("CONSTACIA", "constancia"), ("XELMEDIA", "?")],
)
def test_solo_se_sugiere_una_palabra_muy_parecida(palabra, sugerencia):
    ((_, _, hallada),) = _ortografia(f"LA {palabra} CONSTE")
    assert hallada == sugerencia


# --- Historia 2: numeración -------------------------------------------------------


@pytest.mark.parametrize(
    ("borrador", "esperada"),
    [
        (
            "PRIMERO: UNO\nSEGUNDO: DOS\nCUARTO: TRES",
            "[CORRELATIVO] «CUARTO:» debe decir «TERCERO:»   "
            "(falta TERCERO: después de SEGUNDO viene CUARTO)",
        ),
        (
            "PRIMERA.- UNO\nSEGUNDA.- DOS\nSEGUNDA.- TRES",
            "[CORRELATIVO] «SEGUNDA.-» debe decir «TERCERA.-»   (SEGUNDA se repite)",
        ),
        (
            "PRIMERA.- X\nA) UNO\nB) DOS\nD) TRES",
            "[CORRELATIVO] «D)» debe decir «C)»   "
            "(falta C: después de B viene D; cláusula PRIMERA)",
        ),
        (
            "SEGUNDA.- X\n2.1 UNO\n2.2 DOS\n2.4 TRES",
            "[CORRELATIVO] «2.4» debe decir «2.3»   "
            "(falta 2.3: después de 2.2 viene 2.4; cláusula SEGUNDA)",
        ),
        (
            "SEGUNDA.- X\n2.1. UNO\n2.2. DOS\n2.2. TRES",
            "[CORRELATIVO] «2.2.» debe decir «2.3.»   (2.2 se repite; cláusula SEGUNDA)",
        ),
        (
            "ARTÍCULO 1.- UNO\nARTÍCULO 2.- DOS\nARTÍCULO 4.- TRES",
            "[CORRELATIVO] «ARTICULO 4.-» debe decir «ARTICULO 3.-»   "
            "(falta 3: después de 2 viene 4)",
        ),
        (
            "ARTÍCULO PRIMERO.- UNO\nARTÍCULO SEGUNDO.- DOS\nARTÍCULO CUARTO.- TRES",
            "[CORRELATIVO] «ARTICULO CUARTO.-» debe decir «ARTICULO TERCERO.-»   "
            "(falta TERCERO: después de SEGUNDO viene CUARTO)",
        ),
        (
            "CLÁUSULA 1.- UNO\nCLÁUSULA 2.- DOS\nCLÁUSULA 4.- TRES",
            "[CORRELATIVO] «CLAUSULA 4.-» debe decir «CLAUSULA 3.-»   "
            "(falta 3: después de 2 viene 4)",
        ),
        (
            "SE OBLIGA A: A) PAGAR EL PRECIO PACTADO; B) ENTREGAR EL BIEN LIBRE; "
            "D) FIRMAR LA ESCRITURA.",
            "[CORRELATIVO] «D)» debe decir «C)»   (falta C: después de B viene D)",
        ),
        (
            "DECLARAN: PRIMERO, QUE SON LOS UNICOS DUEÑOS; SEGUNDO, QUE NO HAY NINGUNA "
            "CARGA; CUARTO, QUE ENTREGAN EL BIEN.",
            "[CORRELATIVO] «CUARTO» debe decir «TERCERO»   "
            "(falta TERCERO: después de SEGUNDO viene CUARTO)",
        ),
        # F82: el texto del .docx trae la numeración automática de Word, así que un
        # salto tras un único número escrito se avisa (se quitó FR-013 de F79).
        (
            "SEGUNDA.- X\n2.1. UNO\n2.3 TRES\n2.4. CUATRO\n2.5 CINCO",
            "[CORRELATIVO] «2.3» debe decir «2.2»   "
            "(falta 2.2: después de 2.1 viene 2.3; cláusula SEGUNDA)",
        ),
        (
            "ARTÍCULO 1.- UNO\nARTÍCULO 3.- TRES\nARTÍCULO 4.- CUATRO",
            "[CORRELATIVO] «ARTICULO 3.-» debe decir «ARTICULO 2.-»   "
            "(falta 2: después de 1 viene 3)",
        ),
    ],
)
def test_numeracion_con_un_item_que_falta_o_se_repite(borrador, esperada):
    assert _obs(borrador, "CORRELATIVO") == [esperada]


@pytest.mark.parametrize(
    "borrador",
    [
        "SEGUNDA.- X\n2.1 UNO\n2.2 DOS\n2.3 TRES",
        # Un decimal, un área o una lista que no empieza en 1 no es un subnumeral.
        "SEGUNDA.- X\n2.1 UNO\n2.50 METROS CUADRADOS\n3.75 METROS DE FRENTE",
        "SEGUNDA.- X\n2.5 NO ES UN SUBNUMERAL\n2.9 TAMPOCO",
        # Un documento inserto reinicia su numeración.
        "PRIMERA.- X\n1.1 UNO\n1.2 DOS\n1.1 OTRO DOCUMENTO\n1.2 DOS",
        # La cita de una ley no continúa la serie del estatuto.
        "ARTÍCULO 1.- UNO\nARTÍCULO 2.- DOS\nARTICULO 190.- DE LA LEY GENERAL",
        # Los artículos del estatuto no cortan la numeración de las cláusulas.
        "PRIMERA.- X\nSEGUNDA.- ESTATUTO\nARTÍCULO PRIMERO.- A\nARTÍCULO SEGUNDO.- B\n"
        "TERCERA.- Z",
        # Remisiones, no numeración.
        "CONFORME A LAS CLAUSULAS PRIMERA, SEGUNDA, CUARTA Y QUINTA DEL PRESENTE.",
        "SEGUN LOS LITERALES A), B) Y D) DEL ARTICULO ANTERIOR, LAS PARTES ACUERDAN.",
        "SE OBLIGA A: A) PAGAR EL PRECIO PACTADO; B) ENTREGAR EL BIEN LIBRE; "
        "C) FIRMAR LA ESCRITURA.",
        "EN PRIMER LUGAR Y PRIMERA HIPOTECA; EN TERCERO, NADA.",
    ],
)
def test_numeracion_correcta_o_remision_no_avisa(borrador):
    assert _obs(borrador, "CORRELATIVO") == []


def test_el_mismo_salto_repetido_en_el_proyecto_se_avisa_una_vez():
    """El proyecto puede traer dos veces las mismas cláusulas (la minuta inserta):
    es una observación con dos apariciones, no dos observaciones."""
    bloque = "PRIMERA.- X\nSEGUNDA.- Y\n2.1 UNO\n2.2 DOS\n2.4 TRES\n"
    assert len(_obs(bloque + bloque, "CORRELATIVO")) == 1


def test_ordinal_mayor_que_los_conocidos_no_rompe_la_revision():
    borrador = "TRIGESIMA NOVENA.- UNO\nTRIGESIMA NOVENA.- DOS"
    (obs,) = _obs(borrador, "CORRELATIVO")
    assert obs.endswith("(TRIGESIMA NOVENA se repite)")


# --- Historia 3: reparto ------------------------------------------------------------


@pytest.mark.parametrize(
    "ultima",
    ["CUARENTA", "TREINTA Y CINCO"],
)
def test_porcentajes_en_letras_se_leen_desde_la_cuota_anterior(ultima):
    texto = (
        "LOS ACCIONISTAS PARTICIPAN EN TREINTA POR CIENTO, TREINTA POR CIENTO Y "
        f"{ultima} POR CIENTO DE LAS ACCIONES."
    )
    avisos = _obs(texto, "COPROPIEDAD")
    if ultima == "CUARENTA":
        assert avisos == []
    else:
        (obs,) = avisos
        assert "las cuotas suman 95 %" in obs


_LISTAS = {
    "lista con nombres": (
        "ACCIONISTAS:\n- ALBA ROSA LUMARIA: 30%\n- BRUNO LUIS TERRAL: 30%\n"
        "- CARLA INES MONTE: {}%"
    ),
    "lista en cláusula": (
        "OCTAVA.- ADQUIEREN EN COPROPIEDAD, EN LAS SIGUIENTES CUOTAS:\n"
        "A) LA PRIMERA COMPRADORA, EL 30% (TREINTA POR CIENTO).\n"
        "B) EL SEGUNDO COMPRADOR, EL 30% (TREINTA POR CIENTO).\n"
        "C) LA TERCERA COMPRADORA, EL {}%."
    ),
    "lista con punto y coma": (
        "EL CAPITAL SOCIAL SE REPARTE ASI:\nALBA ROSA LUMARIA, 30%;\n"
        "BRUNO LUIS TERRAL, 30%;\nCARLA INES MONTE, {}%."
    ),
    "varias oraciones": (
        "ALBA ROSA LUMARIA TIENE EL 30% DE LAS ACCIONES. BRUNO LUIS TERRAL TIENE EL "
        "30% DE LAS ACCIONES. CARLA INES MONTE TIENE EL {}% DE LAS ACCIONES."
    ),
}


@pytest.mark.parametrize("forma", _LISTAS)
def test_reparto_en_lista_o_en_varias_oraciones(forma):
    assert _obs(_LISTAS[forma].format(40), "COPROPIEDAD", _SOCIOS) == []
    (obs,) = _obs(_LISTAS[forma].format(35), "COPROPIEDAD", _SOCIOS)
    assert "las cuotas suman 95 %" in obs


@pytest.mark.parametrize(
    "borrador",
    [
        # Quórum y mayorías: no reparten.
        "QUORUM: EL 50% DE LAS ACCIONES SUSCRITAS.\nMAYORIA: EL 60% DE LAS ACCIONES.",
        "LA RESERVA LEGAL ES EL 10% DE LAS UTILIDADES. SE DISTRIBUYE EL 30% DE LAS "
        "ACCIONES EN DIVIDENDOS.",
        "PENALIDAD DEL 5% POR MORA.\nCOMISION DEL 3% DE LAS ACCIONES.",
        # Una sola cuota no es un reparto.
        "ADQUIEREN EN COPROPIEDAD:\nA) ALBA ROSA LUMARIA, EL 50% DE LAS ACCIONES.",
        # Dos actos seguidos que suman 100 cada uno.
        "ALBA ROSA LUMARIA TIENE EL 50% DE LAS ACCIONES. BRUNO LUIS TERRAL TIENE EL "
        "50% DE LAS ACCIONES.",
    ],
)
def test_lista_de_porcentajes_que_no_reparte_o_suma_bien_no_avisa(borrador):
    assert _obs(borrador, "COPROPIEDAD", _SOCIOS) == []


@pytest.mark.parametrize(("ultima", "avisa"), [("1/3", False), ("1/4", True)])
def test_fracciones_deben_sumar_la_unidad(ultima, avisa):
    texto = (
        "LA HERENCIA SE DIVIDE EN 1/3 PARA ALBA ROSA LUMARIA, 1/3 PARA BRUNO LUIS "
        f"TERRAL Y {ultima} PARA CARLA INES MONTE."
    )
    avisos = _obs(texto, "COPROPIEDAD", _SOCIOS)
    assert bool(avisos) is avisa
    if avisa:
        assert "las cuotas suman 91.66 %" in avisos[0]


# --- SUMA: acciones, aportes y capital --------------------------------------------


_CAPITAL = (
    "SEGUNDA.- EL CAPITAL SOCIAL ES DE S/ 10,000.00 (DIEZ MIL CON 00/100 SOLES), "
    "REPRESENTADO POR {total} ACCIONES DE S/ {valor} CADA UNA, SUSCRITAS ASI:\n"
    "A) ALBA ROSA LUMARIA SUSCRIBE 300 ACCIONES Y APORTA S/ 3,000.00.\n"
    "B) BRUNO LUIS TERRAL SUSCRIBE 300 ACCIONES Y APORTA S/ 3,000.00.\n"
    "C) CARLA INES MONTE SUSCRIBE {acciones} ACCIONES Y APORTA S/ {aporte}.\n"
    "TERCERA.- OBJETO SOCIAL."
)


@pytest.mark.parametrize(
    ("cambios", "detalle"),
    [
        ({}, None),
        (
            {"acciones": "350"},
            "las acciones suscritas suman 950 y el total declarado es 1,000",
        ),
        (
            {"aporte": "3,500.00"},
            "los aportes suman 9,500.00 y el capital es 10,000.00",
        ),
        (
            {"valor": "11.00"},
            "1,000 acciones de 11.00 hacen 11,000.00 y el capital es 10,000.00",
        ),
    ],
)
def test_acciones_aportes_y_capital_cuadran(cambios, detalle):
    datos = {
        "total": "1,000",
        "valor": "10.00",
        "acciones": "400",
        "aporte": "4,000.00",
    } | cambios
    avisos = _obs(_CAPITAL.format(**datos), "SUMA")
    if detalle is None:
        assert avisos == []
    else:
        (obs,) = avisos
        assert obs.endswith(f"({detalle})")


@pytest.mark.parametrize(
    "texto",
    [
        # Un aporte en bienes trae dos importes: no se puede sumar el primero.
        "EL CAPITAL SOCIAL ES DE S/ 10,000.00. ALBA APORTA S/ 4,000.00 EN DINERO Y "
        "S/ 2,000.00 EN BIENES, Y BRUNO APORTA S/ 4,000.00.",
        # Un aumento de capital: los aportes no suman el capital anterior.
        "SE AUMENTA EL CAPITAL SOCIAL DE S/ 10,000.00. ALBA APORTA S/ 3,000.00 Y BRUNO "
        "APORTA S/ 3,000.00.",
        # Otra moneda.
        "EL CAPITAL SOCIAL ES DE S/ 10,000.00. ALBA APORTA US$ 1,000.00 Y BRUNO APORTA "
        "US$ 1,000.00.",
    ],
)
def test_aportes_que_no_se_pueden_comparar_no_avisan(texto):
    assert _obs(texto, "SUMA") == []


def test_acciones_en_una_sola_oracion():
    texto = (
        "EL CAPITAL ESTA REPRESENTADO POR 1000 ACCIONES: ALBA ROSA LUMARIA SUSCRIBE 300 "
        "ACCIONES, BRUNO LUIS TERRAL SUSCRIBE 300 ACCIONES Y CARLA INES MONTE SUSCRIBE "
        "350 ACCIONES."
    )
    (obs,) = _obs(texto, "SUMA")
    assert "las acciones suscritas suman 950 y el total declarado es 1,000" in obs
    assert _obs(texto.replace("350", "400"), "SUMA") == []


# --- Historia 4: precio y forma de pago --------------------------------------------


_PRECIO = (
    "TERCERA.- EL PRECIO DE VENTA ES DE S/ 200,000.00 (DOSCIENTOS MIL CON 00/100 SOLES), "
    "QUE SE PAGA DE LA SIGUIENTE FORMA:\n"
    "3.1. S/ 50,000.00 COMO CUOTA INICIAL, A LA FIRMA DE LA MINUTA.\n"
    "3.2. {} COMO SALDO, A LA FIRMA DE LA ESCRITURA.\n"
    "CUARTA.- CARGAS: NINGUNA."
)


@pytest.mark.parametrize(
    ("saldo", "suma"),
    [
        ("S/ 150,000.00", None),
        ("S/ 140,000.00", "190,000.00"),
        ("EN 10 CUOTAS MENSUALES DE S/ 15,000.00", None),
        ("EN 10 CUOTAS MENSUALES DE S/ 14,000.00", "190,000.00"),
    ],
)
def test_la_forma_de_pago_suma_el_precio(saldo, suma):
    avisos = _obs(_PRECIO.format(saldo), "SUMA")
    if suma is None:
        assert avisos == []
    else:
        assert len(avisos) == 1
        assert f"los pagos suman {suma} y el precio es 200,000.00" in avisos[0]


def test_la_forma_de_pago_en_una_oracion():
    texto = (
        "EL PRECIO ES DE S/ 100,000.00, QUE SE PAGA DE LA SIGUIENTE MANERA: S/ 30,000.00 "
        "A LA FIRMA Y S/ {} CON CREDITO HIPOTECARIO."
    )
    assert _obs(texto.format("70,000.00"), "SUMA") == []
    (obs,) = _obs(texto.format("65,000.00"), "SUMA")
    assert "los pagos suman 95,000.00 y el precio es 100,000.00" in obs


@pytest.mark.parametrize(
    "borrador",
    [
        # Con intereses o impuestos el total puede diferir.
        "EL PRECIO ES DE S/ 100,000.00, QUE SE PAGA DE LA SIGUIENTE FORMA: S/ 30,000.00 A "
        "LA FIRMA Y S/ 75,000.00 EN CUOTAS QUE INCLUYEN INTERESES.",
        # Un desglose de un pago: algún grupo suma el precio.
        "EL PRECIO ES DE S/ 100,000.00, QUE SE PAGA DE LA SIGUIENTE FORMA: S/ 40,000.00 "
        "CON CHEQUE Y S/ 60,000.00 EN DOS PARTES DE S/ 30,000.00.",
        # Otra moneda: no se compara.
        "EL PRECIO ES DE US$ 100,000.00, QUE SE PAGA DE LA SIGUIENTE FORMA: S/ 30,000.00 "
        "A LA FIRMA Y S/ 65,000.00 CON CREDITO.",
        # El precio por metro no es el total.
        "EL PRECIO POR METRO CUADRADO ES DE S/ 500.00, QUE SE PAGA DE LA SIGUIENTE "
        "FORMA: S/ 30,000.00 A LA FIRMA Y S/ 65,000.00 CON CREDITO.",
        # Un saldo sin importe: no se puede sumar.
        "EL PRECIO ES DE S/ 100,000.00, QUE SE PAGA DE LA SIGUIENTE FORMA: S/ 30,000.00 "
        "A LA FIRMA, S/ 5,000.00 EN UN MES Y EL SALDO CON CREDITO.",
        # Sin forma de pago anunciada.
        "EL PRECIO ES DE S/ 100,000.00 Y LA PENALIDAD ES DE S/ 5,000.00.",
    ],
)
def test_forma_de_pago_que_no_se_puede_comparar_no_avisa(borrador):
    assert _obs(borrador, "SUMA") == []


# --- Historia 5: cláusula citada -----------------------------------------------------


_CLAUSULAS = "PRIMERA.- UNO\nSEGUNDA.- CONFORME A LA CLAUSULA {}.\nTERCERA.- TRES\n"


def test_clausula_citada_que_no_existe():
    (obs,) = _obs(_CLAUSULAS.format("QUINTA"), "REMISION")
    assert obs == (
        "[REMISION] «CLAUSULA QUINTA» debe decir «una cláusula del proyecto»   "
        "(cita la cláusula QUINTA y el proyecto llega hasta la TERCERA)"
    )


@pytest.mark.parametrize(
    "cita",
    [
        "PRIMERA",
        "TERCERA PRECEDENTE",
        "QUINTA DEL CONTRATO DE PRESTAMO ANTERIOR",
        "DECIMO SEGUNDA DE LA ESCRITURA DE CONSTITUCION",
    ],
)
def test_clausula_citada_que_existe_o_es_de_otro_documento(cita):
    assert _obs(_CLAUSULAS.format(cita), "REMISION") == []


def test_sin_clausulas_reconocidas_no_se_revisan_las_citas():
    assert _obs("CONFORME A LA CLAUSULA QUINTA, SE PAGA.", "REMISION") == []


def test_las_clausulas_citadas_en_grupo_se_revisan_una_por_una():
    avisos = _obs(_CLAUSULAS.format("SEGUNDA Y SEXTA"), "REMISION")
    (obs,) = avisos
    assert "cita la cláusula SEXTA" in obs


# --- Común --------------------------------------------------------------------------


def test_suma_y_remision_no_generan_correccion_automatica():
    salidas = [
        "[SUMA] «S/ 190,000.00» debe decir «S/ 200,000.00»   (los pagos suman menos)",
        "[REMISION] «CLAUSULA QUINTA» debe decir «una cláusula del proyecto»   (x)",
    ]
    assert (
        correcciones(salidas, {"f.txt": "S/ 200,000.00 UNA CLAUSULA DEL PROYECTO"})
        == []
    )


@pytest.mark.parametrize(
    ("salida", "verificar", "lista"),
    [
        (
            "[CORRELATIVO] «CUARTO:» debe decir «TERCERO:»   "
            "(falta TERCERO: después de SEGUNDO viene CUARTO)",
            "Falta TERCERO: después de SEGUNDO viene CUARTO. Revise la numeración.",
            "Falta TERCERO: después de SEGUNDO viene CUARTO",
        ),
        (
            "[CORRELATIVO] «SEGUNDA.-» debe decir «TERCERA.-»   (SEGUNDA se repite)",
            "SEGUNDA se repite. Revise la numeración.",
            "SEGUNDA se repite",
        ),
        (
            "[SUMA] «S/ 50,000.00 + S/ 140,000.00» debe decir «S/ 200,000.00»   "
            "(los pagos suman 190,000.00 y el precio es 200,000.00)",
            "Los pagos suman 190,000.00 y el precio es 200,000.00. Revise los importes.",
            "Los pagos suman 190,000.00 y el precio es 200,000.00",
        ),
        (
            "[REMISION] «CLAUSULA QUINTA» debe decir «una cláusula del proyecto»   "
            "(cita la cláusula QUINTA y el proyecto llega hasta la TERCERA)",
            "Cita la cláusula QUINTA y el proyecto llega hasta la TERCERA. "
            "Revise la cláusula citada.",
            "Cita la cláusula QUINTA y el proyecto llega hasta la TERCERA",
        ),
    ],
)
def test_el_aviso_dice_que_falta_y_que_revisar(salida, verificar, lista):
    from expedientes.services import aviso_de, parsear_observacion_regla

    aviso = aviso_de(parsear_observacion_regla(salida, ""))
    assert aviso["verificar"] == verificar
    assert aviso["lista"] == lista


def test_correlativo_guardado_antes_de_f79_se_ve_como_siempre():
    from expedientes.services import aviso_de, parsear_observacion_regla

    fila = parsear_observacion_regla(
        "[CORRELATIVO] «C)» debe decir «B)»   (cláusula PRIMERA)", ""
    )
    assert aviso_de(fila) is None
    assert (fila["hallado"], fila["esperado"]) == ("C)", "B)")


# --- Medio de pago: la suma entregada frente a los cheques (kardex 73808) ----------

_ENTREGA = (
    "MEDIO DE PAGO(1): EL NOTARIO QUE SUSCRIBE, DEJA CONSTANCIA QUE, EN ESTE ACTO LOS "
    "MUTUANTES ENTREGAN A LA MUTUATARIA EN CALIDAD DE MUTUO DINERARIO LA SUMA DE "
    "S/ {} (SETENTA MIL Y 00/100 SOLES) CONFORME A LA MINUTA, DE LA SIGUIENTE MANERA:\n"
    "1.- S/ 40,000.00 (CUARENTA MIL Y 00/100 SOLES), MEDIANTE CHEQUE DE GERENCIA N° 1.\n"
    "2.- S/ 30,000.00 (TREINTA MIL Y 00/100 SOLES), MEDIANTE CHEQUE DE GERENCIA N° 2.\n"
    "EXPRESANDO LAS PARTES SU CONFORMIDAD."
)


def test_la_suma_entregada_es_la_de_los_cheques():
    assert _obs(_ENTREGA.format("70,000.00"), "SUMA") == []
    (obs,) = _obs(_ENTREGA.format("67,000.00"), "SUMA")
    # los cheques constan uno por uno: lo que se corrige es el total declarado
    assert obs.startswith("[SUMA] «S/ 67,000.00» debe decir «S/ 70,000.00»")
    assert "los pagos suman 70,000.00 y la suma declarada es 67,000.00" in obs


def test_monto_sin_par_no_sugiere_uno_de_dos_igual_de_parecidos():
    """80,600.00 se parece igual a 83,800.00 que a 40,000.00: no se elige al azar."""
    cat = Catalogo((), montos={"83,800.00", "40,000.00"})
    avisos = _obs("SE ENTREGA LA SUMA DE S/ 80,600.00 AL CONTADO.", "MONTO", cat)
    assert "[MONTO] «80,600.00» no coincide con ninguna fuente" in avisos
    assert not [a for a in avisos if a.startswith("[MONTO] «80,600.00» debe decir")]


@pytest.mark.parametrize(
    "codigo", ["999-2026-QXZ/D", "QXZ-999", "0001-2026-QXZ", "N° 12/QXZ"]
)
def test_letras_de_un_codigo_no_son_errata(codigo):
    """Kardex 73683: «RESOLUCION NUMERO 999-2026-QXZ/D»: QXZ es parte del código."""
    assert _ortografia(f"CONSTANCIA {codigo} DE LA NOTARIA") == []


def test_una_errata_suelta_de_pocas_letras_se_sigue_señalando():
    """«LAP REPRESENTACION» sí es una errata, aunque se parezca a una sigla."""
    assert [w for w, _, _ in _ortografia("CONSTANCIA LAP VENTA")] == ["LAP"]
