"""LibreOffice colgado: el límite se cumple y no queda nada vivo (ficticio).

``soffice`` es un lanzador: el trabajo lo hace otro proceso, ``soffice.bin``, que
hereda sus tuberías. El sustituto hace lo mismo y se cuelga con el documento y el
perfil abiertos. En Windows, un archivo abierto no se puede borrar.
"""

import os
import select
import socket
import subprocess
import sys
import time
from contextlib import suppress

import pytest

from adaptadores import extraccion

_LIBREOFFICE_COLGADO = """
import socket, subprocess, sys
from pathlib import Path

if sys.argv[1] != "trabajo":
    trabajo = [sys.executable, __file__, "trabajo", *sys.argv[1:]]
    sys.exit(subprocess.call(trabajo, close_fds=False))  # hereda las tuberías
puerto, perfil, documento = sys.argv[2], sys.argv[3], sys.argv[-1]
perfil = Path.from_uri(perfil.removeprefix("-env:UserInstallation="))
perfil.mkdir(parents=True)
with (
    open(perfil / ".lock", "w"),
    open(documento),
    socket.create_connection(("127.0.0.1", int(puerto)), timeout=60) as prueba,
):
    prueba.recv(1)  # colgado: la prueba nunca le escribe
"""


@pytest.fixture
def colgado(tmp_path, monkeypatch):
    """Lanzadores del sustituto, cada uno con la conexión del proceso que trabaja."""
    monkeypatch.setattr(extraccion, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(extraccion, "_PERFILES_SOFFICE", {})
    monkeypatch.setattr(extraccion.atexit, "register", lambda *_a, **_k: None)
    guion = tmp_path / "soffice_ficticio.py"
    guion.write_text(_LIBREOFFICE_COLGADO, encoding="utf-8")
    popen, lanzados = subprocess.Popen, []
    with socket.create_server(("127.0.0.1", 0)) as servidor:
        puerto = str(servidor.getsockname()[1])

        def lanzar(argv, **opciones):
            if argv[0] != extraccion.SOFFICE:
                return popen(argv, **opciones)
            lanzador = popen([sys.executable, guion, puerto, *argv[1:]], **opciones)
            # El límite empieza a contar con el documento ya abierto. Con un tiempo de
            # espera en accept, _soffice tomaría el TimeoutError por un fallo suyo.
            assert select.select([servidor], [], [], 30)[0], "el sustituto no arrancó"
            lanzados.append((lanzador, servidor.accept()[0]))
            return lanzador

        monkeypatch.setattr(subprocess, "Popen", lanzar)
        yield lanzados
    for _, conexion in lanzados:
        conexion.close()  # si alguno sigue vivo, termina


def _convertir(tmp_path):
    """Convierte un documento ficticio con un límite de medio segundo."""
    documento = tmp_path / "ficticio.rtf"
    documento.write_text("{\\rtf1 DOCUMENTO FICTICIO}")
    inicio = time.monotonic()
    with pytest.raises(ValueError) as error:
        extraccion._soffice(documento, "txt", tmp_path, timeout=0.5)
    # Sin cumplir el límite, esperaría los 60 s que aguanta el sustituto.
    assert time.monotonic() - inicio < 30
    assert (
        str(error.value) == "ficticio.rtf: .doc necesita LibreOffice (soffice) en PATH"
    )
    return documento


def test_al_vencer_el_limite_no_queda_nada_vivo(tmp_path, colgado):
    documento = _convertir(tmp_path)
    documento.unlink()
    assert not list((tmp_path / "cache").iterdir())  # el perfil se descarta
    ((_, conexion),) = colgado
    conexion.settimeout(10)
    with suppress(ConnectionResetError):  # el sistema la corta al morir el proceso
        assert conexion.recv(1) == b""


def test_el_limite_se_cumple_aunque_falle_el_cierre(tmp_path, colgado, monkeypatch):
    def fallar(*_args, **_kwargs):
        raise OSError

    monkeypatch.setattr(subprocess, "run", fallar)  # taskkill, en Windows
    monkeypatch.setattr(os, "killpg", fallar, raising=False)  # en Linux
    _convertir(tmp_path)
    ((lanzador, _),) = colgado
    assert lanzador.wait(10)  # termina al menos el lanzador
