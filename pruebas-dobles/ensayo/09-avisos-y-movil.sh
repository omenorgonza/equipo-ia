# Grupo 9 del ensayo: el equipo avisa solo, segunda parte (tareas de punta a punta contra el GitHub simulado) y
# órdenes desde el móvil (sección 4 duodecies).

echo "== 4 undecies (2). El equipo avisa solo (#58): tareas de punta a punta (CI, conflictos, index.lock, push, cuota, red)"
# CI en rojo por una línea de una prueba: comentario con el primer error, @oscar y árbol; la misma causa no se repite
ci_demo failure
NDA=$(diag_tarea diag-ci "[COLA:diag/comun.py=A]" diag/comun.py)
python3 equipo.py demo una-vez > "$S.diag-ci1.log" 2>&1 || true
python3 equipo.py demo reanudar "$NDA" --desde ci > /dev/null
python3 equipo.py demo una-vez > "$S.diag-ci2.log" 2>&1 || true
L2="$S.diag-ci2.log" comprobar_rev "$NDA" "CI en rojo: comentario con la causa en claro (primer error del log), @oscar y árbol de soluciones; tras reanudar, el mismo fallo se avisa como «2.º intento · mismo fallo» y recomienda cambiar de agente" <<'PY' || cat "$S.diag-ci1.log" "$S.diag-ci2.log"
from revlib import *
assert "CI en rojo" in (campos.get("Bloqueo") or ""), campos
d = diagnosticos()
import diagnosticos as D
assert len(d) == 2 and sum(c.startswith("### Qué ha pasado") for c in issue["comments"]) == 2, issue["comments"]
# #137: sin traductor configurado, «Qué ha pasado» con la plantilla; lo técnico, solo dentro de <details>
assert d[0].startswith("### Qué ha pasado\n\n" + D.PLANTILLAS_AVISO["ci-rojo"][0] + "\n"), d[0]
visible, tecnico = d[0].split("<details>")
for x in ("**Diagnóstico: CI en rojo** · @oscar", "Failed asserting that 90 is 100", "- ⭐ **A. Reintentar con el agente** (recomendada)",
          "**B. Corregir tú la línea**", "↳ si vuelve a fallar en lo mismo, pasa a B", "- Causa: CI en rojo", "- Evidencia local: `"):
    assert x in tecnico and x not in visible, (x, d[0])
assert "### ¿Se ha perdido algo?" in visible and "/opcion 1" in visible, visible
assert "intento ·" not in d[0], d[0]
assert d[1].startswith("### Qué ha pasado · 2.º intento · mismo fallo\n"), d[1]
for x in ("**Diagnóstico: CI en rojo** · @oscar", "**A. Reintentar con el agente**",
          "- ⭐ **D. Cambiar de agente** (recomendada)"):
    assert x in d[1], (x, d[1])
assert "**A. Reintentar con el agente** (recomendada)" not in d[1], d[1]
assert "CI en rojo" in log_de("L2") and "no repito el comentario" not in log_de("L2")
PY

# Bloqueo mutuo: B comparte diag/comun.py con la PR de A, que está en pausa → nadie avanza
NDB=$(diag_tarea diag-b "[COLA:diag/comun.py=B]" diag/comun.py)
python3 equipo.py demo una-vez > "$S.diag-mutuo1.log" 2>&1 || true
python3 equipo.py demo una-vez > "$S.diag-mutuo2.log" 2>&1 || true
NA="$NDA" comprobar_rev "$NDB" "bloqueo mutuo: B en cola 🟡 tras A en pausa → aviso del equipo y comentario en B con la tarea raíz como primera acción (una sola vez)" <<'PY' || cat "$S.diag-mutuo1.log" "$S.diag-mutuo2.log"
from revlib import *
na = int(os.environ["NA"])
mut = [c for c in issue["comments"] if "bloqueo mutuo" in c]
assert len(mut) == 1, issue["comments"]
assert "@oscar" in mut[0] and f"- ⭐ **A. Primero, desbloquea #{na} (tarea raíz)** (recomendada)" in mut[0], mut[0]
av = [a for a in json.load(open("proyectos/demo/estado/avisos.json"))["avisos"] if a["id"] == f"bloqueo-mutuo:{na}"]
assert av and av[0]["opciones"][0].startswith(f"⭐ A. Primero, desbloquea #{na} (tarea raíz)"), av
assert f"Primera acción: desbloquea #{na}" in av[0]["texto"] and f"#{n}" in av[0]["texto"], av
PY
NA="$NDA" NB="$NDB" python3 - <<'PY' && ok "panel: equipo parado con tareas en To Do (con «Arrancar equipo») y bloqueos con su árbol de soluciones" || mal "panel: avisos del equipo parado y diagnóstico de bloqueos"
import os
import panel as P
e = P.estado_proyecto("demo", forzar=True)
assert not e["activo"]
par = [a for a in e["atencion"] if a["tipo"] == "parado"]
assert par and par[0]["arrancar"] and f"#{os.environ['NB']}" in par[0]["texto"] and par[0]["opciones"][0].startswith("⭐"), e["atencion"][:3]
assert e["atencion"][0]["tipo"] == "parado", e["atencion"][0]
blq, = [a for a in e["atencion"] if a["tipo"] == "bloqueo" and a["numero"] == int(os.environ["NA"])]
assert blq["caso"] == "ci-rojo" and blq["diagnostico"] == "CI en rojo", blq
assert blq["intento"] == "2.º intento · mismo fallo", blq
assert [o["titulo"] for o in blq["opciones"] if o["recomendada"]] == ["Cambiar de agente"], blq
assert blq["reintentar"] and blq["reanudar"], blq
assert blq["recomendada"] == "reintentar" and "comprobación de la PR" in blq["motivo_recomendacion"], blq
PY
# Fuera de la cola: B pasa a Backlog y el bloqueo mutuo desaparece de los avisos en el ciclo siguiente
NB="$NDB" python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
for it in p["items"].values():
    if it.get("issue") == f"oscar/demo-app#{os.environ['NB']}":
        it["fields"]["Estado"] = "Backlog"
json.dump(s, open(st, "w"))
PY
ci_demo success
python3 equipo.py demo una-vez > "$S.diag-mutuo3.log" 2>&1 || true
python3 -c "
import json; av=json.load(open('proyectos/demo/estado/avisos.json'))['avisos']; assert not [a for a in av if a['caso']=='bloqueo-mutuo'], av" \
  && ok "el aviso de bloqueo mutuo desaparece cuando ya nadie espera" || mal "el aviso de bloqueo mutuo no desaparece"

