# Grupo 11 del ensayo. El lanzador carga montaje.sh y ayudas.sh antes de este archivo.

echo "== Evaluación de local-plus con un agente simulado"
python3 - <<'PY'
import json
import sys
from pathlib import Path

ruta = Path("proyectos/equipo-ia/config.json")
ruta.parent.mkdir(parents=True, exist_ok=True)
cfg = json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else {}
cfg.setdefault("agentes", {})["local-plus"] = {
    "proveedor": "ollama",
    "bin": [sys.executable, str(Path("pruebas-dobles/ensayo/agente_evaluado_simulado.py").resolve())],
    "modelo": "ollama/simulado",
    "activo": True,
}
ruta.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
PY

for fallo in 0 1; do
  salida="$S.evaluar-$fallo.log"
  if ENSAYO_EVALUAR_FALLO="$fallo" python3 equipo.py equipo-ia evaluar local-plus > "$salida" 2>&1 &&
    python3 - "$salida" "$fallo" <<'PY'
import re
import sys
from pathlib import Path

from iateam.evaluacion import reparto

salida = Path(sys.argv[1]).read_text(encoding="utf-8")
con_fallo = sys.argv[2] == "1"
informado = re.search(r"^Informe: (.+)$", salida, re.M)
assert informado, salida
informe = Path(informado[1]).resolve()
assert informe.parent == Path("docs/evaluaciones").resolve(), informe
assert re.fullmatch(r"local-plus-\d{4}-\d{2}-\d{2}\.md", informe.name), informe
texto = informe.read_text(encoding="utf-8")
assert "| Caso | Resultado | Tiempo (s) | Motivo del fallo |\n| --- | --- | ---: | --- |" in texto, texto
filas = re.findall(r"^\| ([\w-]+) \| (Aprobado|Fallido) \| \d+\.\d{2} \| (.*?) \|$", texto, re.M)
orden = ("Fallido", "Agente (código 1): Fallo intencionado del agente simulado") if con_fallo else ("Aprobado", "—")
assert filas == [
    ("ci-cancelada", "Aprobado", "—"),
    ("nota-evaluacion", "Aprobado", "—"),
    ("orden-integracion", *orden),
], texto
valor = re.search(r"^Nota: \*\*(\d+\.\d{2})/10\*\*$", texto, re.M)
assert valor, texto
nota = float(valor[1])
assert nota == (6.67 if con_fallo else 10.0), texto
esperado = {"nivel": "medio", "porcentaje": 25} if con_fallo else {"nivel": "alto", "porcentaje": 50}
assert reparto(nota) == esperado, (nota, reparto(nota))
print(f"Nota {nota:.2f}/10, reparto del {esperado['porcentaje']} %")
PY
  then
    ok "informe y reparto de local-plus (fallo simulado: $fallo)"
  else
    cat "$salida"
    mal "informe o reparto de local-plus (fallo simulado: $fallo)"
  fi
done

echo "== Conclusiones de evaluar-equipo con el historial de prueba (E3 de #335)"
if python3 pruebas-dobles/historial/demo.py > "$S.evaluar-equipo.log" 2>&1; then
  ok "evaluar-equipo separa atascos y fallos propios, y pide más datos con poca muestra"
else
  cat "$S.evaluar-equipo.log"
  mal "conclusiones de evaluar-equipo con el historial de prueba"
fi
