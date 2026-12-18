# Grupo 6 del ensayo: vista «Tablero», siguiente paso, dependencias, cola de To Do (secciones 4 bis, 4 sexies,
# 4 octies y 4 decies) y el panel local (5, 5b, 5c, 5a bis, 5d y 5e). Van juntas porque el panel comprueba el
# estado que dejan las primeras: la agrupación de la vista (4 bis), las dependencias #ND/#NR/#NS (4 octies), la
# cola con #QC/#QF y la tarjeta bloqueada #QD (4 decies). El panel usa el puerto 8791. 4 decies ter (S3 de #335)
# no usa el laboratorio: lleva su propio `gh` simulado (solapes_encadenados.py).

python3 "$ORIG/pruebas-dobles/ensayo/orden_integracion.py" \
  && ok "Orden de integración: tres tarjetas de Review, con la misma línea en el panel y la CLI" \
  || mal "Orden de integración en el panel o en la CLI (se necesita node para el HTML)"

echo "== 4 decies ter. Cola con dos solapes encadenados y una CI cancelada y sustituida (S3 de #335)"
python3 "$ORIG/pruebas-dobles/ensayo/solapes_encadenados.py" > "$S.solapes-encadenados.log" 2>&1 \
  && ok "solapes encadenados: Siguiente nombra cada PR que frena, recalcula al integrar y la CI sustituta cuenta" \
  || { cat "$S.solapes-encadenados.log"; mal "solapes encadenados o CI cancelada sustituida (S3 de #335)"; }

echo "== 4 bis. Vista «Tablero»: columnas por Estado (sin aviso) o por otro campo (aviso con el arreglo)"
python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
for proyecto, campo in (("ensayo", "Estado"), ("demo", "Status")):
    n = str(json.load(open(f"proyectos/{proyecto}/config.json"))["tablero"]["numero"])
    s["projects"][n]["views"] = [{"name": "Tablero", "layout": "BOARD_LAYOUT", "agrupar": [campo]},
                                 {"name": "Planning", "layout": "TABLE_LAYOUT"}]
json.dump(s, open(st, "w"))
PY
python3 equipo.py ensayo tablero verificar > "$S.verif-ok.log" 2>&1 || true
if grep -q "Columnas de «Tablero»: \['Estado'\]" "$S.verif-ok.log" && ! grep -q "Column by" "$S.verif-ok.log"; then
  ok "agrupada por Estado: verificar sin aviso"
else cat "$S.verif-ok.log"; mal "verificar avisa con la vista agrupada por Estado"; fi
python3 equipo.py demo tablero verificar > "$S.verif-mal.log" 2>&1 || true
grep -q "agrupa las columnas por Status, no por Estado: Vista Tablero → Column by → Estado → Save" "$S.verif-mal.log" \
  && ok "agrupada por Status: verificar avisa con la instrucción" || { cat "$S.verif-mal.log"; mal "verificar sin aviso de agrupación"; }

echo "== 4 sexies. Siguiente paso recomendado (¿Qué hago ahora?) y campo «Siguiente» del tablero"
PYTHONPATH="$ORIG/repo-plantilla/.equipo-ia" python3 - <<'PY' && ok "siguiente paso: integrar, esperas por solape y dependencia, reanudar, solape inofensivo" || mal "siguiente paso (reglas)"
import tablero_lib as T
R = "oscar/x"
def card(n, estado, archivos=("coordinador.py",), agente="claude", deps=(), bloqueo=""):
    cuerpo = (f"### Agente\n\n{agente}\n\n### Archivos permitidos\n\n" + "\n".join(archivos) +
              "\n\n### Comando de prueba\n\nci\n\n### Dependencias\n\n" + (" ".join(f"#{d}" for d in deps) or "ninguna"))
    return {"item_id": f"I{n}", "numero": n, "repo": R, "titulo": f"Tarea {n}", "cuerpo": cuerpo,
            "creada": f"2026-01-{n:02d}", "abierta": True, "etiquetas": [f"agent:{agente}"], "estado": estado,
            "prioridad": "P2 normal", "bloqueo": bloqueo, "siguiente": "", "url": f"https://x/{n}"}
def pr(num, ci="verde", archivos=("coordinador.py",), conflicto=False):
    return {"pr": num, "url": f"https://x/pull/{num}", "ci": ci, "borrador": False, "conflicto": conflicto,
            "archivos": list(archivos)}
items = [card(1, T.REVIEW), card(2, T.PLANNING), card(3, T.PLANNING),
         card(4, T.PLANNING, archivos=("README.md", "docs/guia.md", "pruebas-dobles/ensayo_completo.sh")),
         card(5, T.PLANNING, archivos=("panel.py",), deps=(1,)),
         card(6, T.PLANNING, archivos=("equipo.py",), bloqueo="Bloqueo de un intento anterior"),
         card(7, T.DONE), card(8, T.PLANNING, archivos=("equipo.py",))]
items[6]["siguiente"] = "texto viejo"
rec = T.recomendar(items, {(R, 1): pr(10, archivos=("coordinador.py", "README.md", "docs/guia.md",
                                                    "pruebas-dobles/ensayo_completo.sh"))})
sig = {n: rec["tarjetas"][(R, n)] for n in range(1, 9)}
a = rec["acciones"]
assert a[0]["tipo"] == "integrar" and a[0]["numero"] == 1 and "PR #10" in a[0]["texto"], a
assert rec["resumen"].startswith("Siguiente paso: integrar la PR #10"), rec["resumen"]
assert sig[1].startswith("▶ 1 · integrar la PR #10"), sig[1]
for n in (2, 3):
    assert sig[n].startswith("⏸ espera") and "coordinador.py" in sig[n] and "PR #10" in sig[n], sig
    assert any(e["numero"] == n and "coordinador.py" in e["texto"] for e in rec["esperas"]), rec["esperas"]
assert sig[5].startswith("⏸ espera dependencia #1") and "en review, sin integrar" in sig[5], sig[5]
assert any(x["numero"] == 6 and x["tipo"] == "reanudar" and x["comando"] == "reanudar 6" for x in a), a
assert "reanudar 6" in sig[6], sig[6]
assert any(x["numero"] == 4 and x["tipo"] == "todo" for x in a), (a, sig[4])
assert sig[8].startswith("⏸ espera a #6") and "equipo.py" in sig[8], sig[8]
assert sig[7] == "", sig[7]
# CI en rojo o conflictos: no se integra; la acción es reintentar con el agente.
rec = T.recomendar(items[:1], {(R, 1): pr(10, ci="rojo")})
assert rec["acciones"][0]["comando"] == "reanudar 1 --desde agente", rec["acciones"]
rec = T.recomendar(items[:1], {(R, 1): pr(10, conflicto=True)})
assert rec["acciones"][0]["tipo"] == "arreglar" and "conflictos" in rec["acciones"][0]["texto"], rec["acciones"]
rec = T.recomendar(items[:1], {(R, 1): pr(10, ci="pendiente")})
assert not rec["acciones"] and rec["tarjetas"][(R, 1)].startswith("⏳"), rec
# Cadena en Review: la dependencia se integra antes aunque sea más nueva.
c = [card(11, T.REVIEW, archivos=("a.py",), deps=(12,)), card(12, T.REVIEW, archivos=("b.py",))]
rec = T.recomendar(c, {(R, 11): pr(21), (R, 12): pr(22)})
assert [x["numero"] for x in rec["acciones"]] == [12, 11], rec["acciones"]
assert T.resumen_ci([{"status": "COMPLETED", "conclusion": "SUCCESS"}]) == "verde"
assert T.resumen_ci([{"status": "IN_PROGRESS", "conclusion": ""}]) == "pendiente"
assert T.resumen_ci([{"status": "COMPLETED", "conclusion": "FAILURE"}]) == "rojo" and T.resumen_ci([]) == "sin_ci"
PY
escrituras() {
  python3 -c "import json,os; print(json.load(open(os.environ['FAKE_GH_STATE'])).get('escrituras', {}).get('Siguiente', 0))"
}
python3 equipo.py demo tablero siguiente > "$S.sig1.log" 2>&1 || true
E1=$(escrituras)
python3 - <<'PY' && ok "campo Siguiente rellenado en el tablero simulado (integrar primero)" || { cat "$S.sig1.log"; mal "campo Siguiente no rellenado"; }
import json, os
s = json.load(open(os.environ["FAKE_GH_STATE"]))
p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
review = [it["fields"] for it in p["items"].values() if it["fields"].get("Estado") == "Testing / Review"]
assert review and all(f.get("Siguiente") for f in review), review
assert any((f.get("Siguiente") or "").startswith("▶ 1 · integrar la PR #") for f in review), review
bloqueadas = [it["fields"] for it in p["items"].values() if it["fields"].get("Bloqueo")]
assert all("reanudar" in (f.get("Siguiente") or "") for f in bloqueadas), bloqueadas
PY
grep -q "^Siguiente paso: integrar la PR #" "$S.sig1.log" && grep -q "tarjeta(s) actualizada(s)" "$S.sig1.log" \
  && ok "tablero siguiente: la primera acción es integrar la PR" || { cat "$S.sig1.log"; mal "tablero siguiente: resumen"; }
python3 equipo.py demo tablero siguiente > "$S.sig2.log" 2>&1 || true
[ "$(escrituras)" = "$E1" ] && grep -q "0 tarjeta(s) actualizada(s)" "$S.sig2.log" \
  && ok "sin cambios no se vuelve a escribir el campo Siguiente" || { cat "$S.sig2.log"; mal "escrituras repetidas del campo Siguiente"; }
python3 - <<'PY' || mal "no pude simular la integración de una tarjeta en Review"
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
it = next(it for it in p["items"].values() if it["fields"].get("Estado") == "Testing / Review")
it["fields"]["Estado"] = "Done"               # simula la integración: la tarjeta sale de Review
s["issues"][it["issue"]]["state"] = "CLOSED"
n = s["issues"][it["issue"]]["number"]
for pr in s["prs"]:
    if pr["repo"] == "oscar/demo-app" and pr["head"].endswith(f"/issue-{n}"):
        pr["state"], pr["merged"] = "MERGED", True
s["sig_integrada"] = it["issue"]
json.dump(s, open(st, "w"))
PY
python3 equipo.py demo tablero siguiente > "$S.sig3.log" 2>&1 || true
python3 - <<'PY' && ok "campo Siguiente vaciado al integrarse la tarjeta" || { cat "$S.sig3.log"; mal "campo Siguiente no vaciado"; }
import json, os
s = json.load(open(os.environ["FAKE_GH_STATE"]))
p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
it = next(it for it in p["items"].values() if it.get("issue") == s["sig_integrada"])
assert not it["fields"].get("Siguiente"), it["fields"]
PY

echo "== 4 octies. Dependencias «Blocked by» de GitHub: tablero.py nueva --dep, coordinador (unión con la sección)"
ND=$(python3 equipo.py demo tablero nueva "Dependencia en Backlog" --agente local --objetivo "Crea docs/dep-base.md." \
  --archivo "docs/dep-base.md" --criterio "existe docs/dep-base.md" --prueba ci | num_de)
NR=$(python3 equipo.py demo tablero nueva "Espera por relación" --agente local --objetivo "Crea docs/dep-rel.md." \
  --archivo "docs/dep-rel.md" --criterio "existe docs/dep-rel.md" --prueba ci --todo | num_de)
python3 equipo.py demo tablero nueva "Espera por --dep" --agente local --objetivo "Crea docs/dep-sec.md." \
  --archivo "docs/dep-sec.md" --criterio "existe docs/dep-sec.md" --prueba ci --dep "$ND" --todo > "$S.dep1.log" 2>&1 || true
NS=$(num_de < "$S.dep1.log")
[ -n "$ND" ] && [ -n "$NR" ] && [ -n "$NS" ] && ok "tareas de dependencias creadas (#$ND Backlog, #$NR y #$NS To Do)" \
  || { cat "$S.dep1.log"; mal "no se crearon las tareas de dependencias"; }
ND="$ND" NR="$NR" NS="$NS" python3 - <<'PY' && grep -q "Blocked by #$ND: relación creada" "$S.dep1.log" \
  && ok "tablero.py nueva --dep crea la relación «blocked by» (POST con el id numérico) y la sección" \
  || { cat "$S.dep1.log"; mal "tablero.py nueva --dep no creó la relación"; }
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
k = lambda n: f"oscar/demo-app#{os.environ[n]}"
i = s["issues"][k("NS")]
assert i.get("blocked_by") == [k("ND")], i.get("blocked_by")
assert f"### Dependencias\n\n#{os.environ['ND']}" in i["body"], i["body"]
assert "api -X POST" in s["calls"], s["calls"][-10:]
# #NR: sin sección de dependencias; Óscar añade «Blocked by #ND» desde la tarjeta en GitHub.
assert "### Dependencias\n\nninguna" in s["issues"][k("NR")]["body"]
s["issues"][k("NR")]["blocked_by"] = [k("ND")]
json.dump(s, open(st, "w"), indent=1)
PY
FAKE_GH_FALLA_DEPENDENCIAS=1 python3 equipo.py demo tablero nueva "Dependencia con la API caída" --dep "$ND" > "$S.dep2.log" 2>&1 \
  && grep -q "Aviso: no pude crear la relación «blocked by» #$ND" "$S.dep2.log" && [ -n "$(num_de < "$S.dep2.log")" ] \
  && ok "si la API de dependencias falla, tablero.py nueva avisa y no aborta" || { cat "$S.dep2.log"; mal "fallo de la API de dependencias"; }
python3 equipo.py demo una-vez > "$S.dep3.log" 2>&1 || true
ND="$ND" NR="$NR" NS="$NS" python3 - "$S.dep3.log" <<'PY' && ok "coordinador: «blocked by» abierta sin sección espera igual que con la sección" \
  || { cat "$S.dep3.log"; mal "coordinador: dependencias «blocked by»"; }
import json, os, sys
res = json.loads([l for l in open(sys.argv[1], encoding="utf-8").read().splitlines() if l.startswith("{")][-1])
nr, ns = int(os.environ["NR"]), int(os.environ["NS"])
assert nr in res.get("esperando_dependencias", []) and ns in res.get("esperando_dependencias", []), res
s = json.load(open(os.environ["FAKE_GH_STATE"]))
p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
for n in (nr, ns):
    f = next(it["fields"] for it in p["items"].values() if it.get("issue") == f"oscar/demo-app#{n}")
    assert f.get("Estado") == "To Do" and not f.get("Bloqueo"), (n, f)
PY
ND="$ND" NR="$NR" python3 - <<'PY' && ok "coordinador: unión de sección y «blocked by»; cerrada → lista; API caída → solo la sección" \
  || mal "coordinador: reglas de la unión de dependencias"
import json, os, sys
sys.argv = ["coordinador.py"]
os.environ["EQUIPO_IA_PROYECTO"] = "demo"
import coordinador as C
proc = C.Procesador(C.cargar_config())
nd, nr = int(os.environ["ND"]), int(os.environ["NR"])
assert proc.dependencias_de(nr, []) == [nd], proc.dependencias_de(nr, [])
assert proc.dependencias_de(nr, [nd, 1]) == [nd, 1], proc.dependencias_de(nr, [nd, 1])
assert proc.dependencias_listas([nd]) == [nd]
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
s["issues"][f"oscar/demo-app#{nd}"]["state"] = "CLOSED"; json.dump(s, open(st, "w"), indent=1)
try:
    assert proc.dependencias_de(nr, []) == [], "una relación cerrada no hace esperar"
finally:
    s = json.load(open(st)); s["issues"][f"oscar/demo-app#{nd}"]["state"] = "OPEN"; json.dump(s, open(st, "w"), indent=1)
os.environ["FAKE_GH_FALLA_DEPENDENCIAS"] = "1"
assert proc.dependencias_de(nr, [7]) == [7]
del os.environ["FAKE_GH_FALLA_DEPENDENCIAS"]
assert proc.dependencias_listas(["otro/repo#3"]) == ["otro/repo#3"]
assert C.relaciones_bloqueo([{"number": 3, "state": "closed", "repository_url": "https://api.github.com/repos/o/r"}], "x/y") \
    == [{"repo": "o/r", "numero": 3, "abierta": False, "url": "https://github.com/o/r/issues/3"}]
PY

echo "== 4 decies. Varias tarjetas en To Do (#51): la cola espera solapes, distintivo 🟢/🟡 y PR al día al integrar"
PYTHONPATH="$ORIG/repo-plantilla/.equipo-ia" python3 - <<'PY' && ok "cola de To Do: 🟢 independiente, 🟡 en cola tras #N (PR, en curso, antes en To Do), orden:libre, README/docs no cuentan, respetar=false" || mal "cola de To Do (reglas)"
import tablero_lib as T
R = "oscar/x"
def card(n, estado, archivos, etiquetas=("agent:claude",)):
    cuerpo = "### Agente\n\nclaude\n\n### Archivos permitidos\n\n" + "\n".join(archivos) + "\n\n### Comando de prueba\n\nci\n"
    return {"item_id": f"I{n}", "numero": n, "repo": R, "titulo": f"Tarea {n}", "cuerpo": cuerpo,
            "creada": f"2026-01-{n:02d}", "abierta": True, "etiquetas": list(etiquetas), "estado": estado,
            "prioridad": "P2 normal", "bloqueo": "", "siguiente": "", "url": f"https://x/{n}"}
prs = {(R, 1): {"pr": 10, "url": "https://x/pull/10", "ci": "verde", "borrador": False, "conflicto": False,
                "archivos": ["coordinador.py", "README.md", "docs/guia-uso.md"]}}
items = [card(1, T.REVIEW, ["coordinador.py"]),
         card(2, T.DOING, ["panel.py"]),
         card(3, T.TODO, ["coordinador.py", "README.md"]),                 # comparte con la PR de #1
         card(4, T.TODO, ["README.md", "docs/*.md", "tablero.py"]),        # solo README/docs con #1: independiente
         card(5, T.TODO, ["panel.html", "panel.py"]),                       # comparte con #2, en curso
         card(6, T.TODO, ["tablero.py"]),                                   # comparte con #4, que va antes
         card(7, T.TODO, ["coordinador.py"], ("agent:claude", "orden:libre"))]
rec = T.recomendar(items, prs)
sig = {n: rec["tarjetas"][(R, n)] for n in range(1, 8)}
d = rec["distintivos"]
assert sig[3].startswith("🟡 en cola tras #1") and "coordinador.py" in sig[3] and "PR #10" in sig[3], sig[3]
assert d[(R, 3)] == {"tipo": "en_cola", "texto": "🟡 en cola tras #1", "motivo": sig[3], "tras": 1}, d[(R, 3)]
assert sig[4].startswith("🟢 independiente: la cogerá claude") and d[(R, 4)]["tipo"] == "independiente", sig[4]
assert sig[5].startswith("🟡 en cola tras #2") and "en curso" in sig[5], sig[5]
assert sig[6].startswith("🟡 en cola tras #4") and "va antes en To Do" in sig[6], sig[6]
assert sig[7].startswith("🟢 orden libre") and d[(R, 7)]["tipo"] == "libre", sig[7]
assert [e["numero"] for e in rec["en_cola"]] == [3, 5, 6], rec["en_cola"]
assert (R, 1) not in d and (R, 2) not in d, d  # el distintivo es solo de To Do
assert T.motivo_cola(R, 3, ["README.md", "docs/a.md"], T.ocupantes(items, prs)) is None
# La misma tarjeta sigue en cola hasta que se integra la última PR que comparte código.
doble = {(R, 1): dict(prs[(R, 1)], pr=275), (R, 9): dict(prs[(R, 1)], pr=262)}
for esperadas in ({275, 262}, {262}, set()):
    lectura = T.recomendar([items[2]], doble)
    motivo = lectura["tarjetas"][(R, 3)]
    assert {n for n in (275, 262) if f"PR #{n}" in motivo} == esperadas, motivo
    assert bool(lectura["en_cola"]) == bool(esperadas) and not lectura["acciones"], lectura
    if doble:
        del doble[min(doble)]
# Una «orden:libre» arranca, pero ocupa sus archivos para las de detrás (igual que en el coordinador)
libre = T.recomendar([card(20, T.TODO, ["util.py"], ("agent:claude", "orden:libre")), card(21, T.TODO, ["util.py"])], {})
assert libre["distintivos"][(R, 20)]["tipo"] == "libre", libre["distintivos"]
assert libre["distintivos"][(R, 21)]["texto"] == "🟡 en cola tras #20", libre["distintivos"]
# Sin poder leer las PR abiertas el coordinador no arranca a ciegas: nada se anuncia 🟢 independiente
ciega = T.recomendar(items, {}, prs_ok=False)
for n in (3, 4, 5, 6):
    assert ciega["distintivos"][(R, n)]["tipo"] == "en_cola" and "sin comprobar" in ciega["distintivos"][(R, n)]["texto"], ciega["distintivos"]
assert ciega["distintivos"][(R, 7)]["tipo"] == "libre", ciega["distintivos"]
assert not any(str(t).startswith("🟢 independiente") for t in ciega["tarjetas"].values()), ciega["tarjetas"]
# Si solo falla el listado de un repo secundario, las tarjetas del principal se comprueban normalmente
R2 = "oscar/otro"
sec = dict(card(30, T.TODO, ["util.py"]), repo=R2, item_id="I30")
parcial = T.recomendar(items + [sec], prs, repos_sin_prs={R2})
assert parcial["distintivos"][(R, 4)]["tipo"] == "independiente", parcial["distintivos"]
assert parcial["distintivos"][(R, 3)]["texto"] == "🟡 en cola tras #1", parcial["distintivos"]
assert "sin comprobar" in parcial["distintivos"][(R2.lower(), 30)]["texto"], parcial["distintivos"]
# Tablero.siguiente con el listado de R2 caído: escribe el distintivo de To Do de cada repo y también el
# «reanudar» de una tarjeta de To Do recién bloqueada (no deja su viejo 🟢), sin tocar Review
class TabDoble(T.Tablero):
    def __init__(self): self._campos, self.escrito, self.gh_bin, self.env = {T.CAMPO_SIGUIENTE: {}}, {}, ["gh"], None
    def poner_texto(self, item, campo, valor): self.escrito[item] = valor
