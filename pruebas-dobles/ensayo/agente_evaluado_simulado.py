"""Resuelve localmente los casos del banco para el ensayo de evaluar."""

import os
import sys
from pathlib import Path


SOLUCIONES = {
    "ci.py": '''import re


def fallos_ci(checks, consultar_run):
    fallos = []
    for check in checks:
        if check.get("conclusion") != "failure":
            continue
        run = {}
        coincidencia = re.search(r"/actions/runs/(\\d+)(?:/|$)", check.get("detailsUrl") or "")
        if coincidencia:
            try:
                run = consultar_run(coincidencia[1]) or {}
            except Exception:
                pass
        if not (run.get("status") == "completed" and run.get("conclusion") == "cancelled"):
            fallos.append(check)
    return fallos
''',
    "orden.py": '''def ordenar(tarjetas):
    pendientes = {tarjeta["id"]: tarjeta["depende_de"] for tarjeta in tarjetas}
    orden = []
    while pendientes:
        disponible = next((id_ for id_, deps in pendientes.items() if not pendientes.keys() & deps), None)
        if disponible is None:
            raise ValueError("Dependencias cíclicas")
        orden.append(disponible)
        del pendientes[disponible]
    return orden
''',
}


def main():
    enunciado = Path(sys.argv[sys.argv.index("--file") + 1])
    if not enunciado.read_text(encoding="utf-8").startswith("# "):
        sys.exit("Enunciado inválido")

    candidatos = [Path(nombre) for nombre in (*SOLUCIONES, "calificacion.py") if Path(nombre).is_file()]
    if len(candidatos) != 1:
        sys.exit(f"Caso desconocido: {candidatos}")
    archivo = candidatos[0]
    if archivo.name == "orden.py" and os.environ.get("ENSAYO_EVALUAR_FALLO") == "1":
        sys.exit("Fallo intencionado del agente simulado")
    if archivo.name == "calificacion.py":
        fuente = Path(__file__).resolve().parents[2] / "iateam" / "evaluacion.py"
        archivo.write_bytes(fuente.read_bytes())
    else:
        archivo.write_text(SOLUCIONES[archivo.name], encoding="utf-8")


if __name__ == "__main__":
    main()
