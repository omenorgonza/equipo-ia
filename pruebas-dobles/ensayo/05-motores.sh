# Grupo 5 del ensayo: motores del equipo (Codex, segundo local, cadena de escalado, turnos de GPU) y agentes locales
# que se desbordan (secciones 4 novies y 4 novies bis). Van juntas: la segunda usa la configuración de motores
# que monta la primera y la restaura al final. 4 novies ter (M5 de #469) no usa el laboratorio: dos_proyectos.py.

echo "== 4 novies. Motores del equipo: Codex (autor y revisor), segundo agente local, cadena de escalado y turnos de GPU"
grep -q '"--standalone"' coordinador.py && ok "opencode se invoca con --standalone" || mal "opencode sin --standalone"
python3 - <<'PY' && ok "sin las claves nuevas: sin cadena, sin reservas y los agentes nuevos del ejemplo apagados" || mal "claves nuevas por defecto"
import json
import coordinador as C
assert C.normalizar_cadena(None) == [] and C.normalizar_cadena("local") == [] and C.REVISION_DEFECTO["reservas"] == {}
assert C.normalizar_cadena([" local", "local", 3, "claude"]) == ["local", "claude"]
ej = json.load(open("config.example.json"))
assert all(ej["agentes"][a].get("activo") is False for a in ("codex", "local-plus")), ej["agentes"]
assert "cadena_escalado" not in ej and ej["revision"]["revisores"] == {"local": "claude", "claude": "claude"}
a = C.args_codex(["exec", "--sandbox", "workspace-write", "--full-auto", "-c", "sandbox_mode=danger-full-access",
                  "-c", "model=gpt-x"], solo_lectura=True)
assert a == ["exec", "-c", "model=gpt-x", "--sandbox", "read-only", "--json", "-"], a
assert C.args_codex(["exec", "--sandbox", "workspace-write"]) == ["exec", "--sandbox", "workspace-write", "--json", "-"]
PY
cp proyectos/demo/config.json "$S.demo-sin-motores.json"
MOTORES_D="$PWD/pruebas-dobles" python3 - <<'PY'
import json, os
d = os.environ["MOTORES_D"]
ruta = "proyectos/demo/config.json"; c = json.load(open(ruta))
c["agentes"] = {
    "codex": {"activo": True, "etiqueta": "agent:codex", "proveedor": "codex", "bin": ["python3", f"{d}/fake_codex.py"],
              "args": ["exec", "--sandbox", "workspace-write"]},
    "local-plus": {"activo": True, "etiqueta": "agent:local-plus", "proveedor": "ollama",
                   "bin": ["python3", f"{d}/fake_agente.py"], "modelo": "ollama/gpt-oss:20b-32k",
                   "args_extra": ["--auto", "--agent", "build"]}}
c["revision"] = {"revisores": {"claude": "codex", "codex": "claude", "local-plus": "claude"}, "reservas": {"codex": "claude"}}
c["cadena_escalado"] = ["local", "local-plus", "claude"]
c["espera_reintento_s"] = 0
json.dump(c, open(ruta, "w"), indent=2)
PY
cp proyectos/demo/config.json "$S.demo-motores.json"
export FAKE_CODEX_LOG="$S.codex.log" FAKE_AGENTE_TURNOS="$S.turnos.log" FAKE_AGENTE_TURNO_S=0.5
: > "$FAKE_CODEX_LOG"; : > "$FAKE_AGENTE_TURNOS"
nueva_motor() {  # nueva_motor <nombre> <agente> <marcas del objetivo> → número de la issue
  local agente=$2 n
  [ "$2" = codex ] || [ "$2" = local-plus ] && agente=claude   # se crea como claude y se cambia la etiqueta (y el cuerpo) a mano
  n=$(python3 equipo.py demo tablero nueva "Motor $1" --agente "$agente" \
    --objetivo "Crea el archivo docs/$1.md con un título. $3" \
    --archivo "docs/$1.md" --criterio "existe docs/$1.md" --prueba ci --todo | sed -n 's/^#\([0-9]*\) creada.*/\1/p')
  [ "$agente" = "$2" ] || NR="$n" AG="$2" python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
i = s["issues"][f"oscar/demo-app#{os.environ['NR']}"]
i["labels"] = [f"agent:{os.environ['AG']}"]
i["body"] = i["body"].replace("### Agente\n\nclaude", f"### Agente\n\n{os.environ['AG']}")
json.dump(s, open(st, "w"))
PY
  echo "$n"
}

FAKE_OPENCODE_MODELOS=ollama/qwen2.5-coder:14b python3 equipo.py demo diagnostico > "$S.diag-motores.log" 2>&1 || true
python3 - "$S.diag-motores.log" <<'PY' && ok "diagnostico: estado de codex sin secretos, catálogo de OpenCode, --standalone y cadena" || { cat "$S.diag-motores.log"; mal "diagnostico de los motores"; }
import sys
t = open(sys.argv[1], encoding="utf-8").read()
for x in ("Motores del equipo:", "codex (codex, agent:codex, activo)", "codex-cli 0.0.0-fake", "Logged in using ChatGPT",
          "ollama/gpt-oss:20b-32k no está en el catálogo de OpenCode", "--standalone --model ollama/gpt-oss:20b-32k",
          "Cadena de escalado: local → local-plus → claude", "reserva si no tiene cuota: claude",
          # #187: el contexto de cada modelo local y lo que le cabe
          "contexto: por defecto del servidor", "contexto: ? (modelo no instalado)",
          "tareas que le caben (max_kb_archivos):"):
    assert x in t, x
assert t.count("tareas que le caben (max_kb_archivos):") >= 2, t   # local y local-plus (solo los locales)
assert "c2VjcmV0bw" not in t and "firma-secreta" not in t, "diagnostico muestra el token de Codex"
assert "⚠ Codex" not in t, "aviso de sesión con la cuenta ChatGPT bien iniciada"
PY
FAKE_CODEX_LOGIN=apikey python3 equipo.py demo diagnostico > "$S.diag-apikey.log" 2>&1 || true
grep -q "Codex está con una API key" "$S.diag-apikey.log" && ! grep -q "X9X9X9X9" "$S.diag-apikey.log" \
  && ok "diagnostico avisa de Codex con API key sin mostrarla" || mal "diagnostico: Codex con API key"
