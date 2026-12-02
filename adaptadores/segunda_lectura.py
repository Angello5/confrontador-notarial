"""F78 · Segundo lector: un modelo de visión local vuelve a leer una página dudosa.

llama.cpp (``llama-cli`` en un solo turno) corre como subproceso, igual que LibreOffice: sin
red ni servidor. El ejecutable, el modelo y su proyector de visión se verifican
contra el SHA-256 del manifiesto antes de usarlos. Sin muestreo y con hilos
fijos, la misma imagen da la misma lectura en el mismo equipo (constitución, I).
"""

import hashlib
import os
import subprocess
import tomllib
from pathlib import Path

MANIFIESTO = Path(__file__).with_name("segunda_lectura.toml")
# Una hoja llena de texto no cabía en 1536 tokens: se cortaba el final.
CONTEXTO = 8192
MAXIMO_TOKENS = 3072
DPI_IMAGEN = 200  # la misma resolución con que lee el OCR
_BIBLIOTECAS = {".dll", ".so"}


class LectorNoDisponible(RuntimeError):
    """Falta un archivo, alguno no coincide con su huella o la lectura falló."""


def guardar_paginas(
    documento: Path, paginas, destino: Path, prefijo: str
) -> dict[int, Path]:
    """PNG temporal de cada página pedida (desde 1); omite las que no existen.

    Un PDF se dibuja a la resolución del OCR; una imagen se guarda a su tamaño.
    Quien llama borra los PNG cuando termina (constitución, IV).
    """
    import pymupdf

    destino.mkdir(parents=True, exist_ok=True)
    imagenes = {}
    with pymupdf.open(documento) as doc:
        for numero in paginas:
            if not 1 <= numero <= doc.page_count:
                continue
            ruta = destino / f"{prefijo}-{numero}.png"
            if doc.is_pdf:
                doc[numero - 1].get_pixmap(dpi=DPI_IMAGEN).save(ruta)
            else:
                pymupdf.Pixmap(str(documento)).save(ruta)
            imagenes[numero] = ruta
    return imagenes


def leer_manifiesto(ruta=MANIFIESTO) -> dict:
    return tomllib.loads(Path(ruta).read_text(encoding="utf-8"))


def plataforma() -> str:
    return "windows" if os.name == "nt" else "linux"


def _sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def _programa(carpeta_ejecutable: Path, nombre: str) -> Path:
    return carpeta_ejecutable / (
        f"{nombre}.exe" if plataforma() == "windows" else nombre
    )


def huella_ejecutable(carpeta_ejecutable: Path, nombre: str) -> str:
    """SHA-256 de «nombre:sha256» del programa y sus bibliotecas, por nombre.

    Cuenta también los nombres con versión de Linux (``libllama.so.1.1.0``).
    """
    programa = _programa(carpeta_ejecutable, nombre)
    archivos = sorted(
        ruta
        for ruta in carpeta_ejecutable.iterdir()
        if ruta.is_file()
        and (
            ruta.name == programa.name
            or not _BIBLIOTECAS.isdisjoint(s.lower() for s in ruta.suffixes)
        )
    )
    lineas = "".join(f"{ruta.name}:{_sha256(ruta)}\n" for ruta in archivos)
    return hashlib.sha256(lineas.encode()).hexdigest()


def rutas(carpeta: Path, modelo: str, manifiesto: dict | None = None) -> dict:
    datos = leer_manifiesto() if manifiesto is None else manifiesto
    if modelo not in datos["modelos"]:
        raise LectorNoDisponible(f"Modelo desconocido: {modelo}")
    ficha = datos["modelos"][modelo]
    ejecutable = Path(carpeta) / "llama.cpp" / datos["ejecutable"]["release"]
    modelos = Path(carpeta) / "modelos" / ficha["carpeta"]
    return {
        "ejecutable": ejecutable,
        "programa": _programa(ejecutable, datos["ejecutable"]["programa"]),
        "modelo": modelos / ficha["modelo"],
        "proyector": modelos / ficha["proyector"],
        "instruccion": ficha["instruccion"],
    }


