# F80 · Copia literal de SUNARP contra el borrador

**Fecha**: 2026-12-03
**Estado**: implementado; cobertura con datos ficticios. Falta el CI y revisar la pantalla con una sesión iniciada.
**Alcance**: `adaptadores/extraccion.py`, `nucleo/copia_literal.py`, `nucleo/correccion.py`, `nucleo/catalogo_reglas.toml`, `expedientes/services.py`, `templates/expedientes/confrontacion.html`, `templates/expedientes/_campo_nombre.html` y pruebas.

## Origen

La notaría reportó en dos kardex que el ERP «no valida la información de la copia literal». En los dos, la copia literal llegaba como PDF con cada página escaneada y una línea de texto digital (solicitud y partida): esa línea bastaba para no pasar por OCR y los asientos no se leían (296 caracteres de un certificado de tres páginas). Leída, la copia literal tampoco se cotejaba: solo aportaba DNI y montos al catálogo general.

El 2026-12-03 el usuario eligió cotejar cuatro datos y mostrar la copia literal como una ficha, igual que las fichas RENIEC. Las cargas y gravámenes se muestran pero no se cotejan todavía.

## User Scenarios & Testing

### US1 · Leer la copia literal escaneada (P1)
Una copia literal con páginas escaneadas y un encabezado digital se lee entera: partida, titular, cuota ideal, áreas y asientos.

### US2 · Ver lo que inscribe el registro (P1)
En «Qué se extrajo de los documentos», la tabla «Inmuebles con copia literal» muestra partida, ubicación, titular actual, cuota ideal, área, cargas y el documento de procedencia.

### US3 · Avisar lo que el borrador contradice (P1)
1. **Partida**: el borrador cita una partida casi igual (hasta dos cifras distintas) a la inscrita → «debe decir» la inscrita. Si ninguna se parece, «Sin la partida de la copia literal». Las demás partidas (poderes, régimen patrimonial) no se corrigen con la del inmueble.
2. **Titular**: el DNI del titular actual no aparece en el borrador → «Sin el titular registral» debe decir nombre y DNI.
3. **Cuota ideal**: la copia literal inscribe el 100 % y el borrador habla de «acciones y derechos» → «debe decir la totalidad del inmueble».
4. **Área**: el borrador declara áreas y ninguna coincide con las inscritas (ocupada, techada o total) → «debe decir» las inscritas. Basta que una coincida.

## Requirements

- **FR-001**: Copia literal = texto con «CERTIFICADO LITERAL» y un rasgo de inmueble («PROPIEDAD INMUEBLE», «PREDIOS», «UNIDAD INMOBILIARIA»). La del Registro de Personas Naturales o Jurídicas no es de un inmueble y no se coteja.
- **FR-002**: Se leen dos formatos de SUNARP: el resumen («Titular(es) Actual», «Porcentaje de cuota ideal», «Area», «Situación») y el de asientos («Partida Registral N°», «ÁREA: Ocupada … Techada …», «… identificada con D.N.I. N° …, adquiere el dominio»). En el de asientos, el titular actual es el último que adquiere el dominio.
- **FR-003**: Lectura: spec 025 FR-002b.
- **FR-004**: Las observaciones son `COPIA_LITERAL`, severidad MEDIA, con el formato «hallado» debe decir «esperado» (detalle). No generan corrección automática: el abogado decide.
- **FR-005**: Núcleo puro (`nucleo/copia_literal.py`), sin dependencias nuevas. Sube la versión del catálogo para que las confrontaciones guardadas se recalculen.
- **FR-006**: Solo datos ficticios en las pruebas.

## Fuera de alcance (pendiente de la notaría)

- Cotejar cargas y gravámenes (hipotecas, embargos) con la declaración del borrador.
- Comparar la ubicación y los linderos con la descripción del inmueble.
