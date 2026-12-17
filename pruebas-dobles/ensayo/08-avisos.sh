# Grupo 8 del ensayo: el equipo avisa solo, primera parte (sección 4 undecies hasta la actualización automática
# #161): diagnósticos, árbol de soluciones, traductor, cuotas por servicio y actualización del equipo.

echo "== 4 undecies. El equipo avisa solo (#58): diagnóstico claro, árbol de soluciones y arreglos automáticos"
python3 - <<'PY' && ok "catálogo: cada caso con su causa en claro, una opción recomendada (⭐) y a dónde ir si no funciona; @dueño" || mal "catálogo de diagnósticos"
import diagnosticos as D
lock = "/x/repo/.git/worktrees/issue 3/index.lock"
casos = {"CI en rojo: pruebas=FAILURE (PR #3)": "ci-rojo",
         "PR con conflictos con main (PR #3): a.py": "conflictos",
         "Revisión entre agentes: 3 rondas agotadas con 1 hallazgo(s) bloqueante(s) pendientes: x": "rondas-agotadas",
         f"Error inesperado: git add -A falló: fatal: Unable to create '{lock}': File exists.": "index-lock",
         "No pude subir la rama r: fatal error in commit_refs": "push",
         "Cuota agotada o límite de uso alcanzado": "cuota",
         "Algo que nadie había visto": "otro"}
for causa, caso in casos.items():
    d = D.diagnosticar(causa, 3)
    assert d["caso"] == caso and d["explicacion"], (causa, d)
    assert sum(o["recomendada"] for o in d["opciones"]) == 1 and len(d["opciones"]) >= 2, d["opciones"]
    a = D.arbol(d["opciones"])
    assert a.startswith("- ⭐ **A. ") and "(recomendada)" in a and "↳" in a, a
assert D.ruta_index_lock(f"fatal: Unable to create '{lock}': File exists.") == lock
# Manda la causa guardada (la única que consulta el reparador): un log que cita index.lock o commit_refs no la cambia
log_ci = f"FAILED test_git: fatal: Unable to create '{lock}': File exists.\nfatal error in commit_refs"
for causa, caso in casos.items():
    if caso != "otro":
        assert D.clasificar(causa, log_ci) == D.clasificar(causa) == caso, (causa, D.clasificar(causa, log_ci))
assert D.diagnosticar("CI en rojo: pruebas=FAILURE (PR #3)", 3, log_ci)["caso"] == "ci-rojo"
assert D.clasificar("CI en rojo: test_PR con conflictos; index.lock; commit_refs") == "ci-rojo"
assert D.clasificar("Algo raro", log_ci) == "index-lock" and D.clasificar("Algo raro", "fatal error in commit_refs") == "push"
# index.lock: solo se recomienda esperar si el coordinador lo va a retirar solo
causa_lock = f"Error inesperado: git add -A falló: fatal: Unable to create '{lock}': File exists."
def recomendada(d): return [o["titulo"] for o in d["opciones"] if o["recomendada"]]
si = {"arreglar_solos": True, "index_lock": lock}
assert recomendada(D.diagnosticar(causa_lock, 3, extra=si)) == ["Esperar al ciclo siguiente"]
assert D.diagnosticar(causa_lock, 3, log_ci.replace(lock, "/ajeno/.git/index.lock"), extra=si)["detalle"] == lock
for extra, cfg in (({"index_lock": lock}, {"diagnosticos": {"arreglar_solos": False}}),   # arreglos desactivados
                   ({"arreglar_solos": False, "index_lock": lock}, None),
                   ({"arreglar_solos": True, "index_lock": "/otro/repo/.git/index.lock"}, None),  # cerrojo ajeno
                   ({"arreglar_solos": True, "index_lock": ""}, None),                            # tarea sin worktree
                   ({"arreglar_solos": True}, None)):    # sin decir cuál es el propio: no hay gitdir que lo pruebe
    d = D.diagnosticar(causa_lock, 3, extra=extra, cfg=cfg)
    assert d["caso"] == "index-lock" and recomendada(d) == ["Retirarlo tú"], (extra, cfg, d["opciones"])
    assert "ESPERAR" not in str([o["accion"] for o in d["opciones"]]).upper() and "lo retira solo" not in d["explicacion"], d
# index.lock que solo sale del log (la causa no lo cita): el reparador no lo reconoce, así que tampoco se promete
d = D.diagnosticar("Algo raro", 3, log_ci, extra=si)
assert d["caso"] == "index-lock" and recomendada(d) == ["Retirarlo tú"], d
# Cerrojo propio detectado en disco: git-dir de `<proyecto>/worktrees/issue-N` (y no el de otra tarea u otro repo)
import os, tempfile
from pathlib import Path
from unittest.mock import patch
import panel
os.environ.pop("EQUIPO_IA_PROYECTO", None)
temporal = tempfile.TemporaryDirectory()
t = Path(temporal.name) / "propietario"
wt = t / "worktrees" / "issue-3"
gd = t / "clon" / ".git" / "worktrees" / "issue-3"
wt.mkdir(parents=True)
gd.mkdir(parents=True)
(gd / "gitdir").write_text(f"{wt / '.git'}\n")
(wt / ".git").write_text(f"gitdir: {gd}\n")
propio = str(gd / "index.lock")
assert D.lock_de_la_tarea(propio, 3) and not D.lock_de_la_tarea(propio, 4)
assert not D.lock_de_la_tarea(str(t / "clon" / ".git" / "index.lock"), 3)
c = f"Error inesperado: git add -A falló: fatal: Unable to create '{propio}': File exists."
assert recomendada(D.diagnosticar(c, 3, cfg={})) == ["Esperar al ciclo siguiente"]
assert recomendada(D.diagnosticar(c, 4, cfg={})) == ["Retirarlo tú"]
assert recomendada(D.diagnosticar(c, 3, cfg={"diagnosticos": {"arreglar_solos": "false"}})) == ["Retirarlo tú"]
# El panel consulta varios proyectos: el cerrojo del issue-3 de otro proyecto no es el de la tarea 3 de este
assert D.lock_de_la_tarea(propio, 3, t) and not D.lock_de_la_tarea(propio, 3, t / "otro-proyecto")
assert recomendada(D.diagnosticar(c, 3, extra={"proyecto": str(t)}, cfg={})) == ["Esperar al ciclo siguiente"]
assert recomendada(D.diagnosticar(c, 3, extra={"proyecto": str(t / "otro-proyecto")}, cfg={})) == ["Retirarlo tú"]
tarjeta = {"numero": 3, "estado": "Backlog", "abierta": True, "bloqueo": c, "repo": "oscar/demo-app",
           "titulo": "Cerrojo", "url": "", "prioridad": "", "etiquetas": []}
lectura = {"items": [tarjeta], "siguiente": {}}
cfg = {"repo": tarjeta["repo"], "tablero": {"numero": 1}}
with patch.object(panel.E, "PROYECTOS", t.parent), patch.object(panel.E, "cfg_proyecto", return_value=cfg), \
     patch.object(panel, "cacheado", side_effect=lambda clave, *_: lectura if clave.startswith("items:") else {}), \
     patch.object(panel, "datos_repo", return_value={"alertas": {}, "ci": {}, "secreto": True}):
    for proyecto, esperada in (("propietario", "Esperar al ciclo siguiente"), ("ajeno", "Retirarlo tú")):
        aviso, = [a for a in panel.estado_proyecto(proyecto)["atencion"] if a["tipo"] == "bloqueo"]
        assert recomendada(aviso) == [esperada], aviso
temporal.cleanup()
# Cuota: solo se promete la reanudación sola si el coordinador la ha programado (arreglar_solos)
q = D.diagnosticar("Cuota agotada o límite de uso alcanzado", 3)
assert "se reanuda sola" not in q["explicacion"] + D.arbol(q["opciones"]) and q["opciones"][0]["titulo"] != "Esperar", q
q = D.diagnosticar("Cuota agotada o límite de uso alcanzado", 3, extra={"reanudar_en": "14:05"})
assert "se reanuda sola a las 14:05" in q["explicacion"] and q["opciones"][0]["titulo"] == "Esperar", q
# Cada «pasa a X» del árbol apunta a una opción que existe (rondas agotadas la 1.ª y la 2.ª vez, y el resto)
import re
for causa in list(casos) + ["Revisión entre agentes: 3 rondas agotadas por 2.ª vez con 1 hallazgo(s)",
                            "Revisión entre agentes: la corrección hace crecer el diff; sin más rondas.",
                            "Error de red persistente", "Dependencias pendientes: #2", "Pruebas fallidas"]:
    ops = D.diagnosticar(causa, 3)["opciones"]
    for o in ops:
        for letra in re.findall(r"pasa a ([A-G])\b", o["si_no"]):
            assert "ABCDEFG".index(letra) < len(ops), (causa, o)
assert D.primera_linea_error("t\tRun\tFAILURES!\nt\tRun\tBudgetTest::testLimite: Failed asserting that 90 is 100.") \
    == "BudgetTest::testLimite: Failed asserting that 90 is 100."
ahora = 1_800_000_000
assert D.hora_cuota(f"usage limit reached|{ahora + 600}", ahora, 60) == ahora + 660          # hora del CLI
assert D.hora_cuota("Please try again in 2 hours", ahora, 60) == ahora + 7260
assert D.hora_cuota("usage limit reached|1700000000", ahora, 60) == ahora + 3600             # pasada: espera fija
# Cuotas por servicio (#175): servicio, hora de renovación, esperas crecientes y estado/cuotas.json con reloj simulado
import json, time as _t
cfg_q = {"agentes": {"claude": {"proveedor": "anthropic", "bin": ["claude"]},
                     "codex": {"proveedor": "codex", "bin": ["codex"]},
                     "senior": {"proveedor": "anthropic", "bin": ["/usr/bin/claude"]},
                     "local-plus": {"proveedor": "ollama", "bin": ["opencode"]}}}
