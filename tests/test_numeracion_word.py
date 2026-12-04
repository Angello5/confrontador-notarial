"""F81 · Numeración automática de Word en el texto del .docx, con datos ficticios."""

import zipfile

import pytest

from adaptadores import extraccion
from nucleo.verificar import Catalogo, revisar

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
AUTOR = 'w:author="Ficticio" w:date="2026-01-01T00:00:00Z"'


def _nivel(ilvl, formato="decimal", texto="%1.", inicio=1, extra=""):
    return (
        f'<w:lvl w:ilvl="{ilvl}"><w:start w:val="{inicio}"/>'
        f'<w:numFmt w:val="{formato}"/><w:lvlText w:val="{texto}"/>{extra}</w:lvl>'
    )


def _abstracta(identificador, *niveles):
    return (
        f'<w:abstractNum w:abstractNumId="{identificador}">'
        f"{''.join(niveles)}</w:abstractNum>"
    )


def _lista(num, abstracta, reinicios=None):
    """Instancia de lista; ``reinicios`` es {nivel: valor} («Establecer valor»)."""
    cambios = "".join(
        f'<w:lvlOverride w:ilvl="{nivel}"><w:startOverride w:val="{valor}"/>'
        "</w:lvlOverride>"
        for nivel, valor in (reinicios or {}).items()
    )
    return (
        f'<w:num w:numId="{num}"><w:abstractNumId w:val="{abstracta}"/>'
        f"{cambios}</w:num>"
    )


def _numerado(num, nivel=0):
    return f'<w:numPr><w:ilvl w:val="{nivel}"/><w:numId w:val="{num}"/></w:numPr>'


def _p(texto, num=None, nivel=0, estilo=""):
    numero = _numerado(num, nivel) if num is not None else ""
    return f"<w:p><w:pPr>{estilo}{numero}</w:pPr><w:r><w:t>{texto}</w:t></w:r></w:p>"


def _leer(tmp_path, cuerpo, numeracion=None, estilos=None):
    ruta = tmp_path / "borrador-ficticio.docx"
    with zipfile.ZipFile(ruta, "w") as z:
        z.writestr(
            "word/document.xml",
            f"<w:document {W}><w:body>{cuerpo}</w:body></w:document>",
        )
        if numeracion is not None:
            z.writestr(
                "word/numbering.xml", f"<w:numbering {W}>{numeracion}</w:numbering>"
            )
        if estilos is not None:
            z.writestr("word/styles.xml", f"<w:styles {W}>{estilos}</w:styles>")
    return extraccion.leer(ruta).splitlines()


DECIMAL = _abstracta(0, _nivel(0, texto="%1."), _nivel(1, texto="%1.%2"))
LETRAS = _abstracta(1, _nivel(0, "lowerLetter", "%1)"))


# --- Historia 1: el texto trae los números que imprime Word ---------------------


def test_lista_con_subniveles_y_letras_se_lee_como_se_imprime(tmp_path):
    cuerpo = (
        _p("OBJETO", 1)
        + _p("PRIMER PUNTO", 1, 1)
        + _p("SEGUNDO PUNTO", 1, 1)
        + _p("PRECIO", 1)
        + _p("FORMA DE PAGO", 1, 1)
        + _p("EN EFECTIVO", 2)
        + _p("EN CHEQUE", 2)
        + _p("SIN NUMERO")
    )

    assert _leer(tmp_path, cuerpo, DECIMAL + LETRAS + _lista(1, 0) + _lista(2, 1)) == [
        "1.  OBJETO",
        "1.1  PRIMER PUNTO",
        "1.2  SEGUNDO PUNTO",
        "2.  PRECIO",
        "2.1  FORMA DE PAGO",
        "a)  EN EFECTIVO",
        "b)  EN CHEQUE",
        "SIN NUMERO",
    ]


def test_reiniciar_y_establecer_valor_como_en_word(tmp_path):
    listas = _lista(1, 0) + _lista(2, 0, {0: 1}) + _lista(3, 0, {0: 5})
    cuerpo = _p("A", 1) + _p("B", 1) + _p("C", 2) + _p("D", 2) + _p("E", 3) + _p("F", 3)

    assert _leer(tmp_path, cuerpo, DECIMAL + listas) == [
        "1.  A",
        "2.  B",
        "1.  C",
        "2.  D",
        "5.  E",
        "6.  F",
    ]


def test_la_lista_sigue_tras_otros_parrafos_y_otras_listas(tmp_path):
    cuerpo = _p("A", 1) + _p("TEXTO") + _p("LETRA", 2) + _p("B", 1)

    assert _leer(tmp_path, cuerpo, DECIMAL + LETRAS + _lista(1, 0) + _lista(2, 1)) == [
        "1.  A",
        "TEXTO",
        "a)  LETRA",
        "2.  B",
    ]