# Conflictos con main: uno real no se resuelve solo (opciones); cuando el merge ya es limpio, se hace sin llamar al agente
NDC=$(diag_tarea diag-conf "")
python3 equipo.py demo una-vez --detener-tras worktree > "$S.diag-conf0.log" 2>&1 || true
subir_a main docs/diag-conf.md "# Versión que llegó antes a main"
python3 equipo.py demo una-vez > "$S.diag-conf1.log" 2>&1 || true
python3 equipo.py demo una-vez > "$S.diag-conf2.log" 2>&1 || true
L2="$S.diag-conf2.log" comprobar_rev "$NDC" "conflicto real: no se resuelve solo; comentario con las opciones (⭐ reintentar con el agente)" <<'PY' || cat "$S.diag-conf1.log" "$S.diag-conf2.log"
from revlib import *
assert "PR con conflictos con main" in (campos.get("Bloqueo") or "") and campos["Estado"] == "To Do", campos
d = diagnosticos()
assert len(d) == 1 and "**Diagnóstico: Conflictos con la rama base** · @oscar" in d[0] and "conflicto real" in d[0], issue["comments"]
assert "- ⭐ **A. Reintentar con el agente** (recomendada)" in d[0] and "**B. Resolver tú el conflicto**" in d[0], d[0]
assert not arreglos() and f"#{n}: invocando agente" not in log_de("L2") and f"#{n}: los conflictos" not in log_de("L2")
PY
subir_a main docs/diag-conf.md "# Hecho por el equipo"   # main acaba igual que la PR: ahora el merge es limpio
BASE_DC=$(git -C "$REM" rev-parse main)   # el commit de la base que el merge limpio debe llevar a la rama de la PR
python3 equipo.py demo una-vez > "$S.diag-conf3.log" 2>&1 || true
L3="$S.diag-conf3.log" BASE_DC="$BASE_DC" REM="$REM" comprobar_rev "$NDC" "conflicto que se resuelve con un merge limpio: hecho y subido sin llamar al agente (la rama remota de la PR contiene el commit de la base); CI, revisión y a Review" <<'PY' || cat "$S.diag-conf3.log"
from revlib import *
import subprocess
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
# El merge se ha subido de verdad: la rama de la PR en GitHub contiene el commit de main que provocaba el conflicto
rama = pr["head"].split(":")[-1]
base = os.environ["BASE_DC"]
r = subprocess.run(["git", "-C", os.environ["REM"], "merge-base", "--is-ancestor", base, f"refs/heads/{rama}"])
assert r.returncode == 0, f"la rama remota {rama} no contiene el commit de la base {base}"
assert subprocess.run(["git", "-C", os.environ["REM"], "merge-base", "--is-ancestor", f"refs/heads/{rama}", base]
                      ).returncode == 1, "la rama remota de la PR debe contener commits propios además de la base"
l = log_de("L3")
assert "merge limpio; hecho y subido sin llamar al agente" in l and f"#{n}: invocando agente" not in l, l
assert f"#{n}: CI en verde" in l, l
a = arreglos()
assert len(a) == 1 and "@oscar" in a[0] and "sin llamar al agente" in a[0] and "Si algo no cuadra" in a[0], issue["comments"]
PY

# index.lock olvidado: Bloqueo con diagnóstico; en el ciclo siguiente, el cerrojo viejo se retira y la tarea sigue
NDL=$(diag_tarea diag-lock "")
python3 equipo.py demo una-vez --detener-tras agente > "$S.diag-lock0.log" 2>&1 || true
GDL=$(git -C "proyectos/demo/worktrees/issue-$NDL" rev-parse --absolute-git-dir)
: > "$GDL/index.lock"; touch -d '10 minutes ago' "$GDL/index.lock"
python3 equipo.py demo una-vez > "$S.diag-lock1.log" 2>&1 || true
[ -f "$GDL/index.lock" ] && ok "index.lock: la tarea se pausa sin borrar el cerrojo a ciegas" || mal "index.lock retirado antes de diagnosticar"
# Un git abierto por Óscar en su terminal (como un `git add -p` esperando respuesta) con el cerrojo viejo: no se toca
( cd "proyectos/demo/worktrees/issue-$NDL" && exec -a git sleep 300 3< "$GDL/index.lock" ) & GITVIVO=$!
sleep 0.5
python3 equipo.py demo una-vez > "$S.diag-lock-vivo.log" 2>&1 || true
[ -f "$GDL/index.lock" ] && grep -q "#$NDL: el \`index.lock\` es viejo, pero hay un git trabajando en su worktree; no lo toco" "$S.diag-lock-vivo.log" \
  && ! grep -q "#$NDL: Había un \`index.lock\` viejo" "$S.diag-lock-vivo.log" \
  && ok "index.lock viejo con un git abierto en otra terminal: no se borra ni se reanuda" \
  || { mal "index.lock viejo retirado con un git en marcha en el worktree"; cat "$S.diag-lock-vivo.log"; }
kill "$GITVIVO" 2>/dev/null; wait "$GITVIVO" 2>/dev/null || true
python3 - <<'PY' && ok "git_en_uso: detecta el cerrojo abierto, git con -C o con la carpeta en el worktree; libre si no hay ninguno; sin permisos en /proc para el dueño del cerrojo, «no se sabe»" || mal "git_en_uso"
import os, subprocess, sys, tempfile, time
sys.path.insert(0, ".")
import diagnosticos as D
d = tempfile.mkdtemp(); wt = os.path.join(d, "wt"); gd = os.path.join(d, "gd"); os.makedirs(wt); os.makedirs(gd)
lock = os.path.join(gd, "index.lock"); open(lock, "w").close()
assert D.git_en_uso(wt, gd, lock) is False
for cmd, cwd in ((["bash", "-c", f"exec -a git sleep 30 3<'{lock}'"], d),
                 (["bash", "-c", f"exec -a git python3 -c 'import time; time.sleep(30)' -C '{wt}' status"], d),
                 (["bash", "-c", "exec -a git sleep 30"], wt)):
    p = subprocess.Popen(cmd, cwd=cwd); time.sleep(0.3)
    try:
        assert D.git_en_uso(wt, gd, lock) is True, cmd
    finally:
        p.kill(); p.wait()
p = subprocess.Popen(["sleep", "30"], cwd=wt); time.sleep(0.3)  # un proceso que no es git en la carpeta no cuenta
try:
    assert D.git_en_uso(wt, gd, lock) is False
finally:
    p.kill(); p.wait()
# Procesos cuyos descriptores /proc no deja ver (permisos): si pudieron crear el cerrojo (mismo usuario que su dueño, o
# no se sabe), «no se sabe», aunque no se llamen git (un editor o un hook pueden heredar el descriptor abierto)
import pathlib
p = subprocess.Popen(["bash", "-c", f"exec -a editor sleep 30 3<'{lock}'"], cwd=d); time.sleep(0.3)
original_iterdir, original_uid, original_readlink = pathlib.Path.iterdir, D._uid_fs, os.readlink
original_linaje = D._git_en_su_linaje
def iterdir(self):
    if str(self) == f"/proc/{p.pid}/fd":
        raise PermissionError(13, "Permission denied", str(self))
    return original_iterdir(self)
def readlink(ruta, *a, **k):
    if str(ruta) == f"/proc/{p.pid}/cwd":
        raise PermissionError(13, "Permission denied", str(ruta))
    return original_readlink(ruta, *a, **k)
def readlink_fd(ruta, *a, **k):  # solo falla el descriptor que apunta al cerrojo
    if str(ruta) == f"/proc/{p.pid}/fd/3":
        raise PermissionError(13, "Permission denied", str(ruta))
    return original_readlink(ruta, *a, **k)
try:
    assert D.git_en_uso(wt, gd, lock) is True               # visible: se ve que lo tiene abierto
    # (los demás procesos opacos de la máquina, como si fueran de un tercero: solo cuenta el de la prueba)
    D._uid_fs = lambda dd: os.getuid() if dd.name == str(p.pid) else -1
    pathlib.Path.iterdir = iterdir
    assert D.git_en_uso(wt, gd, lock) is False              # nuestro y opaco, pero ni es git ni lo lanzó un git: no puede tenerlo
    D._git_en_su_linaje = lambda dd, *a: dd.name == str(p.pid)  # como si lo hubiera lanzado un git (un editor de git commit)
    assert D.git_en_uso(wt, gd, lock) is None               # nuestro, opaco y lanzado por git: puede tenerlo; no se sabe
    pathlib.Path.iterdir, os.readlink = original_iterdir, readlink_fd
    assert D.git_en_uso(wt, gd, lock) is None               # descriptores listados pero ilegibles: no se sabe
    os.readlink, pathlib.Path.iterdir = original_readlink, iterdir
    D._uid_fs = lambda dd: os.getuid() + 1 if dd.name == str(p.pid) else -1
    assert D.git_en_uso(wt, gd, lock) is False              # de otro usuario: no pudo crear este cerrojo
    D._uid_fs = lambda dd: None if dd.name == str(p.pid) else -1
    assert D.git_en_uso(wt, gd, lock) is None               # ni siquiera se sabe de quién es: no se sabe
