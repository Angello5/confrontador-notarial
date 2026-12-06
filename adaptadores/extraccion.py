#!/usr/bin/env python3
"""Extraccion de texto local, sin nube: .docx .doc .pdf .xlsx .txt e imagenes.

  python3 extraer.py Cliente/                 # todo el folder a stdout
  python3 extraer.py foto.jpg                 # una imagen por OCR

El OCR es RapidOCR/onnxruntime en CPU, con PP-OCRv5 latin aprovisionado localmente.

Los PDF se leen por su capa de texto; si no la traen (escaneo) se rasterizan
pagina a pagina y se pasan por el mismo OCR.
"""

import argparse
import atexit
import hashlib
import importlib.metadata
import json
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
from functools import lru_cache
from html import escape, unescape
from pathlib import Path

from nucleo.verificar import IMGS, SEPARADOR_PAGINA
from adaptadores import calidad_ocr
from adaptadores.calidad_ocr import capa_pdf_dudosa

# formatos que abre textutil (macOS) o LibreOffice (Linux)
LEGACY = {".doc", ".rtf", ".odt", ".wordml"}
EXTENSION_DOCX = ".docx"
DOCS = {EXTENSION_DOCX, ".pdf", ".xlsx", ".txt", ".md", ".csv"} | IMGS | LEGACY

CACHE = Path.home() / ".cache" / "notaria-ocr"
OCR_MODELS = CACHE / "models"
SOFFICE = "soffice"
DPI = 200  # resolución inicial; cambios sujetos a medición
# Marca de agua: con 10 o más cajas inclinadas descartadas se relee la página
# dejando solo la tinta (gris < 130). Medido en consultas RENIEC impresas:
# 21–35 cajas con marca y 0–4 sin ella; a 130 la marca desaparece y el texto
# queda (a 160 vuelve parte de la marca).
MARCA_AGUA_MINIMA = 10
UMBRAL_TINTA = 130
# La relectura se acepta si recupera texto: +15–20 % de letras cuando aparecía
# el nombre tapado; con 1 % o menos solo cambiaban letras sueltas.
TEXTO_RECUPERADO = 1.01
# F33: 0,001 % de píxeles oscuros. Una sola línea con un DNI ocupa ~0,03 % y
# un «1» aislado ~0,0016 %: por debajo solo quedan hojas totalmente blancas.
HOJA_BLANCA = 0.00001

_OCR_FILES = {
    "ch_PP-OCRv5_mobile_det.onnx": "4d97c44a20d30a81aad087d6a396b08f786c4635742afc391f6621f5c6ae78ae",
    "latin_PP-OCRv5_rec_mobile_infer.onnx": "b20bd37c168a570f583afbc8cd7925603890efbcdc000a59e22c269d160b5f5a",
}
_OCR_USE_CLS = False

# F76: motor de ejecución y reparto de páginas, por variables de entorno (el
# adaptador no importa Django). Por defecto se lee como antes de F76: la lectura
# rápida se activa en el servidor cuando su medición la aprueba, porque OpenVINO
# cambió 2 letras en 1 de 75 páginas de la muestra privada (principio I).
MOTORES = ("onnxruntime", "openvino")


def motor() -> str:
    valor = os.environ.get("OCR_MOTOR", "").strip().lower() or MOTORES[0]
    if valor not in MOTORES:
        raise ValueError(f"OCR_MOTOR debe ser uno de: {', '.join(MOTORES)}.")
    return valor


def _entero(nombre: str, defecto: int) -> int:
    valor = os.environ.get(nombre, "").strip()
    if not valor:
        return defecto
    if not valor.isdigit() or int(valor) < 1:
        raise ValueError(f"{nombre} debe ser un entero mayor o igual que 1.")
    return int(valor)


def procesos() -> int:
    """Procesos de lectura; con 1 las páginas se leen en serie, como antes de F76."""
    return _entero("OCR_PROCESOS", 1)


def hilos() -> int:
    """Hilos del motor por proceso; 0 deja el valor del motor (lectura en serie).

    Con varios procesos y sin fijar los hilos, cada uno pide todos los núcleos y
    se estorban (medido: 37 s por página).
    """
    return _entero("OCR_HILOS", 1 if procesos() > 1 else 0)


# 1: texto unido en una cadena. 2: una entrada por pagina.
_FORMATO_CACHE = 3
# Forma del texto extraido que no pasa por la cache de OCR (identidad en la base).
# 2: cada fila de tabla de un .docx es una linea (F27).
# 3: el salto manual <w:br/> de un .docx también separa líneas.
# 4: el «Todo mayúsculas» (w:caps) de un .docx se aplica al texto (F39).
# 5: la capa de texto de un PDF se lee por filas, como el OCR (F43).
# 6: la página escaneada con un encabezado digital se lee por OCR (copia literal).
_FORMATO_TEXTO = 6
# F82: desde aquí el .docx tiene su propia forma, porque no pasa por el OCR: un
# cambio en su lectura no obliga a releer los PDF, ni uno en el OCR, el .docx.
# 1: la numeración automática de Word se escribe en el texto (F82).
_FORMATO_DOCX = 1
# Letras y cifras de una capa que es solo encabezado o pie (SUNARP: ~90).
MAX_ENCABEZADO = 400


