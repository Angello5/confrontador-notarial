"""F83: topes de recursos de la lectura. Los documentos son ficticios y se arman aquí."""

import hashlib
import importlib.util
import struct
import zipfile
import zlib

import openpyxl
import pymupdf
import pytest
from PIL import Image

from adaptadores import extraccion

TOPES = ("MAX_PAGINAS", "MAX_PIXELES", "MAX_DESCOMPRIMIDO", "MAX_RAZON")
TEXTO = "DOCUMENTO FICTICIO CON TEXTO DIGITAL DE MAS DE CINCUENTA LETRAS"
RELLENO = b" " * 2_000_000  # comprimido ocupa 2 KB
SIN_COMPRIMIR = hashlib.shake_256(b"ficticio").digest(3_000)  # comprimido ocupa igual
A4 = (595, 842)


def _agregar(ruta, nombre, datos):
    """Añade una parte al ZIP; si el archivo no existe, lo crea."""
    with zipfile.ZipFile(ruta, "a", zipfile.ZIP_DEFLATED) as z:
        z.writestr(nombre, datos)
    return ruta


def _normal(ruta):
    """Un libro o un .docx mínimo, según el nombre, que se lee como TEXTO."""
    if ruta.suffix == ".xlsx":
        libro = openpyxl.Workbook()
        libro.active.append([TEXTO])
        libro.save(ruta)
        return ruta
    xml = f"<w:p><w:r><w:t>{TEXTO}</w:t></w:r></w:p>"
    return _agregar(ruta, "word/document.xml", xml)


def _pdf(ruta, *hojas):
    """PDF con una hoja por cada (ancho, alto, texto), con las medidas en puntos."""
    with pymupdf.open() as doc:
        for ancho, alto, texto in hojas:
            doc.new_page(width=ancho, height=alto).insert_text((72, 72), texto)
        doc.save(ruta)
    return ruta


def _leyo_una_hoja(*_):
    pytest.fail("leyó una hoja antes de comprobar el tope")


@pytest.fixture
def libreoffice(monkeypatch):
    """LibreOffice no corre: lo que llegaría a él se lee como TEXTO."""

    def convertir(_ruta, _formato, destino):
        salida = destino / "salida.txt"
        salida.write_text(TEXTO, encoding="utf-8")
        return salida

    monkeypatch.setattr(extraccion.sys, "platform", "linux")
    monkeypatch.setattr(extraccion, "_soffice", convertir)


# --- ZIP: .docx, .xlsx y .odt ---


@pytest.mark.parametrize("nombre", ["a.docx", "a.xlsx", "a.odt", "a.doc"])
def test_un_zip_inflado_no_se_lee(tmp_path, libreoffice, nombre):
    """El mismo archivo sin el relleno sí se lee. El .doc es un ZIP renombrado."""
    ruta = _normal(tmp_path / nombre)
    assert extraccion.leer(ruta) == TEXTO
    _agregar(ruta, "relleno.xml", RELLENO)
    with pytest.raises(extraccion.TopeSuperado):
        extraccion.leer(ruta)


@pytest.mark.parametrize("nombre", ["a.odt", "a.wordml"])
def test_un_zip_inflado_con_bytes_delante_no_se_lee(tmp_path, libreoffice, nombre):
    """No empieza como un ZIP, pero la subida lo admite porque lo es."""
    interior = _agregar(tmp_path / "a.zip", "content.xml", RELLENO).read_bytes()
    ruta = tmp_path / nombre
    ruta.write_bytes(b"x" + interior)
    with pytest.raises(extraccion.TopeSuperado):
        extraccion.leer(ruta)


@pytest.mark.parametrize("nombre", ["a.odt", "a.wordml"])
def test_lo_que_no_es_un_zip_se_lee_como_antes(tmp_path, libreoffice, nombre):
    """LibreOffice también abre estos formatos en XML plano."""
    ruta = tmp_path / nombre
    ruta.write_text("<documento/>", encoding="utf-8")
    assert extraccion.leer(ruta) == TEXTO


def test_el_tamano_descomprimido_tiene_tope(tmp_path, monkeypatch):
    """Con datos que no se comprimen corta el tamaño, no la razón."""
    ruta = _agregar(tmp_path / "a.docx", "word/document.xml", SIN_COMPRIMIR)
    monkeypatch.setattr(extraccion, "MAX_DESCOMPRIMIDO", 3_000)
    extraccion.leer(ruta)
    monkeypatch.setattr(extraccion, "MAX_DESCOMPRIMIDO", 2_999)
    with pytest.raises(extraccion.TopeSuperado):
        extraccion.leer(ruta)


def test_no_cuenta_el_tamano_que_el_archivo_declara(tmp_path):
    """Lo escribe quien crea el archivo: este declara 1 000 bytes y saca 2 millones."""
    ruta = _agregar(tmp_path / "a.docx", "word/document.xml", RELLENO)
    datos = bytearray(ruta.read_bytes())
    indice = datos.rindex(b"PK\x01\x02")
    struct.pack_into("<I", datos, indice + 16, zlib.crc32(RELLENO[:1_000]))
    struct.pack_into("<I", datos, indice + 24, 1_000)
    ruta.write_bytes(datos)
    with pytest.raises(extraccion.TopeSuperado):
        extraccion.leer(ruta)


def test_una_parte_repetida_cuenta_cada_vez_que_se_lee(tmp_path, monkeypatch):
    """Con dos partes del mismo nombre, la lectura abre dos veces la última."""
    ruta = _agregar(tmp_path / "a.docx", "word/document.xml", b"")
    with pytest.warns(UserWarning, match="Duplicate name"):
        _agregar(ruta, "word/document.xml", SIN_COMPRIMIR)
    monkeypatch.setattr(extraccion, "MAX_DESCOMPRIMIDO", 5_999)
    with pytest.raises(extraccion.TopeSuperado):
        extraccion.leer(ruta)


