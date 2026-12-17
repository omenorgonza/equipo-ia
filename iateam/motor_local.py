"""Disponibilidad de Ollama y recursos de la máquina local."""
import ctypes
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import time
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


def arrancar():
    comando = ["ollama", "serve"]
    if en_wsl():
        exe = shutil.which("ollama.exe")
        comando = [exe, "serve"] if exe else powershell(
            r'& "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" serve')
    elif os.name == "nt":
        exe = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama.exe"
        if exe.is_file():
            comando[0] = str(exe)
    return subprocess.Popen(comando, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def preparar(cfg, agente, comprobar):
    url = urlsplit(cfg["ollama_url"])
    local = url.hostname in ("localhost", "127.0.0.1", "::1")
    minimo = agente.get("ram_minima_gb", 0)
    if local and isinstance(minimo, (int, float)) and minimo > 0:
        libre = ram_libre_gb()
        if libre is not None and libre < minimo:
            raise NoDisponible(f"RAM libre {libre:.1f} GB, mínimo {minimo} GB")
    ok, _ = comprobar(cfg)
    if ok:
        return
    if local and url.scheme == "http" and url.port == 11434:
        try:
            proceso = arrancar()
        except OSError as exc:
            raise NoDisponible("no se pudo arrancar Ollama") from exc
        for _ in range(10):
            time.sleep(1)
            ok, _ = comprobar(cfg)
            if ok:
                return
            if proceso.poll() is not None:
                break
    raise NoDisponible("Ollama no responde")


CARGA = re.compile(r"CUDA error|(?:CUDA |GPU )?out of memory|requires more (?:system )?memory"
                   r"|not enough (?:system )?memory|insufficient memory|failed to allocate"
                   r"|unable to allocate|cannot allocate memory|error loading model|failed to load model"
                   r"|no hay suficiente memoria", re.I)


def comprobar_carga(r, ultima_linea):
    for salida in (r.stderr, r.stdout):
        linea = ultima_linea(salida)
        if r.returncode:
            fallo = CARGA.search((salida or "")[-2000:])
        else:
            fallo = CARGA.search(linea) if re.match(r"^(?:error\b|model\b)", linea, re.I) else CARGA.match(linea)
        if fallo:
            raise NoDisponible(f"Ollama no pudo cargar el modelo ({fallo.group()})")
