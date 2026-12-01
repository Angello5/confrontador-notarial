# F78 · Segundo lector de lecturas dudosas

**Feature Branch**: `feat/f78-segundo-lector`

**Created**: 2026-11-30

**Status**: Draft

**Input**: el usuario pidió que, una vez que el OCR y las reglas terminan, un lector local vuelva a revisar los documentos que el OCR leyó con dudas, para dar más certeza a la lectura y que la confrontación tenga menos errores. Las sugerencias actuales son muy generales y en su mayoría falsos positivos.

## Origen

- La notaría reportó una observación de severidad alta que proponía cambiar un apellido correcto: el OCR leyó mal una letra de un DNI escaneado (una N leída como S). El documento ya estaba marcado como «lectura que necesita revisión», pero el sistema igual propuso la corrección.
- Una lectura dudosa hoy produce el mismo tipo de observación que un error real del borrador. La abogada no puede distinguirlas sin abrir el documento.
- El usuario pidió probarlo en esta laptop, medirlo en la nube y decidir con los resultados.

## Constitución

Esta fase usa un modelo de visión que escribe el texto que lee: es un modelo generativo, y el principio I (constitución 2.3.0) prohíbe esos modelos en el ERP. La rama incluye la enmienda MAJOR 3.0.0 que lo admite con condiciones estrictas: local, sin red, versión fija, sin autoridad para fijar datos y apagado por defecto. Sin esa enmienda aprobada, la fase no se fusiona.

## Equipos

| Uso | Equipo |
|---|---|
| Destino | PC de la notaría: Intel Core i5-14400 (6 núcleos de rendimiento y 4 de eficiencia), 32 GB, Windows 11 Pro, sin tarjeta gráfica dedicada |
| Medición | Instancia de la demo en la nube |
| Desarrollo | Laptop: Intel Core i7-1360P, 16 GB. Solo para comprobar que funciona; sus tiempos no deciden nada |

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Una lectura equivocada no se convierte en una corrección (Priority: P1)

La abogada abre el resultado de una confrontación. Una observación de nombre sale de un DNI escaneado que el OCR leyó con dudas. El segundo lector volvió a leer esa página y leyó otra cosa. La observación aparece como «Verificar lectura», con las dos lecturas a la vista y la página de origen, y no ofrece corrección automática.

**Why this priority**: es el error que reportó la notaría y el que más confianza quita: el sistema propone «corregir» un dato correcto.

**Independent Test**: confrontar un kardex ficticio cuya fuente es una página dudosa con un nombre mal leído, con un segundo lector simulado que lee el nombre correcto, y comprobar la marca, las dos lecturas y que no hay corrección.

**Acceptance Scenarios**:

1. **Given** una observación cuyo dato de referencia sale de una página dudosa, **When** el segundo lector lee en esa página un valor parecido pero distinto, **Then** la observación se muestra como «Verificar lectura», con la lectura del OCR, la del segundo lector y la página, y sin corrección automática.
2. **Given** la misma situación, **When** el segundo lector lee exactamente el valor del OCR, **Then** la observación conserva su severidad y su corrección, y muestra «Lectura confirmada por un segundo lector».
3. **Given** la misma situación, **When** el segundo lector no encuentra nada parecido al valor o no responde, **Then** la observación queda como hoy y muestra «Segunda lectura no concluyente».
4. **Given** una observación cuyo dato sale de una página leída sin dudas o de un documento digital, **When** se confronta, **Then** no pasa por el segundo lector y queda como hoy.

---

### User Story 2 - La segunda lectura no hace esperar (Priority: P2)

La digitadora sube los documentos y el resultado aparece cuando termina la lectura y las reglas, como hoy. La segunda lectura corre después y, al terminar, el resultado se actualiza solo con las marcas.

**Why this priority**: el tiempo es lo que más afecta a la notaría; la verificación no puede sumar espera.

**Independent Test**: confrontar un kardex ficticio con una página dudosa y un segundo lector simulado que tarda; comprobar que el resultado sale antes y que las marcas aparecen después sin recargar.

**Acceptance Scenarios**:

1. **Given** un kardex con observaciones de páginas dudosas, **When** termina la confrontación, **Then** el resultado se muestra en seguida y avisa «Segunda lectura en curso».
2. **Given** la segunda lectura terminada, **When** la usuaria tiene abierto el resultado, **Then** las marcas aparecen sin recargar la página.
3. **Given** una página ya leída por el segundo lector con el mismo modelo, **When** se vuelve a confrontar, **Then** se reutiliza esa lectura y no se vuelve a leer.

---

### User Story 3 - Medir antes de activar (Priority: P3)

Mago Systems corre una medición sobre casos reales en el equipo de destino y obtiene, solo en cifras agregadas, cuántas lecturas confirma, cuántas lecturas equivocadas detecta, cuántas falsas alarmas da, cuánto tarda por página y si repite la misma lectura.

**Why this priority**: la constitución exige medir antes de cambiar la lectura, y la decisión de activarlo depende de esos números.

**Independent Test**: correr la medición sobre un juego ficticio con valores verdaderos conocidos y un lector simulado, y comprobar las cifras.

**Acceptance Scenarios**:

1. **Given** un juego de páginas con el valor verdadero de cada campo, **When** se mide, **Then** el informe da aciertos, detecciones, falsas alarmas, segundos por página y repetibilidad, sin nombres ni contenido de documentos.
2. **Given** la misma página leída dos veces con el mismo modelo, **When** se mide, **Then** el informe dice si las dos lecturas son idénticas.

---

### User Story 4 - Apagado, nada cambia (Priority: P1)

