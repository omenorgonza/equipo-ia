#!/usr/bin/env bash
# Ensayo completo del equipo contra el GitHub simulado (sin red ni credenciales). Lo usa la CI del repo equipo-ia
# como juez de cada PR. Las comprobaciones viven en pruebas-dobles/ensayo/: montaje.sh (secciones 1 a 4, comunes),
# ayudas.sh (funciones compartidas) y un archivo por grupo, NN-nombre.sh. Cada grupo monta su propio laboratorio
# simulado, así que los grupos no dependen unos de otros y pueden ir a la vez (la CI lanza un job por grupo).
# Más detalles en docs/ensayo.md.
#
#   bash pruebas-dobles/ensayo_completo.sh [/tmp/sim]             todos los grupos, uno tras otro
#   bash pruebas-dobles/ensayo_completo.sh --paralelo [/tmp/sim]  todos los grupos a la vez
#   bash pruebas-dobles/ensayo_completo.sh --grupo N [/tmp/sim]   solo el grupo N
#   bash pruebas-dobles/ensayo_completo.sh --lista                grupos y secciones de cada uno
#   bash pruebas-dobles/ensayo_completo.sh --total <carpeta>      suma los recuentos de los grupos (job de la CI)
#
# El grupo N usa la carpeta <sim>-gN (por defecto /tmp/sim-ci-gN) y deja <sim>-gN-salida.log y
# <sim>-gN-recuento.txt (OK propios, OK del montaje común, fallos, código de salida y segundos). Cada grupo usa su
# propio Ollama simulado en un puerto libre: dos ensayos con carpetas distintas pueden ir a la vez sin pisarse.
set -euo pipefail
ORIG=$(cd "$(dirname "$0")/.." && pwd)
ENSAYO="$ORIG/pruebas-dobles/ensayo"
YO="$ORIG/pruebas-dobles/ensayo_completo.sh"

