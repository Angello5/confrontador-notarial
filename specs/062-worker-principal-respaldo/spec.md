# F81 · Worker principal y respaldo

**Fecha**: 2026-12-04
**Estado**: desplegado y verificado el 2026-12-06 en el servidor (respaldo) y la PC (principal), commit `564686f`. Falta la prueba de apagado con la notaría (T015). Procedimiento en [quickstart.md](quickstart.md).
**Alcance**: `expedientes/latido.py`, `expedientes/models.py` (`LatidoWorker`), `expedientes/management/commands/procesar_documentos.py`, `expedientes/management/commands/descargar_modelos.py`, `expedientes/services.py`, `.github/workflows/ci.yml`, README, contrato de configuración, constitución 2.4.0 y pruebas.

## Origen

Hoy un solo worker corre en el Windows Server de la notaría. Una PC del dominio lee los escaneos cinco veces más rápido. El 2026-12-04 el usuario decidió que la PC sea el worker **principal** y que el servidor quede como **respaldo**: solo procesa cuando la PC no está activa. La PC lee y escribe los archivos en carpetas compartidas del servidor, enlazadas en la misma ruta que `EXPEDIENTES_TEMP_DIR` y `EXPEDIENTES_ORIGINALES_DIR` del servidor, porque la base guarda rutas del servidor.

La cola ya admite varios workers (F34): `tomar_pendiente` con `SKIP LOCKED`, `exclusivo()` con locks de PostgreSQL y `recuperar_documentos_vencidos` a los 15 minutos. Dos workers a la vez no se pisan; el respaldo espera para no cargar el servidor, que también atiende la web.

## User Scenarios & Testing

### US1 · La PC procesa y el servidor espera (P1)
Con la PC encendida, los documentos los lee la PC. El servidor no toma documentos, no recupera vencidos, no confronta, no prepara vistas ni corre la capa de sentido. El registro del servidor dice una sola vez «principal activo, respaldo en espera».

### US2 · Si la PC se apaga, el servidor sigue (P1)
Si la PC deja de dar señal de vida durante `WORKER_RESPALDO_ESPERA` segundos (60 por defecto), el servidor procesa la cola y su registro dice «principal sin latido, respaldo procesa». Al volver la PC, el servidor termina el documento que tenga a medias y vuelve a esperar.

### US3 · Saber quién leyó cada documento (P2)
Las métricas de cada documento guardan el equipo y el rol que lo leyó.

### US4 · Aprovisionar los modelos en un equipo nuevo (P2)
`python manage.py descargar_modelos` deja en `~/.cache/notaria-ocr` de la cuenta que lo ejecuta los modelos de OCR y el diccionario `es_PE`, con su SHA-256 verificado.

## Requirements

- **FR-001**: `WORKER_ROL` = `principal` | `respaldo`. Sin definir, el worker se comporta exactamente como antes de F81. Un valor inválido, o un `WORKER_RESPALDO_ESPERA` que no sea un entero ≥ 1, detiene el comando al arrancar con un mensaje que nombra la variable. La validación vive en el comando, no en `settings.py`: la web no depende de ella.
- **FR-002**: `LatidoWorker` guarda el latido del principal: rol (único), equipo (nombre del host) y `actualizado_el`.
- **FR-003**: El principal actualiza su latido cada 10 s desde un hilo con su propia conexión, con la hora de PostgreSQL (`Now()`). Late aunque un documento tarde minutos y, si la base se corta, se reconecta en el latido siguiente. Desde F84, si una lectura pasa de `EXPEDIENTES_PLAZO_LECTURA`, el principal borra su latido y termina (`specs/065-intentos-plazo-lectura/`).
- **FR-004**: Al terminar limpio (fin de la vuelta sin `--continuo`, o Ctrl+C), el principal borra su latido y devuelve a `PENDIENTE` el documento que tenía a medias, para que el respaldo lo tome enseguida. Con un rol definido, lo mismo vale para el respaldo. Un apagado de Windows no es un cierre limpio: ahí actúan la espera del respaldo y `recuperar_documentos_vencidos`.
- **FR-005**: El respaldo, al inicio de cada vuelta y antes de cada `tomar_pendiente()`, comprueba en la base si el latido del principal es más reciente que `WORKER_RESPALDO_ESPERA`. Si lo es, no ejecuta nada de la vuelta y espera. El documento que ya está procesando lo termina.
- **FR-006**: `procesando_el` y `recuperar_documentos_vencidos` usan la hora de PostgreSQL, para que los equipos no dependan de sus relojes.
- **FR-007**: El registro solo anota los cambios de estado del respaldo («principal activo, respaldo en espera» / «principal sin latido, respaldo procesa»), sin datos personales.
- **FR-008**: `documento.metricas` guarda `equipo` (nombre del host) y `rol` (vacío sin `WORKER_ROL`).
- **FR-009**: `descargar_modelos` descarga de las mismas fuentes que usaba el CI, verifica el SHA-256 antes de escribir (si no coincide, falla y no deja el archivo), no repite lo que ya está bien y el CI lo usa.

## Requisitos de seguridad

- **Quién**: el worker corre con una cuenta de servicio sin privilegios en cada equipo; no hay pantallas ni permisos nuevos.
- **Qué datos toca**: el latido guarda solo el rol, el nombre del equipo y una hora. Los registros no llevan datos de documentos.
- **Qué se valida**: `WORKER_ROL` y `WORKER_RESPALDO_ESPERA` al arrancar; el SHA-256 de cada modelo y diccionario antes de escribirlo.
- **Despliegue** (constitución 2.4.0): PostgreSQL limitado por `pg_hba` y firewall al servidor y la PC; carpetas compartidas solo para la cuenta del worker; disco de la PC sin cifrar (constitución 2.5.0); ningún puerto abierto en la PC; mismo commit en los dos equipos.

## Fuera de alcance

- Más de un principal o elegir el principal automáticamente.
- Mostrar en la interfaz qué equipo procesa (la constitución prohíbe términos técnicos como «worker» en pantalla).