real = T.prs_abiertas
def falso(repo, *a, **k):
    if repo.lower() == R2: raise T.ErrorTablero("gh pr list oscar/otro falló: HTTP 502")
    return {n: v for (r, n), v in prs.items() if r == repo.lower()}
T.prs_abiertas = falso
try:
    bloq = dict(card(8, T.TODO, ["nuevo.py"]), bloqueo="Pruebas fallidas", siguiente="🟢 independiente: la cogerá claude")
    viejo = [dict(it, siguiente="🟢 independiente: la cogerá claude") if it["estado"] == T.TODO else
             dict(it, siguiente="algo antiguo") for it in items + [sec]]
    tab = TabDoble()
    rs = tab.siguiente([R, R2], escribir=True, items=viejo + [bloq])
    # Con `solapes.respetar: false`, como antes: si falla la lectura de PR no se escribe nada en Siguiente
    tab_off = TabDoble()
    rs_off = tab_off.siguiente([R, R2], escribir=True, items=viejo + [bloq], solapes=False)
    assert rs_off["error_prs"] and rs_off["escritas"] is None and tab_off.escrito == {}, (rs_off, tab_off.escrito)
finally:
    T.prs_abiertas = real
assert rs["error_prs"] and rs["distintivos"][(R, 4)]["tipo"] == "independiente", rs
assert tab.escrito.get("I8", "").startswith("▶ reanudar 8"), tab.escrito
assert tab.escrito.get("I3", "").startswith("🟡 en cola tras #1") and "sin comprobar" in tab.escrito.get("I30", ""), tab.escrito
assert "I4" not in tab.escrito and "I1" not in tab.escrito and "I2" not in tab.escrito, tab.escrito
off =T.recomendar(items, prs, solapes=False)
assert all(off["tarjetas"][(R, n)].startswith("⏳ en cola: la cogerá") for n in (3, 4, 5, 6, 7)), off["tarjetas"]
assert not off["distintivos"] and not off["en_cola"], off
# El resumen nombra lo que esperan las tarjetas de To Do, no siempre «a que se integre la PR»
solo_ciega = T.recomendar([card(40, T.TODO, ["x.py"])], {}, prs_ok=False)["resumen"]
assert "leer las PR abiertas" in solo_ciega and "se integre la PR" not in solo_ciega, solo_ciega
plan = dict(card(41, T.PLANNING, ["y.py"]), cuerpo="### Agente\n\nclaude\n\n### Archivos permitidos\n\ny.py\n")  # sin prueba: no se recomienda
dep = dict(card(42, T.TODO, ["z.py"]), cuerpo=card(42, T.TODO, ["z.py"])["cuerpo"] + "\n\n### Dependencias\n\n#41\n")
solo_dep = T.recomendar([plan, dep], {})
assert solo_dep["distintivos"][(R, 42)]["tipo"] == "en_cola", solo_dep["distintivos"]
assert "dependencia" in solo_dep["resumen"] and "se integre la PR" not in solo_dep["resumen"], solo_dep["resumen"]
con_pr = T.recomendar([card(43, T.TODO, ["compartido.py"])],
                      {(R, 99): {"pr": 199, "archivos": ["compartido.py"], "ci": "verde", "conflicto": False,
                                 "borrador": False}})["resumen"]
assert "se integre la PR" in con_pr, con_pr
assert T.respetar_solapes({}) and T.respetar_solapes({"solapes": {}}) and T.respetar_solapes({"solapes": {"respetar": True}})
assert not T.respetar_solapes({"solapes": {"respetar": False}}) and not T.respetar_solapes({"solapes": {"respetar": "false"}})
PY
cola_tarea() {  # cola_tarea <letra> <marcas [COLA:archivo=texto]> <archivos permitidos…> → número de la issue (P0, To Do)
  local l=$1 marcas=$2; shift 2
  local args=(--archivo "docs/cola-$l.md") x
  for x in "$@"; do args+=(--archivo "$x"); done
  python3 equipo.py demo tablero nueva "Cola $l" --agente local --prioridad P0 \
    --objetivo "Crea el archivo docs/cola-$l.md con un título. $marcas" "${args[@]}" \
    --criterio "existe docs/cola-$l.md" --prueba ci --todo | sed -n 's/^#\([0-9]*\) creada.*/\1/p'
}
# A y B comparten compartido.py; C solo comparte README (con B) y el doc de A: independiente.
QA=$(cola_tarea a "[COLA:compartido.py=A] [COLA:tabla.py=A]" compartido.py tabla.py)
QB=$(cola_tarea b "[COLA:compartido.py=B]" compartido.py README.md)
QC=$(cola_tarea c "[COLA:otro.py=C]" otro.py README.md docs/cola-a.md)
[ -n "$QA" ] && [ -n "$QB" ] && [ -n "$QC" ] && ok "tres tarjetas del mismo agente en To Do (#$QA, #$QB, #$QC)" || mal "no se crearon las tarjetas de la cola"
python3 equipo.py demo una-vez > "$S.cola1.log" 2>&1 || true
python3 equipo.py demo una-vez > "$S.cola2.log" 2>&1 || true
QA="$QA" QB="$QB" QC="$QC" python3 - "$(resumen_de "$S.cola1.log")" "$(resumen_de "$S.cola2.log")" <<'PY' \
  && ok "cola: A, luego C sin esperar a integrar A; B espera «🟡 en cola tras #A» (campo Siguiente)" \
  || { tail -30 "$S.cola1.log" "$S.cola2.log"; mal "cola: orden A → C con B en espera"; }
import json, os, sys
r1, r2 = json.loads(sys.argv[1]), json.loads(sys.argv[2])
qa, qb, qc = (int(os.environ[k]) for k in ("QA", "QB", "QC"))
assert qa in r1.get("revision", []) and qb in r1.get("en_cola_tras_solape", []) and qc in r1.get("en_espera", []), r1
assert qc in r2.get("revision", []) and qb in r2.get("en_cola_tras_solape", []), r2
assert qc not in r1.get("en_cola_tras_solape", []), "C solo comparte README/docs: no debe esperar"
s = json.load(open(os.environ["FAKE_GH_STATE"]))
pr_a = next(p for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["head"].endswith(f"/issue-{qa}"))
assert pr_a["state"] == "OPEN" and not pr_a.get("merged"), "C no debe esperar a que se integre A"
p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
campos = lambda n: next(it["fields"] for it in p["items"].values() if it.get("issue") == f"oscar/demo-app#{n}")
fb = campos(qb)
assert fb.get("Estado") == "To Do" and not fb.get("Bloqueo"), fb
assert (fb.get("Siguiente") or "").startswith(f"🟡 en cola tras #{qa}") and "compartido.py" in fb["Siguiente"], fb
PY
grep -q "#$QB: 🟡 en cola tras #$QA" "$S.cola1.log" && ok "el log explica por qué espera B" || mal "el log no explica la espera de B"
# D (orden:libre) comparte tabla.py con la PR de A y arranca igual; F comparte otro.py con la PR de C y espera.
QD=$(cola_tarea d "[COLA:tabla.py=D]" tabla.py)
QF=$(cola_tarea f "[COLA:otro.py=F]" otro.py)
QD="$QD" python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
s["issues"][f"oscar/demo-app#{os.environ['QD']}"]["labels"].append("orden:libre")
json.dump(s, open(st, "w"), indent=1)
PY
python3 equipo.py demo tablero siguiente > "$S.cola-sig.log" 2>&1 || true
QB="$QB" QC="$QC" QD="$QD" QF="$QF" python3 - <<'PY' && ok "campo Siguiente: 🟢 orden libre y 🟡 en cola tras #C con su motivo" || { cat "$S.cola-sig.log"; mal "campo Siguiente con el distintivo"; }
import json, os
s = json.load(open(os.environ["FAKE_GH_STATE"]))
p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
sig = lambda n: next(it["fields"].get("Siguiente") or "" for it in p["items"].values() if it.get("issue") == f"oscar/demo-app#{n}")
assert sig(os.environ["QD"]).startswith("🟢 orden libre"), sig(os.environ["QD"])
assert sig(os.environ["QF"]).startswith(f"🟡 en cola tras #{os.environ['QC']}") and "otro.py" in sig(os.environ["QF"]), sig(os.environ["QF"])
PY
grep -q "En cola de To Do" "$S.cola-sig.log" && grep -q "#$QB: 🟡 en cola tras" "$S.cola-sig.log" \
  && ok "tablero siguiente lista las tarjetas en cola" || { cat "$S.cola-sig.log"; mal "tablero siguiente sin la cola"; }
python3 equipo.py demo una-vez > "$S.cola3.log" 2>&1 || true
QB="$QB" QD="$QD" QF="$QF" python3 - "$(resumen_de "$S.cola3.log")" <<'PY' && ok "orden:libre arranca aunque comparta archivos" || { tail -30 "$S.cola3.log"; mal "orden:libre"; }
import json, os, sys
r = json.loads(sys.argv[1])
assert int(os.environ["QD"]) in r.get("revision", []), r
assert {int(os.environ["QB"]), int(os.environ["QF"])} <= set(r.get("en_cola_tras_solape", [])), r
PY
# B lleva un commit base antiguo fijado (el main de antes de A) en su issue y en el registro, y una rama local de un
# intento anterior en ese commit: al salir de la cola debe partir igualmente del main actual, no de esa base.
git -C proyectos/demo/repo fetch -q origin
QB_VIEJO=$(git -C proyectos/demo/repo rev-parse origin/main)
git -C proyectos/demo/repo branch -f "agente/local/issue-$QB" "$QB_VIEJO"
QB="$QB" QB_VIEJO="$QB_VIEJO" python3 - <<'PY'
import json, os, sqlite3
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
i = s["issues"][f"oscar/demo-app#{os.environ['QB']}"]
i["body"] = i["body"].replace("### Commit base\n\n_No response_", f"### Commit base\n\n{os.environ['QB_VIEJO']}", 1)
assert os.environ["QB_VIEJO"] in i["body"], i["body"]
json.dump(s, open(st, "w"), indent=1)
con = sqlite3.connect("proyectos/demo/estado/registro.db")
assert con.execute("SELECT name FROM sqlite_master WHERE name='tareas'").fetchone(), "sin tabla de registro"
# B aún no se ha reservado (espera en cola): se simula el registro de un intento anterior interrumpido antes del
# worktree, con el commit base viejo, para que el UPDATE no afecte a cero filas y la precedencia del registro cuente.
con.execute("INSERT OR IGNORE INTO tareas(repo, issue, estado, paso, agente, titulo, rama_base, tiempos) "
            "VALUES ('oscar/demo-app', ?, 'pendiente', 'reservada', 'local', 'Cola b', 'main', '{}')",
            (int(os.environ["QB"]),))
cur = con.execute("UPDATE tareas SET commit_base=? WHERE repo='oscar/demo-app' AND issue=?",
                  (os.environ["QB_VIEJO"], int(os.environ["QB"])))
assert cur.rowcount == 1, cur.rowcount
con.commit()
base, = con.execute("SELECT commit_base FROM tareas WHERE repo='oscar/demo-app' AND issue=?",
                    (int(os.environ["QB"]),)).fetchone()
assert base == os.environ["QB_VIEJO"], base
PY
# Óscar integra la PR de A: main avanza; tablero-pr.yml pasaría la tarjeta a Done.
QA="$QA" python3 - <<'PY' > "$S.cola-pr-a"
import json, os
s = json.load(open(os.environ["FAKE_GH_STATE"]))
print(next(p["number"] for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["head"].endswith(f"/issue-{os.environ['QA']}")))
PY
python3 "$ORIG/pruebas-dobles/fake_gh.py" pr merge "$(cat "$S.cola-pr-a")" --repo oscar/demo-app \
  && ok "PR de A integrada en main (simulada)" || mal "no pude integrar la PR de A"
QA="$QA" python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
next(it for it in p["items"].values() if it.get("issue") == f"oscar/demo-app#{os.environ['QA']}")["fields"]["Estado"] = "Done"
json.dump(s, open(st, "w"), indent=1)
PY
reiniciar_llamadas
# GitHub acepta (202) las cuatro primeras «Update branch» de cada PR pero no las aplica: los ciclos siguientes deben
# reintentarla y la quinta (la última, MAX_INTENTOS_AL_DIA) también se comprueba en la vuelta siguiente
FAKE_GH_UPDATE_IGNORADAS=4 python3 equipo.py demo una-vez > "$S.cola4.log" 2>&1 || true
QA="$QA" QB="$QB" QC="$QC" QD="$QD" QF="$QF" python3 - "$(resumen_de "$S.cola4.log")" <<'PY' \
  && ok "al integrar A, en el mismo ciclo: C actualizada sola, D con Bloqueo y la sugerencia, B arranca y F sigue en cola" \
  || { tail -40 "$S.cola4.log"; mal "al integrar A"; }
import json, os, sys
r = json.loads(sys.argv[1])
qa, qb, qc, qd, qf = (int(os.environ[k]) for k in ("QA", "QB", "QC", "QD", "QF"))
assert qa in r.get("integradas", []), r
assert qc in r.get("prs_actualizacion_pedida", []) and qd in r.get("prs_con_conflictos", []), r
# aceptar la solicitud no es actualizar la rama: solo cuenta cuando una vuelta siguiente ve main dentro
assert qc not in r.get("prs_actualizadas", []), r
assert qb in r.get("revision", []) and qf in r.get("en_cola_tras_solape", []), r
s = json.load(open(os.environ["FAKE_GH_STATE"]))
pr = lambda n: next(p for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["head"].endswith(f"/issue-{n}"))
assert pr(qc).get("actualizaciones") == ["ignorada"] and pr(qc)["state"] == "OPEN", pr(qc)
assert any("update-branch" in c or c == "api -X PUT" for c in s["calls"]), s["calls"]
p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
campos = lambda n: next(it["fields"] for it in p["items"].values() if it.get("issue") == f"oscar/demo-app#{n}")
b = campos(qd).get("Bloqueo") or ""
assert f"PR con conflictos con main tras integrar #{qa}" in b and "tabla.py" in b and f"reanudar {qd} --desde agente" in b, b
assert campos(qd).get("Estado") == "To Do", campos(qd)
assert (campos(qf).get("Siguiente") or "").startswith(f"🟡 en cola tras #{qc}"), campos(qf)
PY
git -C "$REM" merge-base --is-ancestor main "agente/local/issue-$QB" \
  && [ "$(git -C "$REM" show "agente/local/issue-$QB:tabla.py")" = "A" ] \
  && ok "B arranca desde el main nuevo (con la PR de A integrada)" || mal "B no parte del main con A integrada"
QB="$QB" QC="$QC" QB_VIEJO="$QB_VIEJO" MAIN_NUEVO="$(git -C "$REM" rev-parse main)" python3 - <<'PY' \
  && ok "registro: B con el commit base nuevo (no el fijado) y la puesta al día de C pendiente de confirmar" \
  || mal "registro de B o de C tras integrar A"
import json, os, sqlite3
con = sqlite3.connect("proyectos/demo/estado/registro.db")
base, = con.execute("SELECT commit_base FROM tareas WHERE issue=?", (int(os.environ["QB"]),)).fetchone()
assert base != os.environ["QB_VIEJO"] and base == os.environ["MAIN_NUEVO"], (base, os.environ["QB_VIEJO"])
t, = con.execute("SELECT tiempos FROM tareas WHERE issue=?", (int(os.environ["QB"]),)).fetchone()
assert "tras_solape" not in json.loads(t or "{}"), t
# «Update branch» es asíncrono en GitHub: aceptar la solicitud no basta, se comprueba en la vuelta siguiente
t, = con.execute("SELECT tiempos FROM tareas WHERE issue=?", (int(os.environ["QC"]),)).fetchone()
assert (json.loads(t or "{}").get("al_dia_pendiente") or {}).get("solicitado"), t
PY
grep -q "#$QB: ya no comparte archivos con trabajo abierto" "$S.cola4.log" && ok "el log anuncia que B sale de la cola" || mal "el log no anuncia la salida de B"
git -C "$REM" merge-base --is-ancestor main "agente/local/issue-$QC" \
  && mal "la rama de C no debía tener main todavía (GitHub ignoró la primera solicitud)" \
  || ok "la primera «Update branch» de C se aceptó sin aplicarse"
# Vuelta siguiente sin integraciones nuevas y con un `pr list` que omite la PR de C (límite, retraso de GitHub):
# `pr view` la confirma abierta, así que sigue ocupando otro.py y F (que lo comparte) no sale de la cola en esta
# vuelta. La PR de C sigue atrasada y su solicitud se repite. El envoltorio de fake_gh quita la PR de C del listado
# general de abiertas y, como GitHub, añade los archivos a `pr view --json files` (fake_gh no los devuelve ahí).
cat > "$S.gh_omite.py" <<'PY'
import json, subprocess, sys
fake, omitir, registro, args = json.loads(sys.argv[1]), int(sys.argv[2]), sys.argv[3], sys.argv[4:]
opt = lambda n: args[args.index(n) + 1] if n in args and args.index(n) + 1 < len(args) else None
r = subprocess.run(fake + args, capture_output=True, text=True)
out = r.stdout
try:
    if r.returncode == 0 and args[:2] == ["pr", "list"] and opt("--head") is None \
            and (opt("--state") or "open").lower() == "open":
        prs = json.loads(out or "[]")
        quedan = [p for p in prs if p.get("number") != omitir]
        if len(quedan) != len(prs):
            with open(registro, "a", encoding="utf-8") as fh:
                fh.write(f"omitida #{omitir}\n")
        out = json.dumps(quedan) + "\n"
    elif r.returncode == 0 and args[:2] == ["pr", "view"] and opt("--repo") \
            and "files" in (opt("--json") or "").split(","):
        p = json.loads(out)
        todas = json.loads(subprocess.run(fake + ["pr", "list", "--repo", opt("--repo"), "--state", "all", "--json",
                                                  "number,files"], capture_output=True, text=True, check=True).stdout)
        p["files"] = next((x.get("files") or [] for x in todas if x.get("number") == p.get("number")), [])
        out = json.dumps(p) + "\n"
except ValueError:
    pass  # salida que no es JSON: tal cual
sys.stdout.write(out)
sys.stderr.write(r.stderr)
sys.exit(r.returncode)
PY
gh_demo() {  # gh_demo omitir <script> <registro> | gh_demo restaurar: gh_bin propio de demo solo durante una vuelta
  QC="$QC" python3 - "$@" "$S.demo-gh-antes.json" <<'PY'
import json, os, sys
import equipo as E
ruta = E.PROYECTOS / "demo" / "config.json"
c = json.loads(ruta.read_text(encoding="utf-8"))
if sys.argv[1] == "omitir":
    script, registro, antes = sys.argv[2:5]
    s = json.load(open(os.environ["FAKE_GH_STATE"]))
    pr = next(p["number"] for p in s["prs"]
              if p["repo"] == "oscar/demo-app" and p["head"].endswith(f"/issue-{os.environ['QC']}"))
    json.dump({"tenia": "gh_bin" in c, "valor": c.get("gh_bin")}, open(antes, "w"))
    c["gh_bin"] = ["python3", script, json.dumps(E.cfg_proyecto("demo")["gh_bin"]), str(pr), registro]
else:
    antes = json.load(open(sys.argv[2]))
    if antes["tenia"]:
        c["gh_bin"] = antes["valor"]
    else:
        c.pop("gh_bin", None)
ruta.write_text(json.dumps(c, indent=2, ensure_ascii=False), encoding="utf-8")
PY
}
reiniciar_llamadas
: > "$S.gh-omite.log"
gh_demo omitir "$S.gh_omite.py" "$S.gh-omite.log" || mal "no pude preparar el gh que omite la PR de C"
FAKE_GH_UPDATE_IGNORADAS=4 python3 equipo.py demo una-vez > "$S.cola5.log" 2>&1 || true
gh_demo restaurar || mal "no pude restaurar el gh_bin de demo"
QC="$QC" QF="$QF" python3 - "$(resumen_de "$S.cola5.log")" "$S.gh-omite.log" <<'PY' \
  && ok "PR de C omitida por «pr list» y confirmada abierta por «pr view»: F sigue en cola y C se reintenta" \
  || { tail -30 "$S.cola5.log"; mal "PR omitida en el listado: la tarjeta solapada debía seguir en cola"; }
import json, os, sys
r = json.loads(sys.argv[1]); qc, qf = int(os.environ["QC"]), int(os.environ["QF"])
assert open(sys.argv[2], encoding="utf-8").read().strip(), "el doble no llegó a omitir la PR de C en «pr list»"
assert qf in r.get("en_cola_tras_solape", []) and qf not in r.get("revision", []), r
assert qc in r.get("prs_actualizacion_pedida", []) and qc not in r.get("prs_actualizadas", []), r
s = json.load(open(os.environ["FAKE_GH_STATE"]))
p = next(p for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["head"].endswith(f"/issue-{qc}"))
assert p["state"] == "OPEN" and p.get("actualizaciones") == ["ignorada"] * 2, p
assert f"pr view {p['number']}" in s["calls"], s["calls"]
PY
# Tercera y cuarta solicitudes: aceptadas y sin aplicar; el reintento sigue pendiente
for v in 3 4; do
  FAKE_GH_UPDATE_IGNORADAS=4 python3 equipo.py demo una-vez > "$S.cola5-$v.log" 2>&1 || true
done
QC="$QC" python3 - <<'PY' && ok "cuatro «Update branch» de C aceptadas sin aplicar: el reintento sigue pendiente" \
  || { tail -30 "$S.cola5-4.log"; mal "reintentos de «Update branch» no aplicadas"; }