grupos() {  # números de los grupos (1 2 … 10), según los archivos NN-*.sh de pruebas-dobles/ensayo/
  local f n
  for f in "$ENSAYO"/[0-9][0-9]-*.sh; do
    [ -f "$f" ] || continue
    n=$(basename "$f"); n=${n%%-*}
    echo $((10#$n))
  done
}
archivo_grupo() {  # archivo_grupo <n> → ruta de pruebas-dobles/ensayo/NN-*.sh
  local f
  for f in "$ENSAYO"/"$(printf '%02d' "$1")"-*.sh; do
    if [ -f "$f" ]; then echo "$f"; return 0; fi
  done
  return 1
}

ensayar_aceptar_revision_panel() {
  local numero
  numero=$(nueva_rev rev-agota-panel claude agota ci)
  python3 equipo.py demo una-vez > "$S.rev-agota-panel.log" 2>&1 || true
  if ! comprobar_rev "$numero" "el panel recomienda aceptar y su API reanuda la tarea" <<'PY'
from revlib import campos, com, n
import json
import subprocess
import threading
from unittest.mock import patch
from urllib.request import Request, urlopen

import panel as P

assert campos["Estado"] == "To Do" and "3 rondas agotadas" in campos.get("Bloqueo", ""), campos
assert len(com) == 3, com
with P.ThreadingHTTPServer(("127.0.0.1", 0), P.Manejador) as servidor:
    hilo = threading.Thread(target=servidor.serve_forever)
    hilo.start()
    base = f"http://127.0.0.1:{servidor.server_port}"

    def api(ruta, cuerpo=None):
        datos = None if cuerpo is None else json.dumps(cuerpo).encode()
        peticion = Request(base + ruta, datos, {"X-Token": P.TOKEN, "Content-Type": "application/json"})
        with urlopen(peticion, timeout=90) as respuesta:
            return json.load(respuesta)

    try:
        demo = next(p for p in api("/api/estado")["proyectos"] if p["nombre"] == "demo")
        tarjeta = next(t for t in demo["tarjetas"]["To Do"] if t["numero"] == n)
        assert tarjeta["recomendada"] == "aceptar" and tarjeta["aceptar"] and tarjeta["reintentar"], tarjeta
        navegador = r"""
const assert = require("node:assert/strict");
const html = require("node:fs").readFileSync("panel.html", "utf8");
const tarjeta = JSON.parse(process.argv[1]);
const numero = tarjeta.numero;
const peticiones = [];
const post = (ruta, cuerpo) => { peticiones.push([ruta, cuerpo]); return {ok: true}; };
const toast = () => {}, setTimeout = () => {}, confirm = () => true;
const funciones = ["esc", "botonesPausa", "reanudar"].map(nombre =>
  html.match(new RegExp("^(?:async )?function " + nombre + "\\(.*?(?:}$|\\n[^]*?^})", "m"))[0]);
const contexto = require("node:vm").createContext({post, toast, setTimeout, confirm, dataset: {}});
const pintar = require("node:vm").runInContext(funciones.join("\n") + "\nbotonesPausa", contexto);
function pulsar(acciones, texto) {
  const boton = acciones.match(/<button\b[^>]*>[^<]*<\/button>/g).find(b => b.includes(texto));
  assert.ok(boton, acciones);
  const clic = boton.match(/onclick="([^"]+)"/)[1];
  require("node:vm").runInContext(clic, contexto);
  return boton;
}
const agotada = pintar("demo", tarjeta);
assert.ok(!agotada.includes("▶ Continuar") && agotada.includes("Corregir con el agente"), agotada);
const aceptar = pulsar(agotada, "Aceptar el código tal cual");
assert.ok(aceptar.includes(`title="python3 coordinador.py reanudar ${numero} --aceptar-revision"`), aceptar);
pulsar(pintar("demo", {numero, reanudar: true}), "▶ Continuar");
console.log(JSON.stringify(peticiones));
"""
        aceptar, continuar = json.loads(subprocess.check_output(["node", "-e", navegador, json.dumps(tarjeta)]))
        ruta = "/api/proyecto/demo/reanudar"
        assert continuar == [ruta, {"numero": n}], continuar
        with patch.object(P, "reanudar", return_value={"ok": True}) as reanudar:
            api(*continuar)
            reanudar.assert_called_once_with("demo", n)
        assert aceptar == [ruta, {"numero": n, "aceptar_revision": True}], aceptar
        resultado = api(*aceptar)
        assert resultado["ok"], resultado
    finally:
        servidor.shutdown()
        hilo.join()
PY
  then
    cat "$S.rev-agota-panel.log"
    return
  fi
  python3 equipo.py demo una-vez > "$S.rev-aceptada-panel.log" 2>&1 || true
  comprobar_rev "$numero" "aceptada por la API: Testing / Review sin más rondas" <<'PY' || cat "$S.rev-aceptada-panel.log"
from revlib import campos, com, pr
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert len(com) == 3 and "aceptada por Óscar" in pr["body"] and not pr["draft"], (com, pr)
PY
}

ensayar_limites_correccion() {
  python3 - <<'PY' \
    && ok "la primera ronda con al menos 10 líneas fija la referencia del freno" \
    || mal "el freno no toma una referencia tras el diff inicial pequeño"
import unittest
from unittest.mock import Mock, patch

import coordinador as C

p = Mock(cfg={"revision": C.REVISION_DEFECTO})
ronda = {"autor": "local", "n": 1, "tipo": "cambios", "sha": "abc", "revisor": "claude",
         "hallazgos": [], "lineas": 4}
rev = {"rondas": [ronda]}
with patch.object(C, "log"):
    C.Procesador._frenar_crecimiento(p, None, 1, None, "main", rev, {}, "local")
    p.git.run.assert_not_called()
    rev["rondas"].append(dict(ronda, n=2, lineas=150))
    p.git.run.return_value = "@@ -0,0 +1,600 @@\n" + "+línea\n" * 600
    with unittest.TestCase().assertRaisesRegex(C.Bloqueo, "de 150 a 600 líneas"):
        C.Procesador._frenar_crecimiento(p, None, 1, None, "main", rev, {}, "local")
    assert rev["agotada"], rev
PY
  python3 - <<'PY' \
    && ok "una corrección sin cambios se bloquea si falta el diff o la revisión pendiente, o si falló la CI" \
    || mal "una corrección sin cambios no se bloqueó como debía"
import contextlib
import json
import unittest
from subprocess import CompletedProcess
from unittest.mock import Mock, patch

import coordinador as C


class CorreccionSinCambios(unittest.TestCase):
    def test_bloqueo(self):
        pendiente = {"rondas": [{"hallazgos": [
            {"gravedad": "bloqueante", "archivo": "x", "detalle": "Falta corregir x"},
        ]}]}
        casos = [
            ("sin diff", {"revision": pendiente}, "", None),
            ("sin hallazgos", {"revision": {"rondas": [{"hallazgos": []}]}}, "x", None),
            ("CI en rojo", {"revision": pendiente, "ci_fallo": "fallo CI"}, "x", None),
            ("sin revisión guardada", {}, "x", "Corrige x"),
        ]
        for caso, tiempos, diff, correccion in casos:
            with self.subTest(caso=caso), contextlib.ExitStack() as recursos:
                fila = {"paso": "worktree", "pr_numero": 1, "rama": "autor", "worktree": ".",
                        "intentos": 1, "rama_base": "main", "commit_base": "base", "tiempos": json.dumps(tiempos)}
                p = Mock(cfg={"revision": C.REVISION_DEFECTO, "timeout_agente_s": 1})
                p._tiempos.return_value = tiempos
                p._estado_escalada_fallos.return_value = None
                p.dependencias_listas.return_value = []
                p.turno.return_value = p._log_si_fuera.return_value = contextlib.nullcontext()
                p._sucio.return_value = False
                p.git.run.return_value = diff
                recursos.enter_context(patch.multiple(
                    C, obtener=Mock(return_value=fila), actualizar=Mock(), progreso_iniciar=Mock(),
                    progreso_actividad=Mock(), log=Mock(), construir_prompt=Mock(return_value=""),
                    validar_issue=Mock(return_value=("local", {"dependencias": []})),
                    invocar_agente=Mock(return_value=(CompletedProcess(["agente"], 0, "", ""), {})),
                ))
                if correccion:
                    recursos.enter_context(patch.object(C, "prompt_correccion", return_value=correccion))
                with self.assertRaisesRegex(C.Bloqueo, "terminó sin modificar archivos"):
                    C.Procesador._procesar(p, None, {"number": 1, "title": caso})
                p._marcar.assert_not_called()
                self.assertNotIn("repetir", tiempos.get("revision") or {})


unittest.main()
PY
}

ensayar_nombre_pr_instalacion() {
  GIT_ALLOW_PROTOCOL=file python3 - <<'PY' \
    && ok "nombre configurado en el título y el cuerpo de la PR de instalación" \
    || mal "nombre configurado en el título o el cuerpo de la PR de instalación"
import json
import os
from pathlib import Path
from unittest.mock import patch

import equipo as E

repo = E.cfg_proyecto("demo")["repo"]
nombre = "Equipo de ensayo de instalación"
config = {**E.equipo_cfg(), "nombre_equipo": nombre}
# Demo ya tiene historia. Importarlo con otro tablero genera cambios en la rama de instalación.
with patch.object(E, "equipo_cfg", return_value=config):
    resultado = E.crear_proyecto("ensayo-instalacion", [repo], crear_repos=False, stack="python", descripcion="")

estado = json.loads(Path(os.environ["FAKE_GH_STATE"]).read_text(encoding="utf-8"))
prs = [pr for pr in estado["prs"] if pr["repo"] == repo and pr["head"] == "equipo-ia/instalacion"
       and pr["state"] == "OPEN"]
assert len(prs) == 1, prs
pr = prs[0]
assert resultado["prs"] == [pr["url"]], resultado
assert pr["title"] == f"{nombre}: instalación del tablero y el mantenimiento", pr["title"]
assert pr["body"].startswith(f"Instala **{nombre}** en este repositorio."), pr["body"]
PY
}

ensayar_aviso_sencillo() {
  python3 - <<'PY' && ok "aviso sencillo, detalles literales y opciones sin plantilla" || mal "aviso sencillo"
import re
from unittest.mock import patch

import diagnosticos as D

ruta = "/ejemplo/index.lock"
causa_lock = f"Unable to create '{ruta}': File exists"
with patch.object(D, "_cfg_disco", side_effect=AssertionError("Lectura de configuración del entorno")):
    cuota = D.diagnosticar("Cuota agotada", 3, extra={"reanudar_en": "14:05"}, cfg={})
    lock = D.diagnosticar(causa_lock, 3, extra={"index_lock": ruta},
                          cfg={"diagnosticos": {"arreglar_solos": True}})
assert "14:05" in cuota["si_no_haces_nada"]
assert "volverá a comprobar" in lock["si_no_haces_nada"]

evidencia = "AssertionError: <script>\n\n~~~~\n</details>"
ci = D.diagnosticar("CI en rojo: FAILURE\n" + evidencia, 3, evidencia, cfg={})
visible, tecnico = D.render_aviso(ci).split("<details>", 1)
assert "Repetir las comprobaciones" in visible and "Relanzar la CI" not in visible
assert not D._PROHIBIDAS_RE.search(visible)
cercas = re.findall(r"^~{5,}$", tecnico, re.M)
assert len(cercas) == 2 and cercas[0] == cercas[1]
assert evidencia in tecnico.split(cercas[0])[1]

ci["opciones"] = [D._op("Revisar el log y reanudar", "Instrucciones técnicas")]
visible, tecnico = D.render_aviso(ci).split("<details>", 1)
assert "| A. Revisar el fallo y continuar | Ver detalles técnicos | — | — |" in visible
assert "A. Instrucciones técnicas" in tecnico
PY
}

ensayar_traductor_sin_credenciales() {
  # #162: el grupo 8 da por hecho que el doble rechaza la clave en la rama del traductor; aquí se comprueba.
  python3 - <<'PY' && ok "traductor simulado: con ANTHROPIC_API_KEY sale con «FUGA DE CREDENCIALES» y sin frase" \
    || mal "traductor simulado: no detecta ANTHROPIC_API_KEY"
import os, subprocess, sys
from pathlib import Path

fake = str(Path("pruebas-dobles/fake_agente.py").resolve())
orden = [sys.executable, fake, "run", "--standalone", "--model", "ollama/x", "Explica en español qué pasó"]
limpio = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "OPENAI_", "FAKE_TRADUCTOR_"))}
frase = "Frase del traductor de prueba."
bien = subprocess.run(orden, env={**limpio, "FAKE_TRADUCTOR_FRASE": frase}, capture_output=True, text=True)
assert bien.returncode == 0 and bien.stdout.strip() == frase, bien
fuga = subprocess.run(orden, env={**limpio, "FAKE_TRADUCTOR_FRASE": frase, "ANTHROPIC_API_KEY": "sk-ant-x"},
                      capture_output=True, text=True)
