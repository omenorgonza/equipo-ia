# Funciones y bibliotecas que comparten varios grupos del ensayo. Se cargan en todos los grupos después del montaje
# (con el laboratorio de ese grupo ya en $S y la carpeta actual en $S/lab). Solo definen cosas: no comprueban nada.
# revlib.py (estado simulado de la tarea NR, para `comprobar_rev`) se escribe aquí entero, con todas sus partes.
# Si una función nueva solo la usa un grupo, defínela en el archivo de ese grupo.

REM="$FAKE_GH_REMOTOS/demo-app.git"
subir_a() {  # subir_a <rama> <archivo> <texto>: otra persona sube un commit directamente a GitHub
  local d; d=$(mktemp -d "$S.clon.XXXXXX")
  git clone -q --branch "$1" "$REM" "$d/c"
  mkdir -p "$(dirname "$d/c/$2")"; printf '%s\n' "$3" > "$d/c/$2"
  git -C "$d/c" add -A && git -C "$d/c" commit -qm "Commit ajeno: $2" && git -C "$d/c" push -q origin "$1"
  rm -rf "$d"
}
nueva_tarea_ci() {  # nueva_tarea_ci <archivo> → número de la issue
  python3 equipo.py demo tablero nueva "Tarea $1" --agente local --objetivo "Crea el archivo $1 con un título." \
    --archivo "$1" --criterio "existe $1" --prueba ci --todo | sed -n 's/^#\([0-9]*\) creada.*/\1/p'
}
reiniciar_llamadas() {
  python3 -c "
import json,os; st=os.environ['FAKE_GH_STATE']; s=json.load(open(st)); s['calls']=[]; json.dump(s, open(st,'w'))"
}
mkdir -p "$S.revlib"
cat > "$S.revlib/revlib.py" <<'PY'
# Estado simulado de la tarea NR del proyecto demo: issue, PR, comentarios de la PR y campos de su tarjeta.
import json, os
n = int(os.environ["NR"])
s = json.load(open(os.environ["FAKE_GH_STATE"]))
clave = f"oscar/demo-app#{n}"
issue = s["issues"][clave]
prs = [p for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["head"].endswith(f"/issue-{n}")]
pr = prs[0] if prs else {}
com = pr.get("comments", [])
tablero = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
campos = [it["fields"] for it in tablero["items"].values() if it.get("issue") == clave][0]
def candidatas(agente):
    from pathlib import Path
    from iateam.lecciones import candidatas as leer_candidatas
    return "\n".join(texto for texto, _, _ in leer_candidatas(Path.cwd(), agente))
# Tarjetas de flecos de la tarea (#53) y sus campos en el tablero.
flecos = [i for i in s["issues"].values() if i["repo"] == "oscar/demo-app" and i["title"].startswith(f"Flecos de #{n}:")]
def campos_de(i):
    return [it["fields"] for it in tablero["items"].values() if it.get("issue") == f"oscar/demo-app#{i['number']}"]
def prompt_revision(k):
    return open(f"proyectos/demo/estado/prompts/issue-{n}-revision-{k}.md", encoding="utf-8").read()
