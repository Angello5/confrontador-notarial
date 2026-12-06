# Quickstart · F81 Despliegue del worker principal y respaldo

Procedimiento seguido en la notaría entre el 2026-12-04 y el 2026-12-06. Así quedaron el servidor (respaldo) y la PC del worker (principal). Parte de la instalación de F8 ([quickstart de F8](../046-despliegue/quickstart.md)). Las variables están en el [contrato](contracts/configuracion.md).

Marcadores: `<IP-SERVIDOR>`, `<IP-PC>`, `<PC-WORKER>`, `<SERVIDOR>`, `<DOMINIO>\<cuenta-worker>`, `<commit>`. Los valores reales no van al repositorio. Tampoco las claves ni el contenido de `erp.env`.

## Estado verificado (2026-12-06)

| Equipo | Rol | Qué corre |
|---|---|---|
| Servidor (Windows Server, IIS + waitress, PostgreSQL 17) | `respaldo` | Web, base y worker |
| PC del worker (Windows, del dominio) | `principal` | Solo el worker |

- Los dos están en el commit `564686f` (PR #168), con la migración `0014` aplicada.
- La PC late cada pocos segundos en `expedientes_latidoworker`, y el servidor ve el latido con menos de 20 s de antigüedad.
- Se subió un documento ficticio desde la web. Quedó `LISTO`, con `metricas.equipo` igual al nombre de host de la PC y `metricas.rol = principal`.
- Falta la prueba de apagado (T015), descrita en el §5.

**Nombre del equipo.** `equipo`, tanto en el latido como en las métricas, guarda `socket.gethostname()`: el nombre de host completo y en minúsculas. No es el nombre NetBIOS, que Windows recorta a 15 caracteres y muestra en mayúsculas. Si el nombre del equipo tiene más de 15 caracteres, los dos no coinciden.

## 1. Servidor (respaldo)

Hazlo antes que la PC. Cada paso dice cómo deshacerlo.

| # | Paso | Deshacer |
|---|---|---|
| 1 | Actualizar el código al `<commit>` y aplicar `migrate` (§3). Este es el único equipo donde se ejecuta `migrate` | Volver al commit anterior; `0014` solo añade la tabla del latido |
| 2 | En `erp.env`: `WORKER_ROL=respaldo`. Reiniciar la tarea «Confrontador · procesamiento» | Quitar la línea: vuelve el worker de antes de F81 |
| 3 | PostgreSQL: `ssl = on` con un certificado propio y `listen_addresses = 'localhost,<IP-SERVIDOR>'`. Reiniciar el servicio | `ssl = off` y `listen_addresses = 'localhost'` |
| 4 | `pg_hba.conf`: una sola línea nueva, `hostssl <base> <usuario> <IP-PC>/32 scram-sha-256`. Recargar la configuración | Borrar la línea y recargar |
| 5 | Firewall: el puerto TCP 5432 de entrada se permite solo desde `<IP-PC>` y se bloquea para el resto | Borrar la regla |
| 6 | Crear dos recursos SMB ocultos sobre las carpetas de `EXPEDIENTES_TEMP_DIR` y `EXPEDIENTES_ORIGINALES_DIR` (`temporales$` y `originales$`). Permisos del recurso: **Cambiar**. NTFS: **Modificar**. Los dos solo para `<DOMINIO>\<cuenta-worker>` | `Remove-SmbShare` y quitar el permiso NTFS |

Cuenta del worker de la PC: es una cuenta de servicio del dominio, solo en *Domain Users* y con una contraseña que no caduca. La crea el administrador del dominio.

## 2. PC del worker (principal)

Hazlo como administrador local. Si la sesión del usuario de la PC no es administrador, abre la consola con «Ejecutar como administrador».

| # | Paso | Deshacer |
|---|---|---|
| 1 | Derechos de `<DOMINIO>\<cuenta-worker>` en la PC: *Iniciar sesión como proceso por lotes* sí. *Inicio de sesión local* y *a través de Servicios de Escritorio remoto*, denegados | Quitar la cuenta de las tres directivas |
| 2 | Python 3.13 de 64 bits desde el paquete NuGet `python`, extraído en `C:\ConfrontadorNotarial\python` | Borrar la carpeta |
| 3 | `git clone` del repositorio en `C:\ConfrontadorNotarial\app` y `git checkout <commit>`, el mismo commit del servidor | Borrar la carpeta |
| 4 | `.venv` creado con ese Python, y `pip install --require-hashes` de `requirements.txt`, `requirements-sentido.txt` y `requirements-sentido-modelo.txt` (este último con `--no-deps`, como en `specs/043-capa-sentido/quickstart.md`) | Borrar `.venv` |
| 5 | LibreOffice (MSI oficial), con `program` en el PATH **del sistema** | Desinstalar |
| 6 | Modelos de sentido: se copian del servidor a `C:\notaria-modelos\sentido` | Borrar la carpeta |
| 7 | `C:\ProgramData\ConfrontadorNotarial\erp.env` (ver abajo) | Borrar el archivo |
| 8 | Enlaces a los recursos del servidor, en la **misma ruta** que tienen en el servidor: `mklink /D <EXPEDIENTES_TEMP_DIR> \\<SERVIDOR>\temporales$` y lo mismo para `originales$` | `rmdir` del enlace, que no borra el destino |
| 9 | OCR y diccionario con la cuenta del worker: `runas /user:<DOMINIO>\<cuenta-worker> "powershell -File C:\ConfrontadorNotarial\app\scripts\windows\iniciar.ps1 -Rol tarea -Comando descargar_modelos"`. La caché queda en el perfil de esa cuenta | Borrar `.cache\notaria-ocr` de ese perfil |
| 10 | Tarea programada «Confrontador · procesamiento» como en el servidor (`iniciar.ps1 -Rol worker`): al iniciar el sistema, con `<DOMINIO>\<cuenta-worker>` y sin sesión iniciada | Deshabilitar o borrar la tarea. El servidor toma la cola solo |

**Por qué Python NuGet.** El Python del usuario de la PC no sirve: la cuenta del worker no puede leer ese perfil y sus actualizaciones romperían el worker. El MSI para todos los usuarios falló con el error 1603 porque ya estaba instalada la misma versión para un solo usuario. Por eso se usa el paquete NuGet, que no se instala y no choca con esa instalación.

**`erp.env` de la PC.** Es el del servidor con estos cambios:

- sin las líneas `IIS_*`;
- `DB_HOST=<IP-SERVIDOR>`;
- `DB_SSLMODE=require`;
- `WORKER_ROL=principal`;
- un `DJANGO_SECRET_KEY` propio.

Para copiarlo se usó un recurso temporal de traspaso en el servidor, con cifrado SMB y de solo lectura. Al terminar se borró. No se envía por correo ni por chat.

**Disco de la PC sin cifrar.** Lo decidió el usuario y lo recoge la constitución 2.5.0.

## 3. Actualización de rutina

Siempre al mismo commit en los dos equipos, y primero el servidor.

**Servidor**, en `C:\ConfrontadorNotarial\app`:

```powershell
git fetch origin
git checkout <commit>
.\.venv\Scripts\python.exe -m pip install --require-hashes --only-binary :all: --no-binary antlr4-python3-runtime -r requirements.txt
# Volver a instalar requirements-sentido*.txt solo si cambiaron.
.\scripts\windows\iniciar.ps1 -Rol tarea -Comando migrate
.\scripts\windows\iniciar.ps1 -Rol tarea -Comando collectstatic   # si cambió /static/
# Reiniciar la web (reciclar el grupo de aplicaciones de IIS) y la tarea «Confrontador · procesamiento».
```

**PC**, en `C:\ConfrontadorNotarial\app` y como administrador:

```powershell
git fetch origin
git checkout <commit>
.\.venv\Scripts\python.exe -m pip install --require-hashes --only-binary :all: --no-binary antlr4-python3-runtime -r requirements.txt
# Volver a instalar requirements-sentido*.txt solo si cambiaron.
# Reiniciar la tarea «Confrontador · procesamiento».
```

En la PC **nunca** se ejecuta `migrate`. Mientras se actualiza, el servidor procesa la cola. Para volver atrás, se repite lo mismo con el commit anterior.

## 4. Verificación

En el servidor, con `psql`:

```sql
-- Latido de la PC: antigüedad menor que WORKER_RESPALDO_ESPERA (60 s).
SELECT rol, equipo, now() - actualizado_el AS antiguedad FROM expedientes_latidoworker;

-- Quién leyó los últimos documentos.
SELECT id, estado, metricas->>'equipo' AS equipo, metricas->>'rol' AS rol
FROM expedientes_documento ORDER BY id DESC LIMIT 5;
```

Después se sube un documento **ficticio** desde la web. Debe quedar `LISTO`, con `equipo` igual al nombre de host de la PC en minúsculas y `rol = principal`.

## 5. Pendientes

- [ ] **T015**: apagar la PC y comprobar que el servidor toma la cola en unos 2 minutos (60 s de espera más la vuelta del worker). Luego, encenderla y comprobar que el servidor vuelve a esperar.
- [ ] Cerrar en la PC los permisos amplios en `registros`, `C:\ConfrontadorNotarial` y `C:\ProgramData\ConfrontadorNotarial`, si no se hizo aún. La carpeta del código queda de solo lectura para la cuenta del worker, y `erp.env` solo la leen esa cuenta y los administradores.
- [ ] Endurecimiento opcional: `DB_SSLMODE=verify-full`. Necesita confiar en el certificado de PostgreSQL desde la PC y conectar por un nombre que figure en ese certificado.
- [ ] Registros: con `ERP_REGISTROS_DIR`, el logging raíz queda en `WARNING` (`config/settings.py`). Por eso los mensajes `INFO` del rol («principal activo, respaldo en espera») no llegan a `erp.log`. Se corrige en otra tarea.

## Incidencia corregida en el despliegue (PR #168)

En Windows, con Python 3.13, `TemporaryDirectory` crea carpetas privadas, y un archivo **movido** desde ellas conserva esos permisos. La web no podía leer las vistas PDF que generaba otra cuenta. Ahora `adaptadores/paginas.py` **copia** el archivo, y así hereda los permisos de la carpeta de destino. Se restablecieron las ACL de las 61 vistas previas que ya existían.
