# Implementation Plan: F83 · Topes de recursos de la lectura

**Branch**: `feat/f83-topes-lectura` | **Date**: 2026-12-22 | **Spec**: [spec.md](spec.md)

## Summary

Todo el cambio está en `adaptadores/extraccion.py`. Cada tope se comprueba antes de gastar la memoria que limita y lanza `TopeSuperado`. `_procesar_fila` ya convierte cualquier excepción de la lectura en `ERROR` con el mensaje genérico, así que `expedientes/` no cambia.

- **PDF (`_pdf_informe`)**: compara `page_count` con el tope al abrir el documento. Con la lista de hojas que irán al OCR, calcula los píxeles de cada una a `DPI` y rechaza el documento antes de leer la primera, en serie o en paralelo (F76).
- **ZIP (`_zip_seguro`)**: descomprime las partes por bloques de 1 MB, sin guardarlos, y corta al pasar el tope. `_leer_informes` lo llama antes de elegir el lector: para `.docx`, `.xlsx`, `.odt` y lo que empiece por la firma de un ZIP. En un `.docx`, solo las partes `.xml`.
- **Configuración**: los cuatro topes se leen al cargar el módulo con `_entero`, la función que ya valida `OCR_PROCESOS`.

## Technical Context

- **Language/Version**: Python 3.13. **Dependencias**: ninguna nueva; `zipfile` de la biblioteca estándar y PyMuPDF.
- **Storage**: sin cambios de modelo ni migraciones. `version_extractor()` no cambia: los topes deciden si un documento se lee, no qué texto sale.
- **Testing**: pytest con PDF, `.docx` y `.xlsx` ficticios armados en la prueba, sin modelos de OCR. La cola con documentos que pasan un tope se prueba con base de datos, en CI.
- **Constraints**: por debajo de los topes, el mismo texto. Contar un `.docx` normal cuesta milisegundos.

## Constitution Check

| Principio | Cómo se cumple |
|---|---|
| I. Determinismo | Los topes son números fijos: el mismo archivo se acepta o se rechaza siempre. Las variables deben ser iguales en los dos equipos, como `OCR_MOTOR`. |
| II. Núcleo puro | Solo cambia el adaptador de extracción, que sigue sin importar Django. |
| III. Pruebas primero | `tests/test_extraccion_limites.py` se escribió y falló antes del código. |
| IV. Privacidad | El error no lleva nombre, ruta ni contenido, y el temporal se borra como siempre. La medición con la muestra privada solo dio recuentos. |
| V. Simplicidad | Una excepción y una función; el resto son comparaciones. Sin dependencias ni cambios en el worker. |
| VI. Seguridad | Valida por contenido, en el servidor, lo que un tercero puede haber preparado. |
| VII. DevSecOps | CI y Quality Gate sin excepciones. |
| VIII. Usabilidad | El documento termina en un estado de error visible, con el mensaje de siempre. |

Sin violaciones.
