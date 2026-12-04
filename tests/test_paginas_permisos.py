"""La vista del borrador hereda los permisos de su carpeta (ficticio).

En Windows, desde Python 3.13, la carpeta de ``TemporaryDirectory`` es privada
de la cuenta que la crea; un archivo movido desde ella la conserva y la web (otra
cuenta) no puede leerlo. Aquí se reproduce con los bits de modo de POSIX.
"""

import os
import stat

import pytest

from adaptadores import paginas


@pytest.mark.skipif(os.name == "nt", reason="los bits de modo no aplican en Windows")
def test_la_vista_toma_los_permisos_de_su_carpeta(tmp_path, monkeypatch):
    def soffice(_original, _formato, carpeta, **_kwargs):
        salida = carpeta / "vista.pdf"
        fd = os.open(salida, os.O_WRONLY | os.O_CREAT, 0o600)  # privado, como en 3.13
        os.write(fd, b"%PDF ficticio")
        os.close(fd)
        return salida

    monkeypatch.setattr(paginas, "_soffice", soffice)
    referencia = tmp_path / "referencia"
    referencia.write_bytes(b"")

    destino = paginas.a_pdf(tmp_path / "ficticio.docx", tmp_path / "vista.pdf")

    modo = stat.S_IMODE
    assert modo(destino.stat().st_mode) == modo(referencia.stat().st_mode)
    assert destino.read_bytes() == b"%PDF ficticio"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["referencia", "vista.pdf"]


@pytest.mark.skipif(
    os.name == "nt", reason="crear enlaces exige privilegios en Windows"
)
def test_no_pisa_un_enlace_puesto_en_su_lugar(tmp_path, monkeypatch):
    def soffice(_original, _formato, carpeta, **_kwargs):
        salida = carpeta / "vista.pdf"
        salida.write_bytes(b"%PDF ficticio")
        carpeta.with_suffix(".parcial").symlink_to(tmp_path / "ajeno")
        return salida

    monkeypatch.setattr(paginas, "_soffice", soffice)

    with pytest.raises(FileExistsError):
        paginas.a_pdf(tmp_path / "ficticio.docx", tmp_path / "vista.pdf")

    assert not (tmp_path / "ajeno").exists()
    assert not (tmp_path / "vista.pdf").exists()
