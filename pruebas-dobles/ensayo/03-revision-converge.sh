# Grupo 3 del ensayo: revisión que converge, revisión antes de la PR y «SyntaxError» del revisor (secciones 4 quinquies
# ter y quater).

echo "== 4 quinquies ter. Revisión que converge (#71): carreras, ronda 3 por criterios, crecimiento del diff y laxa"
N=$(nueva_rev rev-carrera local carrera ci)
python3 equipo.py demo una-vez > "$S.rev-carrera.log" 2>&1 || true
comprobar_rev "$N" "bloqueante que es una carrera (entre la lectura y la escritura) con como_reproducir: cuenta como menor" <<'PY' || cat "$S.rev-carrera.log"
from revlib import *
import coordinador as C
assert campos["Estado"] == "Testing / Review", campos
assert len(com) == 2 and "aprobada" in com[0] and f"cuenta como menor: {C.REBAJA_CARRERA}" in com[0], com
assert "entre la lectura y la escritura" in com[0] and "Cómo reproducirlo" in com[0], com[0]
assert "CARRERAS" in prompt_revision(1)
assert "(carrera" not in candidatas("local"), "candidata de un hallazgo rebajado"
PY

N=$(nueva_rev rev-ronda3 claude ronda3 ci)
python3 equipo.py demo una-vez > "$S.rev-ronda3.log" 2>&1 || true
comprobar_rev "$N" "ronda 3: un bloqueante que no cita un criterio de aceptación cuenta como menor" <<'PY' || cat "$S.rev-ronda3.log"
from revlib import *
import coordinador as C
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert len(com) == 3 and "1 bloqueante(s)" in com[0] and "1 bloqueante(s)" in com[1], com
assert "aprobada" in com[2] and f"cuenta como menor: {C.REBAJA_RONDA3}" in com[2], com[2]
assert "Esta es la ronda 3" in prompt_revision(3) and "Esta es la ronda" not in prompt_revision(2)
PY

N=$(nueva_rev rev-crece local crece ci)
python3 equipo.py demo una-vez > "$S.rev-crece.log" 2>&1 || true
comprobar_rev "$N" "una corrección grande sobre un diff inicial casi vacío pasa a la ronda 2" <<'PY' || cat "$S.rev-crece.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert len(com) == 2 and "1 bloqueante(s)" in com[0] and "aprobada" in com[1], com
assert "Guarda contra otra carrera 39" in prompt_revision(2)
PY

N=$(nueva_rev rev-sin-cambios claude agota ci)
python3 equipo.py demo una-vez > "$S.rev-sin-cambios.log" 2>&1 || true
WT="proyectos/demo/worktrees/issue-$N"
HEAD_ANTERIOR=$(git -C "$WT" rev-parse HEAD)
python3 equipo.py demo reanudar "$N" --desde agente > /dev/null
EQUIPO_IA_PROYECTO=demo python3 - una-vez > "$S.rev-sin-cambios2.log" 2>&1 <<'PY' || true
from subprocess import CompletedProcess
import coordinador as C

invocar = C.invocar_agente

def corregir_sin_cambios(cfg, agente, wt, prompt, archivo, *args, **kwargs):
    if kwargs.get("cocina", (None, None))[1] == "autor" and "[REV:agota]" in prompt:
        assert "Falta la explicación (agota, ronda 3)" in prompt
        return CompletedProcess([agente], 0, "Los hallazgos ya están resueltos.", ""), {}
    return invocar(cfg, agente, wt, prompt.replace("[REV:agota]", "[REV:ok]"), archivo, *args, **kwargs)

C.invocar_agente = corregir_sin_cambios
C.main()
PY
comprobar_rev "$N" "reintento sin cambios con hallazgos pendientes: nota y rondas nuevas" <<'PY' || cat "$S.rev-sin-cambios2.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert len(com) == 6 and "nota:" in com[3] and "sin modificar archivos" in com[3], com
assert all("aprobada" in c for c in com[4:]), com
assert "sin modificar archivos" in pr["body"], pr["body"]
PY
[ "$(git -C "$WT" rev-parse HEAD)" = "$HEAD_ANTERIOR" ] && ok "el reintento conserva el commit" || mal "el reintento cambió el commit"

criterio_demo laxa -
N=$(nueva_rev rev-laxa local laxa ci)
python3 equipo.py demo una-vez > "$S.rev-laxa.log" 2>&1 || true
comprobar_rev "$N" "criterio laxa: un bloqueante de uso normal sin criterio citado cuenta como menor" <<'PY' || cat "$S.rev-laxa.log"
from revlib import *
import coordinador as C
assert campos["Estado"] == "Testing / Review", campos
assert len(com) == 2 and f"cuenta como menor: {C.REBAJA_LAXA}" in com[0], com
assert "revisión LAXA" in prompt_revision(1) and "Criterio de revisión: laxa" in pr["body"], pr["body"]
PY
criterio_demo - -