def version_extractor(nombre: str = "") -> str:
    """Identidad estable de los recursos y opciones que producen el texto de
    ``nombre``; el .docx tiene la suya (F82).

    Incluye la version de rapidocr: los modelos pueden ser los mismos y aun asi
    la libreria cambiar el preproceso o el postproceso, y entonces el texto
    cambia. Si no estuviera en la llave, la cache seguiria devolviendo el texto
    del motor anterior tras una actualizacion. No se incluye onnxruntime: no
    altera el texto y su version sube a menudo, lo que invalidaria la cache sin
    motivo.
    """
    # como el filtro de services (iendswith): Path(".docx").suffix es ""
    if nombre.lower().endswith(EXTENSION_DOCX):
        return _huella({"formato_docx": _FORMATO_DOCX})
    identidad = {
        "modelos": sorted(_OCR_FILES.items()),
        "use_cls": _OCR_USE_CLS,
        "rapidocr": importlib.metadata.version("rapidocr"),
        "formato_texto": _FORMATO_TEXTO,
        "calidad_ocr": calidad_ocr.VERSION,
        "dpi": DPI,
        "formato_cache": _FORMATO_CACHE,
    }
    # F76: el motor entra en la llave solo si no es el anterior, para que la
    # caché ya guardada siga valiendo con onnxruntime. Los procesos y los hilos
    # no cambian el texto y no entran.
    if motor() != "onnxruntime":
        identidad["motor"] = motor()
        identidad[motor()] = importlib.metadata.version(motor())
    return _huella(identidad)


def _huella(identidad: dict) -> str:
    return hashlib.sha256(
        json.dumps(identidad, separators=(",", ":")).encode()
    ).hexdigest()


def _modelos() -> dict:
    """Rutas de los modelos fijados, tras comprobar su SHA-256."""
    paths = {name: OCR_MODELS / name for name in _OCR_FILES}
    for name, path in paths.items():
        if (
            not path.is_file()
            or hashlib.sha256(path.read_bytes()).hexdigest() != _OCR_FILES[name]
        ):
            raise RuntimeError(f"Recurso OCR ausente o inválido: {name}")
    return paths


@lru_cache(maxsize=1)
def _ocr():
    """Carga recursos locales fijados; el proceso no descarga modelos."""
    from rapidocr import RapidOCR

    paths = _modelos()
    params = {
        "Global.use_cls": _OCR_USE_CLS,
        "Global.log_level": "error",
        "Det.model_path": str(paths["ch_PP-OCRv5_mobile_det.onnx"]),
        "Rec.model_path": str(paths["latin_PP-OCRv5_rec_mobile_infer.onnx"]),
    }
    if motor() == "openvino":
        # F76: mismos modelos .onnx, ejecutados por OpenVINO.
        from rapidocr import EngineType

        params["Det.engine_type"] = EngineType.OPENVINO
        params["Rec.engine_type"] = EngineType.OPENVINO
        if hilos():
            params["EngineConfig.openvino.inference_num_threads"] = hilos()
    else:
        # F33: sin reserva, cada lote de líneas de ancho distinto pide y
        # libera memoria; con ella la página real tarda ~18 % menos.
        params["EngineConfig.onnxruntime.enable_cpu_mem_arena"] = True
        if hilos():
            params["EngineConfig.onnxruntime.intra_op_num_threads"] = hilos()
    return RapidOCR(params=params)


def comprobar_motor() -> None:
    """Valida la configuración de lectura sin cargar el motor (F76).

    El worker la llama al arrancar: con varios procesos de lectura, el motor se
    carga en ellos y no en el proceso principal.
    """
    import importlib.util

    procesos(), hilos(), _modelos()
    if importlib.util.find_spec(motor()) is None:
        raise RuntimeError(
            f"OCR_MOTOR={motor()} no está instalado. "
            "Instálelo o use OCR_MOTOR=onnxruntime."
        )


# F76: procesos de lectura. Se crean una vez por worker y cada uno carga su motor.
_GRUPO = None


def cerrar_grupo() -> None:
    global _GRUPO
    if _GRUPO is not None:
        _GRUPO[1].shutdown(wait=False, cancel_futures=True)
        _GRUPO = None


def _grupo():
    global _GRUPO
    clave = (procesos(), motor(), hilos())
    if _GRUPO is not None and _GRUPO[0] != clave:
        cerrar_grupo()
    if _GRUPO is None:
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor

        # Procesos nuevos, no copias del principal: copiar un proceso que ya
        # cargó un motor (hilos incluidos) deja la lectura colgada en Linux.
        _GRUPO = (
            clave,
            ProcessPoolExecutor(
                clave[0],
                mp_context=multiprocessing.get_context("spawn"),
                initializer=_ocr,
            ),
        )
    return _GRUPO[1]


atexit.register(cerrar_grupo)


def _en_grupo(funcion, argumentos):
    """Resultados en el orden de `argumentos`; un proceso muerto descarta el grupo."""
    from concurrent.futures.process import BrokenProcessPool

    try:
        yield from _grupo().map(funcion, *zip(*argumentos))
    except BrokenProcessPool:
        cerrar_grupo()
        raise


def _leer_pagina_pdf(ruta: str, indice: int) -> dict:
    """Rasteriza y lee una página; corre en un proceso de lectura."""
    import pymupdf

    with pymupdf.open(ruta) as doc:
        return ocr_informe(_matriz_pagina(doc[indice].get_pixmap(dpi=DPI)))


def _cacheado(clave: bytes, calcular):
    """Cachea OCR costoso usando también la identidad de sus modelos."""
    # Identificador de caché, no firma ni decisión de seguridad.
    identidad = json.dumps(
        {
            "modelos": _OCR_FILES,
            "use_cls": _OCR_USE_CLS,
            "rapidocr": importlib.metadata.version("rapidocr"),
            # Sube cuando cambia la FORMA de lo que se cachea, no solo el motor.
            # Sin esto, una entrada vieja se devuelve tal cual y el cambio queda
            # inactivo en silencio: paso al guardar paginas en vez de una cadena.
            "formato": _FORMATO_CACHE,
            "extractor": version_extractor(),
        },
        sort_keys=True,
    ).encode()
    f = CACHE / (
        hashlib.sha1(clave + identidad, usedforsecurity=False).hexdigest() + ".json"
    )
    if f.exists():
        return json.loads(f.read_text())
    txt = calcular()
    CACHE.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(txt))
    return txt


