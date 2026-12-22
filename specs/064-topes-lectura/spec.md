# F83 · Topes de recursos de la lectura

**Fecha**: 2026-12-22
**Estado**: implementado; sin desplegar.
**Alcance**: `adaptadores/extraccion.py`, README, `AGENTS.md` y pruebas.

## Origen

La auditoría del 2026-12-17 encontró que la lectura de documentos no tiene topes: lee todas las páginas de un PDF, dibuja cada hoja escaneada al tamaño que pida y descomprime un `.docx` o un `.xlsx` sin límite. El tope de subida (25 MB) no basta, porque un ZIP de 25 MB puede ocupar 25 GB al abrirse. Un solo archivo así agota la memoria del worker, y con él se detiene la lectura de todos los kardex.

El PR #172 (módulo Agente) ya trae esos topes, pero no puede integrarse pronto: exige una enmienda mayor de la constitución. Esta fase lleva solo los topes.

## Historias

### Historia 1 · Un archivo desmedido no detiene la lectura (P1)

**Independent test**: con un PDF de demasiadas páginas, un PDF con una hoja enorme y un `.docx` inflado en la cola, los tres terminan en «No se pudo procesar el archivo.» y el documento normal que viene detrás se lee.

### Historia 2 · Los documentos de siempre se leen igual (P1)

**Independent test**: un `.docx` con una imagen pesada, un plano digital de gran formato y un `.doc` guardado con Word se leen como antes, y la versión del extractor es la misma.

### Historia 3 · El tope se ajusta sin tocar el código (P2)

**Independent test**: con `EXTRACCION_MAX_PAGINAS=2`, un PDF de tres páginas se rechaza y uno de dos se lee.

## Comportamiento

- **FR-001**: Un PDF con más páginas que el tope no se lee. Se comprueba antes de leer la primera.
- **FR-002**: Un PDF con una hoja que haya que dibujar para el OCR y que, a los 200 ppp de lectura, pase del tope de píxeles no se lee. Se comprueba antes de pasar ninguna hoja por el OCR. Una hoja grande con texto digital se lee como siempre, porque no se dibuja.
- **FR-003**: Un `.docx`, un `.xlsx` o lo que LibreOffice abriría como un ZIP (un `.odt`, un `.wordml` o un `.doc` renombrado) no se lee si al descomprimirse pasa del tope de tamaño o del tope de razón (tamaño descomprimido entre tamaño comprimido). Se cuentan los bytes que salen, no los que el archivo declara, y una parte repetida cuenta cada vez que se lee. En un `.docx` cuentan solo las partes XML, que son las que la lectura abre. Tampoco se lee un ZIP con una compresión que no sea *deflate*, la única que usan los formatos de oficina.
- **FR-004**: El documento que pasa un tope queda en `ERROR` con el mensaje «No se pudo procesar el archivo.», su temporal se borra, no se guarda ningún texto y el worker sigue con el siguiente.
- **FR-005**: El registro del worker anota el tipo `TopeSuperado`, para distinguirlo de un archivo dañado. No anota el nombre ni el contenido.
- **FR-006**: Por debajo de los topes no cambia nada: ni el texto, ni los avisos de calidad, ni la versión del extractor. Lo ya leído no se vuelve a leer.
- **FR-007**: Los cuatro topes se cambian con variables de entorno, iguales en los dos equipos. Un valor que no sea un entero mayor o igual que 1 detiene el arranque con un mensaje que nombra la variable.

## Valores y su respaldo

Los cuatro valores vienen del PR #172, que no traía mediciones. Se midieron el 2026-12-22 con la muestra privada de esta PC (74 PDF con 572 hojas y 16 `.docx`; solo recuentos) y con documentos ficticios.

| Tope | Valor | Variable | Máximo en la muestra | Qué cuesta el peor documento admitido |
|---|---|---|---|---|
| Páginas de un PDF | 300 | `EXTRACCION_MAX_PAGINAS` | 27 | Unos 22 minutos de OCR en la PC (13,9 páginas por minuto, F76) y unos 108 en el servidor, cinco veces más lento (F81) |
| Píxeles de una hoja dibujada a 200 ppp | 50 millones | `EXTRACCION_MAX_PIXELES` | 3,9 millones (todas A4) | Unos 760 MB por cada hoja que se lee a la vez (15 MB por millón de píxeles) |
| Tamaño descomprimido | 200 MB | `EXTRACCION_MAX_DESCOMPRIMIDO` (en bytes) | 1,3 MB de XML; 3,6 MB con imágenes | Unos 600 MB (3 veces el XML, en `.docx` y en `.xlsx`) |
| Razón de compresión | 100 | `EXTRACCION_MAX_RAZON` | 18 en el XML de los `.docx` | El gasto lo limita el tamaño |