assert D.servicio_de("claude", cfg_q) == "Claude (Pro)" and D.servicio_de("senior", cfg_q) == "Claude (Pro)"
assert D.servicio_de("codex", cfg_q) == "Codex (ChatGPT Plus)"
assert D.servicio_de("local-plus", cfg_q) == "local-plus"
assert D.servicio_de("claude", None) == "Claude (Pro)" and D.servicio_de("codex", {}) == "Codex (ChatGPT Plus)"
# Configuración parcial (solo modelo): el alias sigue decidiendo el servicio
assert D.servicio_de("claude", {"agentes": {"claude": {"modelo": "sonnet"}}}) == "Claude (Pro)"
assert D.servicio_de("codex", {"agentes": {"codex": {"modelo": "gpt-5", "bin": ""}}}) == "Codex (ChatGPT Plus)"
# Si declara otro proveedor, manda lo declarado
assert D.servicio_de("claude", {"agentes": {"claude": {"proveedor": "ollama"}}}) == "claude"
assert D.renovacion_cuota(f"Claude AI usage limit reached|{ahora + 5400}", ahora) == ahora + 5460
assert D.renovacion_cuota("You've hit your usage limit. Try again later.", ahora) is None
assert D.renovacion_cuota("Usage limit. Try again in 45 min.", ahora) == ahora + 45 * 60 + 60
assert D.renovacion_cuota("usage limit reached|1700000000", ahora) is None                      # pasada: sin hora
assert [D.espera_sin_hora(n) for n in range(1, 7)] == [1800, 3600, 7200, 14400, 14400, 14400]
with tempfile.TemporaryDirectory() as tq:
    est = Path(tq) / "estado"                       # aún no existe: registrar_sin_cuota la crea
    assert not D.motor_sin_cuota(est, "claude", ahora) and D.marcar_disponible(est, "claude") is None
    e = D.registrar_sin_cuota(est, "claude", "Claude (Pro)", "autor", f"Claude AI usage limit reached|{ahora + 5400}", ahora)
    g = json.loads((est / "cuotas.json").read_text(encoding="utf-8"))["claude"]
    assert g == e and g["servicio"] == "Claude (Pro)" and g["papel"] == "autor" and g["renueva"] == ahora + 5460, g
    assert g["hora_conocida"] and g["desde"] == ahora and g["intentos"] == 1 and not g["avisado_sin_cuota"], g
    assert D.motor_sin_cuota(est, "claude", ahora + 5459) and not D.motor_sin_cuota(est, "claude", ahora + 5460)
    assert not D.motor_sin_cuota(est, "codex", ahora)                     # solo se pausa el motor sin cuota
    D.marcar_avisado(est, "claude")
    assert D.leer_cuotas(est)["claude"]["avisado_sin_cuota"]
    # Sin hora: esperas crecientes desde el último intento; conserva `desde` y no vuelve a avisar si no cambia nada
    t1 = ahora + 5460
    e = D.registrar_sin_cuota(est, "claude", "Claude (Pro)", "revisor", "Try again later.", t1)
    assert e["renueva"] == t1 + 3600 and not e["hora_conocida"] and e["intentos"] == 2 and e["desde"] == ahora, e
    assert e["papel"] == "revisor" and not e["avisado_sin_cuota"], e
    assert D.motor_sin_cuota(est, "claude", t1 + 3599) and not D.motor_sin_cuota(est, "claude", t1 + 3600)
    for n, espera in ((3, 7200), (4, 14400), (5, 14400)):
        e = D.registrar_sin_cuota(est, "claude", "Claude (Pro)", "revisor", "Try again later.", t1)
        assert e["intentos"] == n and e["renueva"] == t1 + espera, e
    D.registrar_sin_cuota(est, "codex", "Codex (ChatGPT Plus)", "revisor", "You've hit your usage limit.", ahora)
    assert set(D.leer_cuotas(est)) == {"claude", "codex"}
    previa = D.marcar_disponible(est, "claude")
    assert previa["intentos"] == 5 and not D.motor_sin_cuota(est, "claude", t1)
    assert set(D.leer_cuotas(est)) == {"codex"} and not list(est.glob("*.tmp"))
    e = D.registrar_sin_cuota(est, "claude", "Claude (Pro)", "autor", "Try again later.", t1)   # tras volver: de cero
    assert e["intentos"] == 1 and e["desde"] == t1 and e["renueva"] == t1 + 1800, e
hhmm = _t.strftime("%H:%M", _t.localtime(ahora + 5460))
a = D.texto_aviso_cuota("Claude (Pro)", "autor", ahora + 5460)
assert a.startswith("Sin cuota: Claude (Pro) · autor · se renueva a las ") and a.endswith(hhmm), a
a = D.texto_aviso_cuota("Codex (ChatGPT Plus)", "revisor", ahora + 1800, hora_conocida=False)
assert a.startswith("Sin cuota: Codex (ChatGPT Plus) · revisor · hora de renovación desconocida, reintento a las "), a
assert a.endswith(_t.strftime("%H:%M", _t.localtime(ahora + 1800))), a
assert D.texto_aviso_cuota("Claude (Pro)", "autor", None) == "Sin cuota: Claude (Pro) · autor · hora de renovación desconocida"
assert D.mencion({"autores_autorizados": ["oscar"]}) == "@oscar"
assert D.mencion({"autores_autorizados": ["oscar"], "diagnosticos": {"dueno": "@ana"}}) == "@ana"
s = D.seccion(D.diagnosticar("CI en rojo: x", 3), {"autores_autorizados": ["oscar"]})
assert "@oscar" in s and "Qué hacer" in s, s
assert D.huella("ci-rojo", "CI en rojo (2026-01-01T10:00:00)") == D.huella("ci-rojo", "CI en rojo (2026-02-02T11:00:00)")
assert D.huella("ci-rojo", "CI en rojo: a") != D.huella("ci-rojo", "CI en rojo: b")
# Bloqueo mutuo en cadena: 12 espera a 11 (en cola) y 11 a 10 (en pausa) → la raíz es 10; 13 espera a otra cosa
g = D.bloqueos_mutuos({"12": {"tras": 11}, "11": {"tras": 10}, "13": {"tras": 9}},
                      {10: {"causa": "CI en rojo", "recuperacion": "`reanudar 10`"}})
assert g == [{"raiz": 10, "causa": "CI en rojo", "recuperacion": "`reanudar 10`", "esperan": [11, 12]}], g
op = D.opciones_mutuo(g[0])
assert op[0]["recomendada"] and op[0]["titulo"] == "Primero, desbloquea #10 (tarea raíz)", op
assert D.bloqueos_mutuos({"5": {"tras": 6}, "6": {"tras": 5}}, {}) == []  # cola circular sin pausas: sin aviso
PY

python3 - <<'PY' && ok "aviso sencillo para todos los diagnósticos" || mal "aviso sencillo"
import re
import diagnosticos as D

casos = {
    "ci-rojo": "CI en rojo: FAILURE",
    "conflictos": "PR con conflictos",
    "rondas-agotadas": "Revisión sin más rondas",
    "index-lock": "Unable to create '/ejemplo/index.lock': File exists",
    "push": "No pude subir la rama",
    "cuota": "Cuota agotada",
    "red": "Error de red",
    "dependencias": "Dependencias pendientes",
    "pruebas": "Pruebas fallidas",
    "desborde": "Agente desbordado (contexto o salida): Response still truncated",  # #187
    "motor-local": "Motor local no disponible: Ollama no responde",
    "otro": "Fallo imprevisto",
}
assert set(casos) == set(D.PLANTILLAS_AVISO), set(casos) ^ set(D.PLANTILLAS_AVISO)
prohibidas = re.compile(r"\b(?:" + "|".join(map(re.escape, D.PALABRAS_PROHIBIDAS)) + r")\b", re.I)
error = "AssertionError: el total no coincide"
for caso, causa in casos.items():
    d = D.diagnosticar(causa, 3, error, cfg={})
    assert d["caso"] == caso
    pasado = d["que_ha_pasado"]
    assert pasado and not prohibidas.search(pasado), (caso, pasado)
    assert d["perdido"] and d["si_no_haces_nada"]
    opciones = d["opciones"]
    assert all(o["hace"] and o["cuesta"] and o["riesgo"] for o in opciones)
    visible, tecnico = D.render_aviso(d).split("<details>")
    partes = ["### Qué ha pasado", "### ¿Se ha perdido algo?", "| Opción | Qué hace | Cuesta | Riesgo |",
              "### Si no haces nada"]
    posiciones = [visible.index(p) for p in partes]
    assert posiciones == sorted(posiciones) and posiciones[0] == 0
    assert all(d[k] in visible for k in ("que_ha_pasado", "perdido", "si_no_haces_nada"))
    assert visible.count("⭐ (recomendada)") == 1
    assert len([linea for linea in visible.splitlines() if linea.startswith("| ")]) == len(opciones) + 2
    assert causa in tecnico and causa not in visible and tecnico.rstrip().endswith("</details>")
    assert all(o["como"] in tecnico and o["como"] not in visible for o in opciones)
    if caso == "ci-rojo":
        assert error in tecnico and error not in visible
    if caso == "index-lock":
        assert "/ejemplo/index.lock" in tecnico and "/ejemplo/index.lock" not in visible

cuota = D.diagnosticar(casos["cuota"], 3, extra={"reanudar_en": "14:05"})
assert "14:05" in cuota["si_no_haces_nada"]
lock = D.diagnosticar(casos["index-lock"], 3,
                      extra={"index_lock": "/ejemplo/index.lock", "arreglar_solos": True})
assert "volverá a comprobar" in lock["si_no_haces_nada"]
PY

python3 - "$S.traductor" <<'PY' && ok "traductor de «Qué ha pasado» con la plantilla de respaldo (#136)" || mal "traductor de avisos"
import json, sys, time
from pathlib import Path
import diagnosticos as D

d = D.diagnosticar("CI en rojo: FAILURE", 3, "AssertionError: el total no coincide", cfg={})
plantilla = d["que_ha_pasado"]
bueno = "Una comprobación automática encontró que un total no coincide. Hay que corregir ese cálculo."
peticiones = []
def simulado(peticion):
    peticiones.append(peticion)
    return bueno
assert D.traducir(d, "AssertionError: el total no coincide", simulado, {}) == bueno
assert "AssertionError: el total no coincide" in peticiones[0] and "CI en rojo: FAILURE" in peticiones[0]
visible = D.render_aviso(D.con_traduccion(dict(d), "log", simulado, {})).split("<details>")[0]
assert visible.split("### Qué ha pasado")[1].split("###")[0].strip() == bueno, visible

def falla(_):
    raise RuntimeError("sin red")
def lento(_):
    time.sleep(3)
    return bueno
malos = [lambda _: "", lambda _: None, lambda _: 42,
         lambda _: "El git de la rama falló.",                          # palabras prohibidas
         lambda _: "Primera frase. Segunda frase. Tercera frase.",      # más de dos frases
         lambda _: "¿Se detuvo?¡Sí!Terminó.",                           # tres frases sin espacios entre ellas
         lambda _: "Se paró.Lo veremos.Ya está.",
         lambda _: "Avisa a @alguien cuando puedas.", lambda _: "Mira https://ejemplo.org para saber más.",
         lambda _: "Una línea.\nOtra línea.", lambda _: "Sin punto final",
         lambda _: "### Qué ha pasado", lambda _: "x" * 500 + "."]