def ocr_lineas(fuente, tol: int = 9) -> str:
    """Texto OCR con agrupación por inclinación y reintentos acotados."""
    return ocr_informe(fuente, tol)["texto"]


def _imagen(fuente):
    """Imagen RGB de la fuente, o None si no se puede abrir."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    if hasattr(fuente, "shape"):  # matriz BGR de una página PDF
        return Image.fromarray(fuente[:, :, ::-1])
    try:
        with Image.open(
            fuente if isinstance(fuente, Path) else io.BytesIO(fuente)
        ) as original:
            return ImageOps.exif_transpose(original).convert("RGB")
    except (UnidentifiedImageError, OSError, TypeError):
        return None


def _oscuros(imagen):
    """Fracción de píxeles con gris menor que 200, el criterio de F31."""
    hist = imagen.convert("L").histogram()
    return sum(hist[:200]) / (imagen.width * imagen.height)


def _matriz(imagen):
    """El motor trabaja en BGR; pasarle la matriz evita codificar un PNG."""
    import numpy as np

    return np.ascontiguousarray(np.asarray(imagen)[:, :, ::-1])


def _valor(informe):
    # Una hoja de lado leída en vertical puntúa igual que la horizontal.
    return calidad_ocr.puntuacion(informe) * (0.5 + calidad_ocr.horizontal(informe))


def _sin_marca_de_agua(imagen, motor, informe, tol):
    """Relee la página sin los grises claros de una marca de agua diagonal.

    El detector junta la marca con el texto que cruza en una sola caja
    inclinada y, al descartarla, se pierde también el texto (un «Nombres:» sin
    valor en las consultas RENIEC impresas).
    """
    limpia = imagen.convert("L").point(lambda v: 0 if v < UMBRAL_TINTA else 255)
    try:
        nuevo = calidad_ocr.resumir(motor(_matriz(limpia.convert("RGB"))), tol)
    except (RuntimeError, ValueError, OSError):
        nuevo = None
    # Letras y no _valor: la puntuación topa en 500 letras y pesa la confianza,
    # y una relectura que recupera el nombre baja a veces una centésima. Sin
    # texto recuperado queda la lectura original: binarizar también puede
    # cambiar una letra de un apellido.
    letras = lambda i: sum(c.isalnum() for c in i["texto"])  # noqa: E731
    if (
        nuevo is not None
        and nuevo["cajas_descartadas"] < MARCA_AGUA_MINIMA
        and letras(nuevo) >= letras(informe) * TEXTO_RECUPERADO
    ):
        nuevo["transformacion"] = {"giro": 0, "escala": 1, "umbral": UMBRAL_TINTA}
        informe = nuevo
    informe["intentos"] = 2
    return informe


def ocr_informe(fuente, tol=9, reintentar=True):
    imagen = _imagen(fuente)
    if imagen is not None and _oscuros(imagen) <= HOJA_BLANCA:
        return _informe_nativo("", "ocr", ["pagina_casi_vacia"])
    motor = _ocr()
    informe = calidad_ocr.resumir(
        motor(str(fuente) if isinstance(fuente, Path) else fuente), tol
    )
    if (
        reintentar
        and imagen is not None
        and informe["cajas_descartadas"] >= MARCA_AGUA_MINIMA
    ):
        informe = _sin_marca_de_agua(imagen, motor, informe, tol)
    if (
        not reintentar
        or imagen is None
        or not informe["requiere_revision"]
        or informe["motivos"] == ["confianza_no_disponible"]
        or (
            not {"sin_texto", "lectura_escasa"}.intersection(informe["motivos"])
            and (informe["confianza"] or 0) >= calidad_ocr.CONFIANZA_MINIMA
        )
    ):
        return informe
    # Una hoja prácticamente vacía no necesita repetir el motor.
    if _oscuros(imagen) < 0.001:
        informe["motivos"] = ["pagina_casi_vacia"]
        return informe
    intentos = informe["intentos"]
    for giro in (180, 90, 270):
        candidata = imagen.rotate(giro, expand=True)
        try:
            nuevo = calidad_ocr.resumir(motor(_matriz(candidata)), tol)
        except (RuntimeError, ValueError, OSError):
            informe["motivos"] = list(
                dict.fromkeys(informe["motivos"] + ["reintento_fallido"])
            )
            informe["requiere_revision"] = True
            break
        intentos += 1
        nuevo["transformacion"] = {"giro": giro, "escala": 1}
        nuevo["dimensiones"] = [candidata.width, candidata.height]
        if _valor(nuevo) > _valor(informe) * 1.1:
            # Si ambas lecturas son extensas, una alternativa no elimina la
            # incertidumbre de los números contradictorios. Una lectura vacía o
            # escasa no contradice nada (F33).
            if not {"sin_texto", "lectura_escasa"}.intersection(
                informe["motivos"]
            ) and re.findall(r"\d+", informe["texto"]) != re.findall(
                r"\d+", nuevo["texto"]
            ):
                nuevo["motivos"].append("lecturas_divergentes")
                nuevo["requiere_revision"] = True
            informe = nuevo
        if not informe["requiere_revision"] and calidad_ocr.horizontal(informe) > 0.8:
            break
    informe["intentos"] = intentos
    return informe


def _pdf_paginas(p: Path) -> tuple[str, ...]:
    return tuple(pagina["texto"] for pagina in _pdf_informe(p))


def _filas_pdf(pg, tol=4):
    """Capa de texto por filas, como el OCR (F43).

    En una boleta SUNARP el rótulo y su valor son bloques sueltos y el orden de
    la capa los separa («Placa» lejos de «: AXC000»). Se juntan las líneas de
    la misma altura de izquierda a derecha. El texto en diagonal (marca de
    agua de la consulta) se descarta, como las cajas inclinadas del OCR.
    """
    lineas = sorted(
        ((y0 + y1) / 2, x0, texto)
        for bloque in pg.get_text("dict")["blocks"]
        for linea in bloque.get("lines", ())
        if abs(linea["dir"][1]) < 0.05
        and (texto := "".join(s["text"] for s in linea["spans"]).strip())
        for x0, y0, _, y1 in (linea["bbox"],)
    )
    filas = []
    for y, x, texto in lineas:
        if filas and y - filas[-1][0] <= tol:
            filas[-1][1].append((x, texto))
        else:
            filas.append((y, [(x, texto)]))
    return "\n".join("  ".join(t for _, t in sorted(celdas)) for _, celdas in filas)


def _pdf_informe(p):
    import pymupdf

    with pymupdf.open(p) as doc:
        capas = [pg.get_text() for pg in doc]
        escaneadas = {
            i for i, pg in enumerate(doc) if _escaneo_con_encabezado(pg, capas[i])
        }
        dudosas = [
            i for i, txt in enumerate(capas) if capa_pdf_dudosa(txt) or i in escaneadas
        ]
        if procesos() > 1 and dudosas:
            # F76: cada página escaneada se lee sola, así que el reparto no
            # cambia el resultado; el orden lo da el índice.
            lecturas = _en_grupo(_leer_pagina_pdf, [(str(p), i) for i in dudosas])
        else:
            lecturas = (
                ocr_informe(_matriz_pagina(doc[i].get_pixmap(dpi=DPI))) for i in dudosas
            )
        paginas = []
        for i, pg in enumerate(doc):
            txt = capas[i]
            if i in dudosas:
                print(
                    f"    pagina {i + 1}: lectura dudosa, aplicando OCR",
                    file=sys.stderr,
                )
                informe = _elegir_lectura(txt, next(lecturas), i in escaneadas)
            else:
                informe = _informe_nativo(_filas_pdf(pg), "texto_pdf")
            paginas.append(informe)
    return tuple(paginas)


def _escaneo_con_encabezado(pagina, capa) -> bool:
    """Copia literal de SUNARP: la página es una imagen y la capa de texto solo
    trae el encabezado. Sin OCR, los asientos no se leerían nunca."""
    if sum(c.isalnum() for c in capa) >= MAX_ENCABEZADO:
        return False
    area = abs(pagina.rect)
    return any(
        abs(rect & pagina.rect) >= area * 0.7
        for imagen in pagina.get_images()
        for rect in pagina.get_image_rects(imagen[0])
    )


def _elegir_lectura(txt, informe, escaneada=False):
    """La capa de texto dudosa se conserva si el OCR no la mejora."""
    legibles = sum(c.isalnum() for c in txt)
    recuperados = sum(c.isalnum() for c in informe["texto"])
    if escaneada and recuperados > legibles:
        return informe  # la capa es solo el encabezado; el contenido es la imagen
    if txt.strip() and (
        not informe["texto"].strip()
        or recuperados < legibles * 0.8
        or (
            informe.get("requiere_revision", False)
            # Una lectura dudosa solo sustituye una capa corta si aporta más.
            and (legibles >= 50 or recuperados <= legibles)
        )
    ):
        txt = "".join(
            "\ufffd" if ord(c) < 32 and c not in "\n\r\t\f" else c for c in txt
        )
        return _informe_nativo(txt, "texto_pdf", ["capa_dudosa_sin_mejora"])
    return informe


def _matriz_pagina(pix):
    import numpy as np

    rgb = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)
    return np.ascontiguousarray(rgb[:, :, 2::-1])


def _informe_nativo(texto, metodo, motivos=None):
    return {
        "texto": texto,
        "metodo": metodo,
        "confianza": None,
        "requiere_revision": bool(motivos),
        "motivos": motivos or [],
        "intentos": 0,
        "cajas": [],
    }


def _pdf(p: Path) -> str:
    return SEPARADOR_PAGINA.join(_pdf_paginas(p))


def _xlsx(p: Path) -> str:
    import openpyxl

    wb = openpyxl.load_workbook(p, data_only=True, read_only=True)
    try:
        return "\n".join(
            "  ".join("" if c is None else str(c) for c in fila).rstrip()
            for h in wb.worksheets
            for fila in h.iter_rows(values_only=True)
        )
    finally:
        wb.close()


def _ruta_legacy(p: Path, admitidos=LEGACY) -> Path:
    try:
        p = p.resolve(strict=True)
    except OSError:
        raise ValueError(f"{p.name}: formato legacy inválido") from None
    if not p.is_file() or p.suffix.lower() not in admitidos:
        raise ValueError(f"{p.name}: formato legacy inválido")
    return p


_PERFILES_SOFFICE = {}


def _perfil_soffice() -> Path:
    """Un perfil por proceso: prepararlo cuesta tanto como convertir (F33).

    No guarda texto ni nombres de los documentos; vive junto a la caché OCR y
    se borra al terminar el proceso. LibreOffice bloquea su perfil, por eso no
    se comparte entre procesos.
    """
    clave = (os.getpid(), CACHE)
    if clave not in _PERFILES_SOFFICE:
        perfil = CACHE / f"libreoffice-{os.getpid()}"
        atexit.register(shutil.rmtree, perfil, ignore_errors=True)
        _PERFILES_SOFFICE[clave] = perfil
    perfil = _PERFILES_SOFFICE[clave]
    perfil.parent.mkdir(parents=True, exist_ok=True)
    return perfil


def _soffice(
    p: Path, formato: str, destino: Path, admitidos=LEGACY, timeout=120
) -> Path:
    """Convierte con LibreOffice headless con el perfil del proceso; si falla,
    el perfil se descarta. Los errores no llevan stderr ni rutas.
    F32 admite también .docx al dibujar las páginas del borrador."""
    p = _ruta_legacy(p, admitidos)
    destino = destino.resolve(strict=True)
    perfil = _perfil_soffice()
    try:
        r = subprocess.run(  # noqa: S603 argv sin shell; conversor fijo y ruta como argumento
            [
                SOFFICE,
                f"-env:UserInstallation={perfil.as_uri()}",
                "--headless",
                "--convert-to",
                formato,
                "--outdir",
                str(destino),
                str(p),
            ],
            capture_output=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        shutil.rmtree(perfil, ignore_errors=True)
        raise ValueError(
            f"{p.name}: .doc necesita LibreOffice ({SOFFICE}) en PATH"
        ) from None
    salida = destino / f"{p.stem}.{formato.split(':')[0]}"
    if r.returncode or not salida.is_file():
        shutil.rmtree(perfil, ignore_errors=True)
        raise ValueError(f"{p.name}: LibreOffice no pudo convertirlo")
    return salida


def _legacy(p: Path) -> str:
    """Word 97-2003 y compañía, via textutil en macOS o LibreOffice en Linux. Un
    .doc no es un zip sino un contenedor OLE, asi que python-docx no puede con el."""
    if sys.platform == "darwin":
        p = _ruta_legacy(p)
        r = subprocess.run(  # noqa: S603 argv sin shell; conversor fijo y ruta como argumento
            ["/usr/bin/textutil", "-convert", "txt", "-stdout", str(p)],
            capture_output=True,
            text=True,
        )
        if r.returncode:
            raise ValueError(
                f"{p.name}: textutil no pudo leerlo ({r.stderr.strip()[:80]})"
            )
        txt = r.stdout
    else:
        with tempfile.TemporaryDirectory() as tmp:
            txt = _soffice(p, "txt:Text (encoded):UTF8", Path(tmp)).read_text(
                encoding="utf-8-sig"
            )
    # separan las celdas con tabulador; el resto del codigo espera dos espacios
    return txt.replace("\t", "  ")


# document.xml primero; el resto son encabezados, pies y notas al pie
PARTES_DOCX = re.compile(r"word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml")
RE_TAB = re.compile(r"<w:tab(?:\s[^>]*)?/>")
# mc:AlternateContent guarda el mismo cuadro de texto dos veces (wps moderno y VML
# antiguo). Sin descartar el Fallback, cada nota se lee duplicada.
RE_FALLBACK = re.compile(r"<mc:Fallback>.*?</mc:Fallback>", re.S)
RE_WT = re.compile(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", re.S)
# Un salto manual (Mayús+Intro) separa líneas como un párrafo: sin él, el
# inciso siguiente queda pegado a la línea anterior y su correlativo no se lee.
RE_DOCX_MARCA = re.compile(
    r"</w:p>|<w:br(?=[\s/>])[^>]*>|<w:cr(?=[\s/>])[^>]*>"
    r"|<w:tbl(?=[\s>])|</w:tbl>|</w:tc>|</w:tr>"
)
# F39: «Todo mayúsculas» y versalitas. Word imprime «AVENIDA» aunque se tecleara
# «AvENIDA»; el texto debe decir lo que se imprime.
RE_CAPS = re.compile(r'<w:(?:caps|smallCaps)(?:\s+w:val="([^"]*)")?\s*/>')
RE_ETIQUETA = re.compile(r"<(/?)w:(p|pPr|pStyle|r|rStyle|caps|smallCaps|t)\b([^>]*)>")
RE_VAL = re.compile(r'w:val="([^"]*)"')
# formato anterior de un cambio controlado: no es el que se imprime
RE_CAMBIO_FORMATO = re.compile(r"<w:(rPrChange|pPrChange)\b.*?</w:\1>", re.S)


def _caps(val) -> bool:
    return val is None or val.lower() not in {"0", "false", "off"}


def _val(atributos):
    m = RE_VAL.search(atributos)
    return m[1] if m else None


def _heredado(estilo, propios: dict, base: dict):
    """Caps del estilo o del primero de su cadena basedOn que lo defina."""
    for _ in range(20):  # el tope corta un ciclo
        if estilo is None or propios.get(estilo) is not None:
            return propios.get(estilo)
        estilo = base.get(estilo)
    return None


def _estilos_caps(z) -> tuple[dict, bool]:
    """(caps de cada estilo con su herencia, caps por defecto del documento)."""
    try:
        xml = z.read("word/styles.xml").decode("utf-8", "ignore")
    except KeyError:
        return {}, False
    propios, base = {}, {}
    for m in re.finditer(
        r'<w:style\b[^>]*\bw:styleId="([^"]+)"[^>]*>(.*?)</w:style>', xml, re.S
    ):
        rpr = re.search(r"<w:rPr>.*?</w:rPr>", m[2], re.S)
        caps = rpr and RE_CAPS.search(rpr[0])
        propios[m[1]] = _caps(caps[1]) if caps else None
        if padre := re.search(r'<w:basedOn\s+w:val="([^"]+)"', m[2]):
            base[m[1]] = padre[1]
    defecto = re.search(r"<w:rPrDefault>.*?</w:rPrDefault>", xml, re.S)
    caps = defecto and RE_CAPS.search(defecto[0])
    estilos = {e: _heredado(e, propios, base) for e in propios}
    return estilos, bool(caps and _caps(caps[1]))


def _seguir(pila: dict, cierre: str, nombre: str, atributos: str) -> None:
    """Abre o cierra párrafos («p») y runs («r») y anota su estilo y su caps.

    El fondo de cada pila es el documento y no se saca. El rPr dentro de pPr es
    de la marca de párrafo y no toca el texto.
    """
    if nombre == "pPr":
        pila["ppr"] += -1 if cierre else 1
    elif nombre in ("p", "r"):
        abiertos = pila[nombre]
        if cierre:
            del abiertos[max(1, len(abiertos) - 1) :]
        elif not atributos.endswith("/"):
            abiertos.append({})
    elif nombre == "pStyle":
        pila["p"][-1]["estilo"] = _val(atributos)
    elif pila["ppr"]:
        return
    elif nombre == "rStyle":
        pila["r"][-1]["estilo"] = _val(atributos)
    else:  # caps o smallCaps
        pila["r"][-1]["caps"] = _caps(_val(atributos))


def _caps_efectivo(pila: dict, estilos: dict, defecto: bool) -> bool:
    """Formato directo del run, su estilo de carácter, el del párrafo o el defecto."""
    run, parrafo = pila["r"][-1], pila["p"][-1]
    for caps in (
        run.get("caps"),
        estilos.get(run.get("estilo")),
        estilos.get(parrafo.get("estilo")),
    ):
        if caps is not None:
            return caps
    return defecto


def _con_mayusculas(xml: str, estilos: dict, defecto: bool) -> str:
    """Pone en mayúsculas el texto de cada run que Word imprime así.

    Pilas: un cuadro de texto anida párrafos y runs dentro de otro run.
    ponytail: sin el XOR de propiedades alternables entre estilos de Word.
    """
    xml = RE_CAMBIO_FORMATO.sub("", xml)
    partes, desde, pila = [], 0, {"p": [{}], "r": [{}], "ppr": 0}
    for m in RE_ETIQUETA.finditer(xml):
        cierre, nombre, atributos = m.groups()
        if nombre != "t":
            _seguir(pila, cierre, nombre, atributos)
        elif not cierre and not atributos.endswith("/"):
            fin = xml.find("</w:t>", m.end())
            texto = xml[m.end() : fin]
            if texto != texto.upper() and _caps_efectivo(pila, estilos, defecto):
                partes += [
                    xml[desde : m.end()],
                    escape(unescape(texto).upper(), quote=False),
                ]
                desde = fin
    return "".join(partes) + xml[desde:]


# F82: numeración automática de Word. El número no está en el texto del párrafo:
# Word lo calcula al imprimir con word/numbering.xml. Cada lista (w:num) usa una
# definición (w:abstractNum) de hasta nueve niveles. Word cuenta por definición,
# y una lista vuelve a empezar la primera vez que aparece si lo pide
# (w:startOverride: «Reiniciar en 1», «Establecer valor de numeración»).
RE_PPR = re.compile(r"<w:pPr>(.*?)</w:pPr>", re.S)
RE_LISTA = re.compile(r'<w:num\b[^>]*\bw:numId="(\d+)"[^>]*>(.*?)</w:num>', re.S)
RE_DEFINICION = re.compile(
    r'<w:abstractNum\b[^>]*\bw:abstractNumId="(\d+)"[^>]*>(.*?)</w:abstractNum>', re.S
)
RE_NIVEL = re.compile(r'<w:lvl\b[^>]*\bw:ilvl="(\d)"[^>]*>(.*?)</w:lvl>', re.S)
RE_CAMBIO_NIVEL = re.compile(
    r'<w:lvlOverride\b[^>]*\bw:ilvl="(\d)"[^>]*>(.*?)</w:lvlOverride>', re.S
)
RE_LEGAL = re.compile(r'<w:isLgl\b(?:[^>]*?\bw:val="([^"]*)")?')
# párrafo borrado o movido con control de cambios: Word no lo imprime ni lo cuenta
RE_MARCA_QUITADA = re.compile(r"<w:(?:del|moveFrom)\b")
RE_CIFRA = re.compile(r"%([1-9])")
_ROMANOS = (
    (1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"),
    (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"),
)  # fmt: skip
# la tabulación tras el número se lee con dos espacios, como RE_TAB
_SEPARADORES = {"space": " ", "nothing": ""}


def _romano(n: int) -> str:
    letras = ""
    for valor, simbolo in _ROMANOS:
        veces, n = divmod(n, valor)
        letras += simbolo * veces
    return letras


def _letra(n: int) -> str:
    """Tras la «z», Word sigue con «aa», «bb»…"""
    return chr(ord("a") + (n - 1) % 26) * ((n - 1) // 26 + 1) if n > 0 else ""


# Las viñetas y los demás formatos (ordinales en letras, otros alfabetos) no se
# escriben, como antes de F82.
_FORMATOS = {
    "decimal": str,
    "decimalZero": lambda n: f"{n:02d}",
    "lowerLetter": _letra,
    "upperLetter": lambda n: _letra(n).upper(),
    "lowerRoman": _romano,
    "upperRoman": lambda n: _romano(n).upper(),
}


def _atributo(xml: str, etiqueta: str, defecto=None):
    """w:val del primer elemento ``etiqueta`` de ``xml``."""
    m = re.search(rf'<w:{etiqueta}\b[^>]*?\bw:val="([^"]*)"', xml)
    return unescape(m[1]) if m else defecto


def _cifras(valor, defecto=0) -> int:
    return int(valor) if valor and valor.isdigit() else defecto


def _nivel_de_lista(xml: str) -> dict:
    legal = RE_LEGAL.search(xml)
    letra = re.search(r"<w:rPr>(.*?)</w:rPr>", xml, re.S)
    return {
        "inicio": _cifras(_atributo(xml, "start")),
        "formato": _atributo(xml, "numFmt", "decimal"),
        "texto": _atributo(xml, "lvlText", ""),
        "separador": _SEPARADORES.get(_atributo(xml, "suff"), "  "),
        "legal": bool(legal and _caps(legal[1])),
        "reinicio": _atributo(xml, "lvlRestart"),
        "letra": letra[1] if letra else "",
    }


def _listas(z) -> dict:
    """{numId: (definición, {nivel: datos del nivel}, {nivel: reinicio})}."""
    try:
        xml = z.read("word/numbering.xml").decode("utf-8", "ignore")
    except KeyError:
        return {}
    definiciones = {
        m[1]: {int(n[1]): _nivel_de_lista(n[2]) for n in RE_NIVEL.finditer(m[2])}
        for m in RE_DEFINICION.finditer(xml)
    }
    listas = {}
    for m in RE_LISTA.finditer(xml):
        definicion = _atributo(m[2], "abstractNumId")
        if definicion not in definiciones:
            continue
        niveles, reinicios = dict(definiciones[definicion]), {}
        for cambio in RE_CAMBIO_NIVEL.finditer(m[2]):
            nivel = int(cambio[1])
            if (valor := _atributo(cambio[2], "startOverride", "")).isdigit():
                reinicios[nivel] = int(valor)
            if propio := RE_NIVEL.search(cambio[2]):
                niveles[nivel] = _nivel_de_lista(propio[2])
        listas[m[1]] = (definicion, niveles, reinicios)
    return listas


def _numero(nivel: dict, niveles: dict, valores: list) -> str:
    """El número como lo imprime Word, o "" si no lleva cifras ni letras."""
    if nivel["formato"] not in _FORMATOS:
        return ""
    texto, partes, desde = nivel["texto"], [], 0
    for m in RE_CIFRA.finditer(texto):
        otro = int(m[1]) - 1
        formato = "decimal" if nivel["legal"] else niveles.get(otro, {}).get("formato")
        if formato not in _FORMATOS:
            return ""
        partes += [texto[desde : m.start()], _FORMATOS[formato](valores[otro])]
        desde = m.end()
    return "".join(partes) + texto[desde:]


class _CuentaWord:
    """Cuenta los párrafos numerados de una parte del .docx como lo hace Word."""

    def __init__(self, listas: dict):
        self.listas, self.cuenta, self.usadas = listas, {}, set()

    def _contar(self, num: str, nivel: int) -> list[int]:
        """Valor de cada nivel de la lista tras contar este párrafo."""
        definicion, niveles, reinicios = self.listas[num]
        if num not in self.usadas:
            self.usadas.add(num)
            for otro in reinicios:
                self.cuenta.pop((definicion, otro), None)

        def inicio(otro):
            return reinicios.get(otro, niveles.get(otro, {}).get("inicio", 0))

        clave = (definicion, nivel)
        self.cuenta[clave] = (
            self.cuenta[clave] + 1 if clave in self.cuenta else inicio(nivel)
        )
        for otro in range(nivel + 1, 9):
            # w:lvlRestart: el subnivel vuelve a empezar tras un nivel menor a
            # ese número; con 0, nunca
            reinicio = niveles.get(otro, {}).get("reinicio")
            if reinicio is None or nivel < _cifras(reinicio, 9):
                self.cuenta.pop((definicion, otro), None)
        return [self.cuenta.get((definicion, otro), inicio(otro)) for otro in range(9)]

    def run(self, ppr: str) -> str:
        """Run con el número del párrafo de ``ppr`` y su separador, o ""."""
        num = _atributo(ppr, "numId")
        if num not in self.listas or RE_MARCA_QUITADA.search(ppr):
            return ""
        nivel = _cifras(_atributo(ppr, "ilvl"))
        valores = self._contar(num, nivel)
        niveles = self.listas[num][1]
        if nivel not in niveles or not (
            numero := _numero(niveles[nivel], niveles, valores)
        ):
            return ""
        # el número lleva el formato de la marca de párrafo y el de su nivel
        marca = re.search(r"<w:rPr>(.*?)</w:rPr>", ppr, re.S)
        letra = (marca[1] if marca else "") + niveles[nivel]["letra"]
        texto = escape(numero + niveles[nivel]["separador"], quote=False)
        return (
            f'<w:r><w:rPr>{letra}</w:rPr><w:t xml:space="preserve">{texto}</w:t></w:r>'
        )


def _con_numeracion(xml: str, listas: dict) -> str:
    """F82: pone al inicio de cada párrafo numerado el número que imprime Word."""
    if not listas:
        return xml
    cuenta, partes, desde = _CuentaWord(listas), [], 0
    for m in RE_PPR.finditer(xml):
        if run := cuenta.run(m[1]):
            partes += [xml[desde : m.end()], run]
            desde = m.end()
    return "".join(partes) + xml[desde:]


def _docx(p: Path) -> str:
    """Se lee el XML en crudo y no con python-docx porque `document.paragraphs`
    no entra a los cuadros de texto (w:txbxContent) ni a los encabezados. En este
    caso real ahi vivia una nota al notario con una errata («CONSTACIA») que se
    perdia entera."""
    import zipfile

    lineas = []
    with zipfile.ZipFile(p) as z:
        estilos, defecto = _estilos_caps(z)
        listas = _listas(z)
        nombres = sorted(
            (n for n in z.namelist() if PARTES_DOCX.fullmatch(n)),
            key=lambda n: (n != "word/document.xml", n),
        )
        for n in nombres:
            # sin la copia de los cuadros de texto ni el formato anterior a un
            # cambio controlado, que Word no imprime ni cuenta al numerar
            xml = z.read(n).decode("utf-8", "ignore")
            xml = RE_FALLBACK.sub("", RE_CAMBIO_FORMATO.sub("", xml))
            xml = _con_mayusculas(_con_numeracion(xml, listas), estilos, defecto)
            xml = RE_TAB.sub("<w:t>  </w:t>", xml)
            # F27: dentro de una tabla, cada fila es una linea con sus celdas
            # separadas por dos espacios, como ocr_lineas; una tabla anidada se
            # aplana dentro de su celda. Fuera de tablas, un parrafo por linea.
            # El texto antes de otra marca (un cuadro de texto con tabla dentro
            # de un parrafo) sigue en el parrafo hasta su </w:p>.
            nivel, inicio, t, celda, celdas = 0, 0, "", [], []
            for m in RE_DOCX_MARCA.finditer(xml):
                # el grupo opcional exige espacio tras "w:t": sin eso <w:tab .../>
                # entra como si abriera un <w:t> y se arrastra el XML crudo
                t += unescape("".join(RE_WT.findall(xml, inicio, m.start())))
                inicio = m.end()
                marca = m.group()
                if marca == "</w:p>" or marca.startswith(("<w:br", "<w:cr")):
                    if t.strip():
                        (celda if nivel else lineas).append(t)
                    t = ""
                elif marca == "</w:tbl>":
                    nivel -= 1
                elif marca.startswith("<w:tbl"):
                    nivel += 1
                elif nivel == 1 and marca == "</w:tc>":
                    celdas.append(" ".join(celda))
                    celda = []
                elif nivel == 1 and marca == "</w:tr>":
                    if fila := "  ".join(c for c in celdas if c.strip()):
                        lineas.append(fila)
                    celdas = []
    return "\n".join(lineas)


def leer(p: Path) -> str:
    """Texto plano de cualquier formato soportado. Cachea lo que pasa por OCR."""
    return leer_con_calidad(p)["texto"]


def leer_paginas(p: Path) -> tuple[str, ...]:
    """Devuelve una página lógica por elemento y conserva el cache de OCR."""
    return tuple(pagina["texto"] for pagina in _leer_informes(p))


def leer_con_calidad(p: Path) -> dict:
    paginas = _leer_informes(p)
    return {
        "texto": SEPARADOR_PAGINA.join(pagina["texto"] for pagina in paginas),
        "calidad": {
            "version": calidad_ocr.VERSION,
            "paginas": [
                {"pagina": i, **{k: v for k, v in pagina.items() if k != "texto"}}
                for i, pagina in enumerate(paginas, 1)
            ],
        },
    }


def _leer_imagen(p: Path) -> dict:
    # F76: con procesos de lectura, este proceso no carga otra copia del motor.
    if procesos() > 1:
        return next(_en_grupo(ocr_informe, [(p,)]))
    return ocr_informe(p)


def _leer_informes(p):
    s = p.suffix.lower()
    p = p.resolve(strict=True)
    if s == EXTENSION_DOCX:
        return (_informe_nativo(_docx(p), "texto_nativo"),)
    if s in LEGACY:
        return (_informe_nativo(_legacy(p), "texto_nativo"),)
    if s == ".xlsx":
        return (_informe_nativo(_xlsx(p), "texto_nativo"),)
    if s == ".pdf":
        paginas = _cacheado(p.read_bytes(), lambda: list(_pdf_informe(p)))
        if isinstance(paginas, str):
            paginas = [paginas]
        return tuple(
            _informe_nativo(pg, "historico", ["calidad_no_disponible"])
            if isinstance(pg, str)
            else pg
            for pg in paginas
        )
    if s in IMGS:
        pagina = _cacheado(p.read_bytes(), lambda: _leer_imagen(p))
        if isinstance(pagina, str):
            pagina = _informe_nativo(pagina, "historico", ["calidad_no_disponible"])
        return (pagina,)
    if s in {".xls", ".ppt"}:
        raise ValueError(f"{p.name}: formato binario antiguo, guardalo como .{s[1:]}x")
    texto = p.read_text(encoding="utf-8", errors="replace")
    return (
        _informe_nativo(
            texto, "texto_nativo", ["caracteres_invalidos"] if "\ufffd" in texto else []
        ),
    )


def archivos(rutas: list[str]) -> list[Path]:
    """Expande carpetas y conserva solo los formatos de documentos admitidos."""
    return [
        archivo
        for ruta in rutas
        for archivo in (
            sorted(x for x in Path(ruta).rglob("*") if x.suffix.lower() in DOCS)
            if Path(ruta).is_dir()
            else [Path(ruta)]
        )
    ]


def recolectar(rutas: list[str]) -> dict[str, str]:
    """Nombre de archivo -> texto, recorriendo carpetas."""
    out = {}
    for archivo in archivos(rutas):
        print(f"  leyendo {archivo.name}", file=sys.stderr)
        out[archivo.name] = leer(archivo)
    return out


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("rutas", nargs="+", help="archivos o carpetas")
    ap.add_argument("--json", action="store_true", help="salida {archivo: texto}")
    a = ap.parse_args()

    textos = recolectar(a.rutas)
    if a.json:
        print(json.dumps(textos, ensure_ascii=False, indent=2))
    else:
        for nombre, txt in textos.items():
            print(f"\n===== {nombre} =====\n{txt}")
    return 0 if textos else 1


if __name__ == "__main__":
    sys.exit(main())