import json, os, sqlite3
qc = int(os.environ["QC"])
s = json.load(open(os.environ["FAKE_GH_STATE"]))
p = next(p for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["head"].endswith(f"/issue-{qc}"))
assert p.get("actualizaciones") == ["ignorada"] * 4, p
con = sqlite3.connect("proyectos/demo/estado/registro.db")
t, = con.execute("SELECT tiempos FROM tareas WHERE issue=?", (qc,)).fetchone()
pend = json.loads(t or "{}").get("al_dia_pendiente") or {}
assert pend.get("solicitado") and pend.get("intentos") == 4, t
PY
git -C "$REM" merge-base --is-ancestor main "agente/local/issue-$QC" \
  && mal "la rama de C no debía tener main todavía (GitHub ignoró cuatro solicitudes)" \
  || ok "tras cuatro solicitudes ignoradas, la rama de C sigue sin el main nuevo"
# Quinta y última solicitud (MAX_INTENTOS_AL_DIA): GitHub la aplica, pero la aceptación no basta para olvidarla;
# el reintento debe seguir en el registro hasta que la vuelta siguiente vea main dentro de la rama.
reiniciar_llamadas
FAKE_GH_UPDATE_IGNORADAS=4 python3 equipo.py demo una-vez > "$S.cola5-5.log" 2>&1 || true
QC="$QC" python3 - "$(resumen_de "$S.cola5-5.log")" <<'PY' \
  && ok "la quinta «Update branch» de C se pide y su puesta al día sigue pendiente de comprobar" \
  || { tail -30 "$S.cola5-5.log"; mal "la quinta «Update branch» borró el reintento antes de comprobar la rama"; }
import json, os, sqlite3, sys
r = json.loads(sys.argv[1]); qc = int(os.environ["QC"])
assert qc in r.get("prs_actualizacion_pedida", []), r
assert qc not in r.get("prs_actualizadas", []) and qc not in r.get("prs_sin_actualizar", []), r
s = json.load(open(os.environ["FAKE_GH_STATE"]))
p = next(p for p in s["prs"] if p["repo"] == "oscar/demo-app" and p["head"].endswith(f"/issue-{qc}"))
assert len(p.get("actualizaciones", [])) == 5 and p["actualizaciones"][4] != "ignorada", p
assert any("update-branch" in c or c == "api -X PUT" for c in s["calls"]), s["calls"]
con = sqlite3.connect("proyectos/demo/estado/registro.db")
t, = con.execute("SELECT tiempos FROM tareas WHERE issue=?", (qc,)).fetchone()
pend = json.loads(t or "{}").get("al_dia_pendiente") or {}
assert pend.get("solicitado") and pend.get("intentos") == 5, t
PY
git -C "$REM" merge-base --is-ancestor main "agente/local/issue-$QC" \
  && ok "tras la quinta solicitud, la rama de C contiene el main nuevo" || mal "la rama de C sigue sin el main nuevo"
python3 equipo.py demo una-vez > "$S.cola6.log" 2>&1 || true
QC="$QC" python3 - "$(resumen_de "$S.cola6.log")" <<'PY' && ok "la vuelta que ve main dentro de la rama de C da la puesta al día por buena" \
  || { tail -30 "$S.cola6.log"; mal "la puesta al día de C sigue pendiente aunque ya está aplicada"; }
import json, os, sqlite3, sys
r = json.loads(sys.argv[1])
assert int(os.environ["QC"]) in r.get("prs_actualizadas", []), r  # ahora sí: la rama contiene main
con = sqlite3.connect("proyectos/demo/estado/registro.db")
t, = con.execute("SELECT tiempos FROM tareas WHERE issue=?", (int(os.environ["QC"]),)).fetchone()
assert "al_dia_pendiente" not in json.loads(t or "{}"), t
PY

echo "== 5. Panel local"
PUERTO=8791
python3 equipo.py panel --puerto $PUERTO --no-abrir > "$S.panel.log" 2>&1 &
PANEL=$!
LISTO=no
for _ in $(seq 1 60); do   # hasta 30 s: el runner de GitHub puede tardar en arrancar el panel
  if curl -sf "http://127.0.0.1:$PUERTO/" | grep -F "<title>$NOMBRE_EQUIPO_HTML · Panel</title>" > /dev/null; then LISTO=si; break; fi
  sleep 0.5
done
[ "$LISTO" = si ] && ok "panel responde" || { mal "panel no responde"; tail -20 "$S.panel.log"; }
curl -sf "http://127.0.0.1:$PUERTO/api/estado" | python3 -c "
import json,os,sys; d=json.load(sys.stdin); n=[p['nombre'] for p in d['proyectos']]
assert {'ensayo','demo'} <= set(n), n
assert d['nombre_equipo'] == os.environ['NOMBRE_EQUIPO'], d['nombre_equipo']
assert all(p['error'] is None for p in d['proyectos']), [p['error'] for p in d['proyectos']]" && ok "estado de todos los proyectos" || mal "api/estado"
curl -sf "http://127.0.0.1:$PUERTO/api/estado" | python3 -c "
import json,sys
p = next(p for p in json.load(sys.stdin)['proyectos'] if p['nombre'] == 'demo')
avisos = {a['url']: a for a in p['atencion'] if a['tipo'] == 'bloqueo'}
bloqueadas = [t for grupo in p['tarjetas'].values() for t in grupo if t['bloqueo']]
assert bloqueadas, p['tarjetas']
for t in bloqueadas:
    a = avisos[t['url']]
    for campo in ('que_ha_pasado', 'intento', 'perdido', 'si_no_haces_nada', 'tecnico',
                  'recomendada', 'motivo_recomendacion'):
        assert isinstance(t[campo], str) and t[campo].strip() and t[campo] == a[campo], t
    assert t['recomendada'] in ('reanudar', 'reintentar') and t[t['recomendada']], t
    assert t['reanudar'] and t['opciones'] == a['opciones'], t
    assert sum(o['recomendada'] for o in t['opciones']) == 1, t
    for opcion in t['opciones']:
        assert all(isinstance(opcion[c], str) and opcion[c].strip() for c in ('hace', 'cuesta', 'riesgo')), opcion
" && ok "panel: aviso sencillo y opciones en las tarjetas bloqueadas" || mal "panel: aviso sencillo de bloqueo"
curl -sf "http://127.0.0.1:$PUERTO/api/estado" | python3 -c "
import json,sys; d={p['nombre']: p for p in json.load(sys.stdin)['proyectos']}
s=d['demo']['siguiente']
assert s['resumen'].startswith('Siguiente paso: integrar la PR #') and s['acciones'][0]['tipo'] == 'integrar', s
ts=[t for g in d['demo']['tarjetas'].values() for t in g]
assert any(t['siguiente'].startswith('▶ 1 · integrar') for t in ts), ts
assert all(t['siguiente'] for t in d['demo']['tarjetas'].get('Testing / Review', [])), ts" \
  && grep -q 'id="siguiente"' panel.html && grep -q "¿Qué hago ahora?" panel.html && grep -q "t.siguiente" panel.html \
  && ok "panel: banner «¿Qué hago ahora?» y siguiente paso por tarjeta" || mal "panel: banner del siguiente paso"
curl -sf "http://127.0.0.1:$PUERTO/api/estado" | QC="$QC" QF="$QF" NR="$NR" NS="$NS" ND="$ND" python3 -c "
import json,os,sys; d={p['nombre']: p for p in json.load(sys.stdin)['proyectos']}
qc, qf = int(os.environ['QC']), int(os.environ['QF'])
todo = d['demo']['tarjetas'].get('To Do', [])
f = next(t for t in todo if t['numero'] == qf)
assert f['distintivo']['tipo'] == 'en_cola' and f['distintivo']['texto'] == f'🟡 en cola tras #{qc}', f
assert 'otro.py' in f['distintivo']['motivo'] and f['siguiente'].startswith(f'🟡 en cola tras #{qc}'), f
for n in (int(os.environ['NR']), int(os.environ['NS'])):
    t = next(t for t in todo if t['numero'] == n)
    assert t['motivo'] == 'dependencia' and t['distintivo']['tras'] == int(os.environ['ND']), t
    assert t['distintivo']['motivo'] == t['siguiente'] and 'reanudar' not in t['siguiente'], t
assert all(not t.get('distintivo') for g, ts in d['demo']['tarjetas'].items() if g != 'To Do' for t in ts)
assert any(e['numero'] == qf for e in d['demo']['siguiente']['en_cola']), d['demo']['siguiente']" \
  && grep -q "htmlDistintivo(t)" panel.html && grep -q "En cola de To Do" panel.html \
  && ok "panel: distintivo 🟢/🟡 con el motivo en las tarjetas de To Do y la cola en el banner" || mal "panel: distintivo de la cola"
curl -sf "http://127.0.0.1:$PUERTO/api/estado" | python3 -c "
import json,sys; d={p['nombre']: p for p in json.load(sys.stdin)['proyectos']}
aviso = lambda p: [a for a in d[p]['atencion'] if a['tipo'] == 'instalacion' and 'Column by' in a['texto']]
assert not aviso('ensayo'), aviso('ensayo')
assert aviso('demo') and 'Column by → Estado → Save' in aviso('demo')[0]['texto'], d['demo']['atencion']" \
  && ok "panel: aviso de agrupación solo en el proyecto agrupado por Status" || mal "panel: aviso de agrupación"
CODIGO=$(curl -s -o /dev/null -w '%{http_code}' -X POST "http://127.0.0.1:$PUERTO/api/proyecto/demo/arrancar")
[ "$CODIGO" = "403" ] && ok "acciones sin token rechazadas" || mal "acción sin token devolvió $CODIGO"
API="http://127.0.0.1:$PUERTO/api/proyecto"
CODIGO=$(curl -s -o /dev/null -w '%{http_code}' -X POST -H "Content-Type: application/json" \
  -d '{"titulo":"Sin token"}' "$API/demo/tarea")
[ "$CODIGO" = "403" ] && ok "crear tarea sin token rechazada" || mal "crear tarea sin token devolvió $CODIGO"
TOKEN=$(curl -sf "http://127.0.0.1:$PUERTO/" | sed -n 's/.*const TOKEN = "\([^"]*\)".*/\1/p')
[ -n "$TOKEN" ] && ok "token del panel" || mal "no encontré el token en la página del panel"
cp proyectos/demo/config.json "$S.demo-config-panel.bak"
PUERTO=$PUERTO TOKEN=$TOKEN EQUIPO_IA_PROYECTO=demo python3 - <<'PY' && ok "panel: ajustes del escalado (casilla y selector) guardados solo en esas claves y aplicados en el ciclo siguiente" || mal "panel: ajustes del escalado"
import json, os, urllib.error, urllib.request
import coordinador as C
base = f"http://127.0.0.1:{os.environ['PUERTO']}"
def estado():
    return {p["nombre"]: p for p in json.load(urllib.request.urlopen(base + "/api/estado"))["proyectos"]}
def guardar(cuerpo):
    req = urllib.request.Request(base + "/api/proyecto/demo/escalado", data=json.dumps(cuerpo).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Token": os.environ["TOKEN"]})
    try:
        r = urllib.request.urlopen(req); return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)
e = estado()["demo"]["escalado"]
assert e["activo"] is True and e["fallos"] == 2 and e["senior"] == "claude" and 1 in e["opciones"] and 3 in e["opciones"], e
antes = json.load(open("proyectos/demo/config.json"))
cfg = C.cargar_config()  # lo que tiene en memoria un `vigilar` ya arrancado
assert cfg["escalar_fallos"] is True and cfg["fallos_para_escalar"] == 2, cfg
for malo in ({"activo": True, "fallos": 9}, {"activo": "si", "fallos": 2}, {"activo": True, "fallos": "2"}):
    codigo, r = guardar(malo)
    assert codigo == 400 and not r["ok"], (malo, codigo, r)
