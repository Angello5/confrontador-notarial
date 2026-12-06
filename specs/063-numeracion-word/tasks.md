# Tasks: F82 · Numeración automática de Word

**Input**: [spec.md](spec.md) y [plan.md](plan.md). **Tests**: primero (principio III).

- [X] T001 Ver cómo numera Word en los borradores de la demo: 455 párrafos con numeración automática en 50 borradores, ninguno por estilo.
- [X] T002 Pruebas ficticias de las tres historias en `tests/test_numeracion_word.py`; verlas fallar (20 de 22).
- [X] T003 [US1] Listas, niveles y formatos de `numbering.xml` (`_listas`, `_numero`).
- [X] T004 [US1] Cuenta como Word: reinicios, valores fijados, listas que continúan y subniveles (`_CuentaWord`).
- [X] T005 [US1] Número al inicio del párrafo, con su separador y su formato; sin párrafos borrados ni cuadros de texto contados dos veces (`_con_numeracion`).
- [X] T006 [US2] Numeración mixta, escrita y automática, sin aviso de `CORRELATIVO`.
- [X] T007 [US3] Versión propia del `.docx` y relectura solo de lo que cambia (`version_extractor`, `_con_otra_version`).
- [X] T008 Comparar la cuenta con LibreOffice 24.2 en documentos ficticios.
- [X] T009 Ruff y suite sin base de datos en verde.
- [X] T010 Suite completa con base de datos y Quality Gate, en CI (1246 en verde, 2026-12-04).
- [X] T011 Medición con los proyectos autorizados de esta PC, antes y después; conteos en `spec.md`.
- [X] T012 Medición con los borradores de la demo, contra la numeración de LibreOffice: 394 de 394 números iguales y en orden; conteos en `spec.md`.
- [ ] T013 Medición privada con el expediente de referencia (`-m local_reference`) donde esté configurado.
- [X] T014 Decidir con T012 si FR-013 de F79 sigue haciendo falta: medido, ya no evita avisos falsos; el usuario decidió retirarlo (2026-12-06).
- [X] T015 Retirar FR-013 (FR-008): las 2 pruebas de un salto tras un único número escrito pasan a esperar el aviso y fallan antes del cambio; `_rompe_serie` vuelve a la forma previa a FR-013 y sube la versión del catálogo.
