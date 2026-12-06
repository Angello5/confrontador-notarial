# Implementation Plan: F82 · Numeración automática de Word

**Branch**: `feat/f81-numeracion-word` | **Date**: 2026-12-03 | **Spec**: [spec.md](spec.md)

## Summary

F82 escribe en el texto del `.docx` el número que Word pone a cada párrafo numerado. Cambia la lectura del `.docx`; en las reglas solo se retira FR-013 de F79, que ya no hace falta.

- **Lectura (`adaptadores/extraccion.py`)**: `_listas` lee `word/numbering.xml`: las definiciones, sus niveles y los cambios de cada lista. `_CuentaWord` cuenta los párrafos en orden, como Word: por definición y nivel, con reinicios, valores fijados y subniveles que vuelven a empezar. `_con_numeracion` pone el número en un run al inicio del párrafo, antes de aplicar el «Todo mayúsculas» (F39).
- **Versión (`version_extractor`)**: el `.docx` tiene su propia identidad (`_FORMATO_DOCX`), sin el OCR. Los PDF, las imágenes y los demás formatos conservan la suya y su caché.
- **Relectura (`expedientes/services.py`)**: `_con_otra_version` compara cada documento con la versión de su formato. El borrador `.docx` con original se relee solo (F50); la minuta o el recaudo `.docx` aparece entre los documentos por volver a subir.
- **Regla de numeración (`nucleo/verificar.py`)**: se retira FR-013 de F79 por decisión del usuario (2026-12-06). `_rompe_serie` vuelve a su forma previa y avisa también el salto que llega tras un único número escrito. Sube la versión del catálogo de reglas.

## Technical Context

- **Language/Version**: Python 3.13. **Dependencias**: ninguna nueva; expresiones regulares, como el resto de la lectura del `.docx`.
- **Storage**: sin cambios de modelo ni migraciones. Cambian la versión del extractor del `.docx` y la del catálogo de reglas.
- **Testing**: pytest con `.docx` ficticios armados en la prueba. La cuenta se comparó con LibreOffice 24.2 en documentos ficticios. Medición con proyectos autorizados, solo conteos.
- **Constraints**: determinista; el texto de los demás formatos no cambia.

## Constitution Check

| Principio | Cómo se cumple |
|---|---|
| I. Determinismo | Todo por código, sin modelos. El mismo `.docx` da siempre el mismo texto. |
| II. Núcleo puro | La lectura del `.docx` es un adaptador; en el núcleo solo se retira FR-013, que sigue siendo código puro. |
| III. Pruebas primero | `tests/test_numeracion_word.py` se escribió y falló antes del código (20 de 22). Las 2 pruebas de FR-013 se cambiaron y fallaron antes de retirarlo. |
| IV. Privacidad | Pruebas con documentos ficticios; la medición no imprime textos. La llave del texto guardado sigue incluyendo la versión del extractor. |
| V. Simplicidad | Sin dependencias ni abstracciones nuevas; una clase guarda el estado de la cuenta, como `_Numeracion` en F79. |
| VII. DevSecOps | Ruff, cobertura y Quality Gate como siempre. |
| VIII. Usabilidad | El texto dice lo que se imprime; sin avisos falsos por los números de Word. |

Sin violaciones.
