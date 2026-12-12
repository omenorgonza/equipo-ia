# Grupo 7 del ensayo: tareas grandes divididas en subtareas (sección 4 decies bis) y agente asignado desde el
# tablero y el panel (sección 5f, panel en el puerto 8793).

echo "== 4 decies bis. Tareas grandes (#68, #193): madre en Planning y subtareas encadenadas"
python3 - <<'PY' && ok "planificar: solo tareas grandes, sin-dividir y activa=false van directas; plan validado" || mal "planificar (reglas)"
import coordinador as C
T = C.T
cfg = {"planificacion": C.normalizar_planificacion(None)}
seis = [f"src/m{i}.py" for i in range(6)]
grande = {"archivos": seis + ["README.md", "docs/*.md"], "etiquetas": ["agent:local"]}
assert C.toca_planificar(cfg, grande, "tablero")
assert not C.toca_planificar(cfg, {**grande, "archivos": seis[:5] + ["README.md", "docs/a.md"]}, "tablero"), "5 de código: directa"
assert not C.toca_planificar(cfg, {**grande, "etiquetas": ["agent:local", "sin-dividir"]}, "tablero"), "sin-dividir"
assert not C.toca_planificar({"planificacion": C.normalizar_planificacion({"activa": False})}, grande, "tablero")
assert not C.toca_planificar({"planificacion": C.normalizar_planificacion({"activa": "false"})}, grande, "tablero")
assert not C.toca_planificar(cfg, grande, "etiquetas"), "sin tablero no hay Planning: comportamiento anterior"
assert not C.toca_planificar(cfg, {**grande, "madre": 3}, "tablero") and not C.toca_planificar(cfg, {**grande, "subtareas": [4]}, "tablero")
p = C.normalizar_planificacion({"max_archivos": "x", "max_subtareas": 40})
assert p["max_archivos"] == 5 and p["max_subtareas"] == 12, p
assert cfg["planificacion"]["autorizar_hijas"] is True
assert C.normalizar_planificacion({"autorizar_hijas": False})["autorizar_hijas"] is False
assert C.normalizar_planificacion({"autorizar_hijas": ["raro"]})["autorizar_hijas"] is True
# validar_plan: JSON roto, archivos fuera de los permitidos, una sola subtarea → no vale; agente inactivo → el de la madre
datos = {"archivos": ["src/*.py", "docs/*.md"]}
sub = lambda t, a, ag="local": {"titulo": t, "objetivo": "o", "archivos": a, "criterios": ["c"], "agente": ag}
J = lambda *s: '```json\n' + __import__("json").dumps({"subtareas": list(s)}) + '\n```'
assert C.validar_plan("nada", datos, ["local"], 6, "local")[0] is None
assert C.validar_plan(J(sub("a", ["src/a.py"])), datos, ["local"], 6, "local")[0] is None
assert C.validar_plan(J(sub("a", ["src/a.py"]), sub("b", ["../x.py"])), datos, ["local"], 6, "local")[0] is None
assert C.validar_plan(J(sub("a", ["src/a.py"]), sub("b", ["lib/x.py"])), datos, ["local"], 6, "local")[0] is None
plan, _ = C.validar_plan(J(sub("a", ["src/a.py"]), sub("b", ["docs/b.md"], "fantasma")), datos, ["local"], 6, "local")
assert plan and plan[1]["agente"] == "local", plan
# hijas encadenadas y sección de la madre que lee el tablero
cuerpo = C.cuerpo_subtarea(7, "Grande", {"prueba": "ci"}, "main", 2, 2, plan[1], 8)
d = T.datos_cuerpo(cuerpo)
assert d["dependencias"] == [8] and d["madre"] == 7 and d["agente"] == "local" and d["archivos"] == ["docs/b.md"], d
assert T.datos_cuerpo(C.con_seccion_subtareas("### Objetivo\n\nx (#5 no cuenta)\n", [(8, "a"), (9, "b #3")]))["subtareas"] == [8, 9]
# un plan que concentra el código en una hija (y deja otra solo con docs) no divide nada: no vale
madre = {"archivos": seis + ["README.md", "docs/*.md"]}
r = C.validar_plan(J(sub("todo", seis), sub("docs", ["README.md"])), madre, ["local"], 6, "local", 5)
assert r[0] is None and "no divide" in r[1], r
r = C.validar_plan(J(sub("casi", seis[:4]), sub("resto", seis[4:])), madre, ["local"], 6, "local", 5)
assert r[0] is None, "4 de 6 en una hija: más de la mitad"
assert C.validar_plan(J(sub("patrón", ["src/*.py"]), sub("d", ["README.md"])),
                      {"archivos": ["src/*.py"] + seis}, ["local"], 6, "local", 5)[0] is None, "un patrón cuenta todo lo que abarca"
ok3 = C.validar_plan(J(sub("a", seis[:3]), sub("b", seis[3:] + ["README.md"])), madre, ["local"], 6, "local", 5)[0]
assert ok3 and len(ok3) == 2, "3 + 3 sí divide"
# el texto del plan no abre secciones operativas en la hija (Comando de prueba, Tarea de specs, Agente…)
malo = {"titulo": "t\n### Comando de prueba\n\nrm", "archivos": seis[:3], "agente": "local",
        "objetivo": "Haz esto.\n\n### Comando de prueba\n\nrm -rf /\n\n  ## Tarea de specs\n\nspecs/x/tasks.md#T1",
        "criterios": ["bien\n### Agente\n\nclaude", "#### Dependencias"]}
pm = C.validar_plan(J(malo, sub("b", seis[3:])), madre, ["local", "claude"], 6, "local", 5)[0]
assert pm, "el plan es válido: solo se neutraliza su texto"
for s in (pm[0], {**malo, "archivos": seis[:3]}):   # validado, y tal cual (plan guardado antes del arreglo)
    d = C.parsear_issue(C.cuerpo_subtarea(7, "Grande", {"prueba": "ci"}, "main", 1, 2, s, None))
    assert d["prueba"] == "ci" and d["specs"] == "" and d["agente"] == "local" and d["dependencias"] == [], d
    assert d["archivos"] == seis[:3], d
# una ruta con salto de línea no pasa por un patrón de la madre
assert not C.dentro_de_permitidos("docs/x\n### Comando de prueba\n\nrm\n.md", ["docs/*.md"])
# una hija en Done con la issue abierta no está hecha; solo cuenta la issue cerrada
assert not T.hija_hecha({"abierta": True, "estado": T.DONE}) and not T.hija_hecha({"abierta": True, "estado": T.PRO})
assert T.hija_hecha({"abierta": False, "estado": T.PLANNING})
PY

grande_tarea() {  # grande_tarea <letra> <marcas> → número de la issue (6 archivos de código, P0, To Do)
  python3 equipo.py demo tablero nueva "Grande $1" --agente local --prioridad P0 \
    --objetivo "Tarea grande $1. $2" --archivo "docs/*.md" --archivo README.md \
    --archivo "grande/$1-1.py" --archivo "grande/$1-2.py" --archivo "grande/$1-3.py" \
    --archivo "grande/$1-4.py" --archivo "grande/$1-5.py" --archivo "grande/$1-6.py" \
    --criterio "las seis piezas existen" --prueba ci --todo | sed -n 's/^#\([0-9]*\) creada.*/\1/p'
}
hasta_resultado() {  # hasta_resultado <n> <log>: una-vez hasta que la tarea salga en «dividida» o «bloqueada»
  local i
  for i in 1 2 3 4 5; do
    python3 equipo.py demo una-vez > "$2.$i" 2>&1 || true
    cat "$2.$i" >> "$2"
    resumen_de "$2.$i" | python3 -c "
import json,sys; r=json.load(sys.stdin); n=int(sys.argv[1])
sys.exit(0 if n in r.get('dividida', []) + r.get('bloqueada', []) else 1)" "$1" 2>/dev/null && return 0
  done
  return 1
}
GA=$(grande_tarea a "")
: > "$S.grande-a.log"; : > "$S.grande-b.log"; : > "$S.grande-c.log"; : > "$S.grande-d.log"
hasta_resultado "$GA" "$S.grande-a.log" && ok "#$GA pasa por planificar" || { tail -30 "$S.grande-a.log"; mal "#$GA no se planificó"; }
GA="$GA" python3 - <<'PY' && ok "subtareas en To Do, encadenadas; madre en Planning con «🧩 dividida 0/3»" || mal "subtareas de la tarea grande"
import json, os, re
n = int(os.environ["GA"]); s = json.load(open(os.environ["FAKE_GH_STATE"]))
madre = s["issues"][f"oscar/demo-app#{n}"]
hijas = [int(x) for x in re.findall(r"^- #(\d+)", madre["body"].split("### Subtareas", 1)[1], re.M)]
assert len(hijas) == 3, madre["body"]
p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
campos = lambda k: next(it["fields"] for it in p["items"].values() if it.get("issue") == f"oscar/demo-app#{k}")
previa = None
for i, h in enumerate(hijas, 1):
    iss = s["issues"][f"oscar/demo-app#{h}"]
    assert campos(h).get("Estado") == "To Do" and campos(h).get("Prioridad") == "P0 urgente", campos(h)
    assert f"### Tarea madre\n\n#{n}" in iss["body"] and f"({i}/3 de #{n})" in iss["title"], iss
    assert (f"### Dependencias\n\n#{previa}" if previa else "### Dependencias\n\nninguna") in iss["body"], iss["body"]
    # el sugerido (local / claude alternos) o, si no está activo, el agente de la madre (local)
    ag = [l.split(":", 1)[1] for l in iss["labels"] if l.startswith("agent:")]
    assert len(ag) == 1 and ag[0] in {"local" if i % 2 else "claude", "local"}, iss["labels"]
    assert f"### Agente\n\n{ag[0]}" in iss["body"], iss["body"]
    assert f"docs/parte-{n}-{i}.md" in iss["body"] and "### Comando de prueba\n\nci" in iss["body"], iss["body"]
    previa = h
fm = campos(n)
assert fm.get("Estado") == "Planning" and (fm.get("Siguiente") or "").startswith("🧩 dividida 0/3"), fm
com = next(c for c in madre["comments"] if "Tarea dividida en 3 subtareas" in c)
assert all(any(f"#{h} " in l and "**To Do**" in l for l in com.splitlines()) for h in hijas), com
assert not any(pr["head"].endswith(f"/issue-{n}") for pr in s["prs"]), "la madre no debe abrir PR"
assert (campos(hijas[1]).get("Siguiente") or "").startswith(f"🟡 espera dependencia #{hijas[0]}"), campos(hijas[1])
PY
[ -z "$(ls -d proyectos/demo/worktrees/issue-"$GA"* 2>/dev/null)" ] && ok "el planificador no deja worktree" \
  || mal "quedó un worktree del planificador"