assert json.load(open("proyectos/demo/config.json")) == antes, "un valor no válido cambió el config.json"
codigo, r = guardar({"activo": False, "fallos": 3})
assert codigo == 200 and r["ok"], r
despues = json.load(open("proyectos/demo/config.json"))
assert despues["escalar_fallos"] is False and despues["fallos_para_escalar"] == 3, despues
quitar = lambda c: {k: v for k, v in c.items() if k not in ("escalar_fallos", "fallos_para_escalar")}
assert quitar(despues) == quitar(antes), "el panel cambió otras claves del config.json"
e = estado()["demo"]["escalado"]
assert e["activo"] is False and e["fallos"] == 3, e
C.recargar_escalado(cfg)  # lo que hace `vigilar` al empezar cada ciclo
assert cfg["escalar_fallos"] is False and cfg["fallos_para_escalar"] == 3, cfg
PY
PUERTO=$PUERTO TOKEN=$TOKEN python3 - <<'PY' && ok "panel: color y escalado guardados seguidos (y a la vez) sin perder ninguno y sin dejar .tmp" || mal "panel: guardados seguidos de color y escalado"
import glob, json, os, threading, urllib.request
import equipo as E
base = f"http://127.0.0.1:{os.environ['PUERTO']}"
def post(accion, cuerpo):
    req = urllib.request.Request(f"{base}/api/proyecto/demo/{accion}", data=json.dumps(cuerpo).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Token": os.environ["TOKEN"]})
    return json.load(urllib.request.urlopen(req))
otro = next(c for c in E.PALETA if c != E.color_proyecto("demo"))
assert post("color", {"color": otro})["ok"] and post("escalado", {"activo": True, "fallos": 4})["ok"]
c = json.load(open("proyectos/demo/config.json"))
assert c["color"] == otro and c["escalar_fallos"] is True and c["fallos_para_escalar"] == 4, c
for ronda in range(5):  # a la vez: el panel atiende cada petición en su hilo
    # Cada ronda cambia los tres valores respecto a lo que ya hay en config.json:
    # así una petición fallida no puede pasar por buena dejando el valor anterior.
    color = next(x for x in E.PALETA[ronda:] + E.PALETA[:ronda] if x != c["color"])
    fallos = next(n for n in (ronda % 5 + 1, (ronda + 1) % 5 + 1) if n != c["fallos_para_escalar"])
    activo = not c["escalar_fallos"]
    resultados, errores = {}, {}
    def lanzar(accion, cuerpo):
        try:
            resultados[accion] = post(accion, cuerpo)
        except Exception as e:  # una excepción en el hilo no debe perderse
            errores[accion] = repr(e)
    hilos = [threading.Thread(target=lanzar, args=("color", {"color": color})),
             threading.Thread(target=lanzar, args=("escalado", {"activo": activo, "fallos": fallos}))]
    [h.start() for h in hilos]; [h.join() for h in hilos]
    assert not errores, (ronda, errores)
    assert set(resultados) == {"color", "escalado"}, (ronda, resultados)
    assert all(r.get("ok") is True for r in resultados.values()), (ronda, resultados)
    c = json.load(open("proyectos/demo/config.json"))
    assert c["color"] == color and c["fallos_para_escalar"] == fallos and c["escalar_fallos"] is activo, (ronda, c)
assert not glob.glob("proyectos/demo/*.tmp") and not glob.glob("proyectos/demo/.*.tmp"), os.listdir("proyectos/demo")
PY
cp "$S.demo-config-panel.bak" proyectos/demo/config.json
python3 - <<'PY' && ok "escalar_fallos escrito como texto: \"false\" lo apaga; un valor raro lo deja activado con aviso" || mal "escalar_fallos como texto"
import contextlib, io, json
import coordinador as C
import panel as P
for valor, esperado in (("false", False), ("False", False), ("no", False), (0, False), ("true", True)):
    assert C.normalizar_bool(valor, True, "escalar_fallos") is esperado, (valor, esperado)
    assert P.escalado_proyecto({"escalar_fallos": valor})["activo"] is esperado, valor
salida = io.StringIO()
with contextlib.redirect_stdout(salida):
    assert C.normalizar_bool(C.AUSENTE, True, "escalar_fallos") is True  # sin la clave: activado y sin aviso
    assert P.escalado_proyecto({})["activo"] is True
assert "valor no válido" not in salida.getvalue(), salida.getvalue()
salida = io.StringIO()
with contextlib.redirect_stdout(salida):
    assert C.normalizar_bool("quizás", True, "escalar_fallos") is True
    assert C.normalizar_bool("quizás", True, "escalar_fallos") is True  # el aviso sale una vez, no en cada ciclo
assert salida.getvalue().count("escalar_fallos: valor no válido") == 1, salida.getvalue()
salida = io.StringIO()
with contextlib.redirect_stdout(salida):  # `null` explícito no es lo mismo que no poner la clave: avisa
    assert C.normalizar_bool(None, True, "escalar_fallos") is True
    assert P.escalado_proyecto({"escalar_fallos": None})["activo"] is True
assert salida.getvalue().count("escalar_fallos: valor no válido null") == 1, salida.getvalue()
PY
EQUIPO_IA_PROYECTO=demo python3 - <<'PY' && ok "escalar_fallos como texto en el config.json: cargar_config y la recarga de vigilar lo aplican (\"false\" apaga; valor raro → activado con aviso)" || mal "escalar_fallos como texto en el config.json"
import contextlib, io, json
import coordinador as C
ruta = "proyectos/demo/config.json"
def escribir(valor):
    c = json.load(open(ruta)); c["escalar_fallos"] = valor; json.dump(c, open(ruta, "w"), indent=2)
escribir(True)
cfg = C.cargar_config()  # un `vigilar` ya arrancado con el escalado activo
assert cfg["escalar_fallos"] is True, cfg["escalar_fallos"]
escribir("false")  # escrito a mano como texto
assert C.cargar_config()["escalar_fallos"] is False
salida = io.StringIO()
with contextlib.redirect_stdout(salida):
    C.recargar_escalado(cfg)  # lo que hace `vigilar` al empezar cada ciclo
assert cfg["escalar_fallos"] is False, cfg["escalar_fallos"]
assert "Escalado: escalar_fallos = false" in salida.getvalue(), salida.getvalue()
escribir("tal vez")  # valor raro: sigue activado, con aviso en el log
salida = io.StringIO()
with contextlib.redirect_stdout(salida):
    C.recargar_escalado(cfg)
    C.recargar_escalado(cfg)
assert cfg["escalar_fallos"] is True, cfg["escalar_fallos"]
assert salida.getvalue().count("escalar_fallos: valor no válido \"tal vez\"") == 1, salida.getvalue()
escribir(None)  # `null` explícito en el config.json: activado, pero con aviso (no se trata como clave ausente)
C._avisos_bool.clear()
salida = io.StringIO()
with contextlib.redirect_stdout(salida):
    assert C.cargar_config()["escalar_fallos"] is True
assert "escalar_fallos: valor no válido null" in salida.getvalue(), salida.getvalue()
PY
cp "$S.demo-config-panel.bak" proyectos/demo/config.json
grep -q "htmlEscalado(p)" panel.html && grep -q "/escalado" panel.html && grep -q 'id="esc-a-' panel.html \
  && grep -q 'id="esc-n-' panel.html && ok "panel.html pinta la casilla y el selector del escalado" || mal "panel.html: escalado"

echo "== 5f. Gestión automática (#240): Planning → To Do en orden, de una en una según hay hueco, y «Parar ya»"
auto_post() {  # auto_post <json>: POST /api/proyecto/demo/autonomo
  curl -sf -X POST -H "Content-Type: application/json" -H "X-Token: $TOKEN" -d "$1" "$API/demo/autonomo"
}
auto_pasada() {  # un ciclo normal (procesar_cola) cortado justo tras la gestión automática → números movidos
  { EQUIPO_IA_PROYECTO=demo python3 - <<'PY'
import sys
sys.argv = ["coordinador.py"]
import coordinador as C
class Corte(BaseException):  # no lo captura el `except Exception` del ciclo: no se lanza ningún agente
    pass
original = C.gestion_automatica
def espia(*a, **k):
    print("MOVIDAS:" + " ".join(map(str, original(*a, **k))))
    raise Corte
C.gestion_automatica = espia
try:
    C.procesar_cola(C.cargar_config())
    print("el ciclo no llamó a la gestión automática")
except Corte:
    pass
PY
  } > "$S.auto-pasada.log" 2>&1 || true
  grep -q '^MOVIDAS:' "$S.auto-pasada.log" || { echo "SIN-PASADA"; cat "$S.auto-pasada.log" >&2; }
  sed -n 's/^MOVIDAS://p' "$S.auto-pasada.log"
}
auto_estado() {  # auto_estado <json {numero: estado}>: cambia la columna (y «Done» cierra la issue) en el tablero simulado
  if CAMBIOS="$1" python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
p = next(p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"])
for n, estado in json.loads(os.environ["CAMBIOS"]).items():
    it = next(it for it in p["items"].values() if it.get("issue") == f"oscar/demo-app#{n}")
    it["fields"]["Estado"] = estado
    if estado == "Done":
        s["issues"][f"oscar/demo-app#{n}"]["state"] = "CLOSED"
json.dump(s, open(st, "w"), indent=1)
PY
  then :; else mal "gestión automática: no pude cambiar las columnas $1"; fi
}
auto_nueva() {  # auto_nueva <letra> <prioridad> [--dep N] → número de la issue (queda en Backlog)
  local l=$1 pri=$2; shift 2
  python3 equipo.py demo tablero nueva "Automática $l" --agente local --objetivo "Crea docs/auto-$l.md." \
    --archivo "docs/auto-$l.md" --criterio "existe docs/auto-$l.md" --prueba ci --prioridad "$pri" "$@" | num_de
}
AA=$(auto_nueva a P2 || true); AB=$(auto_nueva b P0 --dep "$AA" || true); AC=$(auto_nueva c P3 || true)
# Las demás tarjetas abiertas en Planning, To Do o Doing se apartan a Backlog para tener el hueco medido; vuelven al final.
APARTADAS=$(AUTO="$AA $AB $AC" python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
p = next(p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"])
nuestras = {f"oscar/demo-app#{n}" for n in os.environ["AUTO"].split()}
apartadas = {}
for it in p["items"].values():
    i = s["issues"].get(it.get("issue", ""))
    if it.get("issue") in nuestras:
        it["fields"]["Estado"] = "Planning"
    elif i and i["state"] != "CLOSED" and it["fields"].get("Estado") in ("Planning", "To Do", "Doing"):
        apartadas[i["number"]] = it["fields"]["Estado"]
        it["fields"]["Estado"] = "Backlog"
json.dump(s, open(st, "w"), indent=1)
print(json.dumps(apartadas))
PY
) || APARTADAS="{}"
[ -n "$AA" ] && [ -n "$AB" ] && [ -n "$AC" ] && ok "gestión automática: 3 tarjetas en Planning (#$AB P0 depende de #$AA P2; #$AC P3)" \
  || mal "gestión automática: no se crearon las tarjetas"
[ -z "$(auto_pasada)" ] && ok "gestión automática apagada: no mueve nada de Planning" || mal "gestión automática apagada movió tarjetas"
auto_post '{"activo": true, "max_a_la_vez": 1}' | grep -q '"activo": true' \
  && ok "panel: interruptor «Gestión automática» encendido (1 a la vez)" || mal "panel: no se pudo encender la gestión automática"
P1=$(auto_pasada); P2=$(auto_pasada)
[ "$P1" = "$AA" ] && [ -z "$P2" ] && ok "gestión automática: pasa #$AA (#$AB espera su dependencia) y, sin hueco, nada más" \
  || mal "gestión automática: primera tarjeta ($P1 / $P2; se esperaba $AA y nada)"
auto_estado "{\"$AA\": \"Done\"}"
P3=$(auto_pasada)
[ "$P3" = "$AB" ] && ok "gestión automática: con #$AA en Done y hueco, pasa #$AB (P0) antes que #$AC (P3)" \
  || mal "gestión automática: segunda tarjeta ($P3; se esperaba $AB)"
auto_post '{"parar": true}' | grep -q '"activo": false' && ok "panel: «Parar ya» apaga la gestión automática" \
  || mal "panel: «Parar ya» no la apagó"
auto_estado "{\"$AB\": \"Done\"}"
P4=$(auto_pasada)
[ -z "$P4" ] && AC="$AC" python3 - <<'PY' && ok "«Parar ya»: con hueco libre, #$AC sigue en Planning" || mal "«Parar ya» no la detuvo ($P4)"
import json, os
s = json.load(open(os.environ["FAKE_GH_STATE"]))
p = next(p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"])
f = next(it["fields"] for it in p["items"].values() if it.get("issue") == f"oscar/demo-app#{os.environ['AC']}")
assert f["Estado"] == "Planning", f
assert json.load(open("proyectos/demo/config.json"))["autonomo"] == {"activo": False, "max_a_la_vez": 1}
PY
auto_post '{"activo": true, "max_a_la_vez": 1}' >/dev/null || mal "panel: no se pudo volver a encender la gestión automática"
P5=$(auto_pasada)
[ "$P5" = "$AC" ] && [ "$P1 $P3 $P5" = "$AA $AB $AC" ] \
  && ok "gestión automática: al volver a encenderla pasa #$AC; orden del ciclo normal: #$AA, #$AB, #$AC" \
  || mal "gestión automática: tercera tarjeta ($P5; orden $P1 $P3 $P5, se esperaba $AA $AB $AC)"
auto_estado "$(APARTADAS="$APARTADAS" AC="$AC" python3 -c \
  "import json,os; d=json.loads(os.environ['APARTADAS'] or '{}'); d[os.environ['AC']]='Backlog'; print(json.dumps(d))")"
cp "$S.demo-config-panel.bak" proyectos/demo/config.json

echo "== 5g. Gestión automática (#244): Testing / Review se integra sola, workflows a mano, tope diario y panel"
int_pasada() {  # un ciclo normal cortado tras la integración automática (sin tocar Planning) → números integrados
  { EQUIPO_IA_PROYECTO=demo python3 - <<'PY'
import os
import sys
from unittest.mock import patch
sys.argv = ["coordinador.py"]
import coordinador as C
class Corte(BaseException):
    pass
original = C.integracion_automatica
def espia(cfg, cola, resumen):
    if os.environ.get("FALLAR_DONE") == "1":
        with patch.object(cola.t, "mover", side_effect=C.T.ErrorTablero("fallo simulado al mover a Done")):
            integradas = original(cfg, cola, resumen)
    else:
        integradas = original(cfg, cola, resumen)
    print("INTEGRADAS:" + " ".join(map(str, integradas)))
    raise Corte
C.gestion_automatica = lambda *a, **k: []
C.integracion_automatica = espia
try:
    C.procesar_cola(C.cargar_config())
    print("el ciclo no llamó a la integración automática")
except Corte:
    pass
PY
  } > "$S.int-pasada.log" 2>&1 || true
  grep -q '^INTEGRADAS:' "$S.int-pasada.log" || { echo "SIN-PASADA"; cat "$S.int-pasada.log" >&2; }
  sed -n 's/^INTEGRADAS://p' "$S.int-pasada.log"
}
int_review() {  # int_review <letra> <prioridad> <archivo>: tarjeta en Review con su PR (rama propia) → número
  local n
  n=$(python3 equipo.py demo tablero nueva "Integración $1" --agente local --objetivo "Crea $3." --archivo "$3" \
    --criterio "existe $3" --prueba ci --prioridad "$2" | num_de) || return 1
  N="$n" ARCHIVO="$3" python3 - <<'PY' || return 1
import json, os, subprocess, tempfile
import equipo as E
n, archivo = os.environ["N"], os.environ["ARCHIVO"]
rama = f"agente/local/issue-{n}"
with tempfile.TemporaryDirectory() as d:
    g = lambda *a: subprocess.run(["git", "-C", d, *a], check=True, capture_output=True)
    subprocess.run(["git", "clone", "-q", os.environ["FAKE_GH_REMOTOS"] + "/demo-app.git", d], check=True)
    g("checkout", "-q", "-b", rama)
    os.makedirs(os.path.dirname(os.path.join(d, archivo)), exist_ok=True)
    open(os.path.join(d, archivo), "w").write(f"# Integración {n}\n")
    g("add", archivo); g("commit", "-q", "-m", f"Issue #{n}"); g("push", "-q", "origin", rama)
E.gh("pr", "create", "--repo", "oscar/demo-app", "--head", rama, "--base", "main", "--title", f"#{n}",
     "--body", f"Closes #{n}")
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
p = next(p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"])
next(it for it in p["items"].values() if it.get("issue") == f"oscar/demo-app#{n}")["fields"]["Estado"] = "Testing / Review"
json.dump(s, open(st, "w"), indent=1)
PY
  echo "$n"
}
int_campos() {  # int_campos <n> → «Estado PR» de la tarjeta y su PR
  N="$1" python3 -c "
import json, os
s = json.load(open(os.environ['FAKE_GH_STATE'])); n = os.environ['N']
p = next(p for p in s['projects'].values() if p['title'] == os.environ['TITULO_TABLERO_DEMO'])
it = next(it for it in p['items'].values() if it.get('issue') == f'oscar/demo-app#{n}')
pr = next(x for x in s['prs'] if x['repo'] == 'oscar/demo-app' and x['head'].endswith(f'/issue-{n}'))
print(it['fields'].get('Estado'), pr['state'])"
}
# Las demás tarjetas abiertas en Review se apartan a Backlog (no deben integrarse ni contar); vuelven al final.
INT_APARTADAS=$(python3 - <<'PY'
import json, os
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
p = next(p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"])
apartadas = {}
for it in p["items"].values():
    i = s["issues"].get(it.get("issue", ""))
    if i and i["state"] != "CLOSED" and it["fields"].get("Estado") == "Testing / Review":
        apartadas[i["number"]] = "Testing / Review"
        it["fields"]["Estado"] = "Backlog"
s["ci"]["oscar/demo-app"] = "success"
json.dump(s, open(st, "w"), indent=1)
print(json.dumps(apartadas))
PY
) || INT_APARTADAS="{}"
config_demo autonomo '{"activo": true, "max_a_la_vez": 1, "max_integraciones_dia": 2}'
rm -f estado/actualizar-ahora proyectos/demo/estado/integraciones.json
IA=$(int_review a P0 docs/int-a.md || true); IW=$(int_review w P1 .github/workflows/int-w.yml || true)
[ -n "$IA" ] && [ -n "$IW" ] && ok "integración automática: #$IA (docs) y #$IW (workflow) en Review con su PR" \
  || mal "integración automática: no se prepararon las tarjetas"
I1=$(int_pasada)
[ "$I1" = "$IA" ] && [ "$(int_campos "$IA")" = "Done MERGED" ] && [ -f estado/actualizar-ahora ] \
  && ok "integración automática: la PR de #$IA se integra sola, la tarjeta llega a Done y se pide la actualización" \
  || { cat "$S.int-pasada.log"; mal "integración automática de #$IA ($I1; $(int_campos "$IA"))"; }
rm -f estado/actualizar-ahora
I2=$(int_pasada)
[ -z "$I2" ] && [ "$(int_campos "$IW")" = "Testing / Review OPEN" ] && IW="$IW" python3 - <<'PY' \
  && ok "integración automática: #$IW toca .github/workflows/ y se queda en Review con un solo aviso" \
  || mal "integración automática: workflow ($I2; $(int_campos "$IW"))"
import json, os
s = json.load(open(os.environ["FAKE_GH_STATE"]))
c = [c for c in s["issues"][f"oscar/demo-app#{os.environ['IW']}"]["comments"]
     if c.startswith("**⭐ Gestión automática**") and ".github/workflows/int-w.yml" in c]
assert len(c) == 1, c
PY
IB=$(int_review b P1 docs/int-b.md || true); IC=$(int_review c P2 docs/int-c.md || true)
I3=$(FALLAR_DONE=1 int_pasada)
AVISO_TOPE="tope de 2 integraciones hoy; #$IC espera a mañana"
AVISOS_I3=$(grep -Fc "$AVISO_TOPE" "$S.int-pasada.log" || true)
[ "$I3" = "$IB" ] && [ "$(int_campos "$IB")" = "Testing / Review MERGED" ] \
  && ok "la PR de #$IB se integra aunque falle el movimiento a Done" \
  || { cat "$S.int-pasada.log"; mal "no se reprodujo el fallo al mover #$IB"; }
I4=$(int_pasada)
[ "$(int_campos "$IB")" = "Done MERGED" ] && grep -q "#$IB: issue cerrada; tarjeta movida a Done" "$S.int-pasada.log" \
  && ok "la próxima vuelta reconcilia #$IB y la deja en Done" \
  || { cat "$S.int-pasada.log"; mal "no se reconcilió #$IB"; }
[ "$I3" = "$IB" ] && [ -z "$I4" ] && [ "$(int_campos "$IB")" = "Done MERGED" ] \
  && [ "$(int_campos "$IC")" = "Testing / Review OPEN" ] \
  && [ "$AVISOS_I3" = 1 ] && [ "$(grep -Fc "$AVISO_TOPE" "$S.int-pasada.log" || true)" = 0 ] \
  && ok "integración automática: al llegar al tope avisa una sola vez de que #$IC espera a mañana" \
  || { cat "$S.int-pasada.log"; mal "integración automática: tope diario ($I3 / $I4; #$IC $(int_campos "$IC"); $AVISOS_I3 avisos en la primera pasada)"; }
echo "== 5g bis. Caso #282 (#293): freno de crecimiento → «Aceptar el código tal cual» → no se integra sola"
# IC sale de Review y el cupo de hoy vuelve a 0 (conservando los avisos ya dados): solo queda en juego la nueva
IX=$(int_review x P0 docs/int-x.md || true)
# Flujo real del coordinador: el freno de `_frenar_crecimiento` lanza el Bloqueo, `_bloquear` lo diagnostica y, con la
# gestión automática encendida, no aplica «Aceptar» (A2) sino el desatascador, que responde «demostrado» sin prueba
# (nivel 3). Luego Óscar acepta por la vía de `reanudar --aceptar-revision` + `revisar`, y A4 consulta ese registro.
IC="$IC" IX="$IX" EQUIPO_IA_PROYECTO=demo python3 - <<'PY' > "$S.int-282.log" 2>&1 \
  && ok "caso #282: freno de crecimiento → nivel 2 (no aplica «Aceptar»), «demostrado» sin prueba → nivel 3; Óscar la acepta" \
  || { cat "$S.int-282.log"; mal "caso #282: freno, desatascador y aceptación"; }
import contextlib, json, os, subprocess, sys, tempfile
from pathlib import Path
sys.argv = ["coordinador.py"]
import coordinador as C
import iateam.desatascador as DS
from iateam import autonomo as A
st = os.environ["FAKE_GH_STATE"]; s = json.load(open(st))
tab = next(p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"])
next(it for it in tab["items"].values() if it.get("issue") == f"oscar/demo-app#{os.environ['IC']}")["fields"]["Estado"] = "Backlog"
json.dump(s, open(st, "w"), indent=1)
ruta = C.ESTADO / "integraciones.json"
json.dump({**(json.load(open(ruta)) if ruta.exists() else {}), "n": 0}, open(ruta, "w"))
n, repo = int(os.environ["IX"]), "oscar/demo-app"
pr = next(x for x in s["prs"] if x["repo"] == repo and x["head"].endswith(f"/issue-{n}"))
rama = f"agente/local/issue-{n}"
# Worktree de la tarea con la «corrección» que hace crecer el diff (de 12 líneas revisadas a más de 60)
wt = Path(tempfile.mkdtemp(prefix="wt-282-")) / "wt"
g = lambda *a: subprocess.run(["git", "-C", str(wt), *a], check=True, capture_output=True, text=True).stdout.strip()
subprocess.run(["git", "clone", "-q", "-b", rama, os.environ["FAKE_GH_REMOTOS"] + "/demo-app.git", str(wt)], check=True)
revisado = g("rev-parse", "HEAD")
(wt / "docs/int-x.md").write_text("# Integración\n" + "".join(f"Guarda contra otra carrera {i}.\n" for i in range(60)))
g("add", "docs/int-x.md"); g("commit", "-q", "-m", f"Issue #{n}: corrección"); g("push", "-q", "origin", rama)
ronda = {"n": 1, "autor": "local", "revisor": "claude", "lineas": 12, "tipo": "cambios", "sha": revisado,
         "publicada": True, "hallazgos": [{"gravedad": "bloqueante", "archivo": "docs/int-x.md", "detalle": "Falta X"}]}
proc = C.Procesador(C.cargar_config())
motor = next(m for m, a in proc.cfg["agentes"].items() if a.get("activo", True))
proc.cfg["desatascador"] = {"motores": [motor], "max_sesiones": 2, "timeout_s": 60}
sesiones = []
def desatascador(cfg, agente, wt_, prompt, archivo, *a, **k):  # el caso de la revisión: «demostrado» sin prueba
    sesiones.append(prompt)
    return subprocess.CompletedProcess([agente], 0, "RESULTADO: demostrado\nEXPLICACIÓN: ya está", ""), {}
C.invocar_agente = desatascador
A.prevenir_atasco = lambda *a, **k: None   # la tarjeta de prevención no es de este caso
with contextlib.closing(C.db()) as con:
    assert C.reservar(con, repo, n, "local", "Integración x", False)
    C.actualizar(con, repo, n, worktree=str(wt), rama=rama, pr_url=pr.get("url"), pr_numero=pr["number"],
                 tiempos=json.dumps({"revision": {"rondas": [ronda]}}))
    con.commit()
    rev, meta = proc._tiempos(con, n)["revision"], {}
    try:
        proc._frenar_crecimiento(con, n, wt, "main", rev, meta, "local")
        raise AssertionError("no saltó el freno de crecimiento")
    except C.Bloqueo as b:
        assert "hace crecer el diff" in b.causa, b.causa
        proc._bloquear(con, n, b)
    con.commit()
    ops = C.D.leer_opciones(C.ESTADO, n)
    assert [o["titulo"] for o in ops if o.get("recomendada")] == ["Aceptar el código tal cual"], ops
    assert len(sesiones) == 1 and "=== DESATASCADOR" in sesiones[0] and "PRUEBA:" in sesiones[0], sesiones
    com = json.load(open(st))["issues"][f"{repo}#{n}"]["comments"]
    assert any(A.AVISO_ACEPTAR in c for c in com), com
    n3 = [c for c in com if c.startswith(DS.CABECERA_N3)]
    assert len(n3) == 1 and "no ha dado una `PRUEBA:`" in n3[0], com
    assert not [c for c in com if c.startswith(DS.CABECERA + "\n")], com   # el desatascador no la ha aceptado
    f = C.obtener(con, repo, n)
    t = json.loads(f["tiempos"])["revision"]
    assert f["estado"] == "bloqueada" and not t.get("aceptar") and not t.get("aceptada"), (dict(f), t)
    # Óscar la acepta tal cual (`reanudar --aceptar-revision`) y el coordinador lo aplica en `revisar`
    C.reanudar_tarea(con, repo, n, aceptar=True, desbloquear=proc.cola.desbloquear)
    assert proc.revisar(con, n, "Integración x", {}, "local", wt, rama, "main", True) == "local"
    t = json.loads(C.obtener(con, repo, n)["tiempos"])["revision"]
    assert t.get("aceptada") and t.get("completa_sha") == g("rev-parse", "HEAD") and not t.get("aceptada_por"), t
    # El resto del ciclo (push y PR ya hechos): la tarea vuelve a Testing / Review como en `procesar`
    C.actualizar(con, repo, n, estado="revision", paso="review", pid=0)
    con.commit()
s = json.load(open(st))
tab = next(p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"])
it = next(it for it in tab["items"].values() if it.get("issue") == f"{repo}#{n}")
assert it["fields"]["Estado"] == "To Do" and not it["fields"].get("Bloqueo"), it   # desbloqueada al reanudar
it["fields"]["Estado"] = "Testing / Review"
json.dump(s, open(st, "w"), indent=1)
PY
I5=$(int_pasada)
[ -z "$I5" ] && [ "$(int_campos "$IX")" = "Testing / Review OPEN" ] && IX="$IX" python3 - <<'PY' \
  && ok "caso #282: la PR aceptada con hallazgos pendientes se queda en Testing / Review con «Necesita a Óscar»" \
  || { cat "$S.int-pasada.log"; mal "caso #282: integración ($I5; $(int_campos "$IX"))"; }
import json, os
s = json.load(open(os.environ["FAKE_GH_STATE"]))
c = [c for c in s["issues"][f"oscar/demo-app#{os.environ['IX']}"]["comments"]
     if c.startswith("**⭐ Gestión automática** · Necesita a Óscar") and "hallazgos bloqueantes pendientes" in c]
assert len(c) == 1, c
PY
rm -f estado/actualizar-ahora
auto_estado "$(INT_APARTADAS="$INT_APARTADAS" IW="$IW" IC="$IC" IX="$IX" python3 -c "import json,os
d = json.loads(os.environ['INT_APARTADAS'] or '{}')
d.update({os.environ[k]: 'Backlog' for k in ('IW', 'IC', 'IX') if os.environ.get(k)}); print(json.dumps(d))")"
config_demo restaurar
# Reinicio del panel en segundo plano (#244), de verdad: un panel arrancado con la orden normal (abre el navegador) en
# un laboratorio copia; llega un commit nuevo y su vigía lo relanza solo: mismo proceso (exec), mismo puerto, otra
# instancia y sin volver a abrir el navegador. Nada se intercepta.
python3 - "$S.relanzar-panel" "$ORIG" <<'PY' \
  && ok "panel relanzado solo tras actualizarse: --sin-navegador no abre el navegador y responde en el mismo puerto" \
  || mal "reinicio del panel con --sin-navegador"
import json, os, socket, stat, subprocess, sys, time, urllib.request
from pathlib import Path
import equipo as E
d, orig = Path(sys.argv[1]), Path(sys.argv[2]); d.mkdir(parents=True, exist_ok=True); lab = d / "lab"
def g(*a):
    subprocess.run(["git", "-C", str(lab), "-c", "user.name=ensayo", "-c", "user.email=ensayo@example.invalid", *a],
                   check=True, capture_output=True)
subprocess.run(["git", "init", "-q", "-b", "main", str(lab)], check=True)
for rel in subprocess.run(["git", "ls-files"], cwd=orig, capture_output=True, text=True, check=True).stdout.splitlines():
    if (orig / rel).is_file():
        (lab / rel).parent.mkdir(parents=True, exist_ok=True); (lab / rel).write_bytes((orig / rel).read_bytes())
g("add", "-A"); g("commit", "-qm", "base")
(lab / "equipo.json").write_text(json.dumps({**E.equipo_cfg(), "actualizacion": {"modo": "automatica", "humo": []},
                                             "diagnosticos": {"comprobar_codigo_min": 0}}), encoding="utf-8")
marca = d / "abierto"
for nombre in ("explorer.exe", "wslview", "xdg-open"):  # «navegadores» que dejan constancia si se abren
    ruta = d / nombre
    ruta.write_text(f"#!/bin/sh\necho \"$@\" >> {marca}\n"); ruta.chmod(ruta.stat().st_mode | stat.S_IEXEC)
env = {k: v for k, v in os.environ.items() if k != "EQUIPO_IA_PROYECTO"}
env.update(PATH=f"{d}{os.pathsep}{env['PATH']}", PYTHONUNBUFFERED="1")
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); puerto = s.getsockname()[1]
log = d / "panel.log"
leer_log = lambda: log.read_text(errors="replace")

def instancia():
    for _ in range(360):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{puerto}/api/estado", timeout=30) as r:
                return json.load(r)["instancia"]
        except OSError:
            time.sleep(0.25)
    raise AssertionError(f"el panel no respondió en {puerto}\n{leer_log()[-3000:]}")

with log.open("w") as salida:
    p = subprocess.Popen([sys.executable, "equipo.py", "panel", "--puerto", str(puerto)], cwd=lab, env=env,
                         stdin=subprocess.DEVNULL, stdout=salida, stderr=subprocess.STDOUT, start_new_session=True)
try:
    antes = instancia()
    for _ in range(40):  # control: el arranque normal sí abre el navegador
        if marca.exists():
            break
        time.sleep(0.25)
    assert marca.exists(), "el navegador simulado no se abrió en el arranque normal"
    marca.unlink()
    (lab / "docs").mkdir(exist_ok=True); (lab / "docs" / "relanzar.md").write_text("nuevo\n", encoding="utf-8")
    g("add", "docs/relanzar.md"); g("commit", "-qm", "código nuevo")  # llega la actualización
    fin = time.monotonic() + 150
    while time.monotonic() < fin and "relanzo el panel" not in leer_log():
        assert p.poll() is None, leer_log()[-3000:]
        time.sleep(0.5)
    assert "relanzo el panel" in leer_log(), f"el vigía no relanzó el panel\n{leer_log()[-3000:]}"
    despues = instancia()
    assert despues != antes and p.poll() is None, (antes, despues)  # mismo proceso y mismo puerto, código nuevo
    time.sleep(1)
    assert not marca.exists(), marca.read_text()
finally:
    p.terminate()
    try:
        p.wait(10)
    except subprocess.TimeoutExpired:
        p.kill()
PY
tarea() {  # tarea <proyecto> <json> → imprime «código cuerpo»
  curl -s -w '\n%{http_code}' -X POST -H "Content-Type: application/json" -H "X-Token: $TOKEN" -d "$2" "$API/$1/tarea"
}
ISSUES_ANTES=$(python3 -c "import json,os;print(len(json.load(open(os.environ['FAKE_GH_STATE']))['issues']))")
R=$(tarea demo '{"titulo":"Incompleta","todo":true}')
[ "$(tail -1 <<<"$R")" = "400" ] && grep -q "Para --todo" <<<"$R" \
  && ok "validación de tablero.py nueva (--todo incompleta) devuelta al formulario" || mal "validación --todo: $R"
R=$(tarea ensayo '{"titulo":"Con CI","agente":"local","archivos":"a.txt","criterios":"existe","prueba":"ci","todo":true}')
[ "$(tail -1 <<<"$R")" = "400" ] && grep -q "no tiene CI" <<<"$R" \
  && ok "prueba «ci» rechazada en un proyecto sin ci.checks" || mal "validación ci: $R"
ISSUES_DESPUES=$(python3 -c "import json,os;print(len(json.load(open(os.environ['FAKE_GH_STATE']))['issues']))")
[ "$ISSUES_ANTES" = "$ISSUES_DESPUES" ] && ok "los errores de validación no crean nada" || mal "se crearon issues con datos no válidos"
R=$(tarea demo '{"titulo":"Tarea desde el panel","objetivo":"Documentar el panel en docs/panel.md.","agente":"claude",
  "archivos":"docs/panel.md\ndocs/indice.md","criterios":"existe docs/panel.md\nenlazado desde el índice","prueba":"ci",
  "dependencias":"#3 4","prioridad":"P1"}')
[ "$(tail -1 <<<"$R")" = "200" ] && ok "tarea creada desde el panel" || mal "crear tarea desde el panel: $R"
R2=$(tarea demo '{"titulo":"Tarea directa","agente":"local","archivos":["docs/b.md"],"criterios":["existe docs/b.md"],
  "prueba":"ci","todo":true}')
[ "$(tail -1 <<<"$R2")" = "200" ] && ok "tarea directa a To Do creada desde el panel" || mal "tarea directa: $R2"
python3 - <<'PY' && ok "tarjetas en el tablero simulado con todos los campos (Planning y To Do)" || mal "tarjetas del panel en el tablero"
import json, os
s = json.load(open(os.environ["FAKE_GH_STATE"]))
p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
def tarjeta(titulo):
    for it in p["items"].values():
        i = s["issues"].get(it.get("issue", ""))
        if i and i["title"] == titulo:
            return i, it["fields"]
    raise AssertionError(f"no está en el tablero: {titulo}")
i, f = tarjeta("Tarea desde el panel")
assert f.get("Estado") == "Planning", f
assert (f.get("Prioridad") or "").startswith("P1"), f
b = i["body"]
for trozo in ("Documentar el panel en docs/panel.md.", "### Agente\n\nclaude", "docs/panel.md\ndocs/indice.md",
              "- existe docs/panel.md\n- enlazado desde el índice", "### Comando de prueba\n\nci", "#3 #4"):
    assert trozo in b, (trozo, b)
assert any("claude" in l for l in i["labels"]), i["labels"]
i, f = tarjeta("Tarea directa")
assert f.get("Estado") == "To Do", f
assert (f.get("Prioridad") or "").startswith("P2"), f
PY
mover_dep() {  # mover_dep <Estado>: mueve la tarjeta de la dependencia #ND en el tablero simulado
  ND="$ND" E="$1" python3 -c "
import json,os; st=os.environ['FAKE_GH_STATE']; s=json.load(open(st))
p=[p for p in s['projects'].values() if p['title']==os.environ['TITULO_TABLERO_DEMO']][0]
it=next(it for it in p['items'].values() if it.get('issue')=='oscar/demo-app#'+os.environ['ND'])
it['fields']['Estado']=os.environ['E']; json.dump(s, open(st,'w'), indent=1)"
}
dep_panel() {  # dep_panel <Estado esperado de #ND | vivo>: «espera a #ND» en #NR y #NS y aviso solo si no está vivo
  curl -sf "http://127.0.0.1:$PUERTO/api/estado?refrescar=1" | ND="$ND" NR="$NR" NS="$NS" E="$1" python3 -c "
import json,os,sys; d={p['nombre']: p for p in json.load(sys.stdin)['proyectos']}['demo']
nd, e = int(os.environ['ND']), os.environ['E']
todo = {t['numero']: t for t in d['tarjetas'].get('To Do', [])}
for n in (int(os.environ['NR']), int(os.environ['NS'])):
    esp = todo[n].get('espera') or []
    assert [x['numero'] for x in esp] == [nd] and esp[0]['texto'] == f'#{nd}', (n, esp)
    assert esp[0]['url'].endswith(f'/issues/{nd}'), esp
    av = [a for a in d['atencion'] if a['tipo'] == 'dependencia' and a['numero'] == n]
    if e == 'vivo':
        assert not av, av
    else:
        assert len(av) == 1 and f'espera a #{nd}, que está en {e}' in av[0]['texto'] and 'para siempre' in av[0]['texto'], av
"
}
dep_panel Backlog && ok "panel: «espera a #N» en To Do y aviso con la dependencia en Backlog" || mal "panel: dependencia en Backlog"
mover_dep Planning && dep_panel Planning && ok "panel: aviso con la dependencia en Planning" || mal "panel: dependencia en Planning"
mover_dep Doing && dep_panel vivo && ok "panel: dependencia en curso → espera sin aviso" || mal "panel: dependencia en curso"
mover_dep Backlog
grep -Fq 'href="${esc(t.espera[0].url)}"' panel.html && grep -Fq '>${esc(t.siguiente)}</a>' panel.html && ok "panel.html pinta «espera a #N» con enlace" || mal "panel.html: espera a"

echo "== 5b. Guardar TABLERO_TOKEN desde el panel (tokens falsos; el valor no debe tocar disco ni respuestas)"
XTOK=$(curl -s "http://127.0.0.1:$PUERTO/" | sed -n 's/.*const TOKEN = "\([^"]*\)".*/\1/p')
ALEA=$(python3 -c 'import secrets; print(secrets.token_hex(16))')
TOK_BUENO="ghp_fake_oscar_repo+project_$ALEA"
TOK_SINPROJ="ghp_fake_oscar_repo_$ALEA"
TOK_OTRO="ghp_fake_mallory_repo+project_$ALEA"
TOK_FINO="ghp_fake_oscar_finegrained_$ALEA"
TOK_MALO="ghp_fake_revocado$ALEA"
secreto() {  # $1 = token, $2 = fichero de respuesta, $3 = X-Token (opcional)
  local cab=(-H "Content-Type: application/json")
  if [ -n "${3:-}" ]; then cab+=(-H "X-Token: $3"); fi
  printf '{"token":"%s"}' "$1" | curl -s -o "$2" -w '%{http_code}' -X POST "${cab[@]}" \
    --data-binary @- "http://127.0.0.1:$PUERTO/api/proyecto/demo/secreto"
}
tiene_secreto() {
  python3 -c "
import json,os,sys; s=json.load(open(os.environ['FAKE_GH_STATE']))
sys.exit(0 if 'TABLERO_TOKEN' in s.get('secrets',{}).get('oscar/demo-app',[]) else 1)"
}
CODIGO=$(secreto "$TOK_BUENO" "$S.secreto.403.json")
[ "$CODIGO" = "403" ] && ok "guardar secreto sin X-Token: 403" || mal "guardar secreto sin X-Token devolvió $CODIGO"
for caso in MALO:revocado SINPROJ:permisos OTRO:usuario FINO:clasico; do
  var="TOK_${caso%%:*}"; etiqueta=${caso#*:}
  secreto "${!var}" "$S.secreto.$etiqueta.json" "$XTOK" > /dev/null
  python3 -c "
import json; r=json.load(open('$S.secreto.$etiqueta.json'))
assert r['ok'] is False and r['mensaje'] and not r['guardados'], r" \
    && ! tiene_secreto && ok "token $etiqueta rechazado: $(python3 -c "import json;print(json.load(open('$S.secreto.$etiqueta.json'))['mensaje'])")" \
    || mal "token $etiqueta no se rechazó o se guardó"
done
secreto "$TOK_BUENO" "$S.secreto.ok.json" "$XTOK" > /dev/null
python3 -c "
import json; r=json.load(open('$S.secreto.ok.json'))
assert r['ok'] is True and r['guardados'] == ['oscar/demo-app'] and 'oscar/demo-app' in r['mensaje'], r" \
  && tiene_secreto && ok "token válido guardado en todos los repos del proyecto" || { cat "$S.secreto.ok.json"; mal "token válido"; }
python3 -c "
import hashlib,json,os; s=json.load(open(os.environ['FAKE_GH_STATE']))
assert s['secretos_sha']['oscar/demo-app:TABLERO_TOKEN'] == hashlib.sha256(b'$TOK_BUENO').hexdigest()" \
  && ok "el secreto llegó íntegro por stdin" || mal "valor del secreto incorrecto"
curl -sf "http://127.0.0.1:$PUERTO/api/estado?refrescar=1" | python3 -c "
import json,sys; d=json.load(sys.stdin); p=[p for p in d['proyectos'] if p['nombre']=='demo'][0]
assert all(r['secreto'] is True for r in p['repos']), p['repos']" && ok "el panel ve el secreto guardado" || mal "estado del secreto tras guardar"
FUGAS=""
for t in "$TOK_BUENO" "$TOK_SINPROJ" "$TOK_OTRO" "$TOK_FINO" "$TOK_MALO" "$ALEA"; do
  FUGAS+=$(grep -rlF -- "$t" "$S" "$S".* 2>/dev/null || true)
done
[ -z "$FUGAS" ] && ok "el token no aparece en logs, estado ni respuestas" || mal "el token aparece en: $FUGAS"
CODIGO=$(curl -s -o /dev/null -w '%{http_code}' -X POST -H "Content-Type: application/json" -d '{"color":"rosa"}' \
  "http://127.0.0.1:$PUERTO/api/proyecto/demo/color")
[ "$CODIGO" = "403" ] && ok "cambio de color sin token rechazado" || mal "color sin token devolvió $CODIGO"
TOKEN=$(curl -sf "http://127.0.0.1:$PUERTO/" | sed -n 's/^const TOKEN = "\([^"]*\)";.*/\1/p')
CODIGO=$(curl -s -o /dev/null -w '%{http_code}' -X POST -H "Content-Type: application/json" -H "X-Token: $TOKEN" \
  -d '{"color":"no-existe"}' "http://127.0.0.1:$PUERTO/api/proyecto/demo/color")
[ "$CODIGO" = "400" ] && ok "color fuera de la paleta rechazado" || mal "color no válido devolvió $CODIGO"
curl -sf -X POST -H "Content-Type: application/json" -H "X-Token: $TOKEN" -d '{"color":"rosa"}' \
  "http://127.0.0.1:$PUERTO/api/proyecto/demo/color" > /dev/null \
  && python3 -c "import json;assert json.load(open('proyectos/demo/config.json'))['color']=='rosa'" \
  && curl -sf "http://127.0.0.1:$PUERTO/api/estado" | python3 -c "
import json,sys; d=json.load(sys.stdin); assert [p['color'] for p in d['proyectos'] if p['nombre']=='demo']==['rosa']" \
  && ok "color guardado con token en config.json" || mal "color con token no se guardó"
CODIGO=$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' -d '{"numero": 1}' "http://127.0.0.1:$PUERTO/api/proyecto/demo/reanudar")
[ "$CODIGO" = "403" ] && ok "reanudar sin token rechazado" || mal "reanudar sin token devolvió $CODIGO"

echo "== 5c. Progreso en directo de las tareas en Doing (log del agente, posible atasco, salida de Doing)"
python3 - <<'PY'
import json
c = json.load(open("proyectos/demo/config.json")); c["umbral_atasco_s"] = 2   # umbral bajo solo para el ensayo
json.dump(c, open("proyectos/demo/config.json", "w"), indent=2)
PY
NP=$(python3 equipo.py demo tablero nueva "Tarea en directo" --agente claude \
  --objetivo "Crea el archivo docs/progreso.md con un título. PASO-A-PASO" \
  --archivo "docs/progreso.md" --criterio "existe docs/progreso.md" --prueba ci --todo | sed -n 's/^#\([0-9]*\) creada.*/\1/p')
[ -n "$NP" ] && ok "tarea en directo creada (#$NP)" || mal "no se creó la tarea en directo"
# fake_agente piensa (30 eventos thinking_tokens), escribe poco a poco (1 s entre eventos) y después calla 15 s:
# con umbral 2 s, posible atasco.
FAKE_AGENTE_PENSAR_N=30 FAKE_AGENTE_PENSAR_S=0.4 FAKE_AGENTE_PASO_S=1 FAKE_AGENTE_SILENCIO_S=15 \
  python3 equipo.py demo una-vez > "$S.prog.log" 2>&1 &
UNAVEZ=$!
NP="$NP" PUERTO="$PUERTO" python3 - <<'PY' || FALLOS=$((FALLOS + 1))
import json, os, re, sys, time, urllib.request
n = int(os.environ["NP"]); base = f"http://127.0.0.1:{os.environ['PUERTO']}"
fallos = 0
def get(ruta):
    return json.load(urllib.request.urlopen(base + ruta, timeout=60))
def demo(refrescar=False):
    return [p for p in get("/api/estado" + ("?refrescar=1" if refrescar else ""))["proyectos"] if p["nombre"] == "demo"][0]
def prog(p):
    return next((x for x in p.get("progreso") or [] if x["numero"] == n), None)
def esperar(cond, s=40):
    fin = time.time() + s
    while time.time() < fin:
        r = cond()
        if r:
            return r
        time.sleep(0.4)
    return None
def check(cond, msg, detalle=""):
    global fallos
    print(("OK    " if cond else "FALLO ") + msg + ("" if cond else f" — {detalle}"))
    fallos += 0 if cond else 1
# «Cocina abierta» (#64): un cliente HTTP del SSE se conecta cuando ya hay eventos (el agente está pensando) y sigue
# leyendo sin reconectar: lo de antes de `event: listo` es el arranque; lo de después, lo nuevo según ocurre.
import http.client, threading
sse = {"inicial": [], "nuevos": [], "listo": None, "error": None, "tipo": None}
def cliente_sse():
    try:
        evp = os.path.join("proyectos", "demo", "estado", "agentes", f"issue-{n}.eventos.jsonl")
        fin = time.time() + 60
        while time.time() < fin and not (os.path.exists(evp) and '"piensa"' in open(evp, encoding="utf-8").read()):
            time.sleep(0.2)
        c = http.client.HTTPConnection("127.0.0.1", int(os.environ["PUERTO"]), timeout=90)
        c.request("GET", f"/api/proyecto/demo/cocina/{n}/eventos")
        r = c.getresponse()
        sse["tipo"] = r.getheader("Content-Type")
        bloque, fin = {}, time.time() + 90
        while time.time() < fin:
            l = r.readline()
            if not l:
                break
            l = l.decode("utf-8").rstrip("\r\n")
            if l.startswith(":"):
                continue
            if l:
                k, _, v = l.partition(":")
                bloque[k] = v[1:] if v.startswith(" ") else v
                continue
            if "data" in bloque:
                d = json.loads(bloque["data"])
                if bloque.get("event") == "listo":
                    sse["listo"] = d
                elif "event" not in bloque:
                    (sse["nuevos"] if sse["listo"] else sse["inicial"]).append(d)
            bloque = {}
            if any(e["tipo"] == "resultado" and e["papel"] == "autor" for e in sse["nuevos"]):
                break
        c.close()
    except Exception as e:  # noqa: BLE001
        sse["error"] = repr(e)
hilo_sse = threading.Thread(target=cliente_sse, daemon=True)
hilo_sse.start()
pg = esperar(lambda: (lambda x: x if x and x["paso"] == "agente" else None)(prog(demo())))
check(pg is not None, "/api/estado devuelve el progreso de la tarea en curso (paso agente)")
if pg is None:
    sys.exit(fallos)
check(isinstance(pg["minutos"], int) and pg["limite_s"] and pg["limite_min"] and pg["ultima_actividad"]
      and isinstance(pg["inactivo_s"], int) and pg["agente"] == "claude",
      "progreso con minutos, límite, última actividad y agente", pg)
mo = esperar(lambda: (lambda x: x if x and x.get("motor") == "claude" else None)(prog(demo())))
check(bool(mo) and mo["papel"] == "autor" and mo["esperando_turno"] is False,
      "el coordinador en marcha anota el motor (claude) y su papel (autor) en el progreso", mo or prog(demo()))
# Mientras piensa: una sola línea viva «pensando… N s» con N creciente, y sin aviso de atasco.
vistos, atascado, viva = [], False, None
fin = time.time() + 30
while time.time() < fin:
    p = demo()
    x = prog(p)
    if not x:
        break
    if x.get("pensando_s"):
        if x["ultima_linea"] != f"pensando… {x['pensando_s']} s":
            vistos.append(("línea inesperada", x["ultima_linea"]))
        if not vistos or vistos[-1] != x["pensando_s"]:
            vistos.append(x["pensando_s"])
        atascado = atascado or x["atasco"] or any(a.get("tipo") == "atasco" and a.get("numero") == n
                                                   for a in p["atencion"])
        if viva is None:  # «Ver progreso»: la línea viva va al final del log
            r = get(f"/api/proyecto/demo/progreso/{n}")
            if r.get("linea_viva"):
                viva = r["log"].splitlines()[-1]
    elif vistos:
        break
    time.sleep(0.3)
nums = [v for v in vistos if isinstance(v, int)]
check(len(nums) >= 2 and nums == sorted(nums) and nums[-1] > nums[0] and len(nums) == len(vistos),
      "mientras piensa, /api/estado muestra «pensando… N s» con N creciente", vistos)
check(nums and not atascado, "mientras piensa la tarea no sale como posible atasco", vistos)
check(bool(viva) and re.search(r"\] pensando… \d+ s$", viva), "«Ver progreso» muestra la línea viva al final del log", viva)
log = os.path.join("proyectos", "demo", "estado", "agentes", f"issue-{n}.log")
texto = open(log, encoding="utf-8").read() if os.path.exists(log) else ""
pens = re.findall(r"\] pensó (\d+) s$", texto, re.M)
check(len(pens) == 1 and int(pens[0]) >= 2 and "pensando…" not in texto and "thinking_tokens" not in texto
      and "sesión status" not in texto and "sesión  ·" not in texto,
      "30 eventos thinking_tokens dejan una sola línea «pensó N s» en issue-N.log (ni «sesión thinking_tokens»)",
      texto[-800:])
check(texto.count("sesión iniciada · modelo fake-modelo") == 1, "init se muestra una vez: «sesión iniciada · modelo X»",
      texto[-800:])
pg = esperar(lambda: (lambda x: x if x and (x["archivos_cambiados"] or 0) >= 1 else None)(prog(demo())))
check(pg is not None, "archivos cambiados en el worktree (git status --porcelain)", pg)
log = os.path.join("proyectos", "demo", "estado", "agentes", f"issue-{n}.log")
def en_vivo():
    x = prog(demo())
    if not x or x["paso"] != "agente" or not os.path.exists(log):
        return None
    return "herramienta Write: escribe docs/progreso.md" in open(log, encoding="utf-8").read()
check(esperar(en_vivo, 15), "la salida del agente aparece en issue-N.log mientras se ejecuta (resumen de stream-json)")
r = get(f"/api/proyecto/demo/progreso/{n}")
check(r["en_curso"] and "herramienta Write: escribe docs/progreso.md" in r["log"] and r["progreso"]["paso"] == "agente"
      and len(r["log"].splitlines()) <= 60, "«Ver progreso» devuelve las últimas líneas del log", r)
d = demo(refrescar=True)
doing = [t for t in d["tarjetas"].get("Doing", []) if t["numero"] == n]
check(doing and doing[0].get("progreso", {}).get("paso") == "agente", "la tarjeta en Doing lleva su progreso",
      d["tarjetas"].get("Doing"))
def atasco():
    p = demo()
    a = [a for a in p["atencion"] if a.get("tipo") == "atasco" and a.get("numero") == n]
    x = prog(p)
    return a and x and x["atasco"] and (a[0], x)
r = esperar(atasco, 15)
check(bool(r) and "posible atasco" in r[0]["texto"] and r[0]["nivel"] == "alta" and r[0].get("progreso"),
      "sin actividad > umbral: posible atasco en «Requiere tu atención»", r)
hilo_sse.join(90)
ini, nuevos = sse["inicial"], sse["nuevos"]
tipos_ini, tipos_nuevos = [e["tipo"] for e in ini], [e["tipo"] for e in nuevos]
check(not sse["error"] and (sse["tipo"] or "").startswith("text/event-stream") and sse["listo"]
      and sse["listo"]["en_curso"] is True and sse["listo"]["eventos"] == len(ini),
      "Cocina abierta: el SSE responde text/event-stream y marca el arranque con `event: listo` (tarea en curso)", sse)
check("piensa" in tipos_ini and "turno" in tipos_ini and "edita" not in tipos_ini,
      "Cocina abierta: al conectar, el SSE envía los últimos eventos (ya estaba pensando)", tipos_ini)
check({"lee", "escribe", "busca", "edita", "ejecuta", "dice", "resultado"} <= set(tipos_nuevos),
      "Cocina abierta: después llegan los eventos nuevos por la misma conexión, sin recargar", tipos_nuevos)
ns = [e["n"] for e in ini + nuevos]
check(ns == sorted(set(ns)), "Cocina abierta: eventos numerados, sin huecos de orden ni repetidos en el SSE", ns)
ed = [e for e in nuevos if e["tipo"] == "edita"]
check(ed and ed[0]["archivo"] == "docs/progreso.md" and "-# Progreso en directo" in ed[0]["datos"]["diff"]
      and "+# Progreso en vivo" in ed[0]["datos"]["diff"] and "+Paso a paso, en la cocina." in ed[0]["datos"]["diff"],
      "Cocina abierta: el Edit llega por el SSE con su diff (líneas quitadas y añadidas)", ed)
sys.exit(fallos)
PY
wait "$UNAVEZ" || true
grep -q "CI en verde" "$S.prog.log" && ok "la tarea en directo termina (CI en verde)" || { cat "$S.prog.log"; mal "tarea en directo"; }
NP="$NP" PUERTO="$PUERTO" python3 - <<'PY' && ok "el progreso desaparece al salir de Doing" || mal "el progreso sigue tras salir de Doing"
import json, os, urllib.request
n = int(os.environ["NP"])
d = json.load(urllib.request.urlopen(f"http://127.0.0.1:{os.environ['PUERTO']}/api/estado", timeout=60))
p = [p for p in d["proyectos"] if p["nombre"] == "demo"][0]
assert not [x for x in p["progreso"] if x["numero"] == n], p["progreso"]
assert not [a for a in p["atencion"] if a.get("tipo") == "atasco" and a.get("numero") == n], p["atencion"]
f = json.load(open("proyectos/demo/estado/progreso.json"))
assert str(n) not in f.get("tareas", {}), f
PY
LOGP="proyectos/demo/estado/agentes/issue-$NP.log"
grep -q "CI: consulta" "$LOGP" && ok "la espera de la CI cuenta como actividad (consultas en el log)" || mal "sin consultas de CI en $LOGP"
TOKF="ghp_$(printf 'Q7%.0s' $(seq 1 18))"
# El token falso vive en el código de fake_agente.py; sus .pyc (__pycache__) no son logs y no cuentan.
token_filtrado() {
  grep -q "ghp_Q7…" "$LOGP" && [ -z "$(grep -rlF --exclude-dir=__pycache__ --exclude='*.pyc' -- "$TOKF" "$S" "$S".* 2>/dev/null || true)" ]
}
# En un entorno lento la línea de stderr del agente puede tardar en llegar al log: se reintenta unos segundos.
for _ in $(seq 1 20); do token_filtrado && break; sleep 0.5; done
token_filtrado && ok "el token de la salida del agente se filtra en los logs" \
  || { grep -n "stderr" "$LOGP" | tail -5 || true; mal "token sin filtrar en los logs"; }

# «Cocina abierta» (#64): issue-N.eventos.jsonl, una línea por acción, con archivo y datos, sin tokens; la revisión,
# con papel «revisor» y su agente; y el SSE de una tarea que no está en curso lo dice sin errores.
NP="$NP" PUERTO="$PUERTO" TOKF="$TOKF" python3 - <<'PY' || FALLOS=$((FALLOS + 1))
import json, os, http.client
n = int(os.environ["NP"]); fallos = 0
def check(cond, msg, detalle=""):
    global fallos
    print(("OK    " if cond else "FALLO ") + msg + ("" if cond else f" — {str(detalle)[:1500]}"))
    fallos += 0 if cond else 1
ruta = os.path.join("proyectos", "demo", "estado", "agentes", f"issue-{n}.eventos.jsonl")
crudo = open(ruta, encoding="utf-8").read() if os.path.exists(ruta) else ""
evs = [json.loads(l) for l in crudo.splitlines() if l.strip()]
check(evs and all({"n", "ts", "hora", "issue", "papel", "agente", "tipo", "datos"} <= set(e) and e["issue"] == n
                  for e in evs) and [e["n"] for e in evs] == list(range(1, len(evs) + 1)),
      "Cocina abierta: issue-N.eventos.jsonl con un evento JSON por línea (número, hora, papel, agente, tipo, datos)", evs[:3])
autor = [e for e in evs if e["papel"] == "autor"]
def de(tipo, lista=autor):
    return [e for e in lista if e["tipo"] == tipo]
check(len(de("piensa")) == 1 and len(de("lee")) == 1 and len(de("escribe")) == 1 and len(de("busca")) == 1
      and len(de("edita")) == 1 and len(de("ejecuta")) == 1 and len(de("dice")) == 1 and len(de("resultado")) == 1
      and all(e["agente"] == "claude" for e in autor),
      "Cocina abierta: un evento por acción del autor (30 thinking_tokens = un solo «piensa»)", [e["tipo"] for e in autor])
lee, esc, bus, edi = (de("lee") or [{}])[0], (de("escribe") or [{}])[0], (de("busca") or [{}])[0], (de("edita") or [{}])[0]
check(lee.get("archivo") == "README.md" and esc.get("archivo") == "docs/progreso.md"
      and esc.get("datos", {}).get("diff") == ["@@ -0,0 +1 @@", "+# Progreso en directo"]
      and bus.get("archivo") == "docs" and bus.get("datos", {}).get("patron") == "Progreso"
      and bus["datos"].get("filtro") == "*.md" and (de("dice") or [{}])[0].get("datos", {}).get("texto") == "Archivo escrito; repaso."
      and (de("resultado") or [{}])[0].get("datos", {}).get("ok") is True,
      "Cocina abierta: cada evento lleva su archivo y sus datos (lee, escribe, busca, dice, resultado)",
      [lee, esc, bus])
check(edi.get("archivo") == "docs/progreso.md"
      and edi.get("datos", {}).get("diff") == ["@@ -1 +1,3 @@", "-# Progreso en directo", "+# Progreso en vivo", "+",
                                               "+Paso a paso, en la cocina."],
      "Cocina abierta: el Edit guarda el diff con la línea quitada y las añadidas", edi)
tok = os.environ["TOKF"]
check(tok not in crudo and "ghp_Q7…" in (de("ejecuta") or [{}])[0].get("datos", {}).get("comando", "")
      and any("ghp_Q7…" in e["datos"].get("texto", "") for e in de("aviso")),
      "Cocina abierta: sin tokens en los eventos (el token falso de la orden y de stderr sale filtrado)",
      [e for e in evs if e["tipo"] in ("ejecuta", "aviso")])
cfg = json.load(open("proyectos/demo/config.json"))
esperado = ((cfg.get("revision") or {}).get("revisores") or {}).get("claude", "claude")
rev = [e for e in evs if e["papel"] == "revisor"]
ver = de("veredicto", rev)
check(rev and all(e["agente"] == esperado for e in rev) and de("lee", rev) and de("resultado", rev) and ver
      and all(v["datos"]["veredicto"] in ("aprobada", "cambios") and isinstance(v["datos"]["hallazgos"], list)
              and v["datos"]["ronda"] >= 1 for v in ver)
      and min(e["n"] for e in rev) > max(e["n"] for e in de("resultado")),
      f"Cocina abierta: la revisión aparece después, con papel «revisor», su agente ({esperado}) y su veredicto",
      [(e["papel"], e["agente"], e["tipo"]) for e in evs])
# SSE de una tarea sin curso ni eventos: 200, `event: listo` con en_curso false y ningún evento, sin errores.
c = http.client.HTTPConnection("127.0.0.1", int(os.environ["PUERTO"]), timeout=20)
c.request("GET", "/api/proyecto/demo/cocina/987654/eventos")
r = c.getresponse()
lineas = []
while True:
    l = r.readline().decode("utf-8").rstrip("\r\n")
    lineas.append(l)
    if l.startswith("data:") and len(lineas) > 1 and lineas[-2] == "event: listo":
        break
c.close()
listo = json.loads(lineas[-1][5:])
check(r.status == 200 and listo == {"issue": 987654, "en_curso": False, "eventos": 0}
      and not [l for l in lineas if l.startswith("id:")],
      "Cocina abierta: sin tarea en curso, el SSE responde sin errores y lo dice (en_curso false, 0 eventos)", lineas)
# La tarea ya terminada: el SSE devuelve sus últimos eventos y dice que no está en curso.
c = http.client.HTTPConnection("127.0.0.1", int(os.environ["PUERTO"]), timeout=20)
c.request("GET", f"/api/proyecto/demo/cocina/{n}/eventos", headers={"Last-Event-ID": str(len(evs) - 3)})
r = c.getresponse()
lineas = []
while not (len(lineas) > 1 and lineas[-2] == "event: listo"):
    lineas.append(r.readline().decode("utf-8").rstrip("\r\n"))
c.close()
check(json.loads(lineas[-1][5:])["en_curso"] is False
      and [int(l[3:]) for l in lineas if l.startswith("id:")] == [len(evs) - 2, len(evs) - 1, len(evs)],
      "Cocina abierta: al reconectar con Last-Event-ID solo llegan los eventos posteriores", lineas)
c = http.client.HTTPConnection("127.0.0.1", int(os.environ["PUERTO"]), timeout=20)
c.request("GET", "/api/proyecto/no-existe/cocina/1/eventos")
check(c.getresponse().status == 404, "Cocina abierta: proyecto desconocido → 404")
c.close()
# Las funciones del coordinador, directamente: rachas de pensar, diff con líneas «++ »/«-- » de contenido, Codex,
# OpenCode, stderr filtrado y numeración que sigue la del archivo aunque el coordinador se reinicie.
import tempfile
from pathlib import Path
import coordinador as C
d = Path(tempfile.mkdtemp())
C.ESTADO, C.PROGRESO_PATH, C.AGENTES_LOGS = d, d / "progreso.json", d / "agentes"
pensar = lambda k: [json.dumps({"type": "system", "subtype": "thinking_tokens", "tokens": i}) for i in range(k)]
for l in [json.dumps({"type": "system", "subtype": "init", "model": "m"}), *pensar(5),
          json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Edit", "input": {
              "file_path": "a.py", "old_string": "x = 1\n-- y\n", "new_string": "x = 2\n++ y\n"}}]}}), *pensar(3),
          json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "uso " + tok}]}}),
          json.dumps({"type": "item.completed", "item": {"type": "file_change", "changes": [{"path": "b.py", "kind": "update"}]}}),
          "texto suelto de opencode"]:
    C.cocina_linea(5, "autor", "claude", "out", l)
