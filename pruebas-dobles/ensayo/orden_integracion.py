"""Verifica la CLI y el HTML con tres tarjetas de Review y GitHub simulado."""
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path.cwd()))
import panel as P

REPO = "oscar/demo"
T, C = P.T, P.C
cfg = {"repo": REPO, "tablero": {"owner": "oscar", "numero": 1}, "gh_bin": ["gh-simulado"]}
items = [
    dict(repo=REPO, numero=n, estado=T.REVIEW, abierta=True, titulo=f"Tarea {n}", url=f"https://x/{n}",
         prioridad=prioridad, creada=f"2026-01-0{n}", etiquetas=[], bloqueo="", cuerpo=cuerpo)
    for n, prioridad, cuerpo in ((1, "P0", "### Dependencias\n#2"), (2, "P1", ""), (3, "P2", ""))
]
prs = {n: dict(pr=n + 100, ci="verde", conflicto=False, borrador=False, archivos=[]) for n in (1, 2, 3)}
linea = "Orden de integración: 1º #2 → 2º #1 (depende de #2 (PR #102)) → 3º #3"

with (
    patch.object(T.Tablero, "items", return_value=items),
    patch.object(T.Tablero, "info", return_value={"fields": {"nodes": []}, "views": {"nodes": []}}),
    patch.object(T, "prs_abiertas", return_value=prs),
    patch.object(C.GH, "bloqueada_por", return_value=[]),
    patch.object(C, "cargar_config", return_value=cfg),
    patch.object(P.E, "cfg_proyecto", return_value=cfg),
    patch.object(P.E, "gh_bin", return_value=cfg["gh_bin"]),
    patch.object(P.E, "coordinador_activo", return_value=None),
    patch.object(P, "datos_repo", return_value=dict(repo=REPO, url="https://x", rama="main",
                                                   alertas=None, ci=None, secreto=True)),
):
    salida = io.StringIO()
    with patch.object(sys, "argv", ["coordinador.py", "orden-integracion"]), redirect_stdout(salida):
        C.main()
    proyecto = P.estado_proyecto("demo", forzar=True)

assert [a["numero"] for a in proyecto["siguiente"]["acciones"]] == [2, 1, 3]
assert salida.getvalue().strip() == proyecto["orden_integracion"] == linea
assert [(t["numero"], t["orden_integracion"]) for t in proyecto["tarjetas"][T.REVIEW]] == [(2, 1), (1, 2), (3, 3)]

html = Path("panel.html").read_text(encoding="utf-8")
script = html.split("<script>", 1)[1].split("\ncargar(false);", 1)[0]
dom = """
const elementos = {};
global.document = {getElementById: id => elementos[id] ??= {}, querySelectorAll: () => []};
global.window = {addEventListener: () => {}};
"""
verificacion = r"""
pintar();
const assert = require("node:assert/strict");
const html = elementos.proyectos.innerHTML;
assert.ok(html.includes(datos.proyectos[0].orden_integracion));
assert.deepEqual([...html.matchAll(/title="Orden de integración">(\dº)<\/span>/g)].map(m => m[1]), ["1º", "2º", "3º"]);
"""
datos = json.dumps({"proyectos": [proyecto], "generado": "2026-01-01T00:00:00"})
subprocess.run(["node"], input=f"{dom}\n{script}\ndatos = {datos};\n{verificacion}", text=True, check=True)
