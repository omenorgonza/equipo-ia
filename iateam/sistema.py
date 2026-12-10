"""Utilidades de base del coordinador (R3 de la épica #198): registro en consola, hora, configuración anidada,
lanzamiento de procesos sin shell (con el árbol de procesos bajo control) y redacción de secretos.

Movido tal cual desde coordinador.py, que lo reexporta: `import coordinador as C; C.ejecutar, C.log, C.env_con_pwd`
siguen existiendo. Solo biblioteca estándar; este módulo no importa coordinador.py.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

IS_WIN = os.name == "nt"

# Variables que podrían desviar el trabajo a un proveedor de pago o en la nube.
ENV_PREFIJOS_PROHIBIDOS = (
    "ANTHROPIC_", "CLAUDE_CODE_USE_", "AWS_BEARER_TOKEN_BEDROCK", "OPENAI_",
    "AZURE_OPENAI", "GEMINI_", "GOOGLE_API_KEY", "GOOGLE_GENERATIVE_AI",
    "OPENROUTER_", "GROQ_", "MISTRAL_", "DEEPSEEK_", "XAI_", "TOGETHER_",
    "FIREWORKS_", "CEREBRAS_", "COHERE_", "VERTEX_", "CODEX_API_KEY",
)

_print_lock = threading.Lock()


def log(msg: str) -> None:
    with _print_lock:
        print(f"[{dt.datetime.now():%H:%M:%S}] {msg}", flush=True)


def ahora() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def reloj() -> float:
    """Hora actual (epoch) para las cuotas (#176). EQUIPO_AHORA (epoch en segundos) la simula en los ensayos: este es
    el único sitio que lee esa variable."""
    valor = os.environ.get("EQUIPO_AHORA", "").strip()
    if valor:
        try:
            return float(valor)
        except ValueError:
            pass
    return time.time()


def _paginas_json(out: str | None) -> list:
    """Salida de `gh api --paginate` de una lista: gh concatena las páginas («[…][…]») → una sola lista."""
    dec, pos, lista, out = json.JSONDecoder(), 0, [], out or ""
    while True:
        while pos < len(out) and out[pos].isspace():
            pos += 1
        if pos >= len(out):
            return lista
        pagina, pos = dec.raw_decode(out, pos)
        lista += pagina if isinstance(pagina, list) else []


def fusionar(base: dict, encima: dict) -> dict:
    r = dict(base)
    for k, v in encima.items():
        r[k] = fusionar(r[k], v) if isinstance(v, dict) and isinstance(r.get(k), dict) else v
    return r


def resolver_bin(cmd: list[str]) -> list[str]:
    """Resuelve el ejecutable con PATH/PATHEXT (claude.exe, opencode.cmd...)."""
    if not cmd:
        return cmd
    if cmd[0] == "{python}":
        return [sys.executable] + cmd[1:]
    encontrado = shutil.which(cmd[0])
    return ([encontrado] if encontrado else [cmd[0]]) + cmd[1:]


def expandir(cmd: list[str]) -> list[str]:
    return [sys.executable if c == "{python}" else c for c in cmd]


def entorno_limpio() -> dict:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(ENV_PREFIJOS_PROHIBIDOS)}
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


# --------------------------------------------------------------------------- procesos

def env_con_pwd(env: dict | None, cwd: Path | None) -> dict | None:
    """Con `cwd`, PWD apunta a esa carpeta. Un hijo hereda PWD del coordinador (arrancado en el lab) aunque se le lance
    en otra carpeta, y OpenCode toma PWD (no la carpeta real) como directorio de trabajo: escribía en el lab en vez de
    en el worktree. Comprobado: `PWD=<lab> opencode run` desde /tmp crea el archivo en el lab."""
    if not cwd:
        return env
    e = dict(os.environ if env is None else env)
    e["PWD"] = os.path.abspath(str(cwd))
    return e


def ejecutar(cmd: list[str], cwd: Path | None = None, timeout: int | None = None,
             stdin_text: str | None = None, env: dict | None = None,
             comprobar: bool = False) -> subprocess.CompletedProcess:
    """Ejecuta sin shell. Mata el árbol de procesos si vence el tiempo."""
    cmd = resolver_bin(cmd)
    env = env_con_pwd(env, cwd)
    kwargs = dict(cwd=str(cwd) if cwd else None, env=env, stdout=subprocess.PIPE,
                  stderr=subprocess.PIPE, stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
                  text=True, encoding="utf-8", errors="replace")
    if IS_WIN:
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    try:
        p = subprocess.Popen(cmd, **kwargs)
    except FileNotFoundError:
        return subprocess.CompletedProcess(cmd, 127, "", f"No se encuentra el ejecutable: {cmd[0]}")
    try:
        out, err = p.communicate(stdin_text, timeout=timeout)
    except subprocess.TimeoutExpired:
        matar_arbol(p)
        out, err = p.communicate()
        r = subprocess.CompletedProcess(cmd, -9, out, (err or "") + "\n[coordinador] TIEMPO MÁXIMO EXCEDIDO")
        r.timeout = True  # type: ignore[attr-defined]
        return r
    r = subprocess.CompletedProcess(cmd, p.returncode, out, err)
    if comprobar and r.returncode != 0:
        raise RuntimeError(f"Falló {' '.join(cmd)}\n{r.stdout}\n{r.stderr}")
    return r


def ejecutar_en_directo(cmd: list[str], cwd: Path | None = None, timeout: int | None = None,
                        stdin_text: str | None = None, env: dict | None = None,
                        resumir=None, al_linea=None, al_crudo=None) -> subprocess.CompletedProcess:
    """Como `ejecutar`, pero entrega cada línea de salida según llega (para el log en directo y la última
    actividad). `resumir(linea)` convierte una línea de stdout en texto legible (None = sin texto);
    `al_linea(texto)` recibe el texto ya filtrado de secretos (o None si la línea no tenía resumen);
    `al_crudo(flujo, linea)` recibe la línea tal cual («out» o «err»), para la «Cocina abierta», que filtra al escribir."""
    cmd = resolver_bin(cmd)
    env = env_con_pwd(env, cwd)
    kwargs = dict(cwd=str(cwd) if cwd else None, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                  stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
                  text=True, encoding="utf-8", errors="replace", bufsize=1)
    if IS_WIN:
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    try:
        p = subprocess.Popen(cmd, **kwargs)
    except FileNotFoundError:
        return subprocess.CompletedProcess(cmd, 127, "", f"No se encuentra el ejecutable: {cmd[0]}")
    partes: dict[str, list[str]] = {"out": [], "err": []}

    def leer(flujo, clave: str) -> None:
        try:
            for linea in flujo:
                partes[clave].append(linea)
                l = linea.rstrip("\r\n")
                if not l.strip():
                    continue
                if al_crudo:
                    try:
                        al_crudo(clave, l)
                    except Exception:  # noqa: BLE001 — la cocina nunca para al agente
                        pass
                if clave == "err":
                    texto = "[stderr] " + l
                else:
                    try:
                        texto = resumir(l) if resumir else l
                    except Exception:  # noqa: BLE001 — un evento raro no corta la lectura
                        texto = l
                if al_linea:
                    try:
                        al_linea(redactar(texto)[:500] if texto else None)
                    except Exception:  # noqa: BLE001 — el log en directo nunca para al agente
                        pass
        except (OSError, ValueError):
            pass

    hilos = [threading.Thread(target=leer, args=(p.stdout, "out"), daemon=True),
             threading.Thread(target=leer, args=(p.stderr, "err"), daemon=True)]
    for h in hilos:
        h.start()
    if stdin_text is not None:
        try:
            p.stdin.write(stdin_text)
            p.stdin.close()
        except (BrokenPipeError, OSError, ValueError):
            pass
    vencido = False
    try:
        p.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        matar_arbol(p)
        p.wait()
        vencido = True
    # Las últimas líneas (stdout y stderr) deben llegar al log antes de dar el paso por acabado: se espera a los
    # dos hilos de lectura (con un plazo común, por si un nieto retiene las tuberías abiertas).
    fin = time.time() + 30
    for h in hilos:
        h.join(timeout=max(0.1, fin - time.time()))
    out, err = "".join(partes["out"]), "".join(partes["err"])
    if vencido:
        r = subprocess.CompletedProcess(cmd, -9, out, err + "\n[coordinador] TIEMPO MÁXIMO EXCEDIDO")
        r.timeout = True  # type: ignore[attr-defined]
        return r
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


def matar_arbol(p: subprocess.Popen) -> None:
    try:
        if IS_WIN:
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
        else:
            import signal
            os.killpg(p.pid, signal.SIGKILL)
    except Exception:
        p.kill()


def pid_vivo(pid: int) -> bool:
    if pid <= 0:
        return False
    if IS_WIN:
        import ctypes
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        h = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


# --------------------------------------------------------------------------- secretos

def redactar(texto: str) -> str:
    texto = re.sub(r"(sk-ant-[\w-]{4})[\w-]+", r"\1…", texto)
    texto = re.sub(r"\b(sk-(?!ant-)[A-Za-z0-9_-]{2})[A-Za-z0-9_-]{6,}", r"\1…", texto)  # claves de OpenAI
    texto = re.sub(r"((?:access|refresh|id)_token|api_key|OPENAI_API_KEY|CODEX_API_KEY)([\"']?\s*[:=]\s*[\"']?)[^\s\"',}]+",
                   r"\1\2***", texto, flags=re.I)
    texto = re.sub(r"\beyJ[A-Za-z0-9_-]{8,}(\.[A-Za-z0-9_-]+){0,2}", "eyJ…", texto)  # JWT (sesión de ChatGPT)
    texto = re.sub(r"(gh[pousr]_[A-Za-z0-9]{2})[A-Za-z0-9_]+", r"\1…", texto)
    texto = re.sub(r"(github_pat_[A-Za-z0-9]{2})[A-Za-z0-9_]+", r"\1…", texto)
    texto = re.sub(r"(Bearer\s+)[A-Za-z0-9._~+/=-]{8,}", r"\1***", texto, flags=re.I)
    return re.sub(r"(Token:\s*)\S+", r"\1***", texto)
