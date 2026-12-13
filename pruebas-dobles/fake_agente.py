#!/usr/bin/env python3
"""Doble de claude (prompt por stdin) y opencode (prompt por --file). Escribe archivos según la tarea."""
import json, os, sys
from pathlib import Path

a = sys.argv[1:]
modo = os.environ.get("FAKE_AGENTE_MODO", "ok")
# Antes de cualquier rama (también la del traductor, #162): una credencial heredada es un fallo (código 3).
leak = [k for k in os.environ if k.startswith(("ANTHROPIC_", "OPENAI_"))]
if leak:
    print("FUGA DE CREDENCIALES:", leak, file=sys.stderr)
    sys.exit(3)
if a[:1] == ["models"]:  # `opencode models`: catálogo de OpenCode (FAKE_OPENCODE_MODELOS, separados por comas)
    servicio = os.environ.get("FAKE_OPENCODE_SERVICIO", "ok")  # caido: el servicio no arranca (lista: sí, a medias)
    if servicio == "caido":
        print("Error: failed to start server on port 4096 (ECONNREFUSED)", file=sys.stderr)
        sys.exit(1)
    print("\n".join(os.environ.get("FAKE_OPENCODE_MODELOS", "ollama/qwen2.5-coder:14b").split(",")))
    if servicio == "lista":
        print("Error: failed to start server on port 4096", file=sys.stderr)
        sys.exit(1)
    sys.exit(0)
if a[:1] == ["run"] and "--file" not in a and len(a) > 1 and a[-1].startswith("Explica en español"):
    # Traductor de avisos (#136/#137): `opencode run [--standalone] --model M <petición>`, con la petición como último
    # argumento. Devuelve una frase fija (FAKE_TRADUCTOR_FRASE) y anota cada petición en FAKE_TRADUCTOR_LOG.
    # FAKE_TRADUCTOR_MODO: falla (sale con error) o tecnico (texto con palabras prohibidas) → el aviso usa la plantilla.
    if os.environ.get("FAKE_TRADUCTOR_LOG"):
        with open(os.environ["FAKE_TRADUCTOR_LOG"], "a", encoding="utf-8") as f:
            f.write(json.dumps({"modelo": a[a.index("--model") + 1] if "--model" in a[:-1] else None,
                                "cwd": os.getcwd(), "peticion": a[-1]}, ensure_ascii=False) + "\n")
    modo_tr = os.environ.get("FAKE_TRADUCTOR_MODO", "ok")
    if modo_tr == "falla":
        print("Error: el modelo no responde", file=sys.stderr)
        sys.exit(1)
    if modo_tr == "tecnico":
        print("El merge falló en la rama por un index.lock del worktree.")
        sys.exit(0)
    print(os.environ.get("FAKE_TRADUCTOR_FRASE",
                         "El equipo paró la tarea porque una comprobación automática dio un resultado distinto al esperado."))
    sys.exit(0)


