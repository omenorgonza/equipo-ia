# Grupo 4 del ensayo: fallos del junior, reintentos, escalado y cuotas (sección 4 septies).

echo "== 4 septies. Fallos del junior: reintento automático, escalado al senior y cuándo no se reintenta"

N=$(nueva_fallo fallo-fuera local fuera1)
python3 equipo.py demo una-vez > "$S.fallo-fuera.log" 2>&1 || true
export LOGU="$S.fallo-fuera.log"
comprobar_rev "$N" "junior fuera de alcance una vez: se reintenta solo y termina, sin Bloqueo ni archivos ajenos" <<'PY' || cat "$S.fallo-fuera.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert issue["labels"] == ["agent:local"], issue["labels"]
assert "fuera-de-alcance.txt" not in en_rama() and f"docs/fallo-fuera.md" in en_rama(), en_rama()
assert logs_agente("local") == 2 and logs_agente("claude") == 0, (logs_agente("local"), logs_agente("claude"))
assert pendientes("local") == 1, pendientes("local")
p = open(f"proyectos/demo/estado/prompts/issue-{n}.md", encoding="utf-8").read()
assert "Diff fuera de alcance: fuera-de-alcance.txt" in p and "worktree se ha limpiado" in p, p
PY

N=$(nueva_fallo fallo-junior local junior)
python3 equipo.py demo una-vez > "$S.fallo-junior.log" 2>&1 || true
export LOGU="$S.fallo-junior.log"
comprobar_rev "$N" "junior falla dos veces: pasa a claude (etiqueta, campo Agente, comentario) y claude termina" <<'PY' || cat "$S.fallo-junior.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert issue["labels"] == ["agent:claude"], issue["labels"]
assert "### Agente\n\nclaude\n" in issue["body"] and "### Agente\n\nlocal" not in issue["body"], issue["body"]
assert any("pasa a `claude`" in c and "Intento 2 (local" in c for c in issue["comments"]), issue["comments"]
assert en_rama("docs/fallo-junior.md") == "# Hecho por el equipo\n", "claude no partió de un worktree limpio"
assert logs_agente("local") == 2 and logs_agente("claude") == 1, (logs_agente("local"), logs_agente("claude"))
assert pendientes("local") == 2 and pendientes("claude") == 0, (pendientes("local"), pendientes("claude"))
assert "[claude]" in pr["title"] and "autor: claude" in com[0], (pr["title"], com)
p = open(f"proyectos/demo/estado/prompts/issue-{n}.md", encoding="utf-8").read()
assert "ha escalado a ti, el agente senior" in p and "Intento 2 (local" in p, p
PY


N=$(nueva_fallo fallo-cuota local cuota)
python3 equipo.py demo una-vez > "$S.fallo-cuota.log" 2>&1 || true
export LOGU="$S.fallo-cuota.log"
comprobar_rev "$N" "cuota agotada (#176): sin Bloqueo; en To Do con el aviso, motor en pausa y sin reintento ni escalado" <<'PY' || cat "$S.fallo-cuota.log"
from revlib import *
assert campos["Estado"] == "To Do" and not campos.get("Bloqueo"), campos
assert issue["labels"] == ["agent:local"] and logs_agente("local") == 1 and logs_agente("claude") == 0, issue["labels"]
a = avisos_cuota()
assert len(a) == 1 and "Sin cuota: local · autor · hora de renovación desconocida, reintento a las" in a[0], issue["comments"]
q = cuotas()["local"]
assert q["papel"] == "autor" and not q["hora_conocida"] and q["intentos"] == 1 and q["avisado_sin_cuota"], q
assert registro_estado() == "pendiente" and pendientes("local") == 0
PY
# Ya hay cuota: sin la marca del guion y con el reloj simulado pasada la hora del reintento, la tarea se retoma sola
quitar_marca "$N" "[FALLO:cuota]"
EQUIPO_AHORA=$(renueva_de local) python3 equipo.py demo una-vez > "$S.fallo-cuota2.log" 2>&1 || true
export LOGU="$S.fallo-cuota2.log"
comprobar_rev "$N" "cuota agotada (#176): pasada la hora del reintento, la tarea se retoma sola y local vuelve a estar disponible" <<'PY' || cat "$S.fallo-cuota2.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert logs_agente("local") == 1 and "local" not in cuotas(), cuotas()
assert len(avisos_cuota()) == 1 and len(avisos_disponible("local")) == 1, issue["comments"]
PY

