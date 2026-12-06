# F79 · Incongruencias con reglas y menos avisos falsos de ortografía

**Fecha**: 2026-12-02
**Estado**: implementado; cobertura con datos ficticios. Falta el CI y revisar la pantalla con una sesión iniciada.
**Alcance**: `nucleo/verificar.py`, `nucleo/ortografia.py`, `nucleo/correccion.py`, `nucleo/catalogo_reglas.toml`, `expedientes/services.py`, `templates/expedientes/_campo_nombre.html` y pruebas.

## Origen

El usuario reportó sugerencias sin sentido: a un nombre propio el sistema le sugiere «alado». También pidió que el sistema detecte incongruencias lógicas del proyecto: un ítem que falta en una numeración («PRIMERO, SEGUNDO, CUARTO») y un reparto que no suma 100 % («30, 30, 35»). El 2026-12-02 eligió ampliar las reglas y, aparte, probar un modelo generativo fuera del ERP.

Medido ese día con textos ficticios:

| Regla | Formas que detectaba |
|---|---|
| Numeración (`CORRELATIVO`, F30 y F41) | 4 de 12 |
| Reparto (`COPROPIEDAD`, F30 y F64) | 3 de 10, una con la suma equivocada |

Además, «TREINTA POR CIENTO, TREINTA POR CIENTO Y CUARENTA POR CIENTO» suma 100 % y se avisaba como 170 %: «CIENTO Y CUARENTA» se leía como 140.

Ese aviso sale de la ortografía (F23), no de la capa de sentido (F61). En la demo, la ortografía dejó 49 avisos de palabra desconocida en 8 actas de transferencia vehicular y 12 en 17 proyectos de kardex.

## Historias

### Historia 1 · Un nombre propio no es una errata (P1)

**Independent test**: un texto con nombres inventados tras «DON», «DOÑA», «NOTARIO», en una razón social, en una dirección y en la marca de un vehículo no da avisos; una errata en el mismo texto sí.

### Historia 2 · La numeración salteada se dice con claridad (P1)

**Independent test**: cada forma de numeración de la tabla, con un ítem quitado, da un aviso que nombra el ítem que falta; la misma forma completa no da ninguno.

### Historia 3 · El reparto se suma aunque esté en lista o en acciones (P1)

**Independent test**: 30, 30 y 35 en lista, en varias oraciones, en letras, en acciones, en aportes y en fracciones da un aviso con la suma; con 40 en lugar de 35 no da ninguno.

### Historia 4 · El precio y su forma de pago cuadran (P2)

**Independent test**: un precio con dos pagos que no lo suman da un aviso; si lo suman, ninguno.

### Historia 5 · La cláusula citada existe (P2)

**Independent test**: «CONFORME A LA CLÁUSULA QUINTA» en un proyecto de tres cláusulas da un aviso; la cita a otro documento, ninguno.

## Comportamiento

### Ortografía

- **FR-001**: Una palabra desconocida no se señala si está en un nombre propio por su contexto:
  - tras un tratamiento o cargo: don, doña, señor(a), doctor(a), abogado(a), notario(a), registrador(a), o justo antes de «notario(a)»;
  - en una razón social (hasta seis palabras antes de S.A.C., S.A., S.A.A., E.I.R.L. o S.R.L.) o tras «empresa», «sociedad», «banco» o «denominada»;
  - en la marca, modelo, versión, carrocería, color, combustible, categoría, motor o serie de un vehículo;
  - en una dirección: calle, avenida, jirón, urbanización, pasaje, distrito, provincia y similares.
- **FR-002**: Dentro de ese contexto sí se señala una palabra de ocho letras o más casi igual a una del diccionario («DEPARTAMENO»): es una errata y no un nombre.
- **FR-003**: La sugerencia solo se da si la palabra del diccionario está a una letra de diferencia (hasta seis letras) o a dos (siete o más). Si no, «Sin sugerencia».

### Numeración (`CORRELATIVO`)

- **FR-010**: Además de las cláusulas e incisos al inicio de línea, se revisan:

| Forma | Ejemplo con un ítem que falta |
|---|---|
| Subnumerales | `2.1`, `2.2`, `2.4` |
| Artículos con ordinal o con número | `ARTÍCULO PRIMERO.-`, `ARTÍCULO 1.-` |
| Cláusulas con número | `CLÁUSULA 1.-` |
| Incisos en el mismo párrafo | `A) …; B) …; D) …` |
| Ordinales en el mismo párrafo | `PRIMERO, QUE …; SEGUNDO, QUE …; CUARTO, QUE …` |

- **FR-011**: Una serie nueva (subnumeral, artículo o cláusula con número, en el mismo párrafo) solo se revisa si empieza en 1 y solo se avisa por un salto de hasta tres o por un número repetido. Así no se confunden decimales, citas de leyes ni remisiones («las cláusulas primera, segunda y cuarta»).
- **FR-013** (corrección del 2026-12-03, retirada el 2026-12-06): ~~en subnumerales y en artículos o cláusulas con número, un salto que llega tras un único número escrito no se avisa~~. Desde F82 el texto del `.docx` trae la numeración automática de Word (un «2.2» automático entre un «2.1.» y un «2.3» escritos a mano), así que ese salto vuelve a avisarse como cualquier otro (`specs/063-numeracion-word/`, FR-008).
- **FR-014** (corrección del 2026-12-03): si el proyecto repite las mismas cláusulas (por ejemplo, la minuta inserta), la misma observación de numeración o de suma sale una sola vez; la pantalla ya muestra sus apariciones («Aparición 1 de 2»).
- **FR-012**: El aviso dice qué falta: «Falta TERCERO: después de SEGUNDO viene CUARTO» o «CUARTO se repite». Las observaciones ya guardadas se ven como siempre.

