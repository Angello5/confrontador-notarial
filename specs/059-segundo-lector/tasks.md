# Tareas: F78 · Segundo lector de lecturas dudosas

**Spec**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)

## Fase 1 · Núcleo (US1, pruebas primero)

- [x] T001 [US1] Pruebas de `comparar`: confirmada, normalización, espacios partidos, discrepante con el valor leído, no concluyente, lectura vacía, el valor devuelto siempre sale de la lectura (`tests/test_segunda_lectura.py`)
- [x] T002 [US1] Implementar `comparar` en `nucleo/segunda_lectura.py`
- [x] T003 [US1] Pruebas e implementación de `paginas_del_valor` y `marcar` (solo datos duros, solo páginas dudosas, varias páginas, sin lectura todavía)

## Fase 2 · Adaptador y datos

- [x] T004 Manifiesto `adaptadores/segunda_lectura.toml` con SHA-256 de modelos y ejecutable (Windows y Linux)
- [x] T005 Pruebas e implementación de `adaptadores/segunda_lectura.py`: comprobación de huellas, versión, invocación con tiempo máximo y sin muestreo (subproceso simulado)
- [x] T006 Configuración en `config/settings.py`: `SEGUNDA_LECTURA_ACTIVA` (apagada), carpeta, modelo, hilos, tiempo y páginas máximas
- [x] T007 Modelo `SegundaLectura` y su migración

## Fase 3 · Worker (US1, US2)

- [x] T008 Pruebas e implementación: tras el OCR, las páginas dudosas se guardan como PNG temporales y quedan en espera, solo con el interruptor encendido
- [x] T009 Pruebas e implementación del paso del worker: lee una pendiente, guarda texto y segundos, borra la imagen en `finally`, marca error sin romper la vuelta
- [x] T010 `suprimir_texto_expediente` borra las segundas lecturas; `limpiar_temporales` ya barre los PNG huérfanos de más de 24 h
- [x] T019 Pruebas e implementación: con el resultado listo solo se leen las páginas dudosas de las que sale una observación de dato duro; las demás se borran (constitución, I). Antes se leían todas

## Fase 4 · Presentación (US1, US2)

- [x] T011 Pruebas e implementación: el resultado se anota con las marcas; «Verificar lectura» sin corrección; confirmada con su nota
- [x] T012 `aplicar_correcciones` excluye las correcciones marcadas «Verificar lectura»
- [x] T013 Plantilla: insignia, las dos lecturas, página; aviso «Segunda lectura en curso»; el sondeo recarga al terminar

## Fase 5 · Medición y cierre (US3, US4)

- [x] T014 `scripts/medir_segunda_lectura.py`: cifras agregadas (aciertos, detecciones, falsas alarmas, segundos por página, repetibilidad)
- [x] T015 Comando `verificar_segunda_lectura` (huellas y una lectura de prueba)
- [x] T016 Regresión con el interruptor apagado: la suite pasa sin cambios (CI, 1165 pruebas)
- [x] T017 Documentación: `AGENTS.md`, `docs/roadmap.md`, guía de aprovisionamiento y de prueba en la nube
- [ ] T018 Prueba en la laptop con el modelo real y medición en la nube (privada, fuera del repositorio)
