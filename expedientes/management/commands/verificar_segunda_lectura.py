"""F78: comprueba el segundo lector en este equipo con una tarjeta ficticia."""

import tempfile
from pathlib import Path
from time import perf_counter

import pymupdf
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from adaptadores import segunda_lectura as lector
from nucleo.segunda_lectura import CONFIRMADA, comparar

# Datos ficticios: rótulos y valores como en un DNI, nada real.
_TARJETA = (
    (20, 30, 10, "REPUBLICA DEL PERU"),
    (20, 48, 8, "DOCUMENTO NACIONAL DE IDENTIDAD"),
    (20, 75, 7, "Apellidos"),
    (20, 90, 11, "LUMARIA ZAFIRO"),
    (20, 110, 7, "Prenombres"),
    (20, 125, 11, "ALBA ROSA"),
    (200, 190, 10, "CUI 90000011 - 5"),
)
_ESPERADOS = ("ALBA ROSA LUMARIA ZAFIRO", "90000011")


class Command(BaseCommand):
    help = "Verifica huellas y hace una lectura de prueba del segundo lector."

    def add_arguments(self, parser):
        parser.add_argument("--modelo", default=settings.SEGUNDA_LECTURA_MODELO)

    def handle(self, *args, **options):
        modelo = options["modelo"]
        carpeta = settings.SEGUNDA_LECTURA_DIR
        try:
            lector.comprobar(carpeta, modelo)
        except lector.LectorNoDisponible as exc:
            raise CommandError(f"Segundo lector no disponible: {exc}") from exc
        with tempfile.TemporaryDirectory() as temporal:
            imagen = Path(temporal) / "tarjeta-ficticia.png"
            with pymupdf.open() as doc:
                pagina = doc.new_page(width=340, height=215)
                for x, y, tamano, texto in _TARJETA:
                    pagina.insert_text((x, y), texto, fontsize=tamano)
                pagina.get_pixmap(dpi=lector.DPI_IMAGEN).save(imagen)
            inicio = perf_counter()
            try:
                texto = lector.leer_imagen(
                    imagen,
                    carpeta,
                    modelo,
                    settings.SEGUNDA_LECTURA_HILOS,
                    settings.SEGUNDA_LECTURA_TIEMPO,
                )
            except lector.LectorNoDisponible as exc:
                raise CommandError(f"La lectura de prueba falló: {exc}") from exc
            segundos = perf_counter() - inicio
        leidos = sum(
            comparar(valor, texto)["resultado"] == CONFIRMADA for valor in _ESPERADOS
        )
        self.stdout.write(
            f"Segundo lector {lector.version(modelo)}: huellas correctas; "
            f"tarjeta de prueba leída en {segundos:.1f} s; "
            f"{leidos} de {len(_ESPERADOS)} datos confirmados."
        )
        if leidos != len(_ESPERADOS):
            raise CommandError("El segundo lector no leyó bien la tarjeta de prueba.")