finally:
    pathlib.Path.iterdir, D._uid_fs, os.readlink = original_iterdir, original_uid, original_readlink
    D._git_en_su_linaje = original_linaje
    p.kill(); p.wait()
# Un git nuestro que no deja ver sus descriptores ni su carpeta: puede ser el que tiene el cerrojo → no se sabe
p = subprocess.Popen(["bash", "-c", "exec -a git sleep 30"], cwd=d); time.sleep(0.3)
try:
    assert D.git_en_uso(wt, gd, lock) is False              # visible y trabajando fuera del worktree
    pathlib.Path.iterdir, os.readlink = iterdir, readlink
    assert D.git_en_uso(wt, gd, lock) is None
finally:
    pathlib.Path.iterdir, os.readlink = original_iterdir, original_readlink
    p.kill(); p.wait()
PY
python3 equipo.py demo una-vez > "$S.diag-lock2.log" 2>&1 || true
L2="$S.diag-lock2.log" GDL="$GDL" comprobar_rev "$NDL" "index.lock viejo: comentario con el diagnóstico; retirado y tarea reanudada hasta Review" <<'PY' || cat "$S.diag-lock1.log" "$S.diag-lock2.log"
from revlib import *
assert not os.path.exists(os.environ["GDL"] + "/index.lock")
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
d = diagnosticos()
assert len(d) == 1 and "**Diagnóstico: index.lock olvidado** · @oscar" in d[0] and "index.lock" in d[0], issue["comments"]
assert "- ⭐ **A. Esperar al ciclo siguiente** (recomendada)" in d[0], d[0]   # cerrojo propio y arreglos activos
a = arreglos()
assert len(a) == 1 and "index.lock olvidado" in a[0] and "lo he retirado" in a[0] and "@oscar" in a[0], a
assert f"#{n}: Había un `index.lock` viejo" in log_de("L2") and "reanudo la tarea" in log_de("L2"), log_de("L2")
PY

# «fatal error in commit_refs» con la rama ya subida: la tarea sigue sola y queda un aviso en la issue
cat > "$S.git-push" <<EOF
#!/usr/bin/env bash
# Doble de git (#58): con la marca, el push llega a GitHub pero git termina con «fatal error in commit_refs».
if [ "\${1:-}" = push ] && [ -f "$S.push-falla" ]; then
  rm -f "$S.push-falla"; git "\$@" > /dev/null 2>&1; echo "fatal error in commit_refs" >&2; exit 1
fi
exec git "\$@"
EOF
chmod +x "$S.git-push"
NDP=$(diag_tarea diag-push "")
touch "$S.push-falla"
config_demo git_bin "[\"$S.git-push\"]"
python3 equipo.py demo una-vez > "$S.diag-push.log" 2>&1 || true
config_demo restaurar
L1="$S.diag-push.log" PF="$S.push-falla" comprobar_rev "$NDP" "rama ya subida tras un error de push: se comprueba en GitHub y la tarea sigue hasta Review, con aviso" <<'PY' || cat "$S.diag-push.log"
from revlib import *
assert not os.path.exists(os.environ["PF"]), "el push no llegó a intentarse"
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert "ya está en GitHub" in log_de("L1"), log_de("L1")
a = arreglos()
assert len(a) == 1 and "Error al subir la rama" in a[0] and "fatal error in commit_refs" in a[0] and "@oscar" in a[0], issue["comments"]
PY

# Cuota agotada del autor (#176): sin Bloqueo ni diagnóstico; aviso con la hora de renovación del CLI, la tarea espera
# en To Do y se retoma sola a esa hora (reloj simulado)
NDQ=$(diag_tarea diag-cuota "[FALLO:cuota1]")
FAKE_CUOTA_ESPERA_S=600 python3 equipo.py demo una-vez > "$S.diag-cuota1.log" 2>&1 || true
python3 equipo.py demo una-vez > "$S.diag-cuota2.log" 2>&1 || true
L2="$S.diag-cuota2.log" comprobar_rev "$NDQ" "cuota agotada del autor: aviso con la hora de renovación, sin Bloqueo, y la tarea espera hasta entonces" <<'PY' || cat "$S.diag-cuota1.log" "$S.diag-cuota2.log"
from revlib import *
import time
assert campos["Estado"] == "To Do" and not campos.get("Bloqueo"), campos
q = cuotas()["local"]
assert q["hora_conocida"] and time.time() + 500 < q["renueva"] < time.time() + 800, q
a = avisos_cuota()
assert len(a) == 1 and time.strftime("%H:%M", time.localtime(q["renueva"])) in a[0] and "se renueva a las" in a[0], a
assert not diagnosticos() and "reanudar_en" not in json.loads(registro()["tiempos"]), issue["comments"]
assert f"#{n}: invocando agente" not in log_de("L2"), "se reanudó antes de la hora"
PY
EQUIPO_AHORA=$(renueva_de local) python3 equipo.py demo una-vez > "$S.diag-cuota-renovada.log" 2>&1 || true
comprobar_rev "$NDQ" "cuota del autor renovada (reloj simulado): la tarea se retoma sola y termina en Review; local vuelve a estar disponible" <<'PY' || cat "$S.diag-cuota-renovada.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert "local" not in cuotas() and len(avisos_cuota()) == 1 and len(avisos_disponible("local")) == 1, issue["comments"]
assert not arreglos() and not diagnosticos(), issue["comments"]
PY

# Una cuota agotada fuera del trabajo del autor (p. ej. del planificador) sigue siendo
# un Bloqueo con diagnóstico y reanudación programada (#58): el panel recomienda esperar y, a la hora, se reanuda sola
NDQ=$(diag_tarea diag-cuota-bloqueo "")
NQ="$NDQ" python3 - <<'PY' || mal "no pude preparar el Bloqueo de cuota del ensayo"
import os, sys, time
sys.argv = ["coordinador.py"]
os.environ["EQUIPO_IA_PROYECTO"] = "demo"
import coordinador as C
cfg = C.cargar_config(); n = int(os.environ["NQ"])
p, con = C.Procesador(cfg), C.db()
assert C.reservar(con, cfg["repo"], n, "local", "Diag diag-cuota-bloqueo", True)
p._bloquear(con, n, C.Bloqueo("Cuota agotada o límite de uso alcanzado",
                              "Espera a que se renueve la cuota y ejecuta `reanudar`. No se activa uso de pago.",
                              f"Claude AI usage limit reached|{int(time.time()) + 600}"))
