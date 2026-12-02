# Tasks: F79 · Incongruencias con reglas

**Input**: [spec.md](spec.md) y [plan.md](plan.md). **Tests**: primero (principio III).

- [X] T001 Pruebas ficticias de las cinco historias en `tests/test_reglas_f79.py`; verlas fallar.
- [X] T002 [US1] Nombres propios por contexto y sugerencia cercana en `nucleo/ortografia.py`.
- [X] T003 [US3] Porcentajes en letras desde la cuota anterior (`_cuotas`).
- [X] T004 [US2] Series con cifra y numeración en línea; detalle de qué falta (`_Numeracion`).
- [X] T005 [US3] Reparto en lista, en varias oraciones y en fracciones (`_repartos`).
- [X] T006 [US3] Acciones, aportes y valor nominal (`_sumas_del_capital`).
- [X] T007 [US4] Precio y forma de pago (`_pagos_del_precio`).
- [X] T008 [US5] Cláusula citada que no existe (`_remisiones`).
- [X] T009 Catálogo (versión y reglas `SUMA` y `REMISION`), corrección automática excluida, nombre en pantalla y `aviso_de`.
- [X] T010 Expectativas de `tests/test_reglas_f30.py` con el detalle nuevo (FR-012).
- [X] T011 Ruff y suite sin base de datos en verde.
- [ ] T012 Suite completa con base de datos (1193 en verde en el servidor de la demo, en una base temporal, el 2026-12-02) y Quality Gate, en CI.
- [X] T013 Medición con proyectos autorizados, antes y después; conteos en `spec.md`.
- [ ] T014 Revisar la pantalla de confrontación con una sesión iniciada (principio VIII).
