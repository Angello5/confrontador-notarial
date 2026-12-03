"""Reglas F30 con textos inventados y sin adaptadores ni documentos reales."""

from nucleo.correccion import correcciones
from nucleo.verificar import cantidades_de, catalogo, datos_registrales, revisar


def _observaciones(fuente: str, borrador: str, campo: str) -> list[str]:
    salidas = revisar(catalogo({"minuta-ficticia.txt": fuente}), borrador, 90)
    return [salida for salida in salidas if salida.startswith(f"[{campo}]")]


def test_area_en_letras_y_cifra_en_ambos_ordenes():
    fuente = "EL INMUEBLE FICTICIO TIENE UN AREA DE 100 M2."
    assert _observaciones(fuente, "CIEN METROS CUADRADOS (101 M2)", "AREA") == [
        "[AREA] «CIEN METROS CUADRADOS (101 M2)» debe decir «101 M2»"
    ]
    assert _observaciones(fuente, "101 M2 (CIEN METROS CUADRADOS)", "AREA") == [
        "[AREA] «101 M2 (CIEN METROS CUADRADOS)» debe decir «101 M2»"
    ]
    assert _observaciones(fuente, "CIEN METROS CUADRADOS (100 M2)", "AREA") == []
    assert (
        _observaciones(
            fuente,
            "CIEN METROS CUADRADOS CON CINCUENTA DECIMETROS CUADRADOS (100.50 M2)",
            "AREA",
        )
        == []
    )
    assert (
        _observaciones(
            fuente,
            "100.50 M2 (CIEN METROS CUADRADOS CON CINCUENTA DECIMETROS CUADRADOS)",
            "AREA",
        )
        == []
    )


def test_numero_en_letras_con_moneda_decimales_y_porcentaje():
    fuente = "CUOTA S/ 101.00."
    assert (
        len(_observaciones(fuente, "CIEN SOLES (S/ 101.00)", "NUMERO_EN_LETRAS")) == 1
    )
    assert (
        len(
            _observaciones(
                fuente, "S/ 101.00 (CIEN Y 00/100 SOLES)", "NUMERO_EN_LETRAS"
            )
        )
        == 1
    )
    assert (
        len(_observaciones(fuente, "CINCUENTA POR CIENTO (51%)", "NUMERO_EN_LETRAS"))
        == 1
    )
    assert _observaciones(fuente, "CIEN SOLES (S/ 100.00)", "NUMERO_EN_LETRAS") == []


def test_correlativos_de_clausulas_e_incisos_reiniciados():
    borrador = (
        "CLAUSULA PRIMERA: OBJETO\n"
        "A) PRIMER INCISO\n"
        "C) TERCER INCISO\n"
        "CLAUSULA TERCERA: PRECIO\n"
        "A) INCISO DE LA SIGUIENTE CLAUSULA\n"
    )
    assert _observaciones("MINUTA FICTICIA", borrador, "CORRELATIVO") == [
        "[CORRELATIVO] «C)» debe decir «B)»   "
        "(falta B: después de A viene C; cláusula PRIMERA)",
        "[CORRELATIVO] «CLAUSULA TERCERA:» debe decir «CLAUSULA SEGUNDA:»   "
        "(falta SEGUNDA: después de PRIMERA viene TERCERA)",
    ]


def test_correlativo_continua_la_numeracion_aunque_cambie_el_genero():
    borrador = (
        "PRIMERO: OBJETO\n"
        "SEGUNDO: PRECIO\n"
        "TERCERA.- PLAZO\n"
        "CUARTA: PAGO\n"
        "QUINTO: DOMICILIO\n"
        "SEPTIMA: FIRMA\n"
    )
    assert _observaciones("MINUTA FICTICIA", borrador, "CORRELATIVO") == [
        "[CORRELATIVO] «SEPTIMA:» debe decir «SEXTA:»   "
        "(falta SEXTA: después de QUINTA viene SEPTIMA)",
    ]


def test_inciso_con_guion_sin_espacio_sigue_la_secuencia():
    borrador = (
        "PRIMERA: FACULTADES\n"
        "A.- PRIMERA FACULTAD FICTICIA\n"
        "B.-SEGUNDA FACULTAD SIN ESPACIO\n"
        "C.- TERCERA FACULTAD\n"
        "1)CUOTA SIN ESPACIO\n"
        "3) CUOTA SALTADA\n"
        "2.5 NO ES UN INCISO\n"
    )
    assert _observaciones("MINUTA FICTICIA", borrador, "CORRELATIVO") == [
        "[CORRELATIVO] «3)» debe decir «2)»   "
        "(falta 2: después de 1 viene 3; cláusula PRIMERA)",
    ]