config_demo ollama_url '"http://127.0.0.1:9"'
N=$(nueva_fallo fallo-ollama local ok)
python3 equipo.py demo una-vez > "$S.fallo-ollama.log" 2>&1 || true
export LOGU="$S.fallo-ollama.log"
config_demo restaurar
comprobar_rev "$N" "Ollama caído: pasa directamente al senior y termina sin pausa" <<'PY' || cat "$S.fallo-ollama.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert issue["labels"] == ["agent:claude"], issue["labels"]
assert (logs_agente("local"), logs_agente("claude")) == (1, 1)
assert any("pasa a `claude`" in c and "Ollama no responde" in c for c in issue["comments"]), issue["comments"]
PY

N=$(nueva_fallo fallo-todos local todos)
python3 equipo.py demo una-vez > "$S.fallo-todos.log" 2>&1 || true
export LOGU="$S.fallo-todos.log"
comprobar_rev "$N" "también falla el senior: Bloqueo con el historial de los intentos" <<'PY' || cat "$S.fallo-todos.log"
from revlib import *
b = campos.get("Bloqueo") or ""
assert campos["Estado"] == "To Do" and "3 intento(s): local ✗, local ✗, claude ✗" in b, campos
assert issue["labels"] == ["agent:claude"], issue["labels"]
assert "Historial de intentos" in issue["comments"][-1] and "Intento 3 (claude" in issue["comments"][-1], issue["comments"]
assert pendientes("local") == 2 and pendientes("claude") == 0, (pendientes("local"), pendientes("claude"))
PY

config_demo escalar_fallos '"false"'  # como texto, tal como lo escribiría alguien a mano en el config.json
N=$(nueva_fallo fallo-sin-escalar local fuera1)
python3 equipo.py demo una-vez > "$S.fallo-sin.log" 2>&1 || true
export LOGU="$S.fallo-sin.log"
config_demo restaurar
comprobar_rev "$N" "escalar_fallos: \"false\" (texto) en el config.json → Bloqueo al primer fallo, como antes" <<'PY' || cat "$S.fallo-sin.log"
from revlib import *
b = campos.get("Bloqueo") or ""
assert campos["Estado"] == "To Do" and "Diff fuera de alcance: fuera-de-alcance.txt" in b and "intento(s)" not in b, campos
assert issue["labels"] == ["agent:local"] and logs_agente("local") == 1, (issue["labels"], logs_agente("local"))
assert pendientes("local") == 1, pendientes("local")
PY

