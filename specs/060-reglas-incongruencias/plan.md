# Implementation Plan: F79 · Incongruencias con reglas

**Branch**: `feat/f79-reglas-incongruencias` | **Date**: 2026-12-02 | **Spec**: [spec.md](spec.md)

## Summary

F79 amplía reglas que ya existen y agrega dos. No usa modelos ni dependencias nuevas.

- **Ortografía (`nucleo/ortografia.py`)**: las palabras que están en un nombre propio por lo que las rodea (tratamiento, cargo, razón social, dato del vehículo, dirección) no se señalan, salvo las largas a una letra de una palabra real. La sugerencia exige cercanía (una letra, o dos en palabras de siete o más).
- **Numeración (`_correlativos`)**: `_Numeracion` lleva el estado de la lectura. Se agregan series con cifra y numeración en el mismo párrafo. Cada observación termina con qué falta o se repite.
- **Reparto (`_copropiedad`)**: `_cuotas` lee las letras desde la cuota anterior; `_repartos` agrega listas, varias oraciones y fracciones con dueño.
- **Sumas (`_sumas`) y remisiones (`_remisiones`)**: reglas nuevas por cláusula.
- **Pantalla**: `aviso_de` muestra el detalle de numeración, sumas y remisiones; las observaciones guardadas antes se ven igual.

## Technical Context

- **Language/Version**: Python 3.13. **Dependencias**: las existentes (rapidfuzz).
- **Storage**: sin cambios de modelo ni migraciones. Sube la versión del catálogo.
- **Testing**: pytest con frases ficticias. Medición privada con proyectos autorizados, solo conteos.
- **Constraints**: determinista; núcleo puro (sin `functools`, fuera de la lista blanca).

## Constitution Check

| Principio | Cómo se cumple |
|---|---|
| I. Determinismo | Todo por código, sin modelos. |
| II. Núcleo puro | La lógica va en `nucleo/`; `expedientes/services.py` solo presenta. |
| III. Pruebas primero | `tests/test_reglas_f79.py` se escribió y falló antes del código (44 de 76). |
| IV. Privacidad | Pruebas con datos ficticios; la medición no imprime textos. |
| V. Simplicidad | Sin abstracciones nuevas ni dependencias; `_Numeracion` sustituye el bucle anterior. |
| VII. DevSecOps | Ruff, cobertura y Quality Gate como siempre. |
| VIII. Usabilidad | El aviso dice qué falta o cuánto suma y qué revisar. |

Sin violaciones.
