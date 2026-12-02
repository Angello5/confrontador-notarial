"""F78 · Segundo lector de páginas dudosas (constitución, I; specs/059-segundo-lector).

Justo después del OCR, mientras el archivo sigue en disco, cada página que el OCR
marcó como dudosa se guarda como PNG temporal y queda en espera. Con el resultado
listo, solo siguen las páginas de las que sale el valor de una observación de dato
duro; las demás se borran sin leer. El worker lee las elegidas con el modelo de
visión local y guarda el texto por archivo, página y versión del modelo. Al mostrar
una corrida, las marcas se derivan comparando cada observación con esas lecturas:
no se guardan en la corrida y no cambian su huella. El modelo nunca fija un valor.
Apagado, nada cambia.
"""

import logging
from pathlib import Path
from time import perf_counter

from django.conf import settings
from django.utils import timezone

from adaptadores import segunda_lectura as lector
from nucleo import segunda_lectura as nucleo
from nucleo.verificar import SEPARADOR_PAGINA

from .bloqueos import exclusivo
from .models import Corrida, Documento, SegundaLectura

logger = logging.getLogger(__name__)

_COMPROBADO = {}


def _registrar_fallo(que: str, exc: Exception, pk=None) -> None:
    """Solo el tipo del error: sin traza, nombres ni contenido (constitución, IV)."""
    logger.error("%s id=%s tipo=%s", que, pk, type(exc).__name__)


def activa() -> bool:
    return settings.SEGUNDA_LECTURA_ACTIVA


def version() -> str:
    return lector.version(settings.SEGUNDA_LECTURA_MODELO)


def paginas_dudosas(calidad) -> list[int]:
    """Páginas que el OCR marcó para revisar, según su informe de calidad."""
    return [
        pagina["pagina"]
        for pagina in (calidad or {}).get("paginas", [])
        if pagina.get("requiere_revision")
    ]


def encolar(hash_archivo: str, ruta, calidad) -> int:
    """Deja en espera las páginas dudosas aún sin leer con este modelo; cuántas son.

    Se llama con el archivo todavía en disco, justo después del OCR. Nunca rompe
    la lectura del documento: si algo falla, esas páginas quedan sin segunda lectura.
    """
    if not activa():
        return 0
    dudosas = paginas_dudosas(calidad)[: settings.SEGUNDA_LECTURA_MAX_PAGINAS]
    if not dudosas:
        return 0
    actual = version()
    leidas = set(
        SegundaLectura.objects.filter(
            hash_archivo=hash_archivo, version=actual, pagina__in=dudosas
        ).values_list("pagina", flat=True)
    )
    faltan = [pagina for pagina in dudosas if pagina not in leidas]
    if not faltan:
        return 0
    try:
        imagenes = lector.guardar_paginas(
            Path(ruta),
            faltan,
            Path(settings.EXPEDIENTES_TEMP_DIR),
            f"segunda-{hash_archivo[:16]}",
        )
    except Exception as exc:  # noqa: BLE001 la lectura del documento no depende de esto
        _registrar_fallo("No se pudo preparar la segunda lectura", exc)
        return 0
    creadas = 0
    for pagina, imagen in imagenes.items():
        _, nueva = SegundaLectura.objects.get_or_create(
            hash_archivo=hash_archivo,
            pagina=pagina,
            version=actual,
            defaults={"imagen": str(imagen)},
        )
        if nueva:
            creadas += 1
        else:
            imagen.unlink(missing_ok=True)
    return creadas


def _por_leer(corrida: Corrida) -> set[tuple[str, int]]:
    """Páginas (archivo y número) de las que sale el valor de una observación."""
    from .services import resultado_de_corrida

    observaciones = _observaciones(resultado_de_corrida(corrida))
    return {
        (documento["hash_archivo"], pagina)
        for documento in _documentos(corrida)
        for pagina in nucleo.paginas_por_leer(observaciones, documento)
    }


