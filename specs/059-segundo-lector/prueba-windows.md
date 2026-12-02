# Prueba de F78 en un servidor Windows

Guía para probar el segundo lector y medir sus tiempos en un servidor Windows con el montaje F8 (`specs/046-despliegue`), como el de la notaría. Todavía no se ha ejecutado en un servidor real. La demo de la nube corre en Ubuntu: para ella, ver la sección 5 de [quickstart.md](quickstart.md). Todo se ejecuta dentro del servidor, en PowerShell como administrador.

- Tiempo: de 30 a 45 minutos, casi todo de descarga (unos 2 GB por los dos modelos).
- El ERP se detiene uno o dos minutos en el paso 4.
- Lo que hay que devolver al equipo está marcado con **Reportar**. Nunca copiar el contenido de `erp.env`, contraseñas ni datos de los documentos (nombres, DNI, capturas).

## 0. Entrar al servidor

Conectarse por escritorio remoto (RDP) y abrir PowerShell como administrador.

## 1. Comprobar cómo está montado el servidor

No muestra contraseñas ni el contenido de `erp.env`.

```powershell
(Get-CimInstance Win32_OperatingSystem).Caption
"vCPU: $env:NUMBER_OF_PROCESSORS | RAM GB: $([math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB)) | Libre en C: $([math]::Round((Get-PSDrive C).Free/1GB)) GB"
"Runtime Visual C++: $((Test-Path C:\Windows\System32\msvcp140.dll) -and (Test-Path C:\Windows\System32\vcruntime140_1.dll))"
"erp.env: $(Test-Path C:\ProgramData\ConfrontadorNotarial\erp.env)"
Get-CimInstance Win32_Process -Filter "Name='python.exe'" | ForEach-Object {
    $rol = if ($_.CommandLine -match 'procesar_documentos') { 'worker' } elseif ($_.CommandLine -match 'waitress|runserver') { 'web' } else { 'otro' }
    "python $rol | $($_.ExecutablePath)"
}
Get-ScheduledTask | Where-Object TaskName -match 'onfrontador' | ForEach-Object {
    $ruta = [regex]::Match("$($_.Actions.Execute) $($_.Actions.Arguments)", '[A-Za-z]:\\[^"'']+?\.(ps1|bat|cmd|exe)').Value
    "tarea | $($_.TaskName) | $($_.State) | usuario: $($_.Principal.UserId) | $ruta"
}
Get-Service | Where-Object { $_.Name -match 'onfrontador|cloudflared|W3SVC' } | ForEach-Object { "servicio | $($_.Name) | $($_.Status)" }
try { Import-Module WebAdministration -ErrorAction Stop; Get-Website | ForEach-Object { "iis | $($_.Name) | $($_.State) | $($_.PhysicalPath)" } } catch { 'iis: no está' }
git --version
```

**Reportar**: la salida completa.

