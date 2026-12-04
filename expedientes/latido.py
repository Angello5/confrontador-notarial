"""F81: worker principal y respaldo.

El principal late cada ``INTERVALO`` segundos desde un hilo con su propia
conexión. El respaldo solo procesa si ese latido es más viejo que
``WORKER_RESPALDO_ESPERA``. Todas las horas son de PostgreSQL.
"""

import os
import socket
import threading
from contextlib import suppress
from datetime import timedelta

from django.db import Error, connection
from django.db.models.functions import Now

from adaptadores.extraccion import _entero
from expedientes.models import LatidoWorker

ROLES = ("principal", "respaldo")
INTERVALO = 10


def rol() -> str:
    """Rol del worker; vacío sin ``WORKER_ROL`` (comportamiento anterior a F81)."""
    valor = os.environ.get("WORKER_ROL", "").strip().lower()
    if valor and valor not in ROLES:
        raise ValueError(f"WORKER_ROL debe ser uno de: {', '.join(ROLES)}.")
    return valor


def espera() -> int:
    return _entero("WORKER_RESPALDO_ESPERA", 60)


def latir():
    equipo = socket.gethostname()
    if not LatidoWorker.objects.filter(rol="principal").update(
        equipo=equipo, actualizado_el=Now()
    ):
        LatidoWorker.objects.create(
            rol="principal", equipo=equipo, actualizado_el=Now()
        )


def vencer():
    LatidoWorker.objects.filter(rol="principal").delete()


def principal_activo(segundos: int) -> bool:
    return LatidoWorker.objects.filter(
        rol="principal", actualizado_el__gt=Now() - timedelta(seconds=segundos)
    ).exists()


def latir_en_segundo_plano():
    """Arranca el hilo del latido y devuelve la función que lo detiene."""
    parada = threading.Event()

    def bucle():
        try:
            while True:
                try:
                    latir()
                except Error:
                    # La base se cortó: se descarta la conexión y el próximo
                    # latido abre otra.
                    with suppress(Error):
                        connection.close()
                if parada.wait(INTERVALO):
                    return
        finally:
            connection.close()

    hilo = threading.Thread(target=bucle, name="latido-worker", daemon=True)
    hilo.start()

    def parar():
        parada.set()
        hilo.join()

    return parar
