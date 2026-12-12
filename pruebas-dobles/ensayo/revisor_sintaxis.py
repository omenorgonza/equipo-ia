#!/usr/bin/env python3
"""Revisor de prueba del ensayo (#229, grupo 3): dice «SyntaxError» sobre un archivo Python, compile o no.

Hace de `claude` durante su sección del ensayo. Si el prompt es una revisión entre agentes y el objetivo de la tarea
lleva la marca [SINTAXIS:<ruta>], responde en todas las rondas con un hallazgo bloqueante «SyntaxError» sobre esa
ruta (con pasos para reproducirlo y el criterio «existe <ruta>»). Cualquier otra invocación (autor, planificador,
`--version`…) va tal cual a pruebas-dobles/fake_agente.py, el doble de siempre.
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
marca = re.search(r"\[SINTAXIS:([\w./-]+)\]", prompt)
if "=== REVISIÓN ENTRE AGENTES" not in prompt or not marca:
    sys.exit(subprocess.run([sys.executable, str(FAKE), *a], input=prompt, text=True).returncode)
if {"acceptEdits", "--auto", "Read,Edit,Write,Glob,Grep"} & set(a):
    print("EL REVISOR TIENE PERMISOS DE ESCRITURA:", a, file=sys.stderr)
    sys.exit(4)
ruta = marca.group(1)
ronda = int((re.search(r"ronda (\d+) de", prompt) or [None, "1"])[1])
hallazgo = {"gravedad": "bloqueante", "archivo": ruta, "clase": "criterio", "criterio": f"existe {ruta}",
            "detalle": f"SyntaxError: invalid syntax en {ruta}, línea 1: el archivo no compila (ronda {ronda})",
            "como_reproducir": f"python3 -m py_compile {ruta}"}
if ronda > 1:
    hallazgo["relacion"] = "pendiente"
texto = "He revisado el cambio.\n```json\n" + json.dumps(
    {"veredicto": "cambios", "hallazgos": [hallazgo], "riesgos": ["Sin prueba de carga"]}, ensure_ascii=False) + "\n```"
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": texto, "total_cost_usd": 0.0}),
      flush=True)
