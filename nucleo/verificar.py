"""Reglas deterministas de confrontación sobre texto y estructuras."""

import re
import unicodedata
from collections import Counter, namedtuple
from collections.abc import Mapping
from datetime import date

from rapidfuzz import fuzz, process
from rapidfuzz.distance import Levenshtein

IMGS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}
SEPARADOR_PAGINA = "\f"


Procedencia = namedtuple("Procedencia", "fuente pagina")
Pagina = namedtuple("Pagina", "fuente numero texto")
PaginaDescartada = namedtuple("PaginaDescartada", "fuente pagina tipo")
# F35: datos de una ficha RUC; ``numeros`` son las cifras de su domicilio fiscal.
Empresa = namedtuple("Empresa", "ruc razon domicilio numeros nro")


Persona = namedtuple(
    "Persona",
    "nombre documento procedencias estado estado_civil fecha_nacimiento domicilio distrito "
    "procedencia_estado_civil procedencia_fecha_nacimiento procedencia_domicilio procedencia_distrito "
    "fecha_emision emisiones_campos adjuntos conyuge procedencia_conyuge "
    "sexo procedencia_sexo",
    defaults=("CONFIRMADA",) + (None,) * 15,
)


class Catalogo(Mapping[str, frozenset[str]]):
    """Resultado puro con una vista histórica calculada, no almacenada."""

    __slots__ = (
        "personas",
        "partidas",
        "montos",
        "paginas_descartadas",
        "paginas_no_clasificadas",
        "menciones",
        "rucs",
        "direcciones",
        "vocabulario",
        "cantidades",
        "registrales",
        "empresas",
        "_fijo",
    )

    def __init__(
        self,
        personas,
        partidas=frozenset(),
        montos=frozenset(),
        paginas_descartadas=(),
        paginas_no_clasificadas=(),
        menciones=(),
        rucs=frozenset(),
        direcciones=frozenset(),
        vocabulario=(),
        cantidades=frozenset(),
        registrales=frozenset(),
        empresas=frozenset(),
    ):
        object.__setattr__(self, "personas", tuple(personas))
        object.__setattr__(self, "partidas", frozenset(partidas))
        object.__setattr__(self, "montos", frozenset(montos))
        object.__setattr__(self, "paginas_descartadas", tuple(paginas_descartadas))
        object.__setattr__(
            self, "paginas_no_clasificadas", tuple(paginas_no_clasificadas)
        )
        object.__setattr__(self, "menciones", tuple(menciones))
        object.__setattr__(self, "rucs", frozenset(rucs))
        # F22: más los domicilios RENIEC ya leídos de las personas.
        object.__setattr__(
            self,
            "direcciones",
            frozenset(direcciones)
            | {norm(p.domicilio) for p in self._registros() if p.domicilio},
        )
        # F22 ronda 2: palabras de las fuentes, para distinguir el ruido OCR.
        object.__setattr__(self, "vocabulario", Counter(vocabulario))
        # F30: (concepto, cifra) y (clase, valor); sin FALTA, por eso no son campos.
        object.__setattr__(self, "cantidades", frozenset(cantidades))
        object.__setattr__(self, "registrales", frozenset(registrales))
        # F35: fichas RUC de los recaudos; sin FALTA, como las de F30.
        object.__setattr__(self, "empresas", frozenset(empresas))
        object.__setattr__(self, "_fijo", True)

    def __setattr__(self, campo, valor):
        if hasattr(self, "_fijo"):
            raise AttributeError("Catalogo es de solo lectura")
        object.__setattr__(self, campo, valor)

    def _registros(self):
        for persona in self.personas:
            yield persona
            yield from persona.adjuntos or ()
        yield from self.menciones

    def __getitem__(self, campo: str) -> frozenset[str]:
        if campo == "NOMBRE":
            return frozenset(
                nombre
                for p in self._registros()
                for nombre in (p.nombre, p.conyuge)
                if nombre
            )
        if campo == "DNI":
            return frozenset(p.documento for p in self._registros() if p.documento)
        if campo == "PARTIDA":
            return self.partidas
        if campo == "MONTO":
            return self.montos
        if campo == "RUC":
            return self.rucs
        if campo == "DIRECCION":
            return self.direcciones
        raise KeyError(campo)

    def __iter__(self):
        return iter(("NOMBRE", "DNI", "PARTIDA", "MONTO", "RUC", "DIRECCION"))

    def __len__(self) -> int:
        return 6


RELLENO = re.compile(r"[=_.]{3,}|(?:-?/@/\s*)+")


def norm(t: str) -> str:
    # NFKD antes de upper: 'Nº' -> 'No' minuscula si se invierte el orden
    descompuesto = unicodedata.normalize("NFKD", t)
    sin_combinantes = []
    for c in descompuesto:
        if (
            c == "\N{COMBINING TILDE}"
            and sin_combinantes
            and sin_combinantes[-1] in "Nn"
        ):
            sin_combinantes[-1] = "Ñ"
        elif not unicodedata.combining(c):
            sin_combinantes.append(c)
    t = "".join(sin_combinantes).upper()
    return re.sub(r"\s+", " ", RELLENO.sub(" ", t)).strip()


RE_CUI = re.compile(r"\b(\d{8})\s*-\s*\d\b")
# CUI del RENIEC: 8 digitos + guion + verificador. El watermark (sello) no lo trae.

RE_DNI_DOC = re.compile(
    r"(?:DNI|IDENTIDAD|D[.]N[.]I[.]?|D[.]N[.]1[,.;]?)"
    r"\s*(?:(?:N[O°]?|NUMERO)\s*)?(?:[:,.]\s*)?(?<!\d)(\d{8})(?!\d)"
)
# En documentos el DNI viene rotulado y siempre tiene exactamente 8 digitos.
RE_DNI_BORRADOR = re.compile(
    r"(?:DNI|IDENTIDAD|D[.]N[.]I[.]?|D[.]N[.]1[,.;]?)"
    r"\s*(?:(?:N[O°]?|NUMERO|NRO[.]?)\s*)?(?:[:,.]\s*)?(?<!\d)(\d{6,10})(?!\d)"
)
# F19: en el borrador el rótulo basta; la longitud incorrecta es el error.

_ROTULO_RUC = (
    r"(?<![A-ZÑ])(?:R[.]?U[.]?C[.]?|REGISTRO UNICO DE CONTRIBUYENTES?)"
    r"\s*(?:(?:N[O°]?|NUMERO|NRO[.]?)\s*)?(?:[:,.]\s*)?(?<!\d)"
)
# [NEEDS CLARIFICATION] prefijos válidos del RUC; por defecto 10/15/16/17/20.
_RUC = r"(?:10|15|16|17|20)\d{9}"
RE_RUC_DOC = re.compile(_ROTULO_RUC + rf"({_RUC})(?!\d)")
RE_RUC_BORRADOR = re.compile(_ROTULO_RUC + r"(\d{9,13})(?!\d)")
# F22: como el DNI de F19, en el borrador el rótulo basta.

RE_PARTIDA = re.compile(
    r"(?<![A-ZÑ])(?:PARTIDA\s*(?:ELECTRONICA|REGISTRAL)?|FICHA\s*(?:REGISTRAL)?)"
    r"\s*(?:(?:N[O°]?|NUMERO|NRO)[.]?\s*)?(?:[:,.]\s*)?(P?\d{5,})"
)
# La forma corta PARTIDA N° también es valida en algunos actos.
# F30: la FICHA (sistema anterior a la partida electrónica) es el mismo dato.
# F35: también «NUMERO», «:» o sin rótulo de número, y el prefijo P de los predios.

# Miles en grupos de tres o sin separador: «47,00.00» es una lectura OCR que se
# comió un cero, no un monto, y nunca debe proponerse como corrección.
_CIFRA = r"(?<![\d,.])(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}(?!\d|,\d)"
RE_MONTO = re.compile(
    rf"(US\$|S/\.?|\$|(?<![A-ZÑ])(?:USD|SOLES|DOLARES(?: AMERICANOS)?))\s*({_CIFRA})"
    rf"|({_CIFRA})\s*(US\$|(?:USD|SOLES|DOLARES(?: AMERICANOS)?)(?![A-ZÑ]))"
)
# F27: moneda antes o después de la cifra. [NEEDS CLARIFICATION] "$" = dólares.
# «USD» (hoja resumen de los anexos) también es dólar.
# Para emparejar por posición, la lectura mal formada ocupa su lugar (ILEGIBLE):
# sin ella, los importes siguientes se correrían y se cruzarían con otro.
RE_MONTO_LEIDO = re.compile(
    r"(US\$|S/\.?|\$|(?<![A-ZÑ])(?:USD|SOLES|DOLARES(?: AMERICANOS)?))"
    r"\s*(\d[\d,]*\.\d{2})"
    r"|(\d[\d,]*\.\d{2})\s*(US\$|(?:USD|SOLES|DOLARES(?: AMERICANOS)?)(?![A-ZÑ]))"
)
ILEGIBLE = object()


def _monto(m: re.Match) -> str:
    """Valor comparable: los soles solo con la cifra (formato previo), el resto US$."""
    moneda, importe = m.group(1) or m.group(4), m.group(2) or m.group(3)
    return importe if moneda.startswith("S") else f"US$ {importe}"


def montos_de(t: str) -> list[str]:
    return [_monto(m) for m in RE_MONTO.finditer(t)]


_CONCEPTOS = (
    ("PRECIO", r"PRECIO(?: DE (?:VENTA|LA COMPRAVENTA|COMPRA))?"),
    ("TASACION", r"(?:VALOR DE )?TASACION|VALOR TASADO"),
    ("VALOR_COMERCIAL", r"VALOR COMERCIAL"),
    ("VALOR_REALIZACION", r"VALOR DE REALIZACION"),
    ("HIPOTECA", r"HIPOTECA|GRAVAMEN"),
)
_CUALQUIER_CONCEPTO = "|".join(patron for _, patron in _CONCEPTOS)
RE_CANTIDAD = re.compile(
    r"(?<![A-ZÑ])(?:"
    + "|".join(f"(?P<{c}>{p})" for c, p in _CONCEPTOS)
    + r")(?![A-ZÑ])"
    rf"(?:(?!(?<!S/)\.\s|(?<![A-ZÑ])(?:{_CUALQUIER_CONCEPTO})(?![A-ZÑ])).){{0,160}}?"
    r"(?<![\d,.])(?P<cifra>\d{1,3}(?:,\d{3})+\.\d{2}|\d+\.\d{2})(?!\d)"
)
# F30: la primera cifra con dos decimales tras el concepto, en la misma oración y
# antes de otro concepto; con o sin moneda. Un punto tras abreviatura corta la
# oración: se pierde la cantidad, no hay falso positivo.


def cantidades_de(t: str) -> list[tuple[str, str]]:
    """F30: (concepto, cifra) de cada precio, tasación, valor o hipoteca.

    La cifra es el monto de la hipoteca solo con la fórmula «hasta por» o el
    rótulo «monto del gravamen / de la hipoteca»: levantarla, cancelarla o la
    penalidad por no levantarla nombran la hipoteca sin dar su monto.
    """
    pares = []
    for m in RE_CANTIDAD.finditer(t):
        concepto = next(c for c, _ in _CONCEPTOS if m[c])
        if concepto == "HIPOTECA" and not (
            "HASTA POR" in t[m.end(concepto) : m.start("cifra")]
            or re.search(
                r"MONTO DE(?:L| LA)\s*$", t[max(0, m.start() - 15) : m.start()]
            )
        ):
            continue
        pares.append((concepto, m["cifra"]))
    return pares


