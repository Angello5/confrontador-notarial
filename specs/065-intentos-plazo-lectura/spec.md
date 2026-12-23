# F84 · Intentos y plazo de lectura

**Fecha**: 2026-12-22
**Estado**: implementado, sin desplegar. El propietario debe confirmar los dos valores marcados `[NEEDS CLARIFICATION]`.
**Alcance**: `expedientes/models.py` (`Documento.intentos`, migración `0015`), `expedientes/services.py`, `expedientes/management/commands/procesar_documentos.py`, `adaptadores/extraccion.py`, `config/settings.py`, README y pruebas.

## Origen

La auditoría del 2026-12-17 encontró dos formas en que un solo documento detiene la lectura sin que nadie se entere:

1. **El documento que tumba al worker.** Si la lectura mata el proceso (un fallo nativo de PyMuPDF o del motor de OCR, falta de memoria), el documento queda en `PROCESANDO`, vuelve a la cola a los 15 minutos y tumba al worker otra vez. Como no se cuentan los intentos, el ciclo no termina y la usuaria lo ve «procesando» para siempre.
2. **La lectura colgada.** Leer un documento no tiene plazo, y el latido del principal (F81) sale de un hilo aparte que sigue latiendo aunque la lectura no avance. El respaldo nunca toma el relevo y la cola se detiene en silencio.

## User Scenarios & Testing

### US1 · El documento que tumba al worker termina en error (P1)

La usuaria deja de ver «procesando» un documento que no se puede leer: pasa a «No se pudo procesar» y puede volver a subirlo.

1. **Given** un documento cuya lectura siempre tumba al worker, **When** se agota el máximo de intentos, **Then** queda en `ERROR` con el mensaje de siempre y no vuelve a la cola.
2. **Given** un documento interrumpido por un apagón, **When** un worker lo recupera, **Then** se lee de nuevo y termina en `LISTO`.

### US2 · Una lectura colgada no detiene la cola (P1)

1. **Given** el principal con una lectura colgada, **When** vence el plazo, **Then** el documento queda en `ERROR`, el latido desaparece, el respaldo toma la cola y el principal vuelve solo en un minuto.
2. **Given** un solo worker, sin rol, con una lectura colgada, **When** vence el plazo, **Then** el documento queda en `ERROR` y el worker, relanzado, sigue con el siguiente.
3. **Given** un documento largo que se lee dentro del plazo, **When** termina, **Then** el resultado es el mismo que antes de F84.

### Casos límite

- **La lectura detiene el proceso entero.** PyMuPDF no deja correr ningún otro hilo mientras dibuja o lee una página. Si se cuelga ahí, el latido se detiene solo y el respaldo toma la cola al minuto (F81), pero el worker tampoco puede marcar el documento. Termina a los 10 minutos y el documento sigue el camino de US1.
- **La base no responde al vencer el plazo.** El worker termina igual. El documento queda en `PROCESANDO` y se recupera como un intento más.
- **Cierre limpio (Ctrl+C).** El documento vuelve a la cola, como en F81. La lectura empezada queda contada, pero el máximo solo se mira al recuperar un documento abandonado: un cierre limpio nunca lo pasa a `ERROR`.
- **El equipo se suspende a mitad de una lectura.** Ese rato cuenta como mucho 10 minutos, para que no agote el plazo de golpe.
- **Un documento con muchas páginas pesadas.** El tiempo que cada llamada nativa retiene el proceso cuenta para el plazo. Marcar el documento puede tardar algo más si la lectura sigue reteniendo el proceso; a los 10 minutos el worker termina igual (FR-007).
- **Alguien termina el worker desde fuera mientras un proceso de lectura está colgado dentro de PyMuPDF.** Ese proceso no puede cerrarse solo y hay que terminarlo a mano. Si se espera al plazo, lo cierra el worker (FR-006).

## Requirements

### Intentos

- **FR-001**: Cada vez que un worker empieza a leer un documento se suma un intento. Se guarda en la base antes de leer, para que quede contado aunque la lectura mate el proceso.
- **FR-002**: No suman intentos la reutilización del texto de un archivo ya leído ni la espera a otro worker que está leyendo el mismo archivo. Un documento que se vuelve a encolar para releerlo (F50, `reextraer_expediente`) empieza la cuenta en 0.
- **FR-003**: Al recuperar un documento abandonado en `PROCESANDO` (`EXPEDIENTES_PROCESSING_TIMEOUT`, 15 minutos), el worker mira sus intentos. Por debajo del máximo, vuelve a `PENDIENTE`, como hasta ahora. Con el máximo alcanzado, pasa a `ERROR` con el mensaje actual («No se pudo procesar el archivo.») y se borra su archivo temporal.
- **FR-004**: El máximo es `EXPEDIENTES_MAX_INTENTOS`, por defecto **3**. `[NEEDS CLARIFICATION: ¿se aceptan 3 intentos?]`

### Plazo