FAKE_CODEX_LOGIN=ninguna python3 equipo.py demo diagnostico > "$S.diag-sin-sesion.log" 2>&1 || true
grep -q "Codex sin sesión" "$S.diag-sin-sesion.log" \
  && ok "diagnostico avisa de Codex sin sesión" || mal "diagnostico: Codex sin sesión"

cp equipo.json "$S.equipo-antes.json"; cp opencode.json "$S.opencode-antes.json"
python3 equipo.py demo configurar-local --agente local-plus --modelo qwen2.5-coder:14b > "$S.conf-local.log" 2>&1 || true
python3 - "$S" <<'PY' && ok "configurar-local --agente local-plus solo cambia ese agente" || { cat "$S.conf-local.log"; mal "configurar-local --agente"; }
import json, sys
s = sys.argv[1]
c = json.load(open("proyectos/demo/config.json"))
assert c["agentes"]["local-plus"]["modelo"] == "ollama/qwen2.5-coder:14b", c["agentes"]
assert json.load(open("equipo.json")) == json.load(open(s + ".equipo-antes.json")), "cambió equipo.json (el agente local)"
assert json.load(open("opencode.json"))["model"] == json.load(open(s + ".opencode-antes.json"))["model"], "cambió opencode.json"
PY
python3 equipo.py demo configurar-local --agente codex --modelo qwen2.5-coder:14b > /dev/null 2>&1 \
  && mal "configurar-local aceptó un agente que no es local" || ok "configurar-local rechaza un agente que no es local"
cp "$S.demo-motores.json" proyectos/demo/config.json   # local-plus vuelve a su modelo (gpt-oss:20b-32k)

N=$(nueva_motor motor-codex codex "[REV:ok]")
python3 equipo.py demo una-vez > "$S.motor-codex.log" 2>&1 || true
export LOGU="$S.motor-codex.log"
comprobar_rev "$N" "tarea agent:codex de punta a punta (worktree → commit → PR → CI → revisión de claude)" <<'PY' || cat "$S.motor-codex.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert issue["labels"] == ["agent:codex"] and pr["head"] == f"agente/codex/issue-{n}", (issue["labels"], pr.get("head"))
assert logs_agente("codex") == 1 and logs_agente("claude") == 0, (logs_agente("codex"), logs_agente("claude"))
assert len(com) == 2 and all("revisor: claude" in c for c in com), com
a = codex("autor")
assert len(a) == 1 and a[0]["args"] == ["exec", "--sandbox", "workspace-write", "--json", "-"], a
assert "CI en verde" in open(os.environ["LOGU"], encoding="utf-8").read()
PY

N=$(nueva_motor motor-revcodex claude "")
python3 equipo.py demo una-vez > "$S.motor-revcodex.log" 2>&1 || true
comprobar_rev "$N" "tarea de claude revisada por codex en solo lectura" <<'PY' || cat "$S.motor-revcodex.log"
from revlib import *
assert campos["Estado"] == "Testing / Review", campos
assert len(com) == 2 and all("revisor: codex" in c for c in com), com
r = codex("revisor")
assert len(r) == 2 and all(x["args"][-4:] == ["--sandbox", "read-only", "--json", "-"] and "workspace-write" not in x["args"]
                           for x in r), r
PY

N=$(nueva_motor motor-escribe claude "[CODEX:escribe]")
python3 equipo.py demo una-vez > "$S.motor-escribe.log" 2>&1 || true
comprobar_rev "$N" "codex escribe durante la revisión: la ronda no cuenta y se descartan los cambios" <<'PY' || cat "$S.motor-escribe.log"
from revlib import *
assert campos["Estado"] == "Testing / Review", campos
assert len(com) == 3 and "no cuenta" in com[0] and "codex" in com[0] and "Revisión 1/2" in com[1], com
assert not os.path.exists(f"proyectos/demo/worktrees/issue-{n}/escrito-por-codex.txt")
PY

N=$(nueva_motor motor-revcuota claude "[CODEX:cuota]")
python3 equipo.py demo una-vez > "$S.motor-revcuota.log" 2>&1 || true
comprobar_rev "$N" "codex sin cuota y su reserva (claude) es el autor: revisa otro agente activo y queda una nota en la PR" <<'PY' || cat "$S.motor-revcuota.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
notas = [c for c in com if "nota: el revisor `codex` no tiene cuota: su reserva `claude` es el autor del cambio, así que "
         "revisa `local`" in c]
rondas = [c for c in com if "· revisor:" in c]
assert notas and len(rondas) == 2 and all("revisor: local" in c for c in rondas), com
assert "no tiene cuota" in pr["body"], pr["body"]
assert len(codex("revisor")) == 1, codex("revisor")
a = avisos_cuota()
assert len(a) == 1 and "Codex (ChatGPT Plus) · revisor · hora de renovación desconocida" in a[0], a
q = cuotas()["codex"]
assert q["papel"] == "revisor" and not q["hora_conocida"] and q["renueva"] - q["desde"] == 1800, q
PY

N=$(nueva_motor motor-revcuota2 claude "[CODEX:cuota:12] [REV:cuotaoc]")
EQUIPO_AHORA=$(renueva_de codex) python3 equipo.py demo una-vez > "$S.motor-revcuota2.log" 2>&1 || true
comprobar_rev "$N" "codex y su sustituto (local) sin cuota: manda la reserva de codex y revisa otro agente activo (local-plus)" <<'PY' || cat "$S.motor-revcuota2.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert any("nota: el revisor `local` no tiene cuota: la reserva de `codex` `claude` es el autor del cambio, así que "
           "revisa `local-plus`" in c for c in com), com
rondas = [c for c in com if "· revisor:" in c]
assert len(rondas) == 2 and all("revisor: local-plus" in c for c in rondas), rondas
assert len(codex("revisor")) == 1, codex("revisor")
a = avisos_cuota()
assert len(a) == 1 and "· revisor ·" in a[0] and "Codex (ChatGPT Plus)" not in a[0], a
q = cuotas()["codex"]
assert q["papel"] == "revisor" and q["hora_conocida"] and q["intentos"] == 2, q
assert abs(q["renueva"] - q["desde"] - 1801 - 13 * 60) < 1, q
PY

