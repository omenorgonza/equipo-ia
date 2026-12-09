#!/usr/bin/env python3
"""Gestión multiproyecto: un solo equipo instalado, varios proyectos configurados.

  python3 equipo.py proyectos                       Lista los proyectos y si su coordinador está en marcha
  python3 equipo.py panel [--puerto 8765]           Panel web local (http://127.0.0.1:8765)
  python3 equipo.py actualizar [modo avisar|pausar|automatica]
                                                    Trae el código nuevo del equipo (o se lo pide a los coordinadores)
  python3 equipo.py <proyecto> vigilar|una-vez|estado|parar|reanudar N|agente N AGENTE|diagnostico|leccion …
  python3 equipo.py <proyecto> tablero ver|nueva|verificar …
  python3 equipo.py <proyecto> preparar             Repite la preparación de GitHub (etiquetas de todos sus agentes…)
  python3 equipo.py estandares init --perfil PERFIL [--opcion CLAVE=VALOR …] [--proyecto PROYECTO]
  python3 equipo.py <proyecto> estandares init --perfil PERFIL [--opcion CLAVE=VALOR …]
  python3 equipo.py importar <nombre> --repo owner/repo [--repo owner/otro] [--descripcion "…"]
  python3 equipo.py nuevo <nombre> --repo nombre-repo [--repo otro] --stack python|vacio [--descripcion "…"]
  python3 equipo.py migrar                          Convierte la instalación de un proyecto (v3) en proyectos/ensayo
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

LAB = Path(__file__).resolve().parent
PROYECTOS = LAB / "proyectos"
EQUIPO_JSON = LAB / "equipo.json"
PLANTILLA = LAB / "repo-plantilla"
sys.path.insert(0, str(PLANTILLA / ".equipo-ia"))
import tablero_lib as T  # noqa: E402

os.environ.pop("EQUIPO_IA_PROYECTO", None)
import coordinador as C  # noqa: E402  (sin proyecto: solo utilidades)

CLAVES_COMPARTIDAS = (*C.CLAVES_COMPARTIDAS, "nombre_equipo")
NOMBRE_OK = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
REPO_OK = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
NUESTROS_WORKFLOWS = ("tablero-pr.yml", "tablero-issue.yml", "mantenimiento.yml", "despliegue.yml", "aviso-critico.yml")
STACKS = ("python", "vacio")
PERFILES_ESTANDARES = LAB / "plantillas" / "estandares"
DESTINO_ESTANDARES = Path(".equipo-ia/estandares")
# Colores de proyecto para el panel (clave «color» en proyectos/<p>/config.json). panel.html define cada uno
# con la clase .c-<nombre> en modo claro y oscuro; si añades uno aquí, añádelo también allí.
PALETA = ("azul", "verde", "naranja", "violeta", "turquesa", "rosa", "ambar", "rojo")


# --------------------------------------------------------------------------- utilidades

def equipo_cfg() -> dict:
    if EQUIPO_JSON.exists():
        return json.loads(EQUIPO_JSON.read_text(encoding="utf-8"))
    base = json.loads((LAB / "config.example.json").read_text(encoding="utf-8"))
    return {k: v for k, v in base.items() if k in CLAVES_COMPARTIDAS}


def gh_bin() -> list[str]:
    g = equipo_cfg().get("gh_bin", ["gh"])
    return [g] if isinstance(g, str) else g


def gh(*args, stdin_text=None, comprobar=True, cwd=None) -> str:
    r = C.ejecutar(gh_bin() + list(args), cwd=cwd or LAB, timeout=300, stdin_text=stdin_text)
    if comprobar and r.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args[:3])}: {(r.stderr or r.stdout).strip()[:400]}")
    return r.stdout


def git(*args, cwd: Path, comprobar=True) -> str:
    r = C.ejecutar(["git", *args], cwd=cwd, timeout=600)
    if comprobar and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:3])}: {(r.stderr or r.stdout).strip()[:400]}")
    return r.stdout.strip()


def proyectos() -> list[str]:
    if not PROYECTOS.exists():
        return []
    return sorted(p.name for p in PROYECTOS.iterdir() if (p / "config.json").exists())


def plantilla_tablero() -> str | None:
    """owner/numero del tablero que sirve de plantilla: equipo.json → plantilla_tablero, o el de «ensayo»."""
    p = equipo_cfg().get("plantilla_tablero") or {}
    if not p.get("numero") and (PROYECTOS / "ensayo" / "config.json").exists():
        p = json.loads((PROYECTOS / "ensayo" / "config.json").read_text(encoding="utf-8")).get("tablero") or {}
    return f"{p['owner']}/{p['numero']}" if p.get("numero") else None


def cfg_proyecto(nombre: str) -> dict:
    cfg = json.loads((PROYECTOS / nombre / "config.json").read_text(encoding="utf-8"))
    return C.fusionar(equipo_cfg(), cfg)


_cfg_lock = threading.Lock()  # el panel atiende peticiones en paralelo (ThreadingHTTPServer)


def escribir_json_atomico(p: Path, datos: dict) -> None:
    """Escribe en un temporal propio de la misma carpeta y lo cambia por el archivo de una vez: `vigilar` nunca lee
    un config.json a medias y, pase lo que pase, no queda ningún .tmp (si Windows tiene el archivo abierto un
    instante, se reintenta)."""
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{p.name}.", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(datos, indent=2, ensure_ascii=False) + "\n")
        if p.exists():  # mkstemp crea el temporal con permisos 600: se conservan los del archivo
            os.chmod(tmp, p.stat().st_mode & 0o777)
        for i in range(10):
            try:
                os.replace(tmp, p)
                break
            except PermissionError:
                if i == 9:
                    raise
                time.sleep(0.05 * (i + 1))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def guardar_cfg_proyecto(nombre: str, cambios: dict) -> dict:
    """Cambia solo las claves de `cambios` en proyectos/<nombre>/config.json. Leer, mezclar y escribir va bajo un
    cerrojo: dos guardados seguidos desde el panel (color y escalado) no se pisan. Devuelve el config guardado."""
    p = PROYECTOS / nombre / "config.json"
    with _cfg_lock:
        cfg = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        cfg.update(cambios)
        escribir_json_atomico(p, cfg)
    return cfg


# --------------------------------------------------------------------------- el equipo se actualiza solo (#161)

def cfg_actualizacion() -> dict:
    """Lo que necesita la actualización del laboratorio: git_bin y actualizacion (modo, humo) de equipo.json."""
    e = equipo_cfg()
    gb = e.get("git_bin") or ["git"]
    return {"git_bin": [gb] if isinstance(gb, str) else gb,
            "actualizacion": C.normalizar_actualizacion(e.get("actualizacion"))}


def coordinadores_activos() -> list[str]:
    activos = [p for p in proyectos() if coordinador_activo(p)]
    try:  # instalación de un solo proyecto (estilo v3): su cerrojo está en <lab>/estado
        pid = int(json.loads((LAB / "estado" / "coordinador.lock").read_text(encoding="utf-8") or "{}").get("pid", 0))
        if C.pid_vivo(pid):
            activos.append("(un proyecto)")
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return activos


def actualizar_equipo(log=print) -> dict:
    """«Actualizar ahora» (panel) o `equipo.py actualizar`. Con coordinadores en marcha se les pide: cada uno actualiza
    y se reinicia en el primer hueco sin tareas en curso. Sin ninguno, el pull (con su red de seguridad) se hace ya."""
    activos = coordinadores_activos()
    if activos:
        C.pedir_actualizacion()
        texto = (f"Pedido a {', '.join(activos)}: actualizarán y se reiniciarán en el primer hueco sin tareas en "
                 "curso; el panel se relanza solo después")
        log(texto)
        return {"ok": True, "estado": "pedida", "texto": texto}
    res = C.actualizar_lab(cfg_actualizacion(), "panel", traer=True, al_log=log)
    if res["estado"] not in ("al-dia", "ocupado"):
        C.registrar_actualizacion(res, "panel")
    log(res["texto"])
    return res


def guardar_modo_actualizacion(modo) -> dict:
    """Cambia actualizacion.modo en equipo.json (los coordinadores lo releen en cada ciclo, el panel al momento)."""
    if not isinstance(modo, str) or modo not in C.MODOS_ACTUALIZACION:
        raise ValueError(f"Modo no válido: elige {', '.join(C.MODOS_ACTUALIZACION)}")
    with _cfg_lock:
        cfg = equipo_cfg()  # sin equipo.json: parte de las claves compartidas de config.example.json
        act = cfg.get("actualizacion") if isinstance(cfg.get("actualizacion"), dict) else {}
        cfg["actualizacion"] = {**act, "modo": modo}
        escribir_json_atomico(EQUIPO_JSON, cfg)
    return cfg["actualizacion"]


def color_guardado(nombre: str) -> str | None:
    p = PROYECTOS / nombre / "config.json"
    try:
        c = json.loads(p.read_text(encoding="utf-8")).get("color")
    except (OSError, ValueError):
        return None
    return c if c in PALETA else None


def color_proyecto(nombre: str) -> str:
    """Color del proyecto: el guardado o, si no tiene, uno fijo derivado del nombre (no cambia entre cargas)."""
    return color_guardado(nombre) or PALETA[sum(map(ord, nombre)) % len(PALETA)]


def color_por_defecto(nombre: str) -> str:
    """Color para un proyecto nuevo: el primero de la paleta que no usa ningún otro proyecto."""
    usados = {color_guardado(p) for p in proyectos() if p != nombre}
    return next((c for c in PALETA if c not in usados), PALETA[sum(map(ord, nombre)) % len(PALETA)])


def env_proyecto(nombre: str) -> dict:
    return dict(os.environ, EQUIPO_IA_PROYECTO=nombre)


def script(nombre: str, archivo: str, *args, capturar=False, timeout=3600) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(LAB / archivo), *args]
    if capturar:
        return subprocess.run(cmd, cwd=LAB, env=env_proyecto(nombre), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout)
    return subprocess.run(cmd, cwd=LAB, env=env_proyecto(nombre))


def coordinador_activo(nombre: str) -> int | None:
    lock = PROYECTOS / nombre / "estado" / "coordinador.lock"
    if not lock.exists():
        return None
    try:
        pid = int(json.loads(lock.read_text(encoding="utf-8") or "{}").get("pid", 0))
    except Exception:
        return None
    return pid if C.pid_vivo(pid) else None


def login() -> str:
    return gh("api", "user", "--jq", ".login").strip()


# --------------------------------------------------------------------------- secreto TABLERO_TOKEN
# El token solo viaja en memoria: por la variable GH_TOKEN del proceso hijo que lo valida y por stdin de
# `gh secret set`. Nunca se escribe en disco, en logs, en argumentos ni en los mensajes que se devuelven.

TOKEN_TABLERO_OK = re.compile(r"^[A-Za-z0-9_\-+.:]{20,255}$")
SCOPES_TABLERO = ("repo", "project")


def _sin_token(texto: str, token: str) -> str:
    return (texto or "").replace(token, "***") if token else (texto or "")


def validar_token_tablero(token: str, usuario: str) -> tuple[bool, str]:
    """Comprueba que el token es de `usuario` y tiene los scopes `repo` y `project` (token clásico)."""
    if not TOKEN_TABLERO_OK.match(token or ""):
        return False, "El token no tiene un formato válido (pega solo el token, sin espacios)."
    env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN")}
    env["GH_TOKEN"] = token
    r = C.ejecutar(gh_bin() + ["api", "user", "--include"], cwd=LAB, timeout=60, env=env)
    if r.returncode != 0:
        detalle = _sin_token((r.stderr or r.stdout).strip(), token)[:160]
        if "401" in detalle or "Bad credentials" in detalle:
            return False, "GitHub rechaza el token (no existe, caducó o está revocado)."
        return False, f"No se pudo validar el token: {detalle}"
    salida = r.stdout or ""
    cabeceras, _, cuerpo = salida.replace("\r\n", "\n").partition("\n\n")
    scopes: set[str] = set()
    es_clasico = False
    for linea in cabeceras.splitlines():
        k, _, v = linea.partition(":")
        if k.strip().lower() == "x-oauth-scopes":
            es_clasico = True
            scopes = {x.strip() for x in v.split(",") if x.strip()}
    try:
        quien = (json.loads(cuerpo.strip() or "{}") or {}).get("login", "")
    except ValueError:
        quien = ""
    if not quien:
        return False, "GitHub no devolvió el usuario del token."
    if usuario and quien.lower() != usuario.lower():
        return False, f"El token es de «{quien}», pero el equipo trabaja con «{usuario}». Genera uno con tu cuenta."
    if not es_clasico:
        return False, "Hace falta un token clásico (Settings → Developer settings → Tokens (classic)) con scopes repo y project."
    faltan = [s for s in SCOPES_TABLERO if s not in scopes]
    if faltan:
        return False, f"Al token le faltan permisos: {', '.join(faltan)} (necesita repo y project)."
    return True, f"Token válido de {quien} con permisos repo y project."


def guardar_secreto_tablero(nombre: str, token: str) -> dict:
    """Valida el token y, solo si es válido, lo guarda como secreto TABLERO_TOKEN en todos los repos del proyecto."""
    cfg = cfg_proyecto(nombre)
    repos = [r for r in (cfg.get("repos") or [cfg.get("repo")]) if r]
    token = (token or "").strip()
    try:
        usuario = login()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "mensaje": f"No se pudo saber tu usuario de GitHub: {_sin_token(str(e), token)[:160]}",
                "guardados": [], "fallidos": []}
    ok, msg = validar_token_tablero(token, usuario)
    if not ok:
        return {"ok": False, "mensaje": msg, "guardados": [], "fallidos": []}
    guardados, fallidos = [], []
    for repo in repos:
        r = C.ejecutar(gh_bin() + ["secret", "set", "TABLERO_TOKEN", "--repo", repo, "--app", "actions"],
                       cwd=LAB, timeout=120, stdin_text=token)
        if r.returncode == 0:
            guardados.append(repo)
        else:
            fallidos.append({"repo": repo, "error": _sin_token((r.stderr or r.stdout).strip(), token)[:200]})
    if fallidos:
        texto = f"Guardado en {len(guardados)} de {len(repos)} repo(s); falló en {', '.join(f['repo'] for f in fallidos)}."
    else:
        texto = f"TABLERO_TOKEN guardado en {', '.join(guardados)}."
    return {"ok": not fallidos and bool(guardados), "mensaje": texto, "guardados": guardados, "fallidos": fallidos}


# --------------------------------------------------------------------------- detección en GitHub

def detectar_ci(repo: str) -> dict:
    """Workflows propios del repo y nombres de sus jobs en la rama por defecto (serán los checks requeridos)."""
    rama = json.loads(gh("api", f"repos/{repo}", "--jq", "{default_branch}"))["default_branch"]
    wfs = json.loads(gh("api", f"repos/{repo}/actions/workflows?per_page=100", comprobar=False) or "{}").get("workflows", [])
    propios = [w for w in wfs if Path(w["path"]).name not in NUESTROS_WORKFLOWS and w.get("state") == "active"]
    checks: list[str] = []
    if propios:
        runs = json.loads(gh("api", f"repos/{repo}/actions/runs?branch={rama}&per_page=20", comprobar=False) or "{}")
        vistos = set()
        for r in runs.get("workflow_runs", []):
            if Path(r.get("path", "")).name in NUESTROS_WORKFLOWS or r["workflow_id"] in vistos:
                continue
            vistos.add(r["workflow_id"])
            jobs = json.loads(gh("api", f"repos/{repo}/actions/runs/{r['id']}/jobs", comprobar=False) or "{}")
            checks += [j["name"] for j in jobs.get("jobs", []) if j["name"] not in checks]
    return {"rama": rama, "workflows": [w["path"] for w in propios], "checks": checks}


def archivos_bloqueo(clon: Path) -> list[str]:
    nombres = {"composer.lock", "package-lock.json", "requirements.txt", ".python-version"}
    salida = []
    for p in clon.rglob("*"):
        if p.name in nombres and "node_modules" not in p.parts and "vendor" not in p.parts and ".git" not in p.parts:
            salida.append(str(p.relative_to(clon)).replace("\\", "/"))
    return sorted(salida)


def dependabot_yml(clon: Path) -> str:
    bloques = []
    def directorios(patron):
        return sorted({"/" + str(p.parent.relative_to(clon)).replace("\\", "/").lstrip(".").strip("/")
                       for p in clon.rglob(patron) if "node_modules" not in p.parts and "vendor" not in p.parts})
    for eco, patron in (("composer", "composer.json"), ("npm", "package.json"), ("pip", "requirements.txt")):
        for d in directorios(patron):
            bloques.append(f"  - package-ecosystem: {eco}\n    directory: \"{d if d != '/' else '/'}\"\n"
                           f"    schedule:\n      interval: weekly\n    labels: [dependencias]")
    bloques.append("  - package-ecosystem: github-actions\n    directory: \"/\"\n    schedule:\n      interval: weekly\n"
                   "    labels: [dependencias]")
    return "version: 2\nupdates:\n" + "\n".join(bloques) + "\n"


# --------------------------------------------------------------------------- plantillas de stack (repos nuevos)

PRUEBAS_YML = {
    "python": """name: pruebas
