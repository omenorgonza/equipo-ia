# Montaje común de todos los grupos del ensayo (secciones 1 a 4). Lo carga ensayo_completo.sh con `.`:
# usa S, ORIG, ok, mal y parar_ollama de allí. Cada grupo monta su propio laboratorio en $S (p. ej. /tmp/sim-ci-g3)
# con su propio Ollama simulado en un puerto libre, así que dos grupos a la vez no comparten estado ni servicios.
# Los OK del montaje salen como «MONTAJE OK» en todos los grupos y el lanzador los suma UNA sola vez: sus
# repeticiones no pueden tapar comprobaciones perdidas de un grupo.
#
# montar_simulacion.sh arranca el Ollama simulado en el puerto fijo 11999 y antes mata cualquier fake_ollama.py
# (pkill): dos montajes a la vez se cortarían el uno al otro. Por eso se ejecuta una copia adaptada, sin el pkill y
# con el puerto del grupo, que queda en $S.ollama-puerto para que el lanzador pare solo ese servidor al terminar.
parar_ollama
rm -rf "$S" "$S".*
mkdir -p "$(dirname "$S")"
# Configuración de git aislada: los remotos simulados (url.insteadOf) no se mezclan con otras simulaciones.
export GIT_CONFIG_GLOBAL="$S.gitconfig"
: > "$GIT_CONFIG_GLOBAL"
git config --global user.email "ci@equipo-ia.local"
git config --global user.name "IA-Team CI"
git config --global init.defaultBranch main