python3 - <<'PY'
import json
ruta = "proyectos/demo/config.json"; c = json.load(open(ruta))
c["agentes"]["local-plus"]["activo"] = False       # solo queda local, y se queda sin cuota en la ronda 1
json.dump(c, open(ruta, "w"), indent=2)
PY
N=$(nueva_motor motor-revcuota3 claude "[CODEX:cuota] [REV:cuotaoc]")
EQUIPO_AHORA=$(renueva_de local) python3 equipo.py demo una-vez > "$S.motor-revcuota3.log" 2>&1 || true
cp "$S.demo-motores.json" proyectos/demo/config.json
comprobar_rev "$N" "codex y su sustituto sin cuota y nadie más activo: claude revisa su propio cambio y la nota de la PR lo dice" <<'PY' || cat "$S.motor-revcuota3.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert any("el revisor `local` no tiene cuota" in c and "no hay otro agente activo que pueda revisar" in c
           and "revisa su propio cambio" in c for c in com), com
rondas = [c for c in com if "· revisor:" in c]
assert len(rondas) == 2 and "revisor: claude" in rondas[0], rondas
assert "revisa su propio cambio" in pr["body"], pr["body"]
PY

python3 - <<'PY'
import json
ruta = "proyectos/demo/config.json"; c = json.load(open(ruta))
c["agentes"]["local"] = {"activo": False}          # sin otro agente activo que pueda revisar
c["agentes"]["local-plus"]["activo"] = False
json.dump(c, open(ruta, "w"), indent=2)
PY
N=$(nueva_motor motor-revsolo claude "[CODEX:cuota]")
python3 equipo.py demo una-vez > "$S.motor-revsolo.log" 2>&1 || true
cp "$S.demo-motores.json" proyectos/demo/config.json
comprobar_rev "$N" "codex sin cuota, reserva = autor y nadie más activo: la nota de la PR dice que claude revisa su propio cambio" <<'PY' || cat "$S.motor-revsolo.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
notas = [c for c in com if "no hay otro agente activo que pueda revisar" in c and "revisa su propio cambio" in c]
rondas = [c for c in com if "· revisor:" in c]
assert notas and len(rondas) == 2 and all("revisor: claude" in c for c in rondas), com
assert "revisa su propio cambio" in pr["body"], pr["body"]
assert not codex("revisor") and not avisos_cuota(), (codex("revisor"), issue["comments"])
PY
python3 - <<'PY'
import json
from pathlib import Path
p = Path("proyectos/demo/estado/cuotas.json")
q = json.loads(p.read_text())
for motor in ("codex", "local"):
    q.pop(motor, None)
p.write_text(json.dumps(q))
PY

N=$(nueva_motor motor-cuota codex "[CODEX:cuota]")
python3 equipo.py demo una-vez > "$S.motor-cuota.log" 2>&1 || true
export LOGU="$S.motor-cuota.log"
comprobar_rev "$N" "codex sin cuota como autor (#176): sin Bloqueo, en To Do con el aviso y sin reintento ni escalado" <<'PY' || cat "$S.motor-cuota.log"
from revlib import *
assert campos["Estado"] == "To Do" and not campos.get("Bloqueo"), campos
assert issue["labels"] == ["agent:codex"] and logs_agente("codex") == 1 and logs_agente("claude") == 0, issue["labels"]
assert pendientes("codex") == 0, pendientes("codex")
a = avisos_cuota()
assert len(a) == 1 and "Sin cuota: Codex (ChatGPT Plus) · autor · hora de renovación desconocida" in a[0], issue["comments"]
q = cuotas()["codex"]
assert q["servicio"] == "Codex (ChatGPT Plus)" and q["papel"] == "autor" and not q["hora_conocida"], q
PY
# La tarjeta sale de la cola y codex recupera la cuota: los ensayos siguientes lo usan como autor y revisor
NR="$N" python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
for p in s["projects"].values():
    for it in p["items"].values():
        if it.get("issue") == f"oscar/demo-app#{os.environ['NR']}":
            it["fields"]["Estado"] = "Backlog"
json.dump(s, open(st, "w"))
q = "proyectos/demo/estado/cuotas.json"; d = json.load(open(q)); d.pop("codex", None); json.dump(d, open(q, "w"))
PY

# #176: Claude sin cuota como autor. Solo se pausa ese motor: sus tareas esperan en To Do (sin Bloqueo, con el motivo)
# y el reparto sigue con las de otros agentes; a su hora (reloj simulado con EQUIPO_AHORA) se reintentan solas.
NC1=$(nueva_motor cuota-claude1 claude "")
NC2=$(nueva_motor cuota-claude2 claude "")
NL=$(nueva_fallo cuota-local local ok)
# La pausa de Claude se aplica también cuando le toca revisar una tarea de local.
python3 - <<'PY'
import json
ruta = "proyectos/demo/config.json"
c = json.load(open(ruta))
c["revision"]["revisores"]["local"] = "claude"
c["revision"]["reservas"]["claude"] = "codex"
json.dump(c, open(ruta, "w"), indent=2)
PY
FAKE_CLAUDE_CUOTA=hora FAKE_CUOTA_ESPERA_S=5400 python3 equipo.py demo una-vez > "$S.cuota-claude1.log" 2>&1 || true
cp "$S.demo-motores.json" proyectos/demo/config.json
export LOGU="$S.cuota-claude1.log"
NC2="$NC2" NL="$NL" comprobar_rev "$NC1" "Claude sin cuota con hora de renovación: aviso con «Claude (Pro)», «autor» y HH:MM, cuotas.json con esa hora, en To Do sin Bloqueo y la tarea de local avanza en la misma pasada" <<'PY' || cat "$S.cuota-claude1.log"
from revlib import *
import time
assert campos["Estado"] == "To Do" and not campos.get("Bloqueo"), campos
assert logs_agente("claude") == 1 and registro_estado() == "pendiente", (logs_agente("claude"), registro_estado())
q = cuotas()["claude"]
assert q["servicio"] == "Claude (Pro)" and q["papel"] == "autor" and q["hora_conocida"] and q["intentos"] == 1, q
assert time.time() + 5300 < q["renueva"] < time.time() + 5600, q
hhmm = time.strftime("%H:%M", time.localtime(q["renueva"]))
nc2, nl = int(os.environ["NC2"]), int(os.environ["NL"])
a = avisos_cuota(issue["comments"] + de(nc2)["comments"])                    # un solo aviso por pausa del motor
assert len(a) == 1 and a[0].startswith("**⏸ Sin cuota: Claude (Pro) · autor · se renueva a las ") and hhmm in a[0], (hhmm, a)
assert campos_n(nc2)["Estado"] == "To Do" and not campos_n(nc2).get("Bloqueo"), campos_n(nc2)
for k in (n, nc2):  # cada tarea de Claude tiene su motivo visible: el aviso o el comentario de espera, uno solo
    c = de(k)["comments"]
    assert len(avisos_cuota(c)) + len(esperas(c)) == 1, (k, c)
