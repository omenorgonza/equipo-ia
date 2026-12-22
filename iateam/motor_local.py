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
    if ruta.suffix:
        return ruta.suffix in (".exe", ".cmd", ".bat")
    if not re.match(r"^/mnt/[a-z]/", str(ruta)):
        return False
    if ruta.parent.name != "npm" and not Path(binario + ".cmd").is_file():
        return False
    try:
        with Path(binario).open("rb") as archivo:
            inicio = archivo.read(4096)
    except OSError:
        return False
    return inicio.startswith(b"#!") and b"basedir=" in inicio and b"node_modules/" in inicio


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


def consejo_contexto(modelo: str, minimo: int, agente: str = "local") -> str:
    base = modelo.split(":")[0]
    opcion = "" if agente == "local" else f"--agente {agente} "
    return (f"  ⚠ {modelo} no fija un contexto ≥ {minimo} tokens: OpenCode no cabrá y el agente se atascará.\n"
            f"    En PowerShell de Windows crea una variante y usa esa:\n"
            f"      \"FROM {modelo}`nPARAMETER num_ctx 32768\" | Set-Content -Encoding ascii \"$env:TEMP\\Modelfile-ctx\"\n"
            f"      ollama create {base}-32k -f \"$env:TEMP\\Modelfile-ctx\"\n"
            f"    y después: python3 coordinador.py configurar-local {opcion}--modelo {base}-32k:latest")


def powershell(comando):
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", comando]


def ollama_get(cfg: dict, ruta: str, cuerpo: dict | None = None, timeout=5):
    url = cfg["ollama_url"].rstrip("/") + ruta
    if cfg.get("_ollama_windows") and ruta in ("/api/tags", "/api/ps"):
        if urlsplit(url).hostname == "localhost":
            url = re.sub(r"(?<=://)localhost(?=[:/])", "127.0.0.1", url, count=1, flags=re.I)
        destino = url.replace("'", "''")
        consulta = (f"(Invoke-WebRequest -UseBasicParsing -Uri '{destino}' "
                    f"-TimeoutSec {int(timeout)} -ErrorAction Stop).Content")
        if cfg.get("_esperar_arranque") and ruta == "/api/tags":
            # Un solo proceso de PowerShell para todos los sondeos de arranque.
            n = cfg["_esperar_arranque"]
            consulta = (f"foreach ($i in 1..{n}) " + "{ Start-Sleep -Seconds 1; try { " + consulta +
                        "; break } catch { if ($i -eq " + str(n) + ") { throw } } }")
            timeout = n * (timeout + 1)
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
            arrancar(windows=cfg.get("_ollama_windows"))
        except OSError as exc:
            raise NoDisponible("no se pudo arrancar Ollama") from exc
        espera = cfg.get("ollama_arranque_s", 30)
        if type(espera) is not int or espera < 1:
            espera = 30
        if cfg.get("_ollama_windows"):
            if comprobar(dict(cfg, _esperar_arranque=espera))[0]:
                return modelo
        else:
            for _ in range(espera):
                time.sleep(1)
                if comprobar(cfg)[0]:
                    return modelo
        if comprobar(cfg)[0]:
            return modelo
        raise NoDisponible(f"Ollama no responde tras {espera} s de espera y un sondeo extra")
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


_PREFIJO = re.compile(
    r"^(?:\[[^]]+\]\s*)?(?:ollama(?: error)?[: ]\s*)?(?:(?:error|API(?:Call)?Error):\s*)?"
    r"(?:500 Internal Server Error:\s*)?(?:model\s+)?", re.I)


def _fallo_carga(mensaje):
    return CARGA.match(mensaje, _PREFIJO.match(mensaje).end())


def comprobar_carga(r, ultima_linea):
    for es_stdout, salida in ((False, r.stderr), (True, r.stdout)):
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
                                  if (m := _fallo_carga(msg.strip()))), None)
                except (ValueError, RecursionError):
                    continue
            elif r.returncode and linea.startswith("ERROR service="):
                mensaje = re.search(r'\b(?:message|error|msg)="?([^"]+)', linea)
                fallo = mensaje and _fallo_carga(mensaje[1])
            elif r.returncode and es_stdout and not _PREFIJO.match(linea).end():
                # En la transcripción exigimos una marca de diagnóstico.
                continue
            elif r.returncode or not linea.lower().startswith(("[", "api")):
                fallo = _fallo_carga(linea)
            else:
                continue
            if fallo:
                raise NoDisponible(f"Ollama no pudo cargar el modelo ({fallo.group()})")