config_demo fallos_para_escalar 1
N=$(nueva_fallo fallo-uno local junior1)
python3 equipo.py demo una-vez > "$S.fallo-uno.log" 2>&1 || true
export LOGU="$S.fallo-uno.log"
config_demo restaurar
comprobar_rev "$N" "fallos_para_escalar: 1 → el junior que falla una vez pasa directamente al senior" <<'PY' || cat "$S.fallo-uno.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert issue["labels"] == ["agent:claude"] and "### Agente\n\nclaude\n" in issue["body"], (issue["labels"], issue["body"])
assert logs_agente("local") == 1 and logs_agente("claude") == 1, (logs_agente("local"), logs_agente("claude"))
assert any("pasa a `claude`" in c and "intentado 1 vez " in c for c in issue["comments"]), issue["comments"]
PY
# Óscar devuelve la tarea al junior: etiqueta otra vez en local y reanudar desde el agente.
NR="$N" python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
s["issues"][f"oscar/demo-app#{os.environ['NR']}"]["labels"] = ["agent:local"]
json.dump(s, open(st, "w"))
PY
python3 equipo.py demo reanudar "$N" --desde agente > /dev/null
python3 equipo.py demo una-vez > "$S.fallo-uno2.log" 2>&1 || true
export LOGU="$S.fallo-uno2.log"
comprobar_rev "$N" "etiqueta devuelta al junior tras escalar: manda la etiqueta, campo Agente al día y sin Bloqueo" <<'PY' || cat "$S.fallo-uno2.log"
from revlib import *
import sqlite3
b = campos.get("Bloqueo") or ""
assert "no coincide" not in b and campos["Estado"] == "Testing / Review", campos
assert issue["labels"] == ["agent:local"] and "### Agente\n\nlocal\n" in issue["body"], (issue["labels"], issue["body"])
assert logs_agente("local") == 1 and logs_agente("claude") == 0, (logs_agente("local"), logs_agente("claude"))
f = sqlite3.connect("proyectos/demo/estado/registro.db").execute(
    "SELECT agente, tiempos FROM tareas WHERE issue=?", (n,)).fetchone()
t = json.loads(f[1] or "{}")
assert f[0] == "local" and "escalada_fallos" not in t and not t.get("fallos_cuenta"), (f[0], t.get("escalada_fallos"))
PY

config_demo fallos_para_escalar 3
N=$(nueva_fallo fallo-tres local junior)
python3 equipo.py demo una-vez > "$S.fallo-tres.log" 2>&1 || true
export LOGU="$S.fallo-tres.log"
config_demo restaurar
comprobar_rev "$N" "fallos_para_escalar: 3 → el junior tiene tres intentos y después termina el senior" <<'PY' || cat "$S.fallo-tres.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert issue["labels"] == ["agent:claude"], issue["labels"]
assert logs_agente("local") == 3 and logs_agente("claude") == 1, (logs_agente("local"), logs_agente("claude"))
assert any("pasa a `claude`" in c and "intentado 3 veces" in c and "Intento 3 (local" in c for c in issue["comments"]), issue["comments"]
assert pendientes("local") == 3, pendientes("local")
PY

config_demo espera_reintento_s 0
N=$(nueva_fallo fallo-red local junior)
FAKE_GH_RED_ETIQUETAS=agent:claude python3 equipo.py demo una-vez > "$S.fallo-red.log" 2>&1 || true
export LOGU="$S.fallo-red.log"
config_demo restaurar
comprobar_rev "$N" "corte de red al cambiar la etiqueta durante el escalado: sin tercer intento del junior y senior en limpio" <<'PY' || cat "$S.fallo-red.log"
from revlib import *
assert os.path.exists(os.environ["FAKE_GH_STATE"] + f".red-etiquetas-{n}"), "el corte de red no se simuló"
assert "error transitorio de red" in open(os.environ["LOGU"], encoding="utf-8").read()
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert issue["labels"] == ["agent:claude"] and "### Agente\n\nclaude\n" in issue["body"], (issue["labels"], issue["body"])
assert logs_agente("local") == 2 and logs_agente("claude") == 1, (logs_agente("local"), logs_agente("claude"))
assert en_rama("docs/fallo-red.md") == "# Hecho por el equipo\n", "claude no partió de un worktree limpio"
assert len([c for c in issue["comments"] if "pasa a `claude`" in c]) == 1, issue["comments"]
PY

