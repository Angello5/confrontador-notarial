"""F78 · Segundo lector: ¿la segunda lectura de una página dudosa confirma el valor?

Funciones puras. El segundo lector nunca fija un valor (constitución, I): su
lectura solo sirve para confirmar el valor que leyó el OCR, pedir que se
verifique o no concluir. Lo que se muestra como leído por el modelo sale siempre
de su propia lectura, palabra por palabra.
"""

import re

from rapidfuzz.distance import Levenshtein

from nucleo.verificar import norm

# Palabras sin la puntuación pegada («ZAFIRO,» es «ZAFIRO»), igual a ambos lados.
_PALABRA = re.compile(r"[A-ZÑ0-9]+")

CONFIRMADA = "CONFIRMADA"
DISCREPANTE = "DISCREPANTE"
NO_CONCLUYENTE = "NO_CONCLUYENTE"
VERIFICAR = "VERIFICAR"
EN_CURSO = "EN_CURSO"

# Datos duros: nombres, documentos, estado civil, montos y datos registrales.
DATOS_DUROS = frozenset(
    {
        "NOMBRE",
        "DNI",
        "RUC",
        "RAZON_SOCIAL",
        "PROPIETARIO",
        "MONTO",
        "PARTIDA",
        "DATO_REGISTRAL",
        "PLACA",
        "ESTADO_CIVIL_DISCREPANTE",
    }
)


def _tolerancia(palabra: str) -> int:
    """Letras que pueden cambiar en una palabra parecida: ninguna en las cortas."""
    if len(palabra) <= 3:
        return 0
    return 1 if len(palabra) < 10 else 2


def _palabras(texto: str | None) -> list[str]:
    return _PALABRA.findall(norm(texto or ""))


def _candidatas(palabras: list[str]) -> list[str]:
    """Palabras de la lectura y pares contiguos unidos (una palabra partida en dos)."""
    return palabras + [a + b for a, b in zip(palabras, palabras[1:], strict=False)]


def comparar(valor: str, lectura: str | None) -> dict:
    """Confirmada si cada palabra del valor está en la lectura; discrepante si
    alguna solo tiene una parecida (y ninguna falta); si no, no concluyente."""
    palabras = _palabras(valor)
    candidatas = _candidatas(_palabras(lectura))
    if not palabras or not candidatas:
        return {"resultado": NO_CONCLUYENTE, "leido": None}
    presentes = set(candidatas)
    leidas, distinta = [], False
    for palabra in palabras:
        if palabra in presentes:
            leidas.append(palabra)
            continue
        tolerancia = _tolerancia(palabra)
        parecidas = sorted(
            (Levenshtein.distance(palabra, candidata), indice, candidata)
            for indice, candidata in enumerate(candidatas)
            if abs(len(candidata) - len(palabra)) <= tolerancia
        )
        if not tolerancia or not parecidas or parecidas[0][0] > tolerancia:
            return {"resultado": NO_CONCLUYENTE, "leido": None}
        leidas.append(parecidas[0][2])
        distinta = True
    return {
        "resultado": DISCREPANTE if distinta else CONFIRMADA,
        "leido": " ".join(leidas),
    }


def paginas_del_valor(valor: str, paginas: list[str]) -> list[int]:
    """Páginas (desde 1) cuyo texto contiene todas las palabras del valor."""
    buscadas = set(_palabras(valor))
    if not buscadas:
        return []
    return [
        numero
        for numero, texto in enumerate(paginas, 1)
        if buscadas <= set(_palabras(texto))
    ]


def clave(valor: str) -> str:
    """El valor como lo compara el segundo lector: palabras normalizadas."""
    return " ".join(_palabras(valor))


def _marca(estado, documento, pagina, valor, leido):
    return {
        "estado": estado,
        "documento": documento,
        "pagina": pagina,
        "ocr": clave(valor),
        "segundo_lector": leido,
    }


def _marca_de(campo: str, valor: str, documentos: list[dict]) -> dict | None:
    """Marca de una observación: solo si su valor se leyó en una página dudosa."""
    if campo not in DATOS_DUROS or not _palabras(valor):
        return None
    marcas = []
    for documento in documentos:
        for pagina in paginas_del_valor(valor, documento["paginas"]):
            if pagina not in documento["dudosas"]:
                continue
            if pagina not in documento["lecturas"]:
                marcas.append(
                    _marca(EN_CURSO, documento["nombre"], pagina, valor, None)
                )
                continue
            comparacion = comparar(valor, documento["lecturas"][pagina])
            estado = {DISCREPANTE: VERIFICAR}.get(
                comparacion["resultado"], comparacion["resultado"]
            )
            marcas.append(
                _marca(estado, documento["nombre"], pagina, valor, comparacion["leido"])
            )
    if not marcas:
        return None
    # La que pide verificar manda; después, la que sigue en curso; confirmada solo si todas.
    for estado in (VERIFICAR, EN_CURSO, NO_CONCLUYENTE):
        for marca in marcas:
            if marca["estado"] == estado:
                return marca
    return marcas[0]


def marcar(observaciones: list[tuple[str, str]], documentos: list[dict]) -> list:
    """Una marca (o None) por observación ``(campo, valor esperado)``.

    ``documentos``: ``nombre``, ``paginas`` (texto OCR por página), ``dudosas``
    (números de página) y ``lecturas`` (página → texto, o None si falló; una
    página ausente sigue en curso).
    """
    return [_marca_de(campo, valor, documentos) for campo, valor in observaciones]
