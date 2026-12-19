"""Disponibilidad de Ollama y recursos de la máquina local."""
import ctypes
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import time
import urllib.request
from urllib.parse import urlsplit

from .errores import Bloqueo


class NoDisponible(Bloqueo):
    autor = False

    def __init__(self, detalle):
        super().__init__(f"Motor local no disponible: {detalle}",
                         "Comprueba Ollama y la memoria libre o cambia de agente y reanuda.")


def en_wsl():
    return os.name == "posix" and ("WSL_DISTRO_NAME" in os.environ or "microsoft" in platform.release().lower())


def cliente_windows(binario):
    ruta = Path(binario.lower())
    return ruta.suffix in (".exe", ".cmd", ".bat") or (
        not ruta.suffix and re.match(r"^/mnt/[a-z]/", str(ruta)) is not None
        and (ruta.parent.name == "npm" or Path(binario + ".cmd").is_file()))


def configurar_cliente(cfg, binario):
    """En WSL con NAT, el localhost de un cliente Windows pertenece al anfitrión."""
    if en_wsl() and cfg["ollama_url"].rstrip("/") in ("http://127.0.0.1:11434", "http://localhost:11434"):
        return dict(cfg, _ollama_windows=cliente_windows(shutil.which(binario) or binario))
    return cfg


def timeout_agente(cfg, nombre):
    """Usa el límite global si no hay configuración específica del agente."""
    agente = cfg.get("agentes", {}).get(nombre, {})
    return agente.get("timeout_agente_s", cfg["timeout_agente_s"])


def entorno_modelo(env, agente, modelo):
    """Aplica las opciones de OpenCode solo al proceso de esta tarea."""
    env = env.copy()
    if agente.get("max_salida_tokens"):
        env["OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX"] = str(agente["max_salida_tokens"])
    if agente.get("razonamiento"):
        proveedor, nombre = modelo.split("/", 1)
        config = json.loads(env.get("OPENCODE_CONFIG_CONTENT") or "{}")
        proveedor_cfg = config.setdefault("provider", {}).setdefault(proveedor, {})
        ficha = proveedor_cfg.setdefault("models", {}).setdefault(nombre, {})
        ficha.setdefault("options", {})["reasoningEffort"] = agente["razonamiento"]
        env["OPENCODE_CONFIG_CONTENT"] = json.dumps(config)
    return env


def powershell(comando):
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", comando]


def ollama_get(cfg: dict, ruta: str, cuerpo: dict | None = None, timeout=5):
    url = cfg["ollama_url"].rstrip("/") + ruta
    if cfg.get("_ollama_windows") and ruta in ("/api/tags", "/api/ps"):
        destino = url.replace("'", "''")
        consulta = (f"(Invoke-WebRequest -UseBasicParsing -Uri '{destino}' "
                    f"-TimeoutSec {int(timeout)} -ErrorAction Stop).Content")
        if cfg.get("_esperar_arranque") and ruta == "/api/tags":
            # Un solo proceso de PowerShell para todos los sondeos de arranque.
            consulta = ("foreach ($i in 1..10) { Start-Sleep -Seconds 1; try { " + consulta +
                        "; break } catch { if ($i -eq 10) { throw } } }")
            timeout = 10 * (timeout + 1)
        return json.loads(subprocess.check_output(powershell(consulta), timeout=timeout + 2, stderr=subprocess.DEVNULL))
    data = json.dumps(cuerpo).encode() if cuerpo is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def ollama_disponible(cfg: dict) -> tuple[bool, str]:
    try:
        tags = ollama_get(cfg, "/api/tags")
        return True, ", ".join(m["name"] for m in tags.get("models", []))
    except Exception as e:
        return False, str(e)


def ollama_ps(cfg: dict) -> list[str]:
    try:
        return [m["name"] for m in ollama_get(cfg, "/api/ps").get("models", [])]
    except Exception:
        return []


def ram_libre_gb():
    """Memoria disponible en GiB, o None si el sistema no la ofrece."""
    try:
        if en_wsl():
            consulta = powershell("(Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory")
            kib = subprocess.check_output(consulta, timeout=5, stderr=subprocess.DEVNULL)
            return int(kib) / 2**20
        if os.name == "nt":
            # MEMORYSTATUSEX: longitud, carga y siete contadores de 64 bits.
            datos = (ctypes.c_uint64 * 8)()
            datos[0] = ctypes.sizeof(datos)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(datos)):
                return datos[2] / 2**30
        else:
            for linea in Path("/proc/meminfo").read_text().splitlines():
                if linea.startswith("MemAvailable:"):
                    return int(linea.split()[1]) / 2**20
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        pass
    return None