N=$(nueva_fallo fallo-reanuda local cuota2)
python3 equipo.py demo una-vez > "$S.fallo-reanuda.log" 2>&1 || true
export LOGU="$S.fallo-reanuda.log"
comprobar_rev "$N" "el junior falla y después agota la cuota: sin Bloqueo, espera en To Do tras dos intentos (#176)" <<'PY' || cat "$S.fallo-reanuda.log"
from revlib import *
assert campos["Estado"] == "To Do" and not campos.get("Bloqueo"), campos
assert issue["labels"] == ["agent:local"] and logs_agente("local") == 2 and logs_agente("claude") == 0, issue["labels"]
assert "local" in cuotas() and len(avisos_cuota()) == 1 and registro_estado() == "pendiente", (cuotas(), issue["comments"])
PY
# Sin `reanudar`: a la hora del reintento (reloj simulado) la tarea se retoma sola
EQUIPO_AHORA=$(renueva_de local) python3 equipo.py demo una-vez > "$S.fallo-reanuda2.log" 2>&1 || true
export LOGU="$S.fallo-reanuda2.log"
comprobar_rev "$N" "a la hora del reintento se retoma sola y el junior solo tiene el intento que le quedaba" <<'PY' || cat "$S.fallo-reanuda2.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert issue["labels"] == ["agent:claude"], issue["labels"]
assert logs_agente("local") == 1 and logs_agente("claude") == 1, (logs_agente("local"), logs_agente("claude"))
# local ha respondido sin quejarse de la cuota (aunque fallara la tarea): vuelve a estar disponible, con un solo aviso
assert "local" not in cuotas() and len(avisos_disponible("local")) == 1 and len(avisos_cuota()) == 1, issue["comments"]
PY

N=$(nueva_fallo fallo-alterno local alterno)
ci_demo failure
python3 equipo.py demo una-vez > "$S.fallo-alterno.log" 2>&1 || true
ci_demo success
export LOGU="$S.fallo-alterno.log"
comprobar_rev "$N" "junior falla una vez, termina y la CI sale en rojo: el contador de intentos vuelve a cero" <<'PY' || cat "$S.fallo-alterno.log"
from revlib import *
import sqlite3
assert campos["Estado"] == "To Do" and "CI en rojo" in (campos.get("Bloqueo") or ""), campos
assert logs_agente("local") == 2 and logs_agente("claude") == 0, (logs_agente("local"), logs_agente("claude"))
t = json.loads(sqlite3.connect("proyectos/demo/estado/registro.db").execute(
    "SELECT tiempos FROM tareas WHERE issue=?", (n,)).fetchone()[0] or "{}")
assert not t.get("fallos_cuenta") and not t.get("fallos_agente"), t
PY
python3 equipo.py demo reanudar "$N" --desde agente > /dev/null
python3 equipo.py demo una-vez > "$S.fallo-alterno2.log" 2>&1 || true
export LOGU="$S.fallo-alterno2.log"
comprobar_rev "$N" "tras la CI en rojo y reanudar --desde agente, el junior tiene sus intentos completos" <<'PY' || cat "$S.fallo-alterno2.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert issue["labels"] == ["agent:local"], issue["labels"]  # falla una vez y repite él: sin escalar a claude
assert logs_agente("local") == 2 and logs_agente("claude") == 0, (logs_agente("local"), logs_agente("claude"))
PY

N=$(nueva_fallo etiqueta-mala local ok)
NR="$N" python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
s["issues"][f"oscar/demo-app#{os.environ['NR']}"]["labels"] = ["agent:local", "agent:claude"]
json.dump(s, open(st, "w"))
PY
config_demo agentes '{"apagado": {"activo": false, "etiqueta": "agent:apagado", "proveedor": "ollama", "modelo": "ollama/x"}}'
python3 equipo.py demo una-vez > "$S.etiqueta-mala.log" 2>&1 || true
config_demo restaurar
comprobar_rev "$N" "Bloqueo por etiqueta no válida: solo lista los agentes activos" <<'PY' || cat "$S.etiqueta-mala.log"
from revlib import *
b = campos.get("Bloqueo") or ""
assert "exactamente una etiqueta de agente" in b and "agent:local" in b and "agent:claude" in b, b
assert "agent:apagado" not in b, b
PY