assert campos_n(nl)["Estado"] == "Testing / Review" and not campos_n(nl).get("Bloqueo"), campos_n(nl)
pr_local = next(p for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["head"].endswith(f"/issue-{nl}"))
rondas = [c for c in pr_local["comments"] if "· revisor:" in c]
assert len(rondas) == 2 and all("revisor: codex" in c for c in rondas), rondas
r = resumen_de()
assert n in r.get("sin_cuota", []) and nl in r.get("revision", []), r          # local avanza en la misma pasada
# NC2 esperaba turno detrás de NC1 (max_por_proveedor: 1): al quedarse Claude sin cuota ya espera por la cuota
assert nc2 in r.get("sin_cuota", []) and nc2 not in r.get("en_espera", []), r
PY
FAKE_CLAUDE_CUOTA=hora python3 equipo.py demo una-vez > "$S.cuota-claude2.log" 2>&1 || true
export LOGU="$S.cuota-claude2.log"
NC2="$NC2" comprobar_rev "$NC1" "Claude sin cuota: antes de la hora no recibe tareas; esperan en To Do con el motivo, sin repetir avisos" <<'PY' || cat "$S.cuota-claude2.log"
from revlib import *
nc2 = int(os.environ["NC2"])
assert "invocando agente 'claude'" not in open(os.environ["LOGU"], encoding="utf-8").read(), "claude recibió una tarea sin cuota"
assert campos["Estado"] == "To Do" and campos_n(nc2)["Estado"] == "To Do" and not campos_n(nc2).get("Bloqueo")
r = resumen_de()
assert n in r.get("sin_cuota", []) and nc2 in r.get("sin_cuota", []), r
# ni avisos repetidos ni tareas sin motivo: cada una conserva exactamente un aviso o un comentario de espera
assert len(avisos_cuota(issue["comments"] + de(nc2)["comments"])) == 1, (issue["comments"], de(nc2)["comments"])
for k in (n, nc2):
    c = de(k)["comments"]
    assert len(avisos_cuota(c)) + len(esperas(c)) == 1, (k, c)
PY
RENUEVA=$(renueva_de claude 2>/dev/null || echo 0)
EQUIPO_AHORA=$RENUEVA python3 equipo.py demo una-vez > "$S.cuota-claude3.log" 2>&1 || true
EQUIPO_AHORA=$RENUEVA python3 equipo.py demo una-vez > "$S.cuota-claude4.log" 2>&1 || true   # NC2, si esperó turno
export LOGU="$S.cuota-claude3.log"
NC2="$NC2" comprobar_rev "$NC1" "Claude sin cuota: pasada la hora de renovación (reloj simulado) se reintenta sola; un aviso «sin cuota» y uno «vuelve a estar disponible»" <<'PY' || cat "$S.cuota-claude3.log" "$S.cuota-claude4.log"
from revlib import *
nc2 = int(os.environ["NC2"])
assert logs_agente("claude") == 1, logs_agente("claude")                       # en la pasada siguiente a la hora
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert campos_n(nc2)["Estado"] == "Testing / Review" and not campos_n(nc2).get("Bloqueo"), campos_n(nc2)
assert "claude" not in cuotas(), cuotas()
todos = issue["comments"] + de(nc2)["comments"]
assert len(avisos_cuota(todos)) == 1 and len(avisos_disponible("claude", todos)) == 1, todos
PY

# Sin hora de renovación: reintentos a +30 min, +1 h, +2 h, +4 h, +4 h (reloj simulado) y un solo aviso en total
NC3=$(nueva_motor cuota-claude3 claude "")
T=$(date +%s)
: > "$S.cuota-esperas"
for k in 1 2 3 4 5; do
  EQUIPO_AHORA=$T FAKE_CLAUDE_CUOTA=sinhora python3 equipo.py demo una-vez > "$S.cuota-sinhora$k.log" 2>&1 || true
  R=$(renueva_de claude 2>/dev/null || echo 0)
  echo "$T $R" >> "$S.cuota-esperas"
  T=$R
done
EQUIPO_AHORA=$T python3 equipo.py demo una-vez > "$S.cuota-sinhora6.log" 2>&1 || true
export LOGU="$S.cuota-sinhora6.log"
ESPERAS="$S.cuota-esperas" comprobar_rev "$NC3" "Claude sin cuota y sin hora: reintentos a +30 min, +1 h, +2 h, +4 h, +4 h; después vuelve y termina, con un aviso de cada" <<'PY' || cat "$S.cuota-sinhora"*.log
from revlib import *
pares = [tuple(map(int, l.split())) for l in open(os.environ["ESPERAS"]) if l.strip()]
assert [r - 1 - t for t, r in pares] == [1800, 3600, 7200, 14400, 14400], pares
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert logs_agente("claude") == 1 and "claude" not in cuotas(), cuotas()
a = avisos_cuota()
assert len(a) == 1 and "Sin cuota: Claude (Pro) · autor · hora de renovación desconocida, reintento a las" in a[0], a
assert len(avisos_disponible("claude")) == 1 and not esperas(issue["comments"]), issue["comments"]
PY
# Un reintento que agota el tiempo máximo o no encuentra el ejecutable no confirma que el motor tenga cuota: la
# pausa sigue; uno que termina por sí mismo (aunque falle por otra cosa) sí
python3 - <<'PY' || mal "#176: un tiempo máximo excedido no debe dar el motor por disponible"
import subprocess, sys
sys.argv = ["coordinador.py"]
import coordinador as C
r = subprocess.CompletedProcess(["claude"], -9, "", ""); r.timeout = True
assert not C.motor_respondio(r)
assert not C.motor_respondio(subprocess.CompletedProcess(["claude"], 127, "", ""))
assert C.motor_respondio(subprocess.CompletedProcess(["claude"], 1, "", "boom"))
PY

