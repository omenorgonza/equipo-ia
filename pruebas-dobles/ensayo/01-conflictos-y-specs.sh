# Grupo 1 del ensayo: CI como juez con conflictos, commits ajenos, tareas de specs y tareas ya terminadas en la cola
# (secciones 4 ter a 4 quater ter, con la CI cancelada por `ensayo:completo` de la #259).

echo "== 4 ter. PR con conflictos con la base: bloqueo inmediato → reintento desde la base actualizada → verde"
N1=$(nueva_tarea_ci docs/conflicto.md)
[ -n "$N1" ] && ok "tarea con conflicto creada (#$N1)" || mal "no se creó la tarea con conflicto"
python3 equipo.py demo una-vez --detener-tras worktree > "$S.conf0.log" 2>&1 || true
subir_a main docs/conflicto.md "# Versión que llegó antes a main"   # main avanza y choca con lo que hará el agente
reiniciar_llamadas
python3 equipo.py demo una-vez > "$S.conf1.log" 2>&1 || true
grep -q "PR con conflictos con main" "$S.conf1.log" && ! grep -q "no terminó a tiempo" "$S.conf1.log" \
  && ok "PR con conflictos bloqueada sin esperar al timeout" || { cat "$S.conf1.log"; mal "PR con conflictos no bloqueada"; }
N1="$N1" python3 - <<'PY' && ok "bloqueo en menos de dos consultas, con causa, archivos y recuperación" || mal "bloqueo por conflictos incompleto"
import json, os
n = os.environ["N1"]; s = json.load(open(os.environ["FAKE_GH_STATE"]))
pr = [p for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["head"].endswith(f"/issue-{n}")][0]
vistas = [c for c in s["calls"] if c == f"pr view {pr['number']}"]
assert 1 <= len(vistas) < 2, s["calls"]
p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
it = [it for it in p["items"].values() if s["issues"].get(it.get("issue", ""), {}).get("number") == int(n)][0]
b = it["fields"].get("Bloqueo") or ""
assert "PR con conflictos con main" in b and "docs/conflicto.md" in b and f"reanudar {n} --desde agente" in b, b
assert "Reintentar con el agente" in b, b
PY
python3 equipo.py demo reanudar "$N1" --desde agente > /dev/null
python3 equipo.py demo una-vez > "$S.conf2.log" 2>&1 || true
grep -q "CI en verde" "$S.conf2.log" && ok "reintento tras conflictos y CI en verde" || { cat "$S.conf2.log"; mal "reintento tras conflictos"; }
grep -q "conflictos con \`main\`" "proyectos/demo/estado/prompts/issue-$N1.md" \
  && grep -A1 "^Archivos en conflicto:" "proyectos/demo/estado/prompts/issue-$N1.md" | grep -q "^- docs/conflicto.md" \
  && ok "el agente recibió los archivos en conflicto" || mal "archivos en conflicto en el prompt"
git -C "$REM" merge-base --is-ancestor main "agente/local/issue-$N1" \
  && ok "la rama de la PR parte de main actualizada" || mal "la rama no parte de main actualizada"

echo "== 4 quater. Commits ajenos en la rama de la PR: cuenta la CI del HEAD remoto; reanudar --desde ci trae la rama"
N2=$(nueva_tarea_ci docs/ajeno.md)
[ -n "$N2" ] && ok "tarea con commit ajeno creada (#$N2)" || mal "no se creó la tarea con commit ajeno"
python3 equipo.py demo una-vez --detener-tras pr > "$S.ajeno0.log" 2>&1 || true
N2="$N2" python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
for p in s["prs"]:
    if p["repo"] == "oscar/demo-app" and p["head"].endswith(f"/issue-{os.environ['N2']}"):
        p["commit_ajeno"] = True  # fake_gh lo sube a la rama en la primera consulta de la espera de la CI
json.dump(s, open(st, "w"))
PY
python3 equipo.py demo una-vez > "$S.ajeno1.log" 2>&1 || true
grep -q "commits nuevos" "$S.ajeno1.log" && grep -q "CI en verde" "$S.ajeno1.log" \
  && ok "commit ajeno durante la espera: cuenta su CI (verde → revisión)" || { cat "$S.ajeno1.log"; mal "commit ajeno durante la espera"; }
N2="$N2" python3 - <<'PY' && ok "la CI contada es la del commit ajeno" || mal "no se registró la CI del commit ajeno"
import json, os
s = json.load(open(os.environ["FAKE_GH_STATE"]))
pr = [p for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["head"].endswith(f"/issue-{os.environ['N2']}")][0]
assert pr.get("commits_ajenos") and not pr["draft"], pr
PY
subir_a "agente/local/issue-$N2" docs/ajeno.md "# Retoque del TL"
python3 equipo.py demo reanudar "$N2" --desde ci > /dev/null
python3 equipo.py demo una-vez > "$S.ajeno2.log" 2>&1 || true
grep -q "CI en verde" "$S.ajeno2.log" && ok "reanudar --desde ci y CI en verde" || { cat "$S.ajeno2.log"; mal "reanudar --desde ci"; }
[ "$(git -C "proyectos/demo/worktrees/issue-$N2" rev-parse HEAD)" = "$(git -C "$REM" rev-parse "agente/local/issue-$N2")" ] \
  && grep -q "Retoque del TL" "proyectos/demo/worktrees/issue-$N2/docs/ajeno.md" \
  && ok "reanudar --desde ci trajo la rama remota al worktree" || mal "el worktree no tiene la rama remota"

echo "== 4 quater bis. Tarea de specs (#12): la casilla de specs/*/tasks.md se marca en el commit de la tarea"
subir_a main specs/001-hogar/tasks.md $'# Tareas\n\n- [ ] T0160 Casi el mismo ID\n- [ ] T016 Crear el hogar\n- [ ] T017 Invitar a la familia\n- [x] T015 Ya hecha'
nueva_tarea_specs() {  # nueva_tarea_specs <archivo> <prueba> [más opciones] → número de la issue
  local f=$1 prueba=$2; shift 2
  python3 equipo.py demo tablero nueva "Tarea $f" --agente local --objetivo "Crea el archivo $f con un título. ${EXTRA:-}" \
    --archivo "$f" --criterio "existe $f" --prueba "$prueba" --todo "$@" | sed -n 's/^#\([0-9]*\) creada.*/\1/p'
}
python3 - <<'PY'
import json
ruta = "proyectos/demo/config.json"; c = json.load(open(ruta))
c.setdefault("pruebas", {})["docs-tarea"] = ["{python}", "-c", "import glob,sys; sys.exit(0 if glob.glob('docs/*.md') else 1)"]
# G: la prueba exige el tasks.md que irá en el commit (el de la base), no la reescritura del agente que se descarta
c["pruebas"]["specs-base"] = ["{python}", "-c", "import sys; t = open('specs/003-pruebas/tasks.md').read(); "
                              "sys.exit(0 if '- [ ] T017 Invitar' in t and 'reescrito' not in t else 1)"]
