# Tasks: F81 · Worker principal y respaldo

- [x] T001 Constitución 2.4.0, spec, plan, contrato y fase F81 en el roadmap.
- [x] T002 [P] Prueba: el respaldo espera mientras hay latido (no toma, no recupera, no confronta).
- [x] T003 [P] Prueba: el respaldo toma la cola con el latido vencido.
- [x] T004 [P] Prueba: sin `WORKER_ROL` funciona como antes y no escribe latido.
- [x] T005 [P] Prueba: el principal late durante un procesamiento largo y borra su latido al terminar.
- [x] T006 [P] Prueba: Ctrl+C devuelve el documento a medias a pendiente.
- [x] T007 [P] Prueba: el latido sigue tras un corte de la base.
- [x] T008 [P] Prueba: `WORKER_ROL` y `WORKER_RESPALDO_ESPERA` inválidos detienen el arranque.
- [x] T009 [P] Prueba: métricas con equipo y rol; `descargar_modelos` con SHA incorrecto y con archivo ya válido.
- [x] T010 `LatidoWorker` y migración `0014`.
- [x] T011 `expedientes/latido.py` y cambios en `procesar_documentos`.
- [x] T012 `Now()` en `tomar_pendiente` y `recuperar_documentos_vencidos`; `equipo` y `rol` en métricas.
- [x] T013 `descargar_modelos` y CI usándolo.
- [x] T014 README y contrato de F76 («un worker por equipo»).
- [ ] T015 Instalación en el servidor y en la PC (hecha y verificada el 2026-12-06, [quickstart.md](quickstart.md)) y prueba de apagado con la notaría (pendiente).
