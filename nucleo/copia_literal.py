"""F80: la copia literal de SUNARP de un inmueble contra el borrador.

Lee del certificado lo que el registro inscribe (partida, titulares, cuota
ideal, áreas y cargas) y avisa cuando el borrador dice otra cosa. Núcleo puro:
recibe texto ya extraído y devuelve observaciones con el formato de las reglas.
"""

import re
from collections import namedtuple

from rapidfuzz.distance import Levenshtein

from nucleo.verificar import RE_PARTIDA, norm

_ES_COPIA = re.compile(r"CERTIFICADO LITERAL")
# Solo inmuebles: el de Personas Naturales (separación de patrimonios, poderes)
# tiene otros titulares y no describe un bien.
_DE_INMUEBLE = re.compile(r"PROPIEDAD INMUEBLE|\bPREDIOS?\b|UNIDAD INMOBILIARIA")
_DE_PERSONAS = re.compile(r"REGISTRO DE PERSONAS (?:NATURALES|JURIDICAS)")
_PARTIDA_SUELTA = re.compile(r"^(P\d{7,})$")
_PARTIDA_ROTULO = re.compile(
    r"(?:PARTIDA REGISTRAL|N\W{0,2}\s*PARTIDA)\s*N?\W{0,2}\s*:?\s*(P?\d{6,})"
)
_UBICACION = re.compile(
    r"^(?!ZONA REGISTRAL|SUPERINTENDENCIA|DOCUMENTO CON VALOR)(.{8,120}?)\s+CODIGO DE VERIFICACION"
    r"|^UBICACION\s*:\s*(.{8,120})"
)
# Resumen: «APELLIDOS NOMBRES Est. Civil SOLTERO(A) D.N.I. 90000011»
_TITULAR_RESUMEN = re.compile(
    r"^([A-ZÑ ,]{5,80}?)\s+EST\.?\s*CIVIL\b.*?D\.?\s*N\.?\s*I\.?\s*N?\W{0,2}\s*(\d{8})"
)
# Asientos: «NOMBRE, soltera, identificada con D.N.I. N°…, adquiere el dominio»
_ADQUIERE = re.compile(
    r"^([A-ZÑ][A-ZÑ ]{4,80}?),[^.]{0,60}?D\.?\s*N\.?\s*I\.?\s*(?:N\W{0,2})?\s*(\d{8}),?\s+ADQUIERE",
    re.M,
)
_CUOTA = re.compile(r"PORCENTAJE DE CUOTA IDEAL\s*:\s*(\d{1,3}(?:[.,]\d+)?)\s*%")
_AREA = re.compile(
    r"\bAREA\s*:\s*(?:OCUPADA\s*:\s*)?(\d+(?:\.\d+)?)\s*M2|TECHADA\s*:?\s*(\d+(?:\.\d+)?)\s*M2"
)
_CARGAS = re.compile(r"SITUACION\s*:\s*((?:NO\s+)?CARG/GRAV)")


# titulares: ((nombre, DNI), …); áreas en m² con dos decimales.
Inmueble = namedtuple(
    "Inmueble", "fuente partida ubicacion titulares cuota areas cargas"
)


def _area(valor: str) -> str:
    return f"{float(valor):.2f}"