for t in [None, falla, *malos]:
    assert D.traducir(d, "log", t, {}) == plantilla, t(None) if t not in (None, falla) else t
for t in ("Se paró. Lo veremos pronto.", "Costó 3.5 minutos más de lo previsto.", "¿Se ha parado? Sí, por un error."):
    assert D.traducir(d, "log", lambda _: t, {}) == t, t

# El filtro de tokens habitual se aplica a la petición (causa, primer error y evidencia)…
token = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6"
clave = "sk-" + "proj-ZZ12345678abcdefgh"
peticiones.clear()
dt = D.diagnosticar("CI en rojo: FAILURE api_key=" + token, 3, f"t\tRun\tFailed asserting that '{clave}' is ok", cfg={})
portador = "abcdefgh" + "12345"
D.traducir(dt, "Authorization: Bearer " + portador + "\n" + token, simulado, {})
for secreto in (token, clave, portador):
    assert secreto not in peticiones[-1], (secreto, peticiones[-1])
# …ENTERA antes de cortar el extracto: un token justo en el borde del corte no deja un trozo sin filtrar
borde = "x" * 10 + token + "\n" + "r" * 2989          # cortar primero dejaría los 10 últimos caracteres del token
assert len(borde) - borde.index(token) > D.MAX_EVIDENCIA > len(borde) - borde.index(token) - len(token)
peticiones.clear()
D.traducir(d, borde, simulado, {})
assert token[-10:] not in peticiones[-1], peticiones[-1]
# …y a la respuesta, que se publica: si trae un token, no vale y sale la plantilla (ni siquiera recortado)
for con_secreto in (f"La comprobación falló al usar la clave {token}.", "Falló al conectar con api_key=" + clave + "."):
    assert D.traducir(d, "log", lambda _: con_secreto, {}) == plantilla, con_secreto
# «TokenTest: Failed…» no es un secreto: el filtro habitual no borra el texto de la aserción
assert D.filtrar_secretos("TokenTest: Failed asserting that x") == "TokenTest: Failed asserting that x"
cfg_rapido = {"diagnosticos": {"traductor_timeout_s": 1}}
t0 = time.time()
assert D.traducir(d, "log", lento, cfg_rapido) == plantilla and time.time() - t0 < 2.5
assert D.traducir(d, "log", None, None) == plantilla                 # sin traductor configurado: la plantilla
assert D.traducir({}, "", falla, {}) == D.PLANTILLAS_AVISO["otro"][0]

# Traductor de config: solo un agente LOCAL (proveedor ollama), lanzado como OpenCode: `bin run --model M <petición>`
import contextlib, io
dd = Path(sys.argv[1]); dd.mkdir(parents=True, exist_ok=True)
guion = dd / "traductor.py"
llamado = dd / "llamado"
guion.write_text("import sys, os\n"
                 f"open({str(llamado)!r}, 'a', encoding='utf-8').write(' '.join(sys.argv[1:4]) + chr(10))\n"
                 "assert sys.argv[-1].startswith('Explica en español')\n"
                 "open(os.path.join(os.getcwd(), 'rastro'), 'w').write('x')\n"
                 "print('La tarea se paró porque una comprobación encontró un error.')\n")
def agente(proveedor, **mas):
    return dict({"proveedor": proveedor, "bin": [sys.executable, str(guion)], "modelo": "ollama/gpt-oss:20b"}, **mas)
def con(nombre, agentes):
    return {"agentes": agentes, "diagnosticos": {"traductor": nombre, "traductor_timeout_s": 10}}
cfg_local = con("gemma", {"gemma": agente("ollama")})
assert D.traducir(d, "log", None, cfg_local) == "La tarea se paró porque una comprobación encontró un error."
assert llamado.read_text().split() == ["run", "--standalone", "--model"], llamado.read_text()
assert not (dd / "rastro").exists() and not Path("rastro").exists()     # corre en una carpeta temporal
# Un agente de la nube (claude, codex), uno inactivo o uno que no existe: no se llama, plantilla y aviso en el log
llamado.unlink()
for nombre, agentes, motivo in (("claude", {"claude": agente("anthropic"), "gemma": agente("ollama")}, "no es un agente local"),
                                ("codex", {"codex": agente("codex")}, "no es un agente local"),
                                ("gemma", {"gemma": agente("ollama", activo=False)}, "desactivado"),
                                ("no-existe", {"gemma": agente("ollama")}, "no hay ningún agente")):
    salida = io.StringIO()
    with contextlib.redirect_stdout(salida):
        assert D.traducir(d, "log", None, con(nombre, agentes)) == plantilla, nombre
    assert motivo in salida.getvalue() and "plantilla" in salida.getvalue(), (nombre, salida.getvalue())
    assert not llamado.exists(), nombre
assert D.traducir(d, "log", None, con("gemma", {"gemma": dict(agente("ollama"), bin=["/no/existe/opencode"])})) == plantilla
assert D.traducir(d, "log", None, con("gemma", {"gemma": dict(agente("ollama"), bin=[sys.executable, "-c", "import sys; sys.exit(3)"])})) == plantilla
assert D.config({"diagnosticos": {"traductor": ["un", "comando"]}})["traductor"] == ""      # ya no hay comandos sueltos
assert D.config({"diagnosticos": {"traductor": 7, "traductor_timeout_s": "x"}})["traductor"] == ""
assert D.config({})["traductor_timeout_s"] == 30

ej = json.load(open("config.example.json"))["diagnosticos"]
assert ej["traductor"] == "" and ej["traductor_timeout_s"] == D.DEFECTOS["traductor_timeout_s"], ej
PY

python3 - "$S.intentos" <<'PY' && ok "intentos por firma: «2.º intento · mismo fallo» cambia la recomendada (#136)" || mal "intentos por firma"
import json, sys
from pathlib import Path
import diagnosticos as D

estado = Path(sys.argv[1]); estado.mkdir(parents=True, exist_ok=True)
def ci(error, n=7):
    return D.diagnosticar("CI en rojo (2026-01-01T10:00:00)", n, f"t\tRun\t{error}", cfg={})

d1 = ci("BudgetTest::testLimite: Failed asserting that 90 is 100 (línea 12).")
i1 = D.registrar_intento(estado, 7, d1, vez="b1")
assert i1["intento"] == 1 and i1["mismo"] is None, i1
D.aplicar_intento(d1, i1)
assert d1["cabecera"] == "" and not D.render_aviso(d1).startswith("**")
assert D.registrar_intento(estado, 7, d1, vez="b1")["intento"] == 1      # el mismo fallo no se cuenta dos veces

# 2.º fallo con la misma firma (cambian la hora y la línea): mismo fallo → ya no se recomienda reintentar
d2 = ci("BudgetTest::testLimite: Failed asserting that 90 is 100 (línea 14).")
d2["causa"] = "CI en rojo (2026-01-02T11:30:00)"
i2 = D.registrar_intento(estado, 7, d2, vez="b2")
assert i2["intento"] == 2 and i2["mismo"] is True and i2["firma"] == i1["firma"], (i1, i2)
rec_antes = next(o for o in d2["opciones"] if o["recomendada"])
assert rec_antes["accion"] == {"tipo": "reanudar", "desde": "agente"}
D.aplicar_intento(d2, i2)
texto = D.render_aviso(d2)
assert texto.splitlines()[0] == "**2.º intento · mismo fallo**", texto
recs = [o for o in d2["opciones"] if o["recomendada"]]
assert len(recs) == 1 and recs[0]["accion"].get("desde") != "agente" and recs[0]["accion"]["tipo"] == "agente", recs
visible = texto.split("<details>")[0]
assert visible.count("⭐ (recomendada)") == 1 and "Cambiar de agente ⭐" in visible, visible
assert "2.º intento · mismo fallo" in D.seccion(d2, {})

# 3.er fallo distinto
d3 = D.diagnosticar("Pruebas fallidas: unit", 7, "", cfg={})
i3 = D.registrar_intento(estado, 7, d3, vez="b3")
assert i3["intento"] == 3 and i3["mismo"] is False, i3
D.aplicar_intento(d3, i3)
assert D.render_aviso(d3).startswith("**3.º intento · fallo distinto**")
assert next(o for o in d3["opciones"] if o["recomendada"])["accion"].get("desde") == "agente"   # distinto: se reintenta

# Otra tarea: 2.º fallo distinto
a = D.diagnosticar("Pruebas fallidas: unit", 8, "", cfg={})
D.registrar_intento(estado, 8, a)
b = D.diagnosticar("PR con conflictos", 8, "", cfg={})
ib = D.registrar_intento(estado, 8, b)
assert ib == {"intento": 2, "mismo": False, "firma": D.firma_fallo(b)}, ib
assert D.aplicar_intento(b, ib)["cabecera"] == "2.º intento · fallo distinto"
assert (estado / D.INTENTOS).is_file()

# Al terminar bien, la cuenta vuelve a empezar; un estado corrupto no rompe nada
D.olvidar_intentos(estado, 7)
assert D.registrar_intento(estado, 7, d1)["intento"] == 1
(estado / D.INTENTOS).write_text("{roto")
assert D.registrar_intento(estado, 9, d1)["intento"] == 1

# La firma conserva los números que distinguen fallos (códigos HTTP) y quita los que cambian entre intentos
h401 = ci("Error: la petición devolvió HTTP 401", 10); h503 = ci("Error: la petición devolvió HTTP 503", 10)
assert h401["detalle"].endswith("401") and D.firma_fallo(h401) != D.firma_fallo(h503)
D.registrar_intento(estado, 10, h401, vez="h1")
assert D.registrar_intento(estado, 10, h503, vez="h2")["mismo"] is False
v1 = ci("Error: test.py:12:5 falló en 3.2s (pid 4411) a las 10:01:02, commit abc1234f")
v2 = ci("Error: test.py:40:1 falló en 7s (pid 99) a las 11:30:00, commit 9f8e7d6c")
assert v1["detalle"] != v2["detalle"] and D.firma_fallo(v1) == D.firma_fallo(v2)
r1 = D.diagnosticar("Revisión entre agentes: 3 rondas agotadas con 1 hallazgo(s)", 11, "", cfg={})
r2 = D.diagnosticar("Revisión entre agentes: 4 rondas agotadas con 2 hallazgo(s)", 11, "", cfg={})
assert D.firma_fallo(r1) == D.firma_fallo(r2)
# Los números largos de una aserción son valores, no ids: dos aserciones distintas son fallos distintos
g1 = ci("Failed asserting that 1000000 is 2000000.", 14); g2 = ci("Failed asserting that 3000000 is 2000000.", 14)
assert D.firma_fallo(g1) != D.firma_fallo(g2)
D.registrar_intento(estado, 14, g1, vez="g1")
ig = D.registrar_intento(estado, 14, g2, vez="g2")
assert ig["mismo"] is False and D.aplicar_intento(g2, ig)["cabecera"] == "2.º intento · fallo distinto", ig
assert D.firma_fallo(ci("Error en build 1234567: falló", 14)) == D.firma_fallo(ci("Error en build 7654321: falló", 14))

