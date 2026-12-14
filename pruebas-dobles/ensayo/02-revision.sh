# Grupo 2 del ensayo: revisión entre agentes y criterio de revisión (secciones 4 quinquies y 4 quinquies bis).

echo "== 4 quinquies. Revisión entre agentes: rondas, corrección, escalado al senior, rondas agotadas y antes_de_pr"

N=$(nueva_rev rev-ok local ok ci)
python3 equipo.py demo una-vez > "$S.rev-ok.log" 2>&1 || true
comprobar_rev "$N" "aprobada en 2 rondas, registradas en la PR (comentarios y descripción)" <<'PY' || cat "$S.rev-ok.log"
from revlib import *
assert campos["Estado"] == "Testing / Review", campos
assert len(com) == 2 and "Revisión 1/2 · revisor: claude" in com[0] and "Revisión 2/2 · revisor: claude" in com[1], com
b = pr["body"]
assert b.count("### Revisión entre agentes") == 1 and "aprobada** tras 2 rondas" in b and "Revisión 2/2 · revisor: claude" in b, b
assert not pr["draft"], "la PR sigue en borrador"
p = open(f"proyectos/demo/estado/prompts/issue-{n}-revision-1.md", encoding="utf-8").read()
for x in ("existe docs/rev-ok.md", "Hecho por el equipo", "CI del proyecto en verde", "LECCIONES del autor (local)", "SOLO LECTURA"):
    assert x in p, (x, p)
PY

N=$(nueva_rev rev-corrige local corrige ci)
export LECCIONES_ANTES=$(python3 -c 'from pathlib import Path; p = Path("lecciones/local.md"); print(p.read_bytes().hex() if p.exists() else "ausente")')
python3 equipo.py demo una-vez > "$S.rev-corrige.log" 2>&1 || true
comprobar_rev "$N" "bloqueante en la ronda 1 → corrige el autor, CI otra vez y ronda 2 aprobada" <<'PY' || cat "$S.rev-corrige.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and issue["labels"] == ["agent:local"], (campos, issue["labels"])
assert len(com) == 2 and "1 bloqueante(s)" in com[0] and "aprobada" in com[1], com
assert "@oscar" not in com[0] and "#1" not in com[0], "el texto del revisor avisa a alguien o enlaza issues: " + com[0]
p = open(f"proyectos/demo/estado/prompts/issue-{n}-correccion-1.md", encoding="utf-8").read()
assert "Falta la explicación (corrige, ronda 1)" in p and "=== TAREA" in p, p
assert "Corregido" in open(f"proyectos/demo/worktrees/issue-{n}/docs/rev-corrige.md", encoding="utf-8").read()
PY
grep -c "CI en verde" "$S.rev-corrige.log" | grep -qx 2 && ok "la CI se repite tras la corrección" || mal "la CI no se repitió"
comprobar_rev "$N" "el hallazgo corregido se archiva como candidata y la lección queda intacta" <<'PY' || true
from revlib import *
t = "docs/rev-corrige.md: Falta la explicación (corrige, ronda 1)"
from pathlib import Path
p = Path("lecciones/local.md")
assert (p.read_bytes().hex() if p.exists() else "ausente") == os.environ["LECCIONES_ANTES"]
assert t in candidatas("local"), candidatas("local")
assert not Path("estado/lecciones/local.md").exists()
assert not Path(".opencode/skills/equipo-lecciones-local/SKILL.md").exists()
PY

N=$(nueva_rev rev-escala local escala ci)
python3 equipo.py demo una-vez > "$S.rev-escala.log" 2>&1 || true
comprobar_rev "$N" "bloqueantes tras la ronda 2 → escala al senior sobre la misma rama, con el historial" <<'PY' || cat "$S.rev-escala.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and issue["labels"] == ["agent:claude"], (campos, issue["labels"])
assert len(prs) == 1 and pr["head"] == f"agente/local/issue-{n}", prs
assert len(com) == 3 and "Revisión 3/3" in com[2] and "autor: claude" in com[2] and "aprobada" in com[2], com
assert any("pasa a `claude`" in c and "tras la revisión 2" in c and "Revisión 1/2" in c for c in issue["comments"]), issue["comments"]
p = open(f"proyectos/demo/estado/prompts/issue-{n}-correccion-2.md", encoding="utf-8").read()
assert "ha escalado a ti" in p and "Revisión 1/2" in p and "Falta la explicación (escala, ronda 2)" in p, p
assert "Escalada de `local` a `claude`" in pr["body"], pr["body"]
assert "(escala, ronda 1)" in candidatas("local") and "(escala, ronda" not in candidatas("claude")
PY
comprobar_rev "$N" "el senior delega una subtarea al junior (issue hija sin autorizar)" <<'PY' || true
from revlib import *
h = [i for i in s["issues"].values() if i["title"] == "Subtarea delegada al junior"]
assert len(h) == 1 and h[0]["labels"] == ["agent:local"] and f"### Dependencias\n\n#{n}" in h[0]["body"], h
assert not [it for it in tablero["items"].values() if it.get("issue") == f"oscar/demo-app#{h[0]['number']}"], "autorizada sin Óscar"
PY
python3 equipo.py demo reanudar "$N" --desde revision-agentes > /dev/null
python3 equipo.py demo una-vez > "$S.rev-escala2.log" 2>&1 || true
comprobar_rev "$N" "tras escalar, la tarea se reanuda con el senior (la etiqueta manda sobre el campo Agente)" <<'PY' || cat "$S.rev-escala2.log"
from revlib import *
assert "no coincide con la etiqueta" not in (campos.get("Bloqueo") or ""), campos
assert len(com) > 3 and "autor: claude" in com[3], com
PY