C.cocina_linea(5, "autor", "claude", "err", "error con " + tok)
C._cocina_seq.clear()  # como un coordinador recién arrancado
C.cocina_registrar(5, "revisor", "codex", "veredicto", datos={"veredicto": "aprobada"})
crudo = C.eventos_path(5).read_text(encoding="utf-8")
evs = [json.loads(l) for l in crudo.splitlines()]
check([e["tipo"] for e in evs] == ["sesion", "piensa", "edita", "piensa", "dice", "edita", "salida", "aviso", "veredicto"]
      and evs[2]["datos"]["diff"] == ["@@ -1,2 +1,2 @@", "-x = 1", "--- y", "+x = 2", "+++ y"]
      and evs[5]["archivo"] == "b.py" and evs[8]["papel"] == "revisor" and evs[8]["agente"] == "codex"
      and [e["n"] for e in evs] == list(range(1, 10)) and tok not in crudo,
      "Cocina abierta: eventos del coordinador (rachas de pensar, diff con «++ »/«-- », codex, opencode, stderr, numeración)",
      evs)
# Un Edit que solo añade (o quita) el salto de línea final también tiene diff.
check(C.diff_lineas("contenido", "contenido\n") == ["@@ -1 +1 @@", "-contenido", C.SIN_SALTO_FINAL, "+contenido"]
      and C.diff_lineas("contenido\n", "contenido") == ["@@ -1 +1 @@", "-contenido", "+contenido", C.SIN_SALTO_FINAL]
      and C.diff_lineas("a", "b") == ["@@ -1 +1 @@", "-a", "+b"],
      "Cocina abierta: un Edit que añade o quita el salto de línea final muestra el cambio",
      [C.diff_lineas("contenido", "contenido\n"), C.diff_lineas("contenido\n", "contenido")])