_ZONAS_REGISTRALES = (
    "PIURA CHICLAYO MOYOBAMBA IQUITOS TRUJILLO PUCALLPA HUARAZ HUANCAYO LIMA CUSCO "
    "ICA AREQUIPA TACNA AYACUCHO"
).split()
# Sede de cada zona registral de SUNARP, de la I a la XIV.
_ROMANOS = {
    d + u: 10 * i + j
    for i, d in enumerate(("", "X", "XX", "XXX"))
    for j, u in enumerate(("", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX"))
    if i or j
}
_PARADAS_LUGAR = {
    *"A AL CON DE DEL EL EN LA LAS LOS N NO QUE SE Y".split(),
    *"ASIENTO BAJO DEPARTAMENTO DISTRITO FICHA PARTIDA PROVINCIA SEDE ZONA".split(),
}
_REGISTROS = (
    "PREDIOS|PROPIEDAD INMUEBLE|PROPIEDAD VEHICULAR|PERSONAS JURIDICAS|"
    "PERSONAS NATURALES|SOCIEDADES|MANDATOS Y PODERES|BIENES MUEBLES|TESTAMENTOS|"
    "SUCESIONES INTESTADAS"
)
# F74: un registro de personas describe a otra entidad del acto (la empresa que
# vende), no al bien: nunca «debe decir» un registro de bienes, ni al revés.
_REGISTROS_DE_BIENES = {
    "PREDIOS",
    "PROPIEDAD INMUEBLE",
    "PROPIEDAD VEHICULAR",
    "BIENES MUEBLES",
}
_DATOS_REGISTRALES = (
    (
        "ZONA",
        re.compile(
            r"(?<![A-ZÑ])ZONA REGISTRAL\s*(?:N[O°]?\.?\s*)?([IVX]+)(?![A-ZÑ])"
            r"(?:\s*[-–,]?\s*SEDE\s+([A-ZÑ]+))?"
        ),
    ),
    (
        "REGISTRO",
        re.compile(rf"(?<![A-ZÑ])REGISTRO (?:DE (?:LA )?)?({_REGISTROS})(?![A-ZÑ])"),
    ),
    (
        "OFICINA",
        re.compile(
            r"(?<![A-ZÑ])OFICINA REGISTRAL\s*(?:DE |DEL )?([A-ZÑ]+(?: [A-ZÑ]+){0,2})"
        ),
    ),
    (
        "PROVINCIA",
        re.compile(
            r"(?<![A-ZÑ])PROVINCIA(?: Y DEPARTAMENTO)?\s*(?:DE |:\s*)([A-ZÑ]+(?: [A-ZÑ]+){0,2})"
        ),
    ),
)
# F30 [NEEDS CLARIFICATION] «provincia» se lee como el lugar tras PROVINCIA DE;
# también puede ser la provincia de la oficina registral, que va en OFICINA.


def datos_registrales(t: str) -> list[tuple[str, str, re.Match]]:
    """F30: (clase, valor, match) de cada zona, registro, oficina y provincia.

    Un lugar (oficina, provincia) termina en la primera palabra de ``_PARADAS_LUGAR``.
    """
    datos = []
    for clase, patron in _DATOS_REGISTRALES:
        for m in patron.finditer(t):
            palabras = m[1].split()
            corte = len(palabras)
            if clase in {"OFICINA", "PROVINCIA"}:
                corte = next(
                    (
                        i
                        for i, w in enumerate(palabras)
                        if w in _PARADAS_LUGAR
                        and not (i == 0 and w in {"EL", "LA", "LOS", "LAS"})
                    ),
                    corte,
                )
            if valor := " ".join(palabras[:corte]):
                datos.append((clase, valor, m))
    return datos


RE_NOMBRE = re.compile(
    r"([A-ZÑ][A-ZÑ ]{8,60}?)[,.]{0,2}(?:\s*-)?\s*(?:DE\s+)?NACIONALIDAD"
    r"|CASAD[AO]\s+CON\s+([A-ZÑ][A-ZÑ ]{8,60}?)[,.]"
    # F45: las actas vehiculares escriben «NOMBRE, PERUANO,»; hasta 6 palabras.
    r"|\b((?:[A-ZÑ]+ ){1,5}[A-ZÑ]+),\s*PERUAN[OA]\b"
)
# Nombre en mayusculas antes de NACIONALIDAD o despues de CASAD@ CON.
RE_NOMBRE_APELLIDOS = re.compile(
    r"([A-ZÑ][A-ZÑ ]{2,60}),\s*([A-ZÑ][A-ZÑ ]{2,60})"
    r"\s+(?:DE\s+)?NACIONALIDAD"
)

RE_RENIEC = {"nom": "NOMBRES", "pat": "APELLIDO PATERNO", "mat": "APELLIDO MATERNO"}
# Valor de «Sexo» o «Estado civil» que quedó suelto cuando la marca de agua tapó
# su rótulo: nunca es nombre ni apellido.
_VALORES_NO_NOMBRE = re.compile(r"(?:FEMENIN|MASCULIN|SOLTER|CASAD|VIUD|DIVORCIAD)[AO]")
# Rótulo ``Texto:`` al inicio de línea; su valor nunca es el de otro rótulo (F18).
_ROTULO = re.compile(r"[A-Za-zÁÉÍÓÚÑáéíóúñ .]{3,40}:")


def _primera_celda_siguiente(lineas: list[str], indice: int) -> str:
    """Valor que el escaneo bajó a la línea siguiente, si no es otro rótulo."""
    if indice + 1 == len(lineas) or _ROTULO.match(
        siguiente := lineas[indice + 1].strip()
    ):
        return ""
    return re.split(r"\s{2,}", siguiente)[0]


STOP = {
    "DE",
    "DEL",
    "LA",
    "EL",
    "LOS",
    "LAS",
    "Y",
    "CON",
    "UNA",
    "OTRA",
    "PARTE",
    "CASADA",
    "CASADO",
    "SOLTERA",
    "SOLTERO",
    "QUIEN",
    "SENOR",
    "SEÑOR",
    "NOTARIO",
    "A",
    "FAVOR",
    "QUE",
    "SE",
    "SU",
    "ES",
    "AMBOS",
    "CELEBRAN",
    "OTORGA",
    "ENTRE",  # F45: «CELEBRADA ENTRE NOMBRE, PERUANO»
    "CELEBRADA",
    "PERUANA",
    # Tratamientos, rótulos y forma de intervenir: la ficha RENIEC no los trae.
    *"SEÑORA SENORA SEÑORITA SENORITA DON DOÑA DONA SR SRA SRTA NOMBRE NOMBRES".split(),
    *"POR PROCEDE DERECHO PROPIO REPRESENTADA REPRESENTADO DEBIDAMENTE".split(),
}


def _sin_bordes(palabras: list[str]) -> list[str]:
    """Quita de los bordes artículos, tratamientos y la forma de intervenir."""
    while palabras and palabras[0] in STOP:
        palabras = palabras[1:]
    while palabras and palabras[-1] in STOP:
        palabras = palabras[:-1]
    return palabras


def _sin_fragmentos(cat) -> frozenset[str]:
    """Sin los nombres que son un tramo de otro completo: lecturas cortadas.

    Con fichas, el completo es el de la ficha, que nunca se descarta."""
    fichas = {p.nombre for p in getattr(cat, "personas", ()) if p.nombre}
    completos = fichas or cat["NOMBRE"]
    return frozenset(
        n
        for n in cat["NOMBRE"]
        if n in fichas or not any(n != c and f" {n} " in f" {c} " for c in completos)
    )


def _nombres_marcados(t: str):
    """(nombre, es_mencion_de_conyuge) de cada nombre de RE_NOMBRE."""
    for grupos in RE_NOMBRE.findall(norm(t)):
        indice, nombre = next((i, g) for i, g in enumerate(grupos) if g)
        palabras = nombre.split()
        if "PARTE" in palabras:  # «LOS MUTUANTES Y DE LA OTRA PARTE <nombre>»
            palabras = palabras[len(palabras) - palabras[::-1].index("PARTE") :]
        w = _sin_bordes([x for x in palabras if len(x) > 1 or x in STOP])
        if 2 <= len(w) <= 7:
            yield " ".join(w), indice == 1


def nombres(t: str) -> list[str]:
    return [nombre for nombre, _ in _nombres_marcados(t)]


def menciones_de_conyuge(t: str) -> set[str]:
    """F74: nombres que solo aparecen tras «CASADO(A) CON»: no son comparecientes."""
    marcados = list(_nombres_marcados(t))
    return {n for n, conyuge in marcados if conyuge} - {
        n for n, conyuge in marcados if not conyuge
    }


def _sin_puntuacion_de_borde(valor: str) -> str:
    """Quita la puntuación suelta que el OCR deja pegada al valor («IRENE.»)."""
    return valor.strip(" .,;:·'\"|_-")


def nombre_reniec(raw: str) -> str | None:
    """Arma el nombre desde los rotulos del informe RENIEC (nombres + 2 apellidos).
    Lee por columnas: ocr_lineas separa celdas con dos espacios."""
    c = {}
    lineas = raw.splitlines()
    for j, linea in enumerate(lineas):
        celdas = [norm(x).rstrip(":") for x in re.split(r"\s{2,}", linea)]
        for i, cel in enumerate(celdas):
            for k, etq in RE_RENIEC.items():
                if cel != etq:
                    continue
                valor = celdas[i + 1] if i + 1 < len(celdas) else ""
                valor = _sin_puntuacion_de_borde(valor)
                if not valor.replace(" ", "").isalpha():
                    valor = _sin_puntuacion_de_borde(
                        norm(_primera_celda_siguiente(lineas, j))
                    )
                if valor.replace(" ", "").isalpha() and not (
                    _VALORES_NO_NOMBRE.fullmatch(valor)
                ):
                    c.setdefault(k, valor)
    return f"{c['nom']} {c['pat']} {c['mat']}" if len(c) == 3 else None


_TIPOS_DESCARTADOS = {"BLANCA_SEPARADOR", "SISGEN"}
_MARCAS_SISGEN = (
    "CONSULTA REALIZADA",
    "COINCIDENCIAS",
    "DOCUMENTO IDENTIFICATIVO",
    "N CONSULTA",
)


def clasificar_pagina(texto: str) -> str:
    """Clasifica por marcas estructurales, conservando lo que sea dudoso."""
    t = norm(texto)
    if not t:
        return "BLANCA_SEPARADOR"
    if sum(marca in t for marca in _MARCAS_SISGEN) >= 2:
        return "SISGEN"
    if (RE_CUI.search(t) or "APELLIDO PATERNO" in t) and all(
        etiqueta in t for etiqueta in RE_RENIEC.values()
    ):
        return "RENIEC"
    if "INFORMACION PERSONAL" in t and all(
        etiqueta in t for etiqueta in ("PRIMER APELLIDO", "SEGUNDO APELLIDO", "NOMBRES")
    ):
        return "BIOMETRICA"
    if "DECLARACION JURADA" in t or (
        "APELLIDOS" in t and "NOMBRES" in t and "DOCUMENTO DE IDENTIDAD" in t
    ):
        return "DECLARACION_JURADA"
    if (
        sum(marca in t for marca in ("PARTIDA", "ASIENTO", "CARGO", "IDENTIFICADO CON"))
        >= 2
    ):
        return "SUNARP"
    if "FICHA DE IDENTIDAD" in t or "DOCUMENTO NACIONAL DE IDENTIDAD" in t:
        return "IDENTIDAD"
    if nombres(t) or RE_DNI_DOC.search(t):
        return "PROSA"
    return "DESCONOCIDA"


def _sufijo(nombre: str) -> str | None:
    match = re.search(r"(?<!^)(\.[^.]+)$", nombre)
    return match.group(1).lower() if match else None


def _celdas(linea: str) -> list[str]:
    """Conserva la frontera de columnas que ``ocr_lineas`` marca con dos espacios."""
    celdas = []
    for celda in re.split(r"\s{2,}", linea):
        valor = norm(celda)
        if valor:
            celdas.append(valor)
    return celdas


def _linea_etiquetada(raw: str, etiqueta: str) -> str | None:
    """Lee campos de formularios sin interpretar números cercanos."""
    for linea in raw.splitlines():
        celdas = _celdas(linea)
        for indice, celda in enumerate(celdas):
            rotulo = re.sub(r"^\d+[.)]?\s*", "", celda).rstrip(":")
            if rotulo.startswith(f"{etiqueta}:"):
                return rotulo[len(etiqueta) + 1 :].lstrip()
            if rotulo != etiqueta or indice + 1 == len(celdas):
                continue
            resto = celdas[indice + 1]
            if etiqueta == "NOMBRES" and resto.startswith(("Y ", "DEL ")):
                continue
            return resto
        t = re.sub(r"^\d+[.)]?\s*", "", norm(linea))
        if not t.startswith(etiqueta):
            continue
        resto = t[len(etiqueta) :].lstrip(" :")
        if etiqueta == "NOMBRES" and resto.startswith(("Y ", "DEL ")):
            continue
        if resto:
            return resto
    return None


def _campo_reniec(raw: str, etiqueta: str) -> str | None:
    """Lee solo un rótulo al inicio de línea y su propia celda.

    Sin valor en la celda, lo toma de la línea siguiente (F18); una dirección
    así leída debe tener alguna palabra y un dígito o una abreviatura de vía:
    un número suelto es un fragmento, no una dirección.
    """
    lineas = raw.splitlines()
    for indice, linea in enumerate(lineas):
        celdas = re.split(r"\s{2,}", linea.strip())
        primera = celdas[0]
        rotulo, _, valor = primera.partition(":")
        if norm(rotulo) != etiqueta:
            continue
        valor = valor.strip() or (celdas[1].strip() if len(celdas) > 1 else "")
        if not valor:
            valor = _primera_celda_siguiente(lineas, indice)
            palabras = set(re.findall(r"[A-ZÑ]+", norm(valor)))
            if etiqueta == "DIRECCION" and not (
                palabras and (re.search(r"\d", valor) or _VIAS.keys() & palabras)
            ):
                valor = ""
        return valor or None
    return None


def _fecha_reniec(valor: str | None) -> date | None:
    # El OCR mete puntos o espacios entre dígitos: 12/05/1.978, 12/05/1 978.
    valor = valor and re.sub(r"(?<=\d)[.\s](?=\d)", "", valor)
    if not valor or not (
        coincide := re.fullmatch(r"([0-9]{2})([/\-])([0-9]{2})\2([0-9]{4})", valor)
    ):
        return None
    try:
        return date(int(coincide[4]), int(coincide[3]), int(coincide[1]))
    except ValueError:
        return None


def _sexo(valor: str | None) -> str | None:
    """F41: «Sexo: MASCULINO» de la consulta RENIEC; otra lectura no cuenta."""
    leido = norm(valor or "")
    if leido.startswith("MASC"):
        return "MASCULINO"
    return "FEMENINO" if leido.startswith("FEM") else None


def _campos_reniec(pagina: Pagina) -> dict:
    raw = pagina.texto
    civil = _campo_reniec(raw, "ESTADO CIVIL")
    civil = {
        "SOLTERA": "SOLTERO",
        "SOLTERO": "SOLTERO",
        "CASADA": "CASADO",
        "CASADO": "CASADO",
        "VIUDA": "VIUDO",
        "VIUDO": "VIUDO",
        "DIVORCIADA": "DIVORCIADO",
        "DIVORCIADO": "DIVORCIADO",
    }.get(norm(civil).rstrip(".") if civil else "")
    fecha = _fecha_reniec(_campo_reniec(raw, "FECHA DE NACIMIENTO"))
    emision = _fecha_reniec(_campo_reniec(raw, "FECHA DE EMISION"))
    valores = {
        "estado_civil": civil,
        "fecha_nacimiento": fecha,
        "domicilio": _campo_reniec(raw, "DIRECCION"),
        "distrito": _campo_reniec(raw, "DISTRITO DE DOMICILIO"),
    }
    origen = Procedencia(pagina.fuente, pagina.numero)
    sexo = _sexo(_campo_reniec(raw, "SEXO"))
    return {
        **valores,
        **{
            f"procedencia_{campo}": origen if valor is not None else None
            for campo, valor in valores.items()
        },
        "sexo": sexo,
        "procedencia_sexo": origen if sexo else None,
        "fecha_emision": emision,
        "emisiones_campos": tuple(
            emision if valor is not None else None for valor in valores.values()
        ),
    }


def _anotar_reniec(personas: list[Persona], pagina: Pagina, tipo: str) -> list[Persona]:
    if (
        tipo == "RENIEC"
        and len(personas) == 1
        and personas[0].nombre
        and personas[0].documento
    ):
        return [personas[0]._replace(**_campos_reniec(pagina))]
    return personas


_RE_PRENOMBRES = re.compile(r"PRE\w{0,3}BRES")  # el OCR lee «Prenembres»


def _nombre_tarjeta_dni(raw: str) -> str | None:
    """Nombre del DNI escaneado: cada rótulo trae su valor en la línea siguiente."""
    lineas = [norm(linea) for linea in raw.splitlines()]
    valores = {}
    for i, linea in enumerate(lineas[:-1]):
        for clave, rotulo in (("pat", "PRIMER APELLIDO"), ("mat", "SEGUNDO APELLIDO")):
            if linea == rotulo:
                valores[clave] = lineas[i + 1]
        if _RE_PRENOMBRES.fullmatch(linea):
            valores["nom"] = lineas[i + 1]
    if len(valores) == 3 and all(
        v.replace(" ", "").isalpha() for v in valores.values()
    ):
        return f"{valores['nom']} {valores['pat']} {valores['mat']}"
    return None


# Palabras de prosa que nunca van en unos apellidos: «DE», «LA»... sí pueden.
_PROSA = STOP - {"DE", "DEL", "LA", "LAS", "LOS", "Y", "EL"}


def _es_apellidos_coma_nombres(apellidos: str, nombres_propios: str) -> bool:
    """Solo es «APELLIDOS, NOMBRES» si lo de antes de la coma parece apellidos.

    En la prosa («…LA SOCIEDAD CONYUGAL, ALFREDO X DE NACIONALIDAD…») la coma
    separa cláusulas: no se reordena ni se pega la cláusula al nombre.
    """
    antes, despues = apellidos.split(), nombres_propios.split()
    return (
        0 < len(antes) <= 4
        and not _PROSA.intersection(antes)
        and bool(despues)
        and despues[0] not in STOP
    )


def _nombres_de_pagina(
    raw: str, tipo: str, es_pdf: bool, es_img: bool = False
) -> list[str]:
    t = norm(raw)
    out = list(nombres(t))
    if tipo == "IDENTIDAD" and (tarjeta := _nombre_tarjeta_dni(raw)):
        out.append(tarjeta)
    # Solo la coma delimita el orden ``APELLIDOS, NOMBRES``; no se reordena
    # ninguna línea de prosa que no tenga esa frontera explícita.
    if tipo in {"RENIEC", "BIOMETRICA", "SUNARP", "IDENTIDAD", "PROSA"}:
        out.extend(
            f"{nombres_propios.strip().removesuffix(' DE')} {apellidos.strip()}"
            for apellidos, nombres_propios in RE_NOMBRE_APELLIDOS.findall(t)
            if _es_apellidos_coma_nombres(apellidos, nombres_propios)
        )
    if tipo in {"RENIEC", "BIOMETRICA"}:
        if tipo == "BIOMETRICA":
            n = _linea_etiquetada(raw, "NOMBRES")
            pat = _linea_etiquetada(raw, "PRIMER APELLIDO")
            mat = _linea_etiquetada(raw, "SEGUNDO APELLIDO")
            reniec = " ".join(x for x in (n, pat, mat) if x)
        elif es_img or es_pdf:
            reniec = nombre_reniec(raw)
        else:
            reniec = None
        if reniec:
            out.append(reniec)
    if tipo == "DECLARACION_JURADA":
        apellidos = _linea_etiquetada(raw, "APELLIDOS")
        nombres_campo = _linea_etiquetada(raw, "NOMBRES")
        if apellidos and nombres_campo:
            out.append(f"{nombres_campo} {apellidos}")
    if es_pdf and (reniec := nombre_reniec(raw)):
        out.append(reniec)
    return list(dict.fromkeys(out))


def _documentos_de_pagina(raw: str, tipo: str, es_img: bool) -> list[str]:
    if tipo == "SISGEN":
        return []
    limpio = "\n".join(
        linea
        for linea in raw.splitlines()
        if not re.search(
            r"\b(?:OPERADOR|USUARIO|NOTARIO|TRANSACCION|VERIFICACION|RUC|TELEFONO|CORREO)\b",
            norm(linea),
        )
    )
    t = norm(limpio)
    if tipo == "IDENTIDAD" and not es_img:  # tarjeta (CUI) o prosa («DNI N° …»)
        return list(dict.fromkeys(RE_CUI.findall(t) or RE_DNI_DOC.findall(t)))
    if es_img or tipo == "RENIEC":
        return list(dict.fromkeys(RE_CUI.findall(t)))
    return list(dict.fromkeys(RE_DNI_DOC.findall(t)))


def _personas_de_pagina(pagina: Pagina, tipo: str) -> list[Persona]:
    """Registros de la página; el cónyuge de la declaración jurada no es uno."""
    conyuge = (
        _linea_etiquetada(pagina.texto, "NOMBRES Y APELLIDOS DEL CONYUGE")
        if tipo == "DECLARACION_JURADA"
        else None
    )
    personas = _registros_de_pagina(pagina, tipo, _nombre_clave(conyuge))
    if not conyuge:
        return personas
    origen = Procedencia(pagina.fuente, pagina.numero)
    declarantes = [indice for indice, p in enumerate(personas) if p.nombre]
    if len(declarantes) == 1:
        personas[declarantes[0]] = personas[declarantes[0]]._replace(
            conyuge=conyuge, procedencia_conyuge=origen
        )
    else:
        personas.append(
            Persona(
                None,
                None,
                (origen,),
                "SIN_FICHA",
                conyuge=conyuge,
                procedencia_conyuge=origen,
            )
        )
    return personas


def _registros_de_pagina(pagina: Pagina, tipo: str, excluido: str) -> list[Persona]:
    sufijo = _sufijo(pagina.fuente.rsplit("/", 1)[-1])
    es_img = bool(sufijo and sufijo in IMGS)
    procedencia = (Procedencia(pagina.fuente, pagina.numero),)

    def nombres_sin_excluido(raw):
        return [
            nombre
            for nombre in _nombres_de_pagina(raw, tipo, sufijo == ".pdf", es_img)
            if not excluido or _nombre_clave(nombre) != excluido
        ]

    # Una línea con nombre y documento es una frontera verificable. La usamos
    # primero para no cruzar a dos comparecientes de la misma página; los
    # formularios RENIEC/biométricos caen al bloque completo porque sus campos
    # viven en líneas distintas.
    # F74: el cónyuge mencionado («CASADO CON …») nunca se queda con el DNI.
    def titulares(texto, nombres_texto):
        conyuges = menciones_de_conyuge(texto)
        return [nombre for nombre in nombres_texto if nombre not in conyuges]

    asociados = []
    for linea in pagina.texto.splitlines():
        nombres_linea = titulares(linea, nombres_sin_excluido(linea))
        documentos_linea = _documentos_de_pagina(linea, tipo, es_img)
        if len(nombres_linea) == 1 and len(documentos_linea) == 1:
            asociados.append(
                Persona(nombres_linea[0], documentos_linea[0], procedencia)
            )
    if asociados:
        return _anotar_reniec(asociados, pagina, tipo)
    nombres_pagina = nombres_sin_excluido(pagina.texto)
    documentos = _documentos_de_pagina(pagina.texto, tipo, es_img)
    candidatos = titulares(pagina.texto, nombres_pagina)
    if len(candidatos) == 1 and len(documentos) == 1:
        return _anotar_reniec(
            [Persona(candidatos[0], documentos[0], procedencia)], pagina, tipo
        )
    personas = [
        Persona(nombre, None, procedencia, "SIN_DOCUMENTO") for nombre in nombres_pagina
    ]
    personas.extend(
        Persona(None, documento, procedencia, "REVISION_MANUAL")
        for documento in documentos
    )
    return personas


def _nombre_clave(nombre: str | None) -> str:
    """Normaliza solo nombres explícitos; no aproxima ni reordena prosa."""
    if not nombre:
        return ""
    limpio = norm(nombre)
    if "," in limpio:
        apellidos, nombres_propios = (parte.strip() for parte in limpio.split(",", 1))
        limpio = f"{nombres_propios} {apellidos}"
    return re.sub(r"[^A-ZÑ ]", " ", limpio).strip()


def _nombre_dudoso(uno: str, otro: str) -> bool:
    """Más de 2 ediciones o nombre truncado, sobre la clave sin espacios (F15)."""
    uno, otro = (_nombre_clave(n).replace(" ", "") for n in (uno, otro))
    corta, larga = sorted((uno, otro), key=len)
    return Levenshtein.distance(uno, otro) > 2 or (
        len(corta) < len(larga) and corta in larga
    )


def _rango_ficha(persona: Persona, tipo: str) -> tuple:
    """Menor manda: RENIEC, luego emisión más reciente; empate, orden de página."""
    fecha = persona.fecha_emision
    return (tipo != "RENIEC", fecha is None, -fecha.toordinal() if fecha else 0)


def unificar_personas(personas, tipos=None) -> tuple[Persona, ...]:
    """Unifica únicamente evidencia fuerte y conserva todo lo ambiguo.

    El criterio deliberadamente pierde unificaciones legítimas antes que
    atribuir un documento a otra persona: documento exacto más nombre exacto
    (admitiendo ``APELLIDOS, NOMBRES``), o nombre exacto cuando ambos bloques
    carecen de documento. Nombres parecidos nunca son una identidad.

    Con ``tipos`` (anclas de ``catalogo()``, F15) el documento exacto basta:
    manda el nombre de la mejor ficha y la variante queda como adjunto.
    """
    unificadas: list[Persona] = []
    rangos = []
    for posicion, persona in enumerate(personas):
        clave_nombre = _nombre_clave(persona.nombre)
        rango = _rango_ficha(persona, tipos[posicion]) if tipos else None
        fusion = None
        for indice, existente in enumerate(unificadas):
            if (
                persona.conyuge
                and existente.conyuge
                and _nombre_clave(persona.conyuge) != _nombre_clave(existente.conyuge)
            ):
                continue
            mismo_documento = (
                persona.documento
                and existente.documento
                and persona.documento == existente.documento
            )
            ambos_sin_documento = (
                not persona.documento
                and not existente.documento
                and clave_nombre
                and clave_nombre == _nombre_clave(existente.nombre)
            )
            if mismo_documento and (
                tipos or clave_nombre == _nombre_clave(existente.nombre)
            ):
                fusion = indice
                break
            if ambos_sin_documento:
                fusion = indice
                break
        if fusion is None:
            unificadas.append(persona)
            rangos.append(rango)
            continue
        existente = unificadas[fusion]
        nombre = existente.nombre or persona.nombre
        adjuntos = existente.adjuntos
        nombre_dudoso = False
        if tipos and clave_nombre != _nombre_clave(existente.nombre):
            ganadora, variante = (
                (persona, existente) if rango < rangos[fusion] else (existente, persona)
            )
            ajenas = {p for a in adjuntos or () for p in a.procedencias}
            nombre = ganadora.nombre
            adjuntos = (
                *(adjuntos or ()),
                Persona(
                    variante.nombre,
                    variante.documento,
                    tuple(p for p in variante.procedencias if p not in ajenas),
                ),
            )
            nombre_dudoso = _nombre_dudoso(ganadora.nombre, variante.nombre)
        if tipos:
            rangos[fusion] = min(rango, rangos[fusion])
        procedencias = tuple(
            dict.fromkeys((*existente.procedencias, *persona.procedencias))
        )
        estado = (
            "CONFIRMADA"
            if existente.documento or persona.documento
            else "SIN_DOCUMENTO"
        )
        campos = {}
        nombres_campos = ("estado_civil", "fecha_nacimiento", "domicilio", "distrito")
        emisiones = []
        conflicto = False
        for posicion, campo in enumerate(nombres_campos):
            anterior = getattr(existente, campo)
            nuevo = getattr(persona, campo)
            fecha_anterior = (
                existente.emisiones_campos or (existente.fecha_emision,) * 4
            )[posicion]
            fecha_nueva = (persona.emisiones_campos or (persona.fecha_emision,) * 4)[
                posicion
            ]
            conflicto |= (
                anterior is not None and nuevo is not None and anterior != nuevo
            )
            usar_nueva = anterior is None or (
                nuevo is not None
                and fecha_nueva is not None
                and (fecha_anterior is None or fecha_nueva > fecha_anterior)
            )
            elegida = persona if usar_nueva else existente
            campos[campo] = getattr(elegida, campo)
            campos[f"procedencia_{campo}"] = getattr(elegida, f"procedencia_{campo}")
            emisiones.append(fecha_nueva if usar_nueva else fecha_anterior)
        unificadas[fusion] = existente._replace(
            nombre=nombre,
            documento=existente.documento or persona.documento,
            procedencias=procedencias,
            adjuntos=adjuntos,
            conyuge=existente.conyuge or persona.conyuge,
            procedencia_conyuge=existente.procedencia_conyuge
            or persona.procedencia_conyuge,
            sexo=existente.sexo or persona.sexo,
            procedencia_sexo=existente.procedencia_sexo
            if existente.sexo
            else persona.procedencia_sexo,
            estado="REVISION_MANUAL"
            if conflicto
            or nombre_dudoso
            or "REVISION_MANUAL" in (existente.estado, persona.estado)
            else estado,
            fecha_emision=max(
                (
                    fecha
                    for fecha in (existente.fecha_emision, persona.fecha_emision)
                    if fecha
                ),
                default=None,
            ),
            emisiones_campos=tuple(emisiones) if any(emisiones) else None,
            **campos,
        )
    documentos = {}
    for persona in unificadas:
        if persona.documento and persona.nombre:
            documentos.setdefault(persona.documento, set()).add(
                _nombre_clave(persona.nombre)
            )
    return tuple(
        persona._replace(
            estado="REVISION_MANUAL"
            if persona.documento and len(documentos.get(persona.documento, ())) > 1
            else persona.estado,
        )
        for persona in unificadas
    )


def _catalogo_borrador(borrador) -> Catalogo:
    if isinstance(borrador, Catalogo):
        return borrador
    if isinstance(borrador, str):
        return catalogo({"borrador": borrador})
    raise TypeError("borrador debe ser texto o Catalogo")


def comparar_personas(fuente: Catalogo, borrador) -> tuple[dict, ...]:
    """Compara titulares de documentos sin alterar las reglas históricas."""
    if not isinstance(fuente, Catalogo):
        raise TypeError("fuente debe ser Catalogo")
    destino = _catalogo_borrador(borrador)
    # Titular = ancla; pertenencia del documento = cualquier fuente (research D8).
    por_nombre = {}
    for persona in fuente.personas:
        if persona.nombre:
            por_nombre.setdefault(_nombre_clave(persona.nombre), []).append(persona)
    documentos = fuente["DNI"]

    observaciones = []
    vistos = set()
    for persona in destino._registros():
        if not persona.documento:
            continue
        nombre_clave = _nombre_clave(persona.nombre)
        titulares = por_nombre.get(nombre_clave, []) if nombre_clave else []
        titular = titulares[0] if len(titulares) == 1 else None
        esperado = titular.documento if titular else None
        if (
            titular
            and esperado
            and esperado != persona.documento
            and persona.documento in documentos
        ):
            observacion = {
                "tipo": "DOCUMENTO_CRUZADO",
                "nombre": persona.nombre,
                "documento_hallado": persona.documento,
                "documento_esperado": esperado,
                "procedencias": titular.procedencias,
            }
        elif persona.documento not in documentos:
            observacion = {
                "tipo": "DOCUMENTO_SIN_TITULAR",
                "nombre": persona.nombre,
                "documento_hallado": persona.documento,
                "documento_esperado": None,
                "procedencias": (),
            }
        else:
            continue
        clave = (
            observacion["tipo"],
            observacion["nombre"],
            observacion["documento_hallado"],
            observacion["documento_esperado"],
        )
        if clave not in vistos:
            observaciones.append(observacion)
            vistos.add(clave)
    return tuple(observaciones)


_RE_SIN_FICHA = re.compile(r"\[SIN_FICHA\] «([^»]*)»")


def sin_ficha_por_persona(reglas: list[str], personas: tuple[dict, ...]):
    """F51: un solo aviso SIN_FICHA por persona, el de su nombre.

    Sin ficha (F38), el DNI que el borrador le asigna no tiene contra qué
    verificarse: sobran su DOCUMENTO_SIN_TITULAR (ALTA) y el aviso de ese DNI.
    El aviso repetido de un mismo valor también sobra: se ubica en la misma línea.
    """
    sin_ficha = {m[1] for r in reglas if (m := _RE_SIN_FICHA.match(r))}
    redundantes = [
        p
        for p in personas
        if p["tipo"] == "DOCUMENTO_SIN_TITULAR" and p["nombre"] in sin_ficha
    ]
    vistos = {p["documento_hallado"] for p in redundantes}
    salida = []
    for regla in reglas:
        if m := _RE_SIN_FICHA.match(regla):
            if m[1] in vistos:
                continue
            vistos.add(m[1])
        salida.append(regla)
    return salida, tuple(p for p in personas if p not in redundantes)


_REPRESENTACION = re.compile(
    r"(?<![A-ZÑ])(?:REPRESENTACION|REPRESENTANTE|APODERAD[AO])(?![A-ZÑ])"
)
_CIVIL_BORRADOR = re.compile(
    r"\b(CASAD[AO](?:\s+(?:CON|BAJO))?|SOLTER[AO]|VIUD[AO]|DIVORCIAD[AO]|CONVIVIENTE)\b"
)
# Estado civil sin rellenar: norm() quita los puntos de la plantilla y queda la coma.
_CIVIL_EN_BLANCO = re.compile(r"ESTADO\s+CIVIL\s*(?:,|;|DE\s+OCUPACION)")
_ESTADO_DEL_MARCADOR = (
    ("SOLTER", "SOLTERO"),
    ("CASAD", "CASADO"),
    ("VIUD", "VIUDO"),
    ("DIVORCIAD", "DIVORCIADO"),
)
_VIAS = {
    "AV": "AVENIDA",
    "JR": "JIRON",
    "CA": "CALLE",
    "PSJ": "PASAJE",
    "MZ": "MANZANA",
    "LT": "LOTE",
    "URB": "URBANIZACION",
    "AAHH": "ASENTAMIENTO HUMANO",
    "ASENT": "ASENTAMIENTO",
    "ASOC": "ASOCIACION",
    "COOP": "COOPERATIVA",  # F45: RENIEC abrevia «COOP.»
    "DPTO": "DEPARTAMENTO",
    "INT": "INTERIOR",
    "N": "NUMERO",
    "Nº": "NUMERO",
    "N°": "NUMERO",
    "SN": "SIN NUMERO",
}


def _clausula_persona(texto: str, nombre: str, documento: str) -> str | None:
    lineas = [norm(linea) for linea in texto.splitlines()]
    t = "\n".join(lineas)
    nombre_exacto = rf"(?<![A-ZÑ]){re.escape(_nombre_clave(nombre))}(?![A-ZÑ])"
    dni = rf"(?<!\d){re.escape(documento)}(?!\d)"
    # La carátula repite el nombre: primero la línea de comparecencia.
    for patron, con_civil in ((dni, True), (nombre_exacto, True), (dni, False)):
        for linea in lineas:
            if re.search(patron, linea) and (
                not con_civil or _CIVIL_BORRADOR.search(linea)
            ):
                return linea
    match = re.search(nombre_exacto, t)
    if not match:
        return None
    limites = list(re.finditer(r"\.\s+|\n", t[: match.start()]))
    inicio = limites[-1].end() if limites else 0
    if not t[inicio : match.start()].strip() and limites:
        inicio = limites[-2].end() if len(limites) > 1 else 0
    fin = re.search(r"\.\s+|\n", t[match.end() :])
    return t[inicio : match.end() + fin.start() if fin else len(t)]


def _direccion_palabras(texto: str) -> list[str]:
    sin_tildes = "".join(
        c
        for c in unicodedata.normalize("NFKD", texto.upper())
        if not unicodedata.combining(c)
    )
    sin_tildes = re.sub(r"\bS\s*/\s*N\b", " SN ", sin_tildes)
    sin_tildes = re.sub(r"N[°º]", " N ", sin_tildes).replace("#", " INTERIOR ")
    # RENIEC abrevia «ASENT.H.» y «AA.HH.», y pega el número: «LT6», «MZ.44».
    # F58: el OCR lee «ASENT, H.» y pega la letra de la manzana: «MZ. OLT.».
    sin_tildes = re.sub(r"\b(?:ASENT[.,]?\s*H|AA[.,]?\s*HH)\b\.?", " AAHH ", sin_tildes)
    sin_tildes = re.sub(r"\bMZ\.?\s*([A-Z])(?=LT(?![A-Z]))", r"MZ \1 ", sin_tildes)
    sin_tildes = re.sub(r"\bP\.?\s*J\b\.?", " PUEBLO JOVEN ", sin_tildes)
    sin_tildes = re.sub(r"\b(MZ|LT|DPTO|INT)(?=\d)", r"\1 ", sin_tildes)
    tokens = re.findall(r"[A-Z0-9]+", sin_tildes)
    # «LOTE 05» y «LT.5» son el mismo número.
    tokens = [t.lstrip("0") or "0" if t.isdigit() else t for t in tokens]
    return [palabra for token in tokens for palabra in _VIAS.get(token, token).split()]


def _direccion_tokens(texto: str) -> Counter:
    return Counter(_direccion_palabras(texto))


# F37: tipo de habilitación urbana; omitirlo o cambiarlo es un aviso leve.
_HABILITACION = Counter(
    "ASENTAMIENTO HUMANO PUEBLO JOVEN URBANIZACION ASOCIACION COOPERATIVA "
    "CONJUNTO HABITACIONAL AGRUPACION FAMILIAR".split()
)
RE_DOMICILIO_CONTRACTUAL = re.compile(
    r"DOMICILIO\s+PARA\s+(?:LOS\s+)?EFECTOS\s+(?:DE\s+ESTE|DEL\s+PRESENTE)\s+"
    r"CONTRATO\s+EN\s+(.{5,200}?)"
    r"(?=,\s*(?:DISTRITO|PROVINCIA|DEPARTAMENTO)\b|,\s*CON\s+DOMICILIO|;)"
)


def domicilios_contractuales(textos) -> list[str]:
    """F37: domicilios que la minuta fija «para efectos de este contrato»."""
    return [m[1] for t in textos for m in RE_DOMICILIO_CONTRACTUAL.finditer(norm(t))]


_ROTULO_DIRECCION_FUENTE = re.compile(
    r"(?<![A-ZÑ])(?<!DE )(?:CON DOMICILIO(?: LEGAL| FISCAL)? EN|DOMICILIAD[AO] EN"
    r"|DOMICILIO(?: LEGAL| FISCAL)?(?: EN)?|DIRECCION"
    r"|UBICAD[AO] EN|SIT[AO] EN|UBICACION(?: DEL PREDIO| DEL INMUEBLE)?)(?![A-ZÑ])[\s:|]*"
)
# «DISTRITO DE DOMICILIO» y similares rotulan otra cosa: de ahí el (?<!DE ).
_ROTULO_DIRECCION_BORRADOR = re.compile(
    r"(?<![A-ZÑ])(?:CON DOMICILIO|DOMICILIAD[AO]|DOMICILIO LEGAL|UBICAD[AO]|SIT[AO])"
    r" EN(?![A-ZÑ])[\s:]*"
)
# F30: «UBICADO EN» y «SITO EN» rotulan la dirección del bien.
_PALABRAS_VIA = {via.split()[0] for via in _VIAS.values()} - {"NUMERO", "SIN"}


_OFICIO_NOTARIAL = re.compile(r"(?:OFICIO|DESPACHO) NOTARIAL\s*$|NOTARIA\s*$")


def _direcciones(texto: str, rotulo: re.Pattern) -> list[str]:
    """F22: tramos tras el rótulo hasta el fin de cláusula, línea por línea.

    F45: un tramo termina en el rótulo siguiente («UBICADO EN … CON DOMICILIO
    EN …» son dos direcciones) y la del oficio notarial no es de ninguna parte.
    """
    out = []
    for linea in texto.splitlines():
        # Dos espacios separan celdas (``ocr_lineas``): una celda cierra el tramo.
        t = norm(" | ".join(re.split(r"\s{2,}", linea.strip())))
        rotulos = list(rotulo.finditer(t))
        for m, siguiente in zip(rotulos, [*rotulos[1:], None]):
            if _OFICIO_NOTARIAL.search(t[max(0, m.start() - 40) : m.start()]):
                continue
            tramo = re.split(
                r"\||;|,\s*(?:DISTRITO|PROVINCIA|DEPARTAMENTO)\b",
                t[m.end() : siguiente.start() if siguiente else None],
            )[0]
            # ponytail: un punto tras palabra de hasta 4 letras es abreviatura
            # (AV., JR., MZ.); si una vía corta cierra la cláusula, se arrastra texto
            # y la similitud baja: se pierde la observación, no hay falso positivo.
            for punto in re.finditer(r"([A-ZÑ0-9]*)\.(?=\s|$)", tramo):
                if not (punto[1].isalpha() and len(punto[1]) <= 4):
                    tramo = tramo[: punto.end() - 1]
                    break
            if tramo := tramo.strip(" ,."):
                out.append(tramo)
    return out


def _palabras_clave(texto: str) -> list[str]:
    # El «N°» delante del número es opcional en la escritura.
    return [w for w in _direccion_palabras(texto) if w not in {"NUMERO", "NO", "NRO"}]


def _clave_direccion(texto: str) -> str:
    return " ".join(_palabras_clave(texto))


def _sustitucion(fuente: Counter, tramo: Counter, vocabulario) -> bool | None:
    """F22 ronda 2: None si es otra dirección; si no, ¿hay una sustitución real?

    El borrador puede agregar (interior, distrito, referencia); solo cuenta lo
    que falta de la fuente y trae pareja en el borrador.
    """
    faltan = fuente - tramo
    sobran = tramo - fuente
    if sum(faltan.values()) > sum((fuente & tramo).values()):
        return None
    real = False
    for w in sorted(faltan.elements()):
        candidatas = sorted(v for v in sobran if v.isdigit() == w.isdigit())
        if w.isdigit():
            if not candidatas:
                return None
            pareja, real = candidatas[0], True
        else:
            pareja = min(
                candidatas, key=lambda v: Levenshtein.distance(w, v), default=None
            )
            if len(w) < 4 or pareja is None or Levenshtein.distance(w, pareja) > 2:
                return None
            # [NEEDS CLARIFICATION] sin diccionario en el núcleo: la palabra de la
            # fuente vale si se lee dos veces y la del borrador no está en fuentes.
            real = real or (
                vocabulario[pareja] == 0 and (vocabulario[w] >= 2 or w in _PALABRAS_VIA)
            )
        sobran[pareja] -= 1
        sobran = +sobran
    return real


def _direcciones_observadas(
    fuente, borrador: str, vocabulario
) -> list[tuple[str, str]]:
    """F22: (hallado, esperado) por cada mención con una sustitución real."""
    claves = {}
    for direccion in sorted(fuente):
        claves.setdefault(_clave_direccion(direccion), direccion)
    claves.pop("", None)
    cuentas = {c: Counter(c.split()) for c in claves}
    obs = []
    for tramo in _direcciones(borrador, _ROTULO_DIRECCION_BORRADOR):
        palabras = Counter(_palabras_clave(tramo))
        if any(c <= palabras for c in cuentas.values()):
            continue
        for clave, cuenta in cuentas.items():
            if _sustitucion(cuenta, palabras, vocabulario):
                obs.append((tramo, claves[clave]))
                break
    return obs


_BIEN_PROPIO = re.compile(
    r"SIN\s+(?:LA\s+)?INTERVENCION\s+DE\s+SU\s+CONYUGE|BIEN(?:ES)?\s+PROPIOS?"
)
_FILA_DOMICILIO = re.compile(r"(?:CON\s+)?(?:DOMICILIO|DIRECCION)\b")


def _con_filas_de_domicilio(lineas: list[str], i: int) -> str:
    """La línea de la persona y las filas de domicilio que la siguen en un cuadro
    (sin otro DNI): el domicilio de otra persona no satisface el suyo."""
    tramo = [lineas[i]]
    for siguiente in lineas[i + 1 : i + 3]:
        n = norm(siguiente)
        if not _FILA_DOMICILIO.match(n) or RE_DNI_DOC.search(n):
            break
        tramo.append(siguiente)
    return " ".join(tramo)


# F41: concordancia de género con el sexo de RENIEC. El participio tras «haber»
# es invariable («haberse identificado»); los plurales y «nacionalidad peruana»
# no se refieren a una persona.
_PARTICIPIO_PERSONA = re.compile(
    r"(?<![A-ZÑ])(IDENTIFICAD|DOMICILIAD|CASAD|SOLTER|VIUD|DIVORCIAD)([AO])(?![A-ZÑ])"
)
_AUXILIAR = re.compile(r"(?<![A-ZÑ])(?:HABER(?:SE)?|HA|HAN|HABIENDO(?:SE)?|SIDO)\s+$")
_TITULO = re.compile(r"(?<![A-ZÑ])(SEÑORA|SEÑOR|DOÑA|DON|SRA|SR)\.?\s+$")
_TITULO_GENERO = {
    "SEÑORA": "A",
    "DOÑA": "A",
    "SRA": "A",
    "SEÑOR": "O",
    "DON": "O",
    "SR": "O",
}
_TITULO_EN = {
    "A": {"SEÑOR": "SEÑORA", "DON": "DOÑA", "SR": "SRA"},
    "O": {"SEÑORA": "SEÑOR", "DOÑA": "DON", "SRA": "SR"},
}
# Fórmulas del notario sobre quien otorga; los términos del contrato («EL
# CLIENTE», «EL MUTUATARIO») son definidos y no cambian con la persona.
_FORMULAS_GENERO = (
    re.compile(
        r"(?<![A-ZÑ])(EL|AL|DEL|LA)\s+(?:MISM[OA]\s+)?(?:OTORGANTE|COMPARECIENTE)(?![A-ZÑ])"
    ),
    re.compile(r"(?<![A-ZÑ])QUEDANDO\s+ADVERTID([OA])(?![A-ZÑ])"),
    # con artículo: «SOBRE BENEFICIARIO FINAL» nombra la declaración, no a la persona
    re.compile(r"(?<![A-ZÑ])(EL|LA)\s+BENEFICIARI[OA]\s+FINAL(?![A-ZÑ])"),
    re.compile(r"(?<![A-ZÑ])ESTA\s+IDENTIFICAD([OA])(?![A-ZÑ])"),
)
_ARTICULO_GENERO = {"EL": "O", "AL": "O", "DEL": "O", "LA": "A"}
_ARTICULO_EN = {"O": {"LA": "EL"}, "A": {"EL": "LA", "AL": "A LA", "DEL": "DE LA"}}
_CON_GENERO = re.compile(
    r"(MISM|ADVERTID|BENEFICIARI|IDENTIFICAD|DOMICILIAD|CASAD|SOLTER|VIUD|DIVORCIAD)[AO]"
)


def _en_genero(fragmento: str, genero: str) -> str:
    """El fragmento con artículo, tratamiento y participio en ``genero`` (O/A)."""
    palabras = [
        _ARTICULO_EN[genero].get(p, _TITULO_EN[genero].get(p, p))
        for p in fragmento.split()
    ]
    return _CON_GENERO.sub(lambda m: m[1] + genero, " ".join(palabras))


def _genero_persona(clausula: str, nombre: str, otros, genero: str) -> list[str]:
    """Palabras de la comparecencia de ``nombre`` en el otro género.

    El tratamiento va justo antes del nombre; los participios, después y hasta
    el nombre de otra persona: el primero de cada clase es el suyo.
    """
    propio = re.search(
        rf"(?<![A-ZÑ]){re.escape(_nombre_clave(nombre))}(?![A-ZÑ])", clausula
    )
    if not propio:
        return []
    resto = clausula[propio.end() :]
    cortes = [
        m.start()
        for otro in otros
        if (m := re.search(rf"(?<![A-ZÑ]){re.escape(otro)}(?![A-ZÑ])", resto))
    ]
    tramo = resto[: min(cortes, default=len(resto))]
    titulo = _TITULO.search(clausula[: propio.start()])
    hallados = [titulo[1]] if titulo and _TITULO_GENERO[titulo[1]] != genero else []
    vistos = set()
    for m in _PARTICIPIO_PERSONA.finditer(tramo):
        # el estado civil es uno: el segundo marcador es de otra persona
        clase = m[1] if m[1] in ("IDENTIFICAD", "DOMICILIAD") else "CIVIL"
        if clase in vistos or _AUXILIAR.search(tramo[: m.start()]):
            continue
        vistos.add(clase)
        if m[2] != genero:
            hallados.append(m[0])
    return hallados


def _genero_formulas(borrador: str, genero: str) -> list[str]:
    """Fórmulas del notario en el otro género, una vez cada una."""
    d = norm(borrador)
    return list(
        dict.fromkeys(
            m[0]
            for patron in _FORMULAS_GENERO
            for m in patron.finditer(d)
            if _ARTICULO_GENERO.get(m[1], m[1]) != genero
        )
    )


_RE_CASADO_CON = re.compile(
    r"CASAD[AO]\s+CON\s+(?:(?:LA|EL)\s+)?(?:(?:SEÑORA?|SRA?\.?|DOÑA|DON)\s+)?"
)


def _casado_consigo(resto: str, marcadores: list[str], clave: str) -> bool:
    """¿El primer «CASADO CON» tras su nombre nombra a la misma persona?"""
    if not marcadores or not marcadores[0].endswith(" CON"):
        return False
    m = _RE_CASADO_CON.search(resto)
    return bool(m) and re.match(rf"{re.escape(clave)}(?![A-ZÑ])", resto[m.end() :])


def revisar_persona_ampliada(
    cat: Catalogo, borrador: str, hoy: date | None = None, contractuales=()
) -> tuple[dict, ...]:
    """Observaciones F12 puras: la fecha de referencia siempre llega del llamador.

    F37: el domicilio vale si es el de RENIEC o uno que la minuta fija para el
    contrato (``contractuales``); si solo omite o cambia el tipo de habilitación,
    es un aviso leve."""
    observaciones = []
    # F22: la aparición errónea ya sale como [DIRECCION] en revisar().
    observadas = {
        _clave_direccion(esperado)
        for _, esperado in _direcciones_observadas(
            cat["DIRECCION"], borrador, cat.vocabulario
        )
    }
    # Un representante declara el domicilio de su representada: se coteja con
    # las direcciones de los recaudos, no con los domicilios RENIEC personales.
    personales = {norm(p.domicilio) for p in cat._registros() if p.domicilio}
    recaudos = [_direccion_tokens(d) for d in cat.direcciones - personales]
    comparecientes = []
    for persona in cat.personas:
        if (
            persona.estado != "CONFIRMADA"
            or not persona.documento
            or not persona.nombre
        ):
            continue
        clausula = _clausula_persona(borrador, persona.nombre, persona.documento)
        if clausula is None:
            continue
        base = {"nombre": persona.nombre}
        if persona.estado_civil:
            # Varias personas en la línea: vale el estado civil que sigue a su nombre.
            propio = re.search(
                rf"(?<![A-ZÑ]){re.escape(_nombre_clave(persona.nombre))}(?![A-ZÑ])",
                clausula,
            )
            # Presentada como cónyuge de otro («CASADO CON LA SEÑORA …»): casada.
            conyuge_de_otro = propio and re.search(
                r"CASAD[AO]\s+CON\s+(?:(?:LA|EL)\s+)?(?:SEÑORA?|SRA?\.?|DOÑA|DON)?\s*$",
                clausula[: propio.start()],
            )
            resto = clausula[propio.end() :] if propio else clausula
            marcadores = (
                ["CASADO CON"] if conyuge_de_otro else _CIVIL_BORRADOR.findall(resto)
            )
            hallado = marcadores[0] if marcadores else "Sin marcador de estado civil"
            # El estado civil es uno: el primero tras el nombre; el siguiente es de otra persona.
            declarado = next(
                (e for p, e in _ESTADO_DEL_MARCADOR if hallado.startswith(p)), None
            )
            # «CASADO» a secas es su estado civil, pero no nombra al cónyuge.
            con_conyuge = any(" " in m for m in marcadores)
            if declarado and declarado != persona.estado_civil:
                tipo = "ESTADO_CIVIL_DISCREPANTE"
            elif persona.estado_civil == "CASADO" and not con_conyuge:
                tipo = "CONYUGE_NO_MENCIONADO"
                hallado = "Sin marcador de estado civil"
                # Decisión 2026-10-05: declarar bien propio es un aviso a confirmar.
                if any(
                    _BIEN_PROPIO.search(norm(linea))
                    for linea in borrador.splitlines()
                    if persona.documento in linea
                    or _nombre_clave(persona.nombre) in norm(linea)
                ):
                    tipo = "CONYUGE_BIEN_PROPIO"
                    hallado = "Interviene sin su cónyuge por ser bien propio"
            elif not conyuge_de_otro and _casado_consigo(
                resto, marcadores, _nombre_clave(persona.nombre)
            ):
                # Kardex 73808: su propio nombre donde va el de su cónyuge.
                tipo = "CONYUGE_NO_MENCIONADO"
                hallado = "El cónyuge nombrado es la misma persona"
            elif not marcadores and _CIVIL_EN_BLANCO.search(resto):
                tipo = "ESTADO_CIVIL_DISCREPANTE"
                hallado = "Estado civil sin rellenar"
            else:
                tipo = None
            if tipo:
                observaciones.append(
                    {
                        **base,
                        "tipo": tipo,
                        "esperado": persona.estado_civil,
                        "hallado": hallado,
                        "procedencia": persona.procedencia_estado_civil,
                    }
                )
        if persona.fecha_nacimiento and hoy is not None:
            edad = (
                hoy.year
                - persona.fecha_nacimiento.year
                - (
                    (hoy.month, hoy.day)
                    < (persona.fecha_nacimiento.month, persona.fecha_nacimiento.day)
                )
            )
            if 0 <= edad < 18:
                observaciones.append(
                    {
                        **base,
                        "tipo": "MENOR_DE_EDAD",
                        "edad": edad,
                        "fecha_referencia": hoy,
                        "esperado": persona.fecha_nacimiento,
                        "hallado": "Menor de edad",
                        "procedencia": persona.procedencia_fecha_nacimiento,
                    }
                )
        if persona.sexo:
            genero = "O" if persona.sexo == "MASCULINO" else "A"
            otros = [
                _nombre_clave(o.nombre)
                for o in cat.personas
                if o.nombre and _nombre_clave(o.nombre) != _nombre_clave(persona.nombre)
            ]
            observaciones.extend(
                {
                    **base,
                    "tipo": "GENERO",
                    "esperado": f"{persona.sexo} («{_en_genero(palabra, genero)}»)",
                    "hallado": palabra,
                    "procedencia": persona.procedencia_sexo,
                }
                for palabra in _genero_persona(clausula, persona.nombre, otros, genero)
            )
        comparecientes.append(persona)
        if persona.domicilio:
            referencias = [("RENIEC", persona.domicilio)] + [
                ("Minuta", d) for d in contractuales
            ]
            # F16: cualquier línea con su nombre exacto o su DNI exacto. En un
            # cuadro el domicilio va en la fila siguiente: se suma si la rotula.
            dni = re.compile(rf"(?<!\d){re.escape(persona.documento)}(?!\d)")
            lineas = borrador.splitlines()
            propias = [
                i
                for i, linea in enumerate(lineas)
                if _nombre_clave(persona.nombre) in norm(linea) or dni.search(linea)
            ]
            oraciones = [lineas[i] for i in propias]
            representada = any(
                _REPRESENTACION.search(norm(oracion))
                and any(d <= _direccion_tokens(oracion) for d in recaudos if d)
                for oracion in oraciones
            )
            en_oraciones = [
                _direccion_tokens(_con_filas_de_domicilio(lineas, i)) for i in propias
            ]
            if any(
                _direccion_tokens(d) <= t for _, d in referencias for t in en_oraciones
            ):
                continue
            casi = next(
                (
                    (fuente, d)
                    for fuente, d in referencias
                    for t in en_oraciones
                    if (sin_tipo := _direccion_tokens(d) - _HABILITACION)
                    and sin_tipo <= t - _HABILITACION
                ),
                None,
            )
            if casi:
                observaciones.append(
                    {
                        **base,
                        "tipo": "DOMICILIO_HABILITACION",
                        "esperado": casi[1],
                        "referencia": casi[0],
                        "hallado": "Omite o cambia el tipo de habilitación",
                        "procedencia": persona.procedencia_domicilio,
                    }
                )
            elif not representada and (
                _clave_direccion(persona.domicilio) not in observadas
            ):
                observaciones.append(
                    {
                        **base,
                        "tipo": "DOMICILIO_NO_ENCONTRADO",
                        "esperado": persona.domicilio,
                        "hallado": "No aparece en el borrador",
                        "procedencia": persona.procedencia_domicilio,
                    }
                )
    # F41: las fórmulas del notario, si todos los comparecientes tienen el mismo
    # sexo según RENIEC (con uno desconocido o mezclados no se puede decidir).
    sexos = {p.sexo for p in comparecientes}
    if len(sexos) == 1 and None not in sexos:
        sexo = sexos.pop()
        genero = "O" if sexo == "MASCULINO" else "A"
        quien = (
            comparecientes[0].nombre if len(comparecientes) == 1 else "Comparecientes"
        )
        observaciones.extend(
            {
                "nombre": quien,
                "tipo": "GENERO",
                "esperado": f"{sexo} («{_en_genero(formula, genero)}»)",
                "hallado": formula,
                "procedencia": comparecientes[0].procedencia_sexo,
                "ubicar": formula,
            }
            for formula in _genero_formulas(borrador, genero)
        )
    return tuple(observaciones)


def _paginas(fuentes: Mapping[str, str]) -> list[Pagina]:
    return [
        Pagina(nombre, numero, texto)
        for nombre, raw in fuentes.items()
        for numero, texto in enumerate(raw.split(SEPARADOR_PAGINA), 1)
    ]


_TIPOS_ANCLA = {"RENIEC", "BIOMETRICA", "IDENTIDAD"}


def _pegar(anclas, registros) -> tuple[tuple[Persona, ...], tuple[Persona, ...]]:
    """Adjunta cada registro no oficial a un ancla única o lo deja como mención.

    Documento exacto o, sin documento, clave de nombre exacta. Un registro con
    documento ajeno a las anclas nunca se pega por nombre (research D4).
    """
    anclas = list(anclas)
    adjuntos = [[] for _ in anclas]
    menciones = []
    for registro in registros:
        clave = _nombre_clave(registro.nombre)
        indices = [
            indice
            for indice, ancla in enumerate(anclas)
            if (
                ancla.documento == registro.documento
                if registro.documento
                else clave
                and any(
                    _nombre_clave(propio.nombre) == clave
                    for propio in (ancla, *(ancla.adjuntos or ()))
                )
            )
        ]
        if len(indices) != 1:
            menciones.append(registro)
            continue
        indice = indices[0]
        adjuntos[indice].append(registro)
        if registro.conyuge and not anclas[indice].conyuge:
            anclas[indice] = anclas[indice]._replace(
                conyuge=registro.conyuge,
                procedencia_conyuge=registro.procedencia_conyuge,
            )
    return (
        tuple(
            ancla._replace(adjuntos=(*(ancla.adjuntos or ()), *propios) or None)
            for ancla, propios in zip(anclas, adjuntos)
        ),
        tuple(
            mencion._replace(estado="SIN_FICHA")
            for mencion in unificar_personas(menciones)
        ),
    )


_FORMA_SOCIETARIA = (
    r"S\.?\s?A\.?\s?C|S\.?\s?A\.?\s?A|S\.?\s?C\.?\s?R\.?\s?L|S\.?\s?R\.?\s?L"
    r"|E\.?\s?I\.?\s?R\.?\s?L|S\.?\s?A|SOCIEDAD ANONIMA(?: CERRADA| ABIERTA)?"
    r"|SOCIEDAD (?:COMERCIAL )?DE RESPONSABILIDAD LIMITADA"
    r"|EMPRESA INDIVIDUAL DE RESPONSABILIDAD LIMITADA"
)
RE_FORMA_SOCIETARIA = re.compile(rf"(?<![A-ZÑ])(?:{_FORMA_SOCIETARIA})\.?(?![A-ZÑ])")
# Campos del domicilio fiscal de la ficha RUC y su prefijo al mostrarlo.
_DOMICILIO_FISCAL = (
    ("TIPO Y NOMBRE VIA", ""),
    ("NRO", "NRO "),
    ("KM", "KM "),
    ("MZ", "MZ "),
    ("LOTE", "LT "),
    ("DPTO", "DPTO "),
    ("INTERIOR", "INT "),
    ("OTRAS REFERENCIAS", ""),
    ("TIPO Y NOMBRE ZONA", ""),
)


def _distintivo(razon: str) -> str:
    """La razón social sin su forma societaria, que se escribe larga o abreviada."""
    formas = list(RE_FORMA_SOCIETARIA.finditer(razon))
    return razon[: formas[-1].start()].strip(" .,-") if formas else razon


def fichas_ruc(raw: str) -> list[Empresa]:
    """F35: razón social y domicilio fiscal de cada ficha RUC de SUNAT del texto.

    Reporte de Ficha RUC: la razón social y debajo el RUC solo en su línea.
    Constancia (CIR): «FICHA RUC : <ruc>» y la razón social en hasta dos líneas.
    El domicilio puede seguir en la página siguiente: se lee hasta otra ficha.
    """
    empresas = []
    for tramo in re.split(r"(?i)(?=REPORTE DE FICHA RUC|FICHA RUC\s*:)", raw)[1:]:
        filas = [
            [norm(celda) for celda in re.split(r"\s{2,}", linea.strip())]
            for linea in tramo.splitlines()
            if linea.strip()
        ]
        ruc = razon = None
        if filas[0][0].startswith("REPORTE") and len(filas) > 2:
            if re.fullmatch(_RUC, filas[2][0]):
                ruc, razon = filas[2][0], filas[1][0]
        elif m := re.match(rf"FICHA RUC\s*:\s*({_RUC})$", filas[0][0]):
            partes = []
            for fila in filas[1:3]:
                if ":" in fila[0] or fila[0].startswith("NUMERO DE TRANSACCION"):
                    break
                partes.append(fila[0])
            ruc, razon = m[1], " ".join(partes)
        if not (ruc and razon):
            continue
        campos = {}
        for fila in filas:
            campos.setdefault(fila[0].rstrip(" :"), " ".join(fila[1:]).strip(" :-"))
        domicilio = " ".join(
            prefijo + campos[campo]
            for campo, prefijo in _DOMICILIO_FISCAL
            if campos.get(campo)
        )
        nro = campos.get("NRO", "")
        empresas.append(
            Empresa(
                ruc,
                razon,
                domicilio,
                frozenset(int(n) for n in re.findall(r"\d+", domicilio)),
                int(nro) if nro.isdigit() else None,
            )
        )
    return empresas


def catalogo(fuentes: Mapping[str, str]) -> Catalogo:
    anclas = []
    tipos = []
    resto = []
    partidas = set()
    montos = set()
    rucs = set()
    direcciones = set()
    vocabulario = Counter()
    cantidades = set()
    registrales = set()
    descartadas = []
    no_clasificadas = []
    sueltas = {}
    for pagina in _paginas(fuentes):
        t = norm(pagina.texto)
        partidas.update(RE_PARTIDA.findall(t))
        montos.update(montos_de(t))
        tipo = clasificar_pagina(pagina.texto)
        if tipo in _TIPOS_DESCARTADOS:
            descartadas.append(PaginaDescartada(pagina.fuente, pagina.numero, tipo))
            continue
        rucs.update(RE_RUC_DOC.findall(t))
        cantidades.update(cantidades_de(t))
        registrales.update((clase, valor) for clase, valor, _ in datos_registrales(t))
        vocabulario.update(_direccion_palabras(t))
        direcciones.update(
            tramo
            for tramo in _direcciones(pagina.texto, _ROTULO_DIRECCION_FUENTE)
            if re.search(r"\d", tramo) or _PALABRAS_VIA & {*_direccion_palabras(tramo)}
        )
        personas_pagina = _personas_de_pagina(pagina, tipo)
        if tipo == "DESCONOCIDA" and personas_pagina:
            no_clasificadas.append(PaginaDescartada(pagina.fuente, pagina.numero, tipo))
        for persona in personas_pagina:
            if tipo in _TIPOS_ANCLA and persona.nombre and persona.documento:
                anclas.append(persona)
                tipos.append(tipo)
            else:
                resto.append(persona)
        # F18: RENIEC sin nombre legible; sus campos van al ancla de su DNI.
        if tipo == "RENIEC" and [p.nombre for p in personas_pagina] == [None]:
            sueltas[len(resto) - 1] = _campos_reniec(pagina)
    anclas = list(unificar_personas(anclas, tipos))
    por_documento = {ancla.documento: i for i, ancla in enumerate(anclas)}
    for indice, campos in sueltas.items():
        if (i := por_documento.get(resto[indice].documento)) is None:
            continue
        ficha = resto[indice]._replace(
            nombre=anclas[i].nombre, estado=anclas[i].estado, **campos
        )
        (anclas[i],) = unificar_personas((anclas[i], ficha))
        resto[indice] = None
    resto = [registro for registro in resto if registro]
    personas, menciones = _pegar(anclas, resto)
    return Catalogo(
        personas,
        frozenset(partidas),
        frozenset(montos),
        tuple(descartadas),
        tuple(no_clasificadas),
        menciones,
        rucs,
        direcciones,
        vocabulario,
        cantidades,
        registrales,
        empresas=frozenset(e for raw in fuentes.values() for e in fichas_ruc(raw)),
    )


def correspondencia(cat: dict[str, set[str]], destino: str) -> tuple[float, int]:
    """(cuanto de la fuente reaparece en el destino, cuantos DNI ajenos trae el destino)

    Si un borrador es de OTRO expediente no comparte ningun dato con la fuente y
    ademas trae los suyos propios; comparar campo por campo devuelve cientos de
    filas inutiles. En cambio un anexo legitimo tampoco comparte identidades pero
    no trae DNI ajenos, y ahi no hay que alarmar."""
    d = norm(destino)
    aciertos = total = 0
    for v in cat["DNI"]:
        total += 1
        aciertos += v in d
    candidatos = nombres(d) + [
        norm(linea).rstrip(",.") for linea in destino.splitlines()
    ]
    for v in cat["NOMBRE"]:
        total += 1
        m = process.extractOne(v, candidatos, scorer=fuzz.ratio) if candidatos else None
        aciertos += bool(m and m[1] >= 80)
    ajenos = set(RE_DNI_DOC.findall(d)) - cat["DNI"]
    return (aciertos / total if total else 1.0), len(ajenos)


def diagnostico(fuentes: dict[str, str], destino: str) -> str | None:
    """Aviso de bloqueo cuando no tiene sentido comparar campo por campo.

    Se mide archivo por archivo y se toma el mejor, no el catalogo mezclado: un
    expediente trae fuentes que no llevan identidades (un anexo, una plantilla) y
    promediarlas hunde la cobertura de la minuta, que es la que manda. Se ignoran
    las fuentes sin nombres ni DNI porque no pueden opinar."""
    mejor, ajenos_mejor = (
        -1.0,
        0,
    )  # -1 y no 0: con cobertura 0 hay que registrar los DNI ajenos
    for nombre, texto in fuentes.items():
        cat = catalogo({nombre: texto})
        if not (cat["NOMBRE"] or cat["DNI"]):
            continue  # no lleva identidades: no aporta al juicio
        cob, ajenos = correspondencia(cat, destino)
        if cob > mejor:
            mejor, ajenos_mejor = cob, ajenos
    if mejor >= 0.34:
        return None
    if ajenos_mejor >= 2:
        return (
            f"El borrador no corresponde a estas fuentes: no comparte ningun dato "
            f"identificatorio y trae {ajenos_mejor} DNI distintos. Parece otro "
            f"expediente o una plantilla."
        )
    return (
        "El borrador no repite los nombres ni los DNI de las fuentes. Si es un anexo "
        "o un cronograma es normal; si deberia ser la escritura, revisa los archivos."
    )


def nombres_exigibles(cat: Catalogo, textos) -> frozenset[str]:
    """Nombres de las anclas y de los textos dados (la minuta, según el llamador).

    F22: incluye los RUC de esos textos; un RUC nunca es un nombre.
    """
    propios = [catalogo({"exigible": texto}) for texto in textos]
    return frozenset(p.nombre for p in cat.personas) | {
        v for c in propios for v in c["NOMBRE"] | c["RUC"]
    }


def montos_exigibles(textos) -> frozenset[str]:
    """F24: montos de los textos dados (la minuta, según el llamador)."""
    return frozenset(m for texto in textos for m in montos_de(norm(texto)))


_BASICOS = (
    "CERO UNO DOS TRES CUATRO CINCO SEIS SIETE OCHO NUEVE DIEZ ONCE DOCE "
    "TRECE CATORCE QUINCE DIECISEIS DIECISIETE DIECIOCHO DIECINUEVE VEINTE "
    "VEINTIUNO VEINTIDOS VEINTITRES VEINTICUATRO VEINTICINCO VEINTISEIS "
    "VEINTISIETE VEINTIOCHO VEINTINUEVE".split()
)
_DECENAS = "TREINTA CUARENTA CINCUENTA SESENTA SETENTA OCHENTA NOVENTA".split()
_CENTENAS = (
    "CIENTO DOSCIENTOS TRESCIENTOS CUATROCIENTOS QUINIENTOS SEISCIENTOS "
    "SETECIENTOS OCHOCIENTOS NOVECIENTOS".split()
)
_NUMEROS = {
    **{w: i for i, w in enumerate(_BASICOS)},
    **{w: 30 + 10 * i for i, w in enumerate(_DECENAS)},
    **{w: 100 * (i + 1) for i, w in enumerate(_CENTENAS) for w in {w, w[:-2] + "AS"}},
    "UN": 1,
    "UNA": 1,
    "VEINTIUN": 21,
    "VEINTIUNA": 21,
    "CIEN": 100,
    "MIL": 1000,
    "MILLON": 10**6,
    "MILLONES": 10**6,
}
RE_CIFRA_PARENTESIS = re.compile(
    r"\(\s*(?:(?:S/\.?|US\$|\$)\s*)?(\d[\d,]*)(?:\.(\d{2}))?\s*(%)?\s*\)"
)
# F30: «… SOLES (S/ 9.99)», «… DOLARES (US$ 9.99)» y «… POR CIENTO (9%)».
_RE_MONEDA_EN_LETRAS = re.compile(
    r"\s(?:(?:NUEVOS )?SOLES|DOLARES(?: AMERICANOS| DE LOS ESTADOS UNIDOS DE"
    r" (?:NORTE ?)?AMERICA)?)$"
)


def numero_en_letras(palabras) -> int | None:
    """Valor de un número en letras (0 a 999 999 999 999); None si una palabra
    no es numérica."""
    millones = total = actual = 0
    for w in palabras:
        if w == "Y":
            continue
        if w not in _NUMEROS:
            return None
        if w in {"MILLON", "MILLONES"}:
            millones += (total + actual or 1) * 10**6
            total = actual = 0
        elif w == "MIL":
            total += (actual or 1) * 1000
            actual = 0
        else:
            actual += _NUMEROS[w]
    return millones + total + actual


def _apocope(texto: str) -> str:
    """«UNO» final pasa a «UN» antes de «MIL», «MILLONES» o la moneda."""
    return re.sub(r"UNO$", "UN", texto)


def _hasta_mil(n: int) -> str:
    if n == 100:
        return "CIEN"
    centenas, resto = divmod(n, 100)
    partes = [_CENTENAS[centenas - 1]] if centenas else []
    if resto >= 30:
        decena, unidad = divmod(resto, 10)
        partes.append(
            _DECENAS[decena - 3] + (f" Y {_BASICOS[unidad]}" if unidad else "")
        )
    elif resto:
        partes.append(_BASICOS[resto])
    return " ".join(partes)


def _hasta_millon(n: int) -> str:
    miles, resto = divmod(n, 1000)
    partes = []
    if miles:
        partes.append("MIL" if miles == 1 else f"{_apocope(_hasta_mil(miles))} MIL")
    if resto:
        partes.append(_hasta_mil(resto))
    return " ".join(partes)


def letras_de(n: int, apocope: bool = False) -> str:
    """F64: el inverso de ``numero_en_letras`` (0 a 999 999 999 999), sin tildes
    como el texto normalizado. ``apocope``: «VEINTIUN SOLES»."""
    if n == 0:
        return "CERO"
    millones, resto = divmod(n, 10**6)
    partes = []
    if millones:
        partes.append(
            "UN MILLON"
            if millones == 1
            else f"{_apocope(_hasta_millon(millones))} MILLONES"
        )
    if resto:
        partes.append(_hasta_millon(resto))
    texto = " ".join(partes)
    return _apocope(texto) if apocope else texto


def _reparar(palabras: list[str]) -> list[str] | None:
    """F64: las letras con cada palabra mal escrita cambiada por la palabra
    numérica más parecida; None si alguna no se parece a ninguna o empata entre
    dos valores. «TREINTAY» se separa en «TREINTA Y»."""
    salida = []
    for w in palabras:
        if w == "Y" or w in _NUMEROS:
            salida.append(w)
        elif w.endswith("Y") and w[:-1] in _NUMEROS:
            salida += [w[:-1], "Y"]
        else:
            parecidas = process.extract(
                w, _NUMEROS.keys(), scorer=fuzz.ratio, score_cutoff=75, limit=None
            )
            if not parecidas or any(
                puntaje == parecidas[0][1] and _NUMEROS[p] != _NUMEROS[parecidas[0][0]]
                for p, puntaje, _ in parecidas
            ):
                return None
            salida.append(parecidas[0][0])
    return salida


def _cola_en_letras(texto: str) -> tuple[int, list[str]] | None:
    """F19: (posición, palabras) del número en letras con que termina ``texto``."""
    palabras = list(re.finditer(r"\S+", texto))
    inicio = len(palabras)
    # ponytail: una palabra mal escrita se reconoce por similitud >= 75; si
    # entra ruido, subir el umbral o exigirla entre dos palabras numericas.
    while inicio and (
        (w := palabras[inicio - 1].group()) == "Y"
        or w in _NUMEROS
        or (
            len(w) >= 3
            and process.extractOne(
                w, _NUMEROS.keys(), scorer=fuzz.ratio, score_cutoff=75
            )
        )
    ):
        inicio -= 1
    while inicio < len(palabras) and palabras[inicio].group() == "Y":
        inicio += 1
    span = [p.group() for p in palabras[inicio:]]
    if not any(w in _NUMEROS for w in span):
        return None
    return palabras[inicio].start(), span


def _separar_decimales(antes: str) -> tuple[str, str]:
    """F30: (parte entera, decimales) de «… Y 50/100», «… PUNTO CERO CINCO» o
    «… COMA CINCO»; sin decimales, «00»."""
    if centimos := re.search(r"\s(?:Y|CON) (\d{2})/100$", antes):
        return antes[: centimos.start()], centimos[1]
    for separador in (" PUNTO ", " COMA "):
        entero, _, cola = antes.rpartition(separador)
        palabras = cola.split()
        if entero and palabras and all(w in _NUMEROS or w == "Y" for w in palabras):
            ceros = next(
                (i for i, w in enumerate(palabras) if w != "CERO"), len(palabras)
            )
            resto = palabras[ceros:]
            return entero, "0" * ceros + (str(numero_en_letras(resto)) if resto else "")
    return antes, "00"


Leido = tuple[int, int | None, str]
# (posición donde empiezan las letras, valor o None si no se lee, decimales)


def _leer_letras(texto: str) -> Leido | None:
    """F30: el número en letras, con decimales, con que termina ``texto``."""
    texto, decimales = _separar_decimales(texto)
    if (cola := _cola_en_letras(texto)) is None:
        return None
    inicio, span = cola
    return inicio, numero_en_letras(span), decimales


def _sin_unidad(texto: str, porcentaje: str | None) -> str | None:
    """Las letras sin «POR CIENTO» ni moneda; None si el % no se dice en letras."""
    if porcentaje:
        return (
            texto.removesuffix(" POR CIENTO") if texto.endswith(" POR CIENTO") else None
        )
    moneda = _RE_MONEDA_EN_LETRAS.search(texto)
    return texto[: moneda.start()] if moneda else texto


def _mismo_numero(leido: Leido, cifra: str, decimales: str | None) -> bool:
    """¿Las letras valen lo mismo que la cifra? 0.5 == 0.50."""
    _, valor, decimales_letras = leido
    return valor is not None and (valor, decimales_letras.rstrip("0")) == (
        int(cifra.replace(",", "")),
        (decimales or "").rstrip("0"),
    )


def _cifra(m: re.Match) -> str:
    return m[1] + (f".{m[2]}" if m[2] else "")


_LETRAS_ENTRE_PARENTESIS = r"\s*\(([A-ZÑ][A-ZÑ ]*(?:\d{2}/100[A-ZÑ ]*)?)\)"
RE_LETRAS_PARENTESIS = re.compile(
    r"(?<![\d,.])(\d[\d,]*)(?:\.(\d{2}))?\s*(%)?" + _LETRAS_ENTRE_PARENTESIS
)
# F30: el orden inverso, «S/ 1,500.00 (MIL QUINIENTOS Y 00/100 SOLES)».


def _pares_en_letras(d: str):
    """F19: (cifra, letras sin unidad, leído, hallado, ¿cifra primero?) de cada
    número en letras con su cifra entre paréntesis, o al revés."""
    for m in RE_CIFRA_PARENTESIS.finditer(d):
        base = max(0, m.start() - 300)  # el número en letras más largo cabe
        letras = _sin_unidad(d[base : m.start()].rstrip(), m[3])
        leido = _leer_letras(letras) if letras else None
        if leido:
            yield m, letras, leido, d[base + leido[0] : m.end()], False
    for m in RE_LETRAS_PARENTESIS.finditer(d):
        letras = _sin_unidad(m[4].strip(), m[3])
        leido = _leer_letras(letras) if letras else None
        # Las letras deben ser todo el paréntesis: «(DEL CODIGO CIVIL)» no es número.
        if leido and leido[0] == 0:
            yield m, letras, leido, m[0], True


def _numeros_en_letras(d: str, valores=None) -> list[str]:
    """F19: letras y su cifra entre paréntesis (o al revés) que no valen lo mismo.
    F64: con la sugerencia de ``_detalle``."""
    return [
        f"[NUMERO_EN_LETRAS] «{hallado}» debe decir «{_cifra(m)}{m[3] or ''}»"
        + _detalle(
            _palabras(letras),
            leido,
            m,
            hallado,
            _unidad(m, hallado),
            valores,
            cifra_primero,
        )
        for m, letras, leido, hallado, cifra_primero in _pares_en_letras(d)
        if not _mismo_numero(leido, m[1], m[2])
    ]


def _centesimas(valor: int, decimales: str | None) -> int:
    return valor * 100 + int((decimales or "0").ljust(2, "0")[:2])


def _palabras(letras: str) -> list[str]:
    """Las palabras del número entero con que terminan ``letras``."""
    return _cola_en_letras(_separar_decimales(letras)[0])[1]


def _unidad(m: re.Match, hallado: str) -> str:
    if m[3]:
        return "%"
    if "$" in m[0] or "DOLARES" in hallado:
        return "US$"
    return "S/" if "S/" in m[0] or "SOLES" in hallado else ""


def _formato(centesimas: int, unidad: str) -> str:
    entero, decimales = divmod(centesimas, 100)
    cifra = f"{entero:,}"
    if decimales or unidad in ("S/", "US$", "M2"):
        cifra += f".{decimales:02d}"
    return {"%": f"{cifra}%", "M2": f"{cifra} M2"}.get(
        unidad, f"{unidad} {cifra}".strip()
    )


def _nueva_cifra(centesimas: int, m: re.Match) -> str:
    """La cifra con el valor nuevo y el formato de la del proyecto."""
    entero, decimales = divmod(centesimas, 100)
    cifra = f"{entero:,}" if "," in m[1] else str(entero)
    return cifra + (f".{decimales:02d}"[: len(m[2]) + 1] if m[2] else "")


def _detalle(palabras, leido, m, hallado, unidad, valores, cifra_primero) -> str:
    """F64: «   (…)» con lo que dice la minuta y la sugerencia; "" si no hay nada
    seguro que decir. ``valores``: los de la minuta (``_valores_minuta``)."""
    _, valor, decimales = leido
    if not decimales.isdigit():  # decímetros ilegibles
        return ""
    cifra = _centesimas(int(m[1].replace(",", "")), m[2])
    escrito = corregido = " ".join(palabras)
    if valor is None:
        reparadas = _reparar(palabras)
        valor = numero_en_letras(reparadas) if reparadas else None
        if valor is None:
            return ""
        corregido = " ".join(reparadas)
        if _centesimas(valor, decimales) == cifra:
            sugerido = hallado.replace(escrito, corregido, 1)
            return f"   (letras mal escritas; se sugiere «{sugerido}»)"
    if valores is None:
        return ""
    letras = _centesimas(valor, decimales)
    partes = [f"las letras dicen «{_formato(letras, unidad)}»"]
    en_minuta = valores.get(unidad, set())
    if (cifra in en_minuta) == (letras in en_minuta):
        partes.append("la minuta no trae el dato")
    elif cifra in en_minuta:
        partes.append(f"la minuta dice «{_formato(cifra, unidad)}»")
        sugerido = hallado.replace(
            escrito, letras_de(cifra // 100, apocope=unidad in ("S/", "US$")), 1
        )
        antes, ahora = f"{letras % 100:02d}/100", f"{cifra % 100:02d}/100"
        if antes == ahora or antes in sugerido:
            sugerido = sugerido.replace(antes, ahora, 1)
            partes.append(f"se sugiere corregir las letras «{sugerido}»")
    else:
        partes.append(f"la minuta dice «{_formato(letras, unidad)}»")
        sugerido = hallado.replace(escrito, corregido, 1)
        vieja, nueva = _cifra(m), _nueva_cifra(letras, m)
        sugerido = (
            sugerido.replace(vieja, nueva, 1)
            if cifra_primero
            else nueva.join(sugerido.rsplit(vieja, 1))
        )
        partes.append(f"se sugiere corregir la cifra «{sugerido}»")
    return f"   ({'; '.join(partes)})"


_UNIDAD_AREA = r"\s*(?:M2|MTS?\.?\s?2|METROS CUADRADOS)\.?"
RE_AREA_PARENTESIS = re.compile(
    r"\(\s*(\d[\d,]*)(?:\.(\d{1,2}))?" + _UNIDAD_AREA + r"\s*\)"
)
RE_AREA_LETRAS = re.compile(
    r"(?<![\d,.])(\d[\d,]*)(?:\.(\d{1,2}))?" + _UNIDAD_AREA + _LETRAS_ENTRE_PARENTESIS
)


def _leer_area(texto: str) -> Leido | None:
    """F30: el área en letras con que termina ``texto``: «… METROS CUADRADOS»,
    con decimales como en ``_separar_decimales`` o «… CON CINCUENTA DECIMETROS
    CUADRADOS» (1 dm² = 0.01 m²)."""
    decimales = None
    if texto.endswith(" DECIMETROS CUADRADOS"):
        leido = _leer_letras(texto.removesuffix(" DECIMETROS CUADRADOS"))
        if leido is None:
            return None
        inicio, decimetros, _ = leido
        texto = re.sub(r"\s(?:Y|CON)$", "", texto[:inicio].rstrip())
        decimales = f"{decimetros:02d}" if decimetros is not None else "?"
    if not texto.endswith(" METROS CUADRADOS"):
        return None
    leido = _leer_letras(texto.removesuffix(" METROS CUADRADOS"))
    if leido is None:
        return None
    inicio, metros, decimales_letras = leido
    return inicio, metros, decimales or decimales_letras


def _palabras_area(texto: str) -> list[str]:
    """Las palabras de los metros enteros de un área que ``_leer_area`` leyó."""
    if texto.endswith(" DECIMETROS CUADRADOS"):
        inicio = _leer_letras(texto.removesuffix(" DECIMETROS CUADRADOS"))[0]
        texto = re.sub(r"\s(?:Y|CON)$", "", texto[:inicio].rstrip())
    return _palabras(texto.removesuffix(" METROS CUADRADOS"))


def _areas_en_letras(d: str, valores=None) -> list[str]:
    """F30: área en letras y su cifra en m² (en cualquier orden) que no valen lo
    mismo. F64: con la sugerencia de ``_detalle``."""
    obs = []
    for m in RE_AREA_PARENTESIS.finditer(d):
        base = max(0, m.start() - 300)
        texto = d[base : m.start()].rstrip(" ,")
        leido = _leer_area(texto)
        if leido and not _mismo_numero(leido, m[1], m[2]):
            hallado = d[base + leido[0] : m.end()]
            obs.append(
                f"[AREA] «{hallado}» debe decir «{_cifra(m)} M2»"
                + _detalle(
                    _palabras_area(texto), leido, m, hallado, "M2", valores, False
                )
            )
    for m in RE_AREA_LETRAS.finditer(d):
        texto = m[3].strip()
        leido = _leer_area(texto)
        if leido and leido[0] == 0 and not _mismo_numero(leido, m[1], m[2]):
            obs.append(
                f"[AREA] «{m[0]}» debe decir «{_cifra(m)} M2»"
                + _detalle(_palabras_area(texto), leido, m, m[0], "M2", valores, True)
            )
    return obs


_RE_AREA_CIFRA = re.compile(r"(?<![\d,.])(\d[\d,]*)(?:\.(\d{1,2}))?" + _UNIDAD_AREA)


def _oraciones(texto: str):
    for linea in texto.splitlines():
        yield from re.split(r"(?<!S/)\.\s+", norm(linea))


def _valores_minuta(minutas: Mapping[str, str]) -> dict[str, set[int]]:
    """F64: los valores de la minuta, en centésimas, por unidad: %, S/, US$ y
    M2; sin unidad, solo los escritos en letras y cifra (un número suelto puede
    ser una fecha, un DNI o una partida)."""
    valores = {}
    for texto in minutas.values():
        t = norm(texto)
        hallados = [("%", c) for o in _oraciones(texto) for *_, c in _cuotas(o)]
        for monto in montos_de(t):
            entero, _, decimales = (
                monto.removeprefix("US$ ").replace(",", "").partition(".")
            )
            unidad = "US$" if monto.startswith("US$") else "S/"
            hallados.append((unidad, _centesimas(int(entero), decimales)))
        hallados += [
            ("M2", _centesimas(int(m[1].replace(",", "")), m[2]))
            for m in _RE_AREA_CIFRA.finditer(t)
        ]
        hallados += [
            (_unidad(m, hallado), _centesimas(int(m[1].replace(",", "")), m[2]))
            for m, _, leido, hallado, _ in _pares_en_letras(t)
            if _mismo_numero(leido, m[1], m[2])
        ]
        for unidad, valor in hallados:
            valores.setdefault(unidad, set()).add(valor)
    return valores


_ORDINALES = {
    "PRIMER": 1, "SEGUND": 2, "TERCER": 3, "CUART": 4, "QUINT": 5, "SEXT": 6,
    "SEPTIM": 7, "SETIM": 7, "OCTAV": 8, "NOVEN": 9, "DECIM": 10, "UNDECIM": 11,
    "DUODECIM": 12, "VIGESIM": 20, "TRIGESIM": 30,
}  # fmt: skip
_RAIZ_ORDINAL = "|".join(sorted(_ORDINALES, key=len, reverse=True))
_ORDINAL = rf"(?:(?:DECIM|VIGESIM|TRIGESIM)[AO]\s*)?(?:{_RAIZ_ORDINAL})[AO]"
RE_CLAUSULA = re.compile(
    rf"^(?:(?:CLAUSULA|ARTICULO)\s+)?((?:(?:DECIM|VIGESIM|TRIGESIM)[AO]\s*)?(?:{_RAIZ_ORDINAL})([AO]))"
    r"\s*(?:\.-|[.:-])"
)
# «CLÁUSULA SÉTIMA ALCANCE DE LA HIPOTECA.»: el título sigue al ordinal sin signo.
# Solo con «CLAUSULA» delante y un título corto en mayúsculas (hasta 8 palabras,
# sin cifras): una frase larga que empieza por «CLAUSULA SEXTA…» no es un rótulo.
RE_CLAUSULA_TITULO = re.compile(
    rf"^CLAUSULA\s+((?:(?:DECIM|VIGESIM|TRIGESIM)[AO]\s*)?(?:{_RAIZ_ORDINAL})([AO]))"
    r"(?=(?:\s+[A-ZÑ]+){1,8}\s*[.:]?[\s=]*$)"
)
# Rótulo al inicio de línea y con signo: «PRIMERA.-», «CLAUSULA SEGUNDA:».
# Tras «.-» y «)» el espacio es opcional («B.-SUSCRIBIR»); tras «.» y «-» no,
# para no leer como inciso una cifra decimal o una sigla.
RE_INCISO = re.compile(r"^([A-Z]|\d{1,2}|[IVX]{1,6})\s?(\)|\.-|\.(?=\s)|-(?=\s))\s?")
# F79: series con cifra al inicio de línea: «ARTICULO 4.-» o «CLAUSULA 4:», y «2.4».
RE_ROTULO_CON_CIFRA = re.compile(
    r"^(ARTICULO|CLAUSULA)\s+(?:N[°O.]*\s*)?(\d{1,3})[°O]?\s*(?:\.-|[.:)-])"
)
RE_SUBNUMERAL = re.compile(
    r"^(\d{1,2}(?:\.\d{1,2}){0,2})\.(\d{1,2})(?:\.-|[.)-])?(?=\s+[A-ZÑ«“\"(])"
)
# F79: incisos y ordinales en el mismo párrafo, tras «:» o «;»
_RE_PARTIR_INCISOS = re.compile(
    r"(?<=[:;])\s+(?:[YEO]\s+)?(?=(?:[A-Z]|\d{1,2}|[IVX]{1,6})\)\s)"
)
RE_ORDINAL_EN_LINEA = re.compile(
    rf"(?<=[:;])\s+(?:[YE]\s+)?({_ORDINAL})(?=\s*(?:,|:|\.-))"
)
MAX_FALTAN = 3  # un salto mayor es una cita o un decimal, no un olvido
_LETRAS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_TEXTO_ROMANO = {valor: romano for romano, valor in _ROMANOS.items()}


def _texto_ordinal(n: int, genero: str) -> str:
    decena, unidad = divmod(n, 10)
    if decena > 3:  # no hay raíz de 40 en adelante
        return str(n)
    raices = [("DECIM", "VIGESIM", "TRIGESIM")[decena - 1]] if decena else []
    raices += [next(r for r, v in _ORDINALES.items() if v == unidad)] if unidad else []
    return " ".join(r + genero for r in raices)


# F41: rótulo con el ordinal mal escrito («OCTAO:», «DECIO:»); se compara con el
# que toca en la numeración. Desde la segunda cláusula: antes, «PRIMA:» (de un
# seguro) se parece a «PRIMERA».
RE_ROTULO = re.compile(r"^(?:CLAUSULA\s+)?([A-Z]{4,}(?:\s+[A-Z]{4,})?)\s*(?:\.-|[.:-])")


def _ordinal_mal_escrito(palabra: str, esperado: int) -> str | None:
    """El ordinal ``esperado`` (masculino o femenino) que ``palabra`` escribe mal."""
    candidatos = [_texto_ordinal(esperado, genero) for genero in "OA"]
    candidatos += [c.replace("SEPTIM", "SETIM") for c in candidatos]
    mejor = max(candidatos, key=lambda c: fuzz.ratio(palabra, c))
    if esperado < 2 or palabra in candidatos or palabra.removesuffix("S") == mejor:
        return None
    # 85: «OCTAO» y «DECIO» (91) sí; «SEGUN» frente a «SEGUNDA» (83) no
    return mejor if fuzz.ratio(palabra, mejor) >= 85 else None


def _clase_inciso(simbolo: str, ultimos: dict) -> tuple[str, int] | None:
    """(clase, valor) del inciso; «I», «V» y «X» son letra o romano según cuál
    continúa su secuencia."""
    if simbolo.isdigit():
        return "NUMERO", int(simbolo)
    opciones = [
        ("LETRA", _LETRAS.index(simbolo) + 1) if len(simbolo) == 1 else None,
        ("ROMANO", _ROMANOS[simbolo]) if simbolo in _ROMANOS else None,
    ]
    opciones = [o for o in opciones if o]
    for clase, valor in opciones:
        if ultimos.get(clase, 0) + 1 == valor:
            return clase, valor
    return opciones[0] if opciones else None


def _rompe_secuencia(ultimos: dict, clase: str, valor: int) -> int | None:
    """El valor esperado si ``valor`` rompe su secuencia; None si la sigue o la
    empieza (1, o primera vez que aparece la clase)."""
    anterior, ultimos[clase] = ultimos.get(clase), valor
    if valor == 1 or anterior is None or valor == anterior + 1:
        return None
    return anterior + 1


def _valor_ordinal(ordinal: str) -> int:
    return sum(_ORDINALES[r] for r in re.findall(_RAIZ_ORDINAL, ordinal))


def _salto(valores, textos) -> str:
    """F79: qué falta o se repite. ``valores``: (anterior, actual, esperado), y
    ``textos``, los mismos como se escriben en el proyecto."""
    anterior, actual, esperado = valores
    de_anterior, de_actual, de_esperado = textos
    if actual > esperado:
        return f"falta {de_esperado}: después de {de_anterior} viene {de_actual}"
    if actual == anterior:
        return f"{de_actual} se repite"
    return f"después de {de_anterior} viene {de_actual}"


def _rompe_serie(
    series: dict, clave: str, valor: int, seguidos_minimos: int = 1
) -> tuple[int, int] | None:
    """F79: (anterior, esperado) si ``valor`` salta o repite en una serie que empezó
    en 1; una serie que no empieza en 1 o un salto grande no se revisa. Un salto
    tras menos de ``seguidos_minimos`` números seguidos tampoco."""
    anterior, seguidos = series.get(clave, (None, 0))
    if valor == 1:
        series[clave] = (1, 1)
        return None
    if anterior is None or not anterior <= valor <= anterior + 1 + MAX_FALTAN:
        return None
    if valor == anterior + 1:
        series[clave] = (valor, seguidos + 1)
        return None
    series[clave] = (valor, 1)
    if valor > anterior and seguidos < seguidos_minimos:
        return None
    return anterior, anterior + 1


def _observacion_correlativo(hallado, correcto, detalle: str, clausula="") -> str:
    en = f"; cláusula {clausula}" if clausula else ""
    return f"[CORRELATIVO] «{hallado}» debe decir «{correcto}»   ({detalle}{en})"


def _ordinales_en_linea(t: str) -> list[str]:
    """F79: «…: PRIMERO, QUE …; SEGUNDO, QUE …; CUARTO, QUE …» en un párrafo."""
    obs, serie = [], {}
    for m in RE_ORDINAL_EN_LINEA.finditer(t):
        ordinal = re.sub(r"\s+", " ", m[1])
        valor = _valor_ordinal(ordinal)
        roto = _rompe_serie(serie, ordinal[-1], valor)
        if roto:
            valores = (roto[0], valor, roto[1])
            textos = [_texto_ordinal(n, ordinal[-1]) for n in valores]
            detalle = _salto(valores, textos)
            obs.append(_observacion_correlativo(ordinal, textos[2], detalle))
    return obs


def _texto_inciso(n: int, clase: str) -> str:
    if clase == "NUMERO":
        return str(n)
    if clase == "LETRA":
        return _LETRAS[n - 1] if n <= len(_LETRAS) else "?"
    return _TEXTO_ROMANO.get(n, "?")


class _Numeracion:
    """Estado de la numeración mientras se leen las líneas en orden."""

    def __init__(self):
        self.clausulas, self.articulos = {}, {}  # el estatuto numera aparte
        self.incisos, self.series, self.clausula = {}, {}, ""

    def leer(self, t: str) -> str | None:
        """La observación de una línea, si rompe su secuencia."""
        if m := RE_CLAUSULA.match(t) or RE_CLAUSULA_TITULO.match(t):
            return self._de_clausula(t, m)
        m = RE_ROTULO.match(t)
        siguiente = self.clausulas.get("*", 0) + 1
        if m and (ordinal := _ordinal_mal_escrito(m[1], siguiente)):
            return self._de_rotulo(m, ordinal)
        if m := RE_ROTULO_CON_CIFRA.match(t):
            self.incisos = {}
            return self._de_serie(m, m[1], "")
        if m := RE_SUBNUMERAL.match(t):
            return self._de_serie(m, m[1], f"{m[1]}.")
        m = RE_INCISO.match(t)
        if m and (inciso := _clase_inciso(m[1], self.incisos)):
            return self._de_inciso(m, *inciso)
        return None

    def _de_clausula(self, t: str, m: re.Match) -> str | None:
        ordinal, genero = re.sub(r"\s+", " ", m[1]), m[2]
        valor = _valor_ordinal(ordinal)
        articulo = t.startswith("ARTICULO")
        numeracion = self.articulos if articulo else self.clausulas
        general, numeracion["*"] = numeracion.get("*", 0), valor
        esperado = _rompe_secuencia(numeracion, genero, valor)
        self.incisos = {}
        if not articulo:
            self.clausula = ordinal
        if not esperado or valor == general + 1:
            return None
        # El otro género avanzó la numeración: la falta es contra ella.
        esperado = general + 1 if esperado <= general else esperado
        valores = (general, valor, esperado)
        textos = [_texto_ordinal(n, genero) for n in valores]
        return _observacion_correlativo(
            m[0],
            f"{m[0][: m.start(1)]}{textos[2]}{m[0][m.end(1) :]}",
            _salto(valores, textos),
        )

    def _de_rotulo(self, m: re.Match, ordinal: str) -> str:
        # cuenta como el ordinal que toca: la siguiente no salta
        siguiente = self.clausulas.get("*", 0) + 1
        self.clausulas["*"] = self.clausulas[ordinal[-1]] = siguiente
        self.incisos, self.clausula = {}, ordinal
        return (
            f"[CORRELATIVO] «{m[0]}» debe decir "
            f"«{m[0][: m.start(1)]}{ordinal}{m[0][m.end(1) :]}»"
        )

    def _de_serie(self, m: re.Match, clave: str, prefijo: str) -> str | None:
        valor = int(m[2])
        # Word puede numerar algunos párrafos solo («2.2») y ese número no llega
        # al texto: un salto tras un único número escrito no se avisa.
        roto = _rompe_serie(self.series, clave, valor, seguidos_minimos=2)
        if not roto:
            return None
        valores = (roto[0], valor, roto[1])
        return _observacion_correlativo(
            m[0],
            f"{m[0][: m.start(2)]}{roto[1]}{m[0][m.end(2) :]}",
            _salto(valores, [f"{prefijo}{n}" for n in valores]),
            self.clausula if prefijo else "",
        )

    def _de_inciso(self, m: re.Match, clase: str, valor: int) -> str | None:
        anterior = self.incisos.get(clase)
        esperado = _rompe_secuencia(self.incisos, clase, valor)
        if not esperado:
            return None
        valores = (anterior, valor, esperado)
        textos = [_texto_inciso(n, clase) for n in valores]
        return _observacion_correlativo(
            f"{m[1]}{m[2]}",
            f"{textos[2]}{m[2]}",
            _salto(valores, textos),
            self.clausula,
        )


def _correlativos(destino: str) -> list[str]:
    """F30: cláusulas (PRIMERA, SEGUNDA…) e incisos (a, b…; 1, 2…; I, II…) que
    saltan o repiten su número. Un 1 empieza una secuencia nueva; cada
    cláusula reinicia sus incisos. Femenino y masculino son secuencias aparte,
    salvo que el ordinal continúe la numeración general (SEGUNDO, TERCERA…).
    F79: artículos y cláusulas con número, subnumerales y numeración en línea."""
    obs, numeracion = [], _Numeracion()
    for linea in destino.splitlines():
        t = norm(linea)
        obs += _ordinales_en_linea(t)
        obs += filter(None, map(numeracion.leer, _RE_PARTIR_INCISOS.split(t)))
    # El proyecto puede repetir las cláusulas (la minuta inserta): la misma
    # observación es una, con varias apariciones en la pantalla.
    return list(dict.fromkeys(obs))


_RE_REPARTO = re.compile(
    r"COPROPIE|ACCION|CUOTA|PARTICIPACION|APORT|HERENCIA|HEREDER|LEGITIMA"
)
_RE_CADA_UNO = re.compile(r"CADA UN[AO]")
_RE_NO_REPARTO = re.compile(
    r"(?<![A-ZÑ])(?:INTERES(?:ES)?|MORAS?|MORATORI[AO]S?|PENALIDAD(?:ES)?|TASAS?"
    r"|COMISION(?:ES)?|DESCUENTOS?|IGV|IMPUESTOS?)(?![A-ZÑ])"
)
# F79: en una lista de una cuota por oración, esto tampoco reparte
_NO_REPARTE = (
    "QUORUM MAYORIAS? VOTOS? VOTACION CONCURR[A-Z]* ASIST[A-Z]* RESERVA UTILIDAD(?:ES)?"
    " DIVIDENDOS? MINIM[OA]S? MAXIM[OA]S? MENOS HASTA SUPERIOR INFERIOR"
).split()
_RE_NO_REPARTO_LISTA = re.compile(
    rf"(?<![A-ZÑ])(?:{'|'.join(_NO_REPARTE)}|MAS\s+DEL?)(?![A-ZÑ])"
)
_RE_FRACCION = re.compile(r"(?<![\d/.,])(\d{1,2})/(\d{1,2})(?![\d/])")
_RE_PORCENTAJE = re.compile(r"(?<![\d.,])(\d{1,3})(?:[.,](\d{1,2}))?\s*%")
_RE_POR_CIENTO = re.compile(r"(?<![A-ZÑ])POR CIENTO(?![A-ZÑ])")


def _cuotas(oracion: str) -> list[tuple[int, int, int]]:
    """(inicio, fin, centésimas) de cada porcentaje; en letras solo si la oración
    no trae cifras con %, para no contar dos veces «50% (CINCUENTA POR CIENTO)»."""
    cuotas = [
        (m.start(), m.end(), int(m[1]) * 100 + int((m[2] or "0").ljust(2, "0")))
        for m in _RE_PORCENTAJE.finditer(oracion)
    ]
    if cuotas:
        return cuotas
    fin = 0  # F79: desde la cuota anterior; «POR CIENTO Y CUARENTA» no es 140
    for m in _RE_POR_CIENTO.finditer(oracion):
        leido = _leer_letras(oracion[fin : m.start()].rstrip())
        if leido and leido[1] is not None:
            inicio, valor, decimales = leido
            centesimas = valor * 100 + int(decimales.ljust(2, "0")[:2])
            cuotas.append((fin + inicio, m.end(), centesimas))
        fin = m.end()
    return cuotas


def _porcentaje(centesimas: int) -> str:
    entero, resto = divmod(centesimas, 100)
    return f"{entero}.{resto:02d}" if resto else str(entero)


def _duenos(oracion: str, cuotas, nombres) -> list[str] | None:
    """F64: el nombre de cada cuota, antes («ANA EL 50 %») o después («50 % DE
    ANA»); None si a alguna le falta o dos comparten nombre."""

    def asignar(tramos, mas_cerca):
        duenos = []
        for tramo in tramos:
            presentes = [n for n in nombres if n in tramo]
            if not presentes:
                return None
            duenos.append(max(presentes, key=lambda n, t=tramo: mas_cerca(n, t)))
        return duenos if len(set(duenos)) == len(duenos) else None

    inicios = [0, *(fin for _, fin, _ in cuotas)]
    fines = [*(inicio for inicio, _, _ in cuotas[1:]), len(oracion)]
    return asignar(
        [oracion[inicios[i] : c[0]] for i, c in enumerate(cuotas)],
        lambda n, t: (t.rfind(n) + len(n), len(n)),
    ) or asignar(
        [oracion[c[1] : fines[i]] for i, c in enumerate(cuotas)],
        lambda n, t: (-t.find(n), len(n)),
    )


def _suma_valida(cuotas) -> bool:
    """100 % o un múltiplo (vendedores y compradores en la misma oración), o una
    cuota que es la suma de las demás (se transfiere el 50 % y se adquiere 25 %
    y 25 %)."""
    total = sum(c for _, _, c in cuotas)
    tolerancia = len(cuotas)  # redondeo: 33.33 % tres veces suma 99.99 %
    resto = total % 10000
    return min(resto, 10000 - resto) <= tolerancia or any(
        abs(total - 2 * c) <= tolerancia for _, _, c in cuotas
    )


def _repartos(texto: str, nombres):
    """F30/F64: (oración, cuotas, dueños) de cada oración que reparte entre
    personas: nombra a cada dueño o usa un término de reparto. Con «CADA UNO»
    no se puede sumar; intereses, moras y tasas no reparten. F79: las repartidas
    en una lista o en varias oraciones las ve `_repartos_en_lista`.
    """
    for oracion in _oraciones(texto):
        if _RE_CADA_UNO.search(oracion) or _RE_NO_REPARTO.search(oracion):
            continue
        cuotas = _cuotas(oracion)
        # F79: una fracción suelta puede ser otra cosa; se suma si cada una tiene dueño
        fracciones = [] if cuotas else _fracciones(oracion)
        if len(cuotas or fracciones) < 2:
            continue
        duenos = _duenos(oracion, cuotas or fracciones, nombres)
        if duenos or (cuotas and _RE_REPARTO.search(oracion)):
            yield oracion, cuotas or fracciones, duenos
    yield from _repartos_en_lista(texto, nombres)


def _fracciones(oracion: str) -> list[tuple[int, int, int]]:
    """F79: (inicio, fin, centésimas) de cada fracción propia («1/3»)."""
    return [
        (m.start(), m.end(), round(10000 * int(m[1]) / int(m[2])))
        for m in _RE_FRACCION.finditer(oracion)
        if 0 < int(m[1]) < int(m[2])
    ]


def _reparto_de_lista(grupo, anuncio: str, nombres):
    """F79: (oraciones unidas, cuotas, dueños) si la lista reparte; si no, None."""
    duenos = [
        max((n for n in nombres if n in o), key=len, default=None) for o, _ in grupo
    ]
    con_dueno = None not in duenos and len(set(duenos)) == len(duenos)
    if not (
        con_dueno
        or all(_RE_REPARTO.search(o) for o, _ in grupo)
        or (anuncio.endswith(":") and _RE_REPARTO.search(anuncio))
    ):
        return None
    unidas, cuotas = "", []
    for oracion, (inicio, fin, centesimas) in grupo:
        cuotas.append((len(unidas) + inicio, len(unidas) + fin, centesimas))
        unidas += oracion + " "
    return unidas, cuotas, duenos if con_dueno else None


def _repartos_en_lista(texto: str, nombres):
    """F79: cuotas de una en una en oraciones seguidas (lista o varias oraciones).

    Reparte si cada una nombra a un dueño distinto, si todas usan un término de
    reparto o si las anuncia una oración con ese término terminada en «:».
    """
    grupo, anuncio, previa = [], "", ""
    for oracion in [*filter(None, _oraciones(texto)), ""]:
        cuotas = _cuotas(oracion)
        excluida = any(
            patron.search(oracion)
            for patron in (_RE_CADA_UNO, _RE_NO_REPARTO, _RE_NO_REPARTO_LISTA)
        )
        if len(cuotas) == 1 and not excluida:
            anuncio = anuncio if grupo else previa
            grupo.append((oracion, cuotas[0]))
            continue
        if len(grupo) > 1 and (r := _reparto_de_lista(grupo, anuncio, nombres)):
            yield r
        grupo, previa = [], oracion


def _copropiedad(destino: str, nombres=frozenset(), minutas=None) -> list[str]:
    """F30: cuotas de una misma oración que no suman 100 %. F64: en todo acto
    que reparte entre personas, con la cuota que la minuta da a cada una."""
    en_minuta = [
        dict(zip(duenos, (c for _, _, c in cuotas)))
        for texto in (minutas or {}).values()
        for _, cuotas, duenos in _repartos(texto, nombres)
        if duenos and _suma_valida(cuotas)
    ]
    obs = []
    for oracion, cuotas, duenos in _repartos(destino, nombres):
        if _suma_valida(cuotas):
            continue
        total = sum(c for _, _, c in cuotas)
        partes = [f"las cuotas suman {_porcentaje(total)} %"]
        if minutas is not None:
            reparto = next(
                (r for r in en_minuta if duenos and set(r) == set(duenos)), None
            )
            distintas = [
                (n, reparto[n], c)
                for n, (_, _, c) in zip(duenos or (), cuotas)
                if reparto and reparto[n] != c
            ]
            if distintas:
                partes += [
                    "la minuta dice «"
                    + ", ".join(f"{n} {_porcentaje(m)} %" for n, m, _ in distintas)
                    + "»",
                    "se sugiere «"
                    + ", ".join(
                        f"{n} {_porcentaje(m)} % (dice {_porcentaje(c)} %)"
                        for n, m, c in distintas
                    )
                    + "»",
                ]
            else:
                partes.append("la minuta no trae el dato")
        tramo = oracion[cuotas[0][0] : cuotas[-1][1]]
        obs.append(
            f"[COPROPIEDAD] «{tramo}» debe decir «100 %»   ({'; '.join(partes)})"
        )
    return obs


def _bloques(destino: str) -> list[list[str]]:
    """F79: las líneas normalizadas de cada cláusula o artículo."""
    bloques = [[]]
    for linea in destino.splitlines():
        t = norm(linea)
        if any(
            patron.match(t)
            for patron in (RE_CLAUSULA, RE_CLAUSULA_TITULO, RE_ROTULO_CON_CIFRA)
        ):
            bloques.append([])
        if t:
            bloques[-1].append(t)
    return bloques


_PARTES_DEL_CAPITAL = r"(ACCIONES|PARTICIPACIONES)"
_RE_TOTAL_PARTES = re.compile(
    r"(?:REPRESENTAD|DIVIDID|CONFORMAD|COMPUEST|CONSTITUID)[AO]\s+(?:POR|EN)\s+"
    rf"(\d[\d,]*)\s*(?:\([^)]*\)\s*)?{_PARTES_DEL_CAPITAL}"
)
_RE_PARTES_SUSCRITAS = re.compile(
    r"(?:SUSCRIB\w*|TITULAR\s+DE|PROPIETARI[OA]\s+DE)\s+(?:Y\s+PAGA\s+)?"
    rf"(\d[\d,]*)\s*(?:\([^)]*\)\s*)?{_PARTES_DEL_CAPITAL}"
)
_RE_VALOR_NOMINAL = re.compile(
    rf"{_PARTES_DEL_CAPITAL}[^.;:]{{0,60}}?\s(S/\.?|US\$)\s*({_CIFRA})"
    r"\s*(?:\([^)]*\)\s*)?CADA\s+UNA"
)
_RE_CAPITAL = re.compile(rf"CAPITAL(?:\s+[A-ZÑ]+){{0,8}}?\s+(S/\.?|US\$)\s*({_CIFRA})")
_RE_APORTE = re.compile(
    rf"APORT\w*(?:\s+[A-ZÑ]+){{0,5}}?:?\s+(S/\.?|US\$)\s*({_CIFRA})"
)
_RE_CAMBIO_DE_CAPITAL = re.compile(r"AUMENT|INCREMENT|REDUC|REDUZ|MODIFIC|CAPITALIZ")
_RE_APORTE_MIXTO = re.compile(r"(?<![A-ZÑ])(?:BIENES|NO DINERARI)")


def _centimos(cifra: str) -> int:
    entero, _, decimales = cifra.replace(",", "").partition(".")
    return int(entero) * 100 + int((decimales or "0").ljust(2, "0"))


def _importe(centimos: int) -> str:
    return f"{centimos // 100:,}.{centimos % 100:02d}"


def _suma(hallado: str, esperado: str, detalle: str) -> str:
    return f"[SUMA] «{hallado}» debe decir «{esperado}»   ({detalle})"


def _suma_de_partes(bloque: str, total: re.Match) -> str | None:
    """F79: las acciones o participaciones suscritas frente al total declarado."""
    cantidad, partes = int(total[1].replace(",", "")), total[2]
    suscritas = [
        int(m[1].replace(",", ""))
        for m in _RE_PARTES_SUSCRITAS.finditer(bloque, total.end())
        if m[2] == partes
    ]
    # El doble o el triple es la misma lista repetida, no un error de suma.
    if len(suscritas) < 2 or not cantidad or sum(suscritas) % cantidad == 0:
        return None
    return _suma(
        " + ".join(f"{n:,}" for n in suscritas) + f" {partes}",
        f"{cantidad:,} {partes}",
        f"las {partes.lower()} suscritas suman {sum(suscritas):,} y el total "
        f"declarado es {cantidad:,}",
    )


def _suma_de_aportes(bloque: str, capital: re.Match) -> str | None:
    """F79: los aportes frente al capital, en la misma moneda."""
    moneda, valor = capital[1].rstrip("."), _centimos(capital[2])
    aportes = [
        (m[1].rstrip("."), m[2]) for m in _RE_APORTE.finditer(bloque, capital.end())
    ]
    suma = sum(_centimos(c) for _, c in aportes)
    comparables = len(aportes) > 1 and {m for m, _ in aportes} == {moneda}
    if not comparables or suma % valor == 0 or _RE_APORTE_MIXTO.search(bloque):
        return None
    return _suma(
        " + ".join(f"{m} {c}" for m, c in aportes),
        f"{moneda} {capital[2]}",
        f"los aportes suman {_importe(suma)} y el capital es {capital[2]}",
    )


def _valor_de_partes(bloque: str, total: re.Match, capital: re.Match) -> str | None:
    """F79: el número de acciones por su valor nominal frente al capital."""
    nominal = _RE_VALOR_NOMINAL.search(bloque, total.start())
    moneda = capital[1].rstrip(".")
    if not nominal or nominal[2].rstrip(".") != moneda:
        return None
    cantidad, partes = int(total[1].replace(",", "")), total[2]
    producto = cantidad * _centimos(nominal[3])
    if producto == _centimos(capital[2]):
        return None
    return _suma(
        f"{cantidad:,} {partes} DE {moneda} {nominal[3]}",
        f"{moneda} {capital[2]}",
        f"{cantidad:,} {partes.lower()} de {nominal[3]} hacen "
        f"{_importe(producto)} y el capital es {capital[2]}",
    )


def _sumas_del_capital(bloque: str) -> list[str]:
    """F79: acciones suscritas, aportes y valor nominal de una cláusula."""
    total, capital = _RE_TOTAL_PARTES.search(bloque), _RE_CAPITAL.search(bloque)
    if _RE_CAMBIO_DE_CAPITAL.search(bloque) or (capital and not _centimos(capital[2])):
        capital = None
    avisos = (
        total and _suma_de_partes(bloque, total),
        capital and _suma_de_aportes(bloque, capital),
        total and capital and _valor_de_partes(bloque, total, capital),
    )
    return [aviso for aviso in avisos if aviso]


_RE_PRECIO = re.compile(
    r"(?:PRECIO\b(?!\s+(?:POR|DEL?)\s+(?:CADA\s+)?(?:METRO|M2|UNIDAD)|\s+UNITARIO)"
    # kardex 73808: «entrega … la suma de S/ X … de la siguiente manera: 1.- S/ …»
    r"|(?P<suma>\bLA\s+SUMA\s+(?:TOTAL\s+)?DE\b))"
    rf"[^:;]{{0,160}}?(?P<moneda>S/\.?|US\$)\s*(?P<cifra>{_CIFRA})"
)
_RE_FORMA_DE_PAGO = re.compile(
    r"SIGUIENTE\s+(?:FORMA|MANERA|MODO)|(?:FORMA|MANERA|MODO)\s+SIGUIENTE"
    r"|FORMA\s+DE\s+PAGO|SE\s+PAGA(?:RA)?\s+ASI"
)
_RE_PAGO = re.compile(
    rf"(?:(?P<cuotas>\d{{1,3}})\s+(?:\([^)]*\)\s*)?CUOTAS[^.;]{{0,60}}?\s)?"
    rf"(?P<moneda>S/\.?|US\$)\s*(?P<cifra>{_CIFRA})"
)
_RE_ITEM = re.compile(r"^(?:[A-Z]\)|\d{1,2}(?:\.\d{1,2})*\s?[.)-]|[IVX]{1,6}\)|[-•·*])")
_RE_CON_RECARGO = re.compile(r"INTERES|IMPUEST|I\.?G\.?V|TRIBUT")
_RE_SALDO = re.compile(r"(?<![A-ZÑ])(?:SALDO|RESTO|REMANENTE|DIFERENCIA)(?![A-ZÑ])")
MAX_IMPORTES = 12  # para probar todos los grupos de importes
MAX_HASTA_FORMA = 400  # letras entre el precio y «de la siguiente forma»


def _pago_incierto(region: str) -> bool:
    """Con intereses o impuestos, o con un saldo sin importe, no se puede sumar."""
    return bool(_RE_CON_RECARGO.search(region)) or any(
        _RE_SALDO.search(tramo) and not _RE_PAGO.search(tramo)
        for tramo in re.split(r"[;\n]|,(?!\d)|\.\s| Y ", region)
    )


def _algun_grupo_suma(importes, total: int) -> bool:
    sumas = {0}
    for n in importes:
        sumas |= {s + n for s in sumas}
    return total in sumas


def _valor_del_pago(m: re.Match) -> int:
    return _centimos(m["cifra"]) * int(m["cuotas"] or 1)


def _pagos_del_precio(lineas: list[str]) -> list[str]:
    """F79: los pagos anunciados con «de la siguiente forma» deben sumar el precio."""
    bloque = "\n".join(lineas)
    precio = _RE_PRECIO.search(bloque)
    forma = _RE_FORMA_DE_PAGO.search(bloque, precio.end()) if precio else None
    if not forma or forma.start() - precio.end() > MAX_HASTA_FORMA:
        return []
    moneda, total = precio["moneda"].rstrip("."), _centimos(precio["cifra"])
    resto, *siguientes = bloque[forma.end() :].split("\n")
    items = [x for x in siguientes if _RE_ITEM.match(x) and _RE_PAGO.search(x)]
    region = "\n".join([resto, *items])
    todos = list(_RE_PAGO.finditer(region))
    # en una lista, el primer importe de cada ítem; los demás lo desglosan
    pagos = [_RE_PAGO.search(x) for x in items] or todos
    if (
        not 1 < len(pagos) <= len(todos) <= MAX_IMPORTES
        or {m["moneda"].rstrip(".") for m in todos} != {moneda}
        or _pago_incierto(region)
        or _algun_grupo_suma(map(_valor_del_pago, todos), total)
    ):
        return []
    suma = _importe(sum(map(_valor_del_pago, pagos)))
    if precio["suma"]:
        # Kardex 73808: los cheques constan uno por uno; lo que falla es el total.
        return [
            _suma(
                f"{moneda} {precio['cifra']}",
                f"{moneda} {suma}",
                f"los pagos suman {suma} y la suma declarada es {precio['cifra']}",
            )
        ]
    return [
        _suma(
            " + ".join(
                (f"{m['cuotas']} CUOTAS DE " if m["cuotas"] else "")
                + f"{moneda} {m['cifra']}"
                for m in pagos
            ),
            f"{moneda} {precio['cifra']}",
            f"los pagos suman {suma} y el precio es {precio['cifra']}",
        )
    ]


def _sumas(destino: str) -> list[str]:
    avisos = (
        aviso
        for lineas in _bloques(destino)
        for aviso in (
            *_sumas_del_capital(" ".join(lineas)),
            *_pagos_del_precio(lineas),
        )
    )
    return list(dict.fromkeys(avisos))  # una vez aunque se repita la cláusula


RE_CITA = re.compile(rf"CLAUSULAS?\s+({_ORDINAL}(?:(?:\s*,\s*|\s+[YE]\s+){_ORDINAL})*)")
# «DEL CONTRATO DE PRESTAMO»: la cláusula es de otro documento.
_RE_DE = re.compile(r"\s+DE(?:L|\s+L[AO]S?)?\s+([A-ZÑ]+)")
_ESTE_DOCUMENTO = frozenset({"PRESENTE", "ESTE", "ESTA"})


def _de_otro_documento(texto: str, fin: int) -> bool:
    m = _RE_DE.match(texto, fin)
    return bool(m) and m[1] not in _ESTE_DOCUMENTO


def _clausulas_existentes(lineas: list[str]) -> set[int]:
    ordinales = {
        _valor_ordinal(m[1])
        for t in lineas
        if (m := RE_CLAUSULA.match(t) or RE_CLAUSULA_TITULO.match(t))
        and not t.startswith("ARTICULO")
    }
    cifras = {
        int(m[2])
        for t in lineas
        if (m := RE_ROTULO_CON_CIFRA.match(t)) and m[1] == "CLAUSULA"
    }
    return ordinales | cifras


def _remisiones(destino: str) -> list[str]:
    """F79: cláusulas citadas con un número mayor que el de la última."""
    lineas = [norm(linea) for linea in destino.splitlines()]
    existentes = _clausulas_existentes(lineas)
    if len(existentes) < 3:
        return []
    texto = " ".join(lineas)
    citadas = dict.fromkeys(
        re.sub(r"\s+", " ", ordinal)
        for m in RE_CITA.finditer(texto)
        if not _de_otro_documento(texto, m.end())
        for ordinal in re.findall(_ORDINAL, m[1])
    )
    ultima = max(existentes)
    return [
        f"[REMISION] «CLAUSULA {ordinal}» debe decir «una cláusula del proyecto»   "
        f"(cita la cláusula {ordinal} y el proyecto llega hasta la "
        f"{_texto_ordinal(ultima, 'A')})"
        for ordinal in citadas
        if _valor_ordinal(ordinal) > ultima
    ]


_RE_MONTO_OBSERVADO = re.compile(r"\[MONTO\] «(?:US\$ )?([\d,.]+)»")


def _cantidades_observadas(fuente, d: str, previas=()) -> list[str]:
    """F30: precio, tasación, valor o hipoteca del borrador cuya cifra no es la
    de ese mismo concepto en las fuentes. Sin el concepto en las fuentes, nada.
    Una cifra que ``previas`` ya observa como MONTO no se repite."""
    por_concepto = {}
    for concepto, cifra in fuente:
        por_concepto.setdefault(concepto, set()).add(cifra)
    ya_observadas = {m[1] for o in previas if (m := _RE_MONTO_OBSERVADO.match(o))}
    obs = []
    for concepto, cifra in cantidades_de(d):
        esperados = por_concepto.get(concepto, set())
        if (
            not esperados
            or cifra in ya_observadas
            or cifra.replace(",", "") in {e.replace(",", "") for e in esperados}
        ):
            continue
        esperado = min(
            sorted(esperados), key=lambda e, c=cifra: Levenshtein.distance(c, e)
        )
        nombre = concepto.replace("_", " ")
        obs.append(f"[MONTO] «{cifra}» debe decir «{esperado}»   (concepto: {nombre})")
    return obs


def _registrales_observados(fuente, d: str) -> list[str]:
    """F30: zona, registro, oficina y provincia del borrador.

    - La zona existe (I a XIV) y su sede es la de SUNARP.
    - El valor está en las fuentes, si las fuentes traen esa clase. Zona y
      registro son listas cerradas: con un único valor en las fuentes, ese es el
      esperado. Oficina y provincia son texto: «debe decir» solo si se parecen
      (ratio >= 80); una provincia distinta sin parecido no se observa, porque
      el borrador nombra lugares que no están en las fuentes (la notaría).
    """
    por_clase = {}
    for clase, valor in fuente:
        por_clase.setdefault(clase, set()).add(valor)
    obs = []
    for clase, valor, m in datos_registrales(d):
        frase = d[m.start() : m.start(1) + len(valor)]
        if clase == "ZONA":
            numero = _ROMANOS.get(valor, 0)
            if not 1 <= numero <= len(_ZONAS_REGISTRALES):
                obs.append(
                    f"[DATO_REGISTRAL] «{frase}» no coincide con ninguna fuente   "
                    f"(SUNARP tiene {len(_ZONAS_REGISTRALES)} zonas registrales)"
                )
                continue
            sede = _ZONAS_REGISTRALES[numero - 1]
            if m[2] and m[2].replace("CUZCO", "CUSCO") != sede:
                obs.append(
                    f"[DATO_REGISTRAL] «{m[0]}» debe decir "
                    f"«{m[0][: m.start(2) - m.start()]}{sede}»   "
                    f"(sede de la zona registral {valor})"
                )
        esperados = por_clase.get(clase, set())
        if clase == "REGISTRO":
            esperados = {
                e
                for e in esperados
                if (e in _REGISTROS_DE_BIENES) == (valor in _REGISTROS_DE_BIENES)
            }
        if not esperados or valor in esperados:
            continue
        # «LIMA» y «LIMA SUPERINTENDENCIA NACIONAL» (pegada a la línea siguiente
        # del certificado) son el mismo lugar.
        if clase in {"OFICINA", "PROVINCIA"} and any(
            f" {e} ".startswith(f" {valor} ") or f" {valor} ".startswith(f" {e} ")
            for e in esperados
        ):
            continue
        cercano, parecido, _ = process.extractOne(
            valor, sorted(esperados), scorer=fuzz.ratio
        )
        if (clase in {"ZONA", "REGISTRO"} and len(esperados) == 1) or (
            clase in {"OFICINA", "PROVINCIA"} and parecido >= 80
        ):
            obs.append(
                f"[DATO_REGISTRAL] «{frase}» debe decir "
                f"«{frase[: len(frase) - len(valor)]}{cercano}»"
            )
        elif clase != "PROVINCIA":
            obs.append(f"[DATO_REGISTRAL] «{frase}» no coincide con ninguna fuente")
    return obs


def _nombres_por_ventana(conocidos, d: str, ya_vistos, solo=None) -> list[str]:
    """F19: la ventana del borrador más parecida a cada nombre de las fuentes.

    La corrección es el nombre más parecido a esa ventana, que puede no ser el
    que la encontró: «ALMA LUMARIO» también se acerca a «ALBA LUMARIA».

    ``solo`` limita los nombres que se observan; todos los conocidos reservan
    sus apariciones exactas (un nombre cortado sigue protegiendo su tramo)."""
    # Solo letras: un signo que arrastra el OCR («NOMBRE:») no es una diferencia.
    conocidos = {" ".join(re.findall(r"[A-ZÑ]+", norm(n))) for n in conocidos} - {""}
    tokens = re.findall(r"[A-ZÑ]+", d)
    ventanas = {}
    for n in conocidos:
        k = len(n.split())
        ventanas.setdefault(
            k, [" ".join(tokens[i : i + k]) for i in range(len(tokens) - k + 1)]
        )
    exactos = {
        j
        for n in conocidos
        for i, v in enumerate(ventanas[len(n.split())])
        if v == n
        for j in range(i, i + len(n.split()))
    }
    observables = (
        conocidos
        if solo is None
        else {" ".join(re.findall(r"[A-ZÑ]+", norm(n))) for n in solo}
    )
    observables &= conocidos
    obs = []
    for n in sorted(observables):
        k = len(n.split())
        libres = {
            i: v
            for i, v in enumerate(ventanas[k])
            if exactos.isdisjoint(range(i, i + k))
        }
        m = process.extractOne(n, libres, scorer=fuzz.ratio, score_cutoff=85)
        if m and m[0] not in ya_vistos:
            ya_vistos.add(m[0])
            parecidos = _mas_parecidos(m[0], observables, 85)
            obs.append(f"[NOMBRE] «{m[0]}» {_debe_decir(parecidos)}")
    return obs


def _debe_decir(valores: list[str]) -> str:
    """Sugiere solo un valor único; entre varios sería al azar (kardex 73808)."""
    if len(valores) == 1:
        return f"debe decir «{valores[0]}»"
    return "no coincide con ninguna fuente"


def _cercanos(valor: str, fuente) -> list[str]:
    """Los valores de la fuente a menor distancia de Levenshtein, si es <= 2 (F19/F22)."""
    distancias = {v: Levenshtein.distance(valor, v) for v in fuente}
    menor = min(distancias.values(), default=3)
    return sorted(v for v, distancia in distancias.items() if distancia == menor <= 2)


def _mas_parecidos(valor: str, opciones, minimo: float) -> list[str]:
    """Las opciones más parecidas a ``valor``; más de una si empatan.

    Un conjunto no tiene orden: quedarse con «la primera» cambiaba de un proceso
    a otro (P-01) y podía ser el dato de otra persona.
    """
    hallados = process.extract(
        valor, opciones, scorer=fuzz.ratio, limit=None, score_cutoff=minimo
    )
    return sorted(v for v, puntaje, _ in hallados if puntaje == hallados[0][1])


_RE_CUOTA = re.compile(r"(?:CUOTA\s*(?:N[O°]?\.?\s*)?)?(\d{1,3})(?![\d.,/])")
_RE_FECHA = re.compile(r"\b\d{2}/\d{2}/\d{4}\b")


def _rotulo_fila(linea: str, importes: int) -> str | None:
    """F27: fila de cronograma = varios importes y numero de cuota o fecha."""
    if importes < 2:
        return None
    if m := _RE_CUOTA.match(linea):
        return f"CUOTA {int(m.group(1))}"
    if m := _RE_FECHA.search(linea):
        return f"CUOTA DEL {m.group()}"
    return None


def _montos_por_posicion(minutas: Mapping[str, str], destino: str, umbral: int):
    """F27: por cada importe del borrador, en orden, (esperado, sufijo) del
    importe en la misma posicion de su linea par en la minuta, o None.

    Par: la fila de cronograma con el mismo rotulo o, si no, el parrafo
    (> 80 caracteres, como ``parrafos``) de mayor ``partial_ratio`` >= umbral.
    Con distinto numero de importes no hay par: una insercion no desplaza todo.
    """
    fuente = [
        (linea, ms, pagina)
        for pagina in _paginas(minutas)
        for linea in map(norm, pagina.texto.splitlines())
        if (ms := list(RE_MONTO_LEIDO.finditer(linea)))
    ]
    pares = []
    for linea in map(norm, destino.splitlines()):
        if not (ms := list(RE_MONTO.finditer(linea))):
            continue
        rotulo = _rotulo_fila(linea, len(ms))
        candidatas = [
            f for f in fuente if rotulo and _rotulo_fila(f[0], len(f[1])) == rotulo
        ]
        par = max(candidatas, key=lambda f: fuzz.ratio(linea, f[0]), default=None)
        if par is None and len(linea) > 80:
            par = max(
                (f for f in fuente if len(f[0]) > 80),
                key=lambda f: fuzz.partial_ratio(linea, f[0]),
                default=None,
            )
            if par and fuzz.partial_ratio(linea, par[0]) < umbral:
                par = None
        if par is None or len(par[1]) != len(ms):
            pares += [None] * len(ms)
            continue
        texto, esperados, pagina = par
        for m in esperados:
            if not re.fullmatch(_CIFRA, m[2] or m[3]):
                pares.append(ILEGIBLE)
                continue
            concepto = _rotulo_fila(texto, len(esperados)) or " ".join(
                re.findall(r"[\w/]+", RE_MONTO.sub(" ", texto[: m.start()]))[-6:]
            )
            pares.append(
                (
                    _monto(m),
                    f"   (concepto: {concepto}; fuente: {pagina.fuente}, "
                    f"p. {pagina.numero})",
                )
            )
    return pares


def _empresas_observadas(empresas, d: str) -> list[str]:
    """F35: razón social y domicilio del borrador contra la ficha RUC.

    La razón social se busca en las palabras que preceden a cada forma
    societaria (E.I.R.L., S.A.C., …), para no confundirla con otra palabra.
    El domicilio es el que sigue al RUC («… <ruc>, CON DOMICILIO LEGAL EN …»):
    sus cifras deben estar en la ficha y el número de la ficha, en él. Una
    ficha sin cifras en su domicilio no permite comparar.
    """
    obs, vistos = [], set()
    formas = list(RE_FORMA_SOCIETARIA.finditer(d))
    for empresa in sorted(empresas):
        distintivo = _distintivo(empresa.razon)
        nombre = " ".join(re.findall(r"[A-ZÑ0-9]+", distintivo))
        k = len(nombre.split())
        for forma in formas:
            previo = re.findall(
                r"[A-ZÑ0-9]+", d[max(0, forma.start() - 200) : forma.start()]
            )
            hallado = " ".join(previo[-k:])
            if (
                hallado != nombre
                and hallado not in vistos
                and fuzz.ratio(hallado, nombre) >= 85
            ):
                vistos.add(hallado)
                obs.append(
                    f"[RAZON_SOCIAL] «{hallado}» debe decir «{distintivo}»   (ficha RUC)"
                )
        for m in empresa.numeros and re.finditer(
            rf"{empresa.ruc}\W+(?:[A-Z]+\W+){{0,2}}?DOMICILIO(?: LEGAL| FISCAL)? EN "
            r"(.{3,150}?)(?=,? (?:DISTRITO|PROVINCIA|DEPARTAMENTO|DEBIDAMENTE)\b|;|$)",
            d,
        ):
            numeros = {int(n) for n in re.findall(r"\d+", m[1])}
            if numeros - empresa.numeros or (
                empresa.nro and empresa.nro not in numeros
            ):
                obs.append(
                    f"[DOMICILIO_FISCAL] «{m[1]}» debe decir «{empresa.domicilio}»   "
                    "(ficha RUC)"
                )
    return obs


def _mismo_importe_mal_leido(valor: str, leido: str) -> bool:
    """Misma moneda y un dígito de diferencia: el cero que el OCR se comió."""
    moneda = lambda s: s.startswith("US$")  # noqa: E731
    cifras = lambda s: re.sub(r"\D", "", s)  # noqa: E731
    return moneda(valor) == moneda(leido) and (
        Levenshtein.distance(cifras(valor), cifras(leido)) <= 1
    )


def revisar(
    cat: dict[str, set[str]],
    destino: str,
    umbral: int,
    exigibles=None,
    montos_exigibles=None,
    minutas=None,
) -> list[str]:
    """``exigibles`` y ``montos_exigibles`` limitan el FALTA de NOMBRE (F16) y
    de MONTO (F24); ``None`` exige todos. ``minutas`` ({archivo: texto}) activa
    la verificacion de montos por posicion (F27) y limita el FALTA de PARTIDA a
    las partidas de la minuta (F35): las fuentes traen también antecedentes. El
    de DNI, a las fichas y la minuta (F16): no al de una mención."""
    d = norm(destino)
    partidas_minuta = dnis_exigibles = None
    if minutas is not None:
        partidas_minuta = {
            p for texto in minutas.values() for p in RE_PARTIDA.findall(norm(texto))
        }
        # F16: menciones y adjuntos reconocen, no exigen; tampoco su DNI.
        dnis_exigibles = {
            d for texto in minutas.values() for d in RE_DNI_DOC.findall(norm(texto))
        } | {p.documento for p in getattr(cat, "personas", ())}
    obs, vistos = [], {k: set() for k in cat}
    palabras_minuta = [
        re.findall(r"[^\W\d_]+", norm(texto)) for texto in (minutas or {}).values()
    ]

    def en_minuta(valor):
        """F39: cómo escribe la minuta un nombre sin ficha, si lo escribe distinto.

        ponytail: ventanas del mismo número de palabras y ratio >= 80; un nombre
        de menos de 3 palabras se parece a demasiados y no se busca.
        """
        n = len(valor.split())
        ventanas = {
            " ".join(p[i : i + n])
            for p in palabras_minuta
            for i in range(len(p) - n + 1)
        }
        if n < 3 or valor in ventanas:
            return None
        parecidos = _mas_parecidos(valor, ventanas, 80)
        return parecidos[0] if len(parecidos) == 1 else None

    def del_titular(valor, parecidos):
        """De los igual de parecidos, el de la persona que el borrador nombra con
        ``valor``: el DNI por su nombre o el nombre por su DNI. Todos, si no se sabe."""
        juntos = set()
        for linea in map(norm, destino.splitlines()):
            if valor not in linea:
                continue
            nombre = {n for n, conyuge in _nombres_marcados(linea) if not conyuge}
            dni = set(RE_DNI_BORRADOR.findall(linea))
            if len(nombre) == len(dni) == 1 and valor in nombre | dni:
                juntos |= {_nombre_clave(n) for n in nombre} | dni
        suyos = {
            dato
            for p in getattr(cat, "_registros", tuple)()
            if p.documento in juntos or _nombre_clave(p.nombre) in juntos
            for dato in (p.nombre, p.documento)
        }
        unico = [v for v in parecidos if v in suyos]
        return unico if len(unico) == 1 else parecidos

    def check(campo, valor, ctx=""):
        vistos[campo].add(valor)
        if valor in cat[campo]:
            return
        parecidos = _mas_parecidos(valor, cat[campo], 65)
        if len(parecidos) > 1 and campo in ("NOMBRE", "DNI"):
            parecidos = del_titular(valor, parecidos)
        if not parecidos and campo in ("NOMBRE", "DNI"):
            # Nadie así en los recaudos: no se puede verificar; es aviso, no error.
            dice = en_minuta(valor) if campo == "NOMBRE" else None
            nota = f"; la minuta dice «{dice}»" if dice else ""
            obs.append(
                f"[SIN_FICHA] «{valor}» sin ficha RENIEC en los recaudos{nota}{ctx}"
            )
        else:
            obs.append(f"[{campo}] «{valor}» {_debe_decir(parecidos)}{ctx}")

    for n in nombres(d):
        check("NOMBRE", n)
    # la caratula lista los nombres sueltos, sin "DE NACIONALIDAD" que los delate.
    # ponytail: heuristica por linea corta; si aparecen falsos positivos, acotar a
    # las lineas anteriores a "EN LA CIUDAD DE".
    vistos_caratula = set()
    for linea in map(norm, destino.splitlines()):
        if not (4 < len(linea) < 60):
            continue
        cand = " ".join(_sin_bordes(linea.rstrip(",.").split()))
        if cand in vistos["NOMBRE"] or cand in vistos_caratula:
            continue
        if not 2 <= len(cand.split()) <= 7 or not cand.replace(" ", "").isalpha():
            continue
        parecidos = _mas_parecidos(cand, cat["NOMBRE"], 80)
        if not parecidos or cand in parecidos:
            continue
        vistos_caratula.add(cand)
        obs.append(f"[NOMBRE] «{cand}» {_debe_decir(parecidos)}   (caratula)")
        if len(parecidos) == 1:
            vistos["NOMBRE"].add(parecidos[0])
    completos = _sin_fragmentos(cat)
    obs += _nombres_por_ventana(
        cat["NOMBRE"], d, vistos["NOMBRE"] | vistos_caratula, completos
    )
    for m in RE_DNI_BORRADOR.finditer(d):
        v, ctx = m.group(1), f"   …{d[max(0, m.start() - 55) : m.end()][-70:]}"
        if len(v) == 8:
            check("DNI", v, ctx)
            continue
        cercanos = _cercanos(v, cat["DNI"])
        if len(cercanos) > 1:
            cercanos = del_titular(v, cercanos)
        unico = len(cercanos) == 1
        esperado = _debe_decir(cercanos) if unico else "debe tener 8 dígitos"
        obs.append(f"[DNI] «{v}» {esperado}{ctx}")
    for v in RE_PARTIDA.findall(d):
        check("PARTIDA", v)
    valores = montos_de(d)
    pares = _montos_por_posicion(minutas or {}, destino, umbral)
    if len(pares) != len(valores):  # un importe partido entre dos lineas
        pares = [None] * len(valores)
    # Lecturas mal formadas de la minuta («47,00.00»): el importe está en la
    # fuente aunque no se lea; no se compara ni se sugiere otro parecido.
    ilegibles = [
        _monto(m)
        for texto in (minutas or {}).values()
        for m in RE_MONTO_LEIDO.finditer(norm(texto))
        if not re.fullmatch(_CIFRA, m[2] or m[3])
    ]
    for v, par in zip(valores, pares):
        if par is ILEGIBLE or (
            par is None
            and v not in cat["MONTO"]
            and any(_mismo_importe_mal_leido(v, x) for x in ilegibles)
        ):
            vistos["MONTO"].add(v)
            continue
        if par is None:
            check("MONTO", v)
            continue
        vistos["MONTO"].add(v)
        if v != par[0]:
            # el esperado ya queda dicho aqui: no se repite como FALTA
            vistos["MONTO"].add(par[0])
            obs.append(f"[MONTO] «{v}» debe decir «{par[0]}»{par[1]}")
    # F22: cada aparición; el dict legado de cuatro campos no trae RUC ni DIRECCION.
    rucs = cat.get("RUC", frozenset())
    for v in RE_RUC_BORRADOR.findall(d):
        vistos.setdefault("RUC", set()).add(v)
        if v not in rucs:
            # Entre dos RUC igual de cerca, el menor (F22, FR-002).
            obs.append(f"[RUC] «{v}» {_debe_decir(_cercanos(v, rucs)[:1])}")
    for hallado, esperado in _direcciones_observadas(
        cat.get("DIRECCION", ()), destino, getattr(cat, "vocabulario", Counter())
    ):
        obs.append(f"[DIRECCION] «{hallado}» debe decir «{esperado}»")
    # F64: los valores de la minuta desempatan cifra y letras.
    valores = _valores_minuta(minutas) if minutas is not None else None
    obs += _numeros_en_letras(d, valores)
    # F30: el dict legado no trae cantidades ni datos registrales.
    obs += _cantidades_observadas(getattr(cat, "cantidades", ()), d, obs)
    obs += _areas_en_letras(d, valores)
    obs += _registrales_observados(getattr(cat, "registrales", ()), d)
    obs += _empresas_observadas(getattr(cat, "empresas", ()), d)
    obs += _correlativos(destino)
    obs += _copropiedad(
        destino, frozenset(norm(n) for n in cat.get("NOMBRE", ())), minutas
    )
    obs += _sumas(destino)
    obs += _remisiones(destino)

    for campo, vals in cat.items():
        if campo == "DIRECCION":
            continue
        if campo in ("NOMBRE", "RUC") and exigibles is not None:
            vals = vals & exigibles
        if campo == "NOMBRE":
            vals = vals & completos
        if campo == "DNI" and dnis_exigibles is not None:
            vals = vals & dnis_exigibles
        if campo == "MONTO" and montos_exigibles is not None:
            vals = vals & montos_exigibles
        if campo == "PARTIDA" and partidas_minuta is not None:
            vals = vals & partidas_minuta
        for falta in sorted(vals - vistos[campo]):
            obs.append(
                f"[{campo}] FALTA: «{falta}» esta en las fuentes y no aparece en el destino"
            )
    return _enie_marca_de_agua(obs, d, minutas)


def _enie_marca_de_agua(obs: list[str], d: str, minutas) -> list[str]:
    """Una Ñ que solo trae la ficha escaneada: la marca de agua la dibuja sobre
    una N («DAÑIEL»). Si la minuta y el borrador dicen lo mismo con N, es un
    aviso para verificar con el DNI, sin corrección automática (decisión
    2026-10-05). Si la minuta trae la Ñ, omitirla en el borrador sigue siendo
    un error."""
    minuta = " ".join(norm(t) for t in (minutas or {}).values())
    salida, avisados = [], set()
    for o in obs:
        m = re.match(r"\[NOMBRE\] (FALTA: )?«([^»]+)»(?: debe decir «([^»]+)»)?", o)
        ficha = m and (m[2] if m[1] else m[3])
        con_n = ficha and ficha.replace("Ñ", "N")
        nombre_con_n = ficha and rf"(?<![A-ZÑ]){re.escape(con_n)}(?![A-ZÑ])"
        if (
            not (ficha and "Ñ" in ficha)
            or not re.search(nombre_con_n, minuta)
            or not (
                (not m[1] and m[2] == con_n) or (m[1] and re.search(nombre_con_n, d))
            )
        ):
            salida.append(o)
            continue
        if con_n not in avisados:
            avisados.add(con_n)
            salida.append(
                f"[NOMBRE_MARCA_AGUA] «{con_n}» posible Ñ por marca de agua; "
                "verifique el DNI"
            )
    return salida


def parrafos(t: str) -> list[str]:
    return [p for linea in t.splitlines() if len(p := norm(linea)) > 80]


def revisar_parrafos(minutas: list[str], destino: str, umbral: int) -> list[str]:
    dp = parrafos(destino)
    obs = []
    for src in minutas:
        propios = parrafos(src)
        for i, p in enumerate(propios):
            # subcadena literal: partial_ratio daria 100 y no hay observacion;
            # saltar extractOne evita el costo en borradores largos
            if any(p in d for d in dp):
                continue
            # Basta con UN parrafo sobre el umbral para no observar, y el orden
            # no cambia esa respuesta: se prueban primero los de posicion
            # parecida, que es donde suele estar. La busqueda completa solo
            # corre para los que fallan, porque el mensaje lleva su puntuacion.
            centro = i * len(dp) / len(propios)
            cercanos = sorted(range(len(dp)), key=lambda j, c=centro: abs(j - c))
            if any(fuzz.partial_ratio(p, dp[j], score_cutoff=umbral) for j in cercanos):
                continue
            m = process.extractOne(p, dp, scorer=fuzz.partial_ratio)
            if not m or m[1] < umbral:
                # con dos decimales: a 99.7% redondeado a 0 decimales salia "100%",
                # que se lee como "coincide del todo y aun asi lo marco"
                obs.append(
                    f"[PARRAFO] falta o alterado ({m[1]:.2f}%): {p[:100]}…"
                    if m
                    else f"[PARRAFO] falta: {p[:100]}…"
                )
    return obs


# F39: el ERP ya no compara parrafo por parrafo (sellos, firmas y viñetas de la
# minuta daban ruido); solo observa el anexo que el borrador omite entero.
RE_ANEXO = re.compile(r"(?m)^[^\S\n]*ANEXO\s+(?:N[°º.]?\s*)?(?:\d+|[IVX]+)\b.*$")


RE_INSERTO = re.compile(r"\bINSERTO\s*:", re.I)
RE_MILES = re.compile(r"\d{1,3}(?:,\d{3})+\.\d{2}")  # monto desde 1,000.00


def _anexos(src: str):
    """(encabezado, fin) de cada anexo: llega hasta el siguiente o al final."""
    cortes = list(RE_ANEXO.finditer(src))
    return zip(cortes, [s.start() for s in cortes[1:]] + [len(src)])


def anexos_omitidos(minutas: list[str], destino: str, umbral: int) -> list[str]:
    """[ANEXO] por cada anexo de la minuta (hoja resumen, cronograma) ausente.

    Ausente = falta la mayoria de sus parrafos (``parrafos``) en el borrador.
    ponytail: un anexo hecho solo de filas cortas (< 80 caracteres) no se evalua.
    F58: si el borrador inserta documentos y el anexo no tiene montos que buscar
    en los recaudos, no se puede comprobar (decision del usuario, 2026-10-20).
    """
    obs = []
    inserta = RE_INSERTO.search(destino)
    for src in minutas:
        for m, fin in _anexos(src):
            cuerpo = src[m.end() : fin]
            if len(revisar_parrafos([cuerpo], destino, umbral)) * 2 > len(
                parrafos(cuerpo)
            ):
                aviso = (
                    "SIN COMPROBAR"
                    if inserta and not RE_MILES.search(cuerpo)
                    else "FALTA"
                )
                obs.append(f"[ANEXO] {aviso}: «{m[0].strip()}»")
    return obs


def sin_anexos_insertados(minutas, destino: str, recaudos) -> list[str]:
    """La minuta sin los anexos que el borrador inserta como documento.

    Con «INSERTO:» en el borrador, el anexo cuyo monto figura en los recaudos va
    como el documento escaneado (la hoja resumen de Recaudos.pdf): no se observa
    como omitido ni se exigen sus montos en el texto del borrador.
    """
    if not RE_INSERTO.search(destino):
        return list(minutas)
    en_recaudos = {c for texto in recaudos for c in RE_MILES.findall(texto)}
    salida = []
    for src in minutas:
        for m, fin in reversed(list(_anexos(src))):
            if en_recaudos & set(RE_MILES.findall(src, m.end(), fin)):
                src = src[: m.start()] + src[fin:]
        salida.append(src)
    return salida