assert fuga.returncode == 3 and frase not in fuga.stdout and "FUGA DE CREDENCIALES" in fuga.stderr, fuga
PY
}

seccion_extra() {
  if [ "$1" = listar ]; then
    echo "    $3"
  else
    echo "== $3"
    "$2"
  fi
}

extras_grupo() {
  case "$1" in
    2)
      seccion_extra "$2" ensayar_aceptar_revision_panel "Aceptar desde el panel una revisión con las rondas agotadas"
      ;;
    3)
      seccion_extra "$2" ensayar_limites_correccion "Freno de crecimiento y correcciones sin cambios"
      ;;
    8)
      seccion_extra "$2" ensayar_aviso_sencillo "Aviso sencillo con configuración explícita"
      seccion_extra "$2" ensayar_traductor_sin_credenciales "El traductor simulado falla si hereda ANTHROPIC_API_KEY"
      ;;
    10)
      seccion_extra "$2" ensayar_nombre_pr_instalacion "Nombre del equipo en la PR de instalación"
      ;;
  esac
}

# --interno <n> <sim>: lo que ejecuta cada grupo (no se usa a mano). Montaje, ayudas y el archivo del grupo se cargan
# con `.` en este mismo proceso, con las mismas opciones (set -euo pipefail), funciones ok/mal y contador FALLOS.
# Ojo: las secciones usan N, NR, R… para sus issues; las variables del lanzador llevan el prefijo ENSAYO_.
if [ "${1:-}" = --interno ]; then
  ENSAYO_GRUPO=$2; S=$3
  ENSAYO_ARCHIVO=$(archivo_grupo "$ENSAYO_GRUPO")
  FALLOS=0
  # El montaje es igual en todos los grupos: sus OK llevan su propia marca y --total los suma una sola vez.
  ok() { echo "MONTAJE OK    $*"; }
  mal() { echo "FALLO $*"; FALLOS=$((FALLOS + 1)); }
  # Cada grupo arranca su propio Ollama simulado (montaje.sh) y aquí se para solo ese, nunca el de otro grupo.
  parar_ollama() {
    local p
    p=$(cat "$S.ollama-puerto" 2>/dev/null || true)
    if [[ "$p" =~ ^[0-9]+$ ]]; then pkill -f "fake_ollama\.py $p\$" 2>/dev/null || true; fi
  }
  trap parar_ollama EXIT
  # shellcheck source=ensayo/montaje.sh
  . "$ENSAYO/montaje.sh"
  ok() { echo "OK    $*"; }
  # shellcheck source=ensayo/ayudas.sh
  . "$ENSAYO/ayudas.sh"
  # shellcheck disable=SC1090
  . "$ENSAYO_ARCHIVO"
  extras_grupo "$ENSAYO_GRUPO" ejecutar
  if [ "$FALLOS" -gt 0 ]; then echo "RESULTADO del grupo $ENSAYO_GRUPO: $FALLOS fallo(s)"; exit 1; fi
  echo "RESULTADO del grupo $ENSAYO_GRUPO: todo en verde"
  exit 0