PY
nueva_rev() {  # nueva_rev <nombre> <agente> <guion> <prueba> → número de la issue (el guion lo lee fake_agente como revisor)
  python3 equipo.py demo tablero nueva "Revisión $1" --agente "$2" \
    --objetivo "Crea el archivo docs/$1.md con un título. [REV:$3]" \
    --archivo "docs/$1.md" --criterio "existe docs/$1.md" --prueba "$4" --todo | sed -n 's/^#\([0-9]*\) creada.*/\1/p'
}
comprobar_rev() {  # comprobar_rev <issue> <mensaje> (script de python por stdin); usar siempre con `|| …` (set -e)
  if NR="$1" PYTHONPATH="$S.revlib" python3 -; then ok "$2"; else mal "$2"; return 1; fi
}
criterio_demo() {  # criterio_demo <criterio|-> <tarjeta_flecos|-> ('-' = sin la clave)
  CRIT="$1" FLEC="$2" python3 - <<'PY'
import json, os
ruta = "proyectos/demo/config.json"; c = json.load(open(ruta))
r = c.setdefault("revision", {})
for k, v in (("criterio", os.environ["CRIT"]), ("tarjeta_flecos", os.environ["FLEC"])):
    r.pop(k, None)
    if v != "-":
        r[k] = json.loads(v) if v in ("true", "false") else v
if not r:
    del c["revision"]
json.dump(c, open(ruta, "w"), indent=2)
PY
}
revision_demo() {  # revision_demo <pruebas_locales separadas por comas> <intensiva_cada>
  LOCALES="$1" CADA="$2" python3 - <<'PY'
import json, os
ruta = "proyectos/demo/config.json"; c = json.load(open(ruta))
c["pruebas"] = {"docs-tarea": ["{python}", "-c", "import glob,sys; sys.exit(0 if glob.glob('docs/*.md') else 1)"],
                "nota": ["{python}", "-c", "print('nota OK')"], "no-arranca": ["comando-que-no-existe-xyz"]}
c["revision"] = {"antes_de_pr": True, "pruebas_locales": os.environ["LOCALES"].split(","),
                 "intensiva_cada": int(os.environ["CADA"])}
json.dump(c, open(ruta, "w"), indent=2)
PY
}
prs_abiertas() {
  python3 -c "
import sqlite3; print(sqlite3.connect('proyectos/demo/estado/registro.db').execute('SELECT count(*) FROM tareas WHERE pr_numero IS NOT NULL').fetchone()[0])"
}
cat >> "$S.revlib/revlib.py" <<'PY'
import subprocess
def logs_agente(agente):  # veces que se invocó al agente como autor (salida de `una-vez` en LOGU)
    return open(os.environ["LOGU"], encoding="utf-8").read().count(f"#{n}: invocando agente '{agente}'\n")
def pendientes(agente):
    p = "proyectos/demo/estado/lecciones-pendientes.md"
    return (open(p, encoding="utf-8").read() if os.path.exists(p) else "").count(f"· {agente} · issue #{n}\n")
def en_rama(ruta=None):
    rama = f"agente/local/issue-{n}"; rem = os.environ["FAKE_GH_REMOTOS"] + "/demo-app.git"
    if ruta is None:
        return subprocess.run(["git", "-C", rem, "ls-tree", "-r", "--name-only", rama], capture_output=True, text=True).stdout.split()
    return subprocess.run(["git", "-C", rem, "show", f"{rama}:{ruta}"], capture_output=True, text=True).stdout
PY
nueva_fallo() {  # nueva_fallo <nombre> <agente> <guion de fallo de fake_agente> → número de la issue
  python3 equipo.py demo tablero nueva "Fallo $1" --agente "$2" \
    --objetivo "Crea el archivo docs/$1.md con un título. [FALLO:$3]" \
    --archivo "docs/$1.md" --criterio "existe docs/$1.md" --prueba ci --todo | sed -n 's/^#\([0-9]*\) creada.*/\1/p'
}
config_demo() {  # config_demo <clave> <valor JSON> [<clave> <valor JSON>…] | config_demo restaurar
  if [ "$1" = restaurar ]; then cp "$S.demo-config.bak" proyectos/demo/config.json; return; fi
  cp proyectos/demo/config.json "$S.demo-config.bak"
  python3 - "$@" <<'PY'
import json, sys
ruta = "proyectos/demo/config.json"; c = json.load(open(ruta))
for clave, valor in zip(sys.argv[1::2], sys.argv[2::2]):
    c[clave] = json.loads(valor)
json.dump(c, open(ruta, "w"), indent=2)
PY
}
cat >> "$S.revlib/revlib.py" <<'PY'
def cuotas():  # estado/cuotas.json del proyecto demo (#176)
    p = "proyectos/demo/estado/cuotas.json"
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
def avisos_cuota(comentarios=None):  # avisos «Sin cuota» (uno por pausa del motor)
    return [c for c in (issue["comments"] if comentarios is None else comentarios) if c.startswith("**⏸ Sin cuota: ")]
def avisos_disponible(motor, comentarios=None):  # avisos «vuelve a estar disponible»
    return [c for c in (issue["comments"] if comentarios is None else comentarios)
            if c.startswith(f"**▶️ `{motor}` vuelve a estar disponible**")]
