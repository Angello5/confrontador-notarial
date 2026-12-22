# Contrato de configuración · F81

Variables del worker. En cada equipo van en su `erp.env` (F8).

| Variable | Valores | Por defecto | Efecto |
|---|---|---|---|
| `WORKER_ROL` | `principal`, `respaldo` | sin definir | Sin definir, el worker es el de antes de F81. `principal` late cada 10 s; `respaldo` solo procesa si el principal no late. |
| `WORKER_RESPALDO_ESPERA` | entero ≥ 1 (segundos) | `60` | Antigüedad máxima del latido del principal para que el respaldo espere. |

Reglas:

- Un valor que no sea válido detiene el arranque del worker con un mensaje que nombra la variable.
- Un worker por equipo: uno principal (la PC) y uno de respaldo (el servidor).
- Los dos equipos usan el mismo commit, el mismo `OCR_MOTOR` y la misma capa de sentido. `migrate` solo se ejecuta en el servidor, antes de actualizar la PC.
- `EXPEDIENTES_MAX_INTENTOS` y `EXPEDIENTES_PLAZO_LECTURA` (F84) limitan la lectura de un documento. El plazo puede ser distinto en cada equipo, según su velocidad ([valores](../../065-intentos-plazo-lectura/spec.md#valores-propuestos)).
- `EXPEDIENTES_TEMP_DIR` y `EXPEDIENTES_ORIGINALES_DIR` son la misma ruta en los dos equipos: en la PC, un enlace (`mklink /D`) a la carpeta compartida del servidor.

Comando de aprovisionamiento:

```text
python manage.py descargar_modelos
```

Descarga en `~/.cache/notaria-ocr` de la cuenta que lo ejecuta los modelos de OCR y el diccionario `es_PE`, verifica su SHA-256 y no repite lo que ya está bien. En Windows se ejecuta como la cuenta del worker: `iniciar.ps1 -Rol tarea -Comando descargar_modelos`.