N=$(nueva_rev rev-agota claude agota ci)
python3 equipo.py demo una-vez > "$S.rev-agota.log" 2>&1 || true
comprobar_rev "$N" "rondas agotadas con el senior → Bloqueo con el resumen de hallazgos" <<'PY' || cat "$S.rev-agota.log"
from revlib import *
b = campos.get("Bloqueo") or ""
assert campos["Estado"] == "To Do" and "3 rondas agotadas" in b and "Falta la explicación (agota, ronda 3)" in b, campos
assert f"reanudar {n} --desde agente" in b and len(com) == 3 and pr["draft"], (b, com)
assert "(agota" not in candidatas("claude"), "candidata de un hallazgo sin corregir"
# #58: el coordinador publica en la issue el diagnóstico con su árbol de soluciones al agotar las rondas
d = [c for c in issue["comments"] if "**Diagnóstico: Rondas de revisión agotadas**" in c]
assert len(d) == 1 and "· @oscar" in d[0], issue["comments"]
for x in ("- ⭐ **A. Otra vuelta con el agente** (recomendada)", "↳ si vuelve a agotar las rondas, pasa a B",
          "**B. Aceptar el código tal cual**", "↳ si algún hallazgo es grave, pasa a C", "**C. Replantear la tarea**"):
    assert x in d[0], (x, d[0])
PY
python3 equipo.py demo reanudar "$N" > /dev/null
python3 equipo.py demo una-vez > "$S.rev-agota2.log" 2>&1 || true
comprobar_rev "$N" "rondas agotadas por segunda vez: Bloqueo sin «Reintentar con el agente» y con las tres opciones" <<'PY' || cat "$S.rev-agota2.log"
from revlib import *
import panel as P
b = campos.get("Bloqueo") or ""
assert campos["Estado"] == "To Do" and "rondas agotadas por 2.ª vez" in b and "Falta la explicación (agota, ronda 3)" in b, campos
assert f"reanudar {n} --desde agente" not in b and "1)" in b and "2)" in b and "3)" in b, b
assert f"reanudar {n} --aceptar-revision" in b and "revision:laxa" in b, b
assert P.sin_reintento(b), b
assert len(com) == 6, com   # 3 rondas en cada ciclo, sin más
# #58: segundo diagnóstico (causa nueva): solo A y B, y cada «pasa a» apunta a una opción que existe
d = [c for c in issue["comments"] if "**Diagnóstico: Rondas de revisión agotadas**" in c]
assert len(d) == 2 and "Ya pasó otra vez" in d[1], issue["comments"]
for x in ("- ⭐ **A. Aceptar el código tal cual** (recomendada)", "↳ si algún hallazgo es grave, pasa a B",
          "**B. Replantear la tarea**"):
    assert x in d[1], (x, d[1])
assert "**C." not in d[1] and "pasa a C" not in d[1] and "Otra vuelta con el agente" not in d[1], d[1]
PY
python3 equipo.py demo reanudar "$N" --aceptar-revision > /dev/null
python3 equipo.py demo una-vez > "$S.rev-agota3.log" 2>&1 || true
comprobar_rev "$N" "--aceptar-revision: Óscar acepta el código tal cual y pasa a Testing / Review sin más rondas" <<'PY' || cat "$S.rev-agota3.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and not campos.get("Bloqueo"), campos
assert len(com) == 6 and "aceptada por Óscar" in pr["body"] and not pr["draft"], (com, pr["body"])
PY

for GUION in edita intenta ilegible; do
  N=$(nueva_rev "rev-$GUION" local "$GUION" ci)
  python3 equipo.py demo una-vez > "$S.rev-$GUION.log" 2>&1 || true
  comprobar_rev "$N" "revisor que $GUION: la ronda no cuenta y se repite" <<'PY' || cat "$S.rev-$GUION.log"
from revlib import *
assert campos["Estado"] == "Testing / Review", campos
assert len(com) == 3 and "no cuenta" in com[0] and "Revisión 1/2" in com[1] and "Revisión 2/2" in com[2], com
wt = f"proyectos/demo/worktrees/issue-{n}"
assert not os.path.exists(wt + "/escrito-por-el-revisor.txt")
assert not any("Cambiado por el revisor" in open(f"{wt}/docs/{f}", encoding="utf-8").read() for f in os.listdir(wt + "/docs"))
PY
done