on:
  pull_request:
  push:
    branches: [main]
permissions:
  contents: read
jobs:
  pruebas:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: python -m compileall -q .
      - run: python -m unittest discover -s tests -t . -v
""",
    "vacio": """name: pruebas
on:
  pull_request:
  push:
    branches: [main]
permissions:
  contents: read
jobs:
  pruebas:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: test -f README.md && echo "Proyecto sin pruebas todavía: la primera tarea debería definirlas"
""",
}


def andamiaje(clon: Path, nombre: str, stack: str, descripcion: str, url_tablero: str) -> None:
    nombre_equipo = C.nombre_equipo(equipo_cfg())
    (clon / "README.md").write_text(f"# {nombre}\n\n{descripcion}\n\n> Proyecto gestionado por {nombre_equipo}. "
                                    f"Tablero: {url_tablero}\n", encoding="utf-8")
    (clon / ".gitignore").write_text("__pycache__/\n*.pyc\n.env\nnode_modules/\nvendor/\n", encoding="utf-8")
    (clon / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
    (clon / ".github" / "workflows" / "pruebas.yml").write_text(PRUEBAS_YML[stack], encoding="utf-8")
    if stack == "python":
        for d in ("src", "tests"):
            (clon / d).mkdir(exist_ok=True)
            (clon / d / "__init__.py").write_text("", encoding="utf-8")
        (clon / "tests" / "test_humo.py").write_text(
            "import unittest\n\n\nclass TestHumo(unittest.TestCase):\n    def test_arranca(self):\n"
            "        self.assertTrue(True)\n", encoding="utf-8")


# --------------------------------------------------------------------------- instalación en un repo

def copiar_instalacion(clon: Path, repo: str, tablero: dict, checks: list[str], workflow_pruebas: str | None,
                       crear_dependabot: bool) -> list[str]:
    avisos = []
    destino = clon / ".equipo-ia"
    destino.mkdir(exist_ok=True)
    for p in (PLANTILLA / ".equipo-ia").iterdir():
        if p.is_file() and p.suffix in (".py", ".md"):
            shutil.copy(p, destino / p.name)
    m = json.loads((PLANTILLA / ".equipo-ia" / "mantenimiento.json").read_text(encoding="utf-8"))
    m["repo"] = repo
    m["tablero"] = {k: tablero[k] for k in ("owner", "numero", "owner_tipo")}
    m["pruebas_requeridas"] = checks
    m["versiones"]["archivos"] = archivos_bloqueo(clon) or m["versiones"]["archivos"]
    if workflow_pruebas:
        m["deuda"]["workflow_pruebas"] = Path(workflow_pruebas).name
    (destino / "mantenimiento.json").write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    wf = clon / ".github" / "workflows"
    wf.mkdir(parents=True, exist_ok=True)
    for nombre in NUESTROS_WORKFLOWS:
        if (wf / nombre).exists() and (wf / nombre).read_text(encoding="utf-8") != \
                (PLANTILLA / ".github" / "workflows" / nombre).read_text(encoding="utf-8") and \
                "equipo-ia" not in (wf / nombre).read_text(encoding="utf-8"):
            avisos.append(f"{repo}: ya existe .github/workflows/{nombre} y no es nuestro; no lo toco")
            continue
        shutil.copy(PLANTILLA / ".github" / "workflows" / nombre, wf / nombre)
    if crear_dependabot:
        dep = clon / ".github" / "dependabot.yml"
        if dep.exists():
            avisos.append(f"{repo}: ya tiene .github/dependabot.yml; lo conservo")
        else:
            dep.write_text(dependabot_yml(clon), encoding="utf-8")
    (clon / ".github" / "ISSUE_TEMPLATE").mkdir(parents=True, exist_ok=True)
    shutil.copy(LAB / "plantillas" / "tarea-agente.yml", clon / ".github" / "ISSUE_TEMPLATE" / "tarea-agente.yml")
    return avisos


def colores_etiquetas(agentes: dict) -> dict[str, str]:
    """Etiquetas que el equipo usa en cada repo, con su color. Una por agente configurado (agent:codex,
    agent:local-plus…, también los definidos solo en el config.json del proyecto), con color fijo si no es de los
    de siempre."""
    colores = {"agent:claude": "D97757", "agent:local": "2B7A78", "mantenimiento": "5319E7", "simulado": "C5DEF5",
               "registro-mantenimiento": "BFDADC", "dependencias": "0366D6",
               "estado:backlog": "EDEDED", "estado:planning": "FBCA04", "estado:todo": "0E8A16",
               "prioridad:p0": "B60205", "prioridad:p1": "D93F0B", "prioridad:p2": "FBCA04", "prioridad:p3": "C2E0C6"}
    otros = ("10A37F", "6F42C1", "1D76DB", "B4A7D6", "F9D0C4")
    nuevas = [a["etiqueta"] for a in (agentes or {}).values()
              if isinstance(a, dict) and isinstance(a.get("etiqueta"), str) and a["etiqueta"] not in colores]
    for i, etq in enumerate(dict.fromkeys(nuevas)):
        colores[etq] = otros[i % len(otros)]
    return colores


def crear_etiquetas(repo: str, colores: dict) -> list[str]:
    """`gh label create --force` de cada etiqueta. Devuelve las que GitHub rechazó, «etiqueta: motivo»."""
    fallidas = []
    for etq, color in colores.items():
        r = C.ejecutar(gh_bin() + ["label", "create", etq, "--repo", repo, "--color", color, "--force"],
                       cwd=LAB, timeout=300)
        if r.returncode != 0:
            motivo = (r.stderr or r.stdout or "").strip().splitlines()
            fallidas.append(f"{etq}: {(motivo[-1] if motivo else f'código {r.returncode}')[:200]}")
    return fallidas


def variable_autores(repo: str, autores: list | None) -> str | None:
    """Deja la variable AUTORES_AUTORIZADOS de `repo` igual que la configuración: con autores, la guarda; sin
    ellos, la borra (si quedara la anterior, el workflow seguiría dando permiso a autores ya retirados). Si el borrado
    falla, solo se acepta como «ya no existía» cuando el listado de variables lo confirma. Devuelve None si quedó
    bien, o el motivo del fallo."""
    autores = list(dict.fromkeys(a.strip() for a in (autores or []) if isinstance(a, str) and a.strip()))
    if autores:
        r = C.ejecutar(gh_bin() + ["variable", "set", "AUTORES_AUTORIZADOS", "--repo", repo,
                                   "--body", ",".join(autores)], cwd=LAB, timeout=300)
        accion = "no se pudo guardar"
    else:
        r = C.ejecutar(gh_bin() + ["variable", "delete", "AUTORES_AUTORIZADOS", "--repo", repo],
                       cwd=LAB, timeout=300)
        accion = "no se pudo borrar"
        if r.returncode != 0:
            # Un 404 no prueba que la variable no exista: GitHub también lo devuelve sin permiso para verla.
            # Solo se da por borrada si el listado de variables responde bien y no la incluye.
            lista = C.ejecutar(gh_bin() + ["variable", "list", "--repo", repo, "--json", "name",
                                           "--jq", ".[].name"], cwd=LAB, timeout=300)
            if lista.returncode == 0 and "AUTORES_AUTORIZADOS" not in (lista.stdout or "").split():
                return None  # no existe: el workflow ya usa al dueño del repo
            if lista.returncode != 0:
                accion = "no se pudo borrar ni comprobar que ya no exista"
    if r.returncode == 0:
        return None
    motivo = (r.stderr or r.stdout or "").strip().splitlines()
    return f"{accion} ({(motivo[-1] if motivo else f'código {r.returncode}')[:200]})"


def preparar_github(repo: str, tablero: dict, simulado: bool, agentes: dict | None = None,
                    fallidas: list | None = None, autores: list | None = None,
                    fallidas_variables: list | None = None) -> list[str]:
    """Etiquetas, variables, Dependabot y comprobación del secreto. Devuelve pendientes para Óscar.
    `agentes`: los del proyecto (equipo.json con su config.json encima); sin ellos, los de equipo.json.
    `fallidas`: si se pasa, se le añaden las etiquetas que GitHub rechazó (permisos, red…).
    `autores`: quién puede mover tarjetas con etiquetas (variable AUTORES_AUTORIZADOS de tablero-issue.yml);
    sin ellos se borra la variable y el workflow usa al dueño del repo.
    `fallidas_variables`: si se pasa, se le añade el error al guardar o borrar AUTORES_AUTORIZADOS."""
    pendientes = []
    colores = colores_etiquetas(equipo_cfg().get("agentes") if agentes is None else agentes)
    malas = crear_etiquetas(repo, colores)
    if malas:
        pendientes.append(f"Crear a mano en {repo} las etiquetas que GitHub rechazó (o repetir `preparar` con "
                          f"permisos de escritura): {'; '.join(malas)}")
        if fallidas is not None:
            fallidas += malas
    if simulado:
        return pendientes
    gh("api", "-X", "PUT", f"repos/{repo}/vulnerability-alerts", comprobar=False)
    gh("variable", "set", "TABLERO_OWNER", "--repo", repo, "--body", tablero["owner"], comprobar=False)
    gh("variable", "set", "TABLERO_NUMERO", "--repo", repo, "--body", str(tablero["numero"]), comprobar=False)
    error = variable_autores(repo, autores)
    if error:
        pendientes.append(f"Variable AUTORES_AUTORIZADOS de {repo}: {error}. Hasta corregirlo, el workflow puede "
                          "aceptar o rechazar etiquetas con una lista de autores que no es la del config.json "
                          "(repite `preparar` con permiso para gestionar las variables de Actions)")
        if fallidas_variables is not None:
            fallidas_variables.append(f"{repo}: {error}")
    secretos = gh("api", f"repos/{repo}/actions/secrets", "--jq", ".secrets[].name", comprobar=False)
    if "TABLERO_TOKEN" not in secretos.split():
        pendientes.append(f"Guardar el secreto TABLERO_TOKEN en {repo}")
    return pendientes


def instalar_en_repo(repo: str, clon: Path, tablero: dict, checks: list[str], workflow_pruebas: str | None,
                     directo: bool, log, extra: dict | None = None) -> str | None:
    """Repo nuevo → commit directo en main. Repo con historia → rama y PR para que Óscar la revise."""
    rama_def = git("rev-parse", "--abbrev-ref", "HEAD", cwd=clon, comprobar=False) or "main"
    if not directo:
        git("fetch", "origin", cwd=clon)
        git("checkout", "-B", "equipo-ia/instalacion", f"origin/{rama_def}", cwd=clon)
    for ruta, texto in (extra or {}).items():
        (clon / ruta).parent.mkdir(parents=True, exist_ok=True)
        (clon / ruta).write_text(texto, encoding="utf-8")
    avisos = copiar_instalacion(clon, repo, tablero, checks, workflow_pruebas, crear_dependabot=True)
    for a in avisos:
        log("⚠ " + a)
    git("add", "-A", cwd=clon)
    if not git("status", "--porcelain", cwd=clon, comprobar=False):
        log(f"{repo}: la instalación ya estaba al día")
        if not directo:
            git("checkout", rama_def, cwd=clon, comprobar=False)
        return None
    nombre_equipo = C.nombre_equipo(equipo_cfg())
    git("commit", "-m", f"{nombre_equipo}: tablero, mantenimiento programado, Done/PRO y Dependabot", cwd=clon)
    if directo:
        git("push", "-u", "origin", "HEAD", cwd=clon)
        log(f"{repo}: instalación subida a {git('rev-parse', '--abbrev-ref', 'HEAD', cwd=clon)}")
        return None
    git("push", "-f", "-u", "origin", "equipo-ia/instalacion", cwd=clon)
    cuerpo = (f"Instala **{nombre_equipo}** en este repositorio. No cambia código de la aplicación.\n\n"
              "- `.equipo-ia/`: mantenimiento semanal, sincronización Done/PRO y aviso crítico.\n"
              "- `.github/workflows/`: tablero-pr, tablero-issue, mantenimiento, despliegue (simulado) y aviso-critico.\n"
              "- `.github/ISSUE_TEMPLATE/tarea-agente.yml` y `dependabot.yml` (si no existía).\n\n"
              f"Checks requeridos para pasar a Done: {', '.join(checks) or '(ninguno)'}.\n\n"
              "Revísala e intégrala cuando te parezca bien.")
    existente = json.loads(gh("pr", "list", "--repo", repo, "--head", "equipo-ia/instalacion", "--state", "open",
                              "--json", "url") or "[]")
    if existente:
        url = existente[0]["url"]
    else:
        url = gh("pr", "create", "--repo", repo, "--head", "equipo-ia/instalacion", "--base", rama_def,
                 "--title", f"{nombre_equipo}: instalación del tablero y el mantenimiento", "--body-file", "-",
                 stdin_text=cuerpo).strip()
    git("checkout", rama_def, cwd=clon, comprobar=False)
    log(f"{repo}: PR de instalación {url}")
    return url


PERFIL_META = "perfil.json"   # opciones, pruebas sugeridas y dependencias del perfil (no se copia)
PERFIL_RAIZ = "raiz"          # configuración de los comprobadores, que va a la raíz del repositorio
COMPROBADORES_APARTE = DESTINO_ESTANDARES / "comprobadores"  # copia si la raíz ya tiene ese archivo
MARCA_OPCION = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


def cargar_perfil(plantilla: Path, pares: list[str]) -> tuple[dict, dict[str, str], dict[str, str]]:
    """Lee `perfil.json` y resuelve las `--opcion clave=valor`.

    Devuelve (metadatos, opciones elegidas, variables para las plantillas). Lanza ValueError con un
    mensaje para Óscar si una opción no existe, un valor no está permitido o el perfil está mal formado."""
    ruta = plantilla / PERFIL_META
    meta: dict = {}
    if ruta.is_file():
        try:
            meta = json.loads(ruta.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise ValueError(f"{ruta}: JSON inválido ({e})") from e
        if not isinstance(meta, dict):
            raise ValueError(f"{ruta}: se esperaba un objeto JSON")
    definidas = meta.get("opciones") or {}
    pedidas: dict[str, str] = {}
    for par in pares:
        clave, igual, valor = par.partition("=")
        clave, valor = clave.strip(), valor.strip()
        if not igual or not clave or not valor:
            raise ValueError(f"Opción mal escrita «{par}»: usa --opcion clave=valor")
        if clave not in definidas:
            raise ValueError(f"El perfil «{plantilla.name}» no tiene la opción «{clave}». "
                             f"Opciones: {', '.join(definidas) or '(ninguna)'}")
        if clave in pedidas and pedidas[clave] != valor:
            raise ValueError(f"Opción «{clave}» repetida con valores distintos")
        pedidas[clave] = valor
    elegidas: dict[str, str] = {}
    variables: dict[str, str] = {}
    for clave, definicion in definidas.items():
        valores = definicion.get("valores") or {}
        valor = pedidas.get(clave, definicion.get("defecto"))
        if valor not in valores:
            raise ValueError(f"Valor «{valor}» no permitido para «{clave}» en «{plantilla.name}». "
                             f"Valores: {', '.join(valores)}")
        elegidas[clave] = valor
        variables[clave] = valor
        variables.update({k: str(v) for k, v in (valores[valor] or {}).items()})
    return meta, elegidas, variables


def archivos_perfil(plantilla: Path, variables: dict[str, str]) -> tuple[dict[Path, bytes], dict[Path, bytes]]:
    """Archivos del perfil ya con las opciones aplicadas: (estándares relativos a su carpeta, archivos de raíz)."""
    con_meta = (plantilla / PERFIL_META).is_file()
    estandares: dict[Path, bytes] = {}
    raiz: dict[Path, bytes] = {}
    for origen in sorted(plantilla.rglob("*")):
        if not origen.is_file():
            continue
        rel = origen.relative_to(plantilla)
        if rel == Path(PERFIL_META):
            continue
        datos = origen.read_bytes()
        if con_meta:  # los perfiles sin perfil.json (python) se copian byte a byte, como antes
            texto = datos.decode("utf-8")
            faltan = sorted({m.group(1) for m in MARCA_OPCION.finditer(texto)} - variables.keys())
            if faltan:
                raise ValueError(f"{origen}: la plantilla usa {', '.join(faltan)}, que no es ninguna opción")
            datos = MARCA_OPCION.sub(lambda m: variables[m.group(1)], texto).encode("utf-8")
        if rel.parts[0] == PERFIL_RAIZ and len(rel.parts) > 1:
            raiz[Path(*rel.parts[1:])] = datos
        else:
            estandares[rel] = datos
    return estandares, raiz


def cuerpo_pr_estandares(perfil: str, meta: dict, elegidas: dict[str, str], en_raiz: list[str],
                         aparte: list[str]) -> str:
    """Texto de la PR: opciones aplicadas y comprobadores sugeridos (las claves de `pruebas` no se activan solas)."""
    lineas = [f"Añade el perfil `{perfil}` a `{DESTINO_ESTANDARES}`.", ""]
    if elegidas:
        lineas += ["Opciones aplicadas:", ""] + [f"- `{k}={v}`" for k, v in elegidas.items()] + [""]
    if en_raiz:
        lineas += ["Configuración de los comprobadores en la raíz:", ""] + [f"- `{r}`" for r in en_raiz] + [""]
    if aparte:
        lineas += ["La raíz ya tenía estos archivos (o una variante que la herramienta leería en su lugar) y "
                   "**no se han tocado**; la versión del perfil está "
                   f"en `{COMPROBADORES_APARTE}/` para que la compares y la integres a mano:", ""]
        lineas += [f"- `{r}`" for r in aparte] + [""]
    pruebas = meta.get("pruebas") or {}
    if pruebas:
        lineas += ["## Comprobadores sugeridos (no activados)", "",
                   "Esta PR **no activa** ninguna comprobación. Cuando quieras que el equipo las ejecute, "
                   "añade estas claves a `pruebas` en el `config.json` del laboratorio y úsalas como "
                   "«Comando de prueba» de las tareas, o lánzalas desde la CI del proyecto:", "",
                   "```json", json.dumps({"pruebas": pruebas}, ensure_ascii=False, indent=2), "```", ""]
    if meta.get("dependencias"):
        lineas += ["Antes, instala las herramientas en el proyecto:", "", "```bash", meta["dependencias"], "```", ""]
    return "\n".join(lineas)


def iniciar_estandares(nombre: str, plantilla: Path, opciones: list[str] | None = None) -> str:
    """Propone los estándares en el repositorio principal desde su rama por defecto."""
    meta, elegidas, variables = cargar_perfil(plantilla, opciones or [])
    estandares, raiz_perfil = archivos_perfil(plantilla, variables)
    cfg = cfg_proyecto(nombre)
    repo = cfg["repo"]
    titulo = f"{C.nombre_equipo(cfg)}: estándares de desarrollo ({plantilla.name})"
    rama = f"equipo-ia/estandares-{plantilla.name}"
    with tempfile.TemporaryDirectory(prefix="equipo-ia-estandares-") as temporal:
        raiz = Path(temporal)
        clon = raiz / "repo"
        git("clone", f"https://github.com/{repo}.git", str(clon), cwd=raiz)
        base = git("symbolic-ref", "--short", "HEAD", cwd=clon)
        destino = clon / DESTINO_ESTANDARES
        for ruta in (*reversed(destino.parents), destino):
            if ruta.is_symlink():
                raise RuntimeError(f"{repo}: {ruta} es un enlace simbólico.")
        if destino.exists():
            raise RuntimeError(f"{repo} ya tiene estándares en {DESTINO_ESTANDARES} ({base}).")
        abiertas = json.loads(gh("pr", "list", "--repo", repo, "--head", rama, "--state", "open",
                                 "--json", "url") or "[]")
        if abiertas:
            return abiertas[0]["url"]
        git("switch", "-c", rama, cwd=clon)
        for rel, datos in estandares.items():
            (destino / rel).parent.mkdir(parents=True, exist_ok=True)
            (destino / rel).write_bytes(datos)
        en_raiz, aparte = [], []
        equivalentes = meta.get("equivalentes") or {}
        for rel, datos in raiz_perfil.items():
            objetivo = clon / rel
            # Nunca sobrescribir la configuración del proyecto (ni otra variante que la herramienta leería en su
            # lugar, como phpstan.neon frente a phpstan.dist.neon) ni escribir a través de enlaces.
            ocupados = [objetivo] + [objetivo.with_name(n) for n in equivalentes.get(rel.as_posix(), [])]
            if any(o.exists() or o.is_symlink() for o in ocupados) or any(
                    p.is_symlink() for p in objetivo.parents if clon in p.parents):
                objetivo = clon / COMPROBADORES_APARTE / rel
                aparte.append(rel.as_posix())
            else:
                en_raiz.append(rel.as_posix())
            objetivo.parent.mkdir(parents=True, exist_ok=True)
            objetivo.write_bytes(datos)
        git("add", "--", str(DESTINO_ESTANDARES), *en_raiz, cwd=clon)
        git("commit", "-m", titulo, cwd=clon)
        # Un reintento tras un fallo de gh puede reutilizar la rama si contiene el mismo árbol.
        ref_remota = f"refs/remotes/origin/{rama}"
        remota = git("rev-parse", "--verify", f"{ref_remota}^{{tree}}", cwd=clon,
                     comprobar=False)
        if not remota or remota != git("rev-parse", "HEAD^{tree}", cwd=clon):
            if remota and git("merge-base", "HEAD", ref_remota, cwd=clon, comprobar=False) != git(
                    "rev-parse", ref_remota, cwd=clon):
                raise RuntimeError(f"{repo}: la rama remota «{rama}» tiene cambios distintos y no hay una PR "
                                   "abierta. Si ya no necesitas esos cambios, borra la rama remota en GitHub "
                                   "y vuelve a ejecutar el comando.")
            git("push", "origin", rama, cwd=clon)
        return gh("pr", "create", "--repo", repo, "--head", rama, "--base", base, "--title", titulo,
                  "--body-file", "-",
                  stdin_text=cuerpo_pr_estandares(plantilla.name, meta, elegidas, en_raiz, aparte),
                  cwd=clon).strip()


def comando_estandares(args: list[str], nombre: str | None = None) -> None:
    import argparse

    prefijo = f"{nombre} " if nombre else ""
    ap = argparse.ArgumentParser(prog=f"equipo.py {prefijo}estandares")
    init = ap.add_subparsers(dest="comando", required=True).add_parser("init")
    init.add_argument("--perfil", required=True)
    init.add_argument("--opcion", action="append", default=[], metavar="CLAVE=VALOR",
                      help="Opción del perfil (repetible), p. ej. --opcion caso_uso=Handler")
    if nombre is None:
        init.add_argument("--proyecto", help="Proyecto que recibirá los estándares")
    x = ap.parse_args(args)
    perfiles = {p.name: p for p in sorted(PERFILES_ESTANDARES.glob("*")) if p.is_dir()}
    if x.perfil not in perfiles:
        init.error(f"Perfil inexistente «{x.perfil}». Perfiles disponibles: {', '.join(perfiles) or '(ninguno)'}")
    try:  # validar las opciones antes de clonar nada
        archivos_perfil(perfiles[x.perfil], cargar_perfil(perfiles[x.perfil], x.opcion)[2])
    except (ValueError, UnicodeDecodeError) as e:
        init.error(str(e))
    disponibles = proyectos()
    nombre = nombre or x.proyecto
    if nombre is None and len(disponibles) == 1:
        nombre = disponibles[0]
    if nombre not in disponibles:
        init.error(f"Indica un proyecto existente con --proyecto. Proyectos: {', '.join(disponibles) or '(ninguno)'}")
    try:
        print(f"PR de estándares: {iniciar_estandares(nombre, perfiles[x.perfil], x.opcion)}")
    except (RuntimeError, OSError, ValueError) as e:
        sys.exit(str(e))


# --------------------------------------------------------------------------- alta de proyectos

def crear_proyecto(nombre: str, repos: list[str], crear_repos: bool, stack: str, descripcion: str,
                   log=print) -> dict:
    if nombre == "estandares":
        raise ValueError("«estandares» es un nombre reservado para un comando de equipo.py")
    if not NOMBRE_OK.match(nombre):
        raise ValueError("Nombre de proyecto: minúsculas, números y guiones (2-41 caracteres)")
    if (PROYECTOS / nombre / "config.json").exists():
        raise ValueError(f"Ya existe el proyecto {nombre}")
    if not repos:
        raise ValueError("Indica al menos un repositorio")
    if stack not in STACKS:
        raise ValueError(f"Stack desconocido: {stack}")
    ecfg = equipo_cfg()
    if not EQUIPO_JSON.exists():
        EQUIPO_JSON.write_text(json.dumps(ecfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    simulado = bool(ecfg.get("simular_actions"))
    yo = login()
    completos = [r if "/" in r else f"{yo}/{r}" for r in repos]
    for r in completos:
        if not REPO_OK.match(r):
            raise ValueError(f"Repositorio no válido: {r}")
    pd = PROYECTOS / nombre
    pd.mkdir(parents=True, exist_ok=True)
    log(f"Proyecto {nombre}: repos {', '.join(completos)}")

    if crear_repos:
        for r in completos:
            log(f"Creando repositorio privado {r}")
            gh("repo", "create", r, "--private", "--description", descripcion or nombre)

    principal = completos[0]
    clon = pd / "repo"
    if not (clon / ".git").exists():
        log(f"Clonando {principal}")
        git("clone", f"https://github.com/{principal}.git", str(clon), cwd=LAB)
    guardar_cfg_proyecto(nombre, {"repo": principal, "repos": completos, "descripcion": descripcion,
                                  "autor_autorizado": yo, "autores_autorizados": [yo], "clon_local": "repo",
                                  "fuente_cola": "tablero", "stack": stack, "color": color_por_defecto(nombre)})

    log("Creando el tablero del proyecto")
    plantilla = plantilla_tablero()
    log(f"Plantilla del tablero: {plantilla}" if plantilla else "Sin plantilla: habrá que crear las vistas a mano")
    r = script(nombre, "tablero.py", "crear", "--titulo", f"{C.nombre_equipo(ecfg)} · {nombre}",
               *(["--plantilla", plantilla] if plantilla else []), capturar=True)
    if r.returncode != 0:
        raise RuntimeError("tablero.py crear: " + (r.stderr or r.stdout)[-500:])
    tablero = json.loads((pd / "config.json").read_text(encoding="utf-8"))["tablero"]
    log(f"Tablero: {tablero.get('url')}")

    pendientes, prs = [], []
    for repo in completos:
        if repo == principal:
            rclon = clon
        else:
            rclon = pd / "estado" / "repos" / repo.split("/")[1]
            if not (rclon / ".git").exists():
                rclon.parent.mkdir(parents=True, exist_ok=True)
                git("clone", "--depth", "50", f"https://github.com/{repo}.git", str(rclon), cwd=LAB)
        vacio = git("rev-parse", "--verify", "HEAD", cwd=rclon, comprobar=False) == ""
        if vacio:
            log(f"{repo}: vacío → andamiaje «{stack}»")
            git("checkout", "-B", "main", cwd=rclon)
            andamiaje(rclon, repo.split("/")[1], stack, descripcion, tablero.get("url", ""))
            ci = {"checks": ["pruebas"], "workflows": [".github/workflows/pruebas.yml"]}
        else:
            ci = detectar_ci(repo)
            if not ci["checks"] and ci["workflows"]:
                raise RuntimeError(f"{repo} tiene CI ({', '.join(ci['workflows'])}) pero aún no hay ejecuciones en "
                                   f"{ci['rama']}: espera a que termine la primera y repite el alta")
            if not ci["checks"]:
                log(f"{repo}: sin CI propia → la PR añade pruebas.yml «{stack}»")
                ci = {"checks": ["pruebas"], "workflows": [".github/workflows/pruebas.yml"],
                      "extra": {} if (rclon / ".github/workflows/pruebas.yml").exists()
                      else {".github/workflows/pruebas.yml": PRUEBAS_YML[stack]}}
            else:
                log(f"{repo}: CI detectada ({', '.join(ci['workflows'])}) → checks requeridos: {', '.join(ci['checks'])}")
        url = instalar_en_repo(repo, rclon, tablero, ci["checks"], (ci["workflows"] or [None])[0],
                               directo=vacio, log=log, extra=ci.get("extra"))
        if url:
            prs.append(url)
            pendientes.append(f"Revisar e integrar la PR de instalación: {url}")
        if repo == principal:
            guardar_cfg_proyecto(nombre, {"ci": {"checks": ci["checks"], "timeout_s": 2400, "intervalo_s": 20}})
            git("fetch", "origin", cwd=clon, comprobar=False)
            git("remote", "set-head", "origin", "--auto", cwd=clon, comprobar=False)
        cfg_p = cfg_proyecto(nombre)
        pendientes += preparar_github(repo, tablero, simulado, cfg_p.get("agentes"),
                                      autores=cfg_p.get("autores_autorizados") or [cfg_p.get("autor_autorizado")])

    if not plantilla:
        pendientes.append(f"Crear las vistas «Tablero» y «Planning» en {tablero.get('url')}")
    guardar_cfg_proyecto(nombre, {"instalacion": {"prs": prs, "pendientes": pendientes, "fecha": C.ahora()}})
    log("Hecho. Pendiente para Óscar:\n  - " + "\n  - ".join(pendientes))
    return {"nombre": nombre, "tablero": tablero.get("url"), "prs": prs, "pendientes": pendientes}


def preparar_proyecto(nombre: str, log=print) -> list[str]:
    """`equipo.py <proyecto> preparar`: repite la preparación de GitHub de cada repo del proyecto (etiquetas,
    variables, secreto). Sirve, p. ej., tras añadir un agente en el config.json del proyecto: crea su etiqueta."""
    cfg = cfg_proyecto(nombre)
    tablero = cfg.get("tablero") or {}
    if not tablero.get("numero"):
        raise RuntimeError(f"El proyecto {nombre} no tiene tablero en su config.json")
    repos = [r for r in (cfg.get("repos") or [cfg.get("repo")]) if r]
    pendientes: list[str] = []
    con_error: list[str] = []
    variables_mal: list[str] = []
    for repo in repos:
        fallidas: list[str] = []
        pendientes += preparar_github(repo, tablero, bool(cfg.get("simular_actions")), cfg.get("agentes"), fallidas,
                                      autores=cfg.get("autores_autorizados") or [cfg.get("autor_autorizado")],
                                      fallidas_variables=variables_mal)
        if fallidas:
            con_error.append(repo)
            log(f"⚠ {repo}: GitHub rechazó {len(fallidas)} etiqueta(s):\n    " + "\n    ".join(fallidas))
        else:
            log(f"{repo}: etiquetas al día ({', '.join(e for e in colores_etiquetas(cfg.get('agentes')) if e.startswith('agent:'))})")
    try:  # campo Agente del tablero: sus opciones son los agentes activos (también los añadidos en el config.json)
        t = T.Tablero(tablero["owner"], tablero["numero"], tablero.get("owner_tipo", "user"), gh_bin())
        activos = C.agentes_activos(cfg.get("agentes"))
        if not activos and T.CAMPO_AGENTE not in t.campos:
            log(f"Campo {T.CAMPO_AGENTE} del tablero: no hay agentes activos; no lo creo")
        else:  # sin agentes activos, una sola opción que no es un agente (el coordinador revierte si se elige)
            hecho = t.asegurar_opciones(T.CAMPO_AGENTE, activos or [T.SIN_AGENTE])
            log(f"Campo {T.CAMPO_AGENTE} del tablero: {'creado' if hecho == 'creado' else 'opciones cambiadas' if hecho else 'ya estaba'}"
                f" ({', '.join(activos) or 'ningún agente activo'})")
    except Exception as e:  # noqa: BLE001 — sin el campo, el agente se sigue cambiando con la etiqueta
        pendientes.append(f"Campo {T.CAMPO_AGENTE} del tablero: {str(e)[:200]} (repite `preparar` cuando se pueda)")
    log("Pendiente para Óscar:\n  - " + "\n  - ".join(pendientes) if pendientes else "Nada pendiente.")
    for v in variables_mal:
        log(f"⚠ Variable AUTORES_AUTORIZADOS de {v}")
    if con_error:
        raise RuntimeError(f"preparar: faltan etiquetas en {', '.join(con_error)} (detalles arriba). Sin la etiqueta "
                           "de un agente, sus tareas no se pueden asignar: revisa los permisos del token de gh")
    if variables_mal:
        raise RuntimeError("preparar: la variable AUTORES_AUTORIZADOS no quedó como en el config.json en "
                           f"{', '.join(v.split(':')[0] for v in variables_mal)} (detalles arriba). Hasta corregirlo, "
                           "mover tarjetas con etiquetas usa una lista de autores equivocada: revisa los permisos "
                           "del token de gh sobre las variables de Actions")
    return pendientes


# --------------------------------------------------------------------------- migración v3 → v4

def migrar(nombre: str = "ensayo") -> None:
    viejo = LAB / "config.json"
    if not viejo.exists():
        sys.exit("No hay config.json de la v3 que migrar.")
    if C.LOCK_PATH.exists() and C.pid_vivo(int(json.loads(C.LOCK_PATH.read_text() or "{}").get("pid", 0))):
        sys.exit("Hay un coordinador en marcha: páralo antes de migrar.")
    pd = PROYECTOS / nombre
    if (pd / "config.json").exists():
        sys.exit(f"Ya existe proyectos/{nombre}.")
    cfg = json.loads(viejo.read_text(encoding="utf-8"))
    compartido = {k: v for k, v in cfg.items() if k in CLAVES_COMPARTIDAS}
    compartido["pruebas_comunes"] = {}
    propio = {k: v for k, v in cfg.items() if k not in CLAVES_COMPARTIDAS}
    propio.setdefault("repos", [propio.get("repo")])
    propio.setdefault("color", color_por_defecto(nombre))
    pd.mkdir(parents=True, exist_ok=True)
    viejo_estado, viejo_wt = (LAB / "estado").resolve(), (LAB / "worktrees").resolve()
    for d in ("estado", "worktrees", propio.get("clon_local", "repo")):
        if (LAB / d).exists():
            shutil.move(str(LAB / d), str(pd / d))
            print(f"movido {d} → proyectos/{nombre}/{d}")
    clon = pd / propio.get("clon_local", "repo")
    wts = [str(p) for p in (pd / "worktrees").glob("*")] if (pd / "worktrees").exists() else []
    if wts and (clon / ".git").exists():
        git("worktree", "repair", *wts, cwd=clon, comprobar=False)
    db = pd / "estado" / "registro.db"
    if db.exists():
        con = sqlite3.connect(str(db))
        con.execute("UPDATE tareas SET worktree = replace(worktree, ?, ?)", (str(viejo_wt), str((pd / "worktrees").resolve())))
        con.commit()
        con.close()
    if not EQUIPO_JSON.exists():
        EQUIPO_JSON.write_text(json.dumps(compartido, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (pd / "config.json").write_text(json.dumps(propio, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    viejo.rename(LAB / "config.json.v3.bak")
    print(f"Migrado a proyectos/{nombre}. Configuración compartida en equipo.json; copia de seguridad: config.json.v3.bak")
    print(f"Comprueba: python3 equipo.py {nombre} estado")


# --------------------------------------------------------------------------- CLI

COMANDOS_TABLERO = {"tablero"}
COMANDOS_ENSAYO = {"ensayo": "ensayo.py", "ensayo-tablero": "ensayo_tablero.py"}


def main() -> None:
    a = sys.argv[1:]
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if not a or a[0] in ("-h", "--help", "ayuda"):
        print(__doc__)
        return
    if a[0] == "proyectos":
        lista = proyectos()
        if not lista:
            print("No hay proyectos. Crea uno con `importar` o `nuevo`, o migra la v3 con `migrar`.")
        for p in lista:
            c = cfg_proyecto(p)
            pid = coordinador_activo(p)
            print(f"{p:22} {'● en marcha (PID ' + str(pid) + ')' if pid else '○ parado':24} "
                  f"{', '.join(c.get('repos') or [c.get('repo')])}  {(c.get('tablero') or {}).get('url', '')}")
        return
    if a[0] == "migrar":
        migrar(a[1] if len(a) > 1 else "ensayo")
        return
    if a[0] == "actualizar":
        if len(a) > 2 and a[1] == "modo":
            try:
                print(f"Modo de actualización: {guardar_modo_actualizacion(a[2])['modo']}")
            except ValueError as e:
                sys.exit(str(e))
            return
        res = actualizar_equipo()
        sys.exit(0 if res["ok"] else 1)
    if a[0] == "estandares" and (
            len(a) == 1 or a[1] in ("init", "-h", "--help") or "estandares" not in proyectos()):
        comando_estandares(a[1:])
        return
    if a[0] == "panel":
        import panel
        puerto = int(a[a.index("--puerto") + 1]) if "--puerto" in a else 8765
        panel.servir(puerto, abrir="--no-abrir" not in a)
        return
    if a[0] in ("importar", "nuevo"):
        import argparse
        ap = argparse.ArgumentParser(prog=f"equipo.py {a[0]}")
        ap.add_argument("nombre")
        ap.add_argument("--repo", action="append", required=True)
        ap.add_argument("--stack", default="vacio", choices=STACKS)
        ap.add_argument("--descripcion", default="")
        x = ap.parse_args(a[1:])
        crear_proyecto(x.nombre, x.repo, crear_repos=a[0] == "nuevo", stack=x.stack, descripcion=x.descripcion)
        return
    nombre, resto = a[0], a[1:]
    if nombre not in proyectos():
        sys.exit(f"No existe el proyecto «{nombre}». Proyectos: {', '.join(proyectos()) or '(ninguno)'}")
    if not resto:
        sys.exit("Falta el comando: vigilar, una-vez, estado, parar, reanudar N, tablero ver…")
    if resto[0] == "preparar":
        try:
            preparar_proyecto(nombre)
        except RuntimeError as e:
            sys.exit(str(e))
        return
    if resto[0] == "estandares":
        comando_estandares(resto[1:], nombre)
        return
    if resto[0] in COMANDOS_TABLERO:
        sys.exit(script(nombre, "tablero.py", *resto[1:]).returncode)
    if resto[0] in COMANDOS_ENSAYO:
        sys.exit(script(nombre, COMANDOS_ENSAYO[resto[0]], *resto[1:]).returncode)
    sys.exit(script(nombre, "coordinador.py", *resto).returncode)


if __name__ == "__main__":
    main()
