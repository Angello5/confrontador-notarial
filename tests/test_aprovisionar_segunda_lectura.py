"""F78: en Linux el ejecutable llega como tar.gz con una carpeta raíz."""

import io
import tarfile

import pytest

from scripts import aprovisionar_segunda_lectura as aprovisionar


def _tar(ruta, archivos):
    with tarfile.open(ruta, "w:gz") as t:
        raiz = tarfile.TarInfo("llama-b1")
        raiz.type = tarfile.DIRTYPE
        t.addfile(raiz)
        for nombre, datos in archivos.items():
            info = tarfile.TarInfo(f"llama-b1/{nombre}")
            info.size = len(datos)
            t.addfile(info, io.BytesIO(datos))


def test_linux_usa_el_tar_gz_de_la_release():
    assert aprovisionar.ARCHIVO_LINUX.format(release="b12868") == (
        "llama-b12868-bin-ubuntu-x64.tar.gz"
    )


def test_el_tar_gz_se_extrae_sin_su_carpeta_raiz(tmp_path):
    archivo = tmp_path / "llama-b1-bin-ubuntu-x64.tar.gz"
    _tar(archivo, {"llama-cli": b"programa", "libllama.so": b"biblioteca"})
    destino = tmp_path / "b1"
    destino.mkdir()

    aprovisionar._extraer(archivo, destino)

    assert (destino / "llama-cli").read_bytes() == b"programa"
    assert (destino / "libllama.so").read_bytes() == b"biblioteca"
    assert not (destino / "llama-b1").exists()


def test_solo_descarga_por_https(tmp_path):
    destino = tmp_path / "modelo.gguf"

    with pytest.raises(SystemExit, match="https"):
        aprovisionar._bajar("http://ejemplo.invalid/modelo.gguf", destino, "0" * 64)

    assert list(tmp_path.iterdir()) == []


def test_el_tar_gz_no_escribe_fuera_de_la_carpeta(tmp_path):
    archivo = tmp_path / "malo.tar.gz"
    _tar(archivo, {"../fuera": b"x"})
    destino = tmp_path / "b1"
    destino.mkdir()

    with pytest.raises(tarfile.FilterError):
        aprovisionar._extraer(archivo, destino)

    assert not (tmp_path / "fuera").exists()