def test_copropiedad_omite_totales_validos_y_evitar_doble_conteo():
    fuente = "COPROPIEDAD DEL INMUEBLE FICTICIO."
    assert (
        len(
            _observaciones(
                fuente, "LA COPROPIEDAD ES 40% DE ANA Y 50% DE EVA.", "COPROPIEDAD"
            )
        )
        == 1
    )
    for texto in (
        "LA COPROPIEDAD ES 40% DE ANA Y 60% DE EVA.",
        "LA COPROPIEDAD ES 50% (CINCUENTA POR CIENTO) DE ANA Y 50% DE EVA.",
        "LA COPROPIEDAD ES 33.33% DE ANA, 33.33% DE EVA Y 33.33% DE LUZ.",
        "CADA UNO TIENE 40% DE LA COPROPIEDAD Y ADQUIERE 50% DEL BIEN.",
    ):
        assert _observaciones(fuente, texto, "COPROPIEDAD") == [], texto


def test_precio_sin_moneda_se_compara_por_concepto():
    fuente = "PRECIO 250,000.00. TASACION 25,000.00."
    assert _observaciones(fuente, "PRECIO 25,000.00. TASACION 25,000.00.", "MONTO") == [
        "[MONTO] «25,000.00» debe decir «250,000.00»   (concepto: PRECIO)"
    ]
    assert _observaciones(fuente, fuente, "MONTO") == []


def test_monto_de_hipoteca_solo_hasta_por_o_monto_del_gravamen():
    fuente = (
        "SE ENTREGA S/ 25,000.00 MEDIANTE CHEQUE.\n"
        "CONSTITUYEN PRIMERA HIPOTECA SOBRE EL INMUEBLE, HASTA POR LA SUMA DE "
        "S/ 100,000.00. SI NO GESTIONASEN EL LEVANTAMIENTO DE HIPOTECA EN 30 DIAS, "
        "ABONARAN UNA PENALIDAD DE S/ 150.00 DIARIOS."
    )
    cancelacion = (
        "\nLOS ACREEDORES PROCEDEN A CANCELAR Y LEVANTAR LA HIPOTECA, SIEMPRE QUE "
        "SE PAGUE S/ 25,000.00."
    )
    assert cantidades_de(fuente + cancelacion) == [("HIPOTECA", "100,000.00")]
    assert cantidades_de("MONTO DEL GRAVAMEN : US$ 8,500.00") == [
        ("HIPOTECA", "8,500.00")
    ]
    assert _observaciones(fuente, fuente + cancelacion, "MONTO") == []


def test_registro_y_zona_con_fuente_y_sede_conocida():
    fuente = (
        "ZONA REGISTRAL N° IX SEDE LIMA. REGISTRO DE PREDIOS. "
        "OFICINA REGISTRAL DE LIMA. PROVINCIA DE LIMA."
    )
    borrador = (
        "ZONA REGISTRAL N° VIII SEDE LIMA. REGISTRO DE PERSONAS JURIDICAS. "
        "OFICINA REGISTRAL DE LIMA. PROVINCIA DE LIMA."
    )
    observaciones = _observaciones(fuente, borrador, "DATO_REGISTRAL")
    assert any("ZONA REGISTRAL N° VIII" in obs and "IX" in obs for obs in observaciones)
    assert any("SEDE LIMA" in obs and "HUANCAYO" in obs for obs in observaciones)
    # F74: un registro de personas describe a otra entidad del acto, no al bien.
    assert not any("REGISTRO DE PERSONAS JURIDICAS" in obs for obs in observaciones)
    assert len(observaciones) == 2
    assert _observaciones(fuente, fuente, "DATO_REGISTRAL") == []


def test_provincia_con_articulo_inicial_se_extrae_y_compara():
    fuente = "EL BIEN FICTICIO SE UBICA EN LA PROVINCIA DE LA CONVENCION."
    borrador = "EL BIEN FICTICIO SE UBICA EN LA PROVINCIA DE LA CONVENCIO."
    assert [(clase, valor) for clase, valor, _ in datos_registrales(fuente)] == [
        ("PROVINCIA", "LA CONVENCION")
    ]
    assert _observaciones(fuente, borrador, "DATO_REGISTRAL") == [
        "[DATO_REGISTRAL] «PROVINCIA DE LA CONVENCIO» debe decir «PROVINCIA DE LA CONVENCION»"
    ]


