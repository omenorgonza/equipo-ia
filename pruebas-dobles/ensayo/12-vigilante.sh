# También se puede ejecutar solo, desde la raíz, sin servicios de red ni montaje.
echo "== A6. Reinicio del coordinador simulado y resumen diario"
if PYTHONPATH="${ORIG:-$PWD}" python3 "${ORIG:-$PWD}/pruebas-dobles/ensayo/vigilante_simulado.py"; then
  if declare -F ok >/dev/null; then ok "vigilante recupera el coordinador y publica el resumen"; fi
else
  if declare -F mal >/dev/null; then mal "vigilante o resumen diario"; else exit 1; fi
fi