def arrancar(*, windows=None):
    comando = ["ollama", "serve"]
    if en_wsl():
        nativo = shutil.which("ollama") if windows is False else None
        exe = shutil.which("ollama.exe") if windows is None else None
        if not (nativo or exe):
            script = (r'$exe = (Get-Command ollama.exe -ErrorAction SilentlyContinue).Source; '
                      r'if (!$exe) { $exe = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" }; '
                      r'Start-Process -FilePath $exe -ArgumentList serve -WindowStyle Hidden -ErrorAction Stop')
            return subprocess.Popen(powershell(script), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, start_new_session=True)
        comando = [nativo or exe, "serve"]
    elif os.name == "nt":
        exe = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama.exe"
        if exe.is_file():
            comando[0] = str(exe)
    return subprocess.Popen(comando, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=en_wsl(),
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def elegir_modelo(cfg, agente, residentes):
    """Prueba las variantes en orden con una sola lectura de RAM por tarea."""
    variantes = agente.get("variantes") or [agente]
    libre = None
    cargados = None
    for variante in variantes:
        modelo = variante.get("modelo")
        minimo = variante.get("ram_minima_gb", 0)
        # bool no cuenta como número aquí: se trata como mínimo ausente.
        if isinstance(minimo, bool) or not isinstance(minimo, (int, float)) or minimo <= 0:
            return modelo
        if libre is None:
            libre = ram_libre_gb()
        if libre is None:
            # Sin lectura de RAM manda la primera variante, no el RELLENAR_ de ejemplo.
            return modelo or agente.get("modelo")
        if libre >= minimo:
            return modelo
        if modelo and residentes:
            if cargados is None:
                cargados = {nombre.removesuffix(":latest") for nombre in residentes(cfg)}
            if modelo.removeprefix("ollama/").removesuffix(":latest") in cargados:
                return modelo
    raise NoDisponible(f"RAM libre {libre:.1f} GB, mínimo {minimo} GB")


def preparar(cfg, agente, comprobar, residentes=None):
    url = urlsplit(cfg["ollama_url"])
    local = url.hostname in ("localhost", "127.0.0.1", "::1")
    modelo = elegir_modelo(cfg, agente, residentes) if local else agente.get("modelo")
    ok, _ = comprobar(cfg)
    if ok:
        return modelo
    if local and url.scheme == "http" and url.port == 11434:
        try:
            proceso = arrancar(windows=cfg.get("_ollama_windows"))
        except OSError as exc:
            raise NoDisponible("no se pudo arrancar Ollama") from exc
        if cfg.get("_ollama_windows"):
            if comprobar(dict(cfg, _esperar_arranque=True))[0]:
                return modelo
            raise NoDisponible("Ollama no responde")
        for _ in range(10):
            time.sleep(1)
            ok, _ = comprobar(cfg)
            if ok:
                return modelo
            if proceso.poll() not in (None, 0):
                break
    raise NoDisponible("Ollama no responde")


CARGA = re.compile(r"CUDA error|(?:CUDA |GPU )?out of memory|requires more (?:system )?memory"
                   r"|not enough (?:system )?memory|insufficient memory|failed to allocate"
                   r"|unable to allocate|cannot allocate memory|error loading model|failed to load model"
                   r"|no hay suficiente memoria", re.I)


def _mensajes_error(dato, error=False):
    if isinstance(dato, dict):
        error = error or "error" in dato or any(
            str(dato.get(k, "")).lower().endswith("error") for k in ("type", "level", "name"))
        for clave, valor in dato.items():
            if clave in ("error", "message", "detail", "reason", "cause") or isinstance(valor, (dict, list)):
                yield from _mensajes_error(valor, error)
    elif isinstance(dato, list):
        for valor in dato:
            yield from _mensajes_error(valor, error)
    elif error and isinstance(dato, str):
        yield dato


def comprobar_carga(r, ultima_linea):
    for salida in (r.stderr, r.stdout):
        # Con éxito solo cuenta el diagnóstico final explícito del cliente.
        lineas = (salida or "").splitlines() if r.returncode else [salida]
        bloque = False
        for texto in lineas:
            linea = ultima_linea(texto)
            if linea.startswith(("```", "~~~")):
                bloque = not bloque
                continue
            if bloque or not linea:
                continue
            if r.returncode and linea.startswith("{"):
                try:
                    fallo = next((m for msg in _mensajes_error(json.loads(linea))
                                  if (m := CARGA.search(msg))), None)
                except (ValueError, RecursionError):
                    continue
            elif r.returncode and re.match(
                    r"^(?:\[[^]]+\]\s*)?(?:error:|ERROR\s+service=|ollama(?: error)?:|API(?:Call)?Error:|500 Internal Server Error:)",
                    linea, re.I):
                fallo = CARGA.search(linea)
            else:
                prefijo = re.match(r"^(?:ollama(?::| error:)?\s+)?(?:error:\s*)?"
                                   r"(?:500 Internal Server Error:\s*)?(?:model\s+)?", linea, re.I)
                fallo = CARGA.match(linea, prefijo.end())
            if fallo:
                raise NoDisponible(f"Ollama no pudo cargar el modelo ({fallo.group()})")
