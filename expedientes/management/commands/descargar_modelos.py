"""F81: aprovisiona los modelos de OCR y el diccionario es_PE de esta cuenta.

El ERP no descarga nada al leer (constitución VI): este comando se ejecuta en
el despliegue, con la cuenta del worker, y en el CI.
"""

import hashlib
from urllib.request import urlopen

from django.core.management.base import BaseCommand, CommandError

from adaptadores import diccionario
from adaptadores.extraccion import _OCR_FILES, OCR_MODELS

ORIGEN_OCR = (
    "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.4.0/onnx/PP-OCRv5"
)
CARPETA_OCR = {
    "ch_PP-OCRv5_mobile_det.onnx": "det",
    "latin_PP-OCRv5_rec_mobile_infer.onnx": "rec",
}
DICCIONARIO = {
    ".aff": "d966cb748e4a688ed75ec84b50c0835ac438e5325ee4fce703a093794f9cba7e",
    ".dic": "1d810a0a319fee329000538cf4df76621bb71228172558b87490f8b9c19b9d75",
}


def archivos():
    """(destino, url, sha256) de cada recurso."""
    return [
        (OCR_MODELS / nombre, f"{ORIGEN_OCR}/{CARPETA_OCR[nombre]}/{nombre}", sha)
        for nombre, sha in _OCR_FILES.items()
    ] + [
        (diccionario.DIC.with_suffix(ext), diccionario.URL + ext, sha)
        for ext, sha in DICCIONARIO.items()
    ]


def _sha(contenido):
    return hashlib.sha256(contenido).hexdigest()


class Command(BaseCommand):
    help = "Descarga y verifica los modelos de OCR y el diccionario es_PE."

    def handle(self, *args, **options):
        for destino, url, sha in archivos():
            if destino.is_file() and _sha(destino.read_bytes()) == sha:
                self.stdout.write(f"Ya verificado: {destino.name}")
                continue
            # URL fija https del código, no del usuario.
            with urlopen(url, timeout=120) as respuesta:  # noqa: S310
                contenido = respuesta.read()
            if _sha(contenido) != sha:
                raise CommandError(f"SHA-256 distinto del esperado: {destino.name}")
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(contenido)
            self.stdout.write(f"Descargado y verificado: {destino.name}")