def elegir(corrida: Corrida) -> int:
    """Con el resultado listo, deja por leer solo las páginas que hacen falta.

    Las demás páginas en espera de sus documentos se borran con su imagen
    (constitución, I y IV). Devuelve cuántas quedan por leer, con el tope por
    confrontación. Nunca rompe la confrontación.
    """
    if not activa() or corrida.estado != Corrida.RESULTADO:
        return 0
    hashes = {entrada["hash_archivo"] for entrada in corrida.entradas}
    elegidas = 0
    try:
        por_leer = _por_leer(corrida)
        for fila in SegundaLectura.objects.filter(
            hash_archivo__in=hashes,
            version=version(),
            estado=SegundaLectura.EN_ESPERA,
        ).order_by("pk"):
            hace_falta = (fila.hash_archivo, fila.pagina) in por_leer
            if hace_falta and elegidas < settings.SEGUNDA_LECTURA_MAX_PAGINAS:
                fila.estado = SegundaLectura.PENDIENTE
                fila.save(update_fields=["estado"])
                elegidas += 1
                continue
            if fila.imagen:
                Path(fila.imagen).unlink(missing_ok=True)
            fila.delete()
    except Exception as exc:  # noqa: BLE001 la confrontación no depende de esto
        _registrar_fallo("No se pudo elegir la segunda lectura", exc, corrida.pk)
    return elegidas


def _comprobar():
    """None si el lector está listo; si no, el motivo. Una vez por proceso."""
    clave = (str(settings.SEGUNDA_LECTURA_DIR), settings.SEGUNDA_LECTURA_MODELO)
    if clave not in _COMPROBADO:
        try:
            lector.comprobar(
                settings.SEGUNDA_LECTURA_DIR, settings.SEGUNDA_LECTURA_MODELO
            )
            _COMPROBADO[clave] = None
        except lector.LectorNoDisponible as exc:
            _COMPROBADO[clave] = str(exc)
    return _COMPROBADO[clave]


def _leer_con_modelo(imagen: Path) -> str:
    motivo = _comprobar()
    if motivo:
        raise lector.LectorNoDisponible(motivo)
    return lector.leer_imagen(
        imagen,
        settings.SEGUNDA_LECTURA_DIR,
        settings.SEGUNDA_LECTURA_MODELO,
        settings.SEGUNDA_LECTURA_HILOS,
        settings.SEGUNDA_LECTURA_TIEMPO,
    )


def _leer_una(pendiente: SegundaLectura, leer) -> None:
    imagen = Path(pendiente.imagen) if pendiente.imagen else None
    inicio = perf_counter()
    texto, estado = "", SegundaLectura.ERROR
    try:
        if imagen is None or not imagen.is_file():
            raise lector.LectorNoDisponible("La imagen de la página ya no está")
        texto, estado = leer(imagen), SegundaLectura.LISTA
    except lector.LectorNoDisponible as exc:
        _registrar_fallo("Segunda lectura sin resultado", exc, pendiente.pk)
    finally:
        if imagen is not None:
            imagen.unlink(missing_ok=True)
    SegundaLectura.objects.filter(pk=pendiente.pk).update(
        estado=estado,
        texto=texto,
        segundos=round(perf_counter() - inicio, 3),
        imagen="",
        leido_el=timezone.now(),
    )


def leer_pendientes(limite=1, leer=None) -> int:
    """Worker: lee hasta `limite` páginas encoladas, la más antigua primero."""
    if not activa():
        return 0
    leer = leer or _leer_con_modelo
    hechas = 0
    pendientes = SegundaLectura.objects.filter(estado=SegundaLectura.PENDIENTE)
    for pendiente in pendientes.order_by("pk")[:limite]:
        with exclusivo("segunda_lectura", pendiente.pk) as adquirido:
            if not adquirido:
                continue
            pendiente.refresh_from_db()
            if pendiente.estado != SegundaLectura.PENDIENTE:
                continue
            _leer_una(pendiente, leer)
            hechas += 1
    return hechas


def _lecturas(hash_archivo: str, dudosas: set[int], actual: str) -> dict:
    """Texto leído de cada página dudosa; None si falló; ausente si sigue en curso.

    Una página dudosa sin fila no se va a leer (lector apagado al leerla, tope de
    páginas o no hacía falta): cuenta como no concluyente, no como en curso.
    """
    filas = {
        fila.pagina: fila
        for fila in SegundaLectura.objects.filter(
            hash_archivo=hash_archivo, version=actual, pagina__in=dudosas
        )
    }
    lecturas = {}
    for pagina in dudosas:
        fila = filas.get(pagina)
        if fila is None or fila.estado == SegundaLectura.ERROR:
            lecturas[pagina] = None
        elif fila.estado == SegundaLectura.LISTA:
            lecturas[pagina] = fila.texto
    return lecturas