La muestra no trae ningún `.xlsx` ni `.odt`: para ellos el respaldo son libros ficticios, con una razón de 38 como máximo. Un documento bueno puede acercarse al tope de razón si es muy repetitivo: un `.docx` ficticio con un cuadro vacío de 800 celdas llega a 43, y uno de 4 000 celdas, a 109. Por eso también es ajustable.

Por aclarar con la notaría:

- **[NEEDS CLARIFICATION]** Páginas: ¿cuál es el documento más largo que se sube? El más largo de la muestra tiene 27 páginas; nada respalda que el corte deba estar en 300. Conviene decidirlo junto con el plazo de lectura que propone F84 (PR #178): 60 minutos cortarían en el servidor a partir de unas 165 páginas.
- **[NEEDS CLARIFICATION]** Píxeles: ¿se suben planos escaneados en A0? Una hoja A0 tiene 62 millones de píxeles a 200 ppp: hoy se lee y con este tope termina en error. Una A1 (31 millones) se sigue leyendo.

## Decisiones

Diferencias con el PR #172:

- **Una hoja enorme se rechaza; no se dibuja a menor resolución.** Leer por debajo de 200 ppp cambia campos (`docs/mediciones-ocr.md`) y no dejaría ningún aviso.
- **Se cuentan los bytes que salen.** El tamaño declarado lo escribe quien crea el archivo. Un `.docx` ficticio de 65 KB que declara 1 000 bytes pasa el tope del PR #172 y sube la memoria a 141 MB, porque Python descomprime hasta 1 GB antes de recortar a lo declarado.
- **En un `.docx` solo cuenta el XML.** Una hoja A4 casi en blanco (15 líneas o menos) pegada como imagen sin comprimir tiene una razón de 124 a 1 028. Contarla rechazaría un borrador bueno por una imagen que la lectura no abre.
- **Solo se admite *deflate*.** Python descomprime bzip2 y LZMA de golpe, y la propia comprobación gastaría la memoria: un `.docx` ficticio de 245 bytes en bzip2 la sube 197 MB.
- **Un `.doc` de Word no se revisa como ZIP.** Los dos `.doc` de la muestra llevan dentro un ZIP con el tema de Word y `zipfile.is_zipfile` los da por ZIP. En un `.doc` decide cómo empieza el archivo. Un `.odt` y un `.wordml` se revisan también si `is_zipfile` los reconoce, porque la subida los admite así aunque lleven bytes delante.
- **No se trae el tope de las imágenes sueltas.** La biblioteca de imágenes ya rechaza las de más de 179 millones de píxeles, y eso también termina en `ERROR`. Con 50 millones se rechazarían fotos de celular de 8192 × 6144.

## Fuera de alcance

Estos topes no cubren todas las formas de agotar la memoria o el tiempo. Al comprobarlos aparecieron tres que siguen abiertas, y el PR #172 tampoco las cubre:

- **Imágenes dentro de un PDF.** Para saber si una hoja es un escaneo, la lectura decodifica entera cada imagen que lleva, aunque la hoja sea A4. Un PDF ficticio de 214 KB con una imagen de 225 millones de píxeles sube la memoria 210 MB, y crece con la imagen.
- **Texto repetido de un `.xlsx`.** Un libro ficticio de 14 KB en el que 2 000 celdas comparten un texto de 10 000 letras da 19 MB de texto, y nombrar 50 veces la misma hoja da 50 veces el suyo. Lo descomprimido no crece, así que el tope no lo ve.
- **Una hoja de PDF con una capa de texto desmedida.** Gasta tiempo más que memoria: medio millón de letras en un archivo ficticio de 2 KB tardan 20 segundos, y con el doble de letras el tiempo se multiplica por cuatro. La acotaría un plazo por documento.

Además:

- Un mensaje que diga por qué no se leyó y qué hacer (dividir el PDF, por ejemplo). Hoy la pantalla pide volver a subirlo, y daría el mismo error.
- Los topes de intentos y de tiempo por documento (F84).
- El corregido y la vista del borrador, que vuelven a abrir el `.docx` original con sus imágenes.

## Seguridad

- **Quién**: sin cambios de permisos ni pantallas. El archivo lo sube un usuario con sesión, pero puede venir de un tercero.
- **Qué datos toca**: ninguno nuevo. El mensaje y el registro no llevan nombre, ruta ni contenido.
- **Qué se valida**: páginas, píxeles y tamaño descomprimido, en el worker y antes de gastar la memoria. Un ZIP que no se puede revisar tampoco se lee.

## UX (principio VIII)

- **Estado visible (1)**: el documento termina en «No se pudo procesar», no en «Procesando» sin fin.
- **Errores (9)**: el mensaje genérico de siempre, sin trazas técnicas. Decir el motivo queda fuera de alcance.