PY
comprobar_rev "$NDQ" "cuota agotada en otro paso: Bloqueo con diagnóstico y la hora de reanudación" <<'PY' || true
from revlib import *
import time
assert "Cuota agotada" in (campos.get("Bloqueo") or ""), campos
t = json.loads(registro()["tiempos"])
assert time.time() + 500 < t["reanudar_en"] < time.time() + 800, t.get("reanudar_en")
d = diagnosticos()
assert len(d) == 1 and "**Diagnóstico: Cuota agotada** · @oscar" in d[0] and "se reanuda sola a las" in d[0], issue["comments"]
assert "- ⭐ **A. Esperar** (recomendada)" in d[0] and "**B. Cambiar de agente**" in d[0], d[0]
PY
# Panel: con la reanudación programada recomienda esperar; si se desactivan los arreglos automáticos con la tarea en
# pausa, la hora sigue en el registro pero el coordinador ya no la reanuda: el panel deja de recomendar esperar
cat > "$S.panel-cuota.py" <<'PY'
import os, sys
sys.path.insert(0, os.getcwd())   # el script vive en $S: el laboratorio es la carpeta actual
import panel as P
e = P.estado_proyecto("demo", forzar=True)
b = [a for a in e["atencion"] if a["tipo"] == "bloqueo" and a["numero"] == int(os.environ["NQ"])]
assert b and b[0]["caso"] == "cuota", e["atencion"]
aviso = b[0]
assert aviso["recomendada"] == "reanudar" and "renueve la cuota" in aviso["motivo_recomendacion"], aviso
esperado = sys.argv[1]
assert [o["titulo"] for o in aviso["opciones"] if o["recomendada"]] == [esperado], aviso
if esperado != "Esperar":
    assert all(o["titulo"] != "Esperar" for o in aviso["opciones"]), aviso
    assert "se reanuda sola" not in aviso["tecnico"] and "se reanudará sola" not in aviso["si_no_haces_nada"], aviso
PY
NQ="$NDQ" python3 "$S.panel-cuota.py" "Esperar" \
  && ok "panel: cuota con reanudación programada → ⭐ Esperar" || mal "panel: cuota con reanudación programada"
config_demo diagnosticos '{"arreglar_solos": false}'
NQ="$NDQ" python3 "$S.panel-cuota.py" "Reanudar cuando se renueve la cuota" \
  && ok "panel: arreglos automáticos desactivados con la tarea en pausa → ya no recomienda esperar a la cuota" \
  || mal "panel: sigue recomendando esperar a una reanudación que el coordinador ya no hará"
config_demo restaurar
NQ="$NDQ" python3 - <<'PY'
import json, os, sqlite3, time
con = sqlite3.connect("proyectos/demo/estado/registro.db")
t, = con.execute("SELECT tiempos FROM tareas WHERE issue=?", (int(os.environ["NQ"]),)).fetchone()
t = json.loads(t); t["reanudar_en"] = int(time.time()) - 1   # ha llegado la hora de la renovación
con.execute("UPDATE tareas SET tiempos=? WHERE issue=?", (json.dumps(t), int(os.environ["NQ"]))); con.commit()
PY
python3 equipo.py demo una-vez > "$S.diag-cuota3.log" 2>&1 || true
L3="$S.diag-cuota3.log" comprobar_rev "$NDQ" "cuota renovada: la tarea se reanuda sola y termina en Review, con aviso en la issue" <<'PY' || cat "$S.diag-cuota3.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert "la cuota ya se ha renovado; reanudo la tarea" in log_de("L3"), log_de("L3")
a = arreglos()
assert len(a) == 1 and "Cuota agotada" in a[0] and "reanudado sola" in a[0], issue["comments"]
assert "reanudar_en" not in json.loads(registro()["tiempos"])
PY

# #78: red, dependencias y pruebas locales, provocados de verdad (no con un Bloqueo preparado): el coordinador da con
# el fallo, se bloquea y publica en la issue el diagnóstico de ese caso con su opción recomendada.
# Red: GitHub corta la conexión en cada intento de crear la PR → reintento y «Error de red persistente»
config_demo espera_reintento_s 0
NDR=$(diag_tarea diag-red "")
FAKE_GH_RED_PR="$NDR" python3 equipo.py demo una-vez > "$S.diag-red.log" 2>&1 || true
config_demo restaurar
L1="$S.diag-red.log" comprobar_rev "$NDR" "red caída de verdad al crear la PR: reintento, Bloqueo y comentario con el diagnóstico «Error de red» (⭐ Reanudar)" <<'PY' || cat "$S.diag-red.log"
from revlib import *
assert open(os.environ["FAKE_GH_STATE"] + f".red-pr-{n}").read() == "2", "el corte de red no se reintentó una vez"
assert "error transitorio de red" in log_de("L1"), log_de("L1")
assert "Error de red persistente" in (campos.get("Bloqueo") or "") and campos["Estado"] == "To Do" and not prs, (campos, prs)
d = diagnosticos()
assert len(d) == 1 and "**Diagnóstico: Error de red** · @oscar" in d[0], issue["comments"]
assert "- ⭐ **A. Reanudar** (recomendada)" in d[0], d[0]
ev = glob.glob(f"proyectos/demo/estado/logs/issue-{n}/*-bloqueo*.log")
assert ev and all("connection reset by peer" in open(x, encoding="utf-8").read() for x in ev), ev
PY

# Dependencias: la tarea ya está en curso (en el registro) cuando Óscar le añade en GitHub «Blocked by» una issue
# abierta; al retomarla, el coordinador la encuentra pendiente antes de llamar al agente
NDD0=$(python3 equipo.py demo tablero nueva "Diag dependencia abierta" --agente local --objetivo "Crea docs/diag-dep0.md." \
  --archivo "docs/diag-dep0.md" --criterio "existe docs/diag-dep0.md" --prueba ci | num_de)
NDD=$(diag_tarea diag-dep "")
python3 equipo.py demo una-vez --detener-tras reservada > "$S.diag-dep0.log" 2>&1 || true
NDD="$NDD" NDD0="$NDD0" python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
s["issues"][f"oscar/demo-app#{os.environ['NDD']}"]["blocked_by"] = [f"oscar/demo-app#{os.environ['NDD0']}"]
json.dump(s, open(st, "w"), indent=1)
PY
python3 equipo.py demo una-vez > "$S.diag-dep1.log" 2>&1 || true
L1="$S.diag-dep1.log" NDD0="$NDD0" comprobar_rev "$NDD" "dependencia abierta añadida con la tarea en curso: Bloqueo sin llamar al agente y diagnóstico «Dependencias pendientes» (⭐ Esperar)" <<'PY' || cat "$S.diag-dep0.log" "$S.diag-dep1.log"
from revlib import *
assert f"Dependencias pendientes: #{os.environ['NDD0']}" in (campos.get("Bloqueo") or "") and campos["Estado"] == "To Do", campos
assert f"#{n}: invocando agente" not in log_de("L1") and not prs, log_de("L1")
d = diagnosticos()
assert len(d) == 1 and "**Diagnóstico: Dependencias pendientes** · @oscar" in d[0], issue["comments"]
assert "- ⭐ **A. Esperar a las dependencias** (recomendada)" in d[0], d[0]
PY

# Pruebas locales: el agente entrega, pero la clave de pruebas de la tarea sale en rojo (sin escalado: Bloqueo directo)
config_demo escalar_fallos false pruebas '{"diag-rojo": ["{python}", "-c", "import sys; print(\"FAILED test_total: 90 != 100\"); sys.exit(1)"]}'
NDT=$(python3 equipo.py demo tablero nueva "Diag diag-pruebas" --agente local --prioridad P0 \
  --objetivo "Crea el archivo docs/diag-pruebas.md con un título." --archivo "docs/diag-pruebas.md" \
  --criterio "existe docs/diag-pruebas.md" --prueba diag-rojo --todo | num_de)