echo "== 4 quinquies bis. Criterio de revisión (#53): bloquean solo fallos reales; los menores, a una tarjeta de flecos"
python3 - <<'PY' && ok "criterio por defecto normal con flecos; estricto sin flecos salvo que se pidan; valores raros → normal" || mal "criterio: valores por defecto"
import coordinador as C
assert C.REVISION_DEFECTO["criterio"] == "normal" and "tarjeta_flecos" not in C.REVISION_DEFECTO
import json
# El ejemplo no fija tarjeta_flecos: va a equipo.json y se impondría a un proyecto con criterio estricto.
assert "tarjeta_flecos" not in json.load(open("config.example.json"))["revision"]
assert C.normalizar_criterio(" Estricto ") == "estricto" and C.normalizar_criterio("laxo") == "normal"
assert C.normalizar_criterio(None) == "normal"
h = [{"gravedad": "bloqueante", "archivo": "a.py", "detalle": "x"},
     {"gravedad": "bloqueante", "archivo": "./b.py:12", "detalle": "y", "como_reproducir": "z", "relacion": "nuevo"},
     {"gravedad": "bloqueante", "archivo": "c.py", "detalle": "w", "como_reproducir": "z", "relacion": "regresion"},
     {"gravedad": "bloqueante", "archivo": "d.py", "detalle": "v", "como_reproducir": "z", "relacion": "regresion"},
     {"gravedad": "bloqueante", "archivo": "(pruebas)", "detalle": "rojo", "origen": "pruebas"},
     {"gravedad": "bloqueante", "archivo": "b.py", "detalle": "u", "como_reproducir": "z", "relacion": "pendiente"},
     {"gravedad": "bloqueante", "archivo": "b.py", "detalle": "t", "como_reproducir": "z"},
     {"gravedad": "bloqueante", "archivo": "e.py", "detalle": "s", "como_reproducir": "z", "relacion": "pendiente"}]
import copy
# b.py tiene un bloqueante de la ronda 1: su pendiente declarado bloquea; uno «nuevo» o sin relación en b.py, no.
# Las regresiones bloquean en cualquier archivo (c.py y d.py); un «pendiente» de un archivo sin bloqueante previo, no.
r = C.aplicar_criterio(copy.deepcopy(h), "normal", "regresiones", {"b.py"})
assert [x["gravedad"] for x in r] == ["menor", "menor", "bloqueante", "bloqueante", "bloqueante", "bloqueante", "menor",
                                      "menor"], r
assert r[0]["rebajado"] == C.REBAJA_SIN_REPRO and r[1]["rebajado"] == C.REBAJA_NUEVO, r
assert r[6]["rebajado"] == C.REBAJA_SIN_RELACION and r[7]["rebajado"] == C.REBAJA_NUEVO, r
r = C.aplicar_criterio(copy.deepcopy(h), "normal", "cambios", set())
assert [x["gravedad"] for x in r] == ["menor"] + ["bloqueante"] * 7, r
assert C.aplicar_criterio(copy.deepcopy(h), "estricto", "regresiones", set()) == h
# Tarjeta de flecos con muchos menores: están TODOS (31 cortos y 120 largos), sin pasar del límite de GitHub.
import types
for cuantos, largo in ((31, 50), (120, 2000)):
    hs = [{"gravedad": "menor", "archivo": f"a{i}.py", "detalle": f"fleco-{i:03d} " + "x" * largo} for i in range(cuantos)]
    tiempos = {"revision": {"completa_sha": "s", "rondas": [{"autor": "local", "hallazgos": hs}]}, "revision_meta": {}}
    creadas = []
    stub = types.SimpleNamespace(
        cfg={"revision": {"tarjeta_flecos": True}, "agentes": {"local": {"etiqueta": "agent:local"}}},
        _tiempos=lambda con, n: tiempos, _guardar_meta=lambda con, n, **k: None, cola=None,
        gh=types.SimpleNamespace(crear_issue=lambda t, e, b: creadas.append(b) or 99))
    assert C.Procesador.tarjeta_flecos(stub, None, 7, "t", {"archivos": ["*.py"], "prueba": "true"},
                                       {"pr_numero": 8, "rama_base": "main"}) == 99
    b = creadas[0]
    assert len(b) <= 65536 and all(f"fleco-{i:03d}" in b for i in range(cuantos)), (cuantos, len(b))
    assert f"{cuantos} hallazgo(s) menor(es)" in b, b[:300]
v = C.extraer_veredicto('{"veredicto": "cambios", "hallazgos": [{"gravedad": "bloqueante", "archivo": "a", '
                        '"detalle": "d", "como_reproducir": ["paso 1", "paso 2"], "relacion": "Regresión"}]}')
assert v["hallazgos"][0]["como_reproducir"] == "paso 1 · paso 2" and v["hallazgos"][0]["relacion"] == "regresion", v
p = C.prompt_revisor(1, "t", {"objetivo": "", "archivos": ["a"], "criterios": ""}, "local", 1, 2, "cambios", "", "", {}, 2)
assert "como_reproducir" in p and "SOLO si es un fallo real" in p and "relacion" not in p, p
p2 = C.prompt_revisor(1, "t", {"objetivo": "", "archivos": ["a"], "criterios": ""}, "local", 2, 2, "regresiones", "", "", {}, 2)
assert '"relacion": "pendiente" | "regresion" | "nuevo"' in p2, p2
pe = C.prompt_revisor(1, "t", {"objetivo": "", "archivos": ["a"], "criterios": ""}, "local", 2, 2, "regresiones", "", "",
                      {}, 2, "estricto")
