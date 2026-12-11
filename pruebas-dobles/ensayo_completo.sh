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