# El contador no depende de los fallos guardados (solo los últimos MAX_FALLOS) ni retrocede al repetir la vez
for i in range(1, 23):
    info = D.registrar_intento(estado, 12, d1, vez=f"v{i}")
    assert info["intento"] == i, (i, info)
assert D.registrar_intento(estado, 12, d1, vez="v22") == info
assert D.registrar_intento(estado, 12, d1, vez="v23")["intento"] == 23
assert len(json.loads((estado / D.INTENTOS).read_text())["12"]["fallos"]) == D.MAX_FALLOS

# preparar_aviso (lo que llama guardar_opciones al pausar) registra el intento (uno por pausa) y traduce
p1 = ci("BudgetTest::testLimite: Failed asserting that 90 is 100 (línea 12).", 13)
D.marcar_pausa(estado, 13, desde="2026-01-01T10:00:00Z")
D.preparar_aviso(estado, 13, p1, traductor=lambda _: "Una comprobación encontró un total que no cuadra.", cfg={})
assert p1["que_ha_pasado"] == "Una comprobación encontró un total que no cuadra." and p1["cabecera"] == ""
D.preparar_aviso(estado, 13, p1, cfg={})                                        # una sola vez por diagnóstico
import os
def ejecutar(n, inicio):   # como progreso_iniciar del coordinador: la tarea vuelve a trabajar (ejecución nueva)
    (estado / D.PROGRESO).write_text(json.dumps({"pid": os.getpid(), "tareas": {str(n): {
        "pid": os.getpid(), "inicio_tarea_ts": inicio}}}))
def parar():               # como progreso_quitar: la ejecución termina
    (estado / D.PROGRESO).write_text(json.dumps({"pid": os.getpid(), "tareas": {}}))
ejecutar(13, 1000.5)
p2 = ci("BudgetTest::testLimite: Failed asserting that 90 is 100 (línea 13).", 13)
D.marcar_pausa(estado, 13, desde="2026-01-01T11:00:00Z")
D.guardar_opciones(estado, 13, p2)
assert p2["cabecera"] == "2.º intento · mismo fallo", p2["cabecera"]
assert [o["titulo"] for o in D.leer_opciones(estado, 13) if o["recomendada"]] == ["Cambiar de agente"]
# Volver a pausar por lo mismo en la misma ejecución, o sin ejecutar la tarea entre medias, no es otro intento
p2b = ci("BudgetTest::testLimite: Failed asserting that 90 is 100 (línea 13).", 13)
D.guardar_opciones(estado, 13, p2b)
assert p2b["intento"]["intento"] == 2 and p2b["cabecera"] == "2.º intento · mismo fallo", p2b["intento"]
parar()
s1 = ci("Failed asserting that 5 is 6.", 15); D.guardar_opciones(estado, 15, s1)
s2 = ci("Failed asserting that 5 is 6.", 15); D.guardar_opciones(estado, 15, s2)
assert s2["intento"]["intento"] == 1 and s2["cabecera"] == "", s2["intento"]
assert [o["titulo"] for o in D.leer_opciones(estado, 15) if o["recomendada"]] == ["Reintentar con el agente"]
s3 = ci("Failed asserting that 7 is 6.", 15); D.guardar_opciones(estado, 15, s3)   # sin ejecutar, pero distinto
assert s3["cabecera"] == "2.º intento · fallo distinto", s3["intento"]
ejecutar(15, 2000.0)       # tras reanudar, la tarea vuelve a trabajar y falla igual: ahora sí es otro intento
s4 = ci("Failed asserting that 7 is 6.", 15); D.guardar_opciones(estado, 15, s4)
assert s4["cabecera"] == "3.º intento · mismo fallo", s4["intento"]
(estado / D.PROGRESO).write_text(json.dumps({"pid": os.getpid() + 1, "tareas": {"15": {"pid": os.getpid() + 1,
                                                                                    "inicio_tarea_ts": 3.0}}}))
assert D.ejecucion_en_curso(estado, 15) is None                     # progreso de otro proceso: no cuenta
parar()

# Un aviso ya publicado no se repite… salvo que la tarea haya vuelto a fallar desde entonces (nuevo intento)
D.recordar(estado, "issue-13", "h13")
assert D.ya_avisado(estado, "issue-13", "h13") and not D.ya_avisado(estado, "issue-13", "otra")
D.registrar_intento(estado, 13, p2)
assert not D.ya_avisado(estado, "issue-13", "h13")
D.recordar(estado, "issue-13", "h13")
assert D.ya_avisado(estado, "issue-13", "h13")
D.recordar(estado, "mutuo-13", "m"); assert D.ya_avisado(estado, "mutuo-13", "m")   # avisos que no son de una tarea
PY

python3 - "$S.intentos-coord" <<'PY' && ok "coordinador: el aviso de un fallo sale traducido y el 2.º igual dice «2.º intento · mismo fallo» y recomienda cambiar de agente (#136)" || mal "coordinador: traductor e intentos en el aviso"
import json, os, sys
from pathlib import Path
os.environ["EQUIPO_IA_PROYECTO"] = "demo"
import coordinador as C
d = Path(sys.argv[1]); d.mkdir(parents=True, exist_ok=True)
# #137: el traductor simulado es fake_agente.py (lanzado como OpenCode: `run --standalone --model M <petición>`)
frase = "Una comprobación automática encontró un total que no cuadra."
os.environ["FAKE_TRADUCTOR_FRASE"] = frase
os.environ["FAKE_TRADUCTOR_LOG"] = str(d / "peticiones.jsonl")
fake = Path("pruebas-dobles/fake_agente.py").resolve()
traductor_local = {"proveedor": "ollama", "bin": [sys.executable, str(fake)], "modelo": "ollama/gemma3:12b"}
def peticiones():
    ruta = d / "peticiones.jsonl"
    return [json.loads(x) for x in ruta.read_text(encoding="utf-8").splitlines()] if ruta.exists() else []
class GH:
    def __init__(self): self.com = []
    def comentar(self, n, cuerpo): self.com.append((n, cuerpo))
class Cola:
    def bloquear(self, *a): pass
    def desbloquear(self, *a): pass
cfg = C.cargar_config()
cfg["diagnosticos"] = dict(cfg.get("diagnosticos") or {}, traductor="traductor-local", traductor_timeout_s=20)
# preparar_aviso lee la config de disco (el coordinador no se la pasa): el traductor va en el config del proyecto
ruta_cfg = C.PD / "config.json"
original = ruta_cfg.read_text(encoding="utf-8")
en_disco = json.loads(original)
en_disco["agentes"] = dict(en_disco.get("agentes") or {}, **{"traductor-local": traductor_local})
en_disco["diagnosticos"] = dict(en_disco.get("diagnosticos") or {}, traductor="traductor-local",
                                traductor_timeout_s=20)
ruta_cfg.write_text(json.dumps(en_disco, ensure_ascii=False, indent=2), encoding="utf-8")
try:
    p = object.__new__(C.Procesador)
    p.cfg, p.repo, p.gh, p.cola, p.git_lock = cfg, cfg["repo"], GH(), Cola(), C.threading.Lock()
    con = C.db(); n = 9811
    token = "ghp_" + "Z9y8X7w6V5u4T3s2R1q0P9o8N7m6L5k4"
    def fallo(linea):
        return C.Bloqueo("CI en rojo: pruebas=FAILURE (PR #11)", f"`reanudar {n} --desde agente`",
                         f"t\tRun\tBudgetTest: Failed asserting that 90 is 100 (línea {linea}). {token}")
    def ejecucion(b):   # como `procesar`: la tarea trabaja (progreso en curso), falla y se bloquea
        C.progreso_iniciar(n, "claude", d / f"wt-{n}")
        try:
            p._bloquear(con, n, b)
        finally:
            C.progreso_quitar(n)
    avisos_windows = []
    C.D.notificar = lambda titulo, texto, cfg=None: avisos_windows.append((titulo, texto)) or True
    ejecucion(fallo(12))
    # La notificación de Windows cuenta «Qué ha pasado» (y la recomendada), no solo el título del caso
    assert len(avisos_windows) == 1 and avisos_windows[0][1].startswith(frase + " Recomendado: "), avisos_windows
    primero = [c for m, c in p.gh.com if m == n]
    assert len(primero) == 1, p.gh.com
    assert primero[0].startswith(f"### Qué ha pasado\n\n{frase}\n"), primero[0]           # la frase del traductor
    assert "intento ·" not in primero[0] and "- ⭐ **A. Reintentar con el agente** (recomendada)" in primero[0], primero[0]
    pets = peticiones()
    assert len(pets) == 1 and pets[0]["modelo"] == "ollama/gemma3:12b", pets
    assert pets[0]["peticion"].startswith("Explica en español") and token not in pets[0]["peticion"], pets
    # env.sh exporta ANTHROPIC_API_KEY: si llegara al traductor, fake_agente saldría con «FUGA DE CREDENCIALES» y no
    # habría frase. Además se lanza en una carpeta temporal vacía, no en el lab.
    assert "ANTHROPIC_API_KEY" in os.environ and Path(pets[0]["cwd"]).name.startswith("traductor-"), pets
    # El mismo Bloqueo procesado otra vez sin que la tarea haya vuelto a trabajar: ni otro intento ni otro aviso
    p._bloquear(con, n, fallo(12))
    assert len([c for m, c in p.gh.com if m == n]) == 1, p.gh.com
    assert [o["titulo"] for o in C.D.leer_opciones(C.ESTADO, n) if o["recomendada"]] == ["Reintentar con el agente"]
    # 2.º fallo igual tras volver a trabajar (misma huella que el aviso anterior, como tras `reanudar` por terminal)
    ejecucion(fallo(15))
    segundo = [c for m, c in p.gh.com if m == n]
    assert len(segundo) == 2, p.gh.com
    assert "**Diagnóstico: CI en rojo**" in segundo[1], segundo[1]
    assert segundo[1].startswith(f"### Qué ha pasado · 2.º intento · mismo fallo\n\n{frase}\n"), segundo[1]
    assert "(recomendada)" in segundo[1] and "**A. Reintentar con el agente** (recomendada)" not in segundo[1], segundo[1]
    assert "⭐ **D. Cambiar de agente** (recomendada)" in segundo[1], segundo[1]
    assert [o["titulo"] for o in C.D.leer_opciones(C.ESTADO, n) if o["recomendada"]] == ["Cambiar de agente"]
    ejecucion(C.Bloqueo("Pruebas fallidas: código 1", f"`reanudar {n}`", "FAILED test_x"))
    tercero = [c for m, c in p.gh.com if m == n]
    assert len(tercero) == 3 and tercero[2].startswith("### Qué ha pasado · 3.º intento · fallo distinto\n"), tercero[-1]
    # Traductor que falla o responde con palabras técnicas: plantilla, y la tarea se pausa igual (sin error)
    for modo, m in (("falla", 9812), ("tecnico", 9813)):
        os.environ["FAKE_TRADUCTOR_MODO"] = modo
        C.progreso_iniciar(m, "claude", d / f"wt-{m}")
        try:
            p._bloquear(con, m, C.Bloqueo("Pruebas fallidas: código 1", f"`reanudar {m}`", "FAILED test_x"))
        finally:
            C.progreso_quitar(m)
        c = [x for k, x in p.gh.com if k == m]
        assert len(c) == 1 and c[0].startswith("### Qué ha pasado\n\n" + C.D.PLANTILLAS_AVISO["pruebas"][0] + "\n"), (modo, c)
    os.environ.pop("FAKE_TRADUCTOR_MODO")
