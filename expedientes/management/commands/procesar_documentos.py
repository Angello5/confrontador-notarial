import logging
from contextlib import suppress
from time import sleep

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connections

from adaptadores import extraccion
from expedientes import latido
from expedientes.models import Documento
from expedientes.sentido import analizar_pendientes
from expedientes.services import (
    confrontar_automaticamente,
    preparar_vistas,
    procesar_documento,
    recuperar_documentos_vencidos,
    releer_borradores_desactualizados,
    tomar_pendiente,
)

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Procesa los documentos pendientes de extracción."

    def add_arguments(self, parser):
        parser.add_argument(
            "--continuo",
            action="store_true",
            help="Mantiene el proceso activo y reutiliza modelos.",
        )

    def handle(self, *args, **options):
        try:
            # F76: sin motor o con valores inválidos no se toma ningún documento.
            extraccion.comprobar_motor()
            # F81: rol y espera inválidos también detienen el arranque.
            self.rol = latido.rol()
            self.espera = latido.espera() if self.rol else None
        except (RuntimeError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        self.en_curso, self.esperando = None, None
        parar = latido.latir_en_segundo_plano() if self.rol == "principal" else None
        try:
            while True:
                try:
                    self.procesar_vuelta()
                except DatabaseError:
                    if not options["continuo"]:
                        raise
                    # F63: la base se reinició o cortó la conexión. Se descarta la
                    # conexión rota y la próxima vuelta abre otra.
                    self.stderr.write(
                        "Sin conexión con la base de datos; se reintenta."
                    )
                    with suppress(DatabaseError):
                        connections.close_all()
                if not options["continuo"]:
                    break
                sleep(2)
        except KeyboardInterrupt:
            return
        finally:
            self.cerrar(parar)

    def cerrar(self, parar):
        """F81: al terminar limpio, el respaldo puede seguir enseguida."""
        if not self.rol:
            return
        with suppress(DatabaseError):
            if self.en_curso:
                Documento.objects.filter(
                    pk=self.en_curso, estado=Documento.PROCESANDO
                ).update(estado=Documento.PENDIENTE, procesando_el=None)
            if parar:
                parar()
                latido.vencer()

    def en_espera(self):
        """F81: el respaldo no hace nada mientras el principal late."""
        if self.rol != "respaldo":
            return False
        activo = latido.principal_activo(self.espera)
        if activo != self.esperando:
            logger.info(
                "principal activo, respaldo en espera"
                if activo
                else "principal sin latido, respaldo procesa"
            )
            self.esperando = activo
        return activo

    def procesar_vuelta(self):
        if self.en_espera():
            return
        recuperar_documentos_vencidos()
        releer_borradores_desactualizados()
        procesados = 0
        diferidos = []
        confrontar_automaticamente(limite=1)
        preparar_vistas(limite=1)
        while not self.en_espera() and (
            documento := (
                tomar_pendiente(excluir=diferidos) if diferidos else tomar_pendiente()
            )
        ):
            self.en_curso = documento.pk
            resultado = procesar_documento(documento)
            self.en_curso = None
            if resultado is None:
                diferidos.append(documento.pk)
            else:
                procesados += 1
            confrontar_automaticamente(limite=1)
            preparar_vistas(limite=1)
        if self.esperando:
            return  # F81: el principal volvió; él termina la vuelta
        self.stdout.write(f"Documentos procesados: {procesados}")
        confrontar_automaticamente()
        preparar_vistas()
        # F61: después de las reglas, una corrida por vuelta (la capa de sentido
        # tarda más y no debe frenar la lectura de documentos).
        analizar_pendientes(limite=1)
