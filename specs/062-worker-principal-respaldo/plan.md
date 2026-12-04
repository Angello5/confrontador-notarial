# Implementation Plan: F81 · Worker principal y respaldo

**Branch**: `feat/worker-principal-respaldo` | **Date**: 2026-12-04 | **Spec**: [spec.md](spec.md)

## Summary

Un módulo pequeño (`expedientes/latido.py`) lee las dos variables, guarda y consulta el latido y lo mantiene vivo desde un hilo. El comando `procesar_documentos` lo usa: el principal late, el respaldo comprueba el latido antes de cada vuelta y antes de cada documento. Todas las horas se toman de PostgreSQL. Un comando nuevo, `descargar_modelos`, reemplaza el script del CI.

## Technical Context

**Language/Version**: Python 3.13, Django 5.2.

**Primary Dependencies**: las existentes. Biblioteca estándar: `threading`, `socket`, `urllib.request`, `hashlib`, `logging`.

**Storage**: PostgreSQL 17. Una tabla nueva (`LatidoWorker`), migración `0014`.

**Testing**: `pytest` con base real (`transaction=True` donde hay otro hilo), sin red ni datos reales.

**Target Platform**: Windows Server (respaldo) y una PC Windows del dominio (principal), los dos con la tarea programada de F8.

**Constraints**: sin `WORKER_ROL`, comportamiento idéntico al anterior; sin dependencias nuevas.

## Constitution Check

| Principio | Cumplimiento |
|---|---|
| I. Determinismo | No cambia ninguna regla ni la lectura. Los dos equipos usan el mismo `OCR_MOTOR` y la misma capa de sentido (constitución 2.4.0), y cada documento registra qué equipo lo leyó. |
| II. Núcleo puro | El núcleo no cambia; todo vive en el worker y en `expedientes/`. |
| III. Pruebas primero | Cada requisito tiene su prueba (tasks T002–T009), escrita antes del código. |
| IV. Privacidad | El latido guarda rol, nombre del equipo y hora. Los registros no llevan datos de documentos. El texto queda en los equipos del ERP (2.4.0). |
| V. Simplicidad | Un módulo de funciones y un hilo; sin clases base ni colas externas. El SHA-256 de los modelos se reutiliza de `_OCR_FILES`. |
| VI. Seguridad | Sin permisos ni pantallas nuevas. Descargas verificadas por SHA-256 antes de escribir. Conexión de la PC limitada por `pg_hba` y firewall (despliegue). |
| VII. DevSecOps | CI y Quality Gate sin excepciones; el CI aprovisiona con el mismo comando que los equipos. |
| VIII. Usabilidad | Sin cambios de interfaz. |

**Enmienda**: requiere la constitución 2.4.0, incluida en este PR (principios I y IV y restricción «Equipos del ERP y workers»).

## Decisiones

- **El latido se borra al cerrar** en lugar de marcarse con una hora vieja: un registro ausente y uno vencido significan lo mismo para el respaldo.
- **El documento a medias vuelve a `PENDIENTE`** solo con un rol definido, para no cambiar el worker de hoy.
- **`procesando_el` con `Now()`**: dos líneas; evita depender de la sincronización de hora entre equipos.
