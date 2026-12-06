# F82 · Numeración automática de Word en el texto del `.docx`

**Fecha**: 2026-12-03
**Estado**: implementado y medido con los borradores de la demo; sin desplegar.
**Alcance**: `adaptadores/extraccion.py`, `expedientes/services.py`, la regla de numeración de `nucleo/verificar.py` y pruebas.

## Origen

El 2026-12-03, en la pantalla de la demo, la regla de numeración de F79 avisó «Falta 2.2: después de 2.1 viene 2.3» en un proyecto que sí tiene el 2.2. Ese número lo pone Word con su numeración automática, y la lectura del `.docx` toma solo el texto escrito. La corrección FR-013 de F79 dejó de avisar ese caso, pero el texto sigue sin decir lo que se imprime. El usuario pidió leer la numeración automática de Word.

En los 50 borradores `.docx` de la demo hay 455 párrafos con numeración automática: 248 con letras («a)»), 146 con números («1.», «2.1») y 61 con viñetas. Ninguno numera por estilo.

## Historias

### Historia 1 · El texto trae los números que imprime Word (P1)

**Independent test**: un `.docx` ficticio con una lista «1.», «2.», subniveles «1.1», «1.2» y letras «a)», «b)» se lee con esos números al inicio de cada párrafo. Un párrafo sin numeración no cambia.

### Historia 2 · La numeración mixta ya no da falsos saltos (P1)

**Independent test**: un «2.1.» escrito, un «2.2» automático y un «2.3» escrito se leen «2.1.», «2.2» y «2.3», y la regla de numeración no avisa.

### Historia 3 · Solo se vuelve a leer lo que cambia (P2)

**Independent test**: con el cambio, un borrador `.docx` ya leído se relee solo; un PDF ya leído conserva su texto y no se pide de nuevo.

## Comportamiento

- **FR-001**: Cada párrafo con numeración automática empieza con su número tal como lo imprime Word. Lo separan del texto dos espacios si Word usa tabulación, un espacio o nada, según el documento.
- **FR-002**: Se escriben números («1», «01»), letras («a», «A») y romanos («i», «I»), solos o con los niveles superiores («2.1», «1.a)»), con el texto de cada nivel («%1)», «Art. %1.»). Las viñetas y los demás formatos (ordinales en letras, otros alfabetos) no se escriben, como hasta ahora.
- **FR-003**: La cuenta sigue a Word: una lista continúa aunque haya otros párrafos entre medio, «Reiniciar en 1» y «Establecer valor de numeración» se respetan, y un subnivel vuelve a empezar después de su nivel superior.
- **FR-004**: No cuentan los párrafos borrados con control de cambios ni la numeración que un cambio de formato controlado reemplazó. Un cuadro de texto se cuenta una sola vez.
- **FR-005**: El número sigue el «Todo mayúsculas» del párrafo (F39).
- **FR-006**: Cambia la versión del extractor solo para el `.docx`. El borrador `.docx` con original conservado se relee solo (F50) y se vuelve a confrontar; una minuta o un recaudo `.docx` aparece entre los documentos por volver a subir. Los PDF, las imágenes y los demás formatos conservan su texto y su caché.
- **FR-007**: La versión del `.docx` no depende del motor ni de los modelos de OCR, que no intervienen en su lectura.
- **FR-008**: Se retira FR-013 de F79: un salto en subnumerales o en artículos o cláusulas con número se avisa aunque llegue tras un único número escrito. Sube la versión del catálogo de reglas, así que los kardex se vuelven a confrontar.

## Decisiones

- FR-013 de F79 se mantuvo hasta medir F82 con los proyectos de la demo. Medido: con el texto de F82, FR-013 ya no evita ningún aviso falso en los 50 borradores de la demo ni en los 16 `.docx` de esta PC, y calla un salto real que llega tras un único número escrito. El 2026-12-06 el usuario decidió retirarlo en este mismo cambio (FR-008), para que no se quite sin F82: sin el texto de F82 volverían los avisos falsos.
- Queda el riesgo de la numeración que F82 no escribe (ligada a un estilo y ordinales en letras): con ella, sin FR-013, un salto puede ser falso. Ningún borrador medido la usa.

## Fuera de alcance

- La numeración ligada a un estilo (títulos numerados): ningún borrador de la demo la usa.
- Los `.doc`, `.rtf` y `.odt`: los convierte LibreOffice, que escribe su numeración.
- Los ordinales en letras que genera Word («PRIMERO» automático) y otros alfabetos.

## Seguridad

Sin cambios de permisos, datos ni dependencias. Las pruebas usan documentos ficticios. La medición con borradores de la demo informa solo conteos y rótulos de numeración, sin nombres ni textos.

## UX (principio VIII)

- **Lenguaje de la notaría (2)**: el texto y los avisos dicen lo que se imprime.
- **Prevenir errores (5)**: sin avisos falsos de numeración por los números de Word.

## Medición

**Documentos ficticios (2026-12-03)**: la cuenta coincide con la de LibreOffice 24.2. Se probaron reinicios, valores fijados, listas que continúan con otra lista entre medio y subniveles.

**Proyectos autorizados de esta PC (2026-12-03)**: 16 `.docx`, 12 con numeración automática. Solo conteos.

- Se escriben 328 números: 144 «a)», 92 «a.», 60 «1.», 22 «2.1», 6 «2.1.» y 4 «A.». Ninguna otra línea cambia. En dos documentos el número queda después de los espacios que ya dejaban las tabulaciones del párrafo; las reglas no ven esos espacios.
- Con FR-013, como estaba antes de FR-008, los avisos de cada regla son los mismos antes y después, y la ortografía no suma faltas.
- Sin FR-013, como queda con FR-008, la numeración pasa de 2 avisos a 1. El que se va es un salto falso en los subnumerales de una cláusula: el número que «falta» lo pone Word, como en la demo. El que queda sale igual con FR-013 y sin él, en un documento sin numeración automática.

**Borradores de la demo (2026-12-04, solo lectura)**: 50 borradores `.docx` con original, 27 con numeración automática. Solo conteos.

- Se escriben 394 números: 248 «a)», 110 «2.1» y 36 «1.». Coinciden uno a uno, y en el mismo orden, con los que imprime LibreOffice. Ninguna otra línea cambia. (En 17 borradores LibreOffice muestra además un «6.1» escrito a mano con un espacio delante, que ya estaba en el texto.)
- Con FR-013, los avisos de todas las reglas son los mismos antes y después; también la ortografía (23) y las personas (5).
- Sin FR-013, como queda con FR-008, la numeración pasa de 9 avisos a 0. Los 9 son «falta 2.2: después de 2.1 viene 2.3» en la cláusula SEGUNDA, el aviso falso que dio origen a F82.