N=$(nueva_rev rev-limpio local limpio ci)
python3 equipo.py demo una-vez > "$S.rev-limpio.log" 2>&1 || true
comprobar_rev "$N" "PR aprobada sin menores: no crea tarjeta de flecos" <<'PY' || cat "$S.rev-limpio.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not flecos, (campos, flecos)
assert "Flecos:" not in pr["body"], pr["body"]
PY

criterio_demo - false
N=$(nueva_rev rev-sinflecos local ok ci)
python3 equipo.py demo una-vez > "$S.rev-sinflecos.log" 2>&1 || true
comprobar_rev "$N" "tarjeta_flecos: false → aprobada con menores y sin tarjeta de flecos" <<'PY' || cat "$S.rev-sinflecos.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and "menor(es)" in com[0] and not flecos, (campos, com, flecos)
PY

criterio_demo estricto -
N=$(nueva_rev rev-estricto local sinrepro ci)
python3 equipo.py demo una-vez > "$S.rev-estricto.log" 2>&1 || true
comprobar_rev "$N" "criterio estricto: el bloqueante sin como_reproducir bloquea (comportamiento anterior) y no hay flecos" <<'PY' || cat "$S.rev-estricto.log"
from revlib import *
assert campos["Estado"] == "Testing / Review", campos
assert len(com) == 2 and "1 bloqueante(s)" in com[0] and "cuenta como menor" not in com[0] and "aprobada" in com[1], com
assert "como_reproducir" not in prompt_revision(1) and "deja sin\nprobar lo que la tarea exige" in prompt_revision(1)
assert "(sinrepro, ronda 1)" in candidatas("local") and not flecos, flecos
assert "Criterio de revisión: estricto" in pr["body"], pr["body"]
PY
criterio_demo - -

revision_demo docs-tarea,nota $(( $(prs_abiertas) + 2 ))   # la siguiente PR no es la intensiva
N=$(nueva_rev rev-previa local corrige docs-tarea)
python3 equipo.py demo una-vez > "$S.rev-previa.log" 2>&1 || true
APROBADA=$(grep -n "revisión entre agentes aprobada tras 2 rondas" "$S.rev-previa.log" | head -1 | cut -d: -f1 || true)
SUBIDA=$(grep -n "rama subida" "$S.rev-previa.log" | head -1 | cut -d: -f1 || true)
[ -n "$APROBADA" ] && [ -n "$SUBIDA" ] && [ "$APROBADA" -lt "$SUBIDA" ] \
  && ok "antes_de_pr: la rama y la PR van después de las dos rondas" || { cat "$S.rev-previa.log"; mal "antes_de_pr: orden"; }
comprobar_rev "$N" "antes_de_pr: la descripción documenta rondas, comandos, resultados y riesgos" <<'PY' || cat "$S.rev-previa.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and len(prs) == 1, (campos, prs)
b = pr["body"]
for x in ("Revisión 1/2 · revisor: claude", "Revisión 2/2 · revisor: claude", "1 bloqueante(s)", "Comandos ejecutados",
          "Revisión 1: `docs-tarea`", "Revisión 2: `docs-tarea`", "Revisión 2: `nota`", "código 0", "nota OK",
          "Riesgos residuales", "Sin prueba de carga"):
    assert x in b, (x, b)
assert "Revisión 1: `nota`" not in b and "intensiva" not in b and len(com) == 2, (b, com)
PY

revision_demo docs-tarea,no-arranca 0
N=$(nueva_rev rev-sin-evidencia local ok docs-tarea)
python3 equipo.py demo una-vez > "$S.rev-sin.log" 2>&1 || true
comprobar_rev "$N" "antes_de_pr sin evidencia de pruebas: Bloqueo y sin PR" <<'PY' || cat "$S.rev-sin.log"
from revlib import *
assert "Sin evidencia de pruebas" in (campos.get("Bloqueo") or "") and "no-arranca" in campos["Bloqueo"], campos
assert not prs and campos["Estado"] == "To Do", (prs, campos)
PY
[ -z "$(git -C "$REM" branch --list "agente/local/issue-$N")" ] && ok "sin evidencia tampoco se sube la rama" || mal "se subió la rama"