python3 equipo.py demo una-vez > "$S.diag-pruebas.log" 2>&1 || true
config_demo restaurar
L1="$S.diag-pruebas.log" comprobar_rev "$NDT" "pruebas locales en rojo de verdad: Bloqueo y diagnóstico «Pruebas fallidas» (⭐ Reintentar con el agente)" <<'PY' || cat "$S.diag-pruebas.log"
from revlib import *
assert "Pruebas fallidas (diag-rojo, código 1)" in (campos.get("Bloqueo") or "") and campos["Estado"] == "To Do", campos
assert f"#{n}: invocando agente" in log_de("L1") and not prs, log_de("L1")
d = diagnosticos()
assert len(d) == 1 and "**Diagnóstico: Pruebas fallidas** · @oscar" in d[0], issue["comments"]
assert "- ⭐ **A. Reintentar con el agente** (recomendada)" in d[0], d[0]
PY

echo "== 4 duodecies. Elegir la solución desde el móvil (#59): /opcion N y /agente X en la issue"
python3 - <<'PY' && ok "órdenes del móvil: leer_orden (cita, aviso propio), opciones con su acción y /opcion 1 = A" || mal "órdenes del móvil: catálogo"
import diagnosticos as D
assert D.leer_orden("/opcion 2") == {"orden": "opcion", "arg": "2"}
assert D.leer_orden("> **Tarea en pausa**\n> texto\n\n/Opción B  ") == {"orden": "opcion", "arg": "B"}
assert D.leer_orden("/agente codex por favor") == {"orden": "agente", "arg": "codex por favor"}
assert D.leer_orden("Gracias. /opcion 1") is None and D.leer_orden("/opcionx 1") is None and D.leer_orden("") is None
d = D.diagnosticar("CI en rojo: pruebas=FAILURE (PR #3)", 3)
assert [o["accion"] for o in d["opciones"]] == [{"tipo": "reanudar", "desde": "agente"},
                                               {"tipo": "reanudar", "desde": "ci"}, {"tipo": "reanudar", "desde": "ci"}]
assert D.resolver_opcion("1", d["opciones"]) == 0 and D.resolver_opcion("c", d["opciones"]) == 2
assert D.resolver_opcion("4", d["opciones"]) is None and D.resolver_opcion("0", d["opciones"]) is None
assert D.resolver_opcion("", d["opciones"]) is None and D.resolver_opcion("x", d["opciones"]) is None
r = D.diagnosticar("Revisión entre agentes: 3 rondas agotadas con 1 hallazgo(s)", 3)["opciones"]
assert r[1]["accion"] == {"tipo": "aceptar"}, r
q = D.diagnosticar("Cuota agotada o límite de uso alcanzado", 3, extra={"reanudar_en": "14:05"})["opciones"]
assert [o["accion"]["tipo"] for o in q] == ["esperar", "agente", "reanudar"], q
s = D.seccion(d, {"autores_autorizados": ["oscar"]})
assert "📱 **Desde el móvil**" in s and "`/opcion 1` = A" in s and "`/opcion 3` = C" in s, s
assert D.leer_orden(s) is None   # el propio aviso del equipo nunca es una orden
for causa in ("PR con conflictos con main (PR #3)", "Error de red persistente", "Pruebas fallidas", "otra cosa",
              "No pude subir la rama r: x", "Dependencias pendientes: #2"):
    assert all(o["accion"]["tipo"] in ("reanudar", "aceptar", "agente", "esperar", "manual")
               for o in D.diagnosticar(causa, 3)["opciones"]), causa
PY

python3 - <<'PY' && ok "órdenes del móvil: solo el dueño, solo tras la pausa (aviso imitado o borrado no cuentan), una sola vez por comentario; inválida → lista; agente inactivo → rechazo" || mal "órdenes del móvil: Procesador"
import json, os, tempfile
from pathlib import Path
os.environ["EQUIPO_IA_PROYECTO"] = "demo"
import coordinador as C
import diagnosticos as D
C.ESTADO = Path(tempfile.mkdtemp())   # movil.json aparte: no toca el cursor del proyecto demo
class GH:
    def __init__(self): self.com, self.lista, self.lecturas = [], [], 0
    def comentar(self, n, cuerpo): self.com.append((n, cuerpo))
    # Solo la issue n tiene comentarios: el registro demo tiene otras tareas en pausa de ensayos anteriores
    def comentarios(self, m):
        self.lecturas += m == n
        return list(self.lista) if m == n else []
    def comentarios_desde(self, desde):  # todas con la misma fecha: cuentan los ids aún no vistos
        return [{"id": c["id"], "issue": n, "fecha": "2999-01-01T00:00:00Z"} for c in self.lista]
class Cola:
    nombre = "etiquetas"
    def desbloquear(self, *a): raise AssertionError("en modo etiquetas `reanudar` no toca las etiquetas")
cfg = C.cargar_config()
cfg["agentes"] = dict(cfg["agentes"], dormido={"activo": False, "etiqueta": "agent:dormido", "proveedor": "ollama",
                                              "modelo": "ollama/x"})
p = object.__new__(C.Procesador)
p.cfg, p.repo, p.gh, p.cola = cfg, cfg["repo"], GH(), Cola()
con = C.db(); n = 9901
con.execute("DELETE FROM tareas WHERE repo=? AND issue=?", (cfg["repo"], n))
assert C.reservar(con, cfg["repo"], n, "local", "Tarea móvil", False)
def pausar(aviso=None):  # como _bloquear: marca el inicio de la pausa (hora y, tras el aviso, el id de corte)
    C.actualizar(con, cfg["repo"], n, estado="bloqueada", causa="CI en rojo: pruebas=FAILURE (PR #3)", pid=0, paso="ci")
    D.marcar_pausa(C.ESTADO, n, desde="2999-01-01T00:00:00Z")
    p._marcar_corte(n, aviso)
diag = D.diagnosticar("CI en rojo: pruebas=FAILURE (PR #3)", n); D.guardar_opciones(C.ESTADO, n, diag)
aviso = "**Tarea en pausa — nadie se queda atrás 🤝**\n\n" + D.seccion(diag, cfg)
p.gh.lista = [{"id": "1", "autor": "oscar", "cuerpo": "/opcion 1"},          # anterior a la pausa: no cuenta
              {"id": "2", "autor": "oscar", "cuerpo": aviso}]                # el aviso del equipo (cuenta de Óscar)
pausar(aviso)
assert D.leer_pausa(C.ESTADO, n)["corte"] == 2, D.leer_pausa(C.ESTADO, n)
p.gh.lista += [{"id": "3", "autor": "intruso", "cuerpo": "/opcion 1"},       # otro usuario: se ignora
              {"id": "4", "autor": "Oscar", "cuerpo": "/opcion 7"},          # no válida: lista de opciones
              {"id": "5", "autor": "oscar", "cuerpo": "/agente dormido"},    # agente inactivo: rechazo con motivo
              {"id": "6", "autor": "oscar", "cuerpo": "/agente nadie"}]      # agente que no existe
res = {}
p.ordenes_movil(con, res)
assert C.obtener(con, cfg["repo"], n)["estado"] == "bloqueada"
assert [m for m, _ in p.gh.com] == [n, n, n], p.gh.com
inval, dormido, nadie = (c for _, c in p.gh.com)
assert "No entiendo `/opcion 7`" in inval and "`/opcion 1` (A) ⭐ Reintentar con el agente" in inval \
    and "`/opcion 3` (C) Relanzar la CI" in inval, inval