def registro_estado():
    import sqlite3
    return sqlite3.connect("proyectos/demo/estado/registro.db").execute(
        "SELECT estado FROM tareas WHERE issue=?", (n,)).fetchone()[0]
PY
quitar_marca() {  # quitar_marca <issue> <marca>: la marca del guion desaparece del cuerpo (el doble deja de fallar)
  NR="$1" MARCA="$2" python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
i = s["issues"][f"oscar/demo-app#{os.environ['NR']}"]
i["body"] = i["body"].replace(os.environ["MARCA"], "")
json.dump(s, open(st, "w"))
PY
}
renueva_de() {  # renueva_de <motor> → hora (epoch, entera) de renovación o reintento anotada en cuotas.json, +1 s
  MOTOR="$1" python3 -c 'import json, os; print(int(json.load(open("proyectos/demo/estado/cuotas.json"))[os.environ["MOTOR"]]["renueva"]) + 1)'
}
ci_demo() {  # ci_demo success|failure: resultado de la CI simulada de demo-app
  CI="$1" python3 -c "
import json,os; st=os.environ['FAKE_GH_STATE']; s=json.load(open(st)); s['ci']['oscar/demo-app']=os.environ['CI']; json.dump(s, open(st,'w'))"
}
cat >> "$S.revlib/revlib.py" <<'PY'
def codex(papel=None):  # invocaciones de fake_codex en esta issue
    return [x for x in map(json.loads, open(os.environ["FAKE_CODEX_LOG"], encoding="utf-8"))
            if x["issue"] == n and (papel is None or x["papel"] == papel)]
def turnos():  # invocaciones de opencode (fake_agente --file) en esta issue
    return [x for x in map(json.loads, open(os.environ["FAKE_AGENTE_TURNOS"], encoding="utf-8")) if x["issue"] == n]
PY
cat >> "$S.revlib/revlib.py" <<'PY'
def de(k):  # issue k del estado simulado
    return s["issues"][f"oscar/demo-app#{k}"]
def campos_n(k):  # campos de la tarjeta de la issue k
    return [it["fields"] for it in tablero["items"].values() if it.get("issue") == f"oscar/demo-app#{k}"][0]
def resumen_de(var="LOGU"):  # resumen JSON que imprime `una-vez` en su última línea
    return json.loads(open(os.environ[var], encoding="utf-8").read().strip().splitlines()[-1])
def esperas(comentarios, motor="claude"):  # motivo de las tareas que esperan a que el motor tenga cuota
    return [c for c in comentarios if c.startswith(f"**⏳ En espera: `{motor}` no tiene cuota ahora**")]
PY
num_de() { sed -n 's/^#\([0-9]*\) creada.*/\1/p'; }
resumen_de() { python3 -c "
import json,sys; print(json.dumps(json.loads([l for l in open(sys.argv[1], encoding='utf-8').read().splitlines() if l.startswith('{')][-1])))" "$1"; }
cat >> "$S.revlib/revlib.py" <<'PY'
import glob, sqlite3
def diagnosticos():  # comentarios de la issue con diagnóstico (#58)
    return [c for c in issue["comments"] if "**Diagnóstico:" in c]
def arreglos():
    return [c for c in issue["comments"] if "Arreglado solo" in c]
def registro():
    con = sqlite3.connect("proyectos/demo/estado/registro.db"); con.row_factory = sqlite3.Row
    return con.execute("SELECT * FROM tareas WHERE issue=?", (n,)).fetchone()
def log_de(var):
    return open(os.environ[var], encoding="utf-8").read()
PY
diag_tarea() {  # diag_tarea <nombre> <marcas> [archivos extra…] → número de la issue (P0, To Do, juez CI)
  local nombre=$1 marcas=$2; shift 2
  local args=(--archivo "docs/$nombre.md") x
  for x in "$@"; do args+=(--archivo "$x"); done
  python3 equipo.py demo tablero nueva "Diag $nombre" --agente local --prioridad P0 \
    --objetivo "Crea el archivo docs/$nombre.md con un título. $marcas" "${args[@]}" \
    --criterio "existe docs/$nombre.md" --prueba ci --todo | sed -n 's/^#\([0-9]*\) creada.*/\1/p'
}