N=$(nueva_fallo motor-cadena local junior)
python3 equipo.py demo una-vez > "$S.motor-cadena.log" 2>&1 || true
export LOGU="$S.motor-cadena.log"
comprobar_rev "$N" "cadena_escalado local → local-plus → claude: dos fallos en cada escalón y termina claude" <<'PY' || cat "$S.motor-cadena.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert issue["labels"] == ["agent:claude"] and "### Agente\n\nclaude\n" in issue["body"], (issue["labels"], issue["body"])
assert (logs_agente("local"), logs_agente("local-plus"), logs_agente("claude")) == (2, 2, 1), \
    (logs_agente("local"), logs_agente("local-plus"), logs_agente("claude"))
assert any("pasa a `local-plus` (siguiente en la cadena de escalado)" in c for c in issue["comments"]), issue["comments"]
assert any("pasa a `claude` (senior)" in c and "`local-plus` la ha intentado 2 veces" in c for c in issue["comments"])
assert pendientes("local") == 2 and pendientes("local-plus") == 2 and pendientes("claude") == 0
t = [x for x in turnos() if not x["revisor"]]
assert [x["modelo"] for x in t] == ["ollama/qwen2.5-coder:14b"] * 2 + ["ollama/gpt-oss:20b-32k"] * 2, t
assert all(x["standalone"] for x in t), t
PY

echo "== 4 novies bis. Agentes locales: tareas que les caben y escalado al desbordarse (#187)"
# OpenCode se corta como gpt-oss en la #178 («Response still truncated after two output token limit continuations»):
# local-plus no repite, la tarea escala a claude con el diagnóstico de espacio y sin Bloqueo «sin diagnóstico»
N=$(nueva_motor motor-desborde local-plus "[FALLO:desborde]")
python3 equipo.py demo una-vez > "$S.motor-desborde.log" 2>&1 || true
export LOGU="$S.motor-desborde.log"
comprobar_rev "$N" "#187: OpenCode desbordado (código 1) → escala a claude con el diagnóstico de espacio, sin Bloqueo ni repetir" <<'PY' || cat "$S.motor-desborde.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert issue["labels"] == ["agent:claude"], issue["labels"]
assert (logs_agente("local-plus"), logs_agente("claude")) == (1, 1), (logs_agente("local-plus"), logs_agente("claude"))
esc = [c for c in issue["comments"] if "pasa a `claude` (senior)" in c]
assert len(esc) == 1, issue["comments"]
for x in ("Diagnóstico de espacio: Agente desbordado","se quedó sin espacio", "Response still truncated", "`local-plus` la ha intentado 1 vez"):
    assert x in esc[0], (x, esc[0])
assert not any("sin diagnóstico" in c for c in issue["comments"]), issue["comments"]
PY
# Sale con código 0 sin tocar nada (solo el aviso en la salida): tampoco es «sin modificar archivos»; cada local
# desbordado pasa al siguiente escalón sin gastar su segundo intento
N=$(nueva_fallo motor-desborde0 local desborde0)
python3 equipo.py demo una-vez > "$S.motor-desborde0.log" 2>&1 || true
export LOGU="$S.motor-desborde0.log"
comprobar_rev "$N" "#187: OpenCode desbordado con código 0 → local → local-plus → claude, un intento cada local" <<'PY' || cat "$S.motor-desborde0.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert (logs_agente("local"), logs_agente("local-plus"), logs_agente("claude")) == (1, 1, 1), \
    (logs_agente("local"), logs_agente("local-plus"), logs_agente("claude"))
assert any("pasa a `local-plus`" in c and "Agente desbordado" in c for c in issue["comments"]), issue["comments"]
assert any("pasa a `claude`" in c and "Agente desbordado" in c for c in issue["comments"]), issue["comments"]
assert not any("terminó sin modificar archivos" in c for c in issue["comments"]), issue["comments"]
PY
# #351: puerto sin servidor y OpenCode que falla al cargar el modelo.
cp proyectos/demo/config.json "$S.motor-351.json"
for caso in apagado memoria; do
  cp "$S.motor-351.json" proyectos/demo/config.json
  python3 - "$caso" <<'PY351'
import json, sys
ruta = "proyectos/demo/config.json"
c = json.load(open(ruta))
if sys.argv[1] == "apagado":
    c["ollama_url"] = "http://127.0.0.1:1"
else:
    c["agentes"]["local-plus"]["bin"] = ["python3", "-c", "import sys; sys.exit('CUDA error: out of memory')"]
json.dump(c, open(ruta, "w"))
PY351
  N=$(nueva_motor "motor-$caso" local-plus "")
  python3 equipo.py demo una-vez > "$S.motor-$caso.log" 2>&1 || true
  export LOGU="$S.motor-$caso.log"
  CASO="$caso" comprobar_rev "$N" "#351: $caso → claude sin pausa" <<'PY351' || cat "$S.motor-$caso.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert issue["labels"] == ["agent:claude"] and logs_agente("claude") == 1, issue
motivo = "Ollama no responde" if os.environ["CASO"] == "apagado" else "CUDA error"
assert logs_agente("local-plus") == 1
assert any("pasa a `claude`" in c and "Motor local no disponible" in c and motivo in c
           for c in issue["comments"]), issue["comments"]
PY351
done
cp "$S.motor-351.json" proyectos/demo/config.json