finally:
    ruta_cfg.write_text(original, encoding="utf-8")
PY

python3 - "$S.ps" <<'PY' && ok "notificación de Windows: solo si existe powershell.exe; sin él (o apagada), no se intenta y no da error" || mal "notificación de Windows"
import os, sys, time
from pathlib import Path
import diagnosticos as D
nombre_equipo = os.environ["NOMBRE_EQUIPO"]
d = Path(sys.argv[1]); d.mkdir(parents=True, exist_ok=True); marca = d / "llamado"
os.environ.pop("EQUIPO_IA_NOTIFICAR", None)
os.environ["PATH"] = "/usr/bin:/bin"
assert D.notificar(nombre_equipo, "#3 en pausa", {}) is False and not marca.exists()
ps = d / "powershell.exe"
ps.write_text(f"#!/bin/sh\n{{ echo \"$@\"; echo \"TITULO=$EQUIPO_IA_AVISO_TITULO\"; echo \"TEXTO=$EQUIPO_IA_AVISO_TEXTO\"; "
              f"echo \"WSLENV=$WSLENV\"; echo FIN; }} > '{marca}.tmp' && mv '{marca}.tmp' '{marca}'\n"); ps.chmod(0o755)
os.environ["PATH"] = f"{d}:/usr/bin:/bin"
texto = "#3 en pausa: it's CI ‘x’; Remove-Item ’ $(whoami) \"y\""   # comillas ASCII y tipográficas
assert D.notificar(nombre_equipo, texto, {}) is True
for _ in range(50):
    if marca.exists():
        break
    time.sleep(0.1)
t = marca.read_text()
script = t.split("\nTITULO=")[0]
assert "ShowBalloonTip" in script and "$env:EQUIPO_IA_AVISO_TEXTO" in script, t
assert "it's" not in script and "Remove-Item" not in script and "‘" not in script, script   # el texto no entra en el código
assert f"TEXTO={texto}\n" in t and f"TITULO={nombre_equipo}\n" in t, t                              # viaja como dato
assert "EQUIPO_IA_AVISO_TITULO" in t.split("WSLENV=")[1] and "EQUIPO_IA_AVISO_TEXTO" in t.split("WSLENV=")[1], t
marca.unlink()
assert D.notificar("x", "y", {"diagnosticos": {"notificar_windows": False}}) is False
os.environ["EQUIPO_IA_NOTIFICAR"] = "0"
assert D.notificar("x", "y", {}) is False
time.sleep(0.3)
assert not marca.exists()
PY

python3 - "$S.codigo" <<'PY' && ok "código sin cargar: aviso cuando origin/main es más nuevo que el arranque (falta git pull / reiniciar) y desaparece al reiniciar" || mal "aviso de código sin cargar"
import os, sqlite3, subprocess, sys
from pathlib import Path
os.environ["EQUIPO_IA_PROYECTO"] = "demo"
import coordinador as C
import diagnosticos as D
d = Path(sys.argv[1]); d.mkdir(parents=True, exist_ok=True)
def g(*a, cwd=d):
    return subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()
g("init", "-q", "--bare", "remoto.git"); g("clone", "-q", "remoto.git", "lab"); lab = d / "lab"
(lab / "a.txt").write_text("1\n"); g("add", "-A", cwd=lab); g("commit", "-qm", "uno", cwd=lab)
g("push", "-q", "origin", "HEAD:main", cwd=lab); g("fetch", "-q", "origin", cwd=lab)
arranque = D.sha_codigo(lab)
assert arranque and D.estado_codigo(lab, arranque) is None
g("clone", "-q", "remoto.git", "otro"); otro = d / "otro"   # alguien integra una PR en main
(otro / "b.txt").write_text("2\n"); g("add", "-A", cwd=otro); g("commit", "-qm", "dos", cwd=otro); g("push", "-q", "origin", "HEAD:main", cwd=otro)
assert D.estado_codigo(lab, arranque) is None, "sin traer origin/main todavía no se sabe"
a = D.estado_codigo(lab, arranque, traer=True)
assert a and a["id"] == "codigo-sin-cargar" and "falta `git pull`" in a["texto"] and a["opciones"][0].startswith("⭐"), a
# El coordinador lo deja en estado/avisos.json (lo muestra el panel) y lo quita al reiniciar con el código al día
cfg = C.cargar_config(); cfg["diagnosticos"] = {"comprobar_codigo_min": 10}
class Proc:  # lo que avisos_del_equipo usa del Procesador
    cola, gh = None, None
con = sqlite3.connect(C.DB_PATH); con.row_factory = sqlite3.Row
C.LAB, C.CODIGO_ARRANQUE = lab, arranque
C.avisos_del_equipo(cfg, Proc(), con, {}, {})
assert [x["id"] for x in D.leer_avisos(C.ESTADO)] == ["codigo-sin-cargar"], D.leer_avisos(C.ESTADO)
g("pull", "-q", "--ff-only", "origin", "main", cwd=lab)              # git pull, pero sin reiniciar
C.avisos_del_equipo(cfg, Proc(), con, {}, {})
assert "reinícialo" in D.leer_avisos(C.ESTADO)[0]["texto"], D.leer_avisos(C.ESTADO)
C.CODIGO_ARRANQUE = D.sha_codigo(lab)                              # reinicio: carga el código nuevo
C.avisos_del_equipo(cfg, Proc(), con, {}, {})
assert D.leer_avisos(C.ESTADO) == [], D.leer_avisos(C.ESTADO)
cfg["diagnosticos"] = {"comprobar_codigo_min": 0}; C.CODIGO_ARRANQUE = arranque   # 0 lo apaga
C.avisos_del_equipo(cfg, Proc(), con, {}, {})
assert D.leer_avisos(C.ESTADO) == []
PY

# #161: una tarjeta de demo en To Do lista para coger: con la actualización en pausa, el coordinador no la coge
NA161=$(python3 equipo.py demo tablero nueva "Espera a la actualización del equipo" --agente local \
  --objetivo "Crea docs/act-161.md." --archivo "docs/act-161.md" --criterio "existe docs/act-161.md" --prueba ci --todo | num_de)
[ -n "$NA161" ] || mal "no se creó la tarjeta de la prueba de actualización (#161)"
NA161="${NA161:-0}" python3 - "$S.actualizar" "$ORIG" <<'PY' && ok "el equipo se actualiza solo (#161): pausar no coge To Do (tampoco tras un «Actualizar ahora» rechazado), «Actualizar ahora» del panel → vigilar actualiza y se reinicia, el panel y el coordinador relanzados arrancan de verdad y la cola vuelve a coger la tarjeta, el navegador se reconecta con fetch real, automática espera a lo que hay en curso o en Doing en cualquier proyecto (aunque su coordinador esté parado), el código con cambios locales frena la actualización, las lecciones migradas permiten actualizar, humo fallido vuelve atrás" || mal "actualización automática del equipo (#161)"
import copy, json, os, re, select, shutil, socket, sqlite3, subprocess, sys, time, urllib.request
from pathlib import Path
os.environ["EQUIPO_IA_PROYECTO"] = "demo"
import coordinador as C
import diagnosticos as D
import equipo as E
import panel as P
T = C.T
d, orig = Path(sys.argv[1]), Path(sys.argv[2]); d.mkdir(parents=True, exist_ok=True)
NA = int(os.environ["NA161"])
def g(*a, cwd=None):
    return subprocess.run(["git", *a], cwd=cwd or d, check=True, capture_output=True, text=True).stdout.strip()
# Un laboratorio de verdad (copia del código del equipo) con su origin/main
g("init", "-q", "--bare", "remoto.git"); g("init", "-q", "-b", "main", "lab"); lab = d / "lab"
for rel in subprocess.run(["git", "ls-files"], cwd=orig, capture_output=True, text=True, check=True).stdout.splitlines():
    if (orig / rel).is_file():
        (lab / rel).parent.mkdir(parents=True, exist_ok=True); (lab / rel).write_bytes((orig / rel).read_bytes())
g("add", "-A", cwd=lab); g("commit", "-qm", "base", cwd=lab)
g("remote", "add", "origin", str(d / "remoto.git"), cwd=lab); g("push", "-q", "origin", "main", cwd=lab)
g("clone", "-q", "-b", "main", "remoto.git", "otro"); otro = d / "otro"
def integrar(rel, texto, msg):   # alguien integra una PR del equipo en main
    p = otro / rel; p.write_text(p.read_text() + texto if p.exists() else texto)
    g("add", "-A", cwd=otro); g("commit", "-qm", msg, cwd=otro); g("push", "-q", "origin", "main", cwd=otro)
    g("fetch", "-q", "origin", cwd=lab)             # lo que hace `vigilar` cada comprobar_codigo_min
    return g("rev-parse", "HEAD", cwd=otro)
