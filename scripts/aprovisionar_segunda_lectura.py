"""F78: descarga y verifica llama.cpp y el modelo del segundo lector.

Se corre una vez en el equipo que lee los documentos, con internet, antes de
encender el interruptor. Todo se verifica contra el SHA-256 del manifiesto
versionado (`adaptadores/segunda_lectura.toml`); un archivo que no coincide no se
usa. Si el manifiesto aún no fija el ejecutable de esta plataforma, descarga el
archivo de la release (tar.gz en Linux), comprueba la huella que publica GitHub y
muestra la huella conjunta que hay que agregar al manifiesto (paso consciente, por
PR).

Uso: python scripts/aprovisionar_segunda_lectura.py <carpeta> [--modelo glm-ocr]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adaptadores import segunda_lectura as lector  # noqa: E402

AGENTE = {"User-Agent": "aprovisionar-segunda-lectura"}
ARCHIVO_LINUX = "llama-{release}-bin-ubuntu-x64.tar.gz"


def _bajar(url: str, destino: Path, sha256: str) -> None:
    if destino.is_file() and lector._sha256(destino) == sha256:
        print(f"ya estaba: {destino.name}")
        return
    if not url.startswith("https://"):
        raise SystemExit(f"Solo se descarga por https: {url}")
    parcial = destino.with_name(destino.name + ".part")
    h = hashlib.sha256()
    pedido = urllib.request.Request(url, headers=AGENTE)  # noqa: S310 solo https, comprobado arriba
    with urllib.request.urlopen(pedido, timeout=120) as r, parcial.open("wb") as f:  # noqa: S310
        while bloque := r.read(1 << 20):
            f.write(bloque)
            h.update(bloque)
    if h.hexdigest() != sha256:
        parcial.unlink()
        raise SystemExit(f"{destino.name}: la huella no coincide; no se usa")
    parcial.replace(destino)
    print(f"ok: {destino.name}")


def _sin_raiz(miembro: tarfile.TarInfo, carpeta: str) -> tarfile.TarInfo | None:
    """Quita la carpeta raíz `llama-<release>/` y aplica el filtro `data`.

    El filtro de la biblioteca estándar rechaza rutas absolutas, `..` y enlaces
    que salen de la carpeta.
    """
    _, _, resto = miembro.name.partition("/")
    return tarfile.data_filter(miembro.replace(name=resto), carpeta) if resto else None


def _extraer(archivo: Path, carpeta: Path) -> None:
    if archivo.suffix != ".zip":
        with tarfile.open(archivo) as t:
            t.extractall(carpeta, filter=_sin_raiz)  # noqa: S202 filtro data en _sin_raiz
        return
    with zipfile.ZipFile(archivo) as z:
        for info in z.infolist():
            nombre = info.filename.replace(chr(92), "/")
            if nombre.startswith("/") or ".." in nombre.split("/") or ":" in nombre:
                raise SystemExit("Entrada insegura en el zip de llama.cpp")
        z.extractall(carpeta)  # noqa: S202 es zipfile; rutas validadas arriba


def _ejecutable(carpeta: Path, manifiesto: dict) -> None:
    release = manifiesto["ejecutable"]["release"]
    destino = carpeta / "llama.cpp" / release
    destino.mkdir(parents=True, exist_ok=True)
    plataforma = lector.plataforma()
    fijado = manifiesto["ejecutable"].get(plataforma)
    nombre = fijado["archivo"] if fijado else ARCHIVO_LINUX.format(release=release)
    url_api = f"https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/{release}"
    pedido = urllib.request.Request(url_api, headers=AGENTE)  # noqa: S310 URL fija https
    with urllib.request.urlopen(pedido, timeout=60) as r:  # noqa: S310
        assets = json.load(r)["assets"]
    asset = next((a for a in assets if a["name"] == nombre), None)
    if asset is None:
        raise SystemExit(f"La release {release} no publica {nombre}")
    publicado = (asset.get("digest") or "").removeprefix("sha256:")
    esperado = fijado["sha256_archivo"] if fijado else publicado
    if len(esperado) != 64 or (fijado and publicado and publicado != esperado):
        raise SystemExit("La huella del zip no coincide con la publicada")
    _bajar(asset["browser_download_url"], destino / nombre, esperado)
    _extraer(destino / nombre, destino)
    huella = lector.huella_ejecutable(destino, manifiesto["ejecutable"]["programa"])
    if not fijado:
        raise SystemExit(
            f"El manifiesto no fija el ejecutable para {plataforma}. Tras revisar, "
            f'agregue [ejecutable.{plataforma}] archivo = "{nombre}", '
            f'sha256_archivo = "{esperado}", huella = "{huella}" y vuelva a correr.'
        )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("carpeta", type=Path)
    parser.add_argument("--modelo", default="paddleocr-vl")
    args = parser.parse_args()
    manifiesto = lector.leer_manifiesto()
    ficha = manifiesto["modelos"][args.modelo]
    _ejecutable(args.carpeta, manifiesto)
    modelos = args.carpeta / "modelos" / ficha["carpeta"]
    modelos.mkdir(parents=True, exist_ok=True)
    base = f"https://huggingface.co/{ficha['repositorio']}/resolve/main"
    for clave in ("modelo", "proyector"):
        _bajar(
            f"{base}/{ficha[clave]}", modelos / ficha[clave], ficha[f"sha256_{clave}"]
        )
    lector.comprobar(args.carpeta, args.modelo)
    print(f"Segundo lector listo: {lector.version(args.modelo)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