fi

uso() { sed -n '8,12p' "$YO" | sed 's/^# //'; }

correr_grupo() {  # correr_grupo <n> <base> <mostrar: si|no> → código de salida del grupo
  local n=$1 s="$2-g$1" mostrar=$3 inicio codigo oks montaje fallos
  local log="$s-salida.log" recuento="$s-recuento.txt"
  inicio=$(date +%s)
  rm -f "$recuento"
  set +e
  if [ "$mostrar" = si ]; then
    bash "$YO" --interno "$n" "$s" 2>&1 | tee "$log"
    codigo=${PIPESTATUS[0]}
  else
    bash "$YO" --interno "$n" "$s" > "$log" 2>&1
    codigo=$?
  fi
  set -e
  oks=$(grep -c '^OK ' "$log" || true)            # comprobaciones propias del grupo
  montaje=$(grep -c '^MONTAJE OK ' "$log" || true)  # las del montaje común (iguales en todos los grupos)
  fallos=$(grep -c '^FALLO ' "$log" || true)
  echo "grupo=$n archivo=$(basename "$(archivo_grupo "$n")") ok=$oks montaje=$montaje fallos=$fallos" \
       "codigo=$codigo segundos=$(( $(date +%s) - inicio ))" > "$recuento"
  return "$codigo"
}

