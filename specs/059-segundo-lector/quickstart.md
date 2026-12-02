# Quickstart: F78 · Segundo lector de páginas dudosas

Apagado por defecto. Antes de encenderlo en producción hace falta la enmienda 3.0.0 aprobada y una medición en el equipo de destino.

## 1. Aprovisionar (una vez, con internet)

```bash
python scripts/aprovisionar_segunda_lectura.py <carpeta> --modelo paddleocr-vl
python scripts/aprovisionar_segunda_lectura.py <carpeta> --modelo glm-ocr
```

- Descarga llama.cpp `b12868` para CPU y el modelo con su proyector de visión, y verifica cada archivo contra `adaptadores/segunda_lectura.toml`. Un archivo que no coincide no se usa.
- El ejecutable de Windows y el de Linux están fijados en el manifiesto. Si una release nueva no está fijada, en Linux el script descarga el `.tar.gz`, comprueba la huella que publica GitHub y muestra la huella conjunta que hay que agregar por PR.
- En Windows, `llama-cli` y sus DLL necesitan el runtime de Visual C++ 2015-2022 x64 (`vc_redist.x64.exe`, instalador oficial de Microsoft), que el zip no incluye. Sin él la lectura de prueba falla.
- El binario de Linux se compila en Ubuntu 22.04: hace falta Ubuntu 22.04 o más nuevo y la biblioteca `libgomp1` (`apt-get install libgomp1`).
- Tamaño: unos 25 MB del programa y entre 1,4 y 1,8 GB por modelo.

## 2. Configurar la web y el worker

| Variable | Valor por defecto | Uso |
|---|---|---|
| `SEGUNDA_LECTURA_ACTIVA` | apagado | `1` para encender |
| `SEGUNDA_LECTURA_DIR` | `~/notaria-modelos/segunda-lectura` | carpeta del paso 1 |
| `SEGUNDA_LECTURA_MODELO` | `paddleocr-vl` | o `glm-ocr` |
| `SEGUNDA_LECTURA_HILOS` | `4` | hilos fijos del modelo |
| `SEGUNDA_LECTURA_TIEMPO` | `180` | segundos máximos por página |
| `SEGUNDA_LECTURA_MAX_PAGINAS` | `10` | páginas dudosas que se guardan por documento y páginas que se leen por confrontación |

Las variables van en el entorno de la web y del worker: el worker lee las páginas y la web calcula las marcas al mostrar el resultado. Con el interruptor encendido solo en el worker, la pantalla no muestra marcas.

Aplicar las migraciones (`python manage.py migrate`) y reiniciar la web y el worker.

## 3. Verificar

```bash
python manage.py verificar_segunda_lectura
```

Comprueba las huellas y lee una tarjeta ficticia. Correrlo con el mismo usuario y entorno que el worker.

Tiempos medidos con hojas ficticias, una página a la vez y sin más carga:

| Página | Equipo | PaddleOCR-VL | GLM-OCR |
|---|---|---|---|
| Tarjeta (`verificar`) | Laptop i7-1360P, 8 hilos | 18,8 s | 26,2 s |
| Tarjeta (`verificar`) | Servidor de la demo, 4 / 8 hilos | 18,2 / 16,7 s | 16,9 / 14,8 s |
| Hoja A4 con dos tarjetas | Servidor de la demo, 4 / 8 hilos | 41,9 / 34,7 s | 214,3 / 160,5 s, leyó mal |
| Hoja A4 llena de texto | Servidor de la demo, 4 / 8 hilos | 85,6 / 79,1 s | 214,2 / 160,4 s, leyó mal |

### Tiempo que agrega a un kardex

Medido en el servidor de la demo con kardex reales autorizados (PaddleOCR-VL, 4 hilos), en una base y carpetas aparte, sin tocar la demo:

- El resultado se muestra como siempre, sin esperar a la verificación: de 5 a 23 s en los kardex chicos y de 19 a 91 s en los que tienen de 18 a 88 páginas.
- De 20 kardex medidos, 11 no necesitan releer ninguna página: **0 s**. Cinco necesitan una: de **46 a 131 s**. Cuatro necesitan de 4 a 10: con 4 páginas, **410 s** (casi 7 minutos).
- Una página real tardó de 45 a 131 s. Con el tope de 10 páginas por confrontación, un caso pesado agrega unos **15 a 17 minutos** (estimado con 100 s por página). La verificación corre en segundo plano, después de mostrar el resultado.

El servidor de la demo corre Ubuntu 24.04 con 8 núcleos virtuales (Xeon Sapphire Rapids). PaddleOCR-VL leyó completas las dos hojas A4 (3 653 de 3 653 letras en la llena de texto). **GLM-OCR no se recomienda para hojas A4.** Bajar la resolución de la imagen de 200 a 150 dpi no ahorra tiempo.

## 4. Medir (privado, nunca en CI)

Preparar fuera del repositorio un JSON con los campos de casos reales: archivo, página, lo que leyó el OCR y lo que dice el documento.

```bash
python scripts/medir_segunda_lectura.py campos.json --modelo paddleocr-vl --repetir --hilos 6
```

Imprime solo cifras agregadas: aciertos, detecciones, falsas alarmas, errores no detectados, segundos por página y lecturas idénticas. Los criterios de aceptación están en `spec.md` (SC-001 a SC-005).

## 5. Probar en la demo de la nube

La demo corre en Ubuntu 24.04 y su código se instala desde un archivo, no es un clon de git. Para un servidor Windows, ver [prueba-windows.md](prueba-windows.md). En resumen:

1. Respaldar el código y la base de datos. Desplegar la rama `feat/f78-segundo-lector` sin borrar lo que no está en el repositorio (`.venv`, `staticfiles`, `deploy/`, `static/marca/`) y aplicar las migraciones. No hay dependencias nuevas de Python; hace falta `libgomp1`.
2. Aprovisionar (paso 1) en una carpeta que pueda leer el usuario del worker y fijar `SEGUNDA_LECTURA_DIR` a esa carpeta.
3. Verificar (paso 3). La velocidad y la lectura dependen del equipo: medir con `--repetir` en el de destino.
4. Encender `SEGUNDA_LECTURA_ACTIVA=1` en la web y en el worker, y reiniciar los dos.
5. Volver a subir un kardex con escaneos de baja calidad. Los documentos leídos antes de encender el interruptor no tienen segunda lectura: sus marcas salen como no concluyentes. El resultado sale como siempre, con el aviso «Segunda lectura en curso», y la página se actualiza sola con las marcas.
6. Comparar con los casos reportados por la notaría: cuántas observaciones falsas pasan a «Verificar lectura» y cuántas reales quedan como «Lectura confirmada». Solo se revisan observaciones de datos duros que salen de una página que el OCR marcó como dudosa: una observación falsa de una página bien leída, o que nace de la lógica de una regla, no cambia.

Para volver atrás basta con apagar el interruptor en la web y en el worker: el resultado y las correcciones quedan como sin esta fase. Para dejar la rama, antes de cambiarla: `python manage.py migrate expedientes 0013`.