- **FR-005**: La lectura de un documento dura como máximo `EXPEDIENTES_PLAZO_LECTURA` segundos, por defecto **3600** (60 minutos), y se puede fijar en cada equipo. `[NEEDS CLARIFICATION: ¿se aceptan 60 minutos, y 30 en la PC?]`
- **FR-006**: Al vencer el plazo, con cualquier rol o sin él, el documento pasa a `ERROR` con el mismo mensaje. Si el worker es el principal, borra su latido para que el respaldo siga enseguida. Después el worker termina junto con sus procesos de lectura, porque una llamada nativa colgada no se puede cancelar desde dentro. `iniciar.ps1` lo relanza a los 60 segundos.
- **FR-007**: Si una llamada nativa detiene el proceso entero durante 10 minutos, incluido el hilo del latido, el worker termina. El documento queda con ese intento contado y sigue FR-003.
- **FR-008**: Si el worker muere por otra causa, sus procesos de lectura terminan con él. Antes quedaban huérfanos, con hasta 1,7 GB de memoria cada uno, y el worker relanzado abría otros.

### Configuración y registros

- **FR-009**: Las dos variables son enteros mayores que 0. Otro valor detiene el arranque con un mensaje que nombra la variable.
- **FR-010**: El registro (`erp.log`) dice qué documento agotó los intentos o el plazo, solo con su `id`. En FR-007 el programa escribe además su pila (archivos, líneas y funciones, sin valores) en la salida de errores, que la tarea programada no guarda.

### Valores propuestos

| Variable | Propuesta | Por qué |
|---|---|---|
| `EXPEDIENTES_MAX_INTENTOS` | `3` | Con 1, apagar la PC a mitad de una lectura daría un error falso. Con 3 se toleran dos interrupciones ajenas al documento, y el error de un documento que tumba al worker se ve en unos 45 minutos (3 × 15). |
| `EXPEDIENTES_PLAZO_LECTURA` | `3600` | Medido: 13,9 páginas por minuto en el equipo de desarrollo ([F76](../057-lectura-paralela/spec.md)). Un documento de 100 páginas tarda 7 minutos ahí y unos 36 en el servidor, que es cinco veces más lento (F81). 60 minutos cubren unas 165 páginas en el servidor. |
| `EXPEDIENTES_PLAZO_LECTURA` en la PC | `1800` | A 13,9 páginas por minuto cubre unas 415 páginas, y una lectura colgada bloquea la cola la mitad de tiempo. |

Un plazo más corto libera antes la cola, pero corta documentos largos que sí se pueden leer. Uno más largo hace lo contrario.

F83 propone aceptar PDF de hasta 300 páginas. En la PC tardarían unos 22 minutos y caben en el plazo. En el servidor tardarían unos 108 y se cortarían; para cubrirlos el plazo tendría que ser de 2 horas. La propuesta se queda en 60 minutos porque el servidor solo lee cuando la PC no está activa.

## Success Criteria

- **SC-001**: Un documento que tumba al worker en cada lectura queda en `ERROR` después de 3 lecturas, sin intervención.
- **SC-002**: Tras una lectura colgada, el resto de la cola se procesa sin intervención, como mucho un minuto después de vencer el plazo.
- **SC-003**: Los documentos que se leen dentro del plazo dan el mismo texto y el mismo estado: las pruebas anteriores pasan sin cambios.
- **SC-004**: Después de que el worker muere no queda ningún proceso de lectura, salvo el caso límite de quien lo termina desde fuera.

## Requisitos de seguridad

- **Quién**: el worker, con su cuenta de servicio sin privilegios. No hay pantallas ni permisos nuevos.
- **Qué datos toca**: un contador por documento. Los registros llevan solo el `id` (FR-010).
- **Qué se valida**: las dos variables al arrancar (FR-009).
- **Archivos temporales** (constitución, IV): se borran al pasar a `ERROR`. Si la lectura colgada todavía tiene abierto el archivo, Windows no deja borrarlo; lo elimina `limpiar_temporales`, la tarea diaria de huérfanos de más de 24 horas.

## UX

Sin pantallas ni textos nuevos. El documento pasa de «Procesando» a «No se pudo procesar», con el motivo y el botón «Volver a subir» que ya existen (principio VIII, puntos 1 y 9).

## Assumptions

- La velocidad de la PC se toma igual a la del equipo de desarrollo, y la del servidor, cinco veces menor. Ninguna de las dos está medida con el flujo completo. Las métricas de cada documento (`lectura_segundos`, `paginas`, `equipo`) permiten ajustar el plazo después de desplegar.
- El worker se lanza con algo que lo relanza cuando termina: `iniciar.ps1` en la notaría.

## Fuera de alcance

- Un plazo para la confrontación, las vistas en PDF y la capa de sentido.
- **LibreOffice colgado en Windows.** Al vencer su límite propio (2 minutos al leer, 10 al dibujar una vista) se termina `soffice.exe`, y `soffice.bin`, que hace el trabajo, termina solo. Si `soffice.bin` no responde, no termina y la espera sigue. Cuando pasa al leer, lo corta el plazo de F84, aunque `soffice.bin` queda vivo con la copia temporal abierta. Cuando pasa al dibujar una vista, la cola se detiene. Es anterior a F84 y lo corrige el PR #179.
- Decir en pantalla por qué falló un documento.
- Leer siempre en un proceso aparte (ver [plan.md](plan.md), alternativas).