assert "como_reproducir" not in pe and "deja sin\nprobar lo que la tarea exige" in pe, pe
PY

ESTD="$S.estandares-revision" python3 - <<'PY' && ok "estándares en la revisión (#97): reglas en el prompt y NOM-02 menor salvo en bloquea:" || mal "estándares en la revisión"
import copy, json, os, subprocess, sys, types
from pathlib import Path
import coordinador as C
base = Path(os.environ["ESTD"])
REGLAS = "## NOM-01\n\nNombres descriptivos.\n\n## NOM-02\n\nFunciones en snake_case.\n\nbloquea:\n"
def proyecto(nombre, bloquea):
    wt = base / nombre
    (wt / ".equipo-ia" / "estandares").mkdir(parents=True)
    (wt / ".equipo-ia" / "estandares" / "nombres.md").write_text(REGLAS + "".join(f"- {i}\n" for i in bloquea))
    return wt
sin_nom02, con_nom02, sin = proyecto("sin-nom02", ["NOM-01"]), proyecto("con-nom02", ["NOM-01", "NOM-02"]), base / "sin"
sin.mkdir()
assert C.estandares_revision(sin) is None
assert C.estandares_revision(sin_nom02) == ({"NOM-01": "Nombres descriptivos.", "NOM-02": "Funciones en snake_case."},
                                            {"NOM-01"}), C.estandares_revision(sin_nom02)
