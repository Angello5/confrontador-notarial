# Implementation Plan: F84 · Intentos y plazo de lectura

**Branch**: `feat/f84-intentos-plazo-lectura` | **Date**: 2026-12-22 | **Spec**: [spec.md](spec.md)

## Summary

Un contador en `Documento` se incrementa justo antes de leer. `recuperar_documentos_vencidos`, que ya decide qué hacer con un documento abandonado, lo pasa a `ERROR` cuando se agotan los intentos. En el comando `procesar_documentos`, un hilo vigila cada lectura: al vencer el plazo marca el documento, borra el latido y termina el proceso, que `iniciar.ps1` relanza. Los procesos de lectura terminan si muere el worker que los creó.

## Technical Context

**Language/Version**: Python 3.13, Django 5.2.

**Primary Dependencies**: las existentes. Biblioteca estándar: `faulthandler`, `multiprocessing`, `signal`, `threading`.

**Storage**: PostgreSQL 17. Una columna nueva, `Documento.intentos`, migración `0015`.

**Testing**: `pytest` con base real (`transaction=True` donde hay otro hilo). Las pruebas que terminan un proceso lo hacen en un proceso aparte, sin base ni modelos.

**Target Platform**: Windows Server (respaldo) y una PC Windows del dominio (principal); Linux en desarrollo y CI.

**Constraints**: sin dependencias nuevas; sin cambiar la lectura ni su resultado.

## Constitution Check

| Principio | Cumplimiento |
|---|---|
| I. Determinismo | No cambia la lectura ni ninguna regla. Un documento que termina dentro del plazo da el mismo texto. |
| II. Núcleo puro | El núcleo no cambia. |
| III. Pruebas primero | Cada requisito tiene su prueba, escrita antes del código (tasks T003–T007). |
| IV. Privacidad | Los temporales se borran al pasar a `ERROR`; si Windows no deja, los borra la tarea diaria. Los registros llevan solo el `id` del documento. |
| V. Simplicidad | Un campo, un hilo por lectura y funciones cortas. La cola sigue siendo la tabla `Documento`. |
| VI. Seguridad | Sin permisos ni pantallas nuevas. Las dos variables se validan al arrancar. |
| VII. DevSecOps | CI y Quality Gate sin excepciones. |
| VIII. Usabilidad | El documento deja de mostrarse «Procesando» sin fin y usa el mensaje de error y el botón que ya existen. |

## Decisiones

- **El intento se cuenta al empezar a leer, no al tomar el documento.** Así no hay que devolver intentos cuando otro worker está leyendo el mismo archivo o cuando el texto ya existe.
- **El máximo se mira al recuperar.** Es el único camino por el que vuelve a la cola un documento que tumbó al worker.
- **`db_default=0` en la columna.** El servidor migra antes de actualizar el código (F81). Sin un valor en la base, una versión anterior que inserte un documento fallaría, y la web lo mostraría como «duplicado».
- **Al vencer el plazo, el documento va directo a `ERROR`.** Repetir una lectura que ya consumió el plazo entero bloquearía la cola otras dos veces.
- **El worker termina, no solo la lectura.** Python no puede cancelar una llamada nativa colgada. Ya hay quien lo relanza.
- **`os.kill(os.getpid(), SIGTERM)`.** En Windows equivale a `TerminateProcess`: termina sin ejecutar el cierre de las bibliotecas nativas, que podría esperar al hilo colgado.
- **El principal cierra antes sus procesos de lectura.** Con varios procesos (F76), PyMuPDF dibuja dentro de ellos; uno colgado ahí no puede cerrarse solo.
- **`faulthandler` para el proceso detenido entero (FR-007).** Su temporizador es un hilo de C que no necesita al intérprete. El hilo que vigila lo renueva en cada vuelta: si deja de renovarlo 10 minutos, el proceso termina. Las llamadas nativas más largas medidas: 1 segundo al dibujar una página normal y 38 al leer una hoja ficticia con un millón de letras.
- **El plazo mide el tiempo real, en tramos de 10 segundos que cuentan como mucho 10 minutos.** Un tramo se alarga mientras una llamada nativa retiene el proceso, y ese tiempo tiene que contar. El máximo por tramo evita que suspender el equipo agote el plazo de golpe.

## Comprobado en Windows

| Experimento | Resultado |
|---|---|
| Terminar a la fuerza un proceso con dos procesos de lectura | Los dos siguen vivos 3 segundos después: hace falta FR-008 |
| Una llamada nativa que no suelta el intérprete | El hilo del latido se detiene y `faulthandler` termina el proceso igual |
| Una espera colgada en un proceso de lectura | Cerrar los procesos y terminar funciona; no queda ninguno |
| `get_pixmap` de 1,05 s con un latido cada 20 ms | El latido se detiene 0,61 s: PyMuPDF no suelta el intérprete |
| `page.get_text()` de una hoja ficticia con texto repetido | Detiene a los demás hilos durante toda la llamada: 6 s con medio millón de letras y 38 s con un millón (archivo de 2,7 KB) |
| Un plazo de 2 s con llamadas nativas seguidas de 0,5 s que no sueltan el intérprete | Contando esperas venció a los 10,8 s; midiendo el tiempo, a los 2,0 s |
| Un documento con muchas llamadas nativas seguidas, con workers reales y los tiempos a escala | Con llamadas equivalentes a 1, 7 y 37 s, el plazo lo deja en `ERROR` al primer intento. Con llamadas de unos 7 minutos, lo cierra el temporizador (FR-007) y gasta los 3 intentos |
| Borrar un PDF que la lectura tiene abierto | Windows lo rechaza (error 32): lo borra `limpiar_temporales` |

## Alternativas descartadas

- **Leer siempre en un proceso aparte y cerrarlo al vencer el plazo.** El worker no moriría nunca, pero cambia toda la vía de lectura, añade un proceso más con el motor cargado y anida grupos de procesos cuando `OCR_PROCESOS` es mayor que 1. Es la opción a revisar si estos fallos resultan frecuentes.
- **Solo dejar de latir.** El respaldo tomaría la cola, pero el documento seguiría en `PROCESANDO`, porque el proceso colgado conserva su bloqueo. Sin respaldo, la cola seguiría detenida.
- **`timeout` en `_en_grupo`.** Cubre los procesos de lectura, pero no la lectura en serie ni lo que hace el proceso principal.
- **Plazo por página.** Detecta antes una lectura colgada, pero exige guardar el avance por página, que está pendiente de decisión (`docs/ocr-tiempos-2026-10-02.md`).