assert "Rechazada" in dormido and "`dormido` está desactivado" in dormido and "`local`" in dormido, dormido
assert "Rechazada" in nadie and "no es un agente de este proyecto" in nadie, nadie
assert not any("intruso" in c for _, c in p.gh.com) and res.get("ordenes_ignoradas") == [n], res
# Óscar responde citando el aviso con /opcion 1: se aplica (reanudar desde el agente) y se contesta
p.gh.lista.append({"id": "7", "autor": "oscar", "cuerpo": "> Qué hacer\n\n/opcion 1"})
p.gh.lista.append({"id": "8", "autor": "oscar", "cuerpo": "/opcion 2"})       # posterior: la tarea ya sigue, sobra
p.ordenes_movil(con, res)
f = C.obtener(con, cfg["repo"], n)
assert f["estado"] == "pendiente" and f["paso"] == "worktree" and f["causa"] is None, dict(f)
assert len(p.gh.com) == 4 and "✅ Aplicada la opción 1 (A). Reintentar con el agente" in p.gh.com[3][1], p.gh.com
# Vuelve a pausarse por lo mismo (sin aviso nuevo): ningún comentario ya atendido se aplica otra vez
pausar()
lecturas = p.gh.lecturas
p.ordenes_movil(con, res)
p.ordenes_movil(con, res)
assert C.obtener(con, cfg["repo"], n)["estado"] == "bloqueada" and len(p.gh.com) == 4, p.gh.com
assert p.gh.lecturas == lecturas, "sin comentarios nuevos no se vuelve a leer la issue"
assert res.get("ordenes_aplicadas") == [n], res
# Una orden nueva del dueño sí cuenta; «aceptar» sin rondas de revisión se explica y no reanuda
p.gh.lista.append({"id": "9", "autor": "oscar", "cuerpo": "/opcion 3"})
p.ordenes_movil(con, res)
f = C.obtener(con, cfg["repo"], n)
assert f["estado"] == "pendiente" and f["paso"] == "pr" and "Relanzar la CI" in p.gh.com[4][1], (dict(f), p.gh.com)
pausar(); C.actualizar(con, cfg["repo"], n, causa="Revisión entre agentes: 3 rondas agotadas con 1 hallazgo(s)")
D.guardar_opciones(C.ESTADO, n, D.diagnosticar("Revisión entre agentes: 3 rondas agotadas con 1 hallazgo(s)", n))
p.gh.lista.append({"id": "10", "autor": "oscar", "cuerpo": "/opcion B"})
p.ordenes_movil(con, res)
assert C.obtener(con, cfg["repo"], n)["estado"] == "bloqueada" and "no tiene rondas de revisión" in p.gh.com[5][1], p.gh.com
# Sin dueño configurado no se obedece a nadie
p.cfg = dict(cfg, autores_autorizados=[""], diagnosticos={}); p.gh.lista.append({"id": "11", "autor": "oscar", "cuerpo": "/opcion 1"})
p.ordenes_movil(con, res)
assert len(p.gh.com) == 6 and "11" not in D.comentarios_atendidos(C.ESTADO, n)
p.cfg = cfg
D.anotar_atendidos(C.ESTADO, n, ["11"])
def ultima(): return p.gh.com[-1][1]
# Otra cuenta imita el aviso («**Tarea en pausa**») después de la orden del dueño: la orden sigue valiendo
p.gh.lista.append({"id": "12", "autor": "oscar", "cuerpo": aviso}); pausar(aviso)
p.gh.lista.append({"id": "13", "autor": "oscar", "cuerpo": "/opcion 1"})
p.gh.lista.append({"id": "14", "autor": "intruso", "cuerpo": "**Tarea en pausa**"})
p.ordenes_movil(con, res)
assert C.obtener(con, cfg["repo"], n)["estado"] == "pendiente" and "✅ Aplicada la opción 1 (A)" in ultima(), p.gh.com
# Orden escrita antes de la pausa y aviso borrado después: la orden antigua no se aplica al bloqueo nuevo
p.gh.lista.append({"id": "15", "autor": "oscar", "cuerpo": "/opcion 1"})
p.gh.lista.append({"id": "16", "autor": "oscar", "cuerpo": aviso}); pausar(aviso)
assert D.leer_pausa(C.ESTADO, n)["corte"] == 16
p.gh.lista = [c for c in p.gh.lista if c["id"] != "16"]             # alguien borra el aviso
total = len(p.gh.com)
p.ordenes_movil(con, res)
assert C.obtener(con, cfg["repo"], n)["estado"] == "bloqueada" and len(p.gh.com) == total, p.gh.com
# Pausa sin marca (anterior a esta versión): no se adivina a qué pausa responde la orden; se pide repetirla
d = json.loads((C.ESTADO / D.MOVIL).read_text(encoding="utf-8")); d["pausas"].pop(f"issue-{n}")
(C.ESTADO / D.MOVIL).write_text(json.dumps(d), encoding="utf-8")
p.gh.lista.append({"id": "17", "autor": "oscar", "cuerpo": "/opcion 1"})
p.ordenes_movil(con, res)
assert C.obtener(con, cfg["repo"], n)["estado"] == "bloqueada" and "No sé a qué pausa" in ultima(), p.gh.com
assert D.leer_pausa(C.ESTADO, n)["corte"] == 17
p.gh.lista.append({"id": "18", "autor": "oscar", "cuerpo": "/opcion 1"})
p.ordenes_movil(con, res)
assert C.obtener(con, cfg["repo"], n)["estado"] == "pendiente" and "✅ Aplicada la opción 1 (A)" in ultima(), p.gh.com
con.execute("DELETE FROM tareas WHERE repo=? AND issue=?", (cfg["repo"], n))
PY

# De punta a punta contra el GitHub simulado: CI en rojo → aviso con la ayuda del móvil → órdenes → /opcion 1 → Review
comentar_issue() {  # comentar_issue <issue> <autor> <texto>
  FAKE_GH_COMMENT_AUTHOR="$2" python3 pruebas-dobles/fake_gh.py issue comment "$1" --repo oscar/demo-app --body "$3" > /dev/null
}
ci_demo failure
NDM=$(diag_tarea diag-movil "")
python3 equipo.py demo una-vez > "$S.movil1.log" 2>&1 || true
cp proyectos/demo/config.json "$S.demo-config.bak"
python3 - <<'PY'
import json
c = json.load(open("proyectos/demo/config.json"))
# Desde la sección 4 novies el config.json de demo ya no trae `agentes` (vienen de equipo.json): se fusiona encima
c.setdefault("agentes", {})["dormido"] = {"activo": False, "etiqueta": "agent:dormido", "proveedor": "ollama", "modelo": "ollama/x"}
json.dump(c, open("proyectos/demo/config.json", "w"), indent=2)
PY
comentar_issue "$NDM" intruso "/opcion 1"
comentar_issue "$NDM" oscar "/opcion 9"
comentar_issue "$NDM" oscar "/agente dormido"
python3 equipo.py demo una-vez > "$S.movil2.log" 2>&1 || true
config_demo restaurar
L2="$S.movil2.log" comprobar_rev "$NDM" "móvil: otro usuario se ignora; orden no válida → lista de opciones; agente inactivo → rechazo con motivo" <<'PY' || cat "$S.movil1.log" "$S.movil2.log"
from revlib import *
assert "CI en rojo" in (campos.get("Bloqueo") or "") and campos["Estado"] == "To Do", campos
d = diagnosticos()
assert len(d) == 1 and "📱 **Desde el móvil**" in d[0] and "`/opcion 1` = A" in d[0], issue["comments"]
r = [c for c in issue["comments"] if c.startswith("**📱 Respuesta a tu orden**")]
assert len(r) == 2, issue["comments"]
assert "No entiendo `/opcion 9`" in r[0] and "`/opcion 1` (A) ⭐ Reintentar con el agente" in r[0], r[0]
assert "Rechazada" in r[1] and "`dormido` está desactivado" in r[1], r[1]
assert "ignoro la orden de @intruso" in log_de("L2"), log_de("L2")
PY
ci_demo success
comentar_issue "$NDM" oscar "/opcion 1"
python3 equipo.py demo una-vez > "$S.movil3.log" 2>&1 || true
python3 equipo.py demo una-vez > "$S.movil4.log" 2>&1 || true
L3="$S.movil3.log" comprobar_rev "$NDM" "móvil: /opcion 1 del dueño se aplica (reintento con el agente hasta Review), se contesta y no se repite" <<'PY' || cat "$S.movil3.log" "$S.movil4.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
r = [c for c in issue["comments"] if c.startswith("**📱 Respuesta a tu orden**")]
assert len(r) == 3 and "✅ Aplicada la opción 1 (A). Reintentar con el agente" in r[2], issue["comments"]
l = log_de("L3")
assert "→ aplicada" in l and f"#{n}: invocando agente" in l, l
assert sum(1 for x in json.load(open("proyectos/demo/estado/movil.json"))["atendidos"][f"issue-{n}"] if x) == 4
PY

