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


def powershell(comando):
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", comando]


def ollama_get(cfg: dict, ruta: str, cuerpo: dict | None = None, timeout=5):
    url = cfg["ollama_url"].rstrip("/") + ruta
    if cfg.get("_ollama_windows") and ruta in ("/api/tags", "/api/ps"):
        consulta = powershell(f"(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:11434{ruta} "
                                 f"-TimeoutSec {int(timeout)}).Content")
        return json.loads(subprocess.check_output(consulta, timeout=timeout + 2, stderr=subprocess.DEVNULL))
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


def preparar(cfg, agente, comprobar, residentes=None):
    url = urlsplit(cfg["ollama_url"])
    local = url.hostname in ("localhost", "127.0.0.1", "::1")
    minimo = agente.get("ram_minima_gb", 0)
    if local and isinstance(minimo, (int, float)) and minimo > 0:
        libre = ram_libre_gb()
        if libre is not None and libre < minimo:
            modelo = agente.get("modelo", "").removeprefix("ollama/").removesuffix(":latest")
            if not modelo or not residentes or not any(
                    nombre.removesuffix(":latest") == modelo for nombre in residentes(cfg)):
                raise NoDisponible(f"RAM libre {libre:.1f} GB, mínimo {minimo} GB")
    ok, _ = comprobar(cfg)
    if ok:
        return
    if local and url.scheme == "http" and url.port == 11434:
        try:
            proceso = arrancar(windows=cfg.get("_ollama_windows"))
        except OSError as exc:
            raise NoDisponible("no se pudo arrancar Ollama") from exc
        for _ in range(10):
            time.sleep(1)
            ok, _ = comprobar(cfg)
            if ok:
                return
            if proceso.poll() not in (None, 0):
                break
    raise NoDisponible("Ollama no responde")


CARGA = re.compile(r"CUDA error|(?:CUDA |GPU )?out of memory|requires more (?:system )?memory"
                   r"|not enough (?:system )?memory|insufficient memory|failed to allocate"
                   r"|unable to allocate|cannot allocate memory|error loading model|failed to load model"
                   r"|no hay suficiente memoria", re.I)


def comprobar_carga(r, ultima_linea):
    for salida in (r.stderr, r.stdout):
        linea = ultima_linea(salida)
        # Solo el diagnóstico final, sin buscar coincidencias en código o trazas de pruebas.
        prefijo = re.match(r"^(?:ollama(?::| error:)?\s+)?(?:error:\s*)?"
                           r"(?:500 Internal Server Error:\s*)?(?:model\s+)?", linea, re.I)
        fallo = CARGA.match(linea, prefijo.end())
        if fallo:
            raise NoDisponible(f"Ollama no pudo cargar el modelo ({fallo.group()})")