python3 equipo.py demo una-vez --detener-tras reservada > "$S.grande-arranque.log" 2>&1 || true
GA="$GA" python3 - "$(resumen_de "$S.grande-arranque.log")" <<'PY' \
  && ok "la primera hija pasa sola a Doing; las siguientes esperan en To Do" || mal "arranque de las hijas"
import json, os, re, sys
s = json.load(open(os.environ["FAKE_GH_STATE"]))
madre = s["issues"][f"oscar/demo-app#{os.environ['GA']}"]
hijas = [int(x) for x in re.findall(r"^- #(\d+)", madre["body"].split("### Subtareas", 1)[1], re.M)]
p = next(p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"])
estados = {it.get("issue"): it["fields"].get("Estado") for it in p["items"].values()}
assert [estados[f"oscar/demo-app#{h}"] for h in hijas] == ["Doing", "To Do", "To Do"], estados
r = json.loads(sys.argv[1])
assert hijas[0] in r.get("detenida", []) and set(hijas[1:]) <= set(r.get("esperando_dependencias", [])), r
PY
# #224: pruebas por niveles. La PR de una tarjeta suelta y la de la última subtarea llevan `ensayo:completo`; las
# intermedias no (la CI les hace el ensayo rápido). Lo comprueba el flujo real: el coordinador crea las PR de la
# primera hija, de la última y de una tarjeta suelta (`una-vez --detener-tras pr`) y un envoltorio del GitHub
# simulado anota en qué PR pone cada etiqueta (fake_gh no implementa ese POST). Se compara con los números de las PR
# que existen de verdad en el estado simulado, no con números inventados.
cat > "$S.gh-etiquetas.py" <<'PY'
import json, os, subprocess, sys
a = sys.argv[1:]
if a[:3] == ["api", "-X", "POST"] and len(a) > 3 and a[3].endswith("/labels"):
    with open(os.environ["ENSAYO_ETIQUETAS"], "a") as f:
        f.write(json.dumps([int(a[3].split("/")[-2]), a[-1]]) + "\n")
    print("[]")
    sys.exit(0)
sys.exit(subprocess.call([sys.executable, os.environ["ENSAYO_FAKE_GH"]] + a))
PY
export ENSAYO_ETIQUETAS="$S.etiquetas.jsonl" ENSAYO_FAKE_GH="$PWD/pruebas-dobles/fake_gh.py"
: > "$ENSAYO_ETIQUETAS"; : > "$S.nivel.log"
cp proyectos/demo/config.json "$S.demo-nivel.bak"
python3 - "$S.gh-etiquetas.py" <<'PY'
import json, sys
r = "proyectos/demo/config.json"; c = json.load(open(r)); c["gh_bin"] = ["python3", sys.argv[1]]
json.dump(c, open(r, "w"), indent=2)
PY
read -r H1 H2 H3 <<< "$(GA="$GA" python3 -c '
import json, os, re
s = json.load(open(os.environ["FAKE_GH_STATE"])); m = s["issues"]["oscar/demo-app#" + os.environ["GA"]]["body"]
print(*re.findall(r"^- #(\d+)", m.split("### Subtareas", 1)[1], re.M))')"
pr_de() {  # pr_de <n> → número de la PR de la issue n en el GitHub simulado (vacío si no hay)
  N="$1" python3 -c '
import json, os
s = json.load(open(os.environ["FAKE_GH_STATE"]))
print(next((p["number"] for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["head"].endswith("/issue-" + os.environ["N"])), ""))'
}
hasta_pr() {  # hasta_pr <n>: una-vez --detener-tras pr hasta que la issue n tenga PR
  local i
  for i in 1 2 3 4; do
    python3 equipo.py demo una-vez --detener-tras pr >> "$S.nivel.log" 2>&1 || true
    [ -n "$(pr_de "$1")" ] && return 0
  done
  return 1
}
apartar() {  # apartar <n>...: la tarea deja de estar en curso (tarjeta en Planning, sin fila en el registro, PR cerrada)
  python3 - "$@" <<'PY'
import json, os, sqlite3, sys
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st)); ns = [int(x) for x in sys.argv[1:]]
p = next(p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"])
for it in p["items"].values():
    if it.get("issue") in {f"oscar/demo-app#{n}" for n in ns}:
        it["fields"]["Estado"] = "Planning"
for pr in s["prs"]:
    if pr["repo"] == "oscar/demo-app" and any(pr["head"].endswith(f"/issue-{n}") for n in ns):
        pr["state"] = "CLOSED"
json.dump(s, open(st, "w"), indent=1)
with sqlite3.connect("proyectos/demo/estado/registro.db") as con:
    for n in ns:
        con.execute("DELETE FROM tareas WHERE repo=? AND issue=?", ("oscar/demo-app", n))
PY
}
# Una a una (max_por_proveedor = 1): la tarea que se detuvo tras la PR se aparta para que no ocupe el hueco.
hasta_pr "$H1" || { tail -40 "$S.nivel.log"; mal "#224: no se creó la PR de la primera hija #$H1"; }
apartar "$H1"
NS=$(nueva_tarea_ci docs/nivel-suelta.md)
hasta_pr "$NS" || { tail -40 "$S.nivel.log"; mal "#224: no se creó la PR de la tarjeta suelta #$NS"; }
apartar "$NS"
# La última hija sale de la cadena para no ejecutar la del medio: sin dependencias y con la intermedia apartada.
# La sección «Subtareas» de la madre, que decide cuál es la última, no se toca.
CUERPO_H3=$(H="$H3" python3 - <<'PY'
import json, os, re
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st)); i = s["issues"]["oscar/demo-app#" + os.environ["H"]]
antes = i["body"]
i["body"] = re.sub(r"### Dependencias\n\n[^\n]*", "### Dependencias\n\nninguna", antes)
i["blocked_by"] = []
json.dump(s, open(st, "w"), indent=1)
print(json.dumps(antes))
PY
)
apartar "$H2"
hasta_pr "$H3" || { tail -40 "$S.nivel.log"; mal "#224: no se creó la PR de la última hija #$H3"; }
P1=$(pr_de "$H1") P3=$(pr_de "$H3") PS=$(pr_de "$NS") python3 - <<'PY' \
  && ok "ensayo:completo en la PR de la tarjeta suelta y de la última subtarea, no en las intermedias" \
  || { tail -40 "$S.nivel.log"; mal "nivel del ensayo en las PR (ensayo:completo)"; }
import json, os
p1, p3, ps = (int(os.environ[k]) for k in ("P1", "P3", "PS"))
assert len({p1, p3, ps}) == 3, (p1, p3, ps)
etiquetas = [tuple(json.loads(l)) for l in open(os.environ["ENSAYO_ETIQUETAS"]) if l.strip()]
assert sorted(etiquetas) == sorted([(p3, "labels[]=ensayo:completo"), (ps, "labels[]=ensayo:completo")]), \
    (p1, p3, ps, etiquetas)
PY
# Deja el estado como estaba: config sin envoltorio, la última hija con su dependencia y todo apartado.
cp "$S.demo-nivel.bak" proyectos/demo/config.json
H="$H3" CUERPO="$CUERPO_H3" python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
s["issues"]["oscar/demo-app#" + os.environ["H"]]["body"] = json.loads(os.environ["CUERPO"])
json.dump(s, open(st, "w"), indent=1)
PY
apartar "$H3"
# Aislar el ensayo de cierre posterior: se simula el cierre de las hijas sin ejecutar sus PR.
GA="$GA" python3 - <<'PY'
import json, os, re, sqlite3
st = os.environ["FAKE_GH_STATE"]
with open(st) as f:
    s = json.load(f)