echo "== Desbloqueo de nivel 1 (#241): reintento automático de CI y escalado del mismo fallo"
config_demo autonomo '{"activo":true,"max_integraciones_dia":0}'  # sin integrar (lo prueba la 5g del grupo 6)
ci_demo failure
NDAUTO=$(diag_tarea diag-auto-ci "")
python3 equipo.py demo una-vez > "$S.auto-ci1.log" 2>&1 || true
comprobar_rev "$NDAUTO" "CI roja: aplica la recomendación y deja la tarea pendiente" <<'PY' || cat "$S.auto-ci1.log"
from revlib import *
assert registro_estado() == "pendiente" and not campos.get("Bloqueo"), campos
assert len(diagnosticos()) == 1, issue["comments"]
assert any(c.startswith("**⭐ Gestión automática**") and "Aplicada la opción 1 (A). Reintentar con el agente" in c
           for c in issue["comments"]), issue["comments"]
PY
python3 equipo.py demo una-vez > "$S.auto-ci2.log" 2>&1 || true
python3 equipo.py demo una-vez > "$S.auto-ci3.log" 2>&1 || true
L2="$S.auto-ci2.log" L3="$S.auto-ci3.log" comprobar_rev "$NDAUTO" "dos fallos iguales: se marca nivel 2 sin otro reintento" <<'PY' || cat "$S.auto-ci2.log" "$S.auto-ci3.log"
from revlib import *
assert registro_estado() == "bloqueada" and "CI en rojo" in (campos.get("Bloqueo") or ""), campos
d = diagnosticos()
assert len(d) == 2 and "2.º intento · mismo fallo" in d[-1], d
assert "Pendiente de desbloqueo de nivel 2" in d[-1], d[-1]
with open("proyectos/demo/estado/movil.json", encoding="utf-8") as archivo:
    assert json.load(archivo)["opciones"][f"issue-{n}"]["desbloqueo_nivel"] == 2
invocacion = f"#{n}: invocando agente"
assert invocacion in log_de("L2") and invocacion not in log_de("L3")
assert sum(c.startswith("**⭐ Gestión automática**") for c in issue["comments"]) == 1, issue["comments"]
PY
ci_demo success
config_demo restaurar