json.dump(c, open(ruta, "w"), indent=2)
PY
python3 equipo.py demo tablero nueva "Specs mal escrita" --specs "specs/../tasks.md#T1" > "$S.specs0.log" 2>&1 \
  && mal "tablero.py nueva aceptó un --specs sin el formato specs/<carpeta>/tasks.md#<ID>" \
  || { grep -q "specs/<carpeta>/tasks.md#<ID>" "$S.specs0.log" && ok "tablero.py nueva rechaza un --specs mal formado" \
       || { cat "$S.specs0.log"; mal "--specs mal formado sin el mensaje esperado"; }; }
# A: prueba local → la casilla entra en el commit de la tarea. B: sin la sección. C: ID ausente (juez CI).
NSA=$(nueva_tarea_specs docs/specs-a.md docs-tarea --specs specs/001-hogar/tasks.md#T016)
python3 equipo.py demo una-vez > "$S.specs1.log" 2>&1 || true
NSB=$(nueva_tarea_specs docs/specs-b.md ci)
python3 equipo.py demo una-vez > "$S.specs2.log" 2>&1 || true
NSC=$(nueva_tarea_specs docs/specs-c.md ci --specs specs/001-hogar/tasks.md#T999)
python3 equipo.py demo una-vez > "$S.specs3.log" 2>&1 || true
# D: juez CI en verde → la casilla va en un commit propio, tras la CI. F: el agente reescribe tasks.md (permitido)
NSD=$(nueva_tarea_specs docs/specs-d.md ci --specs specs/001-hogar/tasks.md#T017)
python3 equipo.py demo una-vez > "$S.specs4.log" 2>&1 || true
#    (carpeta propia: con specs/001-hogar esperaría en la cola de solapes tras las PR de A y D, que ya lo tocan)
subir_a main specs/002-fondo/tasks.md $'# Tareas\n\n- [ ] T016 Crear el hogar\n- [ ] T017 Invitar a la familia'
NSF=$(EXTRA="[COLA:specs/002-fondo/tasks.md=reescrito]" nueva_tarea_specs docs/specs-f.md docs-tarea \
  --archivo 'specs/002-*/tasks.md' --specs specs/002-fondo/tasks.md#T016)
python3 equipo.py demo una-vez > "$S.specs5.log" 2>&1 || true
[ -n "$NSA" ] && [ -n "$NSB" ] && [ -n "$NSC" ] && [ -n "$NSD" ] && [ -n "$NSF" ] \
  && grep -q "#$NSA: PR " "$S.specs1.log" && grep -q "CI en verde" "$S.specs2.log" && grep -q "CI en verde" "$S.specs3.log" \
  && grep -q "#$NSD: tarea de specs specs/001-hogar/tasks.md#T017: marcada" "$S.specs4.log" && grep -q "#$NSF: PR " "$S.specs5.log" \
  && ok "tareas con y sin «Tarea de specs» llegan a revisión (#$NSA, #$NSB, #$NSC, #$NSD, #$NSF)" \
  || { cat "$S.specs1.log" "$S.specs2.log" "$S.specs3.log" "$S.specs4.log" "$S.specs5.log"; mal "tareas con «Tarea de specs»"; }
NSA="$NSA" NSB="$NSB" NSC="$NSC" NSD="$NSD" NSF="$NSF" REM="$REM" python3 - <<'PY' && ok "con la sección: el commit marca - [x] y nada más en tasks.md (aunque el agente lo edite); con juez CI, en un commit propio tras la CI en verde; sin ella, como siempre; ID ausente: aviso en la PR sin bloquear" \
  || mal "Tarea de specs: casilla, alcance o aviso en la PR"
import json, os, subprocess
rem, t = os.environ["REM"], "specs/001-hogar/tasks.md"
git = lambda *a: subprocess.run(["git", "-C", rem, *a], capture_output=True, text=True, check=True).stdout
s = json.load(open(os.environ["FAKE_GH_STATE"]))
def datos(var):
    n = os.environ[var]; rama = f"agente/local/issue-{n}"
    pr = [p for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["head"].endswith(f"/issue-{n}")]
    assert len(pr) == 1, pr
    p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
    campos = next(it["fields"] for it in p["items"].values() if it.get("issue") == f"oscar/demo-app#{n}")
    assert not campos.get("Bloqueo"), campos
    return rama, pr[0]["body"], s["issues"][f"oscar/demo-app#{n}"]["body"]
def solo_casilla(commit, ident, texto):
    cambios = [l for l in git("show", "--format=", "-U0", commit, "--", t).splitlines()
               if l[:1] in "+-" and not l.startswith(("+++", "---"))]
    assert cambios == [f"-- [ ] {ident} {texto}", f"+- [x] {ident} {texto}"], cambios
def commits_de(rama):  # del más antiguo (el de la tarea) al más reciente
    return git("log", "--reverse", "--format=%H", f"main..{rama}").split()
# A: con la sección y prueba local. El commit de la tarea lleva su archivo y la casilla; nada más cambia en tasks.md.
rama, cuerpo, issue = datos("NSA")
assert "### Tarea de specs\n\nspecs/001-hogar/tasks.md#T016\n" in issue, issue
commits = commits_de(rama)
assert sorted(git("show", "--format=", "--name-only", commits[0]).split()) == ["docs/specs-a.md", t], commits
solo_casilla(commits[0], "T016", "Crear el hogar")
assert git("diff", "--name-only", f"{commits[0]}..{rama}", "--", t) == "", "otro commit toca tasks.md"
final = git("show", f"{rama}:{t}")
assert "- [ ] T0160 Casi el mismo ID" in final and "- [ ] T017 Invitar" in final and "- [x] T015 Ya hecha" in final, final
assert "### Tarea de specs" in cuerpo and "Casilla `specs/001-hogar/tasks.md#T016` marcada en este commit" in cuerpo, cuerpo
# el worktree queda igual que el commit: la casilla marcada y sin un cambio local que la revierta
wt = f"proyectos/demo/worktrees/issue-{os.environ['NSA']}"
assert open(f"{wt}/{t}", encoding="utf-8").read() == final, open(f"{wt}/{t}").read()
assert subprocess.run(["git", "-C", wt, "status", "--porcelain", "--", t], capture_output=True, text=True,
                      check=True).stdout == ""
# B: sin la sección. tasks.md intacto y la PR sin la sección.
rama, cuerpo, issue = datos("NSB")
assert "Tarea de specs" not in issue and "Tarea de specs" not in cuerpo, (issue, cuerpo)
assert git("diff", "--name-only", f"main...{rama}").split() == ["docs/specs-b.md"]
# C: ID que no está en tasks.md. La tarea sigue (PR y revisión) y la PR lo avisa.
rama, cuerpo, issue = datos("NSC")
assert git("diff", "--name-only", f"main...{rama}").split() == ["docs/specs-c.md"]
assert "no hay ninguna línea `- [ ] T999` en `specs/001-hogar/tasks.md`" in cuerpo, cuerpo
# D: juez CI. El commit de la tarea que juzga la CI no lleva la casilla; el último commit, solo la casilla.
rama, cuerpo, issue = datos("NSD")
commits = commits_de(rama)
assert t not in git("show", "--format=", "--name-only", commits[0]).split(), commits
assert git("show", "--format=", "--name-only", commits[-1]).split() == [t], commits
solo_casilla(commits[-1], "T017", "Invitar a la familia")
assert sorted(git("diff", "--name-only", f"main...{rama}").split()) == ["docs/specs-d.md", t]
assert "Casilla `specs/001-hogar/tasks.md#T017` marcada en el commit" in cuerpo and "con la CI en verde" in cuerpo, cuerpo
assert "se marcará" not in cuerpo, cuerpo
# F: «Archivos permitidos» cubre tasks.md y el agente lo reescribe: solo entra la casilla y la PR lo avisa.
rama, cuerpo, issue = datos("NSF")
commits = commits_de(rama)
t = "specs/002-fondo/tasks.md"
assert sorted(git("show", "--format=", "--name-only", commits[0]).split()) == ["docs/specs-f.md", t], commits
solo_casilla(commits[0], "T016", "Crear el hogar")
assert git("diff", "--name-only", f"{commits[0]}..{rama}", "--", t) == "", "otro commit toca tasks.md"
assert git("show", f"{rama}:{t}").endswith("- [x] T016 Crear el hogar\n- [ ] T017 Invitar a la familia\n")
assert "reescrito" not in git("show", f"{rama}:{t}")
assert "esos cambios se han descartado" in cuerpo, cuerpo
PY
# G: el agente reescribe tasks.md (permitido) y la prueba local lee tasks.md. Las pruebas deben correr sobre el
#    tasks.md que lleva el commit (la base; luego solo cambia la casilla), no sobre la edición que se descarta: si
#    corrieran sobre la reescritura, la prueba fallaría aquí (y una prueba que la diera por buena aprobaría un commit
#    que no la contiene).
subir_a main specs/003-pruebas/tasks.md $'# Tareas\n\n- [ ] T016 Crear el hogar\n- [ ] T017 Invitar a la familia'
NSG=$(EXTRA="[COLA:specs/003-pruebas/tasks.md=reescrito]" nueva_tarea_specs docs/specs-g.md specs-base \
  --archivo 'specs/003-*/tasks.md' --specs specs/003-pruebas/tasks.md#T016)
python3 equipo.py demo una-vez > "$S.specs8.log" 2>&1 || true
[ -n "$NSG" ] && grep -q "#$NSG: PR " "$S.specs8.log" && NSG="$NSG" REM="$REM" python3 - <<'PY' \
  && ok "las pruebas locales ven el tasks.md del commit (sin la edición descartada del agente) y el commit marca solo la casilla" \
  || { cat "$S.specs8.log"; mal "Tarea de specs: las pruebas corrieron sobre un tasks.md distinto del que se publica"; }
import json, os, subprocess
n = os.environ["NSG"]; rama = f"agente/local/issue-{n}"; t = "specs/003-pruebas/tasks.md"
git = lambda *a: subprocess.run(["git", "-C", os.environ["REM"], *a], capture_output=True, text=True, check=True).stdout
s = json.load(open(os.environ["FAKE_GH_STATE"]))
pr = [p for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["head"].endswith(f"/issue-{n}")]
assert len(pr) == 1, pr
assert sorted(git("diff", "--name-only", f"main...{rama}").split()) == ["docs/specs-g.md", t]
assert git("show", f"{rama}:{t}") == "# Tareas\n\n- [x] T016 Crear el hogar\n- [ ] T017 Invitar a la familia\n", git("show", f"{rama}:{t}")
assert "esos cambios se han descartado" in pr[0]["body"], pr[0]["body"]
PY
# E: juez CI en rojo. El commit que se sube a la PR borrador no lleva la casilla, y sigue sin llevarla tras el fallo.
python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st)); s["ci"]["oscar/demo-app"] = "failure"; json.dump(s, open(st, "w"))
PY
NSE=$(nueva_tarea_specs docs/specs-e.md ci --specs specs/001-hogar/tasks.md#T017)
python3 equipo.py demo una-vez > "$S.specs6.log" 2>&1 || true
python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st)); s["ci"]["oscar/demo-app"] = "success"; json.dump(s, open(st, "w"))
PY
NSE="$NSE" REM="$REM" python3 - <<'PY' && ok "juez CI en rojo: la PR borrador no lleva la casilla marcada y avisa de que se marcará con la CI en verde" \
  || { cat "$S.specs6.log"; mal "Tarea de specs con la CI en rojo"; }
import json, os, subprocess
n = os.environ["NSE"]; rama = f"agente/local/issue-{n}"; t = "specs/001-hogar/tasks.md"
git = lambda *a: subprocess.run(["git", "-C", os.environ["REM"], *a], capture_output=True, text=True, check=True).stdout
s = json.load(open(os.environ["FAKE_GH_STATE"]))
pr = [p for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["head"].endswith(f"/issue-{n}")]
assert len(pr) == 1, pr
assert git("diff", "--name-only", f"main...{rama}").split() == ["docs/specs-e.md"]
assert "- [ ] T017 Invitar a la familia" in git("show", f"{rama}:{t}")
assert "se marcará en un commit propio cuando la CI esté en verde" in pr[0]["body"], pr[0]["body"]
PY
grep -q "CI en rojo" "$S.specs6.log" && ok "juez CI en rojo con «Tarea de specs»: la tarea se bloquea como siempre" \
  || { cat "$S.specs6.log"; mal "la CI en rojo no bloqueó la tarea con «Tarea de specs»"; }
# …y con la CI ya en verde, `reanudar --desde ci` la lleva a revisión con la casilla en su commit propio
python3 equipo.py demo reanudar "$NSE" --desde ci > /dev/null
python3 equipo.py demo una-vez > "$S.specs7.log" 2>&1 || true
NSE="$NSE" REM="$REM" python3 - <<'PY' && ok "tras la CI en verde, la casilla de la tarea antes en rojo entra en un commit propio" \
  || { cat "$S.specs7.log"; mal "Tarea de specs tras reanudar con la CI en verde"; }
import json, os, subprocess
n = os.environ["NSE"]; rama = f"agente/local/issue-{n}"; t = "specs/001-hogar/tasks.md"
git = lambda *a: subprocess.run(["git", "-C", os.environ["REM"], *a], capture_output=True, text=True, check=True).stdout
s = json.load(open(os.environ["FAKE_GH_STATE"]))
pr = [p for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["head"].endswith(f"/issue-{n}")][0]
ultimo = git("log", "-1", "--format=%H", rama).strip()
assert git("show", "--format=", "--name-only", ultimo).split() == [t]
assert "- [x] T017 Invitar a la familia" in git("show", f"{rama}:{t}")
assert sorted(git("diff", "--name-only", f"main...{rama}").split()) == ["docs/specs-e.md", t]
assert "Casilla `specs/001-hogar/tasks.md#T017` marcada en el commit" in pr["body"] and not pr["draft"], pr
PY
python3 - <<'PY' && ok "marcar_casilla: solo el ID exacto, conserva CRLF; destino_specs rechaza rutas fuera de specs/<carpeta>/" \
  || mal "marcar_casilla / destino_specs"
import os, sys
sys.argv = ["coordinador.py"]
os.environ["EQUIPO_IA_PROYECTO"] = "demo"
import coordinador as C
assert C.marcar_casilla("- [ ] T1 a\r\n- [ ] T10 b\r\n", "T1") == ("- [x] T1 a\r\n- [ ] T10 b\r\n", "marcada")
assert C.marcar_casilla("  * [ ] T2: dos\n", "T2") == ("  * [x] T2: dos\n", "marcada")
assert C.marcar_casilla("- [X] T3\n", "T3")[1] == "ya-marcada" and C.marcar_casilla("- [ ] T30\n", "T3")[1] == "no-encontrada"
assert C.destino_specs("specs/001-hogar/tasks.md#T016") == ("specs/001-hogar/tasks.md", "T016")
for malo in ("specs/../tasks.md#T1", "specs/a/b/tasks.md#T1", "/specs/a/tasks.md#T1", "specs/a/tasks.md", "specs/a/otro.md#T1",
             "specs/a/tasks.md#T1 extra", ""):
    assert C.destino_specs(malo) is None, malo
assert C.parsear_issue("### Objetivo\n\nx\n")["specs"] == ""
assert C.parsear_issue("### Tarea de specs\n\n_No response_\n")["specs"] == ""
assert C.parsear_issue("### Tarea de specs\n\n`specs/a/tasks.md#T9`\n")["specs"] == "specs/a/tasks.md#T9"
assert C.seccion_specs(None) == ""
# el punto interior forma parte del ID (RE_SPECS lo admite): T016 no casa con T016.1, pero sí con «T016. Crear…»;
# un ID no puede terminar en punto, así que «T016.» nunca es otro ID que se confunda con T016
assert C.marcar_casilla("- [ ] T016.1 Crear el hogar\n", "T016") == ("- [ ] T016.1 Crear el hogar\n", "no-encontrada")
assert C.marcar_casilla("- [ ] T016.1 a\n- [ ] T016. b\n", "T016") == ("- [ ] T016.1 a\n- [x] T016. b\n", "marcada")
assert C.marcar_casilla("- [ ] T016.1 a\n", "T016.1")[1] == "marcada"
assert C.marcar_casilla("- [ ] T016..1 a\n", "T016")[1] == "no-encontrada"
for malo in ("specs/a/tasks.md#T016.", "specs/a/tasks.md#T016..", "specs/a/tasks.md#."):
    assert C.destino_specs(malo) is None, malo
assert C.destino_specs("specs/a/tasks.md#T016.1") == ("specs/a/tasks.md", "T016.1")
assert C.destino_specs("specs/a/tasks.md#T-1_b") == ("specs/a/tasks.md", "T-1_b")
PY
python3 - <<'PY' && ok "marcar_specs: parte de la base (ni las ediciones del agente ni el git add de las pruebas entran, y se avisa), aplaza la casilla con juez CI, deja el worktree igual que el commit, respeta bytes no UTF-8 y el modo; el bit ejecutable cuenta como fuera de alcance" \
  || mal "marcar_specs / _solo_casilla_specs: índice, codificación o modo"
import os, subprocess, sys, tempfile
from pathlib import Path
sys.argv = ["coordinador.py"]
os.environ["EQUIPO_IA_PROYECTO"] = "demo"
import coordinador as C
wt = Path(tempfile.mkdtemp())
g = lambda *a: subprocess.run(["git", *a], cwd=wt, check=True, capture_output=True).stdout
g("init", "-q"); g("config", "user.email", "e@x"); g("config", "user.name", "e"); g("config", "core.fileMode", "true")
t = wt / "specs/001-hogar/tasks.md"; t.parent.mkdir(parents=True)
original = "# Tareas\r\n- [ ] T016 Revisar el salón\r\n- [ ] T017 Otra\r\n".encode("cp1252")
t.write_bytes(original); g("add", "-A"); g("commit", "-qm", "base")
base = g("rev-parse", "HEAD").decode().strip()
P = object.__new__(C.Procesador); P.cfg = {"git_bin": ["git"]}
datos = {"specs": "specs/001-hogar/tasks.md#T016"}
# 1) codificación: solo cambia el espacio de la casilla; la «ó» en cp1252 (0xF3) sigue igual. El worktree queda
#    igual que el índice (y que el commit): sin cambios locales que reviertan la casilla
r = P.marcar_specs(12, wt, datos, base, base, P.entrada_specs(wt, datos))
assert r["resultado"] == "marcada" and not r.get("descartados"), r
esperado = original.replace(b"- [ ] T016", b"- [x] T016")
assert g("show", ":specs/001-hogar/tasks.md") == esperado, g("show", ":specs/001-hogar/tasks.md")
assert t.read_bytes() == esperado, t.read_bytes()
assert g("diff", "--", "specs/001-hogar/tasks.md") == b""
g("commit", "-qm", "tarea"); assert g("status", "--porcelain") == b"", g("status", "--porcelain")
# 2) una prueba que reescribe tasks.md y lo añade con `git add` tras la validación: su cambio no entra en el índice
g("reset", "-q", "--hard", base)
entrada = P.entrada_specs(wt, datos)  # instantánea del índice validado, antes de las pruebas
t.write_bytes(original + b"- [ ] T099 la prueba\r\n"); g("add", "--", "specs/001-hogar/tasks.md")
r = P.marcar_specs(12, wt, datos, base, base, entrada)
assert r["resultado"] == "marcada" and not r.get("descartados"), r
assert g("show", ":specs/001-hogar/tasks.md") == esperado and b"T099" not in g("show", ":specs/001-hogar/tasks.md")
assert t.read_bytes() == esperado
# 2 bis) igual, con un ID ausente: la versión de la prueba también sale del índice
g("reset", "-q", "--hard", base)
d999 = {"specs": "specs/001-hogar/tasks.md#T999"}
entrada = P.entrada_specs(wt, d999)
t.write_bytes(original + b"- [ ] T099 la prueba\r\n"); g("add", "--", "specs/001-hogar/tasks.md")
assert P.marcar_specs(12, wt, d999, base, base, entrada)["resultado"] == "no-encontrada"
assert g("show", ":specs/001-hogar/tasks.md") == original
# 2 ter) tasks.md en «Archivos permitidos» y el agente edita T017: su cambio no entra (solo la casilla) y se avisa
g("reset", "-q", "--hard", base)
t.write_bytes(original.replace(b"T017 Otra", b"T017 Otra editada")); g("add", "-A")
r = P.marcar_specs(12, wt, datos, base, base, P.entrada_specs(wt, datos))
assert r["resultado"] == "marcada" and r.get("descartados"), r
assert g("show", ":specs/001-hogar/tasks.md") == esperado and t.read_bytes() == esperado
assert "esos cambios se han descartado" in C.seccion_specs(r), C.seccion_specs(r)
# 2 quater) si el agente solo marcó la casilla, no hay nada que descartar
g("reset", "-q", "--hard", base)
t.write_bytes(esperado); g("add", "-A")
r = P.marcar_specs(12, wt, datos, base, base, P.entrada_specs(wt, datos))
assert r["resultado"] == "marcada" and not r.get("descartados"), r
# 2 quinquies) juez CI: antes de la CI no se marca; tasks.md vuelve a la base (también la casilla del agente)
r = P.marcar_specs(12, wt, datos, base, base, P.entrada_specs(wt, datos), marcar=False)
assert r["resultado"] == "pendiente-ci", r
assert g("show", ":specs/001-hogar/tasks.md") == original and t.read_bytes() == original
assert "se marcará en un commit propio" in C.seccion_specs(r)
# 2 sexies) antes de las pruebas, _restaurar_specs deja índice y worktree como en la base: las pruebas ven el tasks.md
#    del commit (y marcar_specs aún detecta el descarte con la instantánea tomada antes)
g("reset", "-q", "--hard", base)
t.write_bytes(original.replace(b"T017 Otra", b"T017 Otra editada")); g("add", "-A")
entrada = P.entrada_specs(wt, datos)
assert P._restaurar_specs(wt, "specs/001-hogar/tasks.md", base)
assert t.read_bytes() == original and g("show", ":specs/001-hogar/tasks.md") == original
r = P.marcar_specs(12, wt, datos, base, base, entrada)
assert r["resultado"] == "marcada" and r.get("descartados") and t.read_bytes() == esperado, r
#    si tasks.md no está en la base, también sale del worktree (no entrará en el commit)
g("reset", "-q", "--hard", base)
otro = wt / "specs/002-nuevo/tasks.md"; otro.parent.mkdir(parents=True); otro.write_bytes(b"- [ ] T1 x\n"); g("add", "-A")
P._restaurar_specs(wt, "specs/002-nuevo/tasks.md", base)
assert not otro.exists() and g("ls-files", "--", "specs/002-nuevo") == b""
# 3) _solo_casilla_specs: la casilla sola vale; casilla + bit ejecutable, no
g("reset", "-q", "--hard", base)
t.write_bytes(esperado)
assert P._solo_casilla_specs(wt, base, datos, "specs/001-hogar/tasks.md")
os.chmod(t, 0o755)
if g("diff", "--raw", base).split()[1:2] == [b"100755"]:  # el sistema de archivos registra el bit
    assert not P._solo_casilla_specs(wt, base, datos, "specs/001-hogar/tasks.md")
os.chmod(t, 0o644)
# 4) T016.1 no es T016: no se marca y el resultado es el aviso de ID ausente
g("reset", "-q", "--hard", base)
t.write_bytes(b"- [ ] T016.1 Crear el hogar\n"); g("add", "-A"); g("commit", "-qm", "base T016.1")
base2 = g("rev-parse", "HEAD").decode().strip()
assert P.marcar_specs(12, wt, datos, base2, base2, P.entrada_specs(wt, datos))["resultado"] == "no-encontrada"
assert g("show", ":specs/001-hogar/tasks.md") == b"- [ ] T016.1 Crear el hogar\n"
PY

echo "== 4 quater bis². #259: «ensayo:completo» lanza dos ejecuciones; la cancelada no deja la tarea «CI en rojo»"
# Como en GitHub: la PR abre una ejecución (100) y la etiqueta otra (101); la concurrencia cancela la 100, cuyo juez
# final sale FAILURE. Un envoltorio del GitHub simulado lo reproduce (fake_gh no implementa etiquetas ni runs/<id>).
cat > "$S.gh-259.py" <<'PY'
import json, os, subprocess, sys
a, st = sys.argv[1:], os.environ["FAKE_GH_STATE"]
def ejec(run, conclusion, status="COMPLETED"):
    return {"name": "pruebas", "status": status, "conclusion": conclusion, "startedAt": f"2026-12-14T10:00:0{run % 10}Z",
            "detailsUrl": f"https://github.com/oscar/demo-app/actions/runs/{run}/job/1"}
s = json.load(open(st))
p = next((p for p in s["prs"] if p.get("e259")), None)
if a[:3] == ["api", "-X", "POST"] and a[3].endswith("/labels") and a[-1] == "labels[]=ensayo:completo":
    p = next(p for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["number"] == int(a[3].split("/")[-2]))
    p["e259"] = {"vistas": 0, "en_curso": 0}  # la cancelada, detrás en el rollup: la última no es la que cuenta
    p["checks"] = [ejec(101, "", "IN_PROGRESS"), ejec(100, "FAILURE")]
    json.dump(s, open(st, "w")); print("[]"); sys.exit(0)
if p and a[:1] == ["api"] and "/actions/runs/10" in a[-1]:
    fin = a[-1].endswith("/100") or p["checks"][0]["status"] == "COMPLETED"
    print(json.dumps({"status": "completed" if fin else "in_progress",
                      "conclusion": ("cancelled" if a[-1].endswith("/100") else "success") if fin else None}))
    sys.exit(0)
if p and a[:2] == ["pr", "view"] and a[2] == str(p["number"]) and "headRefOid,statusCheckRollup" in a:
    p["e259"]["vistas"] += 1
    if p["e259"]["vistas"] >= 3:  # la 101 termina en verde a la tercera consulta
        p["checks"][0] = ejec(101, "SUCCESS")
    else:
        p["e259"]["en_curso"] += 1
    json.dump(s, open(st, "w"))
sys.exit(subprocess.call([sys.executable, os.environ["ENSAYO_FAKE_GH"]] + a))
PY
export ENSAYO_FAKE_GH="$PWD/pruebas-dobles/fake_gh.py"
N259=$(python3 equipo.py demo tablero nueva "Tarea docs/cancelada.md" --agente local --prioridad P0 \
  --objetivo "Crea el archivo docs/cancelada.md con un título." --archivo docs/cancelada.md \
  --criterio "existe docs/cancelada.md" --prueba ci --todo | num_de)
[ -n "$N259" ] && ok "#259: tarea suelta creada (#$N259)" || mal "#259: no se creó la tarea"
cp proyectos/demo/config.json "$S.demo-259.bak"
python3 - "$S.gh-259.py" <<'PY'
import json, os, sys
r = "proyectos/demo/config.json"; c = json.load(open(r)); c["gh_bin"] = ["python3", sys.argv[1]]
json.dump(c, open(r, "w"), indent=2)
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
s["ci_259"] = s["ci"].pop("oscar/demo-app", None)  # sin CI global: cuentan los checks de la PR
json.dump(s, open(st, "w"))
PY
python3 equipo.py demo una-vez > "$S.c259.log" 2>&1 || true
cp "$S.demo-259.bak" proyectos/demo/config.json  # deja el GitHub simulado como estaba
python3 -c "
import json, os; st = os.environ['FAKE_GH_STATE']; s = json.load(open(st))
s['ci']['oscar/demo-app'] = s.pop('ci_259'); json.dump(s, open(st, 'w'))"
N259="$N259" LOG259="$S.c259.log" python3 - <<'PY' && ok "#259: con «ensayo:completo», la ejecución cancelada en rojo deja la CI pendiente hasta que la nueva sale en verde" \
  || { cat "$S.c259.log"; mal "#259: la ejecución cancelada bloqueó la tarea"; }
import json, os
s = json.load(open(os.environ["FAKE_GH_STATE"])); n = os.environ["N259"]
p = next(p for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["head"].endswith(f"/issue-{n}"))
assert p.get("e259"), "la PR no recibió «ensayo:completo»"
assert p["e259"]["en_curso"] >= 2 and p["e259"]["vistas"] >= 3, p["e259"]  # esperó con la cancelada ya en rojo
log = open(os.environ["LOG259"], encoding="utf-8").read()
assert f"#{n}: CI en verde" in log and "CI en rojo" not in log, log[-2000:]
assert f"PR #{p['number']} con «ensayo:completo»" in log, log[-2000:]
tab = next(t for t in s["projects"].values() if t["title"] == os.environ["TITULO_TABLERO_DEMO"])
it = next(it for it in tab["items"].values() if it.get("issue") == f"oscar/demo-app#{n}")
assert "CI en rojo" not in (it["fields"].get("Bloqueo") or ""), it["fields"]
PY

echo "== 4 quater ter. Cola (#229): no se reprocesa una tarea ya integrada o con la issue cerrada; cerrojos de git"
# Una tarea con `reanudar` en cola puede quedarse vieja antes de que el coordinador la coja: Óscar integra su PR o
# cierra la issue a mano. Justo antes de retomarla, el coordinador pregunta a GitHub y, si ya está terminada, su
# tarjeta pasa a Done (o se queda allí) sin poner la rama al día, sin comentar conflictos y sin volver a To Do.
nueva_229() {  # nueva_229 <archivo> → número de la issue (P0: la primera de la cola)
  python3 equipo.py demo tablero nueva "Tarea $1" --agente local --prioridad P0 --objetivo "Crea el archivo $1 con un título." \
    --archivo "$1" --criterio "existe $1" --prueba ci --todo | num_de
}
pr_de_issue() {  # pr_de_issue <issue> → número de su PR en demo-app
  NI="$1" python3 -c '
import json, os
s = json.load(open(os.environ["FAKE_GH_STATE"]))
print(next(p["number"] for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["head"].endswith("/issue-" + os.environ["NI"])))'
}
bloquear_por_ci() {  # bloquear_por_ci <issue>: la tarea hace su PR, la CI sale en rojo (Bloqueo) y Óscar la reanuda
  ci_demo failure
  python3 equipo.py demo una-vez > "$S.vig-$1-0.log" 2>&1 || true
  ci_demo success
  grep -q "CI en rojo" "$S.vig-$1-0.log" || { cat "$S.vig-$1-0.log"; mal "#$1: la CI en rojo no bloqueó la tarea"; }
  python3 equipo.py demo reanudar "$1" > /dev/null
}
cat >> "$S.revlib/revlib.py" <<'PY'
def llamadas_que_escriben():  # llamadas a gh (desde reiniciar_llamadas) que comentan o cambian la issue n o su PR
    mias = {str(n), str(pr.get("number"))}
    return [c for c in s["calls"] if c.startswith(("issue comment", "pr comment", "pr ready", "pr merge", "pr close"))
            and c.split()[-1] in mias]
def estados_escritos():  # cada Estado que el coordinador escribió en la tarjeta n mientras espiar_tablero estaba activo
    item = next(i for i, it in tablero["items"].items() if it.get("issue") == clave)
    ruta = os.environ["ESPIA"]
    lineas = open(ruta, encoding="utf-8").read().splitlines() if os.path.exists(ruta) else []
    estados = {"Backlog", "Planning", "To Do", "Doing", "Testing / Review", "Done", "PRO"}  # no Agente ni Prioridad
    return [v for i, v in (x.split("\t", 1) for x in lineas) if i == item and v in estados]
PY
# El estado final no basta: una regresión podría mover la tarjeta a To Do y después a Done en el mismo ciclo. Este
# espía se pone delante de fake_gh y anota cada opción escrita en un campo de la tarjeta (item y valor).
ESPIA="$S.espia-tablero.tsv"; export ESPIA
cat > "$S.revlib/gh_espia.py" <<'PY'
import json, os, subprocess, sys
fake, ruta, a = json.loads(sys.argv[1]), sys.argv[2], sys.argv[3:]
# CERRAR_AL_MIRAR=N: la issue N se cierra justo cuando el coordinador pregunta por su estado (después de leer la cola)
cerrar = os.environ.get("CERRAR_AL_MIRAR")
if cerrar and a[:3] == ["issue", "view", cerrar] and "state" in a and "--repo" in a:
    subprocess.run(fake + ["issue", "close", cerrar, "--repo", a[a.index("--repo") + 1]], check=True,
                   capture_output=True)
if any("updateProjectV2ItemFieldValue" in x for x in a):
    v = dict(x.split("=", 1) for x in a if "=" in x and not x.startswith("query="))
    if "o" in v and "i" in v:
        with open(ruta, "a", encoding="utf-8") as fh:
            fh.write(f"{v['i']}\t{v['o'].split('_', 1)[1]}\n")
r = subprocess.run(fake + a, capture_output=True, text=True)
sys.stdout.write(r.stdout)
sys.stderr.write(r.stderr)
sys.exit(r.returncode)
PY
espiar_tablero() {  # espiar_tablero on|off: el gh_bin de demo pasa (o deja de pasar) por el espía, como gh_demo en 06
  ESPIA_PY="$S.revlib/gh_espia.py" python3 - "$1" "$S.demo-gh-espia.json" <<'PY'
import json, os, sys
import equipo as E
ruta = E.PROYECTOS / "demo" / "config.json"
c = json.loads(ruta.read_text(encoding="utf-8"))
if sys.argv[1] == "on":
    open(os.environ["ESPIA"], "w").close()
    json.dump({"tenia": "gh_bin" in c, "valor": c.get("gh_bin")}, open(sys.argv[2], "w"))
    c["gh_bin"] = ["python3", os.environ["ESPIA_PY"], json.dumps(E.cfg_proyecto("demo")["gh_bin"]), os.environ["ESPIA"]]
else:
    antes = json.load(open(sys.argv[2]))
    if antes["tenia"]:
        c["gh_bin"] = antes["valor"]
    else:
        c.pop("gh_bin", None)
ruta.write_text(json.dumps(c, indent=2, ensure_ascii=False), encoding="utf-8")
PY
}

NI=$(nueva_229 docs/integrada-229.md)
bloquear_por_ci "$NI"
PR_NI=$(pr_de_issue "$NI")
python3 "$ORIG/pruebas-dobles/fake_gh.py" pr merge "$PR_NI" --repo oscar/demo-app \
  && ok "PR de #$NI integrada mientras su «reanudar» espera en la cola" || mal "no pude integrar la PR de #$NI"
RAMA_NI=$(git -C "$REM" rev-parse "agente/local/issue-$NI")
reiniciar_llamadas
espiar_tablero on
python3 equipo.py demo una-vez > "$S.vig-i1.log" 2>&1 || true
python3 equipo.py demo una-vez > "$S.vig-i2.log" 2>&1 || true   # y en el ciclo siguiente sigue igual
espiar_tablero off
LOGU="$S.vig-i1.log" L2="$S.vig-i2.log" comprobar_rev "$NI" "reanudar en cola con la PR integrada entretanto: Done, sin conflicto ni puesta al día, y no vuelve a To Do" <<'PY' || cat "$S.vig-i1.log"
from revlib import *
assert campos["Estado"] == "Done" and not campos.get("Bloqueo"), campos
assert registro_estado() == "cerrada", registro_estado()
assert estados_escritos() == ["Done"], estados_escritos()   # de To Do (reanudar) a Done, sin pasos intermedios
l = log_de("LOGU")
assert f"#{n}: descarto el trabajo pendiente" in l and f"su PR #{pr['number']} ya está integrada" in l, l
assert f"pr view {pr['number']}" in s["calls"], s["calls"]   # consultó el estado actual de la PR, no el registro
assert f"#{n}: invocando agente" not in l + log_de("L2"), l
assert not llamadas_que_escriben() and len(prs) == 1, (llamadas_que_escriben(), prs)
assert not any("PR con conflictos" in c for c in issue["comments"] + com), (issue["comments"], com)
assert f"#{n}: descarto" not in log_de("L2"), log_de("L2")   # ya cerrada en el registro: no se vuelve a mirar
PY
[ "$(git -C "$REM" rev-parse "agente/local/issue-$NI")" = "$RAMA_NI" ] \
  && ok "la rama de la PR integrada no se toca (ni merge de main ni push)" || mal "la rama de la PR integrada cambió"

NC=$(nueva_229 docs/cerrada-229.md)
bloquear_por_ci "$NC"
python3 "$ORIG/pruebas-dobles/fake_gh.py" issue close "$NC" --repo oscar/demo-app \
  && ok "issue #$NC cerrada a mano mientras su «reanudar» espera en la cola" || mal "no pude cerrar la issue #$NC"
reiniciar_llamadas
espiar_tablero on
python3 equipo.py demo una-vez > "$S.vig-c1.log" 2>&1 || true
python3 equipo.py demo una-vez > "$S.vig-c2.log" 2>&1 || true
espiar_tablero off
LOGU="$S.vig-c1.log" L2="$S.vig-c2.log" comprobar_rev "$NC" "reanudar en cola con la issue cerrada a mano: no se reprocesa y la tarjeta no vuelve a To Do" <<'PY' || cat "$S.vig-c1.log"
from revlib import *
assert campos["Estado"] == "Done" and not campos.get("Bloqueo"), campos
assert registro_estado() == "cerrada" and issue["state"] == "CLOSED", (registro_estado(), issue["state"])
assert "To Do" not in estados_escritos() and "Doing" not in estados_escritos(), estados_escritos()
l = log_de("LOGU")
assert f"#{n}: descarto el trabajo pendiente" in l and "la issue está cerrada" in l, l
assert f"issue view {n}" in s["calls"], s["calls"]   # consultó el estado actual de la issue
assert f"#{n}: invocando agente" not in l + log_de("L2"), l
assert not llamadas_que_escriben() and len(prs) == 1, (llamadas_que_escriben(), prs)
assert pr["state"] == "OPEN", pr["state"]   # la PR no se toca: decide Óscar
PY

# Caída con la tarea en Doing (registro en_curso, sin coordinador vivo) y la issue cerrada a mano antes de recuperarla
NH=$(nueva_229 docs/huerfana-229.md)
python3 equipo.py demo una-vez --detener-tras worktree > "$S.vig-h0.log" 2>&1 || true
python3 "$ORIG/pruebas-dobles/fake_gh.py" issue close "$NH" --repo oscar/demo-app > /dev/null
espiar_tablero on
python3 equipo.py demo una-vez > "$S.vig-h1.log" 2>&1 || true
espiar_tablero off
LOGU="$S.vig-h1.log" comprobar_rev "$NH" "tarea huérfana con la issue cerrada a mano: no se retoma, pasa a Done y no vuelve a To Do" <<'PY' || cat "$S.vig-h0.log" "$S.vig-h1.log"
from revlib import *
assert campos["Estado"] == "Done" and not campos.get("Bloqueo"), campos
assert registro_estado() == "cerrada", registro_estado()
assert estados_escritos() in ([], ["Done"]), estados_escritos()   # nunca pasa por To Do ni Doing
PY

# Tarjeta en To Do aún sin reservar (sin fila en el registro) cuya issue se cierra después de que el coordinador lea
# los candidatos: la última comprobación, justo antes de reservar, consulta GitHub igual y no la reserva.
NN=$(nueva_229 docs/nueva-cerrada-229.md)
reiniciar_llamadas
espiar_tablero on
CERRAR_AL_MIRAR="$NN" python3 equipo.py demo una-vez > "$S.vig-n1.log" 2>&1 || true
espiar_tablero off
LOGU="$S.vig-n1.log" comprobar_rev "$NN" "tarea nueva cerrada tras leer los candidatos: no se reserva, no pasa a Doing y queda en Done" <<'PY' || cat "$S.vig-n1.log"
from revlib import *
assert issue["state"] == "CLOSED" and campos["Estado"] == "Done", (issue["state"], campos)
assert estados_escritos() in ([], ["Done"]), estados_escritos()   # nunca a Doing: no se reservó
import sqlite3
fila = sqlite3.connect("proyectos/demo/estado/registro.db").execute(
    "SELECT estado FROM tareas WHERE issue=?", (n,)).fetchone()
assert fila is None, fila   # ni siquiera llegó a reservarse
l = log_de("LOGU")
assert f"#{n}: descarto el trabajo pendiente (paso sin reservar): la issue está cerrada" in l, l
assert f"#{n}: invocando agente" not in l and not prs, (l, prs)
PY

# Cerrojos de git (#229): «cannot lock ref» o un «.lock» ocupado por otro git es un fallo pasajero: hasta 3 intentos
python3 - <<'PY' && ok "git con «cannot lock ref» o un .lock ocupado: reintenta y lo anota en el log; tras 3 fallos para la tarea con un diagnóstico claro" || mal "reintentos de git por cerrojo"
import subprocess
import coordinador as C
from iateam import cerrojos_git as CG

avisos = []
CG.log = avisos.append
REF = "error: cannot lock ref 'refs/remotes/origin/agente/claude/issue-223': is at 1111 but expected 2222"
LOCK = "fatal: Unable to create '/x/repo/.git/refs/remotes/origin/main.lock': File exists."


def falso(errores):
    llamadas = []

    def ejecutar(cmd, cwd=None, timeout=None, **_):
        llamadas.append(list(cmd))
        if len(llamadas) <= len(errores):
            return subprocess.CompletedProcess(cmd, 1, "", errores[len(llamadas) - 1])
        return subprocess.CompletedProcess(cmd, 0, "hecho\n", "")
    return ejecutar, llamadas


git = C.Git({"git_bin": ["git"], "clon_local": "repo", "espera_cerrojo_git_s": 0})
# 1) falla una vez con «cannot lock ref» y luego funciona: no para la tarea y el reintento queda en el log
C.ejecutar, llamadas = falso([REF])
assert git.run("fetch", "origin", "--prune") == "hecho" and len(llamadas) == 2, llamadas
assert len(avisos) == 1 and "git fetch origin" in avisos[0] and "cannot lock ref" in avisos[0], avisos
assert "reintento 2/3" in avisos[0], avisos
# 2) el .lock de otro git (referencia o índice) también es pasajero
avisos.clear()
C.ejecutar, llamadas = falso([LOCK, LOCK])
assert git.run("fetch", "origin") == "hecho" and len(llamadas) == 3 and len(avisos) == 2, (llamadas, avisos)
# 3) tres fallos seguidos: la tarea se para con un Bloqueo claro (que también es RuntimeError, como antes)
avisos.clear()
C.ejecutar, llamadas = falso([REF] * 3)
try:
    git.run("fetch", "origin", "--prune")
    raise AssertionError("tres fallos por cerrojo no pararon la tarea")
except C.CerrojoGit as e:
    assert isinstance(e, C.Bloqueo) and isinstance(e, RuntimeError), type(e).__mro__
    assert "git fetch origin --prune" in e.causa and "3 veces" in e.causa and "cannot lock ref" in e.causa, e.causa
    assert "reanudar" in e.recuperacion and REF in e.evidencia, (e.recuperacion, e.evidencia)
assert len(llamadas) == 3 and len(avisos) == 3 and "agotados los reintentos" in avisos[-1], (llamadas, avisos)
# 4) otro error de git ni se reintenta ni se disfraza de cerrojo
avisos.clear()
C.ejecutar, llamadas = falso(["fatal: not a git repository"])
try:
    git.run("status")
    raise AssertionError("el error de git no subió")
except C.CerrojoGit:
    raise AssertionError("un error cualquiera tratado como cerrojo")
except RuntimeError as e:
    assert "not a git repository" in str(e), e
assert len(llamadas) == 1 and not avisos, (llamadas, avisos)
# 5) comprobar=False (comando opcional): tras los 3 intentos devuelve sin lanzar
C.ejecutar, llamadas = falso([LOCK] * 3)
assert git.run("worktree", "prune", comprobar=False) == "" and len(llamadas) == 3, llamadas
# 6) los git del worktree (_git_wt) también reintentan
avisos.clear()
C.ejecutar, llamadas = falso([LOCK])
assert C._git_wt({"espera_cerrojo_git_s": 0}, C.Path("."), "add", "-A").returncode == 0 and len(llamadas) == 2, llamadas
assert len(avisos) == 1, avisos
# 6 bis) y si el cerrojo del worktree no se suelta en 3 intentos, también paran la tarea con el diagnóstico
avisos.clear()
C.ejecutar, llamadas = falso(["fatal: Unable to create '/x/wt/.git/index.lock': File exists."] * 3)
try:
    C._git_wt({"espera_cerrojo_git_s": 0}, C.Path("."), "add", "-A")
    raise AssertionError("_git_wt devolvió un fallo por cerrojo sin parar la tarea")
except C.CerrojoGit as e:
    assert "git add -A" in e.causa and "3 veces" in e.causa and "index.lock" in e.causa, e.causa
assert len(llamadas) == 3 and len(avisos) == 3 and "agotados" in avisos[-1], (llamadas, avisos)
# 7) un index.lock ocupado sigue diagnosticándose como «index.lock olvidado», con su ruta, para el arreglo automático
causa = C.CerrojoGit(*CG.diagnostico(["add", "-A"], "fatal: Unable to create '/x/wt/.git/index.lock': File exists.")).causa
assert C.D.clasificar(causa) == "index-lock" and C.D.ruta_index_lock(causa) == "/x/wt/.git/index.lock", causa
PY

