"""Comprueba los límites de líneas de los módulos Python del repositorio."""

import argparse
import json
import os
from pathlib import Path
import subprocess


RAIZ = Path(__file__).resolve().parents[1]
REGISTRO = Path(__file__).with_suffix(".json").resolve()
LIMITE = 800


def archivos_python():
    """Incluye archivos de Git y archivos nuevos que Git no ignora."""
    salida = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard",
         "--", "*.py"],
        cwd=RAIZ,
    )
    return sorted({os.fsdecode(ruta) for ruta in salida.split(b"\0") if ruta})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--actualizar", action="store_true",
                        help="Reduce los topes de los archivos que han encogido.")
    args = parser.parse_args()
    topes = json.loads(REGISTRO.read_text(encoding="utf-8"))
    actualizados = topes.copy()
    excedidos = False
    for ruta in archivos_python():
        archivo = RAIZ / ruta
        if not archivo.is_file():
            continue
        with archivo.open("rb") as contenido:
            lineas = sum(1 for _ in contenido)
        tope = topes.get(ruta, LIMITE)
        if lineas > tope:
            print(f"{ruta}: {lineas} líneas, supera el tope de {tope} "
                  f"por {lineas - tope}. Extrae código a otro módulo.")
            excedidos = True
        elif ruta in topes and lineas < tope:
            actualizados[ruta] = lineas

    if args.actualizar and actualizados != topes:
        REGISTRO.write_text(
            json.dumps(actualizados, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        print("Topes reducidos en herramientas/tamanos.json.")

    if excedidos:
        return 1
    print("Todos los módulos Python cumplen sus topes de líneas.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