def test_otra_instancia_de_la_misma_lista_sin_reinicio_sigue_la_cuenta(tmp_path):
    """Word cuenta por la definición de la lista: una instancia nueva solo
    empieza de nuevo si se reinicia («Reiniciar en 1» o «Establecer valor»)."""
    cuerpo = _p("A", 1) + _p("B", 1) + _p("C", 4)

    assert _leer(tmp_path, cuerpo, DECIMAL + _lista(1, 0) + _lista(4, 0)) == [
        "1.  A",
        "2.  B",
        "3.  C",
    ]


@pytest.mark.parametrize(
    ("formato", "texto", "inicio", "esperados"),
    [
        ("decimalZero", "%1.", 1, ("01.", "02.")),
        ("upperLetter", "%1.", 1, ("A.", "B.")),
        ("lowerLetter", "%1)", 26, ("z)", "aa)")),
        ("lowerRoman", "%1)", 3, ("iii)", "iv)")),
        ("upperRoman", "%1.-", 14, ("XIV.-", "XV.-")),
        ("decimal", "Art. %1°", 9, ("Art. 9°", "Art. 10°")),
    ],
)
def test_formatos_de_numero(tmp_path, formato, texto, inicio, esperados):
    numeracion = _abstracta(0, _nivel(0, formato, texto, inicio)) + _lista(1, 0)

    assert _leer(tmp_path, _p("UNO", 1) + _p("DOS", 1), numeracion) == [
        f"{esperados[0]}  UNO",
        f"{esperados[1]}  DOS",
    ]


def test_numeracion_legal_escribe_los_niveles_en_cifras(tmp_path):
    numeracion = _abstracta(
        0,
        _nivel(0, "upperRoman", "%1."),
        _nivel(1, texto="%1.%2", extra="<w:isLgl/>"),
    ) + _lista(1, 0)

    assert _leer(tmp_path, _p("TITULO", 1) + _p("PUNTO", 1, 1), numeracion) == [
        "I.  TITULO",
        "1.1  PUNTO",
    ]


@pytest.mark.parametrize(
    ("separador", "linea"),
    [("tab", "1.  UNO"), ("space", "1. UNO"), ("nothing", "1.UNO")],
)
def test_separador_tras_el_numero(tmp_path, separador, linea):
    nivel = _nivel(0, extra=f'<w:suff w:val="{separador}"/>')
    numeracion = _abstracta(0, nivel) + _lista(1, 0)

    assert _leer(tmp_path, _p("UNO", 1), numeracion) == [linea]


def test_vinetas_y_ordinales_de_word_no_se_escriben(tmp_path):
    numeracion = (
        _abstracta(0, _nivel(0, "bullet", ""))
        + _abstracta(1, _nivel(0, "ordinalText", "%1"))
        + _lista(1, 0)
        + _lista(2, 1)
    )

    assert _leer(tmp_path, _p("VIÑETA", 1) + _p("ORDINAL", 2), numeracion) == [
        "VIÑETA",
        "ORDINAL",
    ]


def test_sin_lista_o_con_lista_inexistente_no_se_numera(tmp_path):
    cuerpo = _p("CERO", 0) + _p("INEXISTENTE", 9)

    assert _leer(tmp_path, cuerpo, DECIMAL + _lista(1, 0)) == ["CERO", "INEXISTENTE"]
    assert _leer(tmp_path, _p("SIN DEFINICIONES", 1)) == ["SIN DEFINICIONES"]


def test_no_cuentan_borrados_formato_anterior_ni_la_copia_del_cuadro(tmp_path):
    borrado = (
        f"<w:p><w:pPr>{_numerado(1)}"
        f'<w:rPr><w:del w:id="1" {AUTOR}/></w:rPr></w:pPr>'
        f'<w:del w:id="2" {AUTOR}><w:r><w:delText>BORRADO</w:delText></w:r>'
        "</w:del></w:p>"
    )
    formato_anterior = (
        f'<w:p><w:pPr><w:pPrChange w:id="3" {AUTOR}><w:pPr>{_numerado(1)}'
        "</w:pPr></w:pPrChange></w:pPr><w:r><w:t>YA SIN NUMERO</w:t></w:r></w:p>"
    )
    cuadro = (
        '<w:p><w:r><mc:AlternateContent><mc:Choice Requires="wps"><w:drawing>'
        f"<w:txbxContent>{_p('EN EL CUADRO', 1)}</w:txbxContent></w:drawing>"
        "</mc:Choice><mc:Fallback><w:pict>"
        f"<w:txbxContent>{_p('EN EL CUADRO', 1)}</w:txbxContent></w:pict>"
        "</mc:Fallback></mc:AlternateContent></w:r></w:p>"
    )
    cuerpo = _p("UNO", 1) + borrado + formato_anterior + cuadro + _p("TRES", 1)

    assert _leer(tmp_path, cuerpo, DECIMAL + _lista(1, 0)) == [
        "1.  UNO",
        "YA SIN NUMERO",
        "2.  EN EL CUADRO",
        "3.  TRES",
    ]