def leer(fuente: str, texto: str) -> Inmueble | None:
    """La copia literal de un inmueble, o None si el texto no es una."""
    lineas = [norm(linea) for linea in texto.splitlines()]
    todo = " ".join(lineas)
    if not _ES_COPIA.search(todo) or not _DE_INMUEBLE.search(todo):
        return None
    if _DE_PERSONAS.search(" ".join(lineas[:6])):
        return None
    partida = next(
        (
            m[1]
            for linea in lineas
            if (m := _PARTIDA_SUELTA.match(linea) or _PARTIDA_ROTULO.search(linea))
        ),
        None,
    )
    ubicacion = next(
        (m[1] or m[2] for linea in lineas if (m := _UBICACION.match(linea))), None
    )
    titulares = [
        (m[1].strip(" ,"), m[2])
        for linea in lineas
        if (m := _TITULAR_RESUMEN.match(linea))
    ]
    if not titulares:
        # El último que adquiere el dominio es el titular actual.
        adquieren = [
            (m[1].strip(), m[2]) for m in _ADQUIERE.finditer("\n".join(lineas))
        ]
        titulares = adquieren[-1:]
    cuotas = _CUOTA.findall(todo)
    areas = tuple(dict.fromkeys(_area(a or b) for a, b in _AREA.findall(todo)))
    cargas = next(
        (m[1].strip() for linea in lineas if (m := _CARGAS.search(linea))), None
    )
    return Inmueble(
        fuente,
        partida,
        ubicacion,
        tuple(dict.fromkeys(titulares)),
        cuotas[-1].replace(",", ".") if cuotas else None,
        areas,
        cargas,
    )


_ACCIONES = re.compile(r"ACCIONES\s+Y\s+DERECHOS")
_AREA_BORRADOR = re.compile(
    r"\bAREA\b[^.;]{0,60}?(\d+(?:[.,]\d+)?)\s*(?:M2|MTS?\.?\s*2|METROS CUADRADOS)"
)


def _aviso(hallado: str, esperado: str, detalle: str) -> str:
    return f"[COPIA_LITERAL] «{hallado}» debe decir «{esperado}»   ({detalle})"


def _partida(inmueble, d: str) -> list[str]:
    partidas = set(RE_PARTIDA.findall(d))
    if not inmueble.partida or inmueble.partida in partidas:
        return []
    # Las otras partidas del borrador pueden ser de un poder o de un régimen
    # patrimonial: solo una casi igual es la del inmueble mal escrita.
    cercana = min(
        sorted(partidas),
        key=lambda p: Levenshtein.distance(p, inmueble.partida),
        default=None,
    )
    if cercana and Levenshtein.distance(cercana, inmueble.partida) <= 2:
        hallado = cercana
    else:
        hallado = "Sin la partida de la copia literal"
    return [
        _aviso(hallado, inmueble.partida, f"partida inscrita según {inmueble.fuente}")
    ]


def _titulares(inmueble, d: str) -> list[str]:
    return [
        _aviso(
            "Sin el titular registral",
            f"{nombre} (DNI {dni})",
            f"titular actual según {inmueble.fuente}",
        )
        for nombre, dni in inmueble.titulares
        if not re.search(rf"(?<!\d){dni}(?!\d)", d)
    ]


def _cuota(inmueble, d: str) -> list[str]:
    if not inmueble.cuota or float(inmueble.cuota) < 100 or not _ACCIONES.search(d):
        return []
    return [
        _aviso(
            "ACCIONES Y DERECHOS",
            "LA TOTALIDAD DEL INMUEBLE",
            f"{inmueble.fuente} inscribe el 100 % de cuota ideal",
        )
    ]


def _areas(inmueble, d: str) -> list[str]:
    del_borrador = list(
        dict.fromkeys(_area(m[1].replace(",", ".")) for m in _AREA_BORRADOR.finditer(d))
    )
    # Un área que coincide basta: las demás pueden ser del terreno o de áreas comunes.
    if (
        not inmueble.areas
        or not del_borrador
        or set(del_borrador) & set(inmueble.areas)
    ):
        return []
    return [
        _aviso(
            f"{del_borrador[0]} M2",
            " o ".join(f"{a} M2" for a in inmueble.areas),
            f"área inscrita según {inmueble.fuente}",
        )
    ]


def revisar(inmuebles, borrador: str) -> list[str]:
    """Partida, titular, cuota ideal y área de cada copia literal en el borrador."""
    d = norm(borrador)
    return [
        aviso
        for inmueble in inmuebles
        for regla in (_partida, _titulares, _cuota, _areas)
        for aviso in regla(inmueble, d)
    ]