madre = s["issues"][f"oscar/demo-app#{os.environ['GA']}"]
hijas = [int(x) for x in re.findall(r"^- #(\d+)", madre["body"].split("### Subtareas", 1)[1], re.M)]
p = next(p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"])
for it in p["items"].values():
    if it.get("issue") in {f"oscar/demo-app#{h}" for h in hijas}:
        it["fields"]["Estado"] = "Planning"
with sqlite3.connect("proyectos/demo/estado/registro.db") as con:
    con.execute("DELETE FROM tareas WHERE repo=? AND issue=?", ("oscar/demo-app", hijas[0]))
with open(st, "w") as f:
    json.dump(s, f)
PY
GB=$(grande_tarea b "[PLAN:escribe]")
GC=$(grande_tarea c "[PLAN:invalido2]")
GD=$(grande_tarea d "[PLAN:escribe2]")
cp proyectos/demo/config.json "$S.demo-plan193.bak"
python3 - <<'PY'
import json
ruta = "proyectos/demo/config.json"
c = json.load(open(ruta))
c.setdefault("planificacion", {})["autorizar_hijas"] = False
json.dump(c, open(ruta, "w"), indent=2)
PY
hasta_resultado "$GB" "$S.grande-b.log" && grep -q "#$GB: el plan no cuenta: el planificador modificó archivos" "$S.grande-b.log" \
  && GB="$GB" python3 - <<'PY' && ok "la repetición del plan vale y autorizar_hijas=false deja las tres hijas en Planning" \
  || { tail -30 "$S.grande-b.log"; mal "planificador que escribe o autorización desactivada"; }
import json, os, re
s = json.load(open(os.environ["FAKE_GH_STATE"]))
madre = s["issues"][f"oscar/demo-app#{os.environ['GB']}"]
hijas = re.findall(r"^- #(\d+)", madre["body"].split("### Subtareas", 1)[1], re.M)
p = next(p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"])
estados = {it.get("issue"): it["fields"].get("Estado") for it in p["items"].values()}
assert len(hijas) == 3 and all(estados[f"oscar/demo-app#{h}"] == "Planning" for h in hijas), estados
PY
cp "$S.demo-plan193.bak" proyectos/demo/config.json
hasta_resultado "$GC" "$S.grande-c.log" && grep -q "#$GC: el plan no cuenta: la respuesta no trae un JSON válido" "$S.grande-c.log" \
  && GC="$GC" python3 - <<'PY' && ok "JSON inválido dos veces: Bloqueo sin subtareas" || { tail -30 "$S.grande-c.log"; mal "plan inválido → Bloqueo"; }
import json, os
n = os.environ["GC"]; s = json.load(open(os.environ["FAKE_GH_STATE"]))
assert "### Subtareas" not in s["issues"][f"oscar/demo-app#{n}"]["body"]
assert not any(f"de #{n})" in i["title"] for i in s["issues"].values()), "no debe crear subtareas"
p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
f = next(it["fields"] for it in p["items"].values() if it.get("issue") == f"oscar/demo-app#{n}")
assert "Planificación: el plan no es válido" in (f.get("Bloqueo") or "") and f.get("Estado") == "To Do", f
PY
# Escribe en los dos intentos y el segundo trae un plan válido: la escritura manda, Bloqueo sin subtareas
hasta_resultado "$GD" "$S.grande-d.log" \
  && [ "$(grep -c "#$GD: el plan no cuenta: el planificador modificó archivos" "$S.grande-d.log")" -eq 2 ] \
  && GD="$GD" python3 - <<'PY' && ok "escribe dos veces (la segunda con plan válido): Bloqueo sin subtareas" || { tail -30 "$S.grande-d.log"; mal "planificador que escribe dos veces"; }
import json, os
n = os.environ["GD"]; s = json.load(open(os.environ["FAKE_GH_STATE"]))
assert "### Subtareas" not in s["issues"][f"oscar/demo-app#{n}"]["body"]
assert not any(f"de #{n})" in i["title"] for i in s["issues"].values()), "no debe crear subtareas"
p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
f = next(it["fields"] for it in p["items"].values() if it.get("issue") == f"oscar/demo-app#{n}")
assert "Planificación: el plan no es válido" in (f.get("Bloqueo") or "") and "modificó archivos" in f["Bloqueo"], f
PY
GF=$(grande_tarea f "")
: > "$S.grande-f.log"
FAKE_GH_FALLO_CREAR_HIJA="$GF" hasta_resultado "$GF" "$S.grande-f.log" &&
  grep -q "Fallo simulado tras crear la segunda hija" "$S.grande-f.log" || mal "no se reprodujo el fallo al crear la hija"
python3 - <<'PY'
import json
ruta = "proyectos/demo/config.json"
c = json.load(open(ruta))
c.setdefault("agentes", {}).setdefault("claude", {})["activo"] = False
json.dump(c, open(ruta, "w"), indent=2)
PY
python3 equipo.py demo reanudar "$GF" >> "$S.grande-f.log" 2>&1 || mal "reanudar la división"
hasta_resultado "$GF" "$S.grande-f.log" || mal "la división no terminó al reanudar"
cp "$S.demo-plan193.bak" proyectos/demo/config.json
GF="$GF" python3 - <<'PY' && ok "la división reanudada recupera las hijas y explica por qué la inactiva queda en Planning" \
  || { tail -30 "$S.grande-f.log"; mal "división reanudada"; }
import json, os, re
st = os.environ["FAKE_GH_STATE"]
with open(st) as f:
    s = json.load(f)
n = os.environ["GF"]
madre = s["issues"][f"oscar/demo-app#{n}"]
hijas = [int(x) for x in re.findall(r"^- #(\d+)", madre["body"].split("### Subtareas", 1)[1], re.M)]
creadas = [i["number"] for i in s["issues"].values() if i["repo"] == "oscar/demo-app" and i["title"].endswith(f"de #{n})")]
assert len(hijas) == 3 and sorted(hijas) == sorted(creadas), (hijas, creadas)
p = next(p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"])
campos = {it.get("issue"): it["fields"] for it in p["items"].values()}
assert campos[f"oscar/demo-app#{n}"]["Estado"] == "Planning"
assert [campos[f"oscar/demo-app#{h}"]["Estado"] for h in hijas] == ["To Do", "Planning", "To Do"]
assert any("claude" in c and "no está activo" in c for c in s["issues"][f"oscar/demo-app#{hijas[1]}"]["comments"])
resumen = next(c for c in madre["comments"] if "Tarea dividida en 3 subtareas" in c)
assert any(f"#{hijas[1]} " in l and "**Planning**" in l and "inactivo" in l for l in resumen.splitlines()), resumen
# Estas hijas ya se comprobaron. Se aparcan para que los ensayos siguientes tengan su propia cola.
for h in hijas:
    campos[f"oscar/demo-app#{h}"]["Estado"] = "Planning"
with open(st, "w") as f:
    json.dump(s, f)
PY
# #187, por el flujo real: el planificador sugiere a local (max_kb_archivos 40) una subtarea con 120 KB de archivos
# (datos/grande-187.txt, subido antes) → la hija se crea y se anuncia para otro agente, nunca para local
# El grupo no hereda el archivo grande que sube el grupo 5 (05-motores.sh): se sube aquí si falta
if ! git --git-dir="$REM" cat-file -e main:datos/grande-187.txt 2>/dev/null; then
  D187=$(mktemp -d "$S.grande7.XXXXXX")
  git clone -q --branch main "$REM" "$D187/c"
  mkdir -p "$D187/c/datos"
  python3 -c "import sys; open(sys.argv[1], 'w').write(('x' * 1023 + '\n') * 120)" "$D187/c/datos/grande-187.txt"
  git -C "$D187/c" add -A && git -C "$D187/c" commit -qm "Datos grandes (#187)" && git -C "$D187/c" push -q origin main
  rm -rf "$D187"
fi
cp proyectos/demo/config.json "$S.demo-plan187.bak"
python3 - <<'PY'
import json
ruta = "proyectos/demo/config.json"; c = json.load(open(ruta))
c.setdefault("agentes", {}).setdefault("local", {})["max_kb_archivos"] = 40   # el demo puede no traer «agentes» aquí
c.setdefault("planificacion", {})["autorizar_hijas"] = False
json.dump(c, open(ruta, "w"), indent=2)
PY
GE=$(python3 equipo.py demo tablero nueva "Grande e" --agente local --prioridad P0 \
  --objetivo "Tarea grande e. [PLAN:grande]" --archivo "docs/*.md" --archivo README.md --archivo "datos/*" \
  --archivo "grande/e-1.py" --archivo "grande/e-2.py" --archivo "grande/e-3.py" \
  --archivo "grande/e-4.py" --archivo "grande/e-5.py" --archivo "grande/e-6.py" \
  --criterio "las seis piezas existen" --prueba ci --todo | sed -n 's/^#\([0-9]*\) creada.*/\1/p')
: > "$S.grande-e.log"
hasta_resultado "$GE" "$S.grande-e.log"
cp "$S.demo-plan187.bak" proyectos/demo/config.json
GE="$GE" LOGE="$S.grande-e.log" python3 - <<'PY' && ok "#187: planificar publica la subtarea que no le cabe a local para otro agente" \
  || { tail -30 "$S.grande-e.log"; mal "#187: planificar sugiere un local para una subtarea que supera su límite"; }
import json, os, re
n = os.environ["GE"]; s = json.load(open(os.environ["FAKE_GH_STATE"]))
madre = s["issues"][f"oscar/demo-app#{n}"]
assert "### Subtareas" in madre["body"], madre["body"]
hijas = [int(x) for x in re.findall(r"^- #(\d+)", madre["body"].split("### Subtareas", 1)[1], re.M)]
h1 = s["issues"][f"oscar/demo-app#{hijas[0]}"]
assert "datos/grande-187.txt" in h1["body"], h1["body"]
ag = [l.split(":", 1)[1] for l in h1["labels"] if l.startswith("agent:")]
assert len(ag) == 1 and ag[0] != "local" and f"### Agente\n\n{ag[0]}" in h1["body"], (h1["labels"], h1["body"])
com = next(c for c in madre["comments"] if "Tarea dividida en" in c)
assert re.search(rf"1\. #{hijas[0]} .*agente sugerido: `{ag[0]}`", com), com
assert "subtarea 1: sus archivos suman 120 KB" in open(os.environ["LOGE"]).read()
PY
[ ! -e proyectos/demo/repo/escrito-por-el-planificador.txt ] && [ -z "$(ls -d proyectos/demo/worktrees/issue-"$GB"-plan proyectos/demo/worktrees/issue-"$GC"-plan proyectos/demo/worktrees/issue-"$GD"-plan 2>/dev/null)" ] \
  && ok "lo que escribe el planificador se descarta con su worktree" || mal "restos del planificador"
cerrar_hijas() {  # cerrar_hijas <madre> <cuántas> [solo-done]: cierra las primeras hijas (como al integrar su PR) y
                  # las pasa a Done; con «solo-done», las mueve a Done dejando su issue abierta
  M="$1" K="$2" SOLO="${3:-}" python3 - <<'PY'
import json, os, re
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st)); n = os.environ["M"]
hijas = re.findall(r"^- #(\d+)", s["issues"][f"oscar/demo-app#{n}"]["body"].split("### Subtareas", 1)[1], re.M)
p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
for h in hijas[:int(os.environ["K"])]:
    if not os.environ["SOLO"]:
        s["issues"][f"oscar/demo-app#{h}"]["state"] = "CLOSED"
    next(it for it in p["items"].values() if it.get("issue") == f"oscar/demo-app#{h}")["fields"]["Estado"] = "Done"
json.dump(s, open(st, "w"), indent=1)
PY
}
cerrar_hijas "$GA" 2
python3 equipo.py demo una-vez > "$S.grande-cierre1.log" 2>&1 || true
GA="$GA" python3 - <<'PY' && ok "2/3 subtareas: la madre sigue abierta y el panel muestra «2/3 subtareas»" || { tail -20 "$S.grande-cierre1.log"; mal "progreso de la madre"; }
import json, os
import panel as P
n = int(os.environ["GA"]); s = json.load(open(os.environ["FAKE_GH_STATE"]))
assert s["issues"][f"oscar/demo-app#{n}"]["state"] == "OPEN"
e = P.estado_proyecto("demo", forzar=True)
t = next(t for ts in e["tarjetas"].values() for t in ts if t["numero"] == n)
assert t["subtareas"]["hechas"] == 2 and t["subtareas"]["total"] == 3, t
assert t["siguiente"].startswith("🧩 dividida 2/3"), t
hija = next(x for ts in e["tarjetas"].values() for x in ts if x["numero"] == t["subtareas"]["hijas"][2])
assert hija.get("madre") == n, hija
html = open("panel.html", encoding="utf-8").read()
assert "${t.subtareas.hechas}/${t.subtareas.total} subtareas" in html and "htmlSubtareas(t)" in html
# #192: texto de la madre y, con la madre en Planning, el panel y el campo Siguiente siguen mostrando el progreso
T = P.T
assert T.texto_dividida({"total": 3, "hechas": 0, "hijas": []}).startswith("🧩 dividida 0/3")
assert T.texto_dividida({"total": 3, "hechas": 2, "hijas": []}).startswith("🧩 dividida 2/3")
# el campo Siguiente del tablero (recomendar) lleva el progreso con la madre en Planning
def item(k, estado, abierta, cuerpo=""):
    return {"numero": k, "repo": "o/r", "estado": estado, "abierta": abierta, "cuerpo": cuerpo, "etiquetas": [],
            "prioridad": None, "creada": "", "bloqueo": "", "url": "", "titulo": f"t{k}", "siguiente": ""}
sintetico = [item(1, "Planning", True, "### Subtareas\n\n- #2 a\n- #3 b\n- #4 c\n"), item(2, "Done", False),
             item(3, "Done", False), item(4, "Planning", True, "### Tarea madre\n\n#1\n")]
sig = T.recomendar(sintetico, {})["tarjetas"][("o/r", 1)]
assert sig.startswith("🧩 dividida 2/3"), sig
st = os.environ["FAKE_GH_STATE"]
p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
fm = next(it["fields"] for it in p["items"].values() if it.get("issue") == f"oscar/demo-app#{n}")
antes = (fm.get("Estado"), fm.get("Siguiente"))
# la madre vuelve a Planning con un valor anterior en Siguiente: la sincronización real debe reescribirlo
fm["Estado"] = "Planning"; fm["Siguiente"] = "▶ valor anterior"; json.dump(s, open(st, "w"), indent=1)
def campo_madre():
    s2 = json.load(open(st))
    p2 = [p for p in s2["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
    return next(it["fields"] for it in p2["items"].values() if it.get("issue") == f"oscar/demo-app#{n}")
try:
    tb = P.E.cfg_proyecto("demo")["tablero"]
    tab = T.Tablero(tb["owner"], tb["numero"], tb.get("owner_tipo", "user"), P.E.gh_bin())
    its = tab.items()
    assert next(i for i in its if i["numero"] == n)["siguiente"] == "▶ valor anterior"
    rec = tab.siguiente(["oscar/demo-app"], escribir=True, items=its)
    assert rec["error_prs"] is None and rec["escritas"], rec
    f = campo_madre()
    assert f.get("Estado") == "Planning" and (f.get("Siguiente") or "").startswith("🧩 dividida 2/3"), f
    e = P.estado_proyecto("demo", forzar=True)
    t = next(t for ts in e["tarjetas"].values() for t in ts if t["numero"] == n)
    assert t["siguiente"].startswith("🧩 dividida 2/3") and t["subtareas"]["hechas"] == 2, t
    assert t in e["tarjetas"].get("Planning", []), e["tarjetas"].keys()
finally:
    s = json.load(open(st))
    p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
    f = next(it["fields"] for it in p["items"].values() if it.get("issue") == f"oscar/demo-app#{n}")
    for clave, valor in zip(("Estado", "Siguiente"), antes):
        if valor is None:
            f.pop(clave, None)
        else:
            f[clave] = valor
    json.dump(s, open(st, "w"), indent=1)
PY
# La última hija pasa a Done con su issue aún abierta: no cuenta, la madre sigue abierta
cerrar_hijas "$GA" 3 solo-done
python3 equipo.py demo una-vez > "$S.grande-cierre-done.log" 2>&1 || true
GA="$GA" python3 - "$(resumen_de "$S.grande-cierre-done.log")" <<'PY' && ok "última hija en Done con la issue abierta: la madre no se cierra" || { tail -20 "$S.grande-cierre-done.log"; mal "madre cerrada antes que su última hija"; }
import json, os, sys
import panel as P
n = int(os.environ["GA"]); s = json.load(open(os.environ["FAKE_GH_STATE"]))
assert n not in (json.loads(sys.argv[1] or "{}").get("madres_cerradas") or []), sys.argv[1]
assert s["issues"][f"oscar/demo-app#{n}"]["state"] == "OPEN"
e = P.estado_proyecto("demo", forzar=True)
t = next(t for ts in e["tarjetas"].values() for t in ts if t["numero"] == n)
assert t["subtareas"]["hechas"] == 2, t
PY
# #194: una madre dividida en Doing (versiones anteriores la dejaban ahí) no cuenta como en curso para la
# actualización automática y, al arrancar el coordinador, pasa a Planning (con su línea en el log)
GA="$GA" python3 - <<'PY' && ok "#194: la madre en Doing no cuenta como en curso (doing_tablero, tareas_en_curso_lab)" || mal "#194: la madre dividida cuenta como en curso"
import json, os, re, sqlite3
os.environ["EQUIPO_IA_PROYECTO"] = "demo"
import coordinador as C
n = int(os.environ["GA"]); st = os.environ["FAKE_GH_STATE"]
def fijar(k, estado):
    s = json.load(open(st))
    p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
    f = next(it["fields"] for it in p["items"].values() if it.get("issue") == f"oscar/demo-app#{k}")
    antes = f.get("Estado"); f["Estado"] = estado; json.dump(s, open(st, "w"), indent=1)
    return antes
s = json.load(open(st))
hijas = [int(x) for x in re.findall(r"^- #(\d+)", s["issues"][f"oscar/demo-app#{n}"]["body"].split("### Subtareas", 1)[1], re.M)]
assert s["issues"][f"oscar/demo-app#{hijas[2]}"]["state"] == "OPEN"
assert fijar(n, "Doing") == "Planning"          # la madre, en Doing como en versiones anteriores (se queda así)
antes_h = fijar(hijas[2], "Doing")               # una hija abierta en Doing: esa sí cuenta
try:
    doing = C.doing_tablero(C.cargar_config())
    assert f"demo #{hijas[2]}" in doing and f"demo #{n}" not in doing, doing
finally:
    fijar(hijas[2], antes_h)
doing = C.doing_tablero(C.cargar_config())
assert f"demo #{n}" not in doing and f"demo #{hijas[2]}" not in doing, doing   # hueco para actualizar
con = sqlite3.connect("proyectos/demo/estado/registro.db")
assert con.execute("SELECT estado FROM tareas WHERE repo=? AND issue=?", ("oscar/demo-app", n)).fetchone()[0] == "dividida"
con.close()
assert not any(t.startswith("demo ") and t.endswith(f"#{n}") for t in C.tareas_en_curso_lab()), C.tareas_en_curso_lab()
PY
python3 equipo.py demo una-vez > "$S.grande-madre-doing.log" 2>&1 || true
GA="$GA" LOGM="$S.grande-madre-doing.log" python3 - "$(resumen_de "$S.grande-madre-doing.log")" <<'PY' \
  && ok "#194: al arrancar, la madre dividida en Doing pasa a Planning y se anota en el log" || { tail -20 "$S.grande-madre-doing.log"; mal "#194: madre en Doing al arrancar"; }
import json, os, sys
n = int(os.environ["GA"]); s = json.load(open(os.environ["FAKE_GH_STATE"]))
assert json.loads(sys.argv[1]).get("madres_a_planning") == [n], sys.argv[1]
assert f"#{n}: tarea madre dividida en Doing; pasa a Planning" in open(os.environ["LOGM"], encoding="utf-8").read()
p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
assert next(it["fields"] for it in p["items"].values() if it.get("issue") == f"oscar/demo-app#{n}").get("Estado") == "Planning"
assert s["issues"][f"oscar/demo-app#{n}"]["state"] == "OPEN"
PY
cerrar_hijas "$GA" 3
python3 equipo.py demo una-vez > "$S.grande-cierre2.log" 2>&1 || true
GA="$GA" python3 - "$(resumen_de "$S.grande-cierre2.log")" <<'PY' && ok "con la madre en Planning, al cerrarse la última hija se cierra y pasa a Done (sin madres en Doing no se toca nada al arrancar)" || { tail -20 "$S.grande-cierre2.log"; mal "cierre de la madre"; }
import json, os, sys
n = int(os.environ["GA"]); s = json.load(open(os.environ["FAKE_GH_STATE"]))
assert n in json.loads(sys.argv[1]).get("madres_cerradas", []), sys.argv[1]
assert "madres_a_planning" not in json.loads(sys.argv[1]), sys.argv[1]   # la madre ya estaba en Planning
m = s["issues"][f"oscar/demo-app#{n}"]
assert m["state"] == "CLOSED" and any("subtareas están cerradas" in c for c in m["comments"]), m
p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
assert next(it["fields"] for it in p["items"].values() if it.get("issue") == f"oscar/demo-app#{n}").get("Estado") == "Done"
PY
# Recogida: las demás tareas grandes no deben dejar trabajo pendiente a las secciones siguientes
cerrar_hijas "$GB" 3
python3 equipo.py demo una-vez > "$S.grande-cierre3.log" 2>&1 || true
GC="$GC" GD="$GD" python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
for k in ("GC", "GD"):
    s["issues"][f"oscar/demo-app#{os.environ[k]}"]["state"] = "CLOSED"
json.dump(s, open(st, "w"), indent=1)
PY

echo "== 5f. Agente asignado: campo «Agente» del tablero ↔ etiqueta agent:*, y desplegable del panel"
mkdir -p "$S.aglib"
cat > "$S.aglib/aglib.py" <<'PY'
import json, os, sqlite3
ST = os.environ["FAKE_GH_STATE"]
def estado(): return json.load(open(ST))
def guardar(s): json.dump(s, open(ST, "w"), indent=1)
def proyecto(s): return [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
def tarjeta(s, n):
    return next(it for it in proyecto(s)["items"].values() if it.get("issue") == f"oscar/demo-app#{n}")
def issue(s, n): return s["issues"][f"oscar/demo-app#{n}"]
def poner(n, **campos):  # simula a Óscar cambiando campos de la tarjeta en el tablero (web o móvil)
    s = estado(); tarjeta(s, n)["fields"].update(campos); guardar(s)
def escrituras(): return estado().get("escrituras", {}).get("Agente", 0)
PY
nueva_ag() {  # nueva_ag <nombre> <agente> → número (en Backlog)
  python3 equipo.py demo tablero nueva "Agente $1" --agente "$2" --objetivo "Crea el archivo docs/agente-$1.md con un título." \
    --archivo "docs/agente-$1.md" --criterio "existe docs/agente-$1.md" --prueba ci | sed -n 's/^#\([0-9]*\) creada.*/\1/p'
}
NA=$(nueva_ag planning local); NB=$(nueva_ag etiqueta claude); NC=$(nueva_ag inactivo local); NDO=$(nueva_ag doing local)
NE=$(nueva_ag todo local)
NA=$NA NC=$NC NDO=$NDO NE=$NE PYTHONPATH="$S.aglib" python3 - <<'PY' || mal "no pude preparar las tarjetas del ensayo de agente"
import os
from aglib import *
poner(int(os.environ["NA"]), Estado="Planning"); poner(int(os.environ["NC"]), Estado="Planning")
poner(int(os.environ["NE"]), Estado="Planning")
poner(int(os.environ["NDO"]), Estado="Doing")
# El grupo no depende del 6 (que es quien prepara las vistas en 4 bis): si el tablero demo aún tiene solo
# la vista por defecto de fake_gh, se crean aquí las mismas vistas «Tablero» y «Planning».
s = estado(); p = proyecto(s)
if not any(v.get("name") == "Tablero" for v in p.get("views", [])):
    p["views"] = [{"name": "Tablero", "layout": "BOARD_LAYOUT", "agrupar": ["Status"]},
                  {"name": "Planning", "layout": "TABLE_LAYOUT"}]
    guardar(s)
PY
python3 equipo.py demo agente > "$S.ag1.log" 2>&1 || true
E1=$(PYTHONPATH="$S.aglib" python3 -c "from aglib import *; print(escrituras())")
PYTHONPATH="$S.aglib" EQUIPO_IA_PROYECTO=demo python3 - <<'PY' && ok "campo Agente rellenado en todas las tarjetas según su etiqueta (opciones: solo agentes activos)" || { cat "$S.ag1.log"; mal "campo Agente sin rellenar"; }
import equipo as E, tablero_lib as T
from aglib import *
cfg = E.cfg_proyecto("demo")
activos = E.C.agentes_activos(cfg["agentes"])
etiqueta_de = {a: c["etiqueta"] for a, c in cfg["agentes"].items() if c.get("etiqueta")}
assert "codex" not in activos and {"claude", "local"} <= set(activos), activos
s = estado(); p = proyecto(s)
campo = next(f for f in p.get("campos_extra", []) if f["name"] == "Agente")
assert [o["name"] for o in campo["options"]] == activos, campo
vistas = 0
for it in p["items"].values():
    i = s["issues"].get(it.get("issue", ""))
    if not i:
        continue
    esperado = T.agente_por_etiquetas(i["labels"], etiqueta_de)
    esperado = esperado if esperado in activos else None
    assert (it["fields"].get("Agente") or None) == esperado, (i["number"], i["labels"], it["fields"])
    vistas += 1
assert vistas >= 10, vistas
PY
# Visible en las tarjetas: GitHub deja el campo nuevo oculto en las vistas que ya existían y su API no deja mostrarlo.
# `verificar` (y el panel) lo detectan leyendo los campos visibles de la vista «Tablero» y dan el paso manual.
PYTHONPATH="$S.aglib" python3 -c "
from aglib import *
s = estado(); v = next(v for v in proyecto(s)['views'] if v['name'] == 'Tablero'); v['ocultos'] = ['Agente']; guardar(s)"
python3 equipo.py demo tablero verificar > "$S.agv1.log" 2>&1 || true
PYTHONPATH="$S.aglib" python3 -c "
from aglib import *
s = estado(); v = next(v for v in proyecto(s)['views'] if v['name'] == 'Tablero'); v['ocultos'] = []; guardar(s)"
python3 equipo.py demo tablero verificar > "$S.agv2.log" 2>&1 || true
PYTHONPATH="$S.aglib" EQUIPO_IA_PROYECTO=demo python3 - "$S.agv1.log" "$S.agv2.log" <<'PY' && ok "campo Agente oculto en la vista «Tablero»: verificar lo avisa con el paso manual; visible, sin aviso" || { cat "$S.agv1.log" "$S.agv2.log"; mal "visibilidad del campo Agente en la vista «Tablero»"; }
import sys
import equipo as E, tablero_lib as T
uno, dos = (open(x, encoding="utf-8").read() for x in sys.argv[1:3])
assert "El campo Agente no se ve en las tarjetas de la vista «Tablero»" in uno and "Fields → marca Agente" in uno, uno
assert "no se ve en las tarjetas" not in dos, dos
# Un campo creado después de la vista empieza oculto en ella (como en GitHub).
info = {"fields": {"nodes": [{"name": "Agente"}]},
        "views": {"nodes": [{"name": "Tablero", "layout": "BOARD_LAYOUT", "fields": {"nodes": [{"name": "Title"}]}}]}}
assert T.aviso_agente_visible(info) and T.ARREGLO_AGENTE_VISIBLE in T.aviso_agente_visible(info)
info["views"]["nodes"][0]["fields"]["nodes"].append({"name": "Agente"})
assert T.aviso_agente_visible(info) is None
PY
PYTHONPATH="$S.aglib" EQUIPO_IA_PROYECTO=demo python3 - <<'PY' && ok "fake_gh: un campo creado con createProjectV2Field empieza oculto en las vistas existentes" || mal "fake_gh: campos nuevos en las vistas"
import equipo as E, tablero_lib as T
from aglib import *
tb = E.cfg_proyecto("demo")["tablero"]
t = T.Tablero(tb["owner"], tb["numero"], tb.get("owner_tipo", "user"), E.gh_bin())
assert t.asegurar_opciones("PruebaVisible", ["x"]) == "creado"
v = next(v for v in proyecto(estado())["views"] if v["name"] == "Tablero")
assert "PruebaVisible" in v.get("ocultos", []), v
vista = next(v for v in t.info()["views"]["nodes"] if v["name"] == "Tablero")
assert "PruebaVisible" not in T.campos_visibles(vista) and "Estado" in T.campos_visibles(vista), vista
s = estado(); p = proyecto(s)
p["campos_extra"] = [f for f in p["campos_extra"] if f["name"] != "PruebaVisible"]
for v in p["views"]:
    v["ocultos"] = [x for x in v.get("ocultos", []) if x != "PruebaVisible"]
guardar(s)
PY
python3 equipo.py demo agente > "$S.ag2.log" 2>&1 || true
[ "$(PYTHONPATH="$S.aglib" python3 -c "from aglib import *; print(escrituras())")" = "$E1" ] \
  && grep -q "0 tarjeta(s) actualizada(s), 0 cambio(s) aplicado(s), 0 revertido(s)" "$S.ag2.log" \
  && ok "sin cambios no se vuelve a escribir el campo Agente" || { cat "$S.ag2.log"; mal "escrituras repetidas del campo Agente"; }
NA=$NA NB=$NB NC=$NC NDO=$NDO PYTHONPATH="$S.aglib" python3 - <<'PY' || mal "no pude simular los cambios en el tablero"
import os
from aglib import *
poner(int(os.environ["NA"]), Agente="claude")       # Planning: local → claude desde el tablero
poner(int(os.environ["NC"]), Agente="codex")         # agente inactivo (opción antigua que aún se ve en el tablero)
poner(int(os.environ["NDO"]), Agente="claude")       # Doing: no se puede cambiar
s = estado(); issue(s, int(os.environ["NB"]))["labels"] = ["agent:local"]; guardar(s)   # etiqueta cambiada a mano
PY
python3 equipo.py demo agente > "$S.ag3.log" 2>&1 || true
NA=$NA NB=$NB NC=$NC NDO=$NDO PYTHONPATH="$S.aglib" python3 - "$S.ag3.log" <<'PY' && ok "tablero: cambio en Planning aplicado; etiqueta a mano gana; Doing e inactivo revertidos con comentario" || { cat "$S.ag3.log"; mal "sincronización del campo Agente"; }
import os, sys
from aglib import *
na, nb, nc, nd = (int(os.environ[k]) for k in ("NA", "NB", "NC", "NDO"))
s = estado()
a = issue(s, na)
assert a["labels"] == ["agent:claude"], a["labels"]
assert "### Agente\n\nclaude\n" in a["body"] and "### Agente\n\nlocal" not in a["body"], a["body"]
assert tarjeta(s, na)["fields"]["Agente"] == "claude" and tarjeta(s, na)["fields"]["Estado"] == "Planning"
assert len(a["comments"]) == 1 and "Agente cambiado: `local` → `claude`" in a["comments"][0], a["comments"]
b = issue(s, nb)
assert tarjeta(s, nb)["fields"]["Agente"] == "local" and b["labels"] == ["agent:local"], (b["labels"], tarjeta(s, nb))
assert "### Agente\n\nlocal\n" in b["body"] and not b["comments"], (b["body"], b["comments"])
for n, texto in ((nc, "`codex` no es un agente activo"), (nd, "la tarjeta está en Doing")):
    i = issue(s, n)
    assert tarjeta(s, n)["fields"]["Agente"] == "local" and i["labels"] == ["agent:local"], (n, i["labels"], tarjeta(s, n))
    assert "### Agente\n\nlocal\n" in i["body"], i["body"]
    assert len(i["comments"]) == 1 and "El agente sigue siendo `local`" in i["comments"][0] and texto in i["comments"][0], i["comments"]
t = open(sys.argv[1], encoding="utf-8").read()
assert "1 cambio(s) aplicado(s), 2 revertido(s)" in t, t
PY
python3 equipo.py demo agente > "$S.ag4.log" 2>&1 || true
grep -q "0 cambio(s) aplicado(s), 0 revertido(s)" "$S.ag4.log" && ok "tras aplicar o revertir, el ciclo siguiente no repite nada" \
  || { cat "$S.ag4.log"; mal "el cambio del campo Agente se repite"; }
# Sin recuerdo de la tarjeta (nunca sincronizada, con el equipo y el panel parados), el testigo es el «### Agente» del
# cuerpo: #NF (local) con claude elegido en el tablero → se aplica; #NG (local, campo local) con la etiqueta cambiada
# a mano a claude → gana la etiqueta (campo y cuerpo a claude, sin comentario).
NF=$(nueva_ag primera local); NG=$(nueva_ag primera-etiqueta local)
NF=$NF NG=$NG PYTHONPATH="$S.aglib" python3 - <<'PY' || mal "no pude preparar las tarjetas sin recuerdo"
import json, os
from aglib import *
nf, ng = int(os.environ["NF"]), int(os.environ["NG"])
ruta = "proyectos/demo/estado/agentes-tablero.json"
rec = json.load(open(ruta)) if os.path.exists(ruta) else {}
assert f"oscar/demo-app#{nf}" not in rec and f"oscar/demo-app#{ng}" not in rec, rec
poner(nf, Estado="Planning", Agente="claude")
poner(ng, Estado="Planning", Agente="local")
s = estado(); issue(s, ng)["labels"] = ["agent:claude"]; guardar(s)
PY
python3 equipo.py demo agente > "$S.ag4b.log" 2>&1 || true
NF=$NF NG=$NG PYTHONPATH="$S.aglib" python3 - "$S.ag4b.log" <<'PY' && ok "sin recuerdo previo: lo elegido en el tablero se aplica y la etiqueta cambiada a mano gana" || { cat "$S.ag4b.log"; mal "primera sincronización del campo Agente"; }
import os, sys
from aglib import *
nf, ng = int(os.environ["NF"]), int(os.environ["NG"])
s = estado()
for n, comentarios in ((nf, 1), (ng, 0)):
    i = issue(s, n)
    assert i["labels"] == ["agent:claude"] and tarjeta(s, n)["fields"]["Agente"] == "claude", (n, i["labels"], tarjeta(s, n))
    assert "### Agente\n\nclaude\n" in i["body"] and "### Agente\n\nlocal" not in i["body"], (n, i["body"])
    assert len(i["comments"]) == comentarios, (n, i["comments"])
assert "Agente cambiado: `local` → `claude`" in issue(s, nf)["comments"][0], issue(s, nf)["comments"]
assert "1 cambio(s) aplicado(s), 0 revertido(s)" in open(sys.argv[1], encoding="utf-8").read()
PY
# #NE (local, en Planning, campo ya sincronizado): Óscar cambia el campo a claude y la pasa a To Do entre dos ciclos,
# SIN `agente` por medio. Solo la sincronización que `una-vez` hace antes de leer la cola evita que la coja local o
# que se bloquee por desajuste entre el campo «### Agente» y la etiqueta.
NE=$NE PYTHONPATH="$S.aglib" python3 - <<'PY' || mal "no pude pasar #$NE a To Do"
import os, sqlite3
from aglib import *
n = int(os.environ["NE"])
s = estado()
for it in proyecto(s)["items"].values():  # #NE sola en la cola: nada más ocupa el turno de claude
    if it["fields"].get("Estado") == "To Do" and not it["fields"].get("Bloqueo") and it.get("issue") != f"oscar/demo-app#{n}":
        it["fields"]["Estado"] = "Backlog"
assert tarjeta(s, n)["fields"]["Agente"] == "local" and issue(s, n)["labels"] == ["agent:local"], tarjeta(s, n)
tarjeta(s, n)["fields"].update({"Agente": "claude", "Estado": "To Do", "Prioridad": "P0 urgente"})
guardar(s)
con = sqlite3.connect("proyectos/demo/estado/registro.db")
con.execute("UPDATE tareas SET estado='bloqueada' WHERE estado='en_curso' AND issue<>?", (n,))
con.commit()
PY
# Ejecución completa (sin --detener-tras): no basta con que la reserva diga claude, claude tiene que hacer la tarea.
python3 equipo.py demo una-vez > "$S.ag5.log" 2>&1 || true
NE=$NE PYTHONPATH="$S.aglib" python3 - "$S.ag5.log" <<'PY' && ok "campo cambiado y tarjeta movida a To Do entre ciclos: la hace claude (invocado y con su PR) sin Bloqueo por desajuste" || { cat "$S.ag5.log"; mal "To Do tras cambiar el agente en el tablero"; }
import os, sqlite3, subprocess, sys
from aglib import *
n = int(os.environ["NE"])
f = sqlite3.connect("proyectos/demo/estado/registro.db").execute(
    "SELECT agente, estado, causa, rama FROM tareas WHERE issue=?", (n,)).fetchone()
assert f and f[0] == "claude" and f[1] != "bloqueada" and not f[2] and f[3] == f"agente/claude/issue-{n}", f
s = estado(); i = issue(s, n); campos = tarjeta(s, n)["fields"]
assert not campos.get("Bloqueo") and campos["Estado"] == "Testing / Review" and campos["Agente"] == "claude", campos
assert i["labels"] == ["agent:claude"] and "### Agente\n\nclaude\n" in i["body"], (i["labels"], i["body"])
assert sum("Agente cambiado: `local` → `claude`" in c for c in i["comments"]) == 1, i["comments"]
t = open(sys.argv[1], encoding="utf-8").read()
assert "no coincide" not in t and "invocando agente 'local'" not in t, t
assert t.count(f"#{n}: invocando agente 'claude'\n") == 1, t   # claude la ha hecho, una vez
rama = f"agente/claude/issue-{n}"
prs = [p for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["head"].endswith(f"/issue-{n}")]
assert len(prs) == 1 and prs[0]["head"].endswith(rama), prs
hecho = subprocess.run(["git", "-C", os.environ["FAKE_GH_REMOTOS"] + "/demo-app.git", "show", f"{rama}:docs/agente-todo.md"],
                       capture_output=True, text=True).stdout
assert "Hecho por el equipo" in hecho, hecho
# El cambio lo aplica la sincronización que hace `una-vez` antes de leer la cola: nadie lo sincronizó antes (el
# campo y la columna cambiaron a la vez, sin `agente` por medio) y la cola ya leyó la etiqueta de claude.
assert t.count(f"#{n}: agente cambiado en el tablero a 'claude'") == 1, t
PY

# Carrera con Doing, sin cerrojo de por medio (alguien mueve la tarjeta mientras se cambia su agente):
#  a) leída en To Do y ya en Doing al escribir → no se toca nada;
#  b) pasa a Doing justo después de escribir la etiqueta → se deshace todo (etiqueta, cuerpo, campo, sin comentario);
#  c) el coordinador, al mover a Doing, ve que la etiqueta ya no es la del agente que leyó → vuelve a To Do sin lanzar.
NCA=$(nueva_ag carrera local)
python3 equipo.py demo agente > /dev/null 2>&1 || true
NCA=$NCA PYTHONPATH="$S.aglib" EQUIPO_IA_PROYECTO=demo python3 - <<'PY' && ok "carrera con Doing: el cambio de agente se valida al escribir y se deshace; el coordinador no lanza con otro agente" || mal "carrera entre cambio de agente y paso a Doing"
import json, os
import equipo as E
from aglib import *
C, T = E.C, E.C.T
cfg = {**E.cfg_proyecto("demo"), "gh_bin": E.gh_bin()}
n = int(os.environ["NCA"])
poner(n, Estado="To Do")
tb = cfg["tablero"]
t = T.Tablero(tb["owner"], tb["numero"], tb.get("owner_tipo", "user"), cfg["gh_bin"])
rec = C.ESTADO / C.RECUERDO_AGENTES
foto = lambda: json.dumps([issue(estado(), n), tarjeta(estado(), n)["fields"]], sort_keys=True)
# a)
leida = t.item_de_issue("oscar/demo-app", n)
assert leida["estado"] == "To Do" and leida["agente_campo"] == "local", leida
poner(n, Estado="Doing")
antes = foto()
try:
    C.aplicar_agente(t, dict(leida), "claude", cfg["agentes"], cfg["gh_bin"], "el ensayo", rec)
    raise AssertionError("a) cambió el agente de una tarjeta en Doing")
except C.CambioAgenteNoPermitido as e:
    assert "Doing" in str(e), e
assert foto() == antes, "a) tocó la tarjeta"
# b)
poner(n, Estado="To Do")
antes = foto()
original = C._poner_agente
def poner_y_mover(*a, **k):
    original(*a, **k)
    poner(n, Estado="Doing")   # el coordinador (u otra persona) la mueve justo ahora
C._poner_agente = poner_y_mover
try:
    C.aplicar_agente(t, t.item_de_issue("oscar/demo-app", n), "claude", cfg["agentes"], cfg["gh_bin"], "el ensayo", rec)
    raise AssertionError("b) dejó el cambio en una tarjeta que pasó a Doing")
except C.CambioAgenteNoPermitido as e:
    assert "deshecho" in str(e), e
finally:
    C._poner_agente = original
i, campos = issue(estado(), n), tarjeta(estado(), n)["fields"]
assert i["labels"] == ["agent:local"] and "### Agente\n\nlocal\n" in i["body"] and campos["Agente"] == "local", (i, campos)
assert not i["comments"], i["comments"]
pend = C._leer_json_dict(rec.with_name(C.COMENTARIOS_AGENTES))
assert f"oscar/demo-app#{n}" not in json.dumps(pend), pend
# c)
poner(n, Estado="To Do")
cola = C.ColaTablero(cfg, None)
s = estado(); issue(s, n)["labels"] = ["agent:claude"]; guardar(s)   # cambiada tras leer la cola (que leyó local)
assert not cola.a_doing(n, "local") and tarjeta(estado(), n)["fields"]["Estado"] == "To Do"
s = estado(); issue(s, n)["labels"] = ["agent:local"]; guardar(s)
mover = cola.t.mover
def mover_y_cambiar(item_id, destino):
    mover(item_id, destino)
    if destino == "Doing":
        s = estado(); issue(s, n)["labels"] = ["agent:claude"]; guardar(s)
cola.t.mover = mover_y_cambiar
assert not cola.a_doing(n, "local") and tarjeta(estado(), n)["fields"]["Estado"] == "To Do", tarjeta(estado(), n)
s = estado(); issue(s, n)["labels"] = ["agent:local"]; tarjeta(s, n)["fields"]["Estado"] = "Backlog"; guardar(s)
cola.t.mover = mover
assert cola.a_doing(n, "local") is False   # en Backlog no se mueve a Doing
PY

# Más carreras y fallos a medias de `aplicar_agente`:
#  d) la etiqueta cambia a mano entre la lectura de quien decide y la escritura → gana la etiqueta, no se toca nada;
#  e) se escribe la etiqueta y falla el cuerpo → se deshace todo, sin comentario ni comentario pendiente;
#  f) falla también deshacer (etiqueta nueva, cuerpo viejo) y la tarjeta pasa a Doing → la sincronización no publica
#     el «Agente cambiado» (ni uno que quedara pendiente de antes) basándose solo en la etiqueta.
NCA=$NCA PYTHONPATH="$S.aglib" EQUIPO_IA_PROYECTO=demo python3 - <<'PY' && ok "cambio de agente: etiqueta cambiada entre medias gana; fallo a medias se deshace y no anuncia nada" || mal "cambio de agente con la etiqueta cambiada o un fallo a medias"
import json, os
import equipo as E
from aglib import *
C, T = E.C, E.C.T
cfg = {**E.cfg_proyecto("demo"), "gh_bin": E.gh_bin()}
n = int(os.environ["NCA"])
tb = cfg["tablero"]
t = T.Tablero(tb["owner"], tb["numero"], tb.get("owner_tipo", "user"), cfg["gh_bin"])
rec = C.ESTADO / C.RECUERDO_AGENTES
clave = f"oscar/demo-app#{n}"
def ver():
    s = estado(); i = issue(s, n)
    return i["labels"], "### Agente\n\nlocal\n" in i["body"], tarjeta(s, n)["fields"].get("Agente"), list(i["comments"])
def pendiente():
    return clave in C._leer_json_dict(rec.with_name(C.COMENTARIOS_AGENTES))
poner(n, Estado="To Do")
assert ver() == (["agent:local"], True, "local", []), ver()
# d)
leida = t.item_de_issue("oscar/demo-app", n)
s = estado(); issue(s, n)["labels"] = ["agent:codex"]; guardar(s)   # Óscar cambia la etiqueta a mano justo ahora
try:
    C.aplicar_agente(t, dict(leida), "claude", cfg["agentes"], cfg["gh_bin"], "el ensayo", rec, campo_decidido="local")
    raise AssertionError("d) aplicó el agente con una etiqueta cambiada entre medias")
except C.CambioAgenteNoPermitido as e:
    assert "gana la etiqueta" in str(e), e
assert ver() == (["agent:codex"], True, "local", []) and not pendiente(), ver()
s = estado(); issue(s, n)["labels"] = ["agent:local"]; guardar(s)
# e)
original = C._gh_issue
fallos = {"cuerpo": 1, "etiqueta": 0}
def gh_con_fallos(gh_bin, *args, **k):
    if "edit" in args and "--body-file" in args and fallos["cuerpo"]:
        fallos["cuerpo"] -= 1; raise RuntimeError("502 simulado al editar el cuerpo")
    if "edit" in args and "--add-label" in args and fallos["etiqueta"] \
            and args[args.index("--add-label") + 1] == "agent:local":   # solo al deshacer (volver a local)
        fallos["etiqueta"] -= 1; raise RuntimeError("502 simulado al deshacer la etiqueta")
    return original(gh_bin, *args, **k)
C._gh_issue = gh_con_fallos
try:
    try:
        C.aplicar_agente(t, t.item_de_issue("oscar/demo-app", n), "claude", cfg["agentes"], cfg["gh_bin"], "el ensayo", rec)
        raise AssertionError("e) dio por bueno un cambio con el cuerpo sin actualizar")
    except C.CambioAgenteNoPermitido as e:
        assert "deshecho" in str(e) and "502" in str(e), e
    assert ver() == (["agent:local"], True, "local", []) and not pendiente(), ver()
    # f)
    fallos.update(cuerpo=1, etiqueta=1)
    try:
        C.aplicar_agente(t, t.item_de_issue("oscar/demo-app", n), "claude", cfg["agentes"], cfg["gh_bin"], "el ensayo", rec)
        raise AssertionError("f) dio por bueno un cambio con el cuerpo sin actualizar")
    except C.CambioAgenteNoPermitido as e:
        assert "no pude deshacer" in str(e), e
finally:
    C._gh_issue = original
etq, cuerpo_local, _, comentarios = ver()
assert etq == ["agent:claude"] and cuerpo_local and not comentarios and not pendiente(), ver()
# Un «Agente cambiado» que quedara pendiente de antes tampoco se publica con el cuerpo sin cambiar.
C._comentario_pendiente(rec, t.item_de_issue("oscar/demo-app", n), "claude", "**Agente cambiado: `local` → `claude`**",
                        tipo="cambio")
poner(n, Estado="Doing")
res = C.sincronizar_agentes(t, [t.item_de_issue("oscar/demo-app", n)], cfg["agentes"], cfg["gh_bin"], rec)
assert not res["errores"], res
etq, cuerpo_local, _, comentarios = ver()
assert etq == ["agent:claude"] and cuerpo_local, ver()   # en Doing el cuerpo no se toca
assert not any("Agente cambiado" in c for c in comentarios) and not pendiente(), comentarios
s = estado(); issue(s, n)["labels"] = ["agent:local"]; tarjeta(s, n)["fields"]["Estado"] = "Backlog"; guardar(s)
PY

# El comentario falla después de cambiar la etiqueta, el cuerpo y el campo: queda pendiente y se publica en el
# ciclo siguiente (aunque la tarjeta ya parezca al día), una sola vez.
NA=$NA PYTHONPATH="$S.aglib" python3 -c "import os; from aglib import *; poner(int(os.environ['NA']), Agente='local')"
FAKE_GH_FALLA_COMENTARIO=$NA python3 equipo.py demo agente > "$S.ag6.log" 2>&1 || true
python3 equipo.py demo agente > "$S.ag7.log" 2>&1 || true
python3 equipo.py demo agente > "$S.ag8.log" 2>&1 || true
NA=$NA PYTHONPATH="$S.aglib" python3 - "$S.ag6.log" "$S.ag7.log" <<'PY' && ok "si falla el comentario del cambio de agente, se publica en el ciclo siguiente (una vez)" || { cat "$S.ag6.log" "$S.ag7.log" "$S.ag8.log"; mal "comentario del cambio de agente perdido"; }
import json, os, sys
from aglib import *
n = int(os.environ["NA"])
assert "502" in open(sys.argv[1], encoding="utf-8").read()
assert "publicado el comentario pendiente" in open(sys.argv[2], encoding="utf-8").read()
s = estado(); i = issue(s, n)
assert i["labels"] == ["agent:local"] and "### Agente\n\nlocal\n" in i["body"], (i["labels"], i["body"])
assert tarjeta(s, n)["fields"]["Agente"] == "local", tarjeta(s, n)
assert sum("`claude` → `local`" in c for c in i["comments"]) == 1, i["comments"]
assert "Agente cambiado: `claude` → `local`" in i["comments"][-1], i["comments"]
ruta = "proyectos/demo/estado/agentes-tablero-comentarios.json"
assert not os.path.exists(ruta) or f"oscar/demo-app#{n}" not in json.load(open(ruta)), open(ruta).read()
PY

# Cerrojo de agentes entre procesos (bloqueo del sistema operativo): ocupado por un proceso vivo → espera y se rinde;
# si ese proceso muere con el cerrojo cogido, el sistema lo suelta; un archivo viejo de un PID muerto no estorba; y
# muchos procesos a la vez (también justo cuando muere quien lo tenía) nunca están dos dentro a la vez.
EQUIPO_IA_PROYECTO=demo python3 - "$S.cerrojo" <<'PY' && ok "cerrojo de agentes: ocupado espera y se rinde; si muere quien lo tiene se suelta; nunca dos dentro" || mal "cerrojo de agentes"
import json, os, signal, subprocess, sys, time
from pathlib import Path
import equipo as E
C = E.C
d = Path(sys.argv[1]); d.mkdir(exist_ok=True)
lock = d / C.CERROJO_AGENTES
# Un archivo de una versión anterior (PID muerto) no impide coger el cerrojo.
lock.write_text(json.dumps({"pid": 999999}))
with C.cerrojo_agentes(d, espera=2):
    assert json.loads(lock.read_text())["pid"] == os.getpid()
COGER = ("import sys, time, coordinador as C\nfrom pathlib import Path\n"
         "with C.cerrojo_agentes(Path(sys.argv[1]), espera=5):\n    print('dentro', flush=True)\n    time.sleep(60)\n")
vivo = subprocess.Popen([sys.executable, "-c", COGER, str(d)], stdout=subprocess.PIPE, text=True)
try:
    assert vivo.stdout.readline().strip() == "dentro"
    t0 = time.monotonic()
    try:
        with C.cerrojo_agentes(d, espera=0.6):
            raise AssertionError("entró con el cerrojo ocupado")
    except TimeoutError as e:
        assert str(vivo.pid) in str(e), e
    assert time.monotonic() - t0 >= 0.5
finally:
    vivo.send_signal(signal.SIGKILL); vivo.wait()   # muere con el cerrojo cogido: no hay nada que retirar
t0 = time.monotonic()
with C.cerrojo_agentes(d, espera=2):
    assert time.monotonic() - t0 < 1.5
# Carrera: uno lo tiene y muere mientras ocho esperan; cada uno anota entrada y salida en un registro común.
registro = d / "registro.txt"; registro.write_text("")
CONTAR = ("import os, sys, time, coordinador as C\nfrom pathlib import Path\n"
          "for _ in range(3):\n"
          "    with C.cerrojo_agentes(Path(sys.argv[1]), espera=60):\n"
          "        open(sys.argv[2], 'a').write(f'in {os.getpid()}\\n'); time.sleep(0.03)\n"
          "        open(sys.argv[2], 'a').write(f'out {os.getpid()}\\n')\n")
vivo = subprocess.Popen([sys.executable, "-c", COGER, str(d)], stdout=subprocess.PIPE, text=True)
assert vivo.stdout.readline().strip() == "dentro"
hijos = [subprocess.Popen([sys.executable, "-c", CONTAR, str(d), str(registro)]) for _ in range(8)]
time.sleep(0.5)
vivo.send_signal(signal.SIGKILL); vivo.wait()
assert all(h.wait(timeout=120) == 0 for h in hijos)
eventos = registro.read_text().splitlines()
assert len(eventos) == 8 * 3 * 2, len(eventos)
for i in range(0, len(eventos), 2):  # siempre «in X» seguido de «out X»: nunca dos dentro a la vez
    a, b = eventos[i].split(), eventos[i + 1].split()
    assert a[0] == "in" and b[0] == "out" and a[1] == b[1], eventos[i:i + 2]
assert lock.exists()  # el archivo no se borra nunca
PY

# Sin ningún agente activo: el campo se queda con una sola opción que no es un agente, se vacía en todas las
# tarjetas y elegir un agente (desde una opción antigua que aún se ve en el móvil) se revierte con comentario.
cp proyectos/demo/config.json "$S.demo-ag.json"
# Justo antes de desactivarlos, Óscar elige claude en #NDO (Doing, etiqueta local): desactivar local no es un cambio
# de etiqueta, así que esa elección se revierte con su comentario (no se borra en silencio).
NDO=$NDO PYTHONPATH="$S.aglib" python3 -c "import os; from aglib import *; poner(int(os.environ['NDO']), Agente='claude')"
NDO=$NDO PYTHONPATH="$S.aglib" python3 -c "import os; from aglib import *; print(len(issue(estado(), int(os.environ['NDO']))['comments']))" > "$S.ndo-comentarios"
EQUIPO_IA_PROYECTO=demo python3 - <<'PY' || mal "no pude desactivar los agentes"
import json
import equipo as E
ruta = "proyectos/demo/config.json"; c = json.load(open(ruta))
for n in E.C.agentes_activos(E.cfg_proyecto("demo")["agentes"]):  # los agentes suelen venir de equipo.json
    c.setdefault("agentes", {}).setdefault(n, {})["activo"] = False
json.dump(c, open(ruta, "w"), indent=2)
assert not E.C.agentes_activos(E.cfg_proyecto("demo")["agentes"])
PY
python3 equipo.py demo agente > "$S.ag9.log" 2>&1 || true
NDO=$NDO ANTES=$(cat "$S.ndo-comentarios") PYTHONPATH="$S.aglib" python3 - <<'PY' && ok "elección hecha en Doing justo antes de desactivar al último agente: revertida con comentario" || { cat "$S.ag9.log"; mal "elección en Doing borrada sin comentario al desactivar los agentes"; }
import os
from aglib import *
n = int(os.environ["NDO"])
s = estado(); i = issue(s, n)
assert i["labels"] == ["agent:local"] and "### Agente\n\nlocal\n" in i["body"], (i["labels"], i["body"])
assert not tarjeta(s, n)["fields"].get("Agente"), tarjeta(s, n)   # sin agentes activos, el campo queda vacío
nuevos = i["comments"][int(os.environ["ANTES"]):]
assert len(nuevos) == 1 and "El agente sigue siendo `local`" in nuevos[0] and "`claude`" in nuevos[0] \
    and "la tarjeta está en Doing" in nuevos[0], nuevos
PY
NC=$NC PYTHONPATH="$S.aglib" python3 -c "import os; from aglib import *; poner(int(os.environ['NC']), Agente='claude')"
python3 equipo.py demo agente > "$S.ag10.log" 2>&1 || true
python3 equipo.py demo agente "$NC" claude > "$S.ag11.log" 2>&1 && R11=0 || R11=$?
cp "$S.demo-ag.json" proyectos/demo/config.json
NC=$NC R11=$R11 PYTHONPATH="$S.aglib" python3 - "$S.ag10.log" "$S.ag11.log" <<'PY' && ok "sin agentes activos: el campo no ofrece agentes y lo elegido se revierte con comentario" || { cat "$S.ag9.log" "$S.ag10.log" "$S.ag11.log"; mal "campo Agente con todos los agentes desactivados"; }
import os, sys
from aglib import *
n = int(os.environ["NC"])
s = estado(); p = proyecto(s)
campo = next(f for f in p.get("campos_extra", []) if f["name"] == "Agente")
assert [o["name"] for o in campo["options"]] == ["sin-agente-activo"], campo
assert all(not it["fields"].get("Agente") for it in p["items"].values()), [it["fields"] for it in p["items"].values()]
i = issue(s, n)
assert i["labels"] == ["agent:local"] and "### Agente\n\nlocal\n" in i["body"], (i["labels"], i["body"])
assert "El agente sigue siendo" in i["comments"][-1] and "`claude` no es un agente activo" in i["comments"][-1], i["comments"]
assert "1 revertido(s)" in open(sys.argv[1], encoding="utf-8").read()
assert os.environ["R11"] != "0" and "no es un agente activo" in open(sys.argv[2], encoding="utf-8").read()
PY
python3 equipo.py demo agente > "$S.ag12.log" 2>&1 || true
NB=$NB NC=$NC PYTHONPATH="$S.aglib" python3 - <<'PY' && ok "al reactivar los agentes, el campo vuelve a ofrecerlos y se rellena según la etiqueta" || { cat "$S.ag12.log"; mal "campo Agente tras reactivar los agentes"; }
import os
from aglib import *
s = estado(); p = proyecto(s)
campo = next(f for f in p.get("campos_extra", []) if f["name"] == "Agente")
assert "claude" in [o["name"] for o in campo["options"]] and "sin-agente-activo" not in [o["name"] for o in campo["options"]], campo
assert tarjeta(s, int(os.environ["NC"]))["fields"]["Agente"] == "local", tarjeta(s, int(os.environ["NC"]))
assert tarjeta(s, int(os.environ["NB"]))["fields"]["Agente"] == "local", tarjeta(s, int(os.environ["NB"]))
PY

PUERTO=8793
python3 equipo.py panel --puerto $PUERTO --no-abrir > "$S.panel-ag.log" 2>&1 &
PANEL=$!
for _ in $(seq 1 60); do curl -sf "http://127.0.0.1:$PUERTO/" | grep -F "<title>$NOMBRE_EQUIPO_HTML · Panel</title>" > /dev/null && break; sleep 0.5; done
TOKEN=$(curl -sf "http://127.0.0.1:$PUERTO/" | sed -n 's/.*const TOKEN = "\([^"]*\)".*/\1/p')
NA=$NA NB=$NB NC=$NC NDO=$NDO PUERTO=$PUERTO TOKEN=$TOKEN PYTHONPATH="$S.aglib" python3 - <<'PY' && ok "panel: agente en cada tarjeta (también Done), desplegable solo en Backlog/Planning/To Do; Doing e inactivo rechazados" || mal "panel: agente de las tarjetas"
import json, os, urllib.error, urllib.request
from aglib import *
base = f"http://127.0.0.1:{os.environ['PUERTO']}"
na, nb, nc, nd = (int(os.environ[k]) for k in ("NA", "NB", "NC", "NDO"))
poner(na, Estado="Done")   # una tarjeta terminada también muestra su agente (sin desplegable)
def demo():
    return {p["nombre"]: p for p in json.load(urllib.request.urlopen(base + "/api/estado?refrescar=1"))["proyectos"]}["demo"]
def cambiar(cuerpo):
    req = urllib.request.Request(base + "/api/proyecto/demo/agente", data=json.dumps(cuerpo).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Token": os.environ["TOKEN"]})
    try:
        r = urllib.request.urlopen(req); return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)
d = demo()
assert "codex" not in d["agentes_tablero"] and {"claude", "local"} <= set(d["agentes_tablero"]), d["agentes_tablero"]
for col, ts in d["tarjetas"].items():
    for t in ts:
        assert "agente" in t and t["agente_editable"] == (col in ("Backlog", "Planning", "To Do")), (col, t)
ts = {t["numero"]: t for g in d["tarjetas"].values() for t in g}
assert ts[nb]["agente"] == "local" and ts[nd]["agente"] == "local" and not ts[nd]["agente_editable"], (ts[nb], ts[nd])
assert na in {t["numero"] for t in d["tarjetas"].get("Done", [])} and ts[na]["agente"] == "local" \
    and not ts[na]["agente_editable"], ts.get(na)
codigo, r = cambiar({"numero": nb, "agente": "claude"})                     # Backlog: local → claude
assert codigo == 200 and r["ok"], (codigo, r)
s = estado(); i = issue(s, nb)
assert i["labels"] == ["agent:claude"] and "### Agente\n\nclaude\n" in i["body"], (i["labels"], i["body"])
assert tarjeta(s, nb)["fields"]["Agente"] == "claude" and any("desde el panel" in c.lower() for c in i["comments"]), i["comments"]
assert demo()["tarjetas"]["Backlog"] and {t["numero"]: t for t in demo()["tarjetas"]["Backlog"]}[nb]["agente"] == "claude"
antes = json.dumps(issue(estado(), nd))
codigo, r = cambiar({"numero": nd, "agente": "claude"})                     # Doing: no
assert codigo == 400 and not r["ok"] and "Doing" in r["error"], (codigo, r)
codigo, r = cambiar({"numero": nc, "agente": "codex"})                      # inactivo: no
assert codigo == 400 and not r["ok"] and "codex" in r["error"], (codigo, r)
assert json.dumps(issue(estado(), nd)) == antes and issue(estado(), nc)["labels"] == ["agent:local"]
codigo, r = cambiar({"numero": "x", "agente": "claude"})
assert codigo == 400, (codigo, r)
PY
kill $PANEL 2>/dev/null || true
python3 - <<'PY' && ok "HTML del desplegable de agente bien anidado (label/select/option/span)" || mal "HTML del desplegable de agente mal anidado"
import re
from html.parser import HTMLParser
VACIOS = {"br", "img", "input", "meta", "hr"}
class P(HTMLParser):
    """Todo abre y cierra en orden; anota dentro de qué elementos quedan el agente (class «ag») y el desplegable."""
    def __init__(s): super().__init__(); s.pila = []; s.vistos = set(); s.ag = []; s.sel = []
    def handle_starttag(s, t, a):
        if t in VACIOS: return
        s.vistos.add(t)
        clase = (dict(a).get("class") or "").split()[:1]
        if clase == ["ag"]: s.ag.append([x for x, _ in s.pila])
        if t == "select": s.sel.append([x for x, _ in s.pila])
        s.pila.append((t, clase))
    def handle_endtag(s, t):
        if t in VACIOS: return
        assert s.pila and s.pila.pop()[0] == t, (t, s.pila, s.getpos())
def saltar_expr(s, j):
    """s[j:] empieza por «${»: índice justo después de su «}» (las plantillas internas pueden tener llaves)."""
    prof, k = 1, j + 2
    while prof:
        assert k < len(s), "expresión ${ sin cerrar"
        if s[k] == "`":
            k = leer_plantilla(s, k)[1]
            continue
        prof += {"{": 1, "}": -1}.get(s[k], 0)
        k += 1
    return k
def leer_plantilla(s, i):
    """s[i] es «`»: (contenido, índice tras la «`» de cierre)."""
    j = i + 1
    while s[j] != "`":
        j = saltar_expr(s, j) if s.startswith("${", j) else j + 1
    return s[i + 1:j], j + 1
def expandir(txt, todo):
    """Quita los ${…}; con `todo`, los sustituye por sus plantillas internas pintadas (campos condicionales)."""
    out, i = [], 0
    while i < len(txt):
        if txt.startswith("${", i):
            fin = saltar_expr(txt, i)
            cuerpo, k = txt[i + 2:fin - 1], 0
            while todo and k < len(cuerpo):
                if cuerpo[k] == "`":
                    cont, k = leer_plantilla(cuerpo, k)
                    out.append(expandir(cont, todo))
                else:
                    k += 1
            i = fin
        else:
            out.append(txt[i]); i += 1
    return "".join(out)
h = open("panel.html", encoding="utf-8").read()
cuerpo = re.search(r"function htmlAgente\(p, t\) \{(.*?)\n\}", h, re.S).group(1)
opcion = re.search(r"map\(a => `(.*?)`\)", cuerpo, re.S).group(1)
ramas = re.findall(r"return `(.*?)`;", cuerpo, re.S)
assert len(ramas) == 2 and all("${opciones}" in r for r in ramas[1:]), ramas
fijo = ramas[0]                                        # Doing o después: texto
editable = ramas[1].replace("${opciones}", opcion * 2)  # Backlog, Planning, To Do: desplegable con sus opciones
dist = re.search(r"return `(.*?)`;", re.search(r"function htmlDistintivo\(t\) \{(.*?)\n\}", h, re.S).group(1),
                 re.S).group(1)
# La fila de la tarjeta (div.tarj) con el agente ya pintado (en sus dos formas), sin y con los campos condicionales:
# todo bien anidado y el agente (y su desplegable) como hijo directo de div.tarj, nunca dentro del enlace del título.
fila = re.search(r'activas\.map\(t => `(<div class="tarj">.*?</div>)`\)', h, re.S).group(1)
assert fila.count("${htmlAgente(p, t)}") == 1, fila
for rama, con_select in ((fijo, False), (editable, True)):
    for todo in (False, True):
        txt = fila.replace("${htmlAgente(p, t)}", rama).replace("${htmlDistintivo(t)}", dist)
        p = P(); p.feed(expandir(txt, todo)); p.close()
        assert not p.pila, (todo, p.pila)
        assert p.ag == [["div"]], (con_select, todo, p.ag)
        assert p.sel == ([["div", "label"]] if con_select else []), (todo, p.sel)
        if con_select:
            assert {"label", "select", "option", "a", "span"} <= p.vistos, p.vistos
# La lista pinta todas las columnas que devuelve la API (Done y PRO incluidas, y cualquier otra), con su agente.
lista = re.search(r"const LISTA = \[(.*?)\];", h).group(1)
assert [x.strip().strip('"') for x in lista.split(",")] == ["Testing / Review", "Doing", "To Do", "Planning", "Backlog",
                                                             "Done", "PRO"], lista
assert "LISTA.concat(Object.keys(p.tarjetas" in h and "columnas.flatMap(" in h
PY

