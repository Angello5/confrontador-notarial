"""F78 · Adaptador del segundo lector: huellas, versión e invocación, sin modelo real."""

import hashlib
import subprocess
from pathlib import Path

import pytest

from adaptadores import segunda_lectura as lector


# Salida de llama-cli en un solo turno: menú, eco de la instrucción, respuesta y velocidades.
SALIDA_CLI = (
    "available commands:\n  /exit or Ctrl+C     stop or exit\n\n"
    "Loaded media from 'pagina.png'\n\n> OCR:\n\nALBA ROSA\nLUMARIA ZAFIRO\n\n"
    "[ Prompt: 40.0 t/s | Generation: 30.0 t/s ]\n\n\nExiting...\n"
)


def test_respuesta_toma_solo_lo_que_escribio_el_modelo():
    assert lector.respuesta(SALIDA_CLI, "OCR:") == "ALBA ROSA\nLUMARIA ZAFIRO"


@pytest.mark.parametrize(
    "salida",
    ["ALBA ROSA sin eco ni velocidades", "> OCR:\nALBA ROSA sin velocidades"],
)
def test_respuesta_no_adivina_si_la_salida_no_se_reconoce(salida):
    with pytest.raises(lector.LectorNoDisponible):
        lector.respuesta(salida, "OCR:")


def _sha(contenido: bytes) -> str:
    return hashlib.sha256(contenido).hexdigest()


def _preparar(carpeta: Path) -> dict:
    """Carpeta con archivos ficticios y el manifiesto que los fija."""
    ejecutable = carpeta / "llama.cpp" / "b1"
    ejecutable.mkdir(parents=True)
    programa = ejecutable / (
        "llama-cli.exe" if lector.plataforma() == "windows" else "llama-cli"
    )
    programa.write_bytes(b"programa ficticio")
    (ejecutable / "ggml.dll").write_bytes(b"biblioteca ficticia")
    (ejecutable / "LEEME.txt").write_bytes(b"no cuenta en la huella")
    modelos = carpeta / "modelos" / "ficticio"
    modelos.mkdir(parents=True)
    (modelos / "modelo.gguf").write_bytes(b"pesos ficticios")
    (modelos / "proyector.gguf").write_bytes(b"proyector ficticio")
    manifiesto = {
        "version": "2026-11-30",
        "ejecutable": {"release": "b1", "programa": "llama-cli"},
        "modelos": {
            "ficticio": {
                "carpeta": "ficticio",
                "modelo": "modelo.gguf",
                "sha256_modelo": _sha(b"pesos ficticios"),
                "proyector": "proyector.gguf",
                "sha256_proyector": _sha(b"proyector ficticio"),
                "instruccion": "OCR:",
            }
        },
    }
    manifiesto["ejecutable"][lector.plataforma()] = {
        "huella": lector.huella_ejecutable(ejecutable, "llama-cli")
    }
    return manifiesto


def test_comprobar_acepta_los_archivos_fijados(tmp_path):
    lector.comprobar(tmp_path, "ficticio", _preparar(tmp_path))


def test_comprobar_nombra_el_archivo_que_falta(tmp_path):
    manifiesto = _preparar(tmp_path)
    (tmp_path / "modelos" / "ficticio" / "proyector.gguf").unlink()
    with pytest.raises(lector.LectorNoDisponible, match="proyector.gguf"):
        lector.comprobar(tmp_path, "ficticio", manifiesto)


def test_comprobar_rechaza_un_modelo_alterado(tmp_path):
    manifiesto = _preparar(tmp_path)
    (tmp_path / "modelos" / "ficticio" / "modelo.gguf").write_bytes(b"otro")
    with pytest.raises(lector.LectorNoDisponible, match="huella"):
        lector.comprobar(tmp_path, "ficticio", manifiesto)


@pytest.mark.parametrize(
    "biblioteca",
    # En Linux el cargador usa el nombre con versión (libllama.so.1).
    ["intrusa.dll", "libintrusa.so", "libintrusa.so.1", "libintrusa.so.1.1.0"],
)
def test_comprobar_rechaza_una_biblioteca_agregada(tmp_path, biblioteca):
    manifiesto = _preparar(tmp_path)
    (tmp_path / "llama.cpp" / "b1" / biblioteca).write_bytes(b"x")
    with pytest.raises(lector.LectorNoDisponible, match="ejecutable"):
        lector.comprobar(tmp_path, "ficticio", manifiesto)


def test_comprobar_exige_el_ejecutable_fijado_para_la_plataforma(tmp_path):
    manifiesto = _preparar(tmp_path)
    del manifiesto["ejecutable"][lector.plataforma()]
    with pytest.raises(lector.LectorNoDisponible, match="no fija el ejecutable"):
        lector.comprobar(tmp_path, "ficticio", manifiesto)