def test_el_numero_sigue_el_todo_mayusculas_del_parrafo(tmp_path):
    estilos = (
        '<w:style w:type="paragraph" w:styleId="Clausula">'
        "<w:rPr><w:caps/></w:rPr></w:style>"
    )
    cuerpo = _p("en efectivo", 2, estilo='<w:pStyle w:val="Clausula"/>') + _p(
        "sin estilo", 2
    )

    assert _leer(tmp_path, cuerpo, LETRAS + _lista(2, 1), estilos) == [
        "A)  EN EFECTIVO",
        "b)  sin estilo",
    ]


# --- Historia 2: la numeración mixta ya no da falsos saltos ---------------------


def test_numero_automatico_entre_numeros_escritos_no_da_salto(tmp_path):
    # «Establecer valor de numeración»: el párrafo automático es el 2.2
    cuerpo = (
        _p("SEGUNDA.- OBJETO")
        + _p("2.1. PRIMERO ESCRITO")
        + _p("SEGUNDO AUTOMATICO", 3, 1)
        + _p("2.3 TERCERO ESCRITO")
    )
    lineas = _leer(tmp_path, cuerpo, DECIMAL + _lista(3, 0, {0: 2, 1: 2}))

    assert lineas[1:] == [
        "2.1. PRIMERO ESCRITO",
        "2.2  SEGUNDO AUTOMATICO",
        "2.3 TERCERO ESCRITO",
    ]
    salidas = revisar(
        Catalogo(()),
        "\n".join(lineas),
        88,
        minutas={"minuta-ficticia.txt": "MINUTA."},
    )
    assert [o for o in salidas if o.startswith("[CORRELATIVO]")] == []


# --- Historia 3: solo se vuelve a leer lo que cambia ----------------------------


def test_el_docx_tiene_su_propia_version():
    docx = extraccion.version_extractor("borrador-ficticio.docx")

    assert docx != extraccion.version_extractor("recaudo-ficticio.pdf")
    assert extraccion.version_extractor("BORRADOR-FICTICIO.DOCX") == docx
    # la extensión sola, como la pide services al buscar lo desactualizado
    assert extraccion.version_extractor(".docx") == docx
    assert extraccion.version_extractor() == extraccion.version_extractor("x.pdf")


def test_cambiar_la_lectura_del_docx_no_toca_la_de_los_pdf(monkeypatch):
    docx = extraccion.version_extractor("borrador-ficticio.docx")
    pdf = extraccion.version_extractor("recaudo-ficticio.pdf")

    monkeypatch.setattr(extraccion, "_FORMATO_DOCX", extraccion._FORMATO_DOCX + 1)
    assert extraccion.version_extractor("borrador-ficticio.docx") != docx
    assert extraccion.version_extractor("recaudo-ficticio.pdf") == pdf


def test_el_ocr_no_cambia_la_version_del_docx(monkeypatch):
    docx = extraccion.version_extractor("borrador-ficticio.docx")

    monkeypatch.setattr(extraccion, "DPI", extraccion.DPI + 100)
    assert extraccion.version_extractor("borrador-ficticio.docx") == docx


@pytest.mark.django_db
def test_solo_el_docx_leido_antes_se_pide_de_nuevo(usuario_ficticio):
    from django.utils import timezone

    from expedientes.models import Documento, Expediente, TextoExtraido
    from expedientes.services import documentos_por_volver_a_subir

    expediente = Expediente.objects.create(
        codigo="EXP-FICTICIO-F81", creado_por=usuario_ficticio
    )

    def documento(rol, nombre, version):
        texto = TextoExtraido.objects.create(
            hash_archivo=nombre.replace(".", "").ljust(64, "0")[:64],
            version_extractor=version,
            texto="texto ficticio",
            ultimo_uso_el=timezone.now(),
        )
        return Documento.objects.create(
            expediente=expediente,
            rol=rol,
            nombre_original=nombre,
            hash_archivo=texto.hash_archivo,
            tamano_bytes=1,
            estado=Documento.LISTO,
            texto_extraido=texto,
            subido_por=usuario_ficticio,
        )

    antes = extraccion.version_extractor()  # la de todos los formatos antes de F81
    minuta = documento(Documento.MINUTA, "minuta-ficticia.docx", antes)
    documento(Documento.CLIENTE, "recaudo-ficticio.pdf", antes)
    documento(
        Documento.CLIENTE,
        "anexo-ficticio.docx",
        extraccion.version_extractor("anexo-ficticio.docx"),
    )

    assert documentos_por_volver_a_subir(expediente) == [minuta]