def registro():
    p = lab / "estado" / "actualizaciones.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []
def head():
    return g("rev-parse", "HEAD", cwd=lab)
LAB0 = C.LAB
cfg_t = C.cargar_config()                          # el de demo: la cola es el tablero (GitHub simulado)
assert cfg_t["fuente_cola"] == "tablero" and cfg_t["actualizacion"] == {"modo": "avisar", "humo": []}, cfg_t["actualizacion"]
cfg = copy.deepcopy(cfg_t); cfg["fuente_cola"] = "etiquetas"   # sin tablero: lo «en curso» sale del registro y el progreso
tb = T.Tablero(cfg_t["tablero"]["owner"], cfg_t["tablero"]["numero"], cfg_t["tablero"].get("owner_tipo", "user"),
               cfg_t["gh_bin"])
it_na = tb.item_de_issue(cfg_t["repo"], NA)
assert it_na and it_na["estado"] == T.TODO, it_na
assert C.normalizar_actualizacion({"modo": "Automática"})["modo"] == "automatica"
assert C.normalizar_actualizacion({"modo": "raro"})["modo"] == "avisar"
class Proc:
    cola, gh = None, None
con = sqlite3.connect(C.DB_PATH); con.row_factory = sqlite3.Row
def cola_real():
    """El ciclo de verdad del coordinador sobre el tablero de demo (C.LAB, el del ensayo, para lo demás)."""
    C.LAB = LAB0
    try:
        return C.procesar_cola(cfg_t, "worktree")
    finally:
        C.LAB = lab
def na_sin_coger(res):
    assert NA in res.get("pausa_actualizacion", []), res
    assert C.obtener(con, cfg_t["repo"], NA) is None, dict(C.obtener(con, cfg_t["repo"], NA))
    assert tb.item_de_issue(cfg_t["repo"], NA)["estado"] == T.TODO