### Reparto (`COPROPIEDAD`)

- **FR-020**: Los porcentajes en letras se leen desde la cuota anterior: «POR CIENTO Y CUARENTA» es 40, no 140.
- **FR-021**: También se suman las cuotas repartidas en una lista o en varias oraciones seguidas, una por oración, si cada una nombra a un dueño distinto, si todas traen un término de reparto, o si las anuncia una oración con un término de reparto terminada en «:».
- **FR-022**: No es reparto lo que habla de quórum, mayorías, votos, reserva legal, utilidades, mínimos o máximos, además de los intereses, moras y tasas de F64.
- **FR-023**: También se suman las fracciones (`1/3`, `1/3`, `1/4`) de una oración con un término de reparto: deben sumar la unidad.

### Sumas (`SUMA`, regla nueva, severidad MEDIA)

- **FR-030**: En la misma cláusula, las acciones o participaciones suscritas deben sumar el total declarado.
- **FR-031**: En la misma cláusula, los aportes deben sumar el capital, y el número de acciones por su valor nominal debe dar el capital. No se revisa si la cláusula cambia el capital (aumento, reducción) ni, para los aportes, si hay aportes en bienes.
- **FR-032**: En la misma cláusula, los pagos anunciados con «de la siguiente forma» (o similar) deben sumar el precio, con «n cuotas de S/ x» como n veces x. Si algún grupo de los importes suma el precio, no se avisa. No se revisa si los pagos hablan de intereses o impuestos, si un saldo no trae importe ni si el precio es por metro o por unidad.
- **FR-033**: No se comparan importes de monedas distintas.
- **FR-034 (kardex 73808)**: «LA SUMA (TOTAL) DE S/ X …» anunciada «de la siguiente manera» con sus pagos se suma igual que el precio. Como cada pago (cheque) consta uno por uno, el aviso corrige el total: «S/ X» debe decir la suma de los pagos.
- **FR-035 (kardex 73808)**: Un importe sin par en la minuta no se corrige con el importe más parecido de las fuentes si hay dos igual de parecidos (80,600.00 frente a 83,800.00 y 40,000.00): queda «no coincide con ninguna fuente».

### Remisiones (`REMISION`, regla nueva, severidad MEDIA)

- **FR-040**: Una cláusula citada con un número mayor que el de la última cláusula del proyecto se avisa: «Cita la cláusula QUINTA y el proyecto llega hasta la TERCERA».
- **FR-041**: No se avisa si la cita es a otro documento («DEL CONTRATO DE…», «DE LA ESCRITURA…») ni si el proyecto tiene menos de tres cláusulas reconocidas.

### Común

- **FR-050**: `SUMA` y `REMISION`, como `CORRELATIVO` y `COPROPIEDAD`, no generan corrección automática: decide el abogado.
- **FR-051**: Sube la versión del catálogo para que las confrontaciones guardadas se recalculen.

## Decisiones

- La severidad MEDIA de `SUMA` y `REMISION` es la de `CORRELATIVO` y `COPROPIEDAD`. Las severidades siguen pendientes de confirmar con la notaría (`specs/014-manifiesto-auditoria/spec.md`).
- No se revisa si las cuotas mensuales de un mutuo suman el capital: pueden incluir intereses.

## Fuera de alcance

- El modelo generativo: se prueba aparte, fuera del ERP. Integrarlo exige enmendar el principio I.
- Contradicciones entre cláusulas (cargas, gastos, entrega, facultades).

## Seguridad

Sin cambios de permisos, datos ni dependencias. Las pruebas usan solo nombres y números ficticios. La medición con kardex autorizados informa solo conteos y rótulos de numeración, sin nombres ni textos.

## UX (principio VIII)

- **Lenguaje de la notaría (2)** y **recuperarse de errores (9)**: cada aviso dice qué falta o cuánto suma y qué revisar.
- **Consistencia (4)**: mismos paneles, chips y lista que las demás observaciones.

## Medición

2026-12-02, sobre los 25 proyectos distintos con resultado en la demo (17 de kardex y 8 de transferencia vehicular), solo lectura y solo conteos:

| Avisos | Antes | Después |
|---|---|---|
| Numeración en kardex | 1 | 6. Los 5 nuevos son el mismo salto, de 2.1 a 2.3 |
| Numeración en transferencia vehicular | 3 | 3, y ahora dicen qué falta |
| Reparto, sumas y remisiones | 0 | 0 |
| Las demás reglas | — | Sin cambios |
| Palabras desconocidas en kardex | 12 | 10 |
| Palabras desconocidas en transferencia vehicular | 49 | 34 |
| De ellas, con sugerencia | 60 | 27 |

**2026-12-03, en la pantalla de la demo:** los 5 avisos del salto de 2.1 a 2.3 eran falsos. El 2.2 lo numera Word solo (numeración automática) y ese número no llega al texto. FR-013 los quita; el aviso de una cláusula que falta («falta CUARTA: después de TERCERA viene QUINTA», regla de F30) es real: ese proyecto pasa de la TERCERA a la QUINTA.

Hecho en F82 (`specs/063-numeracion-word/`): el texto del `.docx` trae la numeración automática de Word, como F39 con las mayúsculas, y FR-013 se retiró el 2026-12-06.

Con 16 documentos `.docx` autorizados de un equipo local, la numeración pasa de 1 a 3 avisos (los 2 nuevos, el mismo salto de 2.1 a 2.3: el documento no tiene un rótulo 2.2) y no hay avisos de reparto, sumas ni remisiones.

Con los textos ficticios del inicio, numeración y remisiones: 12 de 12; reparto y sumas: 10 de 10.