# La numeración sigue tras reiniciar aunque el último evento ocupe más de 64 KiB.
grande = "x" * 1000
C.cocina_registrar(6, "autor", "claude", "edita", "g.py", {"diff": ["+" + grande] * 150})
check(C.eventos_path(6).stat().st_size > 65536, "Cocina abierta: el evento grande pasa de 64 KiB",
      C.eventos_path(6).stat().st_size)
C._cocina_seq.clear()
C.cocina_registrar(6, "autor", "claude", "dice", datos={"texto": "sigo"})
ns6 = [json.loads(l)["n"] for l in C.eventos_path(6).read_text(encoding="utf-8").splitlines()]
check(ns6 == [1, 2], "Cocina abierta: tras reiniciar, la numeración sigue aunque el último evento pase de 64 KiB", ns6)
# Reconexión con Last-Event-ID y más de 200 eventos pendientes: llegan todos, desde el siguiente al último recibido.
import panel as P
P.E.PROYECTOS = d / "proyectos"
rp = P.eventos_cocina_path("x", 7)
rp.parent.mkdir(parents=True)
rp.write_text("".join(json.dumps({"n": i, "tipo": "dice", "datos": {}}) + "\n" for i in range(1, 251)), encoding="utf-8")
class H:
    headers = {"Last-Event-ID": "1"}
    def __init__(self):
        import io; self.wfile = io.BytesIO()
    def send_response(self, *a): pass
    def send_header(self, *a): pass
    def end_headers(self): pass
P.COCINA_MAX_S, P.cocina_en_curso = 0, lambda *a: False
h = H(); P.servir_cocina(h, "x", 7)
ids = [int(l[3:]) for l in h.wfile.getvalue().decode().splitlines() if l.startswith("id:")]
check(ids == list(range(2, 251)), "Cocina abierta: al reconectar con Last-Event-ID llegan TODOS los pendientes (>200)",
      ids[:5])
h = H(); h.headers = {}; P.servir_cocina(h, "x", 7)
ids = [int(l[3:]) for l in h.wfile.getvalue().decode().splitlines() if l.startswith("id:")]
check(ids == list(range(51, 251)), "Cocina abierta: sin Last-Event-ID, al conectar solo los últimos 200", ids[:5])
import sys; sys.exit(fallos)
PY

echo "== 5a bis. Vista «Motores»: quién trabaja, en qué papel y con qué carga (GET /api/motores)"
cp proyectos/demo/config.json "$S.demo-config-motores-vista.bak"
cp proyectos/demo/estado/progreso.json "$S.progreso-motores.bak" 2>/dev/null || true
PUERTO=$PUERTO S="$S" python3 - <<'PY' || FALLOS=$((FALLOS + 1))
import json, os, sys, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
fallos = 0
def check(cond, msg, detalle=""):
    global fallos
    print(("OK    " if cond else "FALLO ") + msg + ("" if cond else f" — {str(detalle)[:1500]}"))
    fallos += 0 if cond else 1
# Ollama simulado con un modelo cargado: 8 GiB de 10 GiB en la GPU (80 %), como `ollama ps`.
GIB = 1024 ** 3
class Ollama(BaseHTTPRequestHandler):
    def do_GET(self):
        d = {"models": [{"name": "qwen-sim:7b", "model": "qwen-sim:7b", "size": 10 * GIB, "size_vram": 8 * GIB}]} \
            if self.path == "/api/ps" else {}
        b = json.dumps(d).encode(); self.send_response(200); self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass
srv = ThreadingHTTPServer(("127.0.0.1", 0), Ollama)
threading.Thread(target=srv.serve_forever, daemon=True).start()
ruta = "proyectos/demo/config.json"; c = json.load(open(ruta))
c["ollama_url"] = f"http://127.0.0.1:{srv.server_address[1]}"
ags = c.setdefault("agentes", {})
ags.setdefault("claude", {}).update(activo=True, etiqueta="agent:claude", proveedor="anthropic")
ags.setdefault("codex", {}).update(activo=True, etiqueta="agent:codex", proveedor="codex")
ags.setdefault("local", {}).update(activo=True, etiqueta="agent:local", proveedor="ollama", modelo="ollama/qwen-sim:7b")
ags.setdefault("local-plus", {}).update(activo=False)
c.setdefault("revision", {})["revisores"] = {"claude": "codex", "codex": "claude", "local": "claude"}
json.dump(c, open(ruta, "w"), indent=2)
def motores():
    return json.load(urllib.request.urlopen(f"http://127.0.0.1:{os.environ['PUERTO']}/api/motores?proyecto=demo", timeout=60))
def progreso(tareas):  # progreso.json como lo escribe un coordinador vivo (este proceso hace de coordinador)
    t = time.time()
    json.dump({"pid": os.getpid(), "actualizado": "", "tareas": {str(x["issue"]): {
        "paso": "agente", "inicio_paso_ts": t - 120, "ultima_actividad_ts": t, "ultima_linea": "…", **x} for x in tareas}},
        open("proyectos/demo/estado/progreso.json", "w"))
# Sin tareas en curso: todos inactivos, ninguna flecha activa y ningún error.
progreso([])
m = motores()
por = {a["nombre"]: a for a in m["agentes"]}
check(set(por) == {"claude", "codex", "local"} and all(a["estado"] == "inactivo" and not a["tareas"] for a in por.values())
      and not any(f["activa"] for f in m["flechas"]) and m["ci"]["estado"] == "inactivo"
      and m["coordinador"]["estado"] == "inactivo" and not m["errores"] and not m["tareas"],
      "motores sin tareas en curso: todos los agentes activos (y solo ellos) inactivos, sin flechas activas ni errores", m)
# «claude autor de #1», «codex revisor de #2» (tarea de claude) y local esperando turno en #3.
progreso([{"issue": 1, "agente": "claude", "paso": "agente", "motor": "claude", "papel": "autor", "esperando_turno": False},
          {"issue": 2, "agente": "claude", "paso": "revision-agentes", "motor": "codex", "papel": "revisor",
           "esperando_turno": False},
          {"issue": 3, "agente": "local", "paso": "agente", "motor": "local", "papel": "autor", "esperando_turno": True},
          {"issue": 4, "agente": "claude", "paso": "ci", "motor": None, "papel": None, "esperando_turno": False}])
m = motores()
por = {a["nombre"]: a for a in m["agentes"]}
fl = {(f["de"], f["a"]): f for f in m["flechas"]}
check(por["claude"]["estado"] == "trabajando" and por["claude"]["por_papel"] == {"autor": "trabajando"}
      and [(t["numero"], t["papel"], t["paso"]) for t in por["claude"]["tareas"]] == [(1, "autor", "agente")]
      and por["claude"]["tareas"][0]["minutos"] == 2,
      "claude sale como autor de #1 (paso agente, minutos)", por.get("claude"))
check(por["codex"]["estado"] == "trabajando" and por["codex"]["por_papel"] == {"revisor": "trabajando"}
      and [(t["numero"], t["papel"], t["autor"]) for t in por["codex"]["tareas"]] == [(2, "revisor", "claude")],
      "codex sale como revisor de #2 (tarea de claude)", por.get("codex"))
check(por["local"]["estado"] == "esperando" and por["local"]["por_papel"] == {"autor": "esperando"},
      "local espera turno (ámbar) en #3", por.get("local"))
check(fl[("claude", "codex")]["activa"] and fl[("claude", "codex")]["tipo"] == "revisa"
      and fl[("claude", "codex")]["tareas"] == ["demo#2"] and fl[("coordinador", "claude")]["activa"]
      and not fl[("coordinador", "local")]["activa"] and not fl[("local", "claude")]["activa"]
      and fl[("claude", "ci")]["activa"] and m["ci"]["estado"] == "trabajando"
      and [t["numero"] for t in m["ci"]["tareas"]] == [4] and "codex" in m["revisores"] and "claude" in m["revisores"],
      "flechas: claude → codex revisor activa, coordinador → claude activa, claude → CI activa (#4); las demás no", m["flechas"])
# Métricas: Ollama con el modelo cargado → VRAM y % GPU; Claude y Codex sin porcentaje de cuota.
ml = por["local"]["metricas"]
check(ml["tipo"] == "ollama" and ml["cargado"] and ml["vram_mb"] == 8192 and ml["gpu_pct"] == 80 and not ml["error"],
      "local: VRAM y % GPU del modelo cargado en Ollama (api/ps)", ml)
for n in ("claude", "codex"):
    mc = por[n]["metricas"]
    check(mc["tipo"] == "cuota" and mc["cuota_pct"] is None and "%" not in json.dumps(mc) and mc["motivo"],
          f"{n}: sin porcentaje de cuota (el CLI no lo da)", mc)