echo "== Caso #320 (#331): tarjeta sin agente con la gestión automática: A1 no la mueve y A2 no la reanuda"
config_demo autonomo '{"activo":true,"max_a_la_vez":5,"max_integraciones_dia":0}'
N320=$(diag_tarea caso-320 "")
columna_320() {  # columna_320 <columna> [apartar]: N320 sin etiqueta de agente en esa columna; con «apartar», las
  # demás abiertas de Planning, To Do y Doing pasan a Backlog (hueco medido) y se anotan para devolverlas al final
  NR="$N320" COL="$1" APARTAR="${2:-}" APARTADAS="$S.c320-apartadas.json" python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
p = next(p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"])
clave = f"oscar/demo-app#{os.environ['NR']}"
s["issues"][clave]["labels"] = [l for l in s["issues"][clave]["labels"] if not str(l).startswith("agent:")]
apartadas = {}
for it in p["items"].values():
    i = s["issues"].get(it.get("issue", ""))
    if it.get("issue") == clave:
        it["fields"]["Estado"] = os.environ["COL"]
        it["fields"].pop("Bloqueo", None)
    elif os.environ["APARTAR"] and i and i["state"] != "CLOSED" and it["fields"].get("Estado") in ("Planning", "To Do", "Doing"):
        apartadas[it["issue"]] = it["fields"]["Estado"]
        it["fields"]["Estado"] = "Backlog"
if os.environ["APARTAR"]:
    json.dump(apartadas, open(os.environ["APARTADAS"], "w"))
json.dump(s, open(st, "w"), indent=1)
PY
}
columna_320 Planning apartar
for i in 1 2; do python3 equipo.py demo una-vez > "$S.c320-planning$i.log" 2>&1 || true; done
comprobar_rev "$N320" "caso #320: sin etiqueta de agente se queda en Planning aunque haya hueco" <<'PY' || cat "$S".c320-planning*.log
from revlib import *
assert campos["Estado"] == "Planning" and not campos.get("Bloqueo"), campos
assert not diagnosticos() and not [c for c in issue["comments"] if "Gestión automática" in c], issue["comments"]
PY
columna_320 "To Do"  # alguien la mete a mano en To Do
for i in 1 2 3 4 5; do python3 equipo.py demo una-vez > "$S.c320-todo$i.log" 2>&1 || true; done
comprobar_rev "$N320" "caso #320: en To Do a mano, se bloquea una vez, no se reanuda sola y avisa a Óscar una vez" <<'PY' || cat "$S".c320-todo*.log
from revlib import *
from iateam import autonomo as A
assert registro_estado() == "bloqueada" and "etiqueta de agente" in (campos.get("Bloqueo") or ""), campos
assert len(diagnosticos()) == 1, issue["comments"]
auto = [c for c in issue["comments"] if c.startswith(A.CABECERA_PAUSA)]
assert sum("Aplicada la opción" in c for c in auto) <= 2, auto   # como mucho 2 reanudaciones (aquí, ninguna)
assert len(auto) == 1 and A.NECESITA_OSCAR in auto[0] and "etiqueta de agente" in auto[0], auto
PY
NR="$N320" APARTADAS="$S.c320-apartadas.json" python3 - <<'PY' || mal "caso #320: no pude devolver las tarjetas apartadas"
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
p = next(p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"])
apartadas = json.load(open(os.environ["APARTADAS"]))
for it in p["items"].values():
    if it.get("issue") in apartadas:
        it["fields"]["Estado"] = apartadas[it["issue"]]
    elif it.get("issue") == f"oscar/demo-app#{os.environ['NR']}":
        it["fields"]["Estado"] = "Backlog"   # como hizo Óscar con la #320
json.dump(s, open(st, "w"), indent=1)
PY
config_demo restaurar

echo "== Desbloqueo de niveles 2 y 3 (#242): desatascador con un Claude simulado y aviso de error no controlado"
# claude es pruebas-dobles/ensayo/desatascador_simulado.py (lo demás lo hace fake_agente.py); ver su docstring
cp proyectos/demo/config.json "$S.demo-config-242.bak"
export DESATASCADOR_LOG="$S.desatascador.jsonl"; : > "$DESATASCADOR_LOG"
autonomo_242() {  # autonomo_242 true|false: claude simulado y gestión automática encendida o apagada
  AUTO="$1" DOBLE="$S/lab/pruebas-dobles/ensayo/desatascador_simulado.py" python3 - <<'PY'
import json, os
ruta = "proyectos/demo/config.json"; c = json.load(open(ruta))
c.setdefault("agentes", {}).setdefault("claude", {})["bin"] = ["python3", os.environ["DOBLE"]]
c["autonomo"] = {"activo": os.environ["AUTO"] == "true", "max_a_la_vez": 1, "max_integraciones_dia": 0}
json.dump(c, open(ruta, "w"), indent=2)
PY
}
autonomo_242 true
cat > "$S.gh-prevencion.py" <<'PYGH'
import os
import runpy
import sys

doble, *args = sys.argv[1:]
if os.environ.get("ENSAYO_CI_TAMANO") and args[:2] == ["run", "view"] and "--log-failed" in args:
    print("tests\tTamaño\tsrc/des_tam.py: 31 líneas, supera el tope de 5 por 26.")
else:
    sys.argv = [doble, *args]
    runpy.run_path(doble, run_name="__main__")
PYGH
GH_PREVENCION="$S.gh-prevencion.py" DOBLE_GH="$S/lab/pruebas-dobles/fake_gh.py" python3 - <<'PYGH'
import json, os

ruta = "proyectos/demo/config.json"
cfg = json.load(open(ruta))
cfg["gh_bin"] = ["python3", os.environ["GH_PREVENCION"], os.environ["DOBLE_GH"]]
json.dump(cfg, open(ruta, "w"), indent=2)
PYGH
cat >> "$S.revlib/revlib.py" <<'PY'
def sesiones_desatascador():  # sesiones del desatascador simulado en esta issue
    return [x for x in map(json.loads, open(os.environ["DESATASCADOR_LOG"], encoding="utf-8")) if x["issue"] == n]
def en_rama_de(agente, ruta):
    rem = os.environ["FAKE_GH_REMOTOS"] + "/demo-app.git"
    return subprocess.run(["git", "-C", rem, "show", f"agente/{agente}/issue-{n}:{ruta}"], capture_output=True,
                          text=True).stdout
PY
nueva_242() {  # nueva_242 <nombre> <módulo .py> <agente> <marcas> → número de la issue (P0, To Do, juez CI)
  python3 equipo.py demo tablero nueva "Desatasca $1" --agente "$3" --prioridad P0 \
    --objetivo "Crea el archivo docs/$1.md con un título. [COLA:src/$2.py=hola] $4" \
    --archivo "docs/$1.md" --archivo "src/$2.py" --criterio "existe docs/$1.md" --prueba ci --todo | num_de
}
# (a) CI roja de tamaño: el autor deja src/des_tam.py con 30 líneas de relleno; el nivel 1 reintenta y falla igual;
# el desatascador compacta, se confirma su cambio y la tarea vuelve a la CI, que pasa
ci_demo failure
NTAM=$(nueva_242 des-tam des_tam claude "[INFLA:src/des_tam.py] [DESATASCA:compactar=src/des_tam.py:5]")
for i in 1 2 3 4; do ENSAYO_CI_TAMANO=1 python3 equipo.py demo una-vez > "$S.des-tam$i.log" 2>&1 || true; done
L2="$S.des-tam2.log" comprobar_rev "$NTAM" "nivel 2: el desatascador compacta el archivo de la CI roja de tamaño, vuelve a la CI y pasa" <<'PY' || cat "$S".des-tam*.log
from revlib import *
import iateam.desatascador as DS
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert len(sesiones_desatascador()) == 1, sesiones_desatascador()
d = [c for c in issue["comments"] if c.startswith(DS.CABECERA)]
assert len(d) == 1 and "`src/des_tam.py`" in d[0] and "vuelve a la CI" in d[0], issue["comments"]
assert "Pendiente de desbloqueo de nivel 2" in diagnosticos()[-1], diagnosticos()
assert en_rama_de("claude", "src/des_tam.py") == "hola\n", en_rama_de("claude", "src/des_tam.py")
assert "desatascador: sesión con 'claude'" in log_de("L2"), log_de("L2")
assert not [c for c in issue["comments"] if c.startswith(DS.CABECERA_N3)], issue["comments"]
prevenciones = [i for i in s["issues"].values() if i["repo"] == "oscar/demo-app"
               and i["title"].startswith(f"Prevención de #{n}:")]
assert len(prevenciones) == 1, prevenciones
prevencion = prevenciones[0]
assert "origen:auto" in prevencion["labels"] and campos_de(prevencion)[0]["Estado"] == "Backlog", prevencion
from pathlib import Path
lecciones = Path("estado/lecciones/claude.md").read_text(encoding="utf-8")
assert any("topes de tamaño" in linea and f"(aprendida en #{n})" in linea for linea in lecciones.splitlines()), lecciones
PY
# (c) el desatascador no lo consigue: aviso de «error no controlado» con mención, una sola vez y sin otra sesión
ci_demo failure
NNO=$(nueva_242 des-no des_no claude "")
for i in 1 2 3; do python3 equipo.py demo una-vez > "$S.des-no$i.log" 2>&1 || true; done
comprobar_rev "$NNO" "nivel 3: si el desatascador no lo consigue, llega el aviso de error no controlado (una vez)" <<'PY' || cat "$S".des-no*.log
from revlib import *
import iateam.desatascador as DS
assert registro_estado() == "bloqueada" and "CI en rojo" in (campos.get("Bloqueo") or ""), campos
assert len(sesiones_desatascador()) == 1, sesiones_desatascador()
n3 = [c for c in issue["comments"] if c.startswith(DS.CABECERA_N3)]
assert len(n3) == 1 and "@oscar" in n3[0] and "no sé qué falla aquí" in n3[0], issue["comments"]
PY
# (b) revisor con un «SyntaxError» falso: rondas agotadas; el nivel 1 aplica la recomendada (otra vuelta con el
# agente), se agotan otra vez (mismo fallo) y el coordinador escala solo al desatascador, que lo demuestra
ci_demo success
NSF=$(nueva_242 des-sint des_sint local "[SINTAXIS_FALSO:src/des_sint.py]")
for i in 1 2 3 4; do python3 equipo.py demo una-vez > "$S.des-sint$i.log" 2>&1 || true; done
cat "$S".des-sint[1-4].log > "$S.des-sint.log"
L2="$S.des-sint.log" comprobar_rev "$NSF" "nivel 2: tras fallar la recomendada, el desatascador demuestra que el SyntaxError es falso y se acepta la revisión" <<'PY' || cat "$S.des-sint.log"
from revlib import *
import iateam.desatascador as DS
assert "Gestión automática" in "\n".join(issue["comments"]), issue["comments"]   # nivel 1: otra vuelta
assert "rondas agotadas por 2.ª vez" in log_de("L2"), log_de("L2")
assert "desatascador: sesión con 'claude'" in log_de("L2") and "desatascador: demostrado" in log_de("L2")
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
d = [c for c in issue["comments"] if c.startswith(DS.CABECERA)]
assert len(d) == 1 and "acepta la revisión" in d[0] and "src/des_sint.py compila" in d[0], issue["comments"]
assert len(sesiones_desatascador()) == 1 and en_rama("src/des_sint.py") == "hola\n"
PY
cp "$S.demo-config-242.bak" proyectos/demo/config.json

