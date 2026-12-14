#!/usr/bin/env python3
"""Claude simulado del ensayo (#242, grupo 9): hace de desatascador y, con marcas en el objetivo, provoca los fallos.

- Autor con [INFLA:<ruta>]: tras el trabajo de fake_agente añade 30 líneas «# relleno» a <ruta> (CI roja de tamaño).
- Revisor con [SINTAXIS_FALSO:<ruta>]: «SyntaxError» bloqueante sobre «<ruta> (línea 1)», que la comprobación
  automática no reconoce como ruta (así no lo rebaja).
- Desatascador («=== DESATASCADOR»): [DESATASCA:compactar=<ruta>:<tope>] quita el relleno y, si cabe en el tope,
  pone la CI simulada en verde; [SINTAXIS_FALSO:<ruta>] compila <ruta> y lo demuestra; si no, «no_puedo».
Cada sesión del desatascador se anota en $DESATASCADOR_LOG. Lo demás va tal cual a pruebas-dobles/fake_agente.py.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

FAKE = Path(__file__).resolve().parents[1] / "fake_agente.py"
a = sys.argv[1:]
if "--file" in a or "--version" in a or a[:1] in (["models"], ["run"]):
    os.execv(sys.executable, [sys.executable, str(FAKE), *a])
prompt = sys.stdin.read()


def responder(texto: str) -> None:
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": texto,
                      "total_cost_usd": 0.0}, ensure_ascii=False), flush=True)


falso = re.search(r"\[SINTAXIS_FALSO:([\w./-]+)\]", prompt)
if "=== DESATASCADOR" not in prompt:
    if "=== REVISIÓN ENTRE AGENTES" in prompt and falso:
        # cita el criterio 1 de la tarea: desde la ronda 3 lo que no cita un criterio se rebaja y no se agotarían
        h = {"gravedad": "bloqueante", "archivo": f"{falso.group(1)} (línea 1)", "clase": "criterio",
             "criterio": "1", "como_reproducir": f"python3 -m py_compile {falso.group(1)}",
             "detalle": f"SyntaxError: invalid syntax en {falso.group(1)}, línea 1"}
        if "ronda 1 de" not in prompt:
            h["relacion"] = "pendiente"
        responder("He revisado el cambio.\n```json\n" + json.dumps(
            {"veredicto": "cambios", "hallazgos": [h], "riesgos": []}, ensure_ascii=False) + "\n```")
        sys.exit(0)
    rc = subprocess.run([sys.executable, str(FAKE), *a], input=prompt, text=True).returncode
    infla = re.search(r"\[INFLA:([\w./-]+)\]", prompt)
    if infla and "=== REVISIÓN ENTRE AGENTES" not in prompt and Path(infla.group(1)).is_file():
        with open(infla.group(1), "a", encoding="utf-8") as f:
            f.write("# relleno\n" * 30)
    sys.exit(rc)

n = (re.search(r"issue #(\d+)", prompt) or [None, "0"])[1]
with open(os.environ.get("DESATASCADOR_LOG", os.devnull), "a", encoding="utf-8") as f:
    f.write(json.dumps({"issue": int(n), "args": a}) + "\n")
compactar = re.search(r"\[DESATASCA:compactar=([\w./-]+):(\d+)\]", prompt)
if compactar and Path(compactar.group(1)).is_file():
    ruta = Path(compactar.group(1))
    lineas = [x for x in ruta.read_text(encoding="utf-8").splitlines(True) if x != "# relleno\n"]
    ruta.write_text("".join(lineas), encoding="utf-8")
    if len(lineas) <= int(compactar.group(2)):
        st = os.environ["FAKE_GH_STATE"]
        s = json.load(open(st))
        s["ci"]["oscar/demo-app"] = "success"
        json.dump(s, open(st, "w"))
    responder(f"RESULTADO: arreglado\nEXPLICACIÓN: {ruta} compactado a {len(lineas)} líneas")
elif falso and Path(falso.group(1)).is_file():
    try:
        compile(Path(falso.group(1)).read_bytes(), falso.group(1), "exec")
        responder(f"PRUEBA: python3 -m py_compile {falso.group(1)}\nRESULTADO: demostrado\n"
                  f"EXPLICACIÓN: {falso.group(1)} compila sin errores")
    except SyntaxError as e:
        responder(f"RESULTADO: no_puedo\nEXPLICACIÓN: {e}")
else:
    responder("RESULTADO: no_puedo\nEXPLICACIÓN: no sé qué falla aquí")