revision_demo docs-tarea,nota $(( $(prs_abiertas) + 1 ))   # la siguiente PR sí es la intensiva
N=$(nueva_rev rev-intensiva local ok docs-tarea)
python3 equipo.py demo una-vez > "$S.rev-intensiva.log" 2>&1 || true
comprobar_rev "$N" "intensiva_cada: tercera ronda intensiva antes de la PR que toca" <<'PY' || cat "$S.rev-intensiva.log"
from revlib import *
assert campos["Estado"] == "Testing / Review", campos
assert "Revisión 3/3 · revisor: claude · intensiva" in pr["body"] and "aprobada** tras 3 rondas" in pr["body"], pr["body"]
PY
python3 - <<'PY'
import json
ruta = "proyectos/demo/config.json"; c = json.load(open(ruta))
del c["revision"], c["pruebas"]
json.dump(c, open(ruta, "w"), indent=2)
PY

echo "== 4 quinquies quater. «SyntaxError» del revisor (#228/#229): si el archivo compila no bloquea; si no compila, sí"
# El revisor (claude) es pruebas-dobles/ensayo/revisor_sintaxis.py: con [SINTAXIS:<ruta>] en el objetivo dice en todas
# las rondas «SyntaxError … no compila» sobre <ruta>; lo demás lo hace fake_agente.py. El autor escribe <ruta> con
# [COLA:<ruta>=<texto>]: «hola» compila; «1roto» no («invalid decimal literal»).
cp proyectos/demo/config.json "$S.demo-config-229.bak"
REVISOR_229="$S/lab/pruebas-dobles/ensayo/revisor_sintaxis.py" python3 - <<'PY'
import json, os
ruta = "proyectos/demo/config.json"; c = json.load(open(ruta))
c.setdefault("agentes", {}).setdefault("claude", {})["bin"] = ["python3", os.environ["REVISOR_229"]]
json.dump(c, open(ruta, "w"), indent=2)
PY
nueva_sintaxis() {  # nueva_sintaxis <nombre> <agente> <texto del .py> → número de la issue
  python3 equipo.py demo tablero nueva "Sintaxis $1" --agente "$2" --prioridad P0 \
    --objetivo "Crea el archivo docs/$1.md con un título. [COLA:src/$1.py=$3] [SINTAXIS:src/$1.py]" \
    --archivo "docs/$1.md" --archivo "src/$1.py" --criterio "existe src/$1.py" --prueba ci --todo | num_de
}
N=$(nueva_sintaxis sint-compila local hola)
python3 equipo.py demo una-vez > "$S.sint-compila.log" 2>&1 || true
comprobar_rev "$N" "revisor que dice SyntaxError sobre un archivo que compila: cuenta como menor y llega a Testing / Review" <<'PY' || cat "$S.sint-compila.log"
from revlib import *
import coordinador as C
assert en_rama("src/sint-compila.py") == "hola\n", en_rama("src/sint-compila.py")
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert len(com) == 2 and all("aprobada" in c for c in com), com
assert all("SyntaxError" in c and f"cuenta como menor: {C.REBAJA_COMPILACION}" in c for c in com), com
assert "1 bloqueante(s)" not in com[0], com[0]
PY
N=$(nueva_sintaxis sint-roto claude 1roto)
python3 equipo.py demo una-vez > "$S.sint-roto.log" 2>&1 || true
comprobar_rev "$N" "revisor que dice SyntaxError sobre un archivo que de verdad no compila: sigue bloqueando" <<'PY' || cat "$S.sint-roto.log"
from revlib import *
import coordinador as C
b = campos.get("Bloqueo") or ""
assert campos["Estado"] == "To Do" and "rondas agotadas" in b and "SyntaxError" in b, campos
assert len(com) == 3 and all("1 bloqueante(s)" in c for c in com), com
assert not any(C.REBAJA_COMPILACION in c for c in com), com
wt = f"proyectos/demo/worktrees/issue-{n}/src/sint-roto.py"
assert open(wt, encoding="utf-8").read() == "1roto\n", open(wt, encoding="utf-8").read()
PY
cp "$S.demo-config-229.bak" proyectos/demo/config.json
comprobar_rev "$N" "ninguna PR en Testing / Review sin dos rondas registradas" <<'PY' || true
from revlib import *
for it in tablero["items"].values():
    if it["fields"].get("Estado") == "Testing / Review":
        k = int(it["issue"].split("#")[1])
        p = [p for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["head"].endswith(f"/issue-{k}")][0]
        assert len([c for c in p.get("comments", []) if "· revisor:" in c and "no cuenta" not in c]) >= 2, p
        # aprobada por los revisores o aceptada por Óscar con `reanudar N --aceptar-revision` (#71)
        assert "aprobada** tras" in p["body"] or "aceptada por Óscar** sin aprobación de los revisores" in p["body"], \
            p["body"]
PY