# Deja un archivo permitido a medias, se corta y sale con código 0: lo que dejó no se entrega; escala a claude
N=$(nueva_motor motor-desbordep local-plus "[FALLO:desbordeparcial]")
python3 equipo.py demo una-vez > "$S.motor-desbordep.log" 2>&1 || true
export LOGU="$S.motor-desbordep.log"
comprobar_rev "$N" "#187: OpenCode desbordado con código 0 y cambios a medias → escala a claude, sin entregar lo parcial" <<'PY' || cat "$S.motor-desbordep.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert issue["labels"] == ["agent:claude"], issue["labels"]
assert (logs_agente("local-plus"), logs_agente("claude")) == (1, 1), (logs_agente("local-plus"), logs_agente("claude"))
assert any("pasa a `claude`" in c and "Diagnóstico de espacio: Agente desbordado" in c for c in issue["comments"]), \
    issue["comments"]
PY

# max_kb_archivos: 40 en local-plus y una tarea cuyos archivos suman 120 KB → salta a claude sin gastar intentos
D187=$(mktemp -d "$S.grande.XXXXXX")
git clone -q --branch main "$REM" "$D187/c"
mkdir -p "$D187/c/datos"
python3 -c "import sys; open(sys.argv[1], 'w').write(('x' * 1023 + '\n') * 120)" "$D187/c/datos/grande-187.txt"
git -C "$D187/c" add -A && git -C "$D187/c" commit -qm "Datos grandes (#187)" && git -C "$D187/c" push -q origin main
rm -rf "$D187"
python3 - <<'PY'
import json
ruta = "proyectos/demo/config.json"; c = json.load(open(ruta))
c["agentes"]["local-plus"]["max_kb_archivos"] = 40
json.dump(c, open(ruta, "w"), indent=2)
PY
N=$(nueva_motor motor-grande local-plus "")
NR="$N" python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
i = s["issues"][f"oscar/demo-app#{os.environ['NR']}"]
i["body"] = i["body"].replace("### Archivos permitidos\n\ndocs/motor-grande.md",
                              "### Archivos permitidos\n\ndocs/motor-grande.md\ndatos/*", 1)
assert "datos/*" in i["body"], i["body"]
json.dump(s, open(st, "w"))
PY
python3 equipo.py demo una-vez > "$S.motor-grande.log" 2>&1 || true
cp "$S.demo-motores.json" proyectos/demo/config.json
export LOGU="$S.motor-grande.log"
comprobar_rev "$N" "#187: max_kb_archivos 40 en local-plus y 120 KB de archivos → salta a claude con la nota, sin gastar intentos" <<'PY' || cat "$S.motor-grande.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert issue["labels"] == ["agent:claude"] and "### Agente\n\nclaude\n" in issue["body"], (issue["labels"], issue["body"])
assert (logs_agente("local-plus"), logs_agente("claude")) == (0, 1), (logs_agente("local-plus"), logs_agente("claude"))
assert pendientes("local-plus") == 0, pendientes("local-plus")
esc = [c for c in issue["comments"] if "pasa a `claude` (senior)" in c]
assert len(esc) == 1 and "**120 KB**" in esc[0] and "**40 KB**" in esc[0] and "max_kb_archivos" in esc[0] \
    and "sin gastar intentos de `local-plus`" in esc[0] and "la ha intentado" not in esc[0], esc
import sqlite3
t = json.loads(sqlite3.connect("proyectos/demo/estado/registro.db").execute(
    "SELECT tiempos FROM tareas WHERE repo='oscar/demo-app' AND issue=?", (n,)).fetchone()[0])
assert not (t.get("fallos_cuenta") or {}).get("local-plus") and t.get("kb_archivos") == 120, t
PY

# Diagnóstico y planificador sin red: el caso «desborde» del catálogo y ninguna subtarea a un local al que no le cabe
D187=$(mktemp -d "$S.plan187.XXXXXX")
python3 - "$D187" <<'PY' && ok "#187: desborde con diagnóstico propio; planificar no sugiere un local para una subtarea que supera su límite" || mal "#187: diagnóstico de desborde o planificador"
import subprocess, sys
from pathlib import Path
raiz = Path(sys.argv[1])
sys.argv = ["coordinador.py"]
import coordinador as C
import diagnosticos as D
# el error de OpenCode se reconoce (código 1 y código 0) y tiene caso propio en el catálogo, con su texto sencillo
msg = "Error: Response still truncated after two output token limit continuations"
for codigo in (1, 0):
    b = C.bloqueo_desborde(subprocess.CompletedProcess(["opencode"], codigo, "the user hasn't asked anything\n", msg))
    assert b and C.es_desborde(b) and b.culpa and "Response still truncated" in b.causa, b
try:
    C.clasificar_fallo_agente(subprocess.CompletedProcess(["opencode"], 1, "", msg))
    raise AssertionError("no lanzó Bloqueo")
except C.Bloqueo as e:
    assert C.es_desborde(e), e.causa
# solo el final de la salida: el patrón citado a mitad de un trabajo largo no cuenta
assert C.bloqueo_desborde(subprocess.CompletedProcess(["opencode"], 0, msg + "\n" + "ok\n" * 2000, "")) is None
# código 0: una entrega válida cuyo resumen final CITA el error no es un desborde (no se descarta ni escala)
cita = "Documenté el error Response still truncated after two output token limit continuations"
for out, err in ((cita + "\n", ""), ("", cita + "\n"), ("Listo.\n" + cita, "")):
    assert C.bloqueo_desborde(subprocess.CompletedProcess(["opencode"], 0, out, err)) is None, (out, err)
# …pero sí lo es si la última línea ES el error, aunque venga con colores ANSI
assert C.bloqueo_desborde(subprocess.CompletedProcess(["opencode"], 0, "", "\x1b[91mError: \x1b[0m"
                                                      "Response still truncated after two output token limit "
                                                      "continuations\n"))