# #471: umbrales en GB (aviso, alerta). RAM: la variante grande de Qwen4 pide 21 y la pequeña 10 (#406).
UMBRALES = {"disco": (15, 5), "ram": (21, 10)}
_salud = {}


def disco_libre_gb(ruta):
    """Espacio libre en GiB de la unidad de `ruta`, o None si no se puede medir."""
    try:
        return shutil.disk_usage(ruta).free / 2**30
    except (OSError, ValueError, TypeError):
        return None


def nivel(clave, gb):
    """«ok», «aviso», «alerta» o «desconocido» según UMBRALES[clave]."""
    aviso, alerta = UMBRALES[clave]
    return "desconocido" if gb is None else "alerta" if gb < alerta else "aviso" if gb < aviso else "ok"


def disco_lleno(ruta):
    """True si el disco está por debajo del umbral de alerta: no se lanza nada nuevo."""
    return nivel("disco", disco_libre_gb(ruta)) == "alerta"


def salud(ruta, urls=(), cache_s=15):
    """Disco libre, RAM libre y modelos cargados en Ollama (vista Motores). Nunca lanza."""
    url = next((u for u in urls if isinstance(u, str) and re.match(r"https?://(localhost|127\.0\.0\.1|\[::1\])(?=[:/]|$)", u)),
               "http://127.0.0.1:11434")
    if (guardada := _salud.get((str(ruta), url))) and time.time() - guardada[0] < cache_s:
        return guardada[1]
    disco, ram = disco_libre_gb(ruta), ram_libre_gb()
    d = {"disco_gb": disco and round(disco, 1), "disco_nivel": nivel("disco", disco),
         "ram_gb": ram and round(ram, 1), "ram_nivel": nivel("ram", ram), "umbrales": UMBRALES,
         "modelos": [], "ollama_error": None}
    try:
        d["modelos"] = [m["name"] for m in ollama_get({"ollama_url": url}, "/api/ps", timeout=2).get("models", [])]
    except Exception as e:  # noqa: BLE001 — sin Ollama se informa, el panel sigue
        d["ollama_error"] = f"Ollama no responde en {url}: {str(e)[:120]}"
    _salud[(str(ruta), url)] = (time.time(), d)
    return d


__test__ = {"cliente": r"""
>>> from unittest.mock import patch, mock_open
>>> cfg = {"ollama_url": "http://localhost:11434"}
>>> ruta = "/mnt/c/npm/agente"
>>> with patch.object(Path, "open", mock_open(read_data=b"\x7fELF")):
...     cliente_windows(ruta)
False
>>> with patch.object(Path, "open", mock_open(read_data=b"#!/bin/sh\nbasedir=x\nnode_modules/a")), patch(__name__ + ".en_wsl", return_value=True), patch.object(shutil, "which", return_value=ruta):
...     win = configurar_cliente(cfg, "agente")
>>> assert win["_ollama_windows"]
>>> with patch.object(subprocess, "check_output", return_value=b"{}") as ps:
...     _ = ollama_get(dict(win, _esperar_arranque=23), "/api/tags")
>>> orden = ps.call_args.args[0][-1]
>>> ps.call_count == 1 and "1..23" in orden and "127.0.0.1:11434/api/tags" in orden
True
""", "carga": r"""
>>> def falla(texto):
...     try:
...         comprobar_carga(subprocess.CompletedProcess([], 1, texto), str.strip)
...     except NoDisponible:
...         return True
...     return False
>>> falla("Error: assert 'out of memory' in msg\n```\nError: out of memory\n```")
False
>>> falla('inicio\n{"error":{"message":"model requires more system memory"}}\nfin')
True
>>> falla("out of memory en las pruebas\nfailed to load model es el texto esperado")
False
>>> falla("inicio\nAPIError: CUDA out of memory\nfin")
True
""", "motor_local": """
>>> from unittest.mock import Mock, patch
>>> import coordinador as C
>>> p = Mock(cfg={"escalar_fallos": True})
>>> fallo = NoDisponible("sin RAM")
>>> fallo.autor = True
>>> p._procesar.side_effect = [fallo, "hecha"]
>>> t = {"fallos_cuenta": {"local": 1}}
>>> p._tiempos.return_value = t
>>> with patch.object(C, "obtener", return_value={"agente": "local"}), patch.object(C, "actualizar"):
...     C.Procesador._procesar_reintentando(p, None, {"number": 402}, [])
'hecha'
>>> t["fallos_cuenta"], p._escalar_por_fallos.call_args.args[-1]
({'local': 1}, 0)
"""}