# El total es la suma de los OK propios de cada grupo MÁS los del montaje común contados una sola vez (el menor de los
# grupos: todos ejecutan el mismo montaje). Así coincide con el ensayo de un solo script, que montaba una vez, y las
# repeticiones del montaje no pueden compensar comprobaciones perdidas al repartir las secciones.
sumar() {  # sumar <carpeta> [<prefijo>]: suma los <prefijo>-gN-recuento.txt (cualquier prefijo si falta)
  local carpeta=$1 prefijo=${2:-} n f x ok_n mon_n cod oks=0 montaje="" grupos_n=0 malos="" codigo=0
  for n in $(grupos); do
    grupos_n=$((grupos_n + 1)); f=""
    if [ -n "$prefijo" ]; then
      [ -f "$carpeta/$prefijo-g$n-recuento.txt" ] && f="$carpeta/$prefijo-g$n-recuento.txt"
    else
      for x in "$carpeta"/*-g"$n"-recuento.txt; do [ -f "$x" ] && f=$x; done
    fi
    if [ -z "$f" ]; then
      echo "  grupo $n: sin recuento (el grupo no llegó a terminar)"; malos="$malos $n"; codigo=1; continue
    fi
    echo "  $(cat "$f")"
    ok_n=$(sed -n 's/.* ok=\([0-9]*\).*/\1/p' "$f"); cod=$(sed -n 's/.* codigo=\([0-9]*\).*/\1/p' "$f")
    mon_n=$(sed -n 's/.* montaje=\([0-9]*\).*/\1/p' "$f")
    oks=$((oks + ${ok_n:-0}))
    if [ -z "$montaje" ] || [ "${mon_n:-0}" -lt "$montaje" ]; then montaje=${mon_n:-0}; fi
    if [ "${cod:-1}" != 0 ]; then malos="$malos $n"; codigo=1; fi
  done
  montaje=${montaje:-0}
  echo "TOTAL: $((oks + montaje)) OK en $grupos_n grupos ($montaje del montaje común, contados una vez," \
       "y $oks propios de los grupos)"
  oks=$((oks + montaje))
  if [ -n "${OK_MINIMO:-}" ] && [ "$oks" -lt "$OK_MINIMO" ]; then
    echo "Hay menos OK que el mínimo ($OK_MINIMO): ¿se ha perdido alguna comprobación al mover el ensayo?"; codigo=1
  fi
  if [ "$codigo" = 0 ]; then echo "RESULTADO: todo en verde"; else echo "RESULTADO: grupos con fallos:$malos"; fi
  return "$codigo"
}