causa = f"{C.CAUSA_DESBORDE} (contexto o salida): {msg} · 1 intento(s): claude ✗"
assert D.clasificar(causa) == "desborde", D.clasificar(causa)
diag = D.diagnosticar(causa, 7, cfg={})
assert diag["titulo"].startswith("Agente desbordado") and "sin espacio" in diag["que_ha_pasado"], diag
assert diag["opciones"][0]["recomendada"] and diag["opciones"][0]["accion"] == {"tipo": "agente"}, diag["opciones"]
assert not D._PROHIBIDAS_RE.search(diag["que_ha_pasado"] + diag["perdido"]), diag["que_ha_pasado"]
# planificador: datos/grande.txt suma 120 KB; local admite 40 → esa subtarea pasa a claude, la pequeña sigue en local
subprocess.run(["git", "init", "-q", str(raiz)], check=True)
(raiz / "datos").mkdir()
(raiz / "datos" / "grande.txt").write_text(("x" * 1023 + "\n") * 120)
(raiz / "docs").mkdir()
(raiz / "docs" / "a.md").write_text("# a\n")
subprocess.run(["git", "-C", str(raiz), "add", "-A"], check=True)
assert C.kb_archivos(raiz, ["datos/*"]) == 120.0 and C.kb_archivos(raiz, ["docs/a.md"]) < 1, C.kb_archivos(raiz, ["datos/*"])
cfg = {"agentes": {"local": {"proveedor": "ollama", "etiqueta": "agent:local", "max_kb_archivos": 40},
                   "claude": {"proveedor": "anthropic", "etiqueta": "agent:claude"}},
       "revision": {"senior": "claude"}, "planificacion": {"max_subtareas": 6, "max_archivos": 5}}
P = object.__new__(C.Procesador)
P.cfg = cfg
plan = [{"titulo": "Grande", "archivos": ["datos/grande.txt", "docs/a.md"], "agente": "local"},
        {"titulo": "Pequeña", "archivos": ["docs/a.md"], "agente": "local"}]
plan, motivo = P._plan_que_cabe(1, plan, raiz)
assert not motivo and [s["agente"] for s in plan] == ["claude", "local"], (plan, motivo)
p = C.prompt_planificador(cfg, 1, "t", {"archivos": ["datos/*", "docs/a.md"], "objetivo": "", "criterios": ""}, "local")
assert "como mucho 40 KB" in p, p
# cadena con local-plus (40 KB): con 120 KB se salta hasta claude; con 10 KB, local-plus
cfg["agentes"]["local-plus"] = {"proveedor": "ollama", "etiqueta": "agent:local-plus", "max_kb_archivos": 40}
cfg["cadena_escalado"] = ["local", "local-plus", "claude"]
assert P._siguiente_escalon("local", 120) == "claude" and P._siguiente_escalon("local", 10) == "local-plus"
assert P._escalon_que_cabe("local-plus", 120) == "claude" and P._escalon_que_cabe("local-plus", 39) == "local-plus"
assert C.max_kb_agente(cfg, "claude") is None and C.max_kb_agente({"agentes": {"x": {"max_kb_archivos": "0"}}}, "x") is None
assert C.kb_sugerido(32768) == 42 and C.kb_sugerido(None) is None
# sin claude, a ningún agente activo le caben 120 KB: el plan no vale (nunca se sugiere a local-plus, que tampoco
# puede) y la tarea no se le da a un local que no puede con ella (Bloqueo sin gastar intentos, no escalado)
cfg["agentes"]["claude"]["activo"] = False
grande = [{"titulo": "Grande", "archivos": ["datos/grande.txt"], "agente": "local"},
          {"titulo": "Pequeña", "archivos": ["docs/a.md"], "agente": "local"}]
plan, motivo = P._plan_que_cabe(1, grande, raiz)
assert plan is None and "120 KB" in motivo and "ningún agente" in motivo, (plan, motivo)
assert grande[0]["agente"] == "local"
assert P._destino_que_cabe("local", 120) is None and P._destino_que_cabe("local", 10) == "local"
P.repo = "oscar/demo-app"
P._tiempos = lambda con, n: {}
C.actualizar = lambda *a, **k: None
for ag in ("local", "local-plus"):
    try:
        P._comprobar_tamano(None, {"number": 1}, 1, ag, raiz, {"archivos": ["datos/*"]})
        raise AssertionError(f"'{ag}' recibió una tarea que no le cabe")
    except C.Bloqueo as e:
        assert "120 KB" in e.causa and "max_kb_archivos" in e.causa and not e.culpa, e.causa
assert P._comprobar_tamano(None, {"number": 1}, 1, "local-plus", raiz, {"archivos": ["docs/a.md"]}) == "local-plus"
PY
rm -rf "$D187"

NA=$(nueva_motor motor-turno-a local "")
NB=$(nueva_motor motor-turno-b local-plus "")
for i in 1 2; do python3 equipo.py demo una-vez > "$S.motor-turno-$i.log" 2>&1 || true; done
for X in "$NA:ollama/qwen2.5-coder:14b" "$NB:ollama/gpt-oss:20b-32k"; do
  comprobar_rev "${X%%:*}" "agente local #${X%%:*} invocado con su --model (${X#*:})" <<PY || cat "$S.motor-turno-1.log" "$S.motor-turno-2.log"
from revlib import *
assert campos["Estado"] == "Testing / Review", campos
assert [x["modelo"] for x in turnos()] == ["${X#*:}"], turnos()
PY
done
python3 - "$FAKE_AGENTE_TURNOS" <<'PY' && ok "max_por_proveedor: 1 → los dos agentes ollama nunca corren a la vez" || mal "dos agentes ollama a la vez"
import json, sys
t = sorted((json.loads(l) for l in open(sys.argv[1], encoding="utf-8")), key=lambda x: x["ini"])
assert len({x["modelo"] for x in t}) == 2, t
assert all(a["fin"] <= b["ini"] for a, b in zip(t, t[1:])), t
PY
unset FAKE_CODEX_LOG FAKE_AGENTE_TURNOS FAKE_AGENTE_TURNO_S