def test_regla_sin_texto_correcto_no_entra_en_correccion_automatica():
    salidas = [
        "[AREA] «CIEN METROS CUADRADOS (101 M2)» debe decir «101 M2»",
        "[CORRELATIVO] «CLAUSULA TERCERA:» debe decir «CLAUSULA SEGUNDA:»",
        "[COPROPIEDAD] «40% Y 50%» debe decir «100 %»",
        "[DATO_REGISTRAL] «REGISTRO DE PREDIOS» debe decir «REGISTRO DE SOCIEDADES»",
    ]
    fuentes = {"ficticia.txt": "REGISTRO DE SOCIEDADES. AREA 101 M2."}
    assert [(c["campo"], c["correcto"]) for c in correcciones(salidas, fuentes)] == [
        ("DATO_REGISTRAL", "REGISTRO DE SOCIEDADES")
    ]


def test_ordinal_mal_escrito_cuenta_como_el_que_toca():
    """F41: el rótulo mal escrito se corrige y la cláusula siguiente no salta."""
    borrador = "PRIMERA: OBJETO\nSEGUNDA: PRECIO\nTERCRA: PLAZO\nCUARTA: PAGO\n"
    assert _observaciones("MINUTA FICTICIA", borrador, "CORRELATIVO") == [
        "[CORRELATIVO] «TERCRA:» debe decir «TERCERA:»",
    ]
    ordinales = "PRIMERO SEGUNDO TERCERO CUARTO QUINTO SEXTO SETIMO OCTAO NOVENO DECIO"
    borrador = "".join(f"{o}: CLAUSULA FICTICIA\n" for o in ordinales.split())
    assert _observaciones("MINUTA FICTICIA", borrador, "CORRELATIVO") == [
        "[CORRELATIVO] «OCTAO:» debe decir «OCTAVO:»",
        "[CORRELATIVO] «DECIO:» debe decir «DECIMO:»",
    ]


def test_rotulo_parecido_que_no_es_ordinal_no_se_marca():
    borrador = (
        "PRIMA: S/ 100.00 DEL SEGURO FICTICIO\n"
        "PRIMERA: OBJETO\n"
        "SEGUN: LA MINUTA FICTICIA\n"
        "SEGUNDA: PRECIO\n"
        "TERCEROS: NO INTERVIENEN\n"
        "TERCERA: PLAZO\n"
    )
    assert _observaciones("MINUTA FICTICIA", borrador, "CORRELATIVO") == []


def test_clausula_con_titulo_sin_signo_cuenta_en_la_numeracion():
    # «CLÁUSULA SÉTIMA ALCANCE DE LA HIPOTECA.» no lleva «:» tras el ordinal;
    # no contarla hacía pedir «SÉPTIMA» en la OCTAVA, que sí estaba bien.
    borrador = (
        "CLAUSULA SEXTA: OBJETO\n"
        "CLAUSULA SETIMA ALCANCE DE LA HIPOTECA. ====================\n"
        "7.1 LA AMPLIACION DE HIPOTECA CONSTITUIDA EN LA CLAUSULA SEXTA TIENE\n"
        "CLAUSULA OCTAVA: PLAZO\n"
    )
    assert _observaciones("MINUTA FICTICIA", borrador, "CORRELATIVO") == []
    salto = borrador.replace(
        "CLAUSULA SETIMA ALCANCE DE LA HIPOTECA.", "CLAUSULA NOVENA ALCANCE."
    )
    assert _observaciones("MINUTA FICTICIA", salto, "CORRELATIVO") == [
        "[CORRELATIVO] «CLAUSULA NOVENA» debe decir «CLAUSULA SEPTIMA»   "
        "(falta SEPTIMA: después de SEXTA viene NOVENA)",
        "[CORRELATIVO] «CLAUSULA OCTAVA:» debe decir «CLAUSULA DECIMA:»   "
        "(después de NOVENA viene OCTAVA)",
    ]


def test_frase_larga_que_empieza_por_clausula_no_es_un_titulo():
    borrador = (
        "CLAUSULA PRIMERA: OBJETO\n"
        "CLAUSULA PRIMERA TIENE POR OBJETO GARANTIZAR EL PAGO DE LA DEUDA ASUMIDA POR LOS MUTUATARIOS.\n"
        "CLAUSULA SEGUNDA: PLAZO\n"
    )
    assert _observaciones("MINUTA FICTICIA", borrador, "CORRELATIVO") == []
