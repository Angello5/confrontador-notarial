# Quickstart: F78 · Segundo lector de páginas dudosas

Apagado por defecto. Antes de encenderlo en producción hace falta la enmienda 3.0.0 aprobada y una medición en el equipo de destino.

## 1. Aprovisionar (una vez, con internet)

```bash
python scripts/aprovisionar_segunda_lectura.py <carpeta> --modelo paddleocr-vl
python scripts/aprovisionar_segunda_lectura.py <carpeta> --modelo glm-ocr
```

- Descarga llama.cpp `b12868` para CPU y el modelo con su proyector de visión, y verifica cada archivo contra `adaptadores/segunda_lectura.toml`. Un archivo que no coincide no se usa.
- En Windows el ejecutable ya está fijado en el manifiesto. En Linux el script descarga el `.tar.gz` de la release, comprueba la huella que publica GitHub y muestra la huella conjunta que hay que agregar como `[ejecutable.linux]`, por PR. Después se vuelve a correr.
- Tamaño: unos 25 MB del programa y entre 1,4 y 1,8 GB por modelo.

## 2. Configurar el worker

| Variable | Valor por defecto | Uso |
|---|---|---|
| `SEGUNDA_LECTURA_ACTIVA` | apagado | `1` para encender |
| `SEGUNDA_LECTURA_DIR` | `~/notaria-modelos/segunda-lectura` | carpeta del paso 1 |
| `SEGUNDA_LECTURA_MODELO` | `paddleocr-vl` | o `glm-ocr` |
| `SEGUNDA_LECTURA_HILOS` | `4` | hilos fijos del modelo |
| `SEGUNDA_LECTURA_TIEMPO` | `180` | segundos máximos por página |
| `SEGUNDA_LECTURA_MAX_PAGINAS` | `10` | páginas dudosas por documento |

Aplicar las migraciones (`python manage.py migrate`) y reiniciar el worker.

## 3. Verificar

```bash
python manage.py verificar_segunda_lectura
```

Comprueba las huellas y lee una tarjeta ficticia. En la laptop de desarrollo (i7-1360P) tardó 18,8 s con PaddleOCR-VL y 26,2 s con GLM-OCR, con los datos leídos correctamente.

## 4. Medir (privado, nunca en CI)

Preparar fuera del repositorio un JSON con los campos de casos reales: archivo, página, lo que leyó el OCR y lo que dice el documento.

```bash
python scripts/medir_segunda_lectura.py campos.json --modelo paddleocr-vl --repetir --hilos 6
```

Imprime solo cifras agregadas: aciertos, detecciones, falsas alarmas, errores no detectados, segundos por página y lecturas idénticas. Los criterios de aceptación están en `spec.md` (SC-001 a SC-005).

## 5. Probar en la demo de la nube

1. Desplegar la rama `feat/f78-segundo-lector` y aplicar las migraciones.
2. Aprovisionar (paso 1) y verificar (paso 3).
3. Encender `SEGUNDA_LECTURA_ACTIVA=1` en el worker y reiniciarlo.
4. Subir un kardex con escaneos de baja calidad. El resultado sale como siempre, con el aviso «Segunda lectura en curso», y la página se actualiza sola con las marcas.
5. Comparar con los casos reportados por la notaría: cuántas observaciones falsas pasan a «Verificar lectura» y cuántas reales se conservan.

Para volver atrás basta con apagar el interruptor: el resultado y las correcciones quedan como sin esta fase.