rm -f prueba-local-plus.txt proyectos/demo/prueba-local-plus.txt
FAKE_OPENCODE_RAIZ_GIT=1 python3 equipo.py demo probar local-plus > "$S.probar-raiz.log" 2>&1 || true
python3 - "$S.probar-raiz.log" <<'PY' && ok "probar local-plus con un OpenCode que escribe en la raíz git: el archivo cae en la carpeta de la prueba" || { cat "$S.probar-raiz.log"; mal "probar: archivo fuera de la carpeta de la prueba"; }
import glob, os, sys
t = open(sys.argv[1], encoding="utf-8").read()
assert "RESULTADO: ACEPTADO" in t and "fuera de la carpeta" not in t, t
assert not os.path.exists("prueba-local-plus.txt") and not os.path.exists("proyectos/demo/prueba-local-plus.txt")
assert glob.glob("proyectos/demo/estado/pruebas/local-plus-*/prueba-local-plus.txt"), "no está en la carpeta de la prueba"
PY
rm -rf proyectos/demo/estado/pruebas/local-plus-*
config_demo git_bin '["false"]'   # git que siempre falla: no se puede crear el repo aislado
FAKE_OPENCODE_RAIZ_GIT=1 python3 equipo.py demo probar local-plus > "$S.probar-sin-git.log" 2>&1 && R=0 || R=$?
config_demo restaurar
R=$R python3 - "$S.probar-sin-git.log" <<'PY' && ok "probar sin poder crear el repo aislado: se detiene sin lanzar el agente ni escribir en la raíz" || { cat "$S.probar-sin-git.log"; mal "probar sin repo aislado"; }
import glob, os, sys
t = open(sys.argv[1], encoding="utf-8").read()
assert os.environ["R"] != "0" and "no pude crear el repo git aislado" in t and "el agente no se ha ejecutado" in t, t
assert "RESULTADO" not in t, t
assert not os.path.exists("prueba-local-plus.txt") and not os.path.exists("proyectos/demo/prueba-local-plus.txt")
assert not glob.glob("proyectos/demo/estado/pruebas/local-plus-*/salida-agente.log"), "se lanzó el agente"
PY

cp opencode.json "$S.opencode-diag.json"
python3 - <<'PY'
import json
oc = json.load(open("opencode.json"))
oc.setdefault("provider", {}).setdefault("ollama", {})["models"] = {"qwen2.5-coder:14b": {"name": "qwen2.5-coder:14b"}}
json.dump(oc, open("opencode.json", "w"), indent=2)
PY
FAKE_OPENCODE_SERVICIO=lista python3 equipo.py demo diagnostico > "$S.diag-lista.log" 2>&1 || true
FAKE_OPENCODE_SERVICIO=caido python3 equipo.py demo diagnostico > "$S.diag-caido.log" 2>&1 || true
cp "$S.opencode-diag.json" opencode.json
python3 - "$S.diag-lista.log" "$S.diag-caido.log" <<'PY' && ok "diagnostico lista el catálogo de OpenCode aunque su servicio no arranque" || { cat "$S.diag-lista.log" "$S.diag-caido.log"; mal "diagnostico sin el servicio de OpenCode"; }
import sys
lista, caido = (open(p, encoding="utf-8").read() for p in sys.argv[1:3])
assert "catálogo de OpenCode (opencode models, aunque terminó con error" in lista and "ollama/qwen2.5-coder:14b" in lista, lista
assert "ollama/gpt-oss:20b-32k no está en el catálogo" in lista, lista
assert "catálogo de OpenCode (opencode.json (`opencode models` no arrancó" in caido, caido
assert "ollama/qwen2.5-coder:14b" in caido and "ollama/gpt-oss:20b-32k no está en el catálogo" in caido, caido
assert "no pude consultar el catálogo" not in caido, caido
PY

python3 - <<'PY'
import json
ruta = "proyectos/demo/config.json"; c = json.load(open(ruta))
c["agentes"]["solo-demo"] = {"activo": False, "etiqueta": "agent:solo-demo", "proveedor": "ollama", "modelo": "ollama/x"}
json.dump(c, open(ruta, "w"), indent=2)
PY
python3 equipo.py demo preparar > "$S.preparar.log" 2>&1 || true
python3 - <<'PY' && ok "preparar crea la etiqueta de los agentes definidos solo en el config.json del proyecto" || { cat "$S.preparar.log"; mal "preparar: etiquetas de los agentes del proyecto"; }
import json, os
s = json.load(open(os.environ["FAKE_GH_STATE"]))
etq = s.get("labels", {}).get("oscar/demo-app", [])
assert {"agent:solo-demo", "agent:codex", "agent:local-plus", "agent:local", "agent:claude"} <= set(etq), etq
PY
grep -q "etiquetas al día" "$S.preparar.log" && ok "preparar sin errores: «etiquetas al día»" || { cat "$S.preparar.log"; mal "preparar: falta «etiquetas al día»"; }
python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
s["labels"]["oscar/demo-app"] = [e for e in s["labels"]["oscar/demo-app"] if e != "agent:solo-demo"]
json.dump(s, open(st, "w"))
PY
FAKE_GH_FALLA_ETIQUETA=agent:solo-demo python3 equipo.py demo preparar > "$S.preparar-falla.log" 2>&1 && R=0 || R=$?
R=$R python3 - "$S.preparar-falla.log" <<'PY' && ok "preparar con una etiqueta rechazada por GitHub: lo dice, la deja pendiente y sale con error" || { cat "$S.preparar-falla.log"; mal "preparar: etiqueta rechazada"; }
import json, os, sys
t = open(sys.argv[1], encoding="utf-8").read()
assert os.environ["R"] != "0", "preparar salió bien con una etiqueta rechazada"
assert "etiquetas al día" not in t and "rechazó 1 etiqueta(s)" in t and "agent:solo-demo: HTTP 403" in t, t
assert "Crear a mano en oscar/demo-app" in t and "faltan etiquetas en oscar/demo-app" in t, t
s = json.load(open(os.environ["FAKE_GH_STATE"]))
assert "agent:solo-demo" not in s["labels"]["oscar/demo-app"], s["labels"]
PY
cp "$S.demo-sin-motores.json" proyectos/demo/config.json

echo "== 4 novies ter. Dos proyectos compiten por los motores del laboratorio (M5 de #469)"
# Sin agentes reales: dos procesos con el `Procesador.turno` real y un control sin el cerrojo global.
python3 "$ORIG/pruebas-dobles/ensayo/dos_proyectos.py" > "$S.dos-proyectos.log" 2>&1 \
  && ok "dos proyectos: turnos comunes por proveedor, tercer proyecto rechazado y control sin cerrojo detectado" \
  || { cat "$S.dos-proyectos.log"; mal "dos proyectos compitiendo por los motores (M5 de #469)"; }