# % de uso de la GPU: sin nvidia-smi sale «—» con el motivo; con un nvidia-smi simulado, el porcentaje real.
import panel as P
P.NVIDIA_SMI = "nvidia-smi-que-no-existe"
g = P.uso_gpu()
check(g["uso_pct"] is None and "nvidia-smi" in g["motivo"], "sin nvidia-smi: % de uso de GPU vacío con el motivo", g)
falso = os.path.join(os.environ["S"] + ".bin-nvidia", "nvidia-smi")
os.makedirs(os.path.dirname(falso), exist_ok=True)
open(falso, "w").write("#!/bin/sh\necho '37, 8300, 12288'\necho '5, 100, 8192'\n"); os.chmod(falso, 0o755)
P.NVIDIA_SMI = falso
g = P.uso_gpu()
check(g == {"uso_pct": 37, "vram_usada_mb": 8300, "vram_total_mb": 12288, "motivo": None}, "nvidia-smi simulado: % real", g)
mt = P.metricas_agente({"proveedor": "ollama", "modelo": "ollama/qwen-sim:7b"}, c["ollama_url"],
                       {"uso_pct": None, "motivo": "sin nvidia-smi: no se puede medir el uso de la GPU"})
check(mt["gpu_pct"] == 80 and mt["uso_gpu_pct"] is None and "nvidia-smi" in mt["uso_gpu_motivo"],
      "Ollama cargado sin nvidia-smi: VRAM y % GPU, y el uso de GPU «—» con el motivo", mt)
mt = P.metricas_agente({"proveedor": "ollama", "modelo": "ollama/otro:1b"}, c["ollama_url"], g)
check(not mt["cargado"] and mt["vram_mb"] is None and not mt["error"], "modelo no cargado: sin VRAM y sin error", mt)
mt = P.metricas_agente({"proveedor": "ollama", "modelo": "ollama/qwen-sim:7b"}, "http://127.0.0.1:9", g)
check(mt["error"] and not mt["cargado"], "Ollama parado: aviso en la métrica, sin romper la vista", mt)
# Ollama en otra máquina: nvidia-smi mide la GPU del panel, así que el uso de GPU sale «—» con el motivo (la VRAM
# sí es la del servidor remoto). En la misma máquina, el porcentaje de nvidia-smi.
check(all(P.ollama_local(u) for u in ("http://127.0.0.1:11434", "http://localhost:11434", "http://[::1]:11434"))
      and not any(P.ollama_local(u) for u in ("http://192.0.2.20:11434", "http://gpu-remota.invalid:11434")),
      "Ollama local o remoto según la URL")
# Ollama en la misma máquina configurado con la IP de red del propio servidor (no loopback): es local.
import socket as _so
with _so.socket(_so.AF_INET, _so.SOCK_DGRAM) as _s:
    try:
        _s.connect(("192.0.2.1", 9)); ip_propia = _s.getsockname()[0]   # UDP: no envía nada, solo elige interfaz
    except OSError:
        ip_propia = None
if ip_propia and not ip_propia.startswith("127."):
    check(P.ollama_local(f"http://{ip_propia}:11434"), f"Ollama con la IP de red del propio servidor ({ip_propia}): local")
else:
    print("AVISO sin interfaz de red no loopback: no se comprueba la IP de red propia")
ps_real = P.ollama_ps
P.ollama_ps = lambda url: {"modelos": [{"name": "qwen-sim:7b", "size": 10 * GIB, "size_vram": 8 * GIB}]}
try:
    mt = P.metricas_agente({"proveedor": "ollama", "modelo": "ollama/qwen-sim:7b"}, "http://gpu-remota.invalid:11434", g)
finally:
    P.ollama_ps = ps_real
check(mt["cargado"] and mt["vram_mb"] == 8192 and mt["uso_gpu_pct"] is None and "otra máquina" in mt["uso_gpu_motivo"],
      "Ollama remoto: VRAM del servidor y uso de GPU «—» (nvidia-smi solo ve la GPU del panel)", mt)