datos = {"objetivo": "Revisa con estándares [CODEX:nom02]", "archivos": ["app.py"], "criterios": "- existe app.py"}
C.secrets.token_hex = lambda k=4: "marca000"  # prompts comparables
cfg = {"agentes": {"codex": {"proveedor": "codex"}}}
env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "OPENAI_")) and k != "CODEX_API_KEY"}
env["FAKE_GH_STATE"] = str(base / "estado")
def ronda(wt, criterio="normal"):
    """Prompt del revisor, fake_codex como revisor y clasificación del coordinador."""
    est = C.estandares_revision(wt)
    prompt = C.prompt_revisor(97, "t", datos, "local", 1, 2, "cambios", "", "", {}, 2, criterio, est)
    r = subprocess.run([sys.executable, "pruebas-dobles/fake_codex.py", "exec", "--sandbox", "read-only", "--json", "-"],
                       input=prompt, capture_output=True, text=True, cwd=os.getcwd(), env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    v = C.extraer_veredicto(C.texto_de_agente(cfg, "codex", r))
    assert v and v["hallazgos"][0]["regla"] == "NOM-02" and v["hallazgos"][0]["gravedad"] == "bloqueante", v
    stub = types.SimpleNamespace()
    hs = C.Procesador._criterio(stub, wt, {}, criterio, "cambios", "sha", v["hallazgos"], 1,
                                C.lista_criterios(datos["criterios"]), est)
    return prompt, hs
# 1) El prompt lleva las reglas con su ID, qué reglas bloquean y cómo citarlas en `regla`.
p, hs = ronda(sin_nom02)
assert "## NOM-01 (bloquea)" in p and "## NOM-02\n\nFunciones en snake_case." in p, p
assert "Reglas que bloquean (`bloquea:`): NOM-01\n" in p and "campo `regla`" in p, p
# 2) NOM-02 fuera de bloquea: → menor, rebajado y visible en el resumen de la ronda.
assert hs[0]["gravedad"] == "menor" and hs[0]["rebajado"] == C.rebaja_regla("NOM-02"), hs
texto = C.texto_ronda({"n": 1, "tipo": "cambios", "revisor": "codex", "autor": "local", "sha": "0" * 10,
                       "hallazgos": hs}, 2)
assert "aprobada" in texto and "1 rebajado(s)" in texto and "cuenta como menor: cita la regla NOM-02" in texto, texto
# 3) NOM-02 en bloquea: → sigue bloqueante (también en la revisión laxa, como un criterio citado).
p, hs = ronda(con_nom02)
assert "Reglas que bloquean (`bloquea:`): NOM-01, NOM-02\n" in p and "## NOM-02 (bloquea)" in p, p
assert hs[0]["gravedad"] == "bloqueante" and "rebajado" not in hs[0], hs
assert ronda(con_nom02, "laxa")[1][0]["gravedad"] == "bloqueante"
assert ronda(sin_nom02, "laxa")[1][0]["rebajado"] == C.rebaja_regla("NOM-02")
# 3b) Estricto: NOM-02 fuera de bloquea: también se rebaja y la ronda se aprueba pese al «cambios» de Codex; dentro,
# sigue bloqueante y se conserva el veredicto del revisor.
p, hs = ronda(sin_nom02, "estricto")
assert hs[0]["gravedad"] == "menor" and hs[0]["rebajado"] == C.rebaja_regla("NOM-02"), hs
assert C.veredicto_final("cambios", "estricto", False, hs) == "aprobada"
p, hs = ronda(con_nom02, "estricto")
assert hs[0]["gravedad"] == "bloqueante" and C.veredicto_final("cambios", "estricto", False, hs) == "cambios", hs
assert C.veredicto_final("cambios", "estricto", False, [{"gravedad": "menor"}]) == "cambios"  # estricto sin reglas
# 3c) Regla de bloquea: en una ronda de regresiones (relacion "nuevo", archivo sin bloqueantes previos) y en la ronda 3
# sin criterio citado: conserva la gravedad del revisor.
est_con = C.estandares_revision(con_nom02)
reg = {"gravedad": "bloqueante", "archivo": "otro.py", "detalle": "d", "como_reproducir": "p", "regla": "NOM-02",
       "relacion": "nuevo"}
assert C.aplicar_criterio([dict(reg)], "normal", "regresiones", set(), 2, [], est_con)[0]["gravedad"] == "bloqueante"
assert C.aplicar_criterio([dict(reg)], "normal", "regresiones", set(), 3, [], est_con)[0]["gravedad"] == "bloqueante"
assert C.aplicar_criterio([dict(reg)], "normal", "regresiones", set(), 2, [])[0]["rebajado"] == C.REBAJA_NUEVO
# 3d) Un ID bien formado que no es de ninguna regla del proyecto se ignora: el fallo real sigue bloqueando.
falso = {"gravedad": "bloqueante", "archivo": "app.py", "detalle": "incumple el criterio 1", "como_reproducir": "p",
         "criterio": "1", "regla": "NOM-20"}
for crit in ("normal", "estricto"):
    r = C.aplicar_criterio([dict(falso)], crit, "cambios", set(), 1, ["existe app.py"], C.estandares_revision(sin_nom02))
    assert r[0]["gravedad"] == "bloqueante" and "rebajado" not in r[0], (crit, r)
# 4) Sin estándares: prompt y clasificación idénticos a los de antes (el campo `regla` se ignora).
p0 = C.prompt_revisor(97, "t", datos, "local", 1, 2, "cambios", "", "", {}, 2)
assert C.prompt_revisor(97, "t", datos, "local", 1, 2, "cambios", "", "", {}, 2, "normal", None) == p0
assert "marca000 ESTÁNDARES" not in p0 and "campo `regla`" not in p0, p0
h = [{"gravedad": "bloqueante", "archivo": "app.py", "detalle": "d", "como_reproducir": "p", "regla": "NOM-02"}]
sin_regla = [{k: v for k, v in h[0].items() if k != "regla"}]
assert C.aplicar_criterio(copy.deepcopy(h), "normal", "cambios", set(), 1, [], None)[0]["gravedad"] == "bloqueante"
assert C.aplicar_criterio(copy.deepcopy(sin_regla), "normal", "cambios", set()) == sin_regla
# Un ID mal formado no se toma como regla.
v = C.extraer_veredicto('{"veredicto": "cambios", "hallazgos": [{"gravedad": "bloqueante", "archivo": "a", '
                        '"detalle": "d", "regla": "nom-2"}, {"gravedad": "menor", "archivo": "a", "detalle": "e", '
                        '"regla": " `nom-02` "}]}')
assert "regla" not in v["hallazgos"][0] and v["hallazgos"][1]["regla"] == "NOM-02", v
PY

python3 - <<'PY' && ok "revisión que converge (#71): carreras y transitorios menores, ronda 3 solo por criterios, laxa y crecimiento" || mal "revisión que converge: reglas"
import copy, json
import coordinador as C
import panel as P
assert C.normalizar_criterio(" Laxa ") == "laxa" and C.REVISION_DEFECTO["crecimiento_max"] == 50
assert json.load(open("config.example.json"))["revision"]["crecimiento_max"] == 50
crit = C.lista_criterios("- existe docs/a.md\n- [ ] el panel muestra la fecha\n2) `revision:laxa` relaja la revisión\n")
assert crit == ["existe docs/a.md", "el panel muestra la fecha", "revision:laxa relaja la revisión"], crit
def b(**k):
    h = {"gravedad": "bloqueante", "archivo": "a.py", "detalle": "falla", "como_reproducir": "pasos"}
    h.update(k)  # los argumentos sustituyen a los valores por defecto
    return h
# 1) Carreras y fallos transitorios con como_reproducir: menores con la nota, en cualquier ronda y criterio no estricto.
carreras = [b(detalle="Otro proceso puede escribir entre la lectura y la escritura"),
            b(como_reproducir="Haz que el coordinador mueva la tarjeta justo entre la última lectura y t.mover"),
            b(detalle="Un fallo transitorio de GitHub deja la PR sin actualizar"),
            b(detalle="Condición de carrera al guardar"), b(detalle="Si se interrumpe a mitad del ciclo, se pierde")]
for tipo, n in (("cambios", 1), ("regresiones", 2)):
    r = C.aplicar_criterio(copy.deepcopy(carreras), "normal", tipo, {"a.py"}, n, crit)
    assert all(x["gravedad"] == "menor" and x["rebajado"].startswith(C.REBAJA_CARRERA + " (patrón: «") for x in r), r
assert C.aplicar_criterio(copy.deepcopy(carreras), "estricto", "cambios", set(), 1, crit) == carreras
assert "carrera" in C.linea_hallazgo(C.aplicar_criterio([carreras[0]], "normal", "cambios", set())[0])
assert not C.es_carrera(b(detalle="El título no explica qué hace"))
# «carrera» con otro significado no es una carrera entre procesos: el criterio incumplido sigue bloqueando (laxa).
prof = b(detalle="La carrera profesional se pierde al guardar y volver a abrir el formulario", clase="criterio",
         criterio="El formulario guarda la carrera profesional",
         como_reproducir="Rellena la carrera profesional, guarda y vuelve a abrir el formulario: está vacía")
assert not C.es_carrera(prof), prof
r = C.aplicar_criterio([dict(prof)], "laxa", "cambios", set(), 1,
                       C.lista_criterios("- El formulario guarda la carrera profesional"))
assert r[0]["gravedad"] == "bloqueante" and "rebajado" not in r[0], r
# «justo antes de guardar» con un solo usuario no es una carrera: el criterio incumplido sigue bloqueando (laxa).
res = b(detalle="No aparece el resumen", clase="criterio", criterio="El formulario muestra un resumen antes de guardar",
        como_reproducir="Rellena el formulario y pulsa Continuar: justo antes de guardar no aparece el resumen")
assert not C.es_carrera(res), res
r = C.aplicar_criterio([dict(res)], "laxa", "cambios", set(), 1,
                       C.lista_criterios("- El formulario muestra un resumen antes de guardar"))
assert r[0]["gravedad"] == "bloqueante" and "rebajado" not in r[0], r
# #75: «entre», «justo» o «mientras» sin otro actor no son una carrera: el criterio citado sigue bloqueando.
pasos = b(detalle="No aparece el resumen entre los pasos 2 y 3 ni entre dos pasos cualesquiera", clase="criterio",
          criterio="El asistente muestra un resumen entre los pasos 2 y 3",
          como_reproducir="Abre el asistente y completa el paso 2: justo entre el paso 2 y el 3 no aparece el resumen; "
                          "mientras rellenas el paso 3 tampoco, ni justo antes de terminar")
assert not C.es_carrera(pasos), C.motivo_carrera(pasos)
crit_pasos = C.lista_criterios("- El asistente muestra un resumen entre los pasos 2 y 3")
for criterio, tipo, n in (("normal", "cambios", 1), ("normal", "regresiones", 3), ("laxa", "cambios", 1)):
    r = C.aplicar_criterio([dict(pasos, relacion="pendiente")], criterio, tipo, {"a.py"}, n, crit_pasos)
    assert r[0]["gravedad"] == "bloqueante" and "rebajado" not in r[0], (criterio, tipo, r)
# «haz que el asistente…» no nombra a otro actor: «justo antes» sigue sin bastar para rebajar.
asis = dict(pasos, como_reproducir="Completa el paso 2, justo antes de avanzar al 3, y haz que el asistente muestre "
                                   "el resumen pulsando Vista previa. El resumen no aparece")
assert not C.es_carrera(asis), C.motivo_carrera(asis)
r = C.aplicar_criterio([dict(asis)], "normal", "cambios", set(), 1, crit_pasos)
assert r[0]["gravedad"] == "bloqueante" and "rebajado" not in r[0], r
assert C.motivo_carrera(b(detalle="Haz que el panel guarde justo antes de que termine el ciclo")), "actor nombrado"
# Con otro actor, la misma palabra sí delata la carrera: se rebaja con la nota y el patrón.
tarjeta = b(como_reproducir="Haz que el coordinador mueva la tarjeta justo entre la lectura y la escritura del workflow")
r = C.aplicar_criterio([tarjeta], "normal", "cambios", set(), 1, crit)
assert r[0]["gravedad"] == "menor" and r[0]["rebajado"].startswith(C.REBAJA_CARRERA + " (patrón: «"), r
assert "«entre la lectura y»" in r[0]["rebajado"], r
assert C.es_carrera(b(detalle="Si alguien cambia la etiqueta mientras se aplica el agente, se pierde"))
# Fallos provocados de un servicio externo: transitorios.
gh = b(como_reproducir="Haz fallar dos veces la consulta a GitHub")
r = C.aplicar_criterio([gh], "normal", "cambios", set(), 1, crit)
assert r[0]["gravedad"] == "menor" and "Haz fallar" in r[0]["rebajado"], r
# 2) Ronda 3: solo bloquea lo que cita un criterio (por texto, fragmento o número); la intensiva, no.
r3 = [b(relacion="pendiente"), b(relacion="pendiente", criterio="existe docs/a.md"),
      b(relacion="pendiente", criterio="2"), b(relacion="pendiente", criterio="criterio 7"),
      b(relacion="pendiente", criterio="el panel muestra"), b(relacion="pendiente", criterio="otro criterio inventado")]
r = C.aplicar_criterio(copy.deepcopy(r3), "normal", "regresiones", {"a.py"}, 3, crit)
assert [x["gravedad"] for x in r] == ["menor", "bloqueante", "bloqueante", "menor", "bloqueante", "menor"], r
assert r[0]["rebajado"] == C.REBAJA_RONDA3, r
r = C.aplicar_criterio(copy.deepcopy(r3), "normal", "regresiones", {"a.py"}, 2, crit)
assert all(x["gravedad"] == "bloqueante" for x in r), r                      # en la ronda 2 todavía no
assert C.aplicar_criterio([b()], "normal", "intensiva", set(), 3, crit)[0]["gravedad"] == "bloqueante"
# 3) Laxa: solo criterios citados y seguridad (también por la etiqueta revision:laxa de la issue).
lx = [b(clase="uso"), b(clase="criterio", criterio="existe docs/a.md"), b(clase="seguridad"), b(clase="criterio")]
r = C.aplicar_criterio(copy.deepcopy(lx), "laxa", "cambios", set(), 1, crit)
assert [x["gravedad"] for x in r] == ["menor", "bloqueante", "bloqueante", "menor"], r
assert r[0]["rebajado"] == C.REBAJA_LAXA, r
assert C.aplicar_criterio(copy.deepcopy(lx), "normal", "cambios", set(), 1, crit)[0]["gravedad"] == "bloqueante"
cfg = {"revision": {"criterio": "normal"}}
assert C.criterio_de_tarea(cfg, {"etiquetas": ["agent:local", "revision:laxa"]}) == "laxa"
assert C.criterio_de_tarea(cfg, {"etiquetas": ["agent:local"]}) == "normal" and C.criterio_de_tarea(cfg, {}) == "normal"
v = C.extraer_veredicto('{"veredicto": "cambios", "hallazgos": [{"gravedad": "bloqueante", "archivo": "a", "detalle": "d", '
                        '"como_reproducir": "p", "clase": "Seguridad", "criterio": 2}]}')
assert v["hallazgos"][0]["clase"] == "seguridad" and v["hallazgos"][0]["criterio"] == "2", v
datos = {"objetivo": "", "archivos": ["a"], "criterios": "- existe a"}
pl = C.prompt_revisor(1, "t", datos, "local", 1, 2, "cambios", "", "", {}, 2, "laxa")
assert "revisión LAXA" in pl and '"clase": "seguridad"' in pl and "CARRERAS" in pl, pl
p3 = C.prompt_revisor(1, "t", datos, "local", 3, 3, "regresiones", "", "", {}, 2)
assert "Esta es la ronda 3: solo bloquea lo que incumple un criterio" in p3, p3
assert "Esta es la ronda" not in C.prompt_revisor(1, "t", datos, "local", 2, 2, "regresiones", "", "", {}, 2)
# 4) Crecimiento del diff: más del 50 % desde el primer diff del autor, a partir de 10 líneas.
diff = "--- a/x\n+++ b/x\n@@ -1 +1,2 @@\n-uno\n+dos\n+tres\n contexto\n"
assert C.lineas_diff(diff) == 3
# Contenido que empieza por «-- » o «++ » (comentarios SQL…) cuenta: no son cabeceras dentro de un fragmento.
d10 = "diff --git a/q.sql b/q.sql\n--- a/q.sql\n+++ b/q.sql\n@@ -0,0 +1,10 @@\n" + "".join(f"+l{i}\n" for i in range(10))
d16 = ("diff --git a/q.sql b/q.sql\n--- a/q.sql\n+++ b/q.sql\n@@ -0,0 +1,16 @@\n"
       + "".join(f"+l{i}\n" for i in range(10)) + "".join(f"+-- comentario {i}\n" for i in range(6)))
assert C.lineas_diff(d10) == 10 and C.lineas_diff(d16) == 16, (C.lineas_diff(d10), C.lineas_diff(d16))
assert C.crecimiento_excesivo(C.lineas_diff(d10), C.lineas_diff(d16), 50)
quita = "--- a/s.sql\n+++ b/s.sql\n@@ -1,3 +1,1 @@\n--- viejo\n-++ raro\n x\n\\ No newline at end of file\n"
assert C.lineas_diff(quita) == 2, C.lineas_diff(quita)
dos = diff + "--- a/y\n+++ b/y\n@@ -1 +1 @@\n-a\n+b\n"
assert C.lineas_diff(dos) == 5, C.lineas_diff(dos)
assert C.crecimiento_excesivo(40, 61, 50) and not C.crecimiento_excesivo(40, 60, 50)
assert C.crecimiento_excesivo(10, 16, 50) and not C.crecimiento_excesivo(10, 15, 50)
assert not C.crecimiento_excesivo(40, 100, 0)
assert not C.crecimiento_excesivo(4, 150, 50) and C.crecimiento_excesivo(300, 600, 50)

from unittest.mock import Mock, patch

def freno(rondas, autor, lineas, bloquea):
    p = Mock(cfg={"revision": C.REVISION_DEFECTO})
    p.git.run.return_value = f"@@ -0,0 +1,{lineas} @@\n" + "+línea\n" * lineas
    rev = {"rondas": [
        {"n": n, "autor": agente, "lineas": total, "tipo": "cambios", "sha": "abc",
         "revisor": "revisor", "hallazgos": []}
        for n, (agente, total) in enumerate(rondas, 1)
    ]}
    with patch.object(C, "log"):
        try:
            C.Procesador._frenar_crecimiento(p, None, 1, None, "main", rev, {}, autor)
        except C.Bloqueo as fallo:
            assert bloquea and "sin más rondas" in fallo.causa, fallo.causa
        else:
            assert not bloquea, rev
    assert bool(rev.get("agotada")) == bloquea

freno([("junior", 4)], "junior", 150, False)
freno([("junior", 300)], "junior", 600, True)
freno([("junior", 300), ("junior", 400)], "senior", 700, False)
freno([("junior", 300), ("senior", 700)], "senior", 900, False)
freno([("junior", 300), ("senior", 700), ("senior", 900)], "senior", 1100, True)
# 5) Bloqueos sin «Reintentar con el agente»: las tres opciones, sin `--desde agente`.
o = C.opciones_sin_rondas(9)
assert "1)" in o and "2)" in o and "3)" in o and "--aceptar-revision" in o and "--desde agente" not in o, o
assert P.sin_reintento("Revisión entre agentes: 3 rondas agotadas por 2.ª vez con 1 hallazgo(s)")
assert P.sin_reintento("Revisión entre agentes: la corrección … sin más rondas.")
assert not P.sin_reintento("Revisión entre agentes: 3 rondas agotadas con 1 hallazgo(s) bloqueante(s)")
PY

criterio_demo - -
N=$(nueva_rev rev-sinrepro local sinrepro ci)
python3 equipo.py demo una-vez > "$S.rev-sinrepro.log" 2>&1 || true
comprobar_rev "$N" "bloqueante sin como_reproducir: cuenta como menor, la PR lo indica y la tarea se aprueba en 2 rondas" <<'PY' || cat "$S.rev-sinrepro.log"
from revlib import *
assert campos["Estado"] == "Testing / Review", campos
assert len(com) == 2 and "aprobada" in com[0] and "cuenta como menor: sin cómo reproducirlo" in com[0], com
assert "1 rebajado(s) de bloqueante a menor" in com[0], com[0]
assert "cuentan como menores" in pr["body"] and "Criterio de revisión: normal" in pr["body"], pr["body"]
p = prompt_revision(1)
assert "SOLO si es un fallo real" in p and "como_reproducir" in p and "Un bloqueante sin `como_reproducir` cuenta como menor" in p, p
assert "relacion" in prompt_revision(2)
assert "(sinrepro" not in candidatas("local"), "candidata de un hallazgo rebajado"
PY
comprobar_rev "$N" "PR aprobada con menores: una sola tarjeta de flecos en Backlog con la lista, enlazada desde la PR" <<'PY' || true
from revlib import *
assert len(flecos) == 1, [i["title"] for i in flecos]
f = flecos[0]; b = f["body"]
assert "Falta la explicación (sinrepro, ronda 1)" in b and "El título podría ser más claro" in b, b
assert b.count("El título podría ser más claro") == 2, b   # una vez en la lista y otra en los criterios, sin repetir rondas
assert f"### Dependencias\n\n#{n}" in b and "### Agente\n\nlocal" in b and f["labels"] == ["agent:local"], (b, f["labels"])
c = campos_de(f)
assert len(c) == 1 and c[0]["Estado"] == "Backlog" and c[0]["Prioridad"].startswith("P3"), c
assert f"tarjeta #{f['number']} (Backlog)" in pr["body"], pr["body"]
PY
EQUIPO_IA_PROYECTO=demo comprobar_rev "$N" "gestión automática: los flecos siguen en Backlog con su dependencia lista" <<'PY' || true
from unittest.mock import patch

import coordinador as C
from revlib import flecos, n

cfg = C.cargar_config()
cola = C.ColaTablero(cfg, C.GH(cfg))
hija = flecos[0]["number"]
cola.items = [it for it in cola.t.items() if it["repo"].lower() == cfg["repo"].lower() and it["numero"] in (n, hija)]
next(it for it in cola.items if it["numero"] == n)["estado"] = C.T.DONE
with patch.object(C.A, "leer", return_value={"activo": True, "max_a_la_vez": 1}):
    assert C.gestion_automatica(cfg, cola, {}) == []
assert cola.t.item_de_issue(cfg["repo"], hija)["estado"] == C.T.BACKLOG
PY
python3 equipo.py demo reanudar "$N" --desde revision-agentes > /dev/null
python3 equipo.py demo una-vez > "$S.rev-sinrepro2.log" 2>&1 || true
comprobar_rev "$N" "rondas nuevas sobre una tarea con flecos: no crea otra tarjeta" <<'PY' || cat "$S.rev-sinrepro2.log"
from revlib import *
assert campos["Estado"] == "Testing / Review" and len(com) > 2, (campos, com)
assert len(flecos) == 1, [i["title"] for i in flecos]
PY

N=$(nueva_rev rev-nuevo local nuevo ci)
python3 equipo.py demo una-vez > "$S.rev-nuevo.log" 2>&1 || true
comprobar_rev "$N" "ronda 2: un bloqueante nuevo que no es pendiente ni regresión cuenta como menor" <<'PY' || cat "$S.rev-nuevo.log"
from revlib import *
assert campos["Estado"] == "Testing / Review", campos
assert len(com) == 2 and "1 bloqueante(s)" in com[0] and "Cómo reproducirlo" in com[0], com
assert "aprobada" in com[1] and "cuenta como menor: nuevo en esta ronda" in com[1], com[1]
assert len(flecos) == 1 and "Caso rarísimo (nuevo, ronda 2)" in flecos[0]["body"], flecos
assert "Cómo reproducirlo: Abre docs/rev-nuevo.md" in open(f"proyectos/demo/estado/prompts/issue-{n}-correccion-1.md",
                                                          encoding="utf-8").read()
PY