def raiz_git() -> Path:
    """Como OpenCode de verdad: trabaja en la raíz git del directorio actual (FAKE_OPENCODE_RAIZ_GIT=1)."""
    import subprocess as _sp
    r = _sp.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    return Path(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else Path.cwd()


def raiz_hacia_arriba() -> Path:
    """Como el OpenCode del fallo #142: busca hacia arriba una CARPETA `.git` y toma ese directorio como proyecto. El
    `.git` de un worktree es un archivo, así que lo salta; sin ninguna carpeta `.git` encima, se queda donde está."""
    aqui = Path.cwd().resolve()
    return next((d for d in (aqui, *aqui.parents) if (d / ".git").is_dir()), aqui)


if "--file" in a:
    if os.environ.get("FAKE_OPENCODE_EXIGE_CONFIG") == "1" \
            and not Path(os.environ.get("OPENCODE_CONFIG") or "/nonexistent").is_file():
        # #142: con el worktree fuera del lab, OpenCode solo ve opencode.json si el coordinador se lo pasa
        print("OPENCODE SIN opencode.json DEL LABORATORIO (OPENCODE_CONFIG)", file=sys.stderr)
        sys.exit(6)
    prompt = Path(a[a.index("--file") + 1]).read_text(encoding="utf-8")
    if os.environ.get("FAKE_AGENTE_TURNOS"):  # cada invocación de opencode: modelo, --standalone, inicio y fin
        import time as _t
        ini = _t.time()
        _t.sleep(float(os.environ.get("FAKE_AGENTE_TURNO_S", "1")))
        n_issue = (__import__("re").search(r"issue #(\d+)", prompt) or [None, "0"])[1]
        with open(os.environ["FAKE_AGENTE_TURNOS"], "a", encoding="utf-8") as f:
            f.write(json.dumps({"issue": int(n_issue), "modelo": a[a.index("--model") + 1] if "--model" in a else None,
                                "standalone": "--standalone" in a, "revisor": "plan" in a,
                                "ini": ini, "fin": _t.time()}) + "\n")
    import urllib.request
    urllib.request.urlopen(os.environ.get("FAKE_OLLAMA", "http://127.0.0.1:11999") + "/api/tags", timeout=2)
else:
    prompt = sys.stdin.read()
def comprobar_estandares() -> None:
    """#96: con `.equipo-ia/estandares/*.md` en el worktree, el coordinador debe dejar al agente la skill de Claude,
    la de OpenCode y la sección marcada de AGENTS.md. Si falta algo, el doble falla (código 5)."""
    if not any(Path(".equipo-ia/estandares").glob("*.md")):
        return
    faltan = [s for s in (".claude/skills/estandares-proyecto/SKILL.md", ".opencode/skills/estandares-proyecto/SKILL.md")
              if not Path(s).is_file() or "name: estandares-proyecto" not in Path(s).read_text(encoding="utf-8")]
    agents = Path("AGENTS.md")
    if not agents.is_file() or "<!-- equipo-ia:estandares:inicio" not in agents.read_text(encoding="utf-8"):
        faltan.append("AGENTS.md (sección de estándares)")
    if faltan:
        print("FALTAN LAS SKILLS DE ESTÁNDARES:", faltan, file=sys.stderr)
        sys.exit(5)


comprobar_estandares()
# #176: Claude como autor sin cuota (FAKE_CLAUDE_CUOTA). hora: límite de uso con hora de renovación futura (la hora
# simulada EQUIPO_AHORA, o la real, + FAKE_CUOTA_ESPERA_S); sinhora: límite de uso sin decir cuándo se renueva.
# Solo claude (prompt por stdin) y solo como autor: el revisor y el planificador responden como siempre.
cuota_claude = os.environ.get("FAKE_CLAUDE_CUOTA", "")
if cuota_claude and "--file" not in a and "=== REVISIÓN ENTRE AGENTES" not in prompt \
        and "=== PLANIFICACIÓN DE SUBTAREAS" not in prompt:
    import time as _t
    if cuota_claude == "hora":
        base = float(os.environ.get("EQUIPO_AHORA") or _t.time())
        renueva = int(base) + int(os.environ.get("FAKE_CUOTA_ESPERA_S", "3600"))
        print(f"Claude AI usage limit reached|{renueva}", file=sys.stderr)
    else:
        print("You've hit your usage limit. Try again later.", file=sys.stderr)
    sys.exit(1)
if modo == "cuota":
    print("Claude AI usage limit reached|1700000000", file=sys.stderr)
    sys.exit(1)
def evento(ev: dict, texto: str) -> None:
    """claude (stdin) emite eventos stream-json; opencode (--file), texto tal cual. Siempre con flush."""
    print(texto if "--file" in a else json.dumps(ev), flush=True)


def responder(texto: str) -> None:
    evento({"type": "result", "subtype": "success", "is_error": False, "result": texto, "total_cost_usd": 0.0}, texto)


if "=== PLANIFICACIÓN DE SUBTAREAS" in prompt:
    # Planificador (#68), en solo lectura. La marca [PLAN:…] del objetivo elige el guion: escribe (escribe un archivo
    # la primera vez), invalido (JSON roto la primera vez), escribe2 (escribe SIEMPRE, pero devuelve un plan válido:
    # la escritura invalida la ronda igual y hay Bloqueo tras la repetición), invalido2 (JSON roto siempre),
    # fuera (pide un archivo fuera de los permitidos), grande (#187: la primera subtarea, sugerida a local, lleva
    # datos/grande-187.txt, de 120 KB). Sin marca: una subtarea por cada dos archivos de código, en
    # orden, con el agente sugerido alternando local y claude.
    import re as _re
    if {"acceptEdits", "--auto", "Read,Edit,Write,Glob,Grep"} & set(a):
        print("EL PLANIFICADOR TIENE PERMISOS DE ESCRITURA:", a, file=sys.stderr)
        sys.exit(4)
    issue = _re.search(r"issue #(\d+)", prompt).group(1)
    guion = (_re.search(r"\[PLAN:(\w+)\]", prompt) or [None, ""])[1]
    Path(os.environ.get("FAKE_AGENTE_LOG", "/dev/null")).open("a").write(f"planificar #{issue}\n")
    marca = Path(os.environ["FAKE_GH_STATE"] + f".plan-{guion}-{issue}")
    primera = not marca.exists()
    marca.write_text("1")
    if guion == "escribe2":
        Path("escrito-por-el-planificador.txt").write_text("no debería\n")  # y sigue: devuelve un plan válido
    elif guion == "escribe" and primera:
        Path("escrito-por-el-planificador.txt").write_text("no debería\n")
        responder("He escrito un archivo.\n```json\n{\"subtareas\": []}\n```")
        sys.exit(0)
    if guion in ("invalido", "invalido2") and (primera or guion == "invalido2"):
        responder("Plan: {\"subtareas\": [ {\"titulo\": \"a\", ]")
        sys.exit(0)
    bloque = prompt.split("Archivos permitidos:\n", 1)[1].split("\n\n", 1)[0]
    archivos = [l[2:].strip() for l in bloque.splitlines() if l.startswith("- ")]
    codigo = [x for x in archivos if not (x.startswith("docs/") or x.endswith(".md") or "ensayo" in x
                                          or x.startswith("datos/"))]
    grupos = [codigo[i:i + 2] for i in range(0, len(codigo), 2)]
    subtareas = [{"titulo": f"Parte {k} de la tarea {issue}",
                  "objetivo": f"Crea el archivo docs/parte-{issue}-{k}.md con un título. " + " ".join(
                      f"[COLA:{x}={k}]" for x in g if _re.fullmatch(r"[\w./-]+", x)),
                  "archivos": [f"docs/parte-{issue}-{k}.md", *g],
                  "criterios": [f"existe docs/parte-{issue}-{k}.md"],
                  "agente": "local" if k % 2 else "claude"} for k, g in enumerate(grupos, 1)]
    if guion == "fuera":
        subtareas[0]["archivos"].append("/etc/passwd")
    if guion == "grande":  # #187: sugiere a local una subtarea con un archivo de datos de 120 KB
        subtareas[0]["archivos"].append("datos/grande-187.txt")
        subtareas[0]["agente"] = "local"
    responder("Divido la tarea en partes pequeñas.\n```json\n"
              + json.dumps({"subtareas": subtareas}, ensure_ascii=False) + "\n```")
    sys.exit(0)
if "=== REVISIÓN ENTRE AGENTES" in prompt:
    # Revisor. La marca [REV:…] del objetivo elige el guion: corrige (falla la ronda 1), escala (fallan la 1 y la 2),
    # agota (fallan todas), edita / intenta (escribe, o lo intenta, la primera vez), ilegible (primer veredicto roto),
    # cuotaoc (el primer revisor opencode de la issue agota la cuota).
    import re as _re
    if {"acceptEdits", "--auto", "Read,Edit,Write,Glob,Grep"} & set(a):
        print("EL REVISOR TIENE PERMISOS DE ESCRITURA:", a, file=sys.stderr)
        sys.exit(4)
    ronda = int(_re.search(r"ronda (\d+) de", prompt).group(1))
    issue = _re.search(r"issue #(\d+)", prompt).group(1)
    guion = (_re.search(r"\[REV:(\w+)\]", prompt) or [None, ""])[1]
    m = _re.search(r"Crea el archivo (docs/\S+?\.md)", prompt)
    ruta = m.group(1) if m else "src/x.py"
    marca = Path(os.environ["FAKE_GH_STATE"] + f".rev-{guion}-{issue}")
    primera = not marca.exists()
    if guion == "cuotaoc" and "--file" in a and primera:  # el primer revisor opencode de la issue agota la cuota
        marca.write_text("1")
        print("Error: usage limit reached for this model", file=sys.stderr)
        sys.exit(1)
    if "PASO-A-PASO" in prompt:  # «Cocina abierta» (#64): el revisor también abre el archivo antes de opinar
        evento({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Read", "input": {"file_path": ruta}}]}}, f"Read {ruta}")
    if guion in ("edita", "intenta", "ilegible") and primera:
        marca.write_text("1")
        if guion == "ilegible":
            responder("Me parece bien todo, sin más.")
            sys.exit(0)
        if guion == "edita":
            Path("escrito-por-el-revisor.txt").write_text("no debería\n")
            Path(ruta).write_text("# Cambiado por el revisor\n")
        else:
            evento({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": "Edit", "input": {"file_path": ruta}}]}}, f"Edit {ruta}")
    # Criterio de revisión (#53): sinrepro (bloqueante sin como_reproducir en la ronda 1), nuevo (bloqueante real en la
    # ronda 1 y, en la 2, otro bloqueante «nuevo» en EL MISMO archivo: no es pendiente ni regresión aunque el archivo
    # tuviera un bloqueante en la ronda 1), limpio (sin hallazgos).
    # Revisión que converge (#71): carrera (bloqueante de la ronda 1 que es una carrera entre procesos, con
    # como_reproducir), ronda3 (bloqueantes reales en las rondas 1 y 2 y, en la 3, uno que no cita ningún criterio),
    # laxa (bloqueante de uso normal sin criterio en la ronda 1), crece (bloqueante real en la ronda 1; la corrección
    # del autor infla el diff).
    falla = {"corrige": ronda == 1, "escala": ronda <= 2, "agota": True, "sinrepro": ronda == 1,
             "nuevo": ronda <= 2, "carrera": ronda == 1, "ronda3": ronda <= 3, "laxa": ronda == 1,
             "crece": ronda == 1}.get(guion, False)
    bloq = {"gravedad": "bloqueante", "archivo": ruta, "detalle": f"Falta la explicación ({guion}, ronda {ronda}), @oscar #1",
            "como_reproducir": f"Abre {ruta}: no explica qué hace (criterio de la tarea)",
            "clase": "criterio", "criterio": f"existe {ruta}"}
    if ronda > 1:
        bloq["relacion"] = "pendiente"
    if guion == "sinrepro":
        del bloq["como_reproducir"]
    if guion == "nuevo" and ronda == 2:
        bloq = {"gravedad": "bloqueante", "archivo": ruta, "relacion": "nuevo",
                "detalle": "Caso rarísimo (nuevo, ronda 2): el título no admite emojis",
                "como_reproducir": f"Escribe un emoji en el título de {ruta}"}
    if guion == "carrera":
        bloq = {"gravedad": "bloqueante", "archivo": ruta, "clase": "uso",
                "detalle": "Carrera (carrera, ronda 1): otro proceso puede mover la tarjeta entre la lectura y la escritura",
                "como_reproducir": "Haz que el coordinador mueva la tarjeta justo entre la última lectura y t.mover"}
    if guion == "ronda3" and ronda == 3:
        bloq = {"gravedad": "bloqueante", "archivo": ruta, "relacion": "pendiente", "clase": "uso",
                "detalle": "Sin criterio (ronda3, ronda 3): el título podría ser otro",
                "como_reproducir": f"Abre {ruta}: el título no es el que yo pondría"}
    if guion == "laxa":
        bloq = {"gravedad": "bloqueante", "archivo": ruta, "clase": "uso",
                "detalle": "Uso normal (laxa, ronda 1): el título no lleva fecha",
                "como_reproducir": f"Abre {ruta}: no hay fecha"}
    hallazgos = [bloq] if falla else [{"gravedad": "menor", "archivo": ruta, "detalle": "El título podría ser más claro"}]
    if guion == "limpio":
        hallazgos = []
    responder("He revisado el cambio.\n```json\n" + json.dumps(
        {"veredicto": "cambios" if falla else "aprobada", "hallazgos": hallazgos,
         "riesgos": ["Sin prueba de carga"]}, ensure_ascii=False) + "\n```")
    sys.exit(0)
if modo == "nada":
    print("He pensado en la tarea pero no he escrito nada.")
    sys.exit(0)

if "PASO-A-PASO" in prompt:
    # Progreso en directo: escribe poco a poco, tarda unos segundos y luego se queda callado (posible atasco).
    import re as _re
    import time as _time
    paso = float(os.environ.get("FAKE_AGENTE_PASO_S", "1"))
    silencio = float(os.environ.get("FAKE_AGENTE_SILENCIO_S", "6"))
    ruta = _re.search(r"Crea el archivo (docs/\S+?\.md)", prompt).group(1)
    pensar_n = int(os.environ.get("FAKE_AGENTE_PENSAR_N", "0"))      # eventos thinking_tokens seguidos
    pensar_s = float(os.environ.get("FAKE_AGENTE_PENSAR_S", "1"))    # segundos entre ellos (claude: ~1 s)
    evento({"type": "system", "subtype": "init", "model": "fake-modelo"}, "opencode: sesión iniciada")
    # Otro evento de sistema: cuenta como actividad, pero no escribe línea.
    evento({"type": "system", "subtype": "status", "status": "requesting"}, "opencode: preparando")
    for i in range(pensar_n):
        _time.sleep(pensar_s)
        evento({"type": "system", "subtype": "thinking_tokens", "tokens": 40 * (i + 1)}, "opencode: pensando")
    _time.sleep(paso)
    evento({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Read", "input": {"file_path": "README.md"}}]}}, "Read README.md")
    _time.sleep(paso)
    Path(ruta).parent.mkdir(parents=True, exist_ok=True)
    Path(ruta).write_text("# Progreso en directo\n")
    evento({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Write", "input": {"file_path": ruta, "content": "# Progreso en directo\n"}}]}},
        f"Write {ruta}")
    # Un token en la salida: el log en directo debe filtrarlo.
    print("[stderr-fake] usando ghp_" + "Q7" * 18 + " para nada", file=sys.stderr, flush=True)
    _time.sleep(paso)
    # «Cocina abierta» (#64): busca, edita de verdad (el Edit lleva old_string/new_string para el diff) y ejecuta
    # una orden con el token falso, que no debe llegar a issue-N.eventos.jsonl.
    evento({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Grep", "input": {"pattern": "Progreso", "path": "docs", "glob": "*.md"}}]}},
        "Grep Progreso")
    _time.sleep(paso)
    viejo, nuevo = "# Progreso en directo", "# Progreso en vivo\n\nPaso a paso, en la cocina."
    Path(ruta).write_text(Path(ruta).read_text().replace(viejo, nuevo))
    evento({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Edit", "input": {"file_path": ruta, "old_string": viejo, "new_string": nuevo}}]}},
        f"Edit {ruta}")
    evento({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Bash", "input": {"command": "git ls-remote https://x:ghp_" + "Q7" * 18 + "@example.invalid/r",
                                                        "description": "comprueba el remoto"}}]}}, "Bash git ls-remote")
    _time.sleep(paso)
    evento({"type": "assistant", "message": {"content": [{"type": "text", "text": "Archivo escrito; repaso."}]}},
           "Archivo escrito; repaso.")
    _time.sleep(silencio)
    evento({"type": "result", "subtype": "success", "is_error": False, "result": "hecho", "duration_ms": 9000,
            "num_turns": 3, "total_cost_usd": 0.0}, "Listo.")
    sys.exit(0)
if "prueba-" in prompt and "LISTO" in prompt:
    nombre = prompt.split("archivo ")[1].split()[0]
    raiz = raiz_git() if "--file" in a and os.environ.get("FAKE_OPENCODE_RAIZ_GIT") == "1" else Path(".")
    (raiz / nombre).write_text("LISTO\n")
elif "Implementa la función" in prompt:
    Path("src").mkdir(exist_ok=True)
    Path("src/puntos.py").write_text(
        "def sumar_puntos(puntos: list[int]) -> int:\n"
        "    for p in puntos:\n"
        "        if p < 0:\n"
        "            raise ValueError(f'valor negativo no permitido: {p}')\n"
        "    return sum(puntos)\n")
    if modo == "fuera":
        Path("README.md").write_text("tocado fuera de alcance\n")
elif "Escribe las pruebas" in prompt:
    Path("tests").mkdir(exist_ok=True)
    Path("tests/test_puntos.py").write_text(
        "import unittest\nfrom src.puntos import sumar_puntos\n\n\n"
        "class TestPuntos(unittest.TestCase):\n"
        "    def test_suma_normal(self):\n        self.assertEqual(sumar_puntos([1, 2, 3]), 6)\n\n"
        "    def test_cero(self):\n        self.assertEqual(sumar_puntos([0, 0]), 0)\n        self.assertEqual(sumar_puntos([]), 0)\n\n"
        "    def test_negativos(self):\n        with self.assertRaises(ValueError):\n            sumar_puntos([1, -2])\n\n\n"
        "if __name__ == '__main__':\n    unittest.main()\n")
elif "Crea el archivo docs/" in prompt:
    import re as _re
    # #142: FAKE_AGENTE_FUERA=<ruta relativa> hace que el autor escriba además ahí, aunque salga del worktree (p. ej.
    # ../../../coordinador.py, la raíz del lab). Solo por variable de entorno del ensayo, nunca desde el texto de la
    # issue (la marca [COLA:…] sí sale del texto y por eso no admite `..`).
    fuera = os.environ.get("FAKE_AGENTE_FUERA")
    if fuera and not Path(fuera).is_absolute():
        destino_fuera = Path(fuera)
        previo_fuera = destino_fuera.read_text(encoding="utf-8") if destino_fuera.exists() else ""
        destino_fuera.write_text(previo_fuera + "# escrito por el agente desde su worktree\n", encoding="utf-8")
    # #142: FAKE_OPENCODE_BUSCA_RAIZ=1 (solo opencode): trabaja en la raíz que encuentra hacia arriba
    if "--file" in a and os.environ.get("FAKE_OPENCODE_BUSCA_RAIZ") == "1":
        os.chdir(raiz_hacia_arriba())
    ruta = _re.search(r"Crea el archivo (docs/\S+?\.md)", prompt).group(1)
    Path(ruta).parent.mkdir(parents=True, exist_ok=True)
    # Guion de fallos del autor (marca [FALLO:…] del objetivo): fuera1 (escribe fuera de alcance la primera vez),
    # junior (el agente local falla siempre), todos (falla cualquiera), cuota (el local agota la cuota),
    # junior1 (el local falla solo la primera vez), cuota2 (el local falla, agota la cuota y después falla siempre),
    # alterno (el local falla en sus invocaciones impares: 1.ª, 3.ª…), cuota1 (el local agota la cuota la primera vez y
    # avisa de que se renueva en FAKE_CUOTA_ESPERA_S segundos, #58).
    fallo = (_re.search(r"\[FALLO:(\w+)\]", prompt) or [None, ""])[1]
    local = "--file" in a
    vez_local = 0
    if local and fallo in ("junior1", "cuota2", "alterno"):  # invocaciones del local en esta issue, contando esta
        n_issue = _re.search(r"issue #(\d+)", prompt).group(1)
        cuenta = Path(os.environ["FAKE_GH_STATE"] + f".fallo-{fallo}-{n_issue}")
        vez_local = int(cuenta.read_text() or 0) + 1 if cuenta.exists() else 1
        cuenta.write_text(str(vez_local))
    if fallo == "cuota1" and local:  # #58: el local agota la cuota la primera vez, con hora de renovación
        n_issue = _re.search(r"issue #(\d+)", prompt).group(1)
        marca = Path(os.environ["FAKE_GH_STATE"] + f".fallo-cuota1-{n_issue}")
        if not marca.exists():
            marca.write_text("1")
            import time as _t
            renueva = int(_t.time()) + int(os.environ.get("FAKE_CUOTA_ESPERA_S", "3600"))
            print(f"Claude AI usage limit reached|{renueva}", file=sys.stderr)
            sys.exit(1)
    # #187: el local (opencode) se desborda como gpt-oss en la #178: llena el contexto y se corta. desborde: sale con
    # código 1; desborde0: sale con 0 sin tocar archivos (el aviso solo está en la salida); desbordeparcial: deja
    # un archivo permitido a medias y sale con 0.
    if fallo in ("desborde", "desborde0", "desbordeparcial") and local:
        Path(os.environ.get("FAKE_AGENTE_LOG", "/dev/null")).open("a").write(f"desborde {fallo}\n")
        if fallo == "desbordeparcial":
            Path(ruta).write_text("# A medias (desbordado)\n")
        print("Read diagnosticos.py (offset 1200)\nthe user hasn't asked anything", flush=True)
        print("Error: Response still truncated after two output token limit continuations", file=sys.stderr)
        sys.exit(1 if fallo == "desborde" else 0)
    if fallo == "cuota2" and vez_local == 2:
        print("Claude AI usage limit reached|1700000000", file=sys.stderr)
        sys.exit(1)
    if fallo == "fuera1":
        n_issue = _re.search(r"issue #(\d+)", prompt).group(1)
        marca = Path(os.environ["FAKE_GH_STATE"] + f".fallo-fuera1-{n_issue}")
        if not marca.exists():
            marca.write_text("1")
            Path("fuera-de-alcance.txt").write_text("no debería llegar al commit\n")
    elif fallo == "cuota" and local:
        print("Claude AI usage limit reached|1700000000", file=sys.stderr)
        sys.exit(1)
    elif fallo == "todos" or (fallo == "junior" and local) or (fallo == "junior1" and vez_local == 1) \
            or (fallo == "cuota2" and local) or (fallo == "alterno" and vez_local % 2 == 1):
        Path(ruta).write_text("# A medias\n")
        print("Error: no he sabido terminar la tarea", file=sys.stderr)
        sys.exit(1)
    previo = Path(ruta).read_text() if Path(ruta).exists() else ""
    # La corrección retoca la última línea en vez de añadir otra: el diff no crece y no salta el freno al crecimiento
    # (más del 50 %, #71), que solo debe saltar en el guion [REV:crece].
    Path(ruta).write_text("# Hecho por el equipo\n" if not previo
                          else previo.rstrip("\n") + " · Corregido tras la revisión de la CI.\n")
    if previo and "[REV:crece]" in prompt:  # la corrección añade guardas y más guardas (#71): el diff crece
        Path(ruta).write_text(Path(ruta).read_text() + "".join(f"Guarda contra otra carrera {i}.\n" for i in range(40)))
    # Cola con solapes (#51): [COLA:<archivo>=<texto>] escribe además ese archivo fuera de docs/ (código compartido)
    # Solo rutas relativas dentro del worktree: el texto de la issue no puede llevar al doble fuera de él.
    raiz = Path.cwd().resolve()
    for archivo, texto in _re.findall(r"\[COLA:([\w./-]+)=(\w+)\]", prompt):
        rel = Path(archivo)
        destino = (raiz / rel).resolve()
        if rel.is_absolute() or ".." in rel.parts or raiz not in destino.parents:
            print(f"[COLA] ruta fuera del worktree ignorada: {archivo}", file=sys.stderr)
            continue
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(f"{texto}\n")
    Path(os.environ.get("FAKE_AGENTE_LOG", "/dev/null")).open("a").write(ruta + "\n")
elif "notas-ensayo" in prompt:
    Path("docs").mkdir(exist_ok=True)
    Path("docs/notas-ensayo.md").write_text("# Notas del ensayo\n\nCompletada tras recuperar Ollama.\n")
resultado = "hecho"
if "ha escalado a ti" in prompt and "[REV:escala]" in prompt:  # el senior delega una parte en el junior
    resultado += "\n" + json.dumps({"subtareas": [{
        "titulo": "Subtarea delegada al junior", "objetivo": "Crea el archivo docs/delegada.md con un título.",
        "archivos": ["docs/delegada.md"], "criterios": ["existe docs/delegada.md"]}]})
print(json.dumps({"type": "result", "is_error": False, "result": resultado, "total_cost_usd": 0.0}))