mt = P.metricas_agente({"proveedor": "ollama", "modelo": "ollama/qwen-sim:7b"}, c["ollama_url"], g)
check(mt["uso_gpu_pct"] == 37 and mt["uso_gpu_motivo"] is None, "Ollama local: uso de GPU de nvidia-smi", mt)
# El panel real (otro proceso, como lo abre Óscar) y el nodo pintado con las funciones de panel.html: sin nvidia-smi
# se ve «uso GPU —» con su motivo; con el nvidia-smi simulado, «uso GPU 37%».
import re, socket, subprocess
progreso([{"issue": 3, "agente": "local", "paso": "agente", "motor": "local", "papel": "autor", "esperando_turno": False}])
def panel_con(nvidia):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); puerto = s.getsockname()[1]
    pr = subprocess.Popen([sys.executable, "equipo.py", "panel", "--puerto", str(puerto), "--no-abrir"],
                          env=dict(os.environ, EQUIPO_IA_NVIDIA_SMI=nvidia),
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                return json.load(urllib.request.urlopen(f"http://127.0.0.1:{puerto}/api/motores?proyecto=demo", timeout=60))
            except OSError:
                time.sleep(0.5)
        return {}
    finally:
        pr.terminate(); pr.wait(10)
h = open("panel.html", encoding="utf-8").read()
# Se carga la sección entera de la vista Motores de panel.html (de su comentario a `cargar(false)`) y se monta con
# pintarMotores, como hace refrescarMotores en el navegador: si la vista deja de insertar el nodo o sus métricas, falla.
seccion = re.search(r"// Vista «Motores».*?(?=\ncargar\(false\);)", h, re.S)
js_nodo = os.environ["S"] + ".nodo-motores.js"
open(js_nodo, "w").write("\n".join([
    'const cajas = {}; const document = {getElementById: id => (cajas[id] = cajas[id] || {innerHTML: "", textContent: "",',
    '  hidden: true, querySelector: () => null, getBoundingClientRect: () => ({left: 0, top: 0, right: 0})})};',
    'const window = {addEventListener: () => {}}; const CSS = {escape: s => s};',
    re.search(r"function esc\(s\).*", h).group(0),
    seccion.group(0) if seccion else 'throw new Error("panel.html sin la sección de la vista Motores");',
    'const m = JSON.parse(require("fs").readFileSync(process.argv[2], "utf8"));',
    'pintarMotores(m);',
    'process.stdout.write(cajas.motores.innerHTML);']))
import shutil
node = shutil.which("node")
# Sin node no se puede comprobar lo que pinta panel.html: es un fallo, no un aviso (si no, daría verde sin mirarlo).
check(node, "node disponible para comprobar lo que pinta la vista Motores de panel.html")
for nvidia, esperado_json, esperado_html in (
        ("nvidia-smi-que-no-existe", (None, "sin nvidia-smi: no se puede medir el uso de la GPU"),
         "uso GPU — (sin nvidia-smi: no se puede medir el uso de la GPU)"),
        (falso, (37, None), "uso GPU 37%")):
    m = panel_con(nvidia)
    ml = next((a["metricas"] for a in m.get("agentes", []) if a["nombre"] == "local"), {})
    check((ml.get("uso_gpu_pct"), ml.get("uso_gpu_motivo")) == esperado_json and ml.get("cargado"),
          f"panel en otro proceso ({os.path.basename(nvidia)}): /api/motores con el uso de GPU esperado", ml)
    if not node:
        continue   # ya contado como fallo arriba
    datos = os.environ["S"] + ".motores-panel.json"
    json.dump(m, open(datos, "w"))
    r = subprocess.run([node, js_nodo, datos], capture_output=True, text=True)
    # Solo el nodo de local en la columna Autores (hasta su cierre), no cualquier sitio del HTML.
    nodo_local = re.search(r'data-nodo="autor:local".*?\n    </div>', r.stdout, re.S)
    nodo_local = nodo_local.group(0) if nodo_local else ""
    check(r.returncode == 0 and esperado_html in nodo_local and "VRAM 8.0 GB" in nodo_local,
          f"la vista Motores de panel.html pinta en el nodo de local «{esperado_html}»", r.stdout + r.stderr)
progreso([])
# Entrada de un coordinador anterior (sin «motor»): en el paso agente trabaja el autor de la tarea.
check(P.motor_de({"agente": "claude", "paso": "agente"}) == {"motor": "claude", "papel": "autor", "esperando_turno": False}
      and P.motor_de({"agente": "claude", "paso": "ci"})["motor"] is None, "progreso antiguo sin motor: compatible")
# Coordinador arrancado (coordinador.lock con un pid vivo) y la cola vacía: su nodo también está inactivo.
import shutil
lock = "proyectos/demo/estado/coordinador.lock"
lock_previo = open(lock).read() if os.path.exists(lock) else None
otro = "proyectos/demo-motores-2"
try:
    open(lock, "w").write(json.dumps({"pid": os.getpid()}))
    progreso([])
    m = P.estado_motores("demo")
    check(m["coordinador"]["estado"] == "inactivo" and m["coordinador"]["en_marcha"]
          and all(a["estado"] == "inactivo" for a in m["agentes"]) and not any(f["activa"] for f in m["flechas"]),
          "coordinador en marcha con la cola vacía: inactivo (en marcha solo en el subtítulo), como los demás", m["coordinador"])
    # Sustituto: codex revisa a claude, pero la revisión de #5 la hace «local» (codex sin cuota). Su flecha y su nodo.
    progreso([{"issue": 5, "agente": "claude", "paso": "revision-agentes", "motor": "local", "papel": "revisor",
               "esperando_turno": False}])
    m = P.estado_motores("demo")
    fl = {(f["de"], f["a"]): f for f in m["flechas"]}
    check(("claude", "local") in fl and fl[("claude", "local")]["activa"] and fl[("claude", "local")]["tareas"] == ["demo#5"]
          and "local" in m["revisores"] and not fl[("claude", "codex")]["activa"],
          "revisor sustituto (local revisa a claude): flecha activa y nodo en Revisores", m["flechas"])
    # Autor desactivado a mitad de tarea: «local» revisa #6 de claude, que ya no está activo. Claude conserva su nodo
    # de autor y local sale en Revisores (ningún autor activo lo tiene de revisor) con la flecha claude → local activa.
    c4 = json.loads(json.dumps(c)); c4["agentes"]["claude"]["activo"] = False
    json.dump(c4, open(ruta, "w"), indent=2)
    try:
        progreso([{"issue": 6, "agente": "claude", "paso": "revision-agentes", "motor": "local", "papel": "revisor",
                   "esperando_turno": False}])
        m = P.estado_motores("demo")
    finally:
        json.dump(c, open(ruta, "w"), indent=2)
    fl = {(f["de"], f["a"]): f for f in m["flechas"]}
    check("claude" in m["autores"] and "local" in m["revisores"]
          and fl.get(("claude", "local"), {}).get("activa") and fl[("claude", "local")]["tareas"] == ["demo#6"]
          and [t["numero"] for t in next(a for a in m["agentes"] if a["id"] == "local")["tareas"]] == [6],
          "autor desactivado durante su tarea: conserva su nodo y el revisor, su flecha activa y su nodo en Revisores",
          {"autores": m["autores"], "revisores": m["revisores"], "flechas": m["flechas"]})
    # Vista global: «local» con modelos distintos en dos proyectos → un nodo por modelo; la tarea del segundo va con
    # el modelo y las métricas del segundo.
    os.makedirs(otro + "/estado", exist_ok=True)
    c2 = json.loads(json.dumps(c)); c2["agentes"]["local"]["modelo"] = "ollama/otro-sim:3b"
    json.dump(c2, open(otro + "/config.json", "w"), indent=2)
    progreso([])
    t = time.time()
    json.dump({"pid": os.getpid(), "tareas": {"7": {"issue": 7, "agente": "local", "paso": "agente", "motor": "local",
               "papel": "autor", "esperando_turno": False, "inicio_paso_ts": t}}}, open(otro + "/estado/progreso.json", "w"))
    m = P.estado_motores()
    nodos = [a for a in m["agentes"] if a["nombre"] == "local" and set(a["proyectos"]) & {"demo", "demo-motores-2"}]
    n2 = next((a for a in nodos if "demo-motores-2" in a["proyectos"]), {})
    n1 = next((a for a in nodos if "demo" in a["proyectos"]), {})
    check(n1 and n2 and n1["id"] != n2["id"] and n2["modelo"] == "ollama/otro-sim:3b"
          and n2["metricas"]["modelo"] == "otro-sim:3b" and not n2["metricas"]["cargado"]
          and [x["numero"] for x in n2["tareas"]] == [7] and not n1["tareas"] and n1["metricas"]["cargado"]
          and any(f["de"] == "coordinador" and f["a"] == n2["id"] and f["activa"] for f in m["flechas"]),
          "vista global: un nodo por modelo de «local»; la tarea del segundo proyecto, con su modelo y sus métricas", nodos)
    # IDs sin choques: demo-motores-a y -c usan qwen con otras URLs de Ollama, y -b un modelo que se llama como el
    # proyecto -c. El nodo de -b toma «local@demo-motores-c»; el de -c no puede reutilizarlo ni sobrescribirlo.
    shutil.rmtree(otro, ignore_errors=True)
    for sufijo, modelo, url in (("a", "ollama/qwen-sim:7b", "http://127.0.0.1:9"),
                                ("b", "demo-motores-c", c["ollama_url"]),
                                ("c", "ollama/qwen-sim:7b", "http://127.0.0.1:8")):
        d3 = f"proyectos/demo-motores-{sufijo}"
        os.makedirs(d3 + "/estado", exist_ok=True)
        c3 = json.loads(json.dumps(c)); c3["agentes"]["local"]["modelo"] = modelo; c3["ollama_url"] = url
        json.dump(c3, open(d3 + "/config.json", "w"), indent=2)
    json.dump({"pid": os.getpid(), "tareas": {"8": {"issue": 8, "agente": "local", "paso": "agente", "motor": "local",
               "papel": "autor", "esperando_turno": False, "inicio_paso_ts": time.time()}}},
              open("proyectos/demo-motores-b/estado/progreso.json", "w"))
    m = P.estado_motores()
    locales = [a for a in m["agentes"] if a["nombre"] == "local"]
    ids = [a["id"] for a in m["agentes"]]
    nb = [a for a in locales if "demo-motores-b" in a["proyectos"]]
    nc = [a for a in locales if "demo-motores-c" in a["proyectos"]]
    check(len(ids) == len(set(ids)) and len(nb) == 1 and len(nc) == 1 and nb[0]["id"] != nc[0]["id"]
          and nb[0]["proyectos"] == ["demo-motores-b"] and nb[0]["modelo"] == "demo-motores-c"
          and [x["numero"] for x in nb[0]["tareas"]] == [8] and not nc[0]["tareas"]
          and nc[0]["modelo"] == "ollama/qwen-sim:7b" and nc[0]["proyectos"] == ["demo-motores-c"]
          and any(f["de"] == "coordinador" and f["a"] == nb[0]["id"] and f["activa"] for f in m["flechas"])
          and not any(f["de"] == "coordinador" and f["a"] == nc[0]["id"] and f["activa"] for f in m["flechas"]),
          "vista global: un ID de nodo nunca se reutiliza (modelo con nombre de proyecto); la tarea de -b, en su nodo",
          locales)
finally:
    shutil.rmtree(otro, ignore_errors=True)
    for sufijo in "abc":
        shutil.rmtree(f"proyectos/demo-motores-{sufijo}", ignore_errors=True)
    if lock_previo is None:
        os.path.exists(lock) and os.remove(lock)
    else:
        open(lock, "w").write(lock_previo)
srv.shutdown()
sys.exit(fallos)
PY
cp "$S.demo-config-motores-vista.bak" proyectos/demo/config.json
if [ -f "$S.progreso-motores.bak" ]; then cp "$S.progreso-motores.bak" proyectos/demo/estado/progreso.json; else rm -f proyectos/demo/estado/progreso.json; fi
python3 - <<'PY' && ok "coordinador: turno() anota motor y papel (esperando turno → trabajando → libre) en progreso.json" || mal "coordinador: motor y papel en el progreso"
import json, tempfile, threading, time, types
from pathlib import Path
import coordinador as C
d = Path(tempfile.mkdtemp())
C.ESTADO, C.PROGRESO_PATH, C.AGENTES_LOGS = d, d / "progreso.json", d / "agentes"
C.progreso_iniciar(7, "claude", d)
yo = types.SimpleNamespace(cfg={"agentes": {"codex": {"proveedor": "codex"}}, "max_por_proveedor": 1},
                           turnos={}, turnos_lock=threading.Lock())
turno = lambda: C.Procesador.turno(yo, 7, "codex", "revisor")
leer = lambda: json.loads(C.PROGRESO_PATH.read_text(encoding="utf-8"))["tareas"]["7"]
with turno():
    e = leer(); assert (e["motor"], e["papel"], e["esperando_turno"]) == ("codex", "revisor", False), e
    vistos = []
    def otro():
        with turno():
            vistos.append(leer())
    h = threading.Thread(target=otro); h.start()
    for _ in range(50):
        if leer().get("esperando_turno"): break
        time.sleep(0.05)
    e = leer(); assert e["esperando_turno"] and e["motor"] == "codex", e
h.join(10)
assert vistos and vistos[0]["motor"] == "codex" and not vistos[0]["esperando_turno"], vistos
e = leer(); assert e["motor"] is None and e["papel"] is None and not e["esperando_turno"], e
PY
python3 - <<'PY' && ok "HTML de las vistas Motores y Cocina abierta bien anidado (nodos, diagrama y eventos con todos los campos pintados)" || mal "HTML de las vistas Motores o Cocina abierta mal anidado"
import re
from html.parser import HTMLParser
VACIOS = {"br", "img", "input", "meta", "hr"}
class P(HTMLParser):
    def __init__(s): super().__init__(); s.pila = []; s.nodos = []; s.clases = set()
    def handle_starttag(s, t, a):
        if t in VACIOS: return
        a = dict(a); s.clases.update((a.get("class") or "").split())
        if "data-nodo" in a: s.nodos.append([x for x, _ in s.pila])
        s.pila.append((t, a.get("class") or ""))
    def handle_endtag(s, t):
        if t in VACIOS: return
        assert s.pila and s.pila.pop()[0] == t, (t, s.pila, s.getpos())
def saltar_expr(s, j):
    prof, k = 1, j + 2
    while prof:
        assert k < len(s), "expresión ${ sin cerrar"
        if s[k] == "`":
            k = leer_plantilla(s, k)[1]; continue
        prof += {"{": 1, "}": -1}.get(s[k], 0); k += 1
    return k
def leer_plantilla(s, i):
    j = i + 1
    while s[j] != "`":
        j = saltar_expr(s, j) if s.startswith("${", j) else j + 1
    return s[i + 1:j], j + 1
def con_todo(txt, sustituir):
    """Cada ${…} se sustituye por sus plantillas internas (recursivamente) o, si es una llamada de `sustituir`, por
    la plantilla de esa función: el HTML que se pinta con todos los campos condicionales presentes."""
    out, i = [], 0
    while i < len(txt):
        if txt.startswith("${", i):
            fin = saltar_expr(txt, i)
            cuerpo, k = txt[i + 2:fin - 1], 0
            llamada = next((v for f, v in sustituir.items() if f in cuerpo), None)
            if llamada is not None:  # el nodo pintado y, además, las alternativas (p. ej. «Sin agentes activos»)
                out.append(con_todo(llamada, sustituir))
            while k < len(cuerpo):
                if cuerpo[k] == "`":
                    cont, k = leer_plantilla(cuerpo, k); out.append(con_todo(cont, sustituir))
                else:
                    k += 1
            i = fin
        else:
            out.append(txt[i]); i += 1
    return "".join(out)
h = open("panel.html", encoding="utf-8").read()
def plantilla(fn):
    cuerpo = re.search(r"function " + fn + r"\([^)]*\) \{(.*?)\n\}", h, re.S).group(1)
    return leer_plantilla(cuerpo, cuerpo.index("`", cuerpo.index("return `") if "return `" in cuerpo else cuerpo.index("innerHTML = `")))[0]
nodo = plantilla("htmlNodo")
p = P(); p.feed(con_todo(nodo, {})); p.close()
assert not p.pila and p.nodos == [[]] and {"nodo", "modelo", "est", "tarea", "met"} <= p.clases, (p.pila, p.nodos, p.clases)
diag = plantilla("pintarMotores")
p = P(); p.feed(con_todo(diag, {"htmlNodo(": nodo, "nodoAgente(": nodo})); p.close()
assert not p.pila, p.pila
assert len(p.nodos) == 4 and all(x == ["div"] for x in p.nodos), p.nodos  # cada nodo, hijo directo de su columna
assert {"columna", "flechas", "vacio", "nodo"} <= p.clases, p.clases
for x in ("trabajando", "esperando", ".flechas path.activa", 'id="motores-box"', "/api/motores", "alternarMotores()"):
    assert x in h, x
# «Cocina abierta» (#64): la fila de cada evento con cada uno de sus detalles pintado (diff, búsqueda, veredicto con
# hallazgos…), todo bien anidado y el detalle como hijo directo de div.ev; y la sección fija, también.
def plantillas(fn):
    """Todas las plantillas que devuelve la función (una por cada `return …\``)."""
    cuerpo = re.search(r"function " + fn + r"\([^)]*\) \{(.*?)\n\}", h, re.S).group(1)
    salida, i = [], 0
    while (i := cuerpo.find("return ", i)) >= 0:
        fin_linea = cuerpo.find("\n", i)
        j = cuerpo.find("`", i)
        if 0 <= j < (fin_linea if fin_linea >= 0 else len(cuerpo)):
            salida.append(leer_plantilla(cuerpo, j)[0])
        i += 7
    return salida
class Q(P):
    def __init__(s): super().__init__(); s.det = []
    def handle_starttag(s, t, a):
        if t not in VACIOS and (dict(a).get("class") or "").split()[:1] in (["det"], ["diff"]) or t == "ul":
            s.det.append([x for x, _ in s.pila])
        super().handle_starttag(t, a)
diff = plantillas("htmlDiff")
detalles = plantillas("detalleCocina")
fila = plantillas("htmlEventoCocina")
assert len(diff) == 1 and len(fila) == 1 and len(detalles) >= 9, (len(diff), len(fila), len(detalles))
assert "${detalleCocina(e.tipo, d)}" in fila[0], fila
for det in detalles + diff:
    p = Q(); p.feed(con_todo(fila[0], {"detalleCocina(": det})); p.close()
    assert not p.pila, (p.pila, det)
    assert p.det and all(x == ["div"] for x in p.det), (p.det, det)  # cada detalle, hijo directo de div.ev
    assert {"ev", "hora", "papel", "que", "arch"} <= p.clases, p.clases
seccion = re.search(r'<section id="cocina-box" hidden>.*?\n  </section>', h, re.S).group(0)
p = P(); p.feed(seccion); p.close()
assert not p.pila and {"cocina", "cab", "eventos", "vacio", "hint"} <= p.clases, (p.pila, p.clases)
for x in ('id="cocina-sel"', 'id="cocina-eventos"', "alternarCocina()", "new EventSource(", "/cocina/${n}/eventos",
          '"listo"', '"estado"', "No hay ninguna tarea en curso", "abrirCocina('${p.nombre}', ${pg.numero})"):
    assert x in h, x
PY
kill $PANEL 2>/dev/null || true
python3 -c "
import re; h=open('panel.html').read(); open('$S.panel.js','w').write(re.search(r'<script>(.*)</script>', h, re.S).group(1))"
if command -v node >/dev/null; then node --check "$S.panel.js" && ok "JavaScript del panel" || mal "JavaScript del panel"; fi
if command -v node >/dev/null; then
python3 - "$S.resumen-motores.js" <<'PY'
import re, sys
h = open("panel.html", encoding="utf-8").read()
fn = lambda n: re.search(r"function " + n + r"\(.*?\n\}", h, re.S).group(0)
open(sys.argv[1], "w").write(re.search(r"function esc\(s\).*", h).group(0) + "\n" + fn("resumenMotores") + r"""
const assert = require("assert");
// Solo una tarea esperando turno: el resumen no atribuye actividad al coordinador.
let r = resumenMotores({flechas: [{de: "coordinador", a: "local", activa: false}], coordinador: {tareas: []},
  tareas: [{proyecto: "demo", numero: 3, motor: "local", papel: "autor", esperando_turno: true, paso: "agente"}]});
assert(r.includes("esperan turno") && r.includes("local") && !r.includes("coordinador"), r);
r = resumenMotores({flechas: [], coordinador: {tareas: []}, tareas: []});
assert(r === "Sin tareas en curso: todos inactivos.", r);
r = resumenMotores({flechas: [], coordinador: {tareas: [{proyecto: "demo", numero: 9, paso: "pruebas"}]},
  tareas: [{proyecto: "demo", numero: 9, motor: null, paso: "pruebas"}]});
assert(r.includes("coordinador hace sus pasos en demo#9"), r);
r = resumenMotores({flechas: [{de: "claude", a: "codex", de_nombre: "claude", a_nombre: "codex", tipo: "revisa", activa: true, tareas: ["demo#2"]}],
  coordinador: {tareas: []}, tareas: [{proyecto: "demo", numero: 2, motor: "codex", papel: "revisor"}]});
assert(r.includes("claude → codex (revisor)") && !r.includes("coordinador"), r);
// Dos tareas comparten la flecha activa y una espera turno: bajo la flecha solo la que trabaja; la otra, una sola vez,
// en «esperan turno».
r = resumenMotores({flechas: [{de: "coordinador", a: "claude", de_nombre: "coordinador", a_nombre: "claude", tipo: "reparte",
    activa: true, tareas: ["demo#1", "demo#3"]}], coordinador: {tareas: []},
  tareas: [{proyecto: "demo", numero: 1, motor: "claude", papel: "autor", esperando_turno: false},
           {proyecto: "demo", numero: 3, motor: "claude", papel: "autor", esperando_turno: true}]});
assert(r.includes("coordinador → claude</b> demo#1 · ") && r.split("demo#3").length === 2
       && r.includes("esperan turno: claude (autor) demo#3"), r);
""")
PY
node "$S.resumen-motores.js" && ok "Motores: el resumen solo nombra al coordinador si tiene pasos en curso (esperas de turno aparte)" \
  || mal "Motores: resumen bajo el diagrama"
fi
python3 - <<'PY' && ok "HTML de los botones de pausa bien anidado y confirmación de la alternativa" || mal "HTML o acciones de pausa incorrectos"
import json
import re
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import diagnosticos as D

class Pausa(HTMLParser):
    def __init__(self):
        super().__init__()
        self.pila, self.botones = [], []

    def handle_starttag(self, tag, attrs):
        if tag == "button":
            assert self.pila == ["div", "div"], self.pila
            self.botones.append(dict(attrs))
        if tag == "p":
            assert self.pila == ["div"], self.pila
        self.pila.append(tag)

    def handle_endtag(self, tag):
        assert self.pila and self.pila.pop() == tag, (tag, self.pila)

h = Path("panel.html").read_text(encoding="utf-8")
js = re.search(r"^function esc\(s\).*", h, re.M).group()
js += "\n" + re.search(r"^function botonesPausa\(.*?^}", h, re.M | re.S).group()
for causa, permite_corregir, accion, etiqueta in (
    ("CI en rojo: pruebas=FAILURE", True, "reintentar", "🔧 Corregir con el agente"),
    ("Cuota agotada", False, "reanudar", "▶ Continuar"),
    ("Error de red persistente: GitHub no responde", False, "reanudar", "▶ Continuar"),
):
    recomendada, motivo = D.recomendacion_pausa(D.clasificar(causa), permite_corregir)
    assert recomendada == accion and motivo
    datos = dict(numero=7, reanudar=True, reintentar=permite_corregir,
                 recomendada=recomendada, motivo_recomendacion=motivo)
    salida = subprocess.check_output(
        ["node", "-e", js + '\nconsole.log(botonesPausa("demo", ' + json.dumps(datos) + '));'],
        text=True,
    )
    p = Pausa()
    p.feed(salida)
    p.close()
    assert not p.pila and len(p.botones) == 1 + permite_corregir, salida
    assert f"⭐ {etiqueta}" in salida and motivo in salida, salida
    assert p.botones[0]["class"] == "mini primary" and not p.botones[0]["data-confirmacion"], salida
    if permite_corregir:
        alternativo = p.botones[1]
        assert alternativo["class"] == "mini" and motivo in alternativo["data-confirmacion"], salida
        subprocess.run(["node", "-e", """
const assert = require("node:assert/strict");
const boton = JSON.parse(process.argv[1]);
const pulsar = new Function(boton.onclick).bind({dataset: {confirmacion: boton["data-confirmacion"]}});
let llamadas = 0;
global.reanudar = (proyecto, numero) => {
    assert.deepEqual([proyecto, numero], ["demo", 7]);
    llamadas++;
};
global.confirm = motivo => { assert.equal(motivo, boton["data-confirmacion"]); return false; };
pulsar();
assert.equal(llamadas, 0);
global.confirm = () => true;
pulsar();
assert.equal(llamadas, 1);
""", json.dumps(alternativo)], check=True)
PY
python3 - <<'PY' && ok "HTML del panel bien anidado" || mal "HTML del panel mal anidado (section/div/form)"
from html.parser import HTMLParser
class P(HTMLParser):
    def __init__(s): super().__init__(); s.pila = []
    def handle_starttag(s, t, a):
        if t in ("section", "div", "form"): s.pila.append(t)
    def handle_endtag(s, t):
        if t in ("section", "div", "form"):
            assert s.pila and s.pila.pop() == t, (t, s.getpos())
p = P(); p.feed(open("panel.html", encoding="utf-8").read().split("<script>")[0]); assert not p.pila, p.pila
PY
python3 - <<'PY' && ok "HTML de los ajustes del escalado bien anidado" || mal "HTML de los ajustes del escalado mal anidado (div/label/select)"
import re
from html.parser import HTMLParser
TAGS = ("div", "label", "select", "option", "span")
class P(HTMLParser):
    def __init__(s): super().__init__(); s.pila = []; s.vistos = set()
    def handle_starttag(s, t, a):
        s.vistos.add(t)
        if t in TAGS: s.pila.append(t)
    def handle_endtag(s, t):
        if t in TAGS:
            assert s.pila and s.pila.pop() == t, (t, s.getpos())
h = open("panel.html", encoding="utf-8").read()
cuerpo = re.search(r"function htmlEscalado\(p\) \{(.*?)\n\}", h, re.S).group(1)
opciones = re.search(r"map\(n => `(.*?)`\)", cuerpo, re.S).group(1)
plantilla = re.search(r"return `(.*?)`;", cuerpo, re.S).group(1)
p = P()
for trozo in (opciones, plantilla):
    p.feed(re.sub(r"\$\{[^}]*\}", "", trozo))
assert not p.pila, p.pila
assert {"input", "select", "option", "button", "label"} <= p.vistos, p.vistos
PY
python3 - <<'PY' && ok "HTML del distintivo de la cola bien anidado" || mal "HTML del distintivo de la cola mal anidado (span)"
import re
from html.parser import HTMLParser
VACIOS = {"br", "img", "input", "meta", "hr"}
class P(HTMLParser):
    """Comprueba que todo abre y cierra en orden y anota dentro de qué elementos queda el distintivo."""
    def __init__(s): super().__init__(); s.pila = []; s.dist = []
    def handle_starttag(s, t, a):
        if t in VACIOS: return
        if (dict(a).get("class") or "").split()[:1] == ["dist"]:
            s.dist.append([x for x, _ in s.pila])
        s.pila.append((t, dict(a).get("class") or ""))
    def handle_endtag(s, t):
        if t in VACIOS: return
        assert s.pila and s.pila.pop()[0] == t, (t, s.pila, s.getpos())
def sin_expresiones(txt):
    """Quita los ${…} (también los anidados, con plantillas dentro) dejando solo el HTML fijo."""
    out, i = [], 0
    while i < len(txt):
        if txt.startswith("${", i):
            prof, i = 1, i + 2
            while i < len(txt) and prof:
                prof += {"{": 1, "}": -1}.get(txt[i], 0); i += 1
            assert not prof, "expresión ${ sin cerrar"
        else:
            out.append(txt[i]); i += 1
    return "".join(out)
h = open("panel.html", encoding="utf-8").read()
cuerpo = re.search(r"function htmlDistintivo\(t\) \{(.*?)\n\}", h, re.S).group(1)
plantilla = re.search(r"return `(.*?)`;", cuerpo, re.S).group(1)
p = P(); p.feed(sin_expresiones(plantilla)); p.close()
assert not p.pila and p.dist == [[]], (p.pila, p.dist)  # un único span.dist, sin nada sin cerrar
# La fila de la tarjeta (div.tarj) con el distintivo ya pintado: todo bien anidado y el distintivo como hijo
# directo de div.tarj (no dentro del enlace ni de otro span), una sola vez.
fila = re.search(r'activas\.map\(t => `(<div class="tarj">.*?</div>)`\)', h, re.S).group(1)
assert fila.count("${htmlDistintivo(t)}") == 1, fila
fila = fila.replace("${htmlDistintivo(t)}", plantilla)
p = P(); p.feed(sin_expresiones(fila)); p.close()
assert not p.pila, p.pila
assert p.dist == [["div"]], p.dist
# Y con todos los campos condicionales pintados (dependencias «espera», Siguiente, motivo del distintivo…): cada
# ${cond ? `…` : ""} o ${lista.map(x => `…`)} se sustituye por sus plantillas internas, recursivamente.
def saltar_expr(s, j):
    """s[j:] empieza por «${»: índice justo después de su «}» (las plantillas internas pueden tener llaves)."""
    prof, k = 1, j + 2
    while prof:
        assert k < len(s), "expresión ${ sin cerrar"
        if s[k] == "`":
            k = leer_plantilla(s, k)[1]
            continue
        prof += {"{": 1, "}": -1}.get(s[k], 0)
        k += 1
    return k
def leer_plantilla(s, i):
    """s[i] es «`»: (contenido, índice tras la «`» de cierre)."""
    j = i + 1
    while s[j] != "`":
        j = saltar_expr(s, j) if s.startswith("${", j) else j + 1
    return s[i + 1:j], j + 1
def con_todo(txt):
    out, i = [], 0
    while i < len(txt):
        if txt.startswith("${", i):
            fin = saltar_expr(txt, i)
            cuerpo, k = txt[i + 2:fin - 1], 0
            while k < len(cuerpo):
                if cuerpo[k] == "`":
                    cont, k = leer_plantilla(cuerpo, k)
                    out.append(con_todo(cont))
                else:
                    k += 1
            i = fin
        else:
            out.append(txt[i]); i += 1
    return "".join(out)
class Q(P):
    def __init__(s): super().__init__(); s.clases = set()
    def handle_starttag(s, t, a):
        s.clases.update((dict(a).get("class") or "").split())
        super().handle_starttag(t, a)
p = Q(); p.feed(con_todo(fila)); p.close()
assert not p.pila, p.pila
assert p.dist == [["div"]], p.dist
assert {"espera", "sig-t", "dist"} <= p.clases, p.clases  # de verdad se han pintado los campos condicionales
PY
# solapes.respetar: false → comportamiento anterior: F arranca aunque comparta otro.py con la PR de C.
cp proyectos/demo/config.json "$S.demo-config-solapes.bak"
python3 -c "
import json; c=json.load(open('proyectos/demo/config.json')); c['solapes']={'respetar': False}
json.dump(c, open('proyectos/demo/config.json','w'), indent=2)"
python3 equipo.py demo una-vez > "$S.cola5.log" 2>&1 || true
QF="$QF" python3 - "$(resumen_de "$S.cola5.log")" <<'PY' && ok "solapes.respetar false: comportamiento anterior (F arranca sin esperar)" || { tail -30 "$S.cola5.log"; mal "solapes.respetar false"; }
import json, os, sys
r = json.loads(sys.argv[1])
assert int(os.environ["QF"]) in r.get("revision", []), r
assert not any(k in r for k in ("en_cola_tras_solape", "integradas", "prs_actualizadas", "prs_actualizacion_pedida",
                                "prs_con_conflictos")), r
s = json.load(open(os.environ["FAKE_GH_STATE"]))
p = [p for p in s["projects"].values() if p["title"] == os.environ["TITULO_TABLERO_DEMO"]][0]
todo = [it["fields"] for it in p["items"].values() if it["fields"].get("Estado") == "To Do" and not it["fields"].get("Bloqueo")]
assert todo and all(not (f.get("Siguiente") or "").startswith(("🟢", "🟡")) for f in todo), todo
PY
cp "$S.demo-config-solapes.bak" proyectos/demo/config.json

echo "== 5d. Palabras de normativa por proyecto (mantenimiento.json + variable NORMATIVA_PALABRAS)"
MANT_DIR="$ORIG/repo-plantilla/.equipo-ia" python3 - <<'PY' || FALLOS=$((FALLOS + 1))
import datetime as dt, json, os, sys
os.environ.pop("NORMATIVA_PALABRAS", None)
os.environ["EQUIPO_IA_HOY"] = "2026-01-15"
sys.path.insert(0, os.environ["MANT_DIR"])
import mantenimiento as M
fallos = 0
def check(cond, msg, detalle=""):
    global fallos
    print(("OK    " if cond else "FALLO ") + msg + ("" if cond else f" — {detalle}"))
    fallos += 0 if cond else 1
fuente = next(f for f in M.CONFIG["normativa"]["fuentes"] if f["tipo"] == "boe-sumario")
base = fuente["palabras"]
check(M.palabras_normativa(base) == base, "sin la variable: exactamente las palabras de mantenimiento.json",
      M.palabras_normativa(base))
check(M.palabras_normativa(base, "  ,  ") == base, "variable vacía o solo comas: sin cambios")
os.environ["NORMATIVA_PALABRAS"] = " servicios de pago,IRPF , entidades de crédito, irpf, Protección de Datos ,, "
mezcla = M.palabras_normativa(base)
check(mezcla == base + ["servicios de pago", "IRPF", "entidades de crédito"],
      "con la variable: se añaden sin duplicados (mayúsculas/tildes) e ignorando espacios", mezcla)
# La búsqueda usa la mezcla: un sumario BOE simulado con un título que solo casa con IRPF.
sumario = {"data": {"sumario": {"diario": [{"seccion": [{"item": [
    {"identificador": "BOE-A-2026-0001", "titulo": "Orden por la que se modifica el modelo del IRPF",
     "url_html": "https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-0001"},
    {"identificador": "BOE-A-2026-0002", "titulo": "Resolución sobre pesca de bajura"}]}]}]}}}
M.http_json = lambda url, timeout=30: sumario
M.CONFIG["normativa"]["fuentes"] = [dict(fuente, dias=1)]
h = M.fuente_normativa(None)
check(len(h) == 1 and h[0]["clave"].endswith("BOE-A-2026-0001") and "coincide con: IRPF" in h[0]["evidencia"],
      "la búsqueda del BOE usa las palabras de la variable", h)
del os.environ["NORMATIVA_PALABRAS"]
check(M.fuente_normativa(None) == [], "sin la variable, ese título no genera hallazgo")
sys.exit(fallos)
PY

echo "== 5e. Documentación: README corto, páginas de docs/ y enlaces relativos (archivos y anclas)"
DOCS_RAIZ="$ORIG" python3 - <<'PY' || FALLOS=$((FALLOS + 1))
import os, re, sys
from pathlib import Path
from urllib.parse import unquote
raiz = Path(os.environ["DOCS_RAIZ"])
fallos = 0
def check(cond, msg):
    global fallos
    print(("OK    " if cond else "FALLO ") + msg)
    fallos += 0 if cond else 1
def sin_bloques(texto):  # quita los bloques ``` / ~~~: sus «#» no son títulos ni sus [x](y) enlaces
    return re.sub(r"^ {0,3}(```|~~~).*?^ {0,3}\1[^\n]*$", "", texto, flags=re.M | re.S)
def sin_codigo(texto):  # además quita el código en línea (ejemplos de enlace, no enlaces)
    return re.sub(r"`[^`\n]*`", "", sin_bloques(texto))
def slug(titulo):  # ancla de GitHub: minúsculas, sin puntuación (salvo - y _), espacios → guiones
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", titulo.strip().lower())
    return re.sub(r"[^\w\- ]", "", t).replace(" ", "-")
def anclas(ruta):
    vistas, res = {}, set()
    for linea in sin_bloques(ruta.read_text(encoding="utf-8")).splitlines():  # GitHub conserva el `código` del título
        m = re.match(r"^#{1,6}\s+(.+?)\s*#*\s*$", linea)
        if m:
            s = slug(m.group(1).replace("`", ""))
            n = vistas.get(s, 0); vistas[s] = n + 1
            res.add(s if n == 0 else f"{s}-{n}")
    return res
paginas = ["guia-uso", "instalacion", "panel", "tablero", "ci-y-pruebas", "mantenimiento",
           "agentes-y-lecciones", "arquitectura", "limitaciones"]
docs = sorted((raiz / "docs").glob("*.md"))
for p in ["README"] + paginas:
    check((raiz / "docs" / f"{p}.md").is_file(), f"docs/{p}.md existe")
readme = (raiz / "README.md").read_text(encoding="utf-8")
check(len(readme.splitlines()) <= 60, f"README raíz corto ({len(readme.splitlines())} líneas, máximo 60)")
for p in ["README"] + paginas:
    check(f"](docs/{p}.md)" in readme, f"el README raíz enlaza docs/{p}.md")
indice = (raiz / "docs" / "README.md").read_text(encoding="utf-8") if (raiz / "docs" / "README.md").is_file() else ""
for p in paginas:
    check(f"]({p}.md)" in indice, f"el índice docs/README.md enlaza {p}.md")
for d in docs:
    if d.name == "README.md":
        continue
    lineas = [l for l in d.read_text(encoding="utf-8").splitlines() if l.strip()]
    check(len(lineas) >= 2 and lineas[0].startswith("# ") and "](README.md)" in lineas[1],
          f"docs/{d.name}: empieza con título y enlace de vuelta al índice")
arq = (raiz / "docs" / "arquitectura.md")
check(arq.is_file() and re.search(r"^```mermaid\n(flowchart|graph) ", arq.read_text(encoding="utf-8"), re.M),
      "docs/arquitectura.md incluye un diagrama Mermaid")
cache, rotos, total = {}, [], 0
for origen in [raiz / "README.md"] + docs:
    texto = sin_codigo(origen.read_text(encoding="utf-8"))
    for destino in re.findall(r"!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)", texto):
        if re.match(r"^[a-z][a-z0-9+.-]*:", destino, re.I):  # http:, https:, mailto:… no son relativos
            continue
        total += 1
        ruta, _, ancla = destino.partition("#")
        archivo = (origen.parent / unquote(ruta)).resolve() if ruta else origen
        nombre = f"{origen.relative_to(raiz)} → {destino}"
        if not archivo.exists():
            rotos.append(f"{nombre} (no existe el archivo)")
        elif ancla:
            if archivo.suffix != ".md" or archivo.is_dir():
                rotos.append(f"{nombre} (ancla en algo que no es Markdown)")
                continue
            if archivo not in cache:
                cache[archivo] = anclas(archivo)
            if unquote(ancla).lower() not in cache[archivo]:
                rotos.append(f"{nombre} (no existe el ancla)")
for r in rotos:
    print("      roto:", r)
check(total > 0 and not rotos, f"enlaces relativos entre README.md y docs/*.md ({total} revisados, {len(rotos)} rotos)")
sys.exit(1 if fallos else 0)
PY