def test_la_version_cambia_si_cambia_el_modelo(tmp_path):
    manifiesto = _preparar(tmp_path)
    antes = lector.version("ficticio", manifiesto)
    assert antes == lector.version("ficticio", manifiesto)
    manifiesto["modelos"]["ficticio"]["sha256_modelo"] = _sha(b"otro modelo")
    assert lector.version("ficticio", manifiesto) != antes


def test_la_version_cambia_si_cambia_la_configuracion(tmp_path, monkeypatch):
    """Las lecturas guardadas con otros topes no se reutilizan."""
    manifiesto = _preparar(tmp_path)
    antes = lector.version("ficticio", manifiesto)
    monkeypatch.setattr(lector, "MAXIMO_TOKENS", lector.MAXIMO_TOKENS + 1)
    assert lector.version("ficticio", manifiesto) != antes


def test_el_comando_no_muestrea_y_fija_los_hilos(tmp_path):
    archivos = lector.rutas(tmp_path, "ficticio", _preparar(tmp_path))
    argumentos = lector.comando(archivos, tmp_path / "pagina.png", 4)
    assert "-st" in argumentos
    assert argumentos[argumentos.index("--temp") + 1] == "0"
    assert argumentos[argumentos.index("--top-k") + 1] == "1"
    assert argumentos[argumentos.index("-t") + 1] == "4"
    assert argumentos[argumentos.index("-p") + 1] == "OCR:"
    assert argumentos[argumentos.index("--image") + 1] == str(tmp_path / "pagina.png")


def test_leer_imagen_devuelve_el_texto_del_modelo(tmp_path, monkeypatch):
    manifiesto = _preparar(tmp_path)
    vistos = []

    def correr(argumentos, **opciones):
        vistos.append(opciones)
        return subprocess.CompletedProcess(argumentos, 0, SALIDA_CLI, "")

    monkeypatch.setattr(lector.subprocess, "run", correr)
    texto = lector.leer_imagen(
        tmp_path / "p.png", tmp_path, "ficticio", 2, 30, manifiesto
    )
    assert texto == "ALBA ROSA\nLUMARIA ZAFIRO"
    assert vistos[0]["timeout"] == 30
    assert vistos[0]["stdin"] is subprocess.DEVNULL


def test_leer_imagen_falla_claro_si_se_agota_el_tiempo(tmp_path, monkeypatch):
    manifiesto = _preparar(tmp_path)

    def agotar(argumentos, **opciones):
        raise subprocess.TimeoutExpired(argumentos, opciones["timeout"])

    monkeypatch.setattr(lector.subprocess, "run", agotar)
    with pytest.raises(lector.LectorNoDisponible, match="tiempo"):
        lector.leer_imagen(tmp_path / "p.png", tmp_path, "ficticio", 2, 1, manifiesto)


def test_leer_imagen_falla_claro_si_el_programa_termina_con_error(
    tmp_path, monkeypatch
):
    manifiesto = _preparar(tmp_path)
    monkeypatch.setattr(
        lector.subprocess,
        "run",
        lambda argumentos, **_: subprocess.CompletedProcess(argumentos, 1, "", "x"),
    )
    with pytest.raises(lector.LectorNoDisponible, match="error"):
        lector.leer_imagen(tmp_path / "p.png", tmp_path, "ficticio", 2, 30, manifiesto)


def test_el_manifiesto_del_repositorio_fija_los_dos_modelos():
    datos = lector.leer_manifiesto()
    assert set(datos["modelos"]) == {"paddleocr-vl", "glm-ocr"}
    for ficha in datos["modelos"].values():
        assert len(ficha["sha256_modelo"]) == 64
        assert len(ficha["sha256_proyector"]) == 64
    assert len(datos["ejecutable"]["windows"]["huella"]) == 64


def test_guardar_paginas_dibuja_solo_las_paginas_pedidas_de_un_pdf(tmp_path):
    import pymupdf

    pdf = tmp_path / "escaneo-ficticio.pdf"
    with pymupdf.open() as doc:
        for texto in ("primera", "segunda"):
            doc.new_page().insert_text((72, 72), texto)
        doc.save(pdf)
    imagenes = lector.guardar_paginas(pdf, [2, 5], tmp_path / "salida", "doc")
    assert list(imagenes) == [2]
    assert imagenes[2].read_bytes().startswith(b"\x89PNG")


def test_guardar_paginas_conserva_una_imagen_a_su_tamano(tmp_path):
    import pymupdf

    original = tmp_path / "dni-ficticio.png"
    pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 30), 0).save(original)
    imagenes = lector.guardar_paginas(original, [1], tmp_path / "salida", "img")
    copia = pymupdf.Pixmap(str(imagenes[1]))
    assert (copia.width, copia.height) == (40, 30)
