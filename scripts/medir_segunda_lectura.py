"""F78: mide el segundo lector sobre páginas reales con su valor verdadero.

Medición privada: corre solo en el equipo de la notaría o en la demo, nunca en
CI. Lee un archivo JSON fuera del repositorio con una entrada por campo:

    [{"archivo": "C:/casos/k1/dni.jpeg", "pagina": 1,
      "valor_ocr": "lo que leyó el OCR", "valor_real": "lo que dice el documento"}]

Imprime solo cifras agregadas: ningún nombre, valor ni ruta.

Uso: python scripts/medir_segunda_lectura.py <campos.json> [--modelo glm-ocr]
     [--repetir] [--hilos 6] [--carpeta <modelos>]
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
from collections import Counter
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adaptadores import segunda_lectura as lector  # noqa: E402
from nucleo.segunda_lectura import (  # noqa: E402
    CONFIRMADA,
    DISCREPANTE,
    clave,
    comparar,
)


def clasificar(valor_ocr: str, valor_real: str, resultado: str) -> str:
    """Qué significó la marca, sabiendo si el OCR acertó."""
    ocr_acerto = clave(valor_ocr) == clave(valor_real)
    if ocr_acerto:
        return {CONFIRMADA: "acierto", DISCREPANTE: "falsa_alarma"}.get(
            resultado, "sin_conclusion"
        )
    return {DISCREPANTE: "deteccion", CONFIRMADA: "error_no_detectado"}.get(
        resultado, "sin_conclusion"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("campos", type=Path)
    parser.add_argument("--modelo", default="paddleocr-vl")
    parser.add_argument("--hilos", type=int, default=4)
    parser.add_argument("--tiempo", type=int, default=600)
    parser.add_argument("--repetir", action="store_true")
    parser.add_argument(
        "--carpeta",
        type=Path,
        default=Path.home() / "notaria-modelos" / "segunda-lectura",
    )
    args = parser.parse_args()
    lector.comprobar(args.carpeta, args.modelo)
    campos = json.loads(args.campos.read_text(encoding="utf-8"))
    cuentas, segundos, repetibles, lecturas = Counter(), [], [], {}
    with tempfile.TemporaryDirectory() as temporal:
        for indice, campo in enumerate(campos):
            llave = (campo["archivo"], campo["pagina"])
            if llave not in lecturas:
                imagenes = lector.guardar_paginas(
                    Path(campo["archivo"]),
                    [campo["pagina"]],
                    Path(temporal),
                    str(indice),
                )
                imagen = imagenes.get(campo["pagina"])
                if imagen is None:
                    cuentas["pagina_inexistente"] += 1
                    continue
                inicio = perf_counter()
                texto = lector.leer_imagen(
                    imagen, args.carpeta, args.modelo, args.hilos, args.tiempo
                )
                segundos.append(perf_counter() - inicio)
                if args.repetir:
                    otra = lector.leer_imagen(
                        imagen, args.carpeta, args.modelo, args.hilos, args.tiempo
                    )
                    repetibles.append(otra == texto)
                imagen.unlink(missing_ok=True)
                lecturas[llave] = texto
            resultado = comparar(campo["valor_ocr"], lecturas[llave])["resultado"]
            cuentas[clasificar(campo["valor_ocr"], campo["valor_real"], resultado)] += 1
    total = sum(cuentas.values())
    print(
        f"modelo={lector.version(args.modelo)} campos={total} paginas={len(segundos)}"
    )
    for clase in (
        "acierto",
        "deteccion",
        "falsa_alarma",
        "error_no_detectado",
        "sin_conclusion",
        "pagina_inexistente",
    ):
        print(f"{clase}={cuentas[clase]}")
    if segundos:
        print(
            f"segundos_por_pagina_mediana={statistics.median(segundos):.1f} "
            f"maximo={max(segundos):.1f}"
        )
    if repetibles:
        print(f"lecturas_identicas={sum(repetibles)}/{len(repetibles)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