def _documentos(corrida: Corrida) -> list[dict]:
    """Fuentes de la corrida con páginas dudosas, sus textos OCR y sus lecturas."""
    from .services import CorridaNoReconstruible, _documento_reconstruido

    actual = version()
    documentos = []
    for entrada in corrida.entradas:
        if entrada.get("rol") == Documento.BORRADOR:
            continue
        try:
            texto = _documento_reconstruido(corrida, entrada).texto_extraido
        except CorridaNoReconstruible:
            continue
        dudosas = set(paginas_dudosas(texto.calidad if texto else None))
        if not dudosas:
            continue
        documentos.append(
            {
                "nombre": Path(entrada["nombre"]).name,
                "hash_archivo": entrada["hash_archivo"],
                "paginas": texto.texto.split(SEPARADOR_PAGINA),
                "dudosas": dudosas,
                "lecturas": _lecturas(entrada["hash_archivo"], dudosas, actual),
            }
        )
    return documentos


def _valor_de(fila: dict) -> str:
    """El valor de referencia de la fila, sin el «RENIEC: » de las de persona."""
    valor = fila.get("esperado") or ""
    if fila.get("campo") == "ESTADO_CIVIL_DISCREPANTE" and ": " in valor:
        return valor.split(": ", 1)[1]
    return valor


def _observaciones(resultado: dict) -> list[tuple[str, str]]:
    return [
        (fila.get("campo", ""), _valor_de(fila)) for fila in resultado.get("regla", [])
    ]


def anotar(corrida: Corrida, resultado: dict) -> dict:
    """El resultado con las marcas del segundo lector; sin él, el mismo resultado.

    «Verificar lectura» saca su corrección de las automáticas: queda en
    ``correcciones_por_verificar`` y nunca se aplica al Word.
    """
    if not activa() or corrida.estado != Corrida.RESULTADO:
        return resultado
    documentos = _documentos(corrida)
    if not documentos:
        return resultado
    filas = resultado.get("regla", [])
    marcas = nucleo.marcar(_observaciones(resultado), documentos)
    por_verificar = {
        (fila.get("campo"), marca["ocr"])
        for fila, marca in zip(filas, marcas, strict=True)
        if marca and marca["estado"] == nucleo.VERIFICAR
    }
    correcciones, retenidas = [], []
    for correccion in resultado.get("correcciones", []):
        clave = (correccion.get("campo"), nucleo.clave(correccion.get("correcto", "")))
        (retenidas if clave in por_verificar else correcciones).append(correccion)
    cuentas = {
        estado: sum(1 for marca in marcas if marca and marca["estado"] == estado)
        for estado in (
            nucleo.VERIFICAR,
            nucleo.CONFIRMADA,
            nucleo.EN_CURSO,
            nucleo.NO_CONCLUYENTE,
        )
    }
    return {
        **resultado,
        "regla": [
            {**fila, "segunda_lectura": marca} if marca else fila
            for fila, marca in zip(filas, marcas, strict=True)
        ],
        "correcciones": correcciones,
        "correcciones_por_verificar": retenidas,
        "segunda_lectura": {
            "en_curso": cuentas[nucleo.EN_CURSO] > 0,
            "verificar": cuentas[nucleo.VERIFICAR],
            "confirmadas": cuentas[nucleo.CONFIRMADA],
        },
    }


def ids_por_verificar(corrida: Corrida, resultado: dict) -> set[str]:
    """Ids de corrección que el segundo lector pide verificar: no se aplican."""
    return {
        correccion["id"]
        for correccion in anotar(corrida, resultado).get(
            "correcciones_por_verificar", []
        )
    }


def estado_para_sondeo(corrida: Corrida) -> str:
    """«PENDIENTE» mientras falte elegir o leer alguna página de la corrida."""
    if not activa() or corrida.estado != Corrida.RESULTADO:
        return "INACTIVA"
    hashes = [
        entrada["hash_archivo"]
        for entrada in corrida.entradas
        if entrada.get("rol") != Documento.BORRADOR
    ]
    pendiente = SegundaLectura.objects.filter(
        hash_archivo__in=hashes,
        version=version(),
        estado__in=(SegundaLectura.EN_ESPERA, SegundaLectura.PENDIENTE),
    ).exists()
    return "PENDIENTE" if pendiente else "LISTO"


def suprimir(hashes) -> int:
    """Derecho de supresión: borra las lecturas y sus imágenes de estos archivos."""
    filas = SegundaLectura.objects.filter(hash_archivo__in=set(hashes))
    for imagen in filas.exclude(imagen="").values_list("imagen", flat=True):
        Path(imagen).unlink(missing_ok=True)
    borradas, _ = filas.delete()
    return borradas
