# Plan: F78 · Segundo lector de lecturas dudosas

**Branch**: `feat/f78-segundo-lector` | **Date**: 2026-11-30 | **Spec**: [spec.md](spec.md)

## Resumen

El worker, justo después del OCR de un documento, guarda como imagen temporal cada página que el OCR marcó como dudosa y la deja en espera. Con el resultado listo, solo siguen las páginas de las que sale el valor de una observación de dato duro; las demás se borran sin leer. Un paso nuevo del mismo worker lee las elegidas con un modelo de visión local (llama.cpp en CPU, como subproceso) y guarda el texto por documento, página y modelo. Al mostrar o aplicar una corrida, una función pura compara el valor de cada observación de dato duro con la segunda lectura de las páginas dudosas donde el OCR leyó ese valor, y la marca como confirmada, «Verificar lectura» o no concluyente. Las marcas no se guardan en la corrida: se derivan, así que la huella no cambia.

## Contexto técnico

| | |
|---|---|
| Lenguaje | Python 3.13, Django |
| Ejecutor del modelo | llama.cpp b12868 para CPU (`llama-cli` en un solo turno), subproceso sin red, como LibreOffice |
| Modelos | PaddleOCR-VL 1.6 (GGUF, Apache-2.0) y GLM-OCR Q8 (GGUF, MIT); la medición decide cuál queda |
| Almacenamiento | tabla nueva `SegundaLectura` en PostgreSQL; imágenes de página temporales en `EXPEDIENTES_TEMP_DIR` |
| Pruebas | pytest con datos ficticios y un lector simulado; el modelo real no corre en CI |
| Destino | PC de la notaría (i5-14400, 32 GB); medición en la demo en la nube |

## Constitution Check

| Principio | Cumple | Cómo |
|---|---|---|
| I. Determinismo | Sí, con la enmienda 3.0.0 | El modelo solo marca; los datos se siguen decidiendo por igualdad exacta. Sin muestreo, hilos fijos, versión fija verificada por SHA-256, interruptor apagado por defecto |
| II. Núcleo puro | Sí | La comparación y la selección de observaciones viven en `nucleo/segunda_lectura.py`, sin E/S |
| III. Pruebas primero | Sí | Cada función del núcleo empieza con su prueba que falla |
| IV. Privacidad | Sí | Imágenes de página temporales, borradas en `finally` y por `limpiar_temporales`; la lectura se suprime con el texto del expediente |
| V. Simplicidad | Sí | Sin servidor ni API: un subproceso por página. Sin abstracciones nuevas: un adaptador con dos configuraciones de modelo reales |
| VI. Seguridad | Sí | Sin red; modelos y ejecutable aprovisionados en el despliegue; rutas fuera del repo |
| VII. DevSecOps | Sí | Sin dependencias de Python nuevas; el ejecutable se verifica por huella |
| VIII. Usabilidad | Sí | Marca visible, las dos lecturas y la página; aviso «Segunda lectura en curso» |

## Diseño

1. **Núcleo** (`nucleo/segunda_lectura.py`):
   - `comparar(valor, lectura)` → confirmada, discrepante (con el valor parecido que leyó el modelo) o no concluyente. Normaliza como las reglas; tolera espacios partidos; un valor parecido es una ventana de la lectura a distancia de edición de hasta 20 % del largo.
   - `paginas_del_valor(valor, paginas)` → números de página cuyo texto OCR contiene el valor.
   - `paginas_por_leer(observaciones, documento)` → las páginas dudosas de las que sale el valor de alguna observación de dato duro.
   - `marcar(observaciones, documentos)` → la marca de cada observación de dato duro cuyo valor esperado se leyó en una página dudosa.
2. **Adaptador** (`adaptadores/segunda_lectura.py` + `segunda_lectura.toml`): manifiesto con el SHA-256 de los modelos y del ejecutable por plataforma; `comprobar()`, `version()`, `leer_imagen(ruta)` (subproceso con tiempo máximo, sin muestreo, hilos fijos).
3. **Datos** (`SegundaLectura`): hash del archivo, página, modelo, estado, texto, segundos, imagen temporal. Única por hash, página y modelo.
4. **Worker**: tras el OCR, si la segunda lectura está activa, las páginas dudosas se guardan como PNG temporales y quedan en espera (con tope por documento). Al guardar una corrida con resultado, `elegir` deja por leer solo las que pide una observación (con tope por confrontación) y borra las demás con su imagen. `procesar_vuelta` lee una por vuelta.
5. **Presentación**: el resultado de la confrontación se anota con las marcas al mostrarse; «Verificar lectura» oculta la corrección; `aplicar_correcciones` excluye esas correcciones. El sondeo informa si hay segundas lecturas en curso y la página se actualiza al terminar.
6. **Medición**: `scripts/medir_segunda_lectura.py` sobre una carpeta privada con valores verdaderos; solo cifras agregadas.
7. **Supresión**: `suprimir_texto_expediente` borra también las segundas lecturas.

## Complexity Tracking

| Complejidad | Por qué | Alternativa más simple descartada |
|---|---|---|
| Ejecutable externo (llama.cpp) | El modelo de visión necesita un motor de inferencia; llama.cpp corre en CPU sin PyTorch | `transformers` + PyTorch: cientos de MB de dependencias en el ERP |
| Tabla nueva | La lectura llega después de la corrida, que es inmutable | Guardarla en la corrida: cambiaría la huella |