echo "== 1. Montar el laboratorio simulado (piloto v3: issues, caída tras push, migración a tablero)"
ENSAYO_OLLAMA=$(python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
echo "$ENSAYO_OLLAMA" > "$S.ollama-puerto"
ENSAYO_MONTAR=$(sed -e '/^pkill -f fake_ollama\.py/d' -e "s/11999/$ENSAYO_OLLAMA/g" \
  "$ORIG/pruebas-dobles/montar_simulacion.sh")
# La copia no debe conservar el pkill ni el puerto fijo, y el puerto nuevo debe estar en la config, env.sh y el arranque.
if grep -qE 'pkill|11999' <<< "$ENSAYO_MONTAR" || [ "$(grep -c "$ENSAYO_OLLAMA" <<< "$ENSAYO_MONTAR")" -lt 3 ]; then
  echo "FALLO no pude adaptar montar_simulacion.sh al Ollama propio del grupo (¿ha cambiado?): revisa ensayo/montaje.sh"
  exit 1
fi
# Con `bash -c`, $0 es la ruta real del script: montar_simulacion.sh calcula ORIG a partir de ella.
bash -c "$ENSAYO_MONTAR" "$ORIG/pruebas-dobles/montar_simulacion.sh" "$S" > "$S.montaje.log" 2>&1 \
  || { cat "$S.montaje.log"; exit 1; }
cd "$S/lab"
# shellcheck disable=SC1091
. "$S/env.sh"
python3 -c "import os, urllib.request; urllib.request.urlopen(os.environ['FAKE_OLLAMA'] + '/api/tags', timeout=5)" \
  && [ "$FAKE_OLLAMA" = "http://127.0.0.1:$ENSAYO_OLLAMA" ] && grep -q "127.0.0.1:$ENSAYO_OLLAMA" config.json \
  && ok "Ollama simulado propio del grupo (puerto $ENSAYO_OLLAMA)" || mal "Ollama simulado propio del grupo"
mkdir -p "$S/remotos"; export FAKE_GH_REMOTOS="$S/remotos"
export EQUIPO_IA_NOTIFICAR=0  # sin globos de Windows durante el ensayo (la sección 4 undecies prueba la notificación)

echo "== 2. Ensayos de aceptación del tablero"
# #331: las propuestas de mantenimiento nuevas van a Backlog. Mientras ensayo_tablero.py espere Planning en
# «aviso-duplicado», se adapta esa función en la copia del laboratorio (no en el repo).
python3 - <<'PY' || mal "no pude adaptar aviso-duplicado de ensayo_tablero.py a Backlog (#331)"
import re
from pathlib import Path
if "tablero.mover(item, T.BACKLOG)" in Path(".equipo-ia/mantenimiento.py").read_text(encoding="utf-8"):
    p = Path("ensayo_tablero.py"); s = p.read_text(encoding="utf-8")
    m = re.search(r"def cmd_aviso_duplicado\(.*?(?=\n\ndef )", s, re.S)
    assert m, "no encuentro cmd_aviso_duplicado"
    p.write_text(s[:m.start()] + m.group(0).replace("T.PLANNING", "T.BACKLOG") + s[m.end():], encoding="utf-8")
PY
python3 ensayo_tablero.py todos > "$S.tablero.log" 2>&1 || true
grep -E "^  (OK|FALLO)" "$S.tablero.log" || { tail -40 "$S.tablero.log"; mal "ensayo_tablero no terminó"; }
grep -qE "^  FALLO" "$S.tablero.log" && mal "algún ensayo del tablero falló" || ok "ensayos del tablero"

echo "== 3. Multiproyecto: migrar, crear proyecto nuevo con CI"
python3 equipo.py migrar > /dev/null && [ -f proyectos/ensayo/config.json ] && ok "migración a proyectos/ensayo" || mal "migración"
python3 equipo.py ensayo estado > /dev/null && ok "ensayo sigue operativo tras migrar" || mal "ensayo tras migrar"
NOMBRE_EQUIPO=$(python3 -c 'import equipo as E; print(E.C.nombre_equipo(E.equipo_cfg()))')
export NOMBRE_EQUIPO
NOMBRE_EQUIPO_HTML=$(python3 -c 'import html, os; print(html.escape(os.environ["NOMBRE_EQUIPO"]))')
export TITULO_TABLERO_DEMO="$NOMBRE_EQUIPO · demo"
python3 equipo.py nuevo demo --repo demo-app --stack python --descripcion "Proyecto de prueba de la CI" > "$S.nuevo.log" 2>&1 \
  && ok "nuevo proyecto con andamiaje" || { tail -20 "$S.nuevo.log"; mal "nuevo proyecto"; }
python3 -c "import json;c=json.load(open('proyectos/demo/config.json'));assert c['ci']['checks']==['pruebas'];assert c['fuente_cola']=='tablero'" \
  && ok "config del proyecto nuevo" || mal "config del proyecto nuevo"
# El laboratorio simulado es una copia del repo real: su origin/main no dice nada del código del ensayo. El aviso de
# código sin cargar (#58) se prueba aparte, con un repo propio (sección 4 undecies).
python3 -c "
import json
for p in ('proyectos/demo/config.json', 'proyectos/ensayo/config.json'):
    c = json.load(open(p)); c['diagnosticos'] = {'comprobar_codigo_min': 0}
    # Los worktrees se quedan en proyectos/<p>/worktrees (dentro del lab simulado, que es un repo): el ensayo los
    # busca ahí y así el vigía de #142 vigila el lab en todas las tareas. La carpeta automática se prueba en la 6 bis.
    c['carpeta_worktrees'] = 'worktrees'
    json.dump(c, open(p, 'w'), indent=2)" \
  || mal "no pude preparar la configuración de los proyectos del ensayo"
python3 -c "
import json; import equipo as E
c=json.load(open('proyectos/demo/config.json')); e=json.load(open('proyectos/ensayo/config.json'))
assert c.get('color') in E.PALETA and e.get('color') in E.PALETA, (c.get('color'), e.get('color'))
assert c['color'] != e['color'], 'dos proyectos con el mismo color por defecto'
h=open('panel.html').read(); assert len(E.PALETA) == 8 and all('.c-'+x in h for x in E.PALETA)" \
  && ok "color por defecto de los proyectos (paleta de 8)" || mal "color por defecto"
python3 -c "
import json,os; s=json.load(open(os.environ['FAKE_GH_STATE']))
p=[p for p in s['projects'].values() if p['title']==os.environ['TITULO_TABLERO_DEMO']][0]
assert p.get('copiado_de'), 'el tablero no se copió de la plantilla'" && ok "tablero copiado de la plantilla" || mal "plantilla del tablero"

grep -Fq "Proyecto gestionado por $NOMBRE_EQUIPO." proyectos/demo/repo/README.md \
  && git -C proyectos/demo/repo log -1 --format=%s | grep -Fq "$NOMBRE_EQUIPO: tablero" \
  && ok "nombre del equipo en el README y el commit de instalación" || mal "nombre en el README o el commit"

python3 - <<'PY' && ok "renombrar anticipa el cambio y lo aplica solo con --si" || mal "renombrar el tablero"
import json, os
from pathlib import Path
import equipo as E

cfg = E.cfg_proyecto("demo")
tablero = cfg["tablero"]
numero = str(tablero["numero"])
estado = Path(os.environ["FAKE_GH_STATE"])
original = os.environ["TITULO_TABLERO_DEMO"]
esperado = f"{os.environ['NOMBRE_EQUIPO']} · {cfg['repo'].split('/')[1]}"

def titulo_simulado():
    return json.loads(estado.read_text(encoding="utf-8"))["projects"][numero]["title"]

assert esperado != original and titulo_simulado() == original
try:
    vista = E.script("demo", "tablero.py", "renombrar", capturar=True)
    assert vista.returncode == 0, vista.stderr
    assert f"Título actual: {original}" in vista.stdout, vista.stdout
    assert f"Título nuevo: {esperado}" in vista.stdout and "--si" in vista.stdout, vista.stdout
    assert titulo_simulado() == original
    cambio = E.script("demo", "tablero.py", "renombrar", "--si", capturar=True)
    assert cambio.returncode == 0, cambio.stderr
    assert titulo_simulado() == esperado
finally:
    E.gh("project", "edit", numero, "--owner", tablero["owner"], "--title", original)
PY

echo "== 4. CI del proyecto como juez: rojo → bloqueo con log → reintento → verde"
python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
s["workflows"]["oscar/demo-app"] = {"path": ".github/workflows/pruebas.yml", "checks": ["pruebas"], "main": "success"}
s["ci"]["oscar/demo-app"] = "failure"
json.dump(s, open(st, "w"))
c = json.load(open("proyectos/demo/config.json")); c["ci"]["intervalo_s"] = 1; c["ci"]["timeout_s"] = 60
json.dump(c, open("proyectos/demo/config.json", "w"), indent=2)
PY
N=$(python3 equipo.py demo tablero nueva "Tarea de CI" --agente local --objetivo "Crea el archivo docs/ci.md con un título." \
  --archivo "docs/ci.md" --criterio "existe docs/ci.md" --prueba ci --todo | sed -n 's/^#\([0-9]*\) creada.*/\1/p')
[ -n "$N" ] && ok "tarea creada (#$N)" || mal "no se creó la tarea"
python3 equipo.py demo una-vez > "$S.ci1.log" 2>&1 || true
grep -q "CI en rojo" "$S.ci1.log" && ok "CI en rojo bloquea la tarea" || { cat "$S.ci1.log"; mal "CI en rojo"; }
N="$N" python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
s["ci"]["oscar/demo-app"] = "success"
# Marca la descripción actual de la PR abierta de la tarea: el reproceso debe sustituirla.
for p in s["prs"]:
    if p["repo"] == "oscar/demo-app" and p["state"] == "OPEN" and p["head"].endswith(f"/issue-{os.environ['N']}"):
        p["body"] = "DESCRIPCION-ANTERIOR\n" + p.get("body", "")
s["calls"] = []
json.dump(s, open(st, "w"))
PY
python3 equipo.py demo reanudar "$N" --desde agente > /dev/null
python3 equipo.py demo una-vez > "$S.ci2.log" 2>&1 || true
grep -q "CI en verde" "$S.ci2.log" && ok "reintento con el log de la CI y CI en verde" || { cat "$S.ci2.log"; mal "CI en verde"; }
N="$N" python3 - <<'PY' && ok "descripción de la PR abierta actualizada por PATCH REST" || mal "descripción de la PR no actualizada"
import json, os
s = json.load(open(os.environ["FAKE_GH_STATE"]))
prs = [p for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["state"] == "OPEN"
       and p["head"].endswith(f"/issue-{os.environ['N']}")]
assert len(prs) == 1, f"se esperaba una sola PR abierta de la tarea: {prs}"
b = prs[0]["body"]
assert "DESCRIPCION-ANTERIOR" not in b, "la descripción no cambió"
assert f"Closes #{os.environ['N']}" in b and "CI del proyecto" in b, b
assert "api -X PATCH" in s["calls"], s["calls"]
assert not any(c.startswith("pr edit") for c in s["calls"]), s["calls"]
PY
grep -q '"pr", "edit"' "$ORIG/coordinador.py" && mal "coordinador.py aún usa gh pr edit" || ok "coordinador.py no usa gh pr edit"
grep -q "la CI del proyecto falló" "proyectos/demo/estado/prompts/issue-$N.md" && ok "el agente recibió el log del fallo" || mal "log de CI en el prompt"