Con el interruptor apagado, que es el valor por defecto, el ERP se comporta exactamente como antes de esta fase.

**Why this priority**: es condición de la constitución para cualquier capa con modelos.

**Independent Test**: la suite actual pasa sin cambios con el interruptor apagado, y la huella de la corrida es la misma.

**Acceptance Scenarios**:

1. **Given** el interruptor apagado, **When** se confronta cualquier kardex, **Then** las observaciones, las correcciones y la huella son idénticas a las de hoy.

### Edge Cases

- El valor aparece varias veces en la página (dos personas con el mismo apellido): basta con encontrarlo una vez para confirmarlo.
- El segundo lector escribe el mismo valor con otras mayúsculas, tildes o espacios: se compara con la misma normalización que usan las reglas.
- El segundo lector «lee» algo que no está en la imagen: como no puede fijar datos, lo peor que causa es una marca «Verificar lectura» de más.
- Un documento largo (19 páginas) con una sola página dudosa: solo se vuelve a leer la página de la que sale el dato.
- El segundo lector no está disponible o pasa su tiempo máximo: la observación queda como hoy, con «Segunda lectura no disponible».
- La observación dice que el dato no aparece en el borrador: si el dato esperado sale de una página dudosa, se verifica igual.
- Se aplican correcciones: una observación marcada «Verificar lectura» nunca entra en el documento corregido.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: El segundo lector MUST estar apagado por defecto. Apagado, el ERP MUST dar las mismas observaciones, correcciones y huella que sin esta fase.
- **FR-002**: Solo MUST pasar por el segundo lector una observación de dato duro (nombre, número de documento, estado civil, monto o partida) cuyo valor de referencia salga de una página que el OCR marcó como lectura dudosa.
- **FR-003**: El segundo lector MUST leer la imagen de la página en el mismo equipo, sin conexión a internet, con archivos de modelo de versión fija cuya huella se comprueba antes de usarlos. Cada lectura MUST registrar qué modelo la hizo.
- **FR-004**: La comparación MUST usar la normalización de las reglas y dar uno de tres resultados: confirmada (el valor está en la segunda lectura), discrepante (hay un valor parecido pero distinto) o no concluyente (no hay nada parecido, o no hubo lectura).
- **FR-005**: Una observación discrepante MUST mostrarse como «Verificar lectura», con la lectura del OCR, la del segundo lector y la página de origen, y MUST quedar fuera de las correcciones automáticas.
- **FR-006**: Una observación confirmada MUST conservar su severidad y su corrección, y mostrar «Lectura confirmada por un segundo lector».
- **FR-007**: Una observación no concluyente MUST quedar como hoy, con la nota de que la segunda lectura no fue concluyente o no estuvo disponible.
- **FR-008**: El segundo lector MUST NOT crear, borrar ni cambiar el valor de ninguna observación: su único efecto son las marcas de FR-005 a FR-007.
- **FR-009**: La segunda lectura MUST correr después de mostrar el resultado, sin retrasarlo, y el resultado MUST actualizarse solo cuando termine.
- **FR-010**: La lectura de una página MUST guardarse por documento, página y modelo, y reutilizarse en las corridas siguientes. Con la misma página y el mismo modelo, la marca MUST ser la misma.
- **FR-011**: Cada confrontación MUST tener un tope de páginas y de tiempo por página para el segundo lector, configurables.
- **FR-012**: Las imágenes de página que se generan para el segundo lector MUST borrarse al terminar; las lecturas guardadas siguen las mismas reglas de conservación que el texto del OCR.
- **FR-013**: MUST existir una medición local que informe, solo en cifras agregadas, aciertos, detecciones, falsas alarmas, segundos por página y repetibilidad. La medición MUST NOT correr en integración continua.

### Key Entities

- **Segunda lectura**: el texto que el segundo lector leyó en una página. Se identifica por el documento, la página y el modelo; guarda el tiempo que tardó y si terminó bien.
- **Marca de verificación**: el resultado de comparar el valor de una observación con la segunda lectura de su página: confirmada, discrepante o no concluyente, con las dos lecturas.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: En el juego de evaluación, al menos 8 de cada 10 lecturas equivocadas que hoy producen una corrección falsa quedan marcadas «Verificar lectura».
- **SC-002**: Como máximo 1 de cada 20 lecturas correctas del OCR queda marcada «Verificar lectura» (falsas alarmas).
- **SC-003**: El segundo lector no cambia el valor de ninguna observación en ninguna prueba.
- **SC-004**: El resultado se muestra en el mismo tiempo que hoy, y las marcas de un kardex típico aparecen en menos de 2 minutos en el equipo de destino.
- **SC-005**: La misma página leída dos veces con el mismo modelo en el mismo equipo da la misma lectura en el 100 % de los casos medidos.
- **SC-006**: Con el interruptor apagado, el 100 % de las pruebas de regresión da el mismo resultado que hoy.

## Assumptions

- La marca de lectura dudosa por página que ya calcula el OCR es la señal de entrada; esta fase no la cambia.
- El segundo lector corre en el equipo que lee los documentos; en la laptop de desarrollo solo se comprueba que funciona.
- Los modelos candidatos son lectores de documentos de licencia abierta que corren en CPU: PaddleOCR-VL y GLM-OCR. La medición decide cuál se usa.
- El juego de evaluación sale de los casos que reportó la notaría y de páginas dudosas de la muestra privada; nunca entra al repositorio.
- Las reglas de negocio no cambian: el segundo lector solo informa sobre la lectura, no sobre el contenido de la escritura.
