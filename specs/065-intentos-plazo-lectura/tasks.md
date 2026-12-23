# Tasks: F84 · Intentos y plazo de lectura

Las pruebas van en `tests/test_intentos_plazo.py` y se escriben antes que el código que las hace pasar.

## Preparación

- [x] T001 Spec, plan, tareas y fase F84 en `docs/roadmap.md`.
- [x] T002 [P] Variables `EXPEDIENTES_MAX_INTENTOS` y `EXPEDIENTES_PLAZO_LECTURA` en `config/settings.py`, con su prueba de valores inválidos (FR-004, FR-005, FR-009).

## US1 · El documento que tumba al worker termina en error

- [x] T003 [US1] Pruebas: el intento queda guardado antes de leer; no lo suman el texto reutilizado ni la espera a otro worker; volver a encolar pone la cuenta en 0 (FR-001, FR-002).
- [x] T004 [US1] Pruebas: un documento abandonado vuelve a la cola por debajo del máximo y pasa a `ERROR` al alcanzarlo, sin temporal y con solo el `id` en el registro; una lectura que siempre tumba al worker se intenta 3 veces (FR-003, FR-010, SC-001).
- [x] T008 [US1] `Documento.intentos`, migración `0015` y la migración en `esperados` de `tests/conftest.py`.
- [x] T009 [US1] `expedientes/services.py`: contar al leer, `dejar_en_error`, máximo en `recuperar_documentos_vencidos` y cuenta en 0 en `reencolar`.

## US2 · Una lectura colgada no detiene la cola

- [x] T005 [US2] Pruebas: al vencer el plazo el documento queda en `ERROR`, el principal borra su latido y el worker termina, también sin rol y aunque la base no responda; una lectura dentro del plazo no termina nada, ni durante ni después; cuenta el tiempo de las llamadas nativas y no una suspensión del equipo (FR-005, FR-006).
- [x] T006 [US2] Prueba en un proceso aparte: una llamada nativa que no suelta el intérprete termina el worker (FR-007).
- [x] T007 [US2] Pruebas en un proceso aparte: al terminar el worker cierra un proceso de lectura colgado, y si muere de golpe el proceso de lectura también termina (FR-006, FR-008).
- [x] T010 [US2] `adaptadores/extraccion.py`: `terminar` y el arranque de los procesos de lectura.
- [x] T011 [US2] `procesar_documentos`: vigilar cada lectura.

## Cierre

- [x] T012 [P] README, guía F4, contrato de F81 y las specs que cambian de comportamiento (004 FR-014, 062 FR-003).
- [ ] T013 `ruff`, `makemigrations --check` y la suite completa en el CI con PostgreSQL.
- [ ] T014 El propietario confirma los dos valores (FR-004, FR-005).
- [ ] T015 Despliegue: servidor con `migrate`, después la PC con `EXPEDIENTES_PLAZO_LECTURA=1800`, y comprobar que los procesos de lectura terminan al detener la tarea.

**Orden**: T001–T002 → pruebas de cada historia (T003–T004, T005–T007) → su código (T008–T009, T010–T011) → cierre. US1 y US2 se pueden entregar por separado; US2 usa `dejar_en_error` de T009.