def comprobar(carpeta: Path, modelo: str, manifiesto: dict | None = None) -> None:
    """Falla con un mensaje claro si falta un archivo o no coincide su huella."""
    datos = leer_manifiesto() if manifiesto is None else manifiesto
    archivos = rutas(carpeta, modelo, datos)
    ficha = datos["modelos"][modelo]
    for clave in ("modelo", "proyector"):
        ruta = archivos[clave]
        if not ruta.is_file():
            raise LectorNoDisponible(f"Falta el archivo {ruta.name}")
        if _sha256(ruta) != ficha[f"sha256_{clave}"]:
            raise LectorNoDisponible(f"{ruta.name} no coincide con su huella")
    esperado = datos["ejecutable"].get(plataforma(), {}).get("huella")
    if not esperado:
        raise LectorNoDisponible(
            f"El manifiesto no fija el ejecutable para {plataforma()}"
        )
    if not archivos["programa"].is_file():
        raise LectorNoDisponible(f"Falta el programa {archivos['programa'].name}")
    nombre = datos["ejecutable"]["programa"]
    if huella_ejecutable(archivos["ejecutable"], nombre) != esperado:
        raise LectorNoDisponible("El ejecutable no coincide con su huella")


def version(modelo: str, manifiesto: dict | None = None) -> str:
    """Versión registrada en cada lectura: modelo, archivos, plataforma y topes."""
    datos = leer_manifiesto() if manifiesto is None else manifiesto
    ficha = datos["modelos"][modelo]
    identidad = "|".join(
        (
            modelo,
            ficha["sha256_modelo"],
            ficha["sha256_proyector"],
            ficha["instruccion"],
            datos["ejecutable"]["release"],
            datos["ejecutable"].get(plataforma(), {}).get("huella", ""),
            f"{CONTEXTO}/{MAXIMO_TOKENS}/{DPI_IMAGEN}",
        )
    )
    return f"{modelo}+{hashlib.sha256(identidad.encode()).hexdigest()[:16]}"


def comando(archivos: dict, imagen: Path, hilos: int) -> list[str]:
    """Un solo turno, sin muestreo (temperatura 0, un candidato) y con hilos fijos."""
    return [
        str(archivos["programa"]),
        "-m",
        str(archivos["modelo"]),
        "--mmproj",
        str(archivos["proyector"]),
        "--image",
        str(imagen),
        "-p",
        archivos["instruccion"],
        "-st",
        "--temp",
        "0",
        "--top-k",
        "1",
        "--seed",
        "0",
        "-t",
        str(hilos),
        "-c",
        str(CONTEXTO),
        "-n",
        str(MAXIMO_TOKENS),
        "--log-disable",
    ]


def respuesta(salida: str, instruccion: str) -> str:
    """La respuesta del modelo dentro de la salida de ``llama-cli``.

    Va entre la línea que repite la instrucción («> OCR:») y la de velocidades
    («[ Prompt: …»). Sin esas marcas la salida no se reconoce: no se adivina.
    """
    lineas = salida.splitlines()
    eco = f"> {instruccion}".strip()
    inicio = next(
        (i for i in range(len(lineas) - 1, -1, -1) if lineas[i].strip() == eco), None
    )
    if inicio is None:
        raise LectorNoDisponible("La salida del segundo lector no se reconoce")
    cuerpo = []
    for linea in lineas[inicio + 1 :]:
        if linea.startswith("[ Prompt:"):
            return "\n".join(cuerpo).strip()
        cuerpo.append(linea)
    raise LectorNoDisponible("La salida del segundo lector quedó incompleta")


def leer_imagen(
    imagen: Path,
    carpeta: Path,
    modelo: str,
    hilos: int,
    tiempo: int,
    manifiesto: dict | None = None,
) -> str:
    """Texto que el modelo lee en la imagen. No guarda nada ni usa la red."""
    archivos = rutas(carpeta, modelo, manifiesto)
    try:
        r = subprocess.run(  # noqa: S603 argv sin shell; ejecutable verificado por huella
            comando(archivos, Path(imagen), hilos),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=tiempo,
            check=False,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as exc:
        raise LectorNoDisponible("La segunda lectura superó su tiempo máximo") from exc
    except OSError as exc:
        raise LectorNoDisponible("No se pudo iniciar el segundo lector") from exc
    if r.returncode:
        raise LectorNoDisponible("El segundo lector terminó con error")
    return respuesta(r.stdout, archivos["instruccion"])
