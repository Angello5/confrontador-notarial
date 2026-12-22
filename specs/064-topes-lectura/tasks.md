# Tasks: F83 · Topes de recursos de la lectura

**Input**: [spec.md](spec.md) y [plan.md](plan.md). **Tests**: primero (principio III).

- [X] T001 Separar los topes del PR #172 del módulo Agente y comprobar si tienen medición: ninguno la traía.
- [X] T002 Medir los cuatro valores con la muestra privada (solo recuentos) y con documentos ficticios; cifras en `spec.md`.
- [X] T003 [US1] Pruebas ficticias de cada tope en `tests/test_extraccion_limites.py`; verlas fallar.
- [X] T004 [US2] Pruebas de lo que debe leerse igual: `.docx` con una imagen pesada, hoja grande con texto digital, `.doc` con un ZIP dentro, `.odt` en XML plano y versión del extractor.
- [X] T005 [US1] Prueba con base de datos en `tests/test_expedientes_worker.py`: la cola deja en `ERROR` lo que pasa un tope y lee el siguiente.
- [X] T006 [US1] Topes de páginas y de píxeles en `_pdf_informe`.
- [X] T007 [US1] Tope de tamaño y razón del ZIP (`_zip_seguro`), contando los bytes que salen.
- [X] T008 [US3] Variables de entorno, con README y `AGENTS.md`.
- [X] T009 Comprobar que `version_extractor()` y el texto de los documentos de siempre son iguales antes y después.
- [X] T010 Ruff en verde y suite local sin fallos nuevos respecto a `main`.
- [ ] T011 Suite completa y Quality Gate, en CI.
- [ ] T012 Confirmar con la notaría los topes de páginas y de píxeles (`[NEEDS CLARIFICATION]` en `spec.md`).