apartadas = []   # tarjetas de otras secciones y sus estados originales
hijos = []       # procesos lanzados por la prueba (se paran al terminar aunque algo falle)
try:
    C.LAB = lab
    C.CODIGO_ARRANQUE = head()

    # avisar: no toca nada
    r1 = integrar("docs/nuevo.md", "uno\n", "docs")
    cfg["actualizacion"] = {"modo": "avisar", "humo": []}
    assert C.revisar_actualizacion(cfg) is None and not C.PAUSA_ACTUALIZACION
    assert head() == C.CODIGO_ARRANQUE

    # pausar: el ciclo real del coordinador no coge la tarjeta de To Do y el panel ve el motivo con el botón
    cfg["actualizacion"] = {"modo": "pausar", "humo": []}
    assert C.revisar_actualizacion(cfg) is None
    assert "Actualizar ahora" in C.PAUSA_ACTUALIZACION, C.PAUSA_ACTUALIZACION
    na_sin_coger(cola_real())
    C.avisos_del_equipo(cfg, Proc(), con, {}, {})
    av = [a for a in D.leer_avisos(C.ESTADO) if a["id"] == "actualizacion"]
    assert av and av[0]["actualizar"] and "No cojo tareas nuevas" in av[0]["texto"], D.leer_avisos(C.ESTADO)
    assert C.revisar_actualizacion(cfg) is None and head() == C.CODIGO_ARRANQUE  # sigue esperando

    # pausar + «Actualizar ahora» con coordinador.py cambiado en local: no actualiza y la pausa sigue en ese ciclo
    (lab / "coordinador.py").write_text((lab / "coordinador.py").read_text() + "# cambio local\n")
    C.pedir_actualizacion()
    assert C.revisar_actualizacion(cfg) is None and head() == C.CODIGO_ARRANQUE
    assert "coordinador.py" in C.PAUSA_ACTUALIZACION and "No cojo tareas nuevas" in C.PAUSA_ACTUALIZACION, \
        C.PAUSA_ACTUALIZACION
    assert registro()[-1]["estado"] == "cambios-locales", registro()[-1]
    na_sin_coger(cola_real())
    C.avisos_del_equipo(cfg, Proc(), con, {}, {})
    av = [a for a in D.leer_avisos(C.ESTADO) if a["id"] == "actualizacion"]
    assert av and "coordinador.py" in av[0]["texto"] and av[0]["actualizar"], D.leer_avisos(C.ESTADO)
    g("checkout", "--", "coordinador.py", cwd=lab)

    # Ambos procesos arrancan con el commit antiguo y usan su propia ruta de reinicio.
    pd_lab = lab / "proyectos" / "demo"
    pd_lab.mkdir(parents=True)
    c_demo = json.loads((LAB0 / "proyectos" / "demo" / "config.json").read_text(encoding="utf-8"))
    c_demo.update(solapes={"respetar": False}, intervalo_consulta_s=1, actualizacion={"modo": "pausar", "humo": []})
    (pd_lab / "config.json").write_text(json.dumps(c_demo), encoding="utf-8")
    comun = {**E.equipo_cfg(), "actualizacion": c_demo["actualizacion"],
             "diagnosticos": {"comprobar_codigo_min": 0}}
    (lab / "equipo.json").write_text(json.dumps(comun), encoding="utf-8")
    apartadas.extend((it["item_id"], it["estado"]) for it in tb.items()
                     if it["abierta"] and it["estado"] in (T.TODO, T.DOING) and it["item_id"] != it_na["item_id"])
    for i, _ in apartadas:
        tb.mover(i, T.BACKLOG)

    def lanzar(cmd, nombre, env):
        with (d / f"{nombre}.log").open("w") as salida:
            p = subprocess.Popen([sys.executable, *cmd], cwd=lab, env=env, stdin=subprocess.DEVNULL,
                                 start_new_session=True, stdout=salida, stderr=subprocess.STDOUT)
        hijos.append(p)
        return p

    def esperar(descripcion, comprobar, procesos, segundos=90):
        fin = time.monotonic() + segundos
        while time.monotonic() < fin:
            if any(p.poll() is not None for p in procesos):
                break
            try:
                resultado = comprobar()
                if resultado:
                    return resultado
            except OSError:
                pass  # el panel puede estar arrancando o relanzándose
            time.sleep(0.2)
        logs = "\n".join(f.read_text(errors="replace")[-3000:] for f in sorted(d.glob("*.log")))
        raise AssertionError(f"{descripcion}\n{logs}")

    env = {k: v for k, v in os.environ.items() if k != "EQUIPO_IA_PROYECTO"}
    env["PYTHONUNBUFFERED"] = "1"
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    base = f"http://127.0.0.1:{puerto}"

    def leer(ruta):
        with urllib.request.urlopen(base + ruta, timeout=10) as resp:
            return resp.read().decode()

    panel = lanzar(["equipo.py", "panel", "--puerto", str(puerto), "--no-abrir"], "panel", env)
    coord = lanzar(["coordinador.py", "vigilar"], "coordinador",
                   {**env, "EQUIPO_IA_PROYECTO": "demo", "EQUIPO_IA_ENSAYO_DETENER_TRAS": "reservada"})

    def estado_pausado():
        estado = json.loads(leer("/api/estado"))
        return estado if any(a.get("actualizar") and "No cojo tareas nuevas" in a["texto"]
                             for pr in estado["proyectos"] for a in pr["atencion"]) else None

    anterior = esperar("El panel no mostró la pausa del coordinador", estado_pausado, (panel, coord))
    token = re.search(r'const TOKEN = "([^"]+)"', leer("/")).group(1)

    def cogida():
        try:
            rg = sqlite3.connect((pd_lab / "estado" / "registro.db").resolve().as_uri() + "?mode=ro", uri=True)
            try:
                return rg.execute("SELECT estado, paso FROM tareas WHERE issue=?", (NA,)).fetchone()
            finally:
                rg.close()
        except sqlite3.Error:
            return None

    assert not cogida() and tb.item_de_issue(cfg_t["repo"], NA)["estado"] == T.TODO
    assert head() == C.CODIGO_ARRANQUE

    # El navegador ejecuta cargar() de panel.html contra el servidor antes y después del exec.
    node = shutil.which("node")
    assert node, "hace falta node para comprobar la reconexión del navegador de panel.html"
    h = (orig / "panel.html").read_text(encoding="utf-8")
    js = "\n".join([
        "const BASE = process.argv[2], TOKEN_VIEJO = process.argv[3];",
        "let datos = null, guardados = 0; const recargas = [], pintadas = [], esperas = [];",
        "const caja = () => ({textContent: '', hidden: true});",
        "const cajas = {}; const document = {title: '', getElementById: id => cajas[id] = cajas[id] || caja()};",
        "const location = {reload: () => recargas.push(1)};",
        "const pintar = () => pintadas.push(datos.instancia); const pintarSelectorCocina = () => {};",
        "const fetch = url => globalThis.fetch(BASE + url);",
        "const setTimeout = (f, ms) => { esperas.push(ms); globalThis.setTimeout(f, 200); };  // 3 s → 0,2 s",
        "const dormir = ms => new Promise(r => globalThis.setTimeout(r, ms));",
        re.search(r"let instancia = null.*?;", h).group(0),
        re.search(r"async function cargar\(forzar\) \{.*?\n\}", h, re.S).group(0),
        "(async () => {",
        "  await cargar(false);",
        "  if (!instancia || recargas.length || pintadas.length !== 1) throw new Error('primera carga ' + pintadas);",
        "  console.log('CONECTADO ' + instancia);",
        "  const fin = Date.now() + 240000;",
        "  while (!recargas.length && Date.now() < fin) { if (!reconectando) await cargar(false); await dormir(300); }",
        "  if (recargas.length !== 1 || esperas.some(ms => ms > 5000)",
        "      || pintadas.some(i => i !== instancia))",
        "    throw new Error(`reconexión: recargas=${recargas.length} esperas=${esperas}`);",
        "  const nueva = (await (await globalThis.fetch(BASE + '/api/estado')).json()).instancia;",
        "  const pagina = await (await globalThis.fetch(BASE + '/')).text();",
        "  console.log(['OK', instancia, nueva, pagina.includes(TOKEN_VIEJO) ? 'token-viejo' : 'token-nuevo'].join(' '));",
        "  process.exit(0);",
        "})().catch(e => { console.error(e.message); process.exit(1); });"])
    (d / "reconexion.js").write_text(js, encoding="utf-8")
    navegador = subprocess.Popen([node, str(d / "reconexion.js"), base, token],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    hijos.append(navegador)
    assert select.select([navegador.stdout], [], [], 30)[0], "El navegador no se conectó al panel inicial"
    assert navegador.stdout.readline().strip() == f"CONECTADO {anterior['instancia']}"
    req = urllib.request.Request(base + "/api/actualizar", data=b"{}",
                                 headers={"X-Token": token, "Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        r = json.load(resp)
    assert r["estado"] == "pedida" and "demo" in r["texto"], r

    esperar("El coordinador relanzado no recogió la tarea pendiente",
            lambda: cogida() == ("en_curso", "reservada")
            and tb.item_de_issue(cfg_t["repo"], NA)["estado"] == T.DOING, (coord,))
    log_coord = (d / "coordinador.log").read_text(errors="replace")
    assert log_coord.count("actualización: pausar") == 2, log_coord[-3000:]
    assert head() == r1 and not C.pedido_actualizar_path().exists()
    assert registro()[-1]["estado"] == "hecha" and registro()[-1]["despues"] == r1, registro()[-1]

    salida, errores = navegador.communicate(timeout=90)
    estado = json.loads(leer("/api/estado"))
    assert panel.poll() is None and estado["instancia"] != anterior["instancia"], estado
    assert navegador.returncode == 0 and salida.split() == [
        "OK", anterior["instancia"], estado["instancia"], "token-nuevo"], (salida, errores)
    assert estado["actualizacion"]["local"] == r1[:10], estado["actualizacion"]

    (pd_lab / "estado" / "DETENER").write_text("ensayo")
    assert coord.wait(30) == 0, (d / "coordinador.log").read_text(errors="replace")
    panel.terminate()
    panel.wait(30)
    tb.mover(it_na["item_id"], T.BACKLOG)
    shutil.rmtree(pd_lab)
    (lab / "equipo.json").unlink()

    # automática: espera a lo que hay en curso o en Doing; sin nada, se actualiza sola y queda registrado
    cfg["actualizacion"] = cfg_t["actualizacion"] = {"modo": "automatica", "humo": []}
    r2 = integrar("docs/nuevo.md", "dos\n", "docs 2")
    # a) coordinador vivo de otro proyecto con una tarea en marcha
    ocupado = subprocess.Popen(["sleep", "60"], start_new_session=True)
    hijos.append(ocupado)
    est = lab / "proyectos" / "otro" / "estado"; est.mkdir(parents=True)
    (est / "coordinador.lock").write_text(json.dumps({"pid": ocupado.pid}))
    (est / "progreso.json").write_text(json.dumps({"pid": ocupado.pid, "tareas": {"7": {"issue": 7}}}))
    assert C.revisar_actualizacion(cfg) is None
    assert "otro #7" in C.PAUSA_ACTUALIZACION and head() == r1, C.PAUSA_ACTUALIZACION
    ocupado.kill(); ocupado.wait()
    # b) una tarea empezada y sin terminar cuyo coordinador está parado (registro en_curso, sin proceso)
    est = lab / "proyectos" / "parado" / "estado"; est.mkdir(parents=True)
    reg = sqlite3.connect(est / "registro.db")
    reg.execute("CREATE TABLE tareas(repo TEXT, issue INTEGER, estado TEXT, pid INTEGER)")
    reg.execute("INSERT INTO tareas VALUES ('x/y', 5, 'en_curso', 999999)"); reg.commit()
    assert C.revisar_actualizacion(cfg) is None
    assert "parado #5" in C.PAUSA_ACTUALIZACION and head() == r1, C.PAUSA_ACTUALIZACION
    reg.execute("UPDATE tareas SET estado='revision'"); reg.commit(); reg.close()
    # c) A tiene un tablero vacío. B tiene otro tablero con una tarjeta abierta en Doing y su coordinador parado.
    tb.mover(it_na["item_id"], T.DOING)
    pa = lab / "proyectos" / "demo"
    pb = lab / "proyectos" / "b"
    pa.mkdir()
    pb.mkdir()
    tablero_b = cfg_t["tablero"]
    creado = subprocess.run(cfg_t["gh_bin"] + ["project", "create", "--owner", tablero_b["owner"],
                            "--title", "Tablero vacío #161", "--format", "json"],
                            check=True, capture_output=True, text=True)
    cfg_a = {**cfg_t, "tablero": {**tablero_b, "numero": json.loads(creado.stdout)["number"]}}
    (pa / "config.json").write_text(json.dumps(cfg_a))
    (pb / "config.json").write_text(json.dumps({"tablero": tablero_b}))
    (lab / "equipo.json").write_text(json.dumps({"fuente_cola": "tablero", "gh_bin": cfg_t["gh_bin"]}))
    assert C.revisar_actualizacion(cfg_a) is None
    assert f"b #{NA}" in C.PAUSA_ACTUALIZACION and head() == r1, C.PAUSA_ACTUALIZACION
    (pb / "config.json").write_text("{roto")
    assert C.revisar_actualizacion(cfg_a) is None
    assert "tablero de b sin leer" in C.PAUSA_ACTUALIZACION and head() == r1, C.PAUSA_ACTUALIZACION
    (pb / "config.json").write_text(json.dumps({"tablero": tablero_b}))
    # d) #194: esa misma tarjeta, abierta en Doing, pasa a ser una madre dividida (con su registro «dividida»):
    # no cuenta como en curso y la actualización automática encuentra el hueco y se aplica
    st_gh = os.environ["FAKE_GH_STATE"]; clave_na = f"{cfg_t['repo']}#{NA}"
    s_gh = json.load(open(st_gh)); cuerpo_na = s_gh["issues"][clave_na]["body"]
    s_gh["issues"][clave_na]["body"] = cuerpo_na + "\n\n### Subtareas\n\n- #900001 parte 1\n- #900002 parte 2\n"
    json.dump(s_gh, open(st_gh, "w"), indent=1)
    (pb / "estado").mkdir()
    reg = sqlite3.connect(pb / "estado" / "registro.db")
    reg.execute("CREATE TABLE tareas(repo TEXT, issue INTEGER, estado TEXT, pid INTEGER)")
    reg.execute("INSERT INTO tareas VALUES (?, ?, 'dividida', NULL)", (cfg_t["repo"], NA)); reg.commit(); reg.close()
    try:
        na_doing = next(it for it in tb.items() if it["numero"] == NA)
        assert na_doing["estado"] == T.DOING and na_doing["abierta"] and T.es_madre(na_doing), na_doing
        assert C.revisar_actualizacion(cfg_a) == "reiniciar" and head() == r2, C.PAUSA_ACTUALIZACION
        assert f"#{NA}" not in C.PAUSA_ACTUALIZACION, C.PAUSA_ACTUALIZACION
    finally:
        s_gh = json.load(open(st_gh)); s_gh["issues"][clave_na]["body"] = cuerpo_na
        json.dump(s_gh, open(st_gh, "w"), indent=1)
        tb.mover(it_na["item_id"], T.BACKLOG)
    shutil.rmtree(pa)
    shutil.rmtree(pb)
    (lab / "equipo.json").unlink()
    assert registro()[-1]["estado"] == "hecha" and "coordinador demo" in registro()[-1]["quien"], registro()[-1]
    C.CODIGO_ARRANQUE = r2

    leccion = next((lab / "lecciones").glob("*.md"))
    r3 = integrar(leccion.relative_to(lab), "- Regla general incorporada en remoto.\n", "lecciones 3")
    (lab / "coordinador.py").write_text((lab / "coordinador.py").read_text() + "# cambio local\n")
    assert C.revisar_actualizacion(cfg) is None and head() == r2
    assert registro()[-1]["estado"] == "cambios-locales" and registro()[-1]["cambios"] == ["coordinador.py"], registro()[-1]
    assert not C.PAUSA_ACTUALIZACION                       # en automática el equipo sigue con el código que tiene
    C.avisos_del_equipo(cfg, Proc(), con, {}, {})
    av = [a for a in D.leer_avisos(C.ESTADO) if a["id"] == "actualizacion"]
    assert av and "coordinador.py" in av[0]["texto"], D.leer_avisos(C.ESTADO)
    g("checkout", "--", "coordinador.py", cwd=lab)
    leccion.write_text(leccion.read_text() + "- Regla general del laboratorio.\n- ejemplo.py: Hallazgo local.\n")
    copias, movidas = C.L.limpiar(lab, leccion.stem)
    assert movidas == 1 and "Hallazgo local" in copias[0].read_text()
    assert not g("status", "--porcelain", "--", "lecciones", cwd=lab)
    assert C.revisar_actualizacion(cfg) == "reiniciar" and head() == r3
    assert "Regla general incorporada en remoto." in leccion.read_text()
    assert "Regla general del laboratorio." in C.L.leer(lab, leccion.stem)
    C.CODIGO_ARRANQUE = r3

    # la comprobación de humo falla tras el pull: vuelve al commit anterior, avisa y no lo reintenta solo
    r4 = integrar("coordinador.py", "\ndef roto(:\n", "rompe el coordinador")
    n = len(registro())
    assert C.revisar_actualizacion(cfg) is None and head() == r3
    assert registro()[-1]["estado"] == "humo" and "vuelto a" in registro()[-1]["texto"], registro()[-1]
    assert C.leer_estado_actualizacion()["fallido"] == r4 and "def roto" not in (lab / "coordinador.py").read_text()
    assert "Regla general del laboratorio." in C.L.leer(lab, leccion.stem)
    assert C.revisar_actualizacion(cfg) is None and len(registro()) == n + 1   # el mismo commit no se reintenta
    assert not C.PAUSA_ACTUALIZACION                                             # y el equipo sigue trabajando

    # panel: se relanza solo cuando el código del laboratorio cambia (fuera de «avisar»)
    E.cfg_actualizacion = lambda: {"git_bin": ["git"], "actualizacion": {"modo": "automatica", "humo": []}}
    P.PANEL_ARRANQUE = r2
    E.LAB = lab
    assert P.toca_relanzar() is True
    P.PANEL_ARRANQUE = r3
    assert P.toca_relanzar() is False
    P.PANEL_ARRANQUE = r2
    E.cfg_actualizacion = lambda: {"git_bin": ["git"], "actualizacion": {"modo": "avisar", "humo": []}}
    assert C.leer_estado_actualizacion()["reiniciar_a"] == r3
    assert P.toca_relanzar() is True                     # en «avisar», sí si el pull lo hizo «Actualizar ahora»…
    C._guardar_estado_actualizacion(reiniciar_a="")
    assert P.toca_relanzar() is False                    # …y no si fue un `git pull` a mano
    ea = P.estado_actualizacion()
    assert ea["nuevo"] is True and ea["fallido"] == r4[:10] and ea["ultimo"]["estado"] == "humo", ea
finally:
    for p in hijos:   # el panel y el coordinador relanzados, y el «navegador», si algo falló a medias
        if p.poll() is None:
            try:
                os.killpg(p.pid, 9)
            except OSError:
                p.kill()
            p.wait()
    try:   # la tarjeta de la prueba no debe cogerla ningún ensayo posterior
        tb.mover(it_na["item_id"], T.BACKLOG)
    except Exception:
        pass
    for i, estado in apartadas:
        try:
            tb.mover(i, estado)
        except Exception:
            pass
PY


python3 - "$S.ajeno" <<'PY' && ok "coordinador: red, dependencias y pruebas con su comentario y árbol; log de la CI sin secretos; cuota sin arreglo automático sin promesas; index.lock ajeno intacto y sin «Esperar»; CI en rojo aunque el log cite index.lock" || mal "comentarios del coordinador por caso / index.lock ajeno"
import os, subprocess, sys, time
from pathlib import Path
os.environ["EQUIPO_IA_PROYECTO"] = "demo"
import coordinador as C
class GH:
    def __init__(self): self.com = []
    def comentar(self, n, cuerpo): self.com.append((n, cuerpo))
class Cola:
    def bloquear(self, *a): pass
    def desbloquear(self, *a): pass
def proc(cfg):
    p = object.__new__(C.Procesador)
    p.cfg, p.repo, p.gh, p.cola, p.git_lock = cfg, cfg["repo"], GH(), Cola(), C.threading.Lock()
    return p
cfg = C.cargar_config()
con = C.db()
p = proc(cfg)
# Bloqueos preparados: aquí solo se comprueba la forma del aviso (intentos, <details>…). Que el coordinador provoque y
# detecte de verdad la red caída, las dependencias pendientes y las pruebas en rojo se ensaya de punta a punta más
# abajo (#78), contra el GitHub simulado.
casos = {9801: (C.Bloqueo("Error de red persistente", "Comprueba la conexión y ejecuta `reanudar`.", "timeout"),
                "**Diagnóstico: Error de red**", "- ⭐ **A. Reanudar** (recomendada)"),
         9802: (C.Bloqueo("Dependencias pendientes: #2", "Espera a #2.", ""),
                "**Diagnóstico: Dependencias pendientes**", "- ⭐ **A. Esperar a las dependencias** (recomendada)"),
         9803: (C.Bloqueo("Pruebas fallidas: código 1", "Revisa la salida y ejecuta `reanudar`.", "FAILED test_x"),
                "**Diagnóstico: Pruebas fallidas**", "- ⭐ **A. Reintentar con el agente** (recomendada)")}
def en_ejecucion(n, b):   # como `procesar`: la tarea trabaja (progreso en curso), falla y se bloquea
    C.progreso_iniciar(n, "claude", C.ESTADO / f"wt-{n}")
    try:
        p._bloquear(con, n, b)
    finally:
        C.progreso_quitar(n)
for n, (b, titulo, rec) in casos.items():
    en_ejecucion(n, b)
    cuerpo = [c for m, c in p.gh.com if m == n]
    assert len(cuerpo) == 1 and titulo in cuerpo[0] and "· @oscar" in cuerpo[0] and rec in cuerpo[0], (n, p.gh.com)
    assert "intento ·" not in cuerpo[0], cuerpo[0]
    # #137: empieza por «Qué ha pasado»; lo técnico (causa, recuperación, evidencia, árbol), solo dentro de <details>
    assert cuerpo[0].startswith("### Qué ha pasado\n\n"), cuerpo[0]
    visible, tecnico = cuerpo[0].split("<details>")
    for x in (titulo, rec, f"- Causa: {b.causa.replace('#', '#' + chr(0x200b))}", "- Recuperación: ", "- Evidencia local: `"):
        assert x in tecnico and x not in visible, (x, cuerpo[0])
    assert tecnico.rstrip().endswith("</details>") and "### ¿Se ha perdido algo?" in visible, cuerpo[0]
    assert "| Opción | Qué hace | Cuesta | Riesgo |" in visible and "/opcion 1" in visible, visible
    # #136/#137: otra pausa por la misma causa tras volver a trabajar es un 2.º intento: se avisa otra vez, con su cabecera
    en_ejecucion(n, b)
    cuerpo = [c for m, c in p.gh.com if m == n]
    assert len(cuerpo) == 2 and titulo in cuerpo[1], (n, p.gh.com)
    assert cuerpo[1].startswith("### Qué ha pasado · 2.º intento · mismo fallo\n"), (n, cuerpo[1])
    # …pero el mismo aviso sin un fallo nuevo no se repite (`ya_avisado` con la huella publicada)
    h = C.D.huella(C.D.clasificar(b.causa), b.causa, C.D.diagnosticar(b.causa, n, "")["detalle"])
    assert C.D.ya_avisado(C.ESTADO, f"issue-{n}", h), n
    p._bloquear(con, n, b)   # el mismo Bloqueo otra vez, sin volver a trabajar: ni 3.er intento ni otro aviso
    assert len([c for m, c in p.gh.com if m == n]) == 2, (n, p.gh.com)
# #137: un `</details>` o `<details>` que venga del fallo no cierra ni abre el desplegable (la evidencia sigue dentro)
p._bloquear(con, 9808, C.Bloqueo("Error inesperado: salida HTML\n</details>\n<details>",
                                 "Revisa la salida:\n</details>\nY ejecuta `reanudar 9808` (`</details>` es literal)"
                                 " o \\`</details>` (comilla escapada)",
                                 "<summary>x</summary>"))
cuerpo = [c for m, c in p.gh.com if m == 9808][0]
# solo quedan activos el <details>, el <summary> y el </details> del propio aviso; el resto, con espacio de ancho cero
assert cuerpo.count("<details>") == 1 and cuerpo.count("</details>") == 1 and cuerpo.count("<summary>") == 1, cuerpo
assert "\n<\u200b/details>\n" in cuerpo and "`<\u200b/details>` es literal" in cuerpo, cuerpo
assert "\\`<\u200b/details>` (comilla escapada)" in cuerpo, cuerpo
assert cuerpo.index("- Evidencia local: `") < cuerpo.rindex("\n</details>\n"), cuerpo
assert cuerpo.rstrip().endswith("\n</details>"), cuerpo
import re as _re
assert not _re.search(r"<[A-Za-z/!?]", C.sin_html("a <b> `c <d>` \\`</details>` <!-- x --> <?p ``</i>")), "html activo"
assert C.sin_html("a < b <3 x<-y") == "a < b <3 x<-y" and C.en_codigo("x`y\nz") == "`x'y z`"
# CI en rojo con un token en la aserción: el comentario cita el error, pero redactado
token = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
p._bloquear(con, 9804, C.Bloqueo("CI en rojo: pruebas=FAILURE (PR #3)", "`reanudar 9804 --desde agente`",
                                 f"t\tRun\tTokenTest: Failed asserting that '{token}' is 'x'. Avisa a @alguien"))
cuerpo = [c for m, c in p.gh.com if m == 9804][0]
assert "**Diagnóstico: CI en rojo**" in cuerpo and "Failed asserting that" in cuerpo, cuerpo
assert token not in cuerpo and token[:6] in cuerpo and "@alguien" not in cuerpo, cuerpo
# Cuota con arreglar_solos desactivado: no se programa nada y el comentario no promete reanudarse sola
p2 = proc(dict(cfg, diagnosticos={"arreglar_solos": False}))
p2._bloquear(con, 9805, C.Bloqueo("Cuota agotada o límite de uso alcanzado", "`reanudar 9805`", "usage limit"))
cuerpo = p2.gh.com[0][1]
assert "**Diagnóstico: Cuota agotada**" in cuerpo and "se reanuda sola" not in cuerpo and "**A. Esperar**" not in cuerpo, cuerpo
assert "- ⭐ **A. Reanudar cuando se renueve la cuota** (recomendada)" in cuerpo, cuerpo
# index.lock viejo citado en el error pero de OTRO repositorio: no se borra ni se reanuda la tarea
d = Path(sys.argv[1]); d.mkdir(parents=True, exist_ok=True)
for r in ("otro", "tarea"):
    subprocess.run(["git", "init", "-q", str(d / r)], check=True)
ajeno = d / "otro" / ".git" / "index.lock"; ajeno.write_text(""); os.utime(ajeno, (time.time() - 3600,) * 2)
fila = {"issue": 9806, "causa": f"Error inesperado: git add -A falló: fatal: Unable to create '{ajeno}': File exists.", "tiempos": "{}",
        "pr_numero": None, "rama": "agente/issue-9806", "worktree": str(d / "tarea"), "rama_base": "main", "paso": "agente"}
class Con:
    def execute(self, *a): return self
    def fetchall(self): return [fila]
p3 = proc(cfg); resumen = {}
p3.arreglos_automaticos(Con(), resumen)
assert C.D.clasificar(fila["causa"]) == "index-lock"   # el reparador sí entra en el caso: lo frena la ruta ajena
assert ajeno.exists() and not resumen and not p3.gh.com, (resumen, p3.gh.com)
# …y el diagnóstico de ese cerrojo ajeno no recomienda esperar a un arreglo que nunca llegará
p3._bloquear(con, 9806, C.Bloqueo(fila["causa"], "`reanudar 9806`", ""))
cuerpo = [c for m, c in p3.gh.com if m == 9806][0]
assert "**Diagnóstico: index.lock olvidado**" in cuerpo and "**A. Esperar al ciclo siguiente**" not in cuerpo, cuerpo
assert "- ⭐ **A. Retirarlo tú** (recomendada)" in cuerpo and "no lo va a retirar solo" in cuerpo, cuerpo
# CI en rojo cuyo log menciona un index.lock y commit_refs: manda la causa (CI en rojo), igual que en el reparador
p._bloquear(con, 9807, C.Bloqueo("CI en rojo: pruebas=FAILURE (PR #7)", "`reanudar 9807 --desde agente`",
                                 "t\tRun\tGitTest: Failed asserting that index.lock exists.\nfatal error in commit_refs"))
cuerpo = [c for m, c in p.gh.com if m == 9807][0]
assert "**Diagnóstico: CI en rojo**" in cuerpo and "- ⭐ **A. Reintentar con el agente** (recomendada)" in cuerpo, cuerpo
PY