@pytest.mark.parametrize("metodo", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_un_zip_que_no_se_descomprime_por_trozos_no_se_lee(tmp_path, metodo):
    """zipfile saca de golpe lo que viene en bzip2 o LZMA: 245 bytes son 100 MB."""
    ruta = tmp_path / "a.docx"
    with zipfile.ZipFile(ruta, "w", metodo) as z:
        z.writestr("word/document.xml", SIN_COMPRIMIR)
    with pytest.raises(extraccion.TopeSuperado):
        extraccion.leer(ruta)


def test_las_imagenes_de_un_docx_no_cuentan(tmp_path):
    """La lectura no las abre: una hoja en blanco sin comprimir no es una bomba."""
    ruta = _agregar(_normal(tmp_path / "a.docx"), "word/media/image1.bmp", RELLENO)
    assert extraccion.leer(ruta) == TEXTO


def test_un_doc_de_word_con_un_zip_dentro_se_lee(tmp_path, libreoffice):
    """Word guarda su tema como un ZIP dentro del .doc, que es un contenedor OLE."""
    tema = _agregar(tmp_path / "tema.zip", "tema.xml", RELLENO).read_bytes()
    ruta = tmp_path / "a.doc"
    ruta.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(504) + tema)
    assert extraccion.leer(ruta) == TEXTO


def test_un_zip_que_no_se_puede_revisar_no_se_lee(tmp_path, libreoffice):
    ruta = tmp_path / "roto.doc"
    ruta.write_bytes(b"PK\x03\x04" + bytes(200))
    with pytest.raises(zipfile.BadZipFile):
        extraccion.leer(ruta)


# --- PDF ---


def test_un_pdf_con_demasiadas_paginas_no_se_lee(tmp_path, monkeypatch):
    monkeypatch.setattr(extraccion, "MAX_PAGINAS", 2)
    dos = _pdf(tmp_path / "dos.pdf", *[(*A4, TEXTO)] * 2)
    assert [p["texto"] for p in extraccion._pdf_informe(dos)] == [TEXTO] * 2
    tres = _pdf(tmp_path / "tres.pdf", *[(*A4, TEXTO)] * 3)
    monkeypatch.setattr(pymupdf.Page, "get_text", _leyo_una_hoja)
    with pytest.raises(extraccion.TopeSuperado):
        extraccion._pdf_informe(tres)


@pytest.mark.parametrize("procesos", ["1", "2"])
def test_una_hoja_escaneada_enorme_no_se_lee(tmp_path, monkeypatch, procesos):
    """Corta antes de la primera hoja, en serie y con varios procesos (F76)."""
    monkeypatch.setenv("OCR_PROCESOS", procesos)
    monkeypatch.setattr(extraccion, "ocr_informe", _leyo_una_hoja)
    monkeypatch.setattr(extraccion, "_en_grupo", _leyo_una_hoja)
    ruta = _pdf(tmp_path / "enorme.pdf", (*A4, ""), (14_400, 14_400, ""))
    with pytest.raises(extraccion.TopeSuperado):
        extraccion._pdf_informe(ruta)


def test_un_plano_digital_enorme_se_lee(tmp_path):
    """Tiene capa de texto: no se dibuja y su tamaño no gasta memoria."""
    ruta = _pdf(tmp_path / "plano.pdf", (14_400, 14_400, TEXTO))
    assert extraccion._pdf_informe(ruta)[0]["texto"] == TEXTO


def test_los_pixeles_son_los_de_la_hoja_dibujada(tmp_path, monkeypatch):
    """Una hoja de 10 × 10 pulgadas se dibuja con 2 000 × 2 000 píxeles."""
    dibujadas = []

    def ocr(matriz):
        dibujadas.append(matriz.shape[:2])
        return {"texto": TEXTO}

    monkeypatch.setattr(extraccion, "ocr_informe", ocr)
    ruta = _pdf(tmp_path / "hoja.pdf", (720, 720, ""))
    monkeypatch.setattr(extraccion, "MAX_PIXELES", 4_000_000)
    extraccion._pdf_informe(ruta)
    assert dibujadas == [(2_000, 2_000)]
    monkeypatch.setattr(extraccion, "MAX_PIXELES", 3_999_999)
    with pytest.raises(extraccion.TopeSuperado):
        extraccion._pdf_informe(ruta)


# --- Imágenes sueltas ---


def test_pillow_ya_rechaza_una_imagen_suelta_desmedida():
    """Por eso no tienen tope propio. Basta la cabecera: 196 millones de píxeles."""
    with pytest.raises(Image.DecompressionBombError):
        extraccion.ocr_informe(b"P5 14000 14000 255\n")


# --- Configuración ---


@pytest.mark.parametrize("tope", TOPES)
def test_cada_tope_se_cambia_por_variable_de_entorno(monkeypatch, tope):
    """Se leen al cargar el módulo, así que se carga una copia aparte."""

    def copia():
        spec = importlib.util.spec_from_file_location("copia", extraccion.__file__)
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        return modulo

    monkeypatch.setenv(f"EXTRACCION_{tope}", "7")
    assert getattr(copia(), tope) == 7
    monkeypatch.setenv(f"EXTRACCION_{tope}", "0")
    with pytest.raises(ValueError, match=f"EXTRACCION_{tope}"):
        copia()


def test_los_topes_no_cambian_la_version_del_extractor(monkeypatch):
    """Si entraran en ella, cambiar un tope obligaría a releer todo lo ya leído."""
    antes = extraccion.version_extractor()
    for tope in TOPES:
        monkeypatch.setattr(extraccion, tope, 1)
    assert extraccion.version_extractor() == antes