El montaje estándar (F8, `specs/046-despliegue`) da `erp.env: True`, una tarea «Confrontador · procesamiento» y un sitio de IIS. Si no está montado así, ver [Si el servidor está montado de otra forma](#si-el-servidor-está-montado-de-otra-forma).

## 2. Preparar la sesión

Ubica la carpeta del Confrontador a partir del worker que está corriendo:

```powershell
$py = (Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'procesar_documentos' -and $_.ExecutablePath -match '\\\.venv\\' } | Select-Object -First 1).ExecutablePath
$raiz = Split-Path (Split-Path (Split-Path $py))
$raiz
```

Si no encuentra el worker, escribir la ruta a mano: `$raiz = 'C:\...'`, la carpeta que tiene `manage.py` y `.venv`. Después, en la misma sesión:

```powershell
$py = Join-Path $raiz '.venv\Scripts\python.exe'
$envfile = 'C:\ProgramData\ConfrontadorNotarial\erp.env'
$modelos = 'C:\ConfrontadorNotarial\modelos\segunda-lectura'
function Import-ErpEnv {
    foreach ($linea in Get-Content -LiteralPath $envfile -Encoding UTF8) {
        $linea = $linea.Trim()
        if (-not $linea -or $linea.StartsWith('#')) { continue }
        $nombre, $valor = $linea -split '=', 2
        [Environment]::SetEnvironmentVariable($nombre.Trim(), $valor, 'Process')
    }
    $env:PYTHONIOENCODING = 'utf-8'
}
function Stop-Confrontador {
    Get-ScheduledTask | Where-Object TaskName -match 'procesamiento' | Stop-ScheduledTask
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object CommandLine -match 'procesar_documentos' | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
    iisreset /stop
}
function Start-Confrontador {
    iisreset /start
    Get-ScheduledTask | Where-Object TaskName -match 'procesamiento' | Start-ScheduledTask
}
Set-Location $raiz
Test-Path (Join-Path $raiz 'manage.py'), $py, $envfile
```

Debe salir `True` tres veces. `Import-ErpEnv` carga las variables de `erp.env` solo en esta sesión: al terminar, cerrar PowerShell.

## 3. Runtime de Visual C++

`llama-cli.exe` lo necesita y el zip de llama.cpp no lo trae. Si falta, lo instala desde el enlace oficial de Microsoft, después de comprobar su firma:

```powershell
$falta = @('msvcp140.dll', 'vcruntime140.dll', 'vcruntime140_1.dll' | Where-Object { -not (Test-Path "$env:windir\System32\$_") })
if ($falta.Count -eq 0) { 'Runtime de Visual C++: ya estaba' } else {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $instalador = "$env:TEMP\vc_redist.x64.exe"
    Invoke-WebRequest 'https://aka.ms/vs/17/release/vc_redist.x64.exe' -OutFile $instalador -UseBasicParsing
    $firma = Get-AuthenticodeSignature $instalador
    if ($firma.Status -ne 'Valid' -or $firma.SignerCertificate.Subject -notmatch 'Microsoft Corporation') { throw 'El instalador no tiene la firma de Microsoft: no se instala.' }
    Start-Process $instalador -ArgumentList '/install', '/quiet', '/norestart' -Wait
    'Runtime de Visual C++: instalado'
}
```

## 4. Pasar el ERP a la rama F78

```powershell
git -C $raiz status --short
git -C $raiz rev-parse --abbrev-ref HEAD
```

La primera línea no debe mostrar nada; si muestra archivos cambiados, avisar antes de seguir. **Reportar** la rama que muestra la segunda: es a la que se vuelve en el paso 10.

El ERP se detiene uno o dos minutos:

```powershell
Stop-Confrontador
git -C $raiz fetch origin feat/f78-segundo-lector
git -C $raiz checkout feat/f78-segundo-lector
git -C $raiz pull --ff-only
& $py -m pip install --require-hashes --only-binary :all: --no-binary antlr4-python3-runtime -r requirements.txt
Import-ErpEnv
& $py manage.py migrate
& $py manage.py collectstatic --noinput
Start-Confrontador
```

Debe aparecer `Applying expedientes.0014_segunda_lectura... OK`, junto con las migraciones que le falten al servidor. Después, la página de ingreso vuelve a abrir.

## 5. Aprovisionar el lector

Descarga llama.cpp y los dos modelos (unos 2 GB) y verifica cada archivo con su SHA-256: uno que no coincide no se usa. GLM-OCR es opcional: en un servidor con 8 núcleos virtuales tardó de 160 a 214 s por hoja A4 y leyó mal las hojas de texto, así que no se recomienda.

```powershell
New-Item -ItemType Directory -Force $modelos | Out-Null
& $py scripts\aprovisionar_segunda_lectura.py $modelos --modelo paddleocr-vl
& $py scripts\aprovisionar_segunda_lectura.py $modelos --modelo glm-ocr
```

Cada uno debe terminar con `Segundo lector listo: paddleocr-vl+ee32d0fb427093d2` y `Segundo lector listo: glm-ocr+78501e64d26cf5ee`.

Si en el paso 1 la tarea del worker corre con una cuenta sin privilegios de administrador, darle lectura a la carpeta: `icacls $modelos /grant "<cuenta>:(OI)(CI)RX"`.

## 6. Verificar y elegir los hilos

```powershell
Import-ErpEnv
$env:SEGUNDA_LECTURA_DIR = $modelos
foreach ($hilos in 4, 8) {
    $env:SEGUNDA_LECTURA_HILOS = $hilos
    "-- $hilos hilos"
    & $py manage.py verificar_segunda_lectura --modelo paddleocr-vl
    & $py manage.py verificar_segunda_lectura --modelo glm-ocr
}
```

Cada lectura debe decir `huellas correctas; tarjeta de prueba leída en N s; 2 de 2 datos confirmados`. **Reportar** las cuatro líneas. En la laptop de desarrollo (i7-1360P, 8 hilos) tardaron 18,8 s con PaddleOCR-VL y 26,2 s con GLM-OCR.

La primera lectura de cada modelo incluye cargarlo del disco: si la diferencia entre 4 y 8 hilos es pequeña, repetir el bloque. En el paso 7 se usa el número de hilos más rápido.

## 7. Encender el lector

La web y el worker leen el mismo `erp.env`: los dos necesitan el interruptor. Cambiar `SEGUNDA_LECTURA_HILOS=4` por el valor elegido en el paso 6.

```powershell
if (Select-String -LiteralPath $envfile -Pattern '^SEGUNDA_LECTURA_' -Quiet) { 'erp.env ya tiene variables SEGUNDA_LECTURA_: revisarlas a mano' } else {
    Add-Content -LiteralPath $envfile -Encoding UTF8 -Value '', 'SEGUNDA_LECTURA_ACTIVA=1', "SEGUNDA_LECTURA_DIR=$modelos", 'SEGUNDA_LECTURA_MODELO=paddleocr-vl', 'SEGUNDA_LECTURA_HILOS=4'
}
Stop-Confrontador
Start-Confrontador
```

## 8. Probar en la pantalla

1. Entrar al ERP y subir un kardex con escaneos de baja calidad, de preferencia uno de los casos que reportó la notaría. Los documentos leídos antes de encender el lector no tienen segunda lectura: hay que volver a subirlos.
2. Al terminar el OCR, el resultado sale como siempre, con el aviso «Segunda lectura en curso», y la página se recarga sola cuando termina.
3. En las observaciones de datos duros que salen de páginas dudosas aparece «Lectura confirmada» o «Verificar lectura», con lo que leyó el OCR y lo que leyó el segundo lector.
4. Anotar por caso, sin nombres ni datos: cuántas observaciones falsas pasaron a «Verificar lectura» y cuántas reales quedaron como «Lectura confirmada».

El segundo lector solo revisa datos duros (nombre, DNI, RUC, montos, partida, placa, estado civil) de páginas que el OCR marcó como dudosas. Una observación falsa de una página bien leída, o que nace de la lógica de una regla, no cambia.

## 9. Medir tiempos

Después de subir algunos kardex. Solo imprime cifras.

```powershell
Import-ErpEnv
$consulta = @'
from statistics import median
from expedientes.models import Documento, SegundaLectura
for version in SegundaLectura.objects.order_by().values_list('version', flat=True).distinct():
    filas = SegundaLectura.objects.filter(version=version)
    t = sorted(filas.filter(estado='LISTA', segundos__isnull=False).values_list('segundos', flat=True))
    print(version, '| paginas:', len(t), '| mediana s:', round(median(t), 1) if t else '-', '| maximo s:', round(max(t), 1) if t else '-', '| errores:', filas.filter(estado='ERROR').count(), '| en cola:', filas.filter(estado='PENDIENTE').count())
ocr = [d.metricas['lectura_segundos'] / d.metricas['paginas'] for d in Documento.objects.filter(estado='LISTO').order_by('-pk')[:100] if d.metricas.get('paginas') and d.metricas.get('lectura_segundos') and not d.metricas.get('reutilizada')]
print('OCR | documentos:', len(ocr), '| mediana s por pagina:', round(median(ocr), 1) if ocr else '-')
'@
& $py manage.py shell -c $consulta
```

**Reportar** la salida: segundos por página del segundo lector y, para comparar, del OCR.

Para comparar modelos con las mismas páginas: cambiar `SEGUNDA_LECTURA_MODELO=glm-ocr` en `erp.env`, reiniciar con `Stop-Confrontador` y `Start-Confrontador`, y volver a subir los mismos kardex. Las lecturas de cada modelo se guardan aparte y la consulta muestra una línea por modelo.

## 10. Volver atrás

Apagar el lector. El resultado y las correcciones quedan como antes de F78:

```powershell
(Get-Content -LiteralPath $envfile -Encoding UTF8) | Where-Object { $_ -notmatch '^SEGUNDA_LECTURA_' } | Set-Content -LiteralPath $envfile -Encoding UTF8
Stop-Confrontador
Start-Confrontador
```

Volver a la rama anterior: poner en `$anterior` la que se reportó en el paso 4.

```powershell
$anterior = 'main'
Stop-Confrontador
Import-ErpEnv
& $py manage.py migrate expedientes 0013
git -C $raiz checkout $anterior
Start-Confrontador
```

Si la rama anterior no tiene la migración `0013_analisis_sentido`, migrar a la última que sí tenga: se ve con `git -C $raiz ls-tree --name-only $anterior expedientes/migrations/`.

## Si el servidor está montado de otra forma

- **Sin `erp.env`:** definir las variables `SEGUNDA_LECTURA_*` donde estén las demás (por ejemplo `DB_PASSWORD`), para la web y para el worker, y adaptar `Import-ErpEnv`.
- **La web no es IIS o el worker no es la tarea «Confrontador · procesamiento»:** detenerlos y arrancarlos como se haga en esa instalación, en lugar de `Stop-Confrontador` y `Start-Confrontador`.
- **La carpeta no es un clon de git:** descargar el código de la rama desde `https://github.com/Angello5/confrontador-notarial/archive/refs/heads/feat/f78-segundo-lector.zip` y reemplazar el código sin tocar `.venv`.
- **git responde «detected dubious ownership»:** `git config --global --add safe.directory $raiz`.

## Problemas conocidos

| Síntoma | Causa probable | Qué hacer |
|---|---|---|
| `verificar_segunda_lectura`: «La lectura de prueba falló» | Falta el runtime de Visual C++, o el antivirus bloquea `llama-cli.exe` | Paso 3; revisar el historial de protección de Windows Defender |
| «no coincide con su huella» | Archivo incompleto o cambiado | Volver a correr el paso 5 |
| El resultado no muestra marcas | El interruptor no está en la web, o el documento se leyó antes de encender | Paso 7; volver a subir el documento |
| «Segunda lectura en curso» no termina | El worker está detenido o el modelo tarda | Revisar la tarea del worker; ver «en cola» en el paso 9 |