MODO=todos
case "${1:-}" in
  --paralelo) MODO=paralelo; shift ;;
  --grupo)
    N=${2:-}
    [[ "$N" =~ ^[0-9]+$ ]] && N=$((10#$N))   # «08» → 8 (printf %02d no acepta ceros a la izquierda)
    if ! [[ "$N" =~ ^[0-9]+$ ]] || ! archivo_grupo "$N" > /dev/null; then
      echo "Grupo no válido: «$N». Grupos: $(grupos | tr '\n' ' ')" >&2; exit 2
    fi
    MODO=grupo; shift 2 ;;
  --lista)
    echo "Montaje común (todos los grupos, pruebas-dobles/ensayo/montaje.sh):"
    sed -n 's/^ *echo "== \(.*\)"$/    \1/p' "$ENSAYO/montaje.sh"
    for n in $(grupos); do
      f=$(archivo_grupo "$n")
      echo "Grupo $n ($(basename "$f")):"
      sed -n 's/^ *echo "== \(.*\)"$/    \1/p' "$f"
      extras_grupo "$n" listar
    done
    exit 0 ;;
  --total)
    [ -d "${2:-}" ] || { echo "Uso: $0 --total <carpeta con los *-gN-recuento.txt>" >&2; exit 2; }
    echo "Recuento de los grupos del ensayo:"
    sumar "$2" && exit 0 || exit 1 ;;
  -h|--help) uso; exit 0 ;;
  -*) uso >&2; exit 2 ;;
esac
BASE=${1:-/tmp/sim-ci}
mkdir -p "$(dirname "$BASE")"
CODIGO=0

case "$MODO" in
  grupo)
    correr_grupo "$N" "$BASE" si || CODIGO=1
    cat "$BASE-g$N-recuento.txt" ;;
  todos)
    for n in $(grupos); do
      echo "######## Grupo $n: $(basename "$(archivo_grupo "$n")")"
      correr_grupo "$n" "$BASE" si || CODIGO=1
    done
    echo
    echo "Recuento de los grupos del ensayo:"
    sumar "$(dirname "$BASE")" "$(basename "$BASE")" || CODIGO=1 ;;
  paralelo)
    # Cada grupo monta su laboratorio con su propio Ollama simulado (montaje.sh), así que se lanzan todos a la vez.
    echo "Ensayando los grupos a la vez (salida de cada uno en $BASE-gN-salida.log)…"
    PIDS=()
    for n in $(grupos); do
      correr_grupo "$n" "$BASE" no &
      PIDS+=("$!")
    done
    for p in "${PIDS[@]}"; do wait "$p" || CODIGO=1; done
    for n in $(grupos); do
      if ! grep -q ' codigo=0 ' "$BASE-g$n-recuento.txt" 2>/dev/null; then
        echo
        echo "######## Grupo $n con fallos ($BASE-g$n-salida.log):"
        grep -E '^(== |FALLO )' "$BASE-g$n-salida.log" || true
        tail -15 "$BASE-g$n-salida.log"
      fi
    done
    echo
    echo "Recuento de los grupos del ensayo:"
    sumar "$(dirname "$BASE")" "$(basename "$BASE")" || CODIGO=1 ;;
esac

# Sin pkill global: cada grupo para su propio Ollama simulado al salir y no corta los de otros ensayos en marcha.
exit "$CODIGO"
