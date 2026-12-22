"""Panel local de __NOMBRE_EQUIPO__: http://127.0.0.1:8765 (solo en tu PC).
Muestra proyectos y avisos, permite arrancar o parar equipos, reintentar tareas y dar de alta proyectos."""
from __future__ import annotations

import base64
import html
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import diagnosticos as D
import equipo as E
from iateam import historial, motor_local, panel_ajustes, panel_motores

T, C = E.T, E.C
TOKEN = secrets.token_urlsafe(24)
_cache: dict = {}
_cache_lock = threading.Lock()
TRABAJOS: dict[str, dict] = {}
# #161: el panel se relanza solo cuando cambia el código del laboratorio. INSTANCIA cambia en cada arranque: el
# navegador la ve distinta en /api/estado y recarga la página (que trae el TOKEN nuevo).
INSTANCIA = secrets.token_hex(6)
PANEL_ARRANQUE = D.sha_codigo(E.LAB)
_relanzar = {"pedido": False, "humo_malo": ""}
# Mismo valor por defecto que el coordinador (su constante compartida, si la define).
NOMBRE_EQUIPO_DEFECTO = getattr(C, "NOMBRE_EQUIPO_DEFECTO", None) or "IA-Team"


def nombre_equipo(cfg: dict | None = None) -> str:
    """Nombre del equipo: «nombre_equipo» de equipo.json (o del cfg dado); «IA-Team» si falta o está vacío.
    Usa la función nombre_equipo del coordinador si existe, para que panel y coordinador digan lo mismo."""
    if cfg is None:
        try:
            cfg = E.equipo_cfg()
        except Exception:  # noqa: BLE001 — sin config legible, el nombre por defecto
            cfg = {}
    fn = getattr(C, "nombre_equipo", None)
    if callable(fn):
        try:
            v = fn(cfg)
            if isinstance(v, str) and v.strip():
                return v.strip()
        except Exception:  # noqa: BLE001 — firma distinta o cfg raro: se resuelve aquí
            pass
    v = cfg.get("nombre_equipo") if isinstance(cfg, dict) else None
    return v.strip() if isinstance(v, str) and v.strip() else NOMBRE_EQUIPO_DEFECTO


# El docstring del módulo dice el nombre configurado (nombre_equipo de equipo.json), no uno fijo.
__doc__ = (__doc__ or "").replace("__NOMBRE_EQUIPO__", nombre_equipo())


def cacheado(clave: str, ttl: int, fn, forzar=False):
    with _cache_lock:
        v = _cache.get(clave)
        if v and not forzar and time.time() - v[0] < ttl:
            return v[1]
    try:
        valor = fn()
    except Exception as e:  # noqa: BLE001 — el panel nunca se cae por una consulta
        valor = {"error": str(e)[:300]}
    with _cache_lock:
        _cache[clave] = (time.time(), valor)
    return valor


def gh_json(*args):
    out = E.gh(*args, comprobar=False)
    return json.loads(out) if out.strip().startswith(("{", "[")) else None


# --------------------------------------------------------------------------- datos por repo

def relato_pausa(estado: Path, repo: str, numero: int, forzar: bool) -> str:
    """Recupera «Qué ha pasado» si el corte corresponde al aviso de esta tarea."""
    corte = D.leer_pausa(estado, numero).get("corte")
    if not repo or not isinstance(corte, int) or corte <= 0:
        return ""
    ruta = f"repos/{repo}/issues/comments/{corte}"
    comentario = cacheado(ruta, 300, lambda: gh_json("api", ruta), forzar)
    if not isinstance(comentario, dict) or not str(comentario.get("issue_url")).endswith(f"/issues/{numero}"):
        return ""
    lineas = str(comentario.get("body") or "").splitlines()
    if (len(lineas) >= 5 and lineas[0].startswith("### Qué ha pasado")
            and lineas[4] == "### ¿Se ha perdido algo?"
            and "<summary>Tarea en pausa — detalles técnicos</summary>" in lineas):
        return C.publicable(lineas[2].strip())
    return ""


def resumen_readme(repo: str) -> dict:
    datos = gh_json("api", f"repos/{repo}/readme")
    if not datos or "content" not in datos:
        return {"resumen": "", "estado": "", "url": f"https://github.com/{repo}"}
    texto = base64.b64decode(datos["content"]).decode("utf-8", errors="replace")
    estado = ""
    m = re.search(r"^>?\s*\**Estado[^:]*:?\**\s*:?\s*(.+)$", texto, re.M | re.I)
    if m:
        estado = re.sub(r"[*_`]", "", m.group(1)).strip()[:200]
    parrafos, actual = [], []
    for linea in texto.splitlines():
        l = linea.strip()
        if not l or l.startswith(("#", "![", "[!", "```", "|", "<", ">", "-", "*")) or re.match(r"^\d+\.", l):
            if actual:
                parrafos.append(" ".join(actual))
                actual = []
            continue
        actual.append(l)
    if actual:
        parrafos.append(" ".join(actual))
    resumen = next((p for p in parrafos if len(p) > 40), parrafos[0] if parrafos else "")
    resumen = re.sub(r"\*\*|__|`", "", resumen)
    return {"resumen": resumen[:400], "estado": estado, "url": datos.get("html_url") or f"https://github.com/{repo}"}


def datos_repo(repo: str) -> dict:
    info = cacheado(f"info:{repo}", 3600, lambda: gh_json("api", f"repos/{repo}") or {})
    rama = info.get("default_branch", "main") if isinstance(info, dict) else "main"

    def alertas():
        r = E.C.ejecutar(E.gh_bin() + ["api", f"repos/{repo}/dependabot/alerts?state=open&per_page=100"], timeout=60)
        if r.returncode != 0:
            return {"desactivado": "disabled" in (r.stderr or "").lower(), "error": (r.stderr or "")[:120]}
        sev: dict[str, int] = {}
        for a in json.loads(r.stdout or "[]"):
            s = (a.get("security_advisory") or {}).get("severity", "?")
            sev[s] = sev.get(s, 0) + 1
        return {"por_severidad": sev, "total": sum(sev.values())}

    def ci():
        runs = (gh_json("api", f"repos/{repo}/actions/runs?branch={rama}&per_page=15") or {}).get("workflow_runs", [])
        for r in runs:
            if Path(r.get("path", "")).name in E.NUESTROS_WORKFLOWS or r.get("status") != "completed":
                continue
            return {"conclusion": r.get("conclusion"), "nombre": r.get("name"), "url": r.get("html_url"),
                    "fecha": r.get("updated_at")}
        return {"conclusion": None}

    def secreto():
        nombres = E.gh("api", f"repos/{repo}/actions/secrets", "--jq", ".secrets[].name", comprobar=False).split()
        return "TABLERO_TOKEN" in nombres

    return {"repo": repo, "url": f"https://github.com/{repo}", "rama": rama,
            "readme": cacheado(f"readme:{repo}", 3600, lambda: resumen_readme(repo)),
            "alertas": cacheado(f"alertas:{repo}", 300, alertas),
            "ci": cacheado(f"ci:{repo}", 120, ci),
            "secreto": cacheado(f"secreto:{repo}", 600, secreto)}


# --------------------------------------------------------------------------- datos por proyecto

def prs_registro(nombre: str) -> dict[int, str]:
    db = E.PROYECTOS / nombre / "estado" / "registro.db"
    if not db.exists():
        return {}
    con = sqlite3.connect(str(db))
    try:
        return {n: u for n, u in con.execute("SELECT issue, pr_url FROM tareas WHERE pr_url IS NOT NULL")}
    finally:
        con.close()


def reanudaciones(nombre: str) -> dict[tuple[str, int], float]:
    """#58: tareas sin cuota con reanudación automática programada por el coordinador → {(repo, issue): epoch}."""
    db = E.PROYECTOS / nombre / "estado" / "registro.db"
    if not db.exists():
        return {}
    con = sqlite3.connect(str(db))
    salida: dict[tuple[str, int], float] = {}
    try:
        for repo, issue, tiempos in con.execute("SELECT repo, issue, tiempos FROM tareas WHERE estado='bloqueada'"):
            try:
                v = json.loads(tiempos or "{}").get("reanudar_en")
            except (ValueError, AttributeError):
                continue
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                salida[((repo or "").lower(), int(issue))] = float(v)
    except sqlite3.Error:
        return {}
    finally:
        con.close()
    return salida


UMBRAL_ATASCO_S = 300  # sin actividad del agente (o de la CI) durante más de esto → «posible atasco»
LINEAS_PROGRESO = 60


def leer_progreso(nombre: str) -> dict[str, dict]:
    """Entradas de estado/progreso.json escritas por un coordinador vivo (las de un proceso caído no cuentan)."""
    p = E.PROYECTOS / nombre / "estado" / "progreso.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(d, dict) or not C.pid_vivo(int(d.get("pid") or 0)):
        return {}
    return {k: v for k, v in (d.get("tareas") or {}).items() if isinstance(v, dict)}


def tiempos_pasos(nombre: str) -> dict[str, list[tuple[int, float]]]:
    """Duración (s) de cada paso en las tareas registradas, de `tiempos` en registro.db."""
    db = E.PROYECTOS / nombre / "estado" / "registro.db"
    if not db.exists():
        return {}
    con = sqlite3.connect(str(db))
    salida: dict[str, list[tuple[int, float]]] = {}
    try:
        for issue, tiempos in con.execute("SELECT issue, tiempos FROM tareas"):
            try:
                t = json.loads(tiempos or "{}")
            except ValueError:
                continue
            for paso, v in t.items():
                if paso == "reanudar_en":  # #58: hora (epoch) de la reanudación tras la cuota, no una duración
                    continue
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    salida.setdefault(paso, []).append((issue, float(v)))
    except sqlite3.Error:
        return {}
    finally:
        con.close()
    return salida


def archivos_cambiados(worktree: str | None) -> int | None:
    if not worktree or not Path(worktree).is_dir():
        return None
    try:
        # --no-optional-locks: solo mirar, sin coger index.lock (si no, choca con el git add del coordinador).
        out = E.git("--no-optional-locks", "status", "--porcelain", cwd=Path(worktree), comprobar=False)
    except Exception:  # noqa: BLE001
        return None
    return len([l for l in out.splitlines() if l.strip()])


def progreso_tareas(nombre: str, cfg: dict) -> dict[int, dict]:
    """Progreso en directo de cada tarea en curso: paso, minutos, límite, última actividad y archivos cambiados."""
    tareas = leer_progreso(nombre)
    if not tareas:
        return {}
    umbral = float(cfg.get("umbral_atasco_s") or UMBRAL_ATASCO_S)
    ahora = time.time()
    tiempos = tiempos_pasos(nombre)
    salida = {}
    for e in tareas.values():
        try:
            n = int(e["issue"])
        except (KeyError, TypeError, ValueError):
            continue
        paso = e.get("paso") or "?"
        inactivo = max(0.0, ahora - float(e.get("ultima_actividad_ts") or ahora))
        limite = e.get("limite_s")
        previos = [s for i, s in tiempos.get(paso, []) if i != n]
        salida[n] = {
            "numero": n, "agente": e.get("agente"), "paso": paso,
            "minutos": int((ahora - float(e.get("inicio_paso_ts") or ahora)) // 60),
            "minutos_tarea": int((ahora - float(e.get("inicio_tarea_ts") or ahora)) // 60),
            "limite_s": limite, "limite_min": round(limite / 60) if limite else None,
            "inicio_tarea": e.get("inicio_tarea"), "inicio_paso": e.get("inicio_paso"),
            "ultima_actividad": e.get("ultima_actividad"), "inactivo_s": int(inactivo),
            "ultima_linea": C.redactar(str(e.get("ultima_linea") or ""))[:300],
            "pensando_s": e["pensando_s"] if isinstance(e.get("pensando_s"), int) else None,
            "archivos_cambiados": archivos_cambiados(e.get("worktree")),
            "estimado_min": round(sum(previos) / len(previos) / 60, 1) if previos else None,
            "atasco": inactivo > umbral, "umbral_atasco_s": int(umbral), **motor_de(e)}
    return salida


# --------------------------------------------------------------------------- vista «Motores»
# Qué modelo trabaja ahora, en qué papel y en qué tarea, a partir de estado/progreso.json (el coordinador anota
# `motor`, `papel` y `esperando_turno` en Procesador.turno) y, donde se puede medir, con porcentajes reales: VRAM y
# % en GPU del modelo cargado en Ollama (api/ps) y % de uso de la GPU (nvidia-smi). Claude y Codex no dan cuota.

# EQUIPO_IA_NVIDIA_SMI permite apuntar a otro ejecutable (el ensayo arranca un panel sin nvidia-smi o con uno simulado).
NVIDIA_SMI = os.environ.get("EQUIPO_IA_NVIDIA_SMI") or "nvidia-smi"
SIN_CUOTA = "el CLI no da el porcentaje de cuota"


def ollama_local(url: str) -> bool:
    """¿Ollama corre en la máquina del panel? Solo entonces nvidia-smi (que mide la GPU del panel) habla de su GPU."""
    import ipaddress
    import socket
    from urllib.parse import urlsplit
    try:
        host = (urlsplit(url if "://" in url else f"http://{url}").hostname or "").strip().lower()
    except ValueError:
        return False
    if not host or host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        if host == socket.gethostname().strip().lower():
            return True
    except OSError:
        pass
    try:
        ips = [ipaddress.ip_address(host)]
    except ValueError:
        # Un nombre: sus direcciones (cacheado, para no resolver en cada refresco de la vista).
        ips = cacheado(f"ollama-ips:{host}", 60, lambda: _direcciones(host))
    # Todas loopback, 0.0.0.0 o de una interfaz propia: si una es remota, la VRAM puede venir de otra GPU.
    return bool(ips) and all(ip.is_loopback or ip.is_unspecified or _ip_propia(ip) for ip in ips)


def _direcciones(host: str) -> list:
    import ipaddress
    import socket
    try:
        return list({ipaddress.ip_address(i[4][0].split("%")[0]) for i in socket.getaddrinfo(host, None)})
    except (OSError, ValueError, UnicodeError):
        return []


def _ip_propia(ip) -> bool:
    """¿Es una dirección de alguna interfaz de esta máquina? Solo entonces el sistema deja enlazar un socket a ella."""
    import socket
    familia = socket.AF_INET6 if ip.version == 6 else socket.AF_INET
    try:
        with socket.socket(familia, socket.SOCK_DGRAM) as s:
            s.bind((str(ip), 0))
        return True
    except OSError:
        return False


def motor_de(e: dict) -> dict:
    """Motor, papel y espera de turno de una entrada de progreso.json. Entradas de un coordinador anterior (sin
    `motor`): en el paso agente trabaja el autor; en los demás, nadie (el coordinador o la CI)."""
    if "motor" in e:
        motor = e.get("motor") if isinstance(e.get("motor"), str) and e.get("motor") else None
        papel = e.get("papel") if e.get("papel") in ("autor", "revisor") else "autor"
        return {"motor": motor, "papel": papel if motor else None, "esperando_turno": bool(motor and e.get("esperando_turno"))}
    if e.get("paso") == "agente" and isinstance(e.get("agente"), str):
        return {"motor": e["agente"], "papel": "autor", "esperando_turno": False}
    return {"motor": None, "papel": None, "esperando_turno": False}


def nombre_modelo_ollama(modelo) -> str | None:
    if not isinstance(modelo, str) or not modelo.strip():
        return None
    m = modelo.strip()
    return m.split("/", 1)[1] if m.startswith("ollama/") else m


def ollama_ps(url: str) -> dict:
    """Modelos cargados en Ollama (api/ps): {"modelos": [...]} o {"error": motivo}. Nunca lanza."""
    import urllib.request
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/api/ps", timeout=2) as r:
            d = json.loads(r.read().decode("utf-8") or "{}")
    except Exception as e:  # noqa: BLE001 — Ollama parado o inaccesible: se informa, sin error del panel
        return {"error": f"Ollama no responde en {url}: {str(e)[:120]}"}
    ms = d.get("models") if isinstance(d, dict) else None
    return {"modelos": [m for m in ms if isinstance(m, dict)] if isinstance(ms, list) else []}


def uso_gpu() -> dict:
    """% de uso de la GPU según nvidia-smi (la más ocupada). Sin nvidia-smi o si falla: uso_pct None y el motivo."""
    import shutil
    if not shutil.which(NVIDIA_SMI):
        return {"uso_pct": None, "motivo": "sin nvidia-smi: no se puede medir el uso de la GPU"}
    try:
        r = subprocess.run([NVIDIA_SMI, "--query-gpu=utilization.gpu,memory.used,memory.total",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError) as e:
        return {"uso_pct": None, "motivo": f"nvidia-smi falló: {str(e)[:120]}"}
    filas = []
    for linea in (r.stdout or "").splitlines():
        partes = [x.strip() for x in linea.split(",")]
        try:
            filas.append((int(float(partes[0])), int(float(partes[1])), int(float(partes[2]))))
        except (IndexError, ValueError):
            continue
    if r.returncode != 0 or not filas:
        return {"uso_pct": None, "motivo": f"nvidia-smi no dio datos: {(r.stderr or r.stdout or '').strip()[:120]}"}
    uso, usada, total = max(filas)
    return {"uso_pct": uso, "vram_usada_mb": usada, "vram_total_mb": total, "motivo": None}


def metricas_agente(ag: dict, ollama_url: str, gpu: dict) -> dict:
    prov = ag.get("proveedor")
    if prov != "ollama":
        return {"tipo": "cuota", "cuota_pct": None, "motivo": SIN_CUOTA}
    modelo = nombre_modelo_ollama(ag.get("modelo"))
    salida = {"tipo": "ollama", "modelo": modelo, "cargado": False, "vram_mb": None, "gpu_pct": None,
              "uso_gpu_pct": gpu.get("uso_pct"), "uso_gpu_motivo": gpu.get("motivo"), "error": None}
    if not ollama_local(ollama_url):
        # nvidia-smi mide la GPU del panel, no la del servidor de Ollama: mezclarla con la VRAM remota engañaría.
        salida["uso_gpu_pct"] = None
        salida["uso_gpu_motivo"] = "Ollama en otra máquina: nvidia-smi solo mide la GPU del panel"
    ps = cacheado(f"ollama-ps:{ollama_url}", 5, lambda: ollama_ps(ollama_url))
    if ps.get("error"):
        salida["error"] = ps["error"]
        return salida
    for m in ps.get("modelos") or []:
        nombres = {str(m.get("name") or ""), str(m.get("model") or "")}
        if modelo and (modelo in nombres or f"{modelo}:latest" in nombres):
            total, vram = m.get("size"), m.get("size_vram")
            salida["cargado"] = True
            if isinstance(vram, (int, float)) and not isinstance(vram, bool):
                salida["vram_mb"] = int(vram // (1024 * 1024))
                if isinstance(total, (int, float)) and not isinstance(total, bool) and total > 0:
                    salida["gpu_pct"] = max(0, min(100, round(vram * 100 / total)))
            break
    return salida


def _epoch(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def motores_sin_cuota(nombre: str, cfg: dict | None = None) -> list[dict]:
    """#178: motores del proyecto sin cuota según estado/cuotas.json (lo escribe el coordinador, #175/#176): servicio,
    papel, desde y hasta cuándo, o «hora desconocida, reintento a las HH:MM». Sin el archivo o ilegible, no sale nada.
    Llegar la hora no basta para quitar el aviso: el motor sigue saliendo mientras esté en cuotas.json (el coordinador
    solo lo borra cuando un trabajo confirma que vuelve a tener cuota); pasada la hora, `reintento_pendiente` es
    verdadero y el texto dice que el reintento está pendiente. Nunca lanza."""
    try:
        cuotas = D.leer_cuotas(E.PROYECTOS / nombre / "estado")
    except Exception:  # noqa: BLE001 — el panel nunca se cae por las cuotas
        return []
    reloj = getattr(C, "reloj", None)
    try:
        ahora = float(reloj()) if callable(reloj) else time.time()
    except Exception:  # noqa: BLE001
        ahora = time.time()
    salida = []
    for motor, e in sorted(cuotas.items()):
        if not isinstance(e, dict):
            continue
        renueva, desde = _epoch(e.get("renueva")), _epoch(e.get("desde"))
        servicio = e.get("servicio") if isinstance(e.get("servicio"), str) and e.get("servicio").strip() else None
        if not servicio:
            try:
                servicio = D.servicio_de(motor, cfg or {})
            except Exception:  # noqa: BLE001
                servicio = motor
        papel = e.get("papel") if e.get("papel") in ("autor", "revisor") else None
        conocida = e.get("hora_conocida") is not False
        hasta = D.hora_local(renueva) if renueva is not None else None
        pendiente = renueva is not None and ahora >= renueva
        if hasta is None:
            texto = f"{servicio} sin cuota · hora desconocida"
        elif pendiente:
            # La hora ya llegó pero el coordinador aún no ha comprobado que haya cuota: el aviso sigue.
            texto = f"{servicio} sin cuota · reintento pendiente (previsto a las {hasta})"
        elif conocida:
            texto = f"{servicio} sin cuota hasta {hasta}"
        else:
            texto = f"{servicio} sin cuota · hora desconocida, reintento a las {hasta}"
        intentos = e.get("intentos") if isinstance(e.get("intentos"), int) and not isinstance(e.get("intentos"), bool) else None
        salida.append({"proyecto": nombre, "motor": motor, "servicio": servicio, "papel": papel,
                       "desde": desde, "desde_hora": D.hora_local(desde) if desde is not None else None,
                       "renueva": renueva, "renueva_hora": hasta, "hora_conocida": conocida,
                       "reintento_pendiente": pendiente, "intentos": intentos, "texto": texto})
    return salida


def estado_motores(solo: str | None = None) -> dict:
    """GET /api/motores: el esquema del equipo (coordinador → autores → revisores → CI) con lo que hace cada uno ahora.
    `agentes`: todos los activos de los proyectos, con estado (trabajando / esperando / inactivo), sus tareas (papel,
    paso, minutos) y métricas; `flechas`: las aristas del diagrama, `activa` si ahora mismo pasa algo por ella."""
    nombres = [p for p in E.proyectos() if solo is None or p == solo]
    # Un nodo por agente y modelo: el mismo alias con el mismo modelo en varios proyectos es un solo nodo, pero si
    # «local» usa modelos distintos en dos proyectos, cada uno tiene su nodo (y sus métricas), para no atribuir el
    # trabajo de un proyecto al modelo de otro.
    vistos: dict[tuple, dict] = {}            # (proyecto, alias) → {"firma", "cfg", "url"}
    revisa_cfg: list[tuple] = []              # (proyecto, autor, revisor) según revision.revisores
    tareas: list[dict] = []
    coordinadores, errores = [], []
    ahora = time.time()
    gpu = cacheado("nvidia-smi", 5, uso_gpu)
    cfgs: dict[str, dict] = {}
    for nombre in nombres:
        try:
            cfg = E.cfg_proyecto(nombre)
        except (OSError, ValueError) as e:
            errores.append(f"{nombre}: config.json ilegible ({str(e)[:120]})")
            continue
        ags = cfg.get("agentes") if isinstance(cfg.get("agentes"), dict) else {}
        activos = C.agentes_activos(ags)
        url = cfg.get("ollama_url") or "http://127.0.0.1:11434"
        cfgs[nombre] = {"agentes": ags, "url": url, "sin_cuota": motores_sin_cuota(nombre, cfg)}
        cfg_rev = {"agentes": {n: a for n, a in ags.items() if isinstance(a, dict)},
                   "revision": C.fusionar(C.REVISION_DEFECTO, cfg.get("revision") or {})}
        for n in activos:
            vistos[(nombre, n)] = {"cfg": ags[n], "url": url}
            try:
                r = C.revisor_de(cfg_rev, n)
            except Exception:  # noqa: BLE001 — revision mal escrita: sin flecha de revisión
                r = None
            if r in activos:
                revisa_cfg.append((nombre, n, r))
        if E.coordinador_activo(nombre):
            coordinadores.append(nombre)
        for e in leer_progreso(nombre).values():
            try:
                numero = int(e["issue"])
            except (KeyError, TypeError, ValueError):
                continue
            m = motor_de(e)
            t = {"proyecto": nombre, "numero": numero, "autor": e.get("agente"), "paso": e.get("paso") or "?",
                 "minutos": int((ahora - float(e.get("inicio_paso_ts") or ahora)) // 60),
                 "ultima_linea": C.redactar(str(e.get("ultima_linea") or ""))[:200], **m}
            tareas.append(t)
    tareas.sort(key=lambda t: (t["proyecto"], t["numero"]))
    # Un agente con una tarea en curso sin estar activo en la configuración (p. ej. desactivado a mitad de tarea)
    # también sale: el motor que trabaja y el autor de la tarea. Sin el nodo del autor, la revisión que otro agente
    # hace de su tarea se quedaría sin flecha y el revisor podría faltar en la columna Revisores.
    for t in tareas:
        if t["proyecto"] not in cfgs:
            continue
        for alias in (t["motor"], t["autor"]):
            if isinstance(alias, str) and alias and (t["proyecto"], alias) not in vistos:
                a = cfgs[t["proyecto"]]["agentes"].get(alias)
                vistos[(t["proyecto"], alias)] = {"cfg": a if isinstance(a, dict) else {}, "url": cfgs[t["proyecto"]]["url"]}

    def firma(v: dict) -> tuple:
        a = v["cfg"]
        return tuple(None if x is None else str(x) for x in
                     (a.get("proveedor"), a.get("modelo"), v["url"] if a.get("proveedor") == "ollama" else None))

    firmas: dict[str, list[tuple]] = {}
    for (proy, n), v in vistos.items():
        if firma(v) not in firmas.setdefault(n, []):
            firmas[n].append(firma(v))
    agentes: dict[str, dict] = {}
    nodo_de: dict[tuple, str] = {}           # (proyecto, alias) → id del nodo
    clave_de: dict[tuple, str] = {}          # (alias, firma) → id del nodo
    for (proy, n), v in vistos.items():
        f = firma(v)
        clave = clave_de.get((n, f))
        if clave is None:
            # El ID nunca reutiliza uno ya ocupado: si el preferido (alias@modelo) está tomado —mismo modelo con
            # otra URL de Ollama, o un modelo que se llama como un proyecto— se prueba alias@proyecto y, si
            # también lo está, se numera. Así ningún nodo sobrescribe a otro ni hereda sus tareas o métricas.
            base = n if len(firmas[n]) == 1 else f"{n}@{f[1] or f[0] or '?'}"
            candidatos = [base, f"{n}@{proy}"]
            clave = next((c for c in candidatos if c not in agentes), None)
            k = 2
            while clave is None:
                if f"{n}@{proy}#{k}" not in agentes:
                    clave = f"{n}@{proy}#{k}"
                k += 1
            clave_de[(n, f)] = clave
            a = v["cfg"]
            agentes[clave] = {"id": clave, "nombre": n, "proveedor": a.get("proveedor"), "modelo": a.get("modelo"),
                              "proyectos": [], "tareas": [], "sin_cuota": [],
                              "metricas": metricas_agente(a, v["url"], gpu)}
        agentes[clave]["proyectos"].append(proy)
        nodo_de[(proy, n)] = clave
        # #178: el motor sin cuota en este proyecto lleva el aviso en su nodo (en cuanto vuelve a tenerla, desaparece)
        agentes[clave]["sin_cuota"] += [s for s in cfgs.get(proy, {}).get("sin_cuota", []) if s["motor"] == n]
    revisa: dict[str, set[str]] = {}
    for proy, n, r in revisa_cfg:
        revisa.setdefault(nodo_de[(proy, n)], set()).add(nodo_de[(proy, r)])
    for t in tareas:
        t["nodo"] = nodo_de.get((t["proyecto"], t["motor"])) if t["motor"] else None
        t["autor_nodo"] = nodo_de.get((t["proyecto"], t["autor"])) if isinstance(t["autor"], str) else None
        if t["nodo"]:
            agentes[t["nodo"]]["tareas"].append(t)
        # Revisión en curso por un sustituto (Codex sin cuota → otro agente): su flecha y su nodo de revisor.
        if t["papel"] == "revisor" and t["nodo"] and t["autor_nodo"]:
            revisa.setdefault(t["autor_nodo"], set()).add(t["nodo"])
    for a in agentes.values():
        papeles: dict[str, str] = {}
        for t in a["tareas"]:
            actual = "esperando" if t["esperando_turno"] else "trabajando"
            if papeles.get(t["papel"]) != "trabajando":
                papeles[t["papel"]] = actual
        a["por_papel"] = papeles
        a["estado"] = ("trabajando" if "trabajando" in papeles.values()
                       else "esperando" if papeles else "inactivo")
        a["carga"] = len(a["tareas"])
    en_ci = [t for t in tareas if t["motor"] is None and t["paso"] == "ci"]
    en_coord = [t for t in tareas if t["motor"] is None and t["paso"] != "ci"]
    flechas = []
    def nombre_nodo(i: str) -> str:
        return agentes[i]["nombre"] if i in agentes else i

    def flecha(de: str, a: str, tipo: str, activa: bool, ts: list[dict]) -> dict:
        return {"de": de, "a": a, "de_nombre": "coordinador" if de == "coordinador" else nombre_nodo(de),
                "a_nombre": "CI" if a == "ci" else nombre_nodo(a), "tipo": tipo, "activa": activa,
                "tareas": [f"{t['proyecto']}#{t['numero']}" for t in ts]}

    for autor in agentes:   # `de` y `a` son ids de nodo (el alias, salvo que tenga varios modelos)
        trabajo = [t for t in tareas if t["nodo"] == autor and t["papel"] == "autor"]
        flechas.append(flecha("coordinador", autor, "reparte", any(not t["esperando_turno"] for t in trabajo), trabajo))
        for r in sorted(revisa.get(autor, ())):
            rv = [t for t in tareas if t["nodo"] == r and t["papel"] == "revisor" and t["autor_nodo"] == autor]
            flechas.append(flecha(autor, r, "revisa", any(not t["esperando_turno"] for t in rv), rv))
        ci = [t for t in en_ci if t["autor_nodo"] == autor]
        flechas.append(flecha(autor, "ci", "ci", bool(ci), ci))
    revisores = sorted({r for rs in revisa.values() for r in rs}, key=list(agentes).index)
    # El coordinador solo «trabaja» si tiene pasos propios en curso; arrancado con la cola vacía está inactivo
    # (el subtítulo del nodo dice si está en marcha).
    return {"generado": C.ahora(), "proyectos": nombres, "agentes": list(agentes.values()),
            "compartidos": panel_motores.resumen(E.LAB / "estado", agentes, tareas, solo),
            "autores": list(agentes), "revisores": revisores, "tareas": tareas, "flechas": flechas,
            "coordinador": {"estado": "trabajando" if en_coord else "inactivo", "en_marcha": bool(coordinadores),
                            "proyectos": coordinadores, "tareas": en_coord},
            "ci": {"estado": "trabajando" if en_ci else "inactivo", "tareas": en_ci},
            "sin_cuota": [s for c in cfgs.values() for s in c["sin_cuota"]],
            "gpu": gpu, "errores": errores, "salud": motor_local.salud(E.LAB, [c["url"] for c in cfgs.values()])}


def log_progreso(nombre: str, numero: int) -> dict:
    """Últimas líneas de estado/agentes/issue-N.log (vuelven a filtrarse por si acaso) y el progreso actual."""
    p = E.PROYECTOS / nombre / "estado" / "agentes" / f"issue-{numero}.log"
    if p.exists():
        lineas = p.read_text(encoding="utf-8", errors="replace").splitlines()[-LINEAS_PROGRESO:]
        texto = C.redactar("\n".join(lineas))
    else:
        texto = "(sin salida del agente todavía)"
    prog = progreso_tareas(nombre, E.cfg_proyecto(nombre)).get(numero)
    viva = prog["ultima_linea"] if prog and prog.get("pensando_s") else None
    if viva:  # «pensando… N s» aún no está en issue-N.log (solo se escribe al terminar): va al final, en vivo
        hora = str(prog.get("ultima_actividad") or "")[11:19]
        texto = (texto + "\n" if p.exists() else "") + (f"[{hora}] " if hora else "") + viva
    return {"numero": numero, "log": texto, "progreso": prog, "en_curso": prog is not None, "linea_viva": viva}


# --------------------------------------------------------------------------- «Cocina abierta» (#64)
# estado/agentes/issue-N.eventos.jsonl (lo escribe el coordinador, una línea por acción del agente) servido por SSE:
# al conectar, los últimos COCINA_INICIAL eventos (o TODOS los posteriores a Last-Event-ID) y `event: listo`; después, cada
# evento nuevo según se escribe, `event: estado` cuando la tarea entra o sale de curso y un latido cada 15 s.

COCINA_INICIAL = 200
COCINA_SONDEO_S = 0.4
COCINA_MAX_S = 3600       # una conexión dura como mucho esto; el navegador reconecta solo (Last-Event-ID)


def eventos_cocina_path(nombre: str, numero: int) -> Path:
    return E.PROYECTOS / nombre / "estado" / "agentes" / f"issue-{numero}.eventos.jsonl"


def _evento_cocina(linea: bytes) -> dict | None:
    try:
        ev = json.loads(linea.decode("utf-8", errors="replace"))
    except ValueError:
        return None
    if not isinstance(ev, dict) or not isinstance(ev.get("n"), int):
        return None
    return C._redactar_todo(ev)  # se vuelve a filtrar, por si acaso


def leer_eventos_cocina(nombre: str, numero: int, desde: int = 0,
                        ultimos: int | None = COCINA_INICIAL) -> tuple[list[dict], int]:
    """Eventos con n > desde (como mucho los `ultimos`; todos si es None) y la posición (bytes) hasta la que se ha
    leído."""
    p = eventos_cocina_path(nombre, numero)
    try:
        datos = p.read_bytes()
    except OSError:
        return [], 0
    fin = datos.rfind(b"\n") + 1  # una línea a medio escribir se queda para la siguiente lectura
    evs = [e for e in (_evento_cocina(l) for l in datos[:fin].splitlines() if l.strip()) if e and e["n"] > desde]
    return (evs if ultimos is None else evs[-ultimos:]), fin


def cocina_en_curso(nombre: str, numero: int) -> bool:
    return str(numero) in leer_progreso(nombre)


def _sse(evento: str | None, datos, ident: int | None = None) -> bytes:
    cab = (f"id: {ident}\n" if ident is not None else "") + (f"event: {evento}\n" if evento else "")
    return (cab + "data: " + json.dumps(datos, ensure_ascii=False) + "\n\n").encode("utf-8")


def servir_cocina(h: "Manejador", nombre: str, numero: int) -> None:
    try:
        desde = int(h.headers.get("Last-Event-ID") or 0)
    except ValueError:
        desde = 0
    h.send_response(200)
    h.send_header("Content-Type", "text/event-stream; charset=utf-8")
    h.send_header("Cache-Control", "no-cache")
    h.send_header("X-Accel-Buffering", "no")
    h.end_headers()
    p = eventos_cocina_path(nombre, numero)
    try:
        # Al reconectar (Last-Event-ID) se envían TODOS los pendientes, sin el límite inicial: la posición avanza hasta
        # el final del archivo y lo que se recortara aquí ya no llegaría después.
        evs, pos = leer_eventos_cocina(nombre, numero, desde, None if desde > 0 else COCINA_INICIAL)
        h.wfile.write(b"retry: 3000\n\n")
        for e in evs:
            h.wfile.write(_sse(None, e, e["n"]))
        ultimo = evs[-1]["n"] if evs else desde
        en_curso = cocina_en_curso(nombre, numero)
        h.wfile.write(_sse("listo", {"issue": numero, "en_curso": en_curso, "eventos": len(evs)}))
        h.wfile.flush()
        inicio = latido = comprobado = time.time()
        while time.time() - inicio < COCINA_MAX_S:
            time.sleep(COCINA_SONDEO_S)
            try:
                tam = p.stat().st_size
            except OSError:
                tam = 0
            if tam < pos:  # el coordinador recortó el archivo: se relee y se sigue por el número de evento
                pos = 0
            if tam > pos:
                with open(p, "rb") as fh:
                    fh.seek(pos)
                    trozo = fh.read(tam - pos)
                fin = trozo.rfind(b"\n") + 1
                pos += fin
                for l in trozo[:fin].splitlines():
                    e = _evento_cocina(l) if l.strip() else None
                    if e and e["n"] > ultimo:
                        ultimo = e["n"]
                        h.wfile.write(_sse(None, e, e["n"]))
            ahora = time.time()
            if ahora - comprobado >= 2:
                comprobado = ahora
                ahora_curso = cocina_en_curso(nombre, numero)
                if ahora_curso != en_curso:
                    en_curso = ahora_curso
                    h.wfile.write(_sse("estado", {"issue": numero, "en_curso": en_curso}))
            if ahora - latido >= 15:
                latido = ahora
                h.wfile.write(b": latido\n\n")
            h.wfile.flush()
    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
        pass  # el navegador cerró la vista


def siguiente_json(rec: dict) -> dict:
    """Recomendación de T.recomendar → JSON para el banner «¿Qué hago ahora?» (sin las claves tupla)."""
    if not rec:
        return {"resumen": "", "acciones": [], "esperas": [], "en_cola": [], "error": None}
    return {"resumen": rec.get("resumen", ""), "acciones": rec.get("acciones", []), "esperas": rec.get("esperas", []),
            "en_cola": rec.get("en_cola", []),
            "error": rec.get("error") or rec.get("error_prs"), "escritas": rec.get("escritas")}


VIVAS = (T.TODO, T.DOING, T.REVIEW)                 # una dependencia en otro sitio deja la tarea esperando siempre


def estado_proyecto(nombre: str, forzar=False) -> dict:
    cfg = E.cfg_proyecto(nombre)
    repos = cfg.get("repos") or [cfg.get("repo")]
    tb = cfg.get("tablero") or {}
    salida = {"nombre": nombre, "descripcion": cfg.get("descripcion", ""), "color": E.color_proyecto(nombre),
              "repos": [], "tablero": tb.get("url"),
              "activo": E.coordinador_activo(nombre), "columnas": {e: 0 for e in T.ESTADOS}, "atencion": [],
              "tarjetas": {}, "error": None, "pruebas": pruebas_proyecto(cfg), "progreso": [],
              "siguiente": siguiente_json({}), "escalado": escalado_proyecto(cfg),
              "agentes": agentes_proyecto(cfg), "agentes_tablero": C.agentes_activos(cfg.get("agentes")),
              "sin_cuota": motores_sin_cuota(nombre, cfg), "autonomo": panel_ajustes.estado(E.PROYECTOS / nombre, cfg)}
    try:
        prog = progreso_tareas(nombre, cfg)
    except Exception:  # noqa: BLE001
        prog = {}
    try:
        coord = C.SV.estado_coordinador(E.PROYECTOS / nombre / "estado", salida["activo"], prog,
                                        lambda t, m: D.notificar(t, m, cfg))
    except Exception:  # noqa: BLE001
        coord = {"estado": "activo" if salida["activo"] else "parado", "motivo": C.SV.SIN_MOTIVO}
    coord["caida"] = coord["motivo"] not in ("", C.SV.NORMAL, C.SV.SIN_MOTIVO)
    salida["coordinador"] = coord
    repo_cola = (cfg.get("repo") or "").lower()
    vistos: set[int] = set()
    def items():
        """Con el equipo parado, actualiza Agente y Siguiente a partir de la misma lectura."""
        t = T.Tablero(tb["owner"], tb["numero"], tb.get("owner_tipo", "user"), E.gh_bin())
        parado = not E.coordinador_activo(nombre)
        its = None
        if parado and cfg.get("fuente_cola") == "tablero":
            dir_estado = E.PROYECTOS / nombre / "estado"
            try:  # un cambio de agente hecho en el tablero (móvil) se aplica aunque el equipo no esté en marcha
                with C.cerrojo_agentes(dir_estado, espera=5):  # las tarjetas se leen con el cerrojo
                    its = t.items()
                    C.sincronizar_agentes(t, its, cfg.get("agentes") or {}, E.gh_bin(),
                                          dir_estado / C.RECUERDO_AGENTES, repos, avisar=lambda _m: None)
            except Exception:  # noqa: BLE001 — sin sincronizar (o con el cerrojo ocupado), muestra la etiqueta
                pass
        its = t.items() if its is None else its
        return C.orden_integracion.lectura_panel(t, its, repos, parado, T.respetar_solapes(cfg),
                                                 C.GH, cacheado, forzar, T.checks_por_repo(cfg),
                                                 C.A.topes_hoy(E.PROYECTOS / nombre))

    def vistas():
        t = T.Tablero(tb["owner"], tb["numero"], tb.get("owner_tipo", "user"), E.gh_bin())
        info = t.info()
        return {"nombres": [v["name"] for v in info["views"]["nodes"]], "agrupacion": T.aviso_agrupacion(info),
                "agente_visible": T.aviso_agente_visible(info),
                "sin_siguiente": T.CAMPO_SIGUIENTE not in {f["name"] for f in info["fields"]["nodes"] if f}}

    if tb.get("numero"):
        lectura = cacheado(f"items:{nombre}", 60, items, forzar)
        if isinstance(lectura, dict) and lectura.get("error"):
            salida["error"] = lectura["error"]
            lectura = {"items": [], "siguiente": {}}
        its, rec = lectura["items"], lectura.get("siguiente") or {}
        salida["siguiente"] = siguiente_json(rec)
        prs = prs_registro(nombre)
        directorio_proyecto = E.PROYECTOS / nombre
        # #58 Sin arreglos automáticos, las reanudaciones antiguas ya no justifican esperar.
        reanudar = reanudaciones(nombre) if D.config(cfg)["arreglar_solos"] else {}
        intentos = D._leer(directorio_proyecto / "estado" / D.INTENTOS)
        etiqueta_de = {a: c["etiqueta"] for a, c in (cfg.get("agentes") or {}).items()
                       if isinstance(c, dict) and isinstance(c.get("etiqueta"), str)}
        grupos: dict[str, list] = {}
        for it in its:
            if not it["abierta"] and it["estado"] not in (T.DONE, T.PRO):
                continue
            e = it["estado"] or "(sin estado)"
            if e in salida["columnas"]:
                salida["columnas"][e] += 1
            tarjeta = {"numero": it["numero"], "titulo": it["titulo"], "url": it["url"], "prioridad": it["prioridad"],
                       "bloqueo": it["bloqueo"], "pr": prs.get(it["numero"]), "repo": it["repo"],
                       "motivo": rec.get("motivos", {}).get((it["repo"].lower(), it["numero"])),
                       "siguiente": (rec.get("tarjetas") or {}).get((it["repo"].lower(), it["numero"]), ""),
                       "distintivo": (rec.get("distintivos") or {}).get((it["repo"].lower(), it["numero"])),
                       "agente": agente_tarjeta(it, etiqueta_de),
                       "agente_editable": bool(salida["agentes_tablero"]) and it["abierta"]
                       and it["estado"] in T.AGENTE_EDITABLE and cfg.get("fuente_cola") == "tablero"}
            # #68 Mostramos el progreso de la madre y enlazamos cada hija con ella.
            sub = T.progreso_subtareas(it, its)
            if sub:
                tarjeta["subtareas"] = {"total": sub["total"], "hechas": sub["hechas"],
                                        "hijas": [h["numero"] for h in sub["hijas"]]}
                # #192 La madre abierta muestra su progreso incluso si falla la recomendación.
                if it["abierta"] and not tarjeta["siguiente"]:
                    tarjeta["siguiente"] = T.texto_dividida(sub)
            madre = T.datos_cuerpo(it.get("cuerpo") or "")["madre"]
            if madre:
                tarjeta["madre"] = madre
            de_cola = not repo_cola or (it["repo"] or "").lower() == repo_cola
            pg = prog.get(it["numero"]) if de_cola else None
            if pg is not None:
                vistos.add(it["numero"])
                if e in (T.DOING, T.TODO):
                    tarjeta["progreso"] = {**pg, "titulo": it["titulo"], "url": it["url"]}
                    salida["progreso"].append(tarjeta["progreso"])
            grupos.setdefault(e, []).append(tarjeta)
            if e == T.TODO and it["abierta"]:
                tarjeta["espera"] = lectura.get("dependencias", {}).get(C.orden_integracion.clave(it), [])
                for d in tarjeta["espera"]:
                    if d["estado"] in VIVAS:
                        continue
                    donde = f"en {d['estado']}" if d["estado"] else "fuera del tablero"
                    salida["atencion"].append({
                        "nivel": "alta", "tipo": "dependencia", "numero": it["numero"], "url": d["url"],
                        "texto": f"#{it['numero']} espera a {d['texto']}, que está {donde}: se quedaría esperando "
                                 f"para siempre (mueve {d['texto']} a To Do o saca #{it['numero']} de To Do)"})
            if it["bloqueo"] and tarjeta["motivo"] in (None, "fallo_real"):
                cuando = reanudar.get(((it["repo"] or "").lower(), it["numero"]))
                extra_diag = {"proyecto": directorio_proyecto}  # Comprueba el index.lock en el worktree de este proyecto.
                if cuando:
                    extra_diag["reanudar_en"] = D.hora_local(cuando)
                diag = D.diagnosticar(it["bloqueo"], it["numero"], extra=extra_diag, cfg=cfg)
                historial = intentos.get(str(it["numero"])) if de_cola else None
                fallos = historial.get("fallos") if isinstance(historial, dict) else None
                ultimo = fallos[-1] if isinstance(fallos, list) and fallos else None
                intento = ultimo.get("intento") if isinstance(ultimo, dict) else None
                etiqueta = "1.er intento"
                if isinstance(intento, int) and intento >= 2:
                    D.aplicar_intento(diag, ultimo)
                    etiqueta = diag["cabecera"] or f"{intento}.º intento"
                if de_cola:
                    relato = relato_pausa(directorio_proyecto / "estado", it["repo"], it["numero"], forzar)
                    diag["que_ha_pasado"] = relato or diag["que_ha_pasado"]
                aceptar = diag["caso"] == "rondas-agotadas"
                for opcion in diag["opciones"] if aceptar else ():
                    opcion["recomendada"] = opcion["accion"]["tipo"] == "aceptar"
                aviso = {k: diag[k] for k in ("que_ha_pasado", "perdido", "si_no_haces_nada")}
                aviso.update(
                    intento=etiqueta,
                    opciones=[{k: o[k] for k in ("titulo", "recomendada", "hace", "cuesta", "riesgo")}
                              for o in diag["opciones"]],
                    tecnico=C.publicable("\n\n".join((
                        it["bloqueo"], diag["explicacion"], D.arbol(diag["opciones"])))),
                    reintentar=not sin_reintento(it["bloqueo"]) and (aceptar or any(
                        marca in it["bloqueo"] for marca in ("CI en rojo", "sin modificar", "Pruebas fallidas", "PR con conflictos"))),
                    reanudar=True, aceptar=aceptar)
                aviso["recomendada"], aviso["motivo_recomendacion"] = (
                    ("aceptar", "Pasa a Testing / Review con los hallazgos pendientes para revisión manual.")
                    if aceptar else D.recomendacion_pausa(diag["caso"], aviso["reintentar"]))
                tarjeta.update(aviso)
                salida["atencion"].append({"nivel": "alta", "tipo": "bloqueo", "numero": it["numero"],
                                           "texto": f"#{it['numero']} en pausa",
                                           "caso": diag["caso"], "diagnostico": diag["titulo"],
                                           "url": it["url"], "repo": it["repo"], **aviso})
            elif e in (T.TODO, T.DOING) and it["bloqueo"] and tarjeta["motivo"] == "pr_por_integrar":
                salida["atencion"].append({"nivel": "alta", "tipo": "revision", "numero": it["numero"],
                                           "texto": f"#{it['numero']} · {tarjeta['siguiente']}",
                                           "url": it["url"], "repo": it["repo"]})
            elif e in (T.TODO, T.DOING) and it["bloqueo"] and tarjeta["motivo"] == "ci_pendiente":
                anterior = C.publicable(it["bloqueo"])
                salida["atencion"].append({"nivel": "media", "tipo": "espera", "numero": it["numero"],
                                           "texto": f"#{it['numero']} · {tarjeta['siguiente']} · Bloqueo anterior: {anterior}",
                                           "diagnostico": anterior, "url": it["url"], "repo": it["repo"]})
            elif e == T.REVIEW:
                salida["atencion"].append({"nivel": "alta", "tipo": "revision",
                                           "texto": f"PR para revisar: #{it['numero']} {it['titulo'][:70]}",
                                           "url": prs.get(it["numero"]) or it["url"]})
            elif e == T.PLANNING:
                salida["atencion"].append({"nivel": "media", "tipo": "planning",
                                           "texto": f"Propuesta en Planning: #{it['numero']} {it['titulo'][:70]}",
                                           "url": it["url"]})
        orden = lectura.get("orden_integracion")
        if isinstance(orden, dict):
            salida["orden_integracion"] = f"Orden de integración pendiente: {orden['error']}"
        elif orden is not None:
            salida["orden_integracion"] = C.orden_integracion.linea(orden)
            posiciones = {C.orden_integracion.clave(it): it["posicion"] for it in orden}
            for tarjeta in grupos.get(T.REVIEW, []):
                tarjeta["orden_integracion"] = posiciones.get(C.orden_integracion.clave(tarjeta))
        for g in grupos.values():
            g.sort(key=lambda x: (x.get("orden_integracion") or float("inf"),
                                  T.rango_prioridad(x["prioridad"]), x["numero"]))
        salida["tarjetas"] = grupos
        en_todo = [x["numero"] for x in grupos.get(T.TODO, []) if not x["bloqueo"]
                   and (not repo_cola or (x["repo"] or "").lower() == repo_cola)]
        if not salida["activo"] and cfg.get("fuente_cola") == "tablero":  # #58: nadie recoge las tareas de To Do
            a = D.aviso_parado(en_todo, "el coordinador está parado")
            if a:
                salida["atencion"].insert(0, {**a, "tipo": "parado", "arrancar": True, "url": None})
        vs = cacheado(f"vistas:{nombre}", 600, vistas, forzar)
        if isinstance(vs, dict) and vs.get("sin_siguiente"):
            salida["atencion"].append({"nivel": "media", "tipo": "instalacion", "url": tb.get("url"),
                                       "texto": f"Falta el campo «{T.CAMPO_SIGUIENTE}» del tablero: "
                                                f"python3 equipo.py {nombre} tablero siguiente lo crea y lo rellena"})
        if isinstance(vs, dict) and "nombres" in vs:
            faltan = [v for v in (T.VISTA_TABLERO, "Planning") if v not in vs["nombres"]]
            if faltan:
                salida["atencion"].append({"nivel": "media", "tipo": "instalacion", "url": tb.get("url"),
                                           "texto": f"Crear las vistas del tablero: {', '.join(faltan)}"})
            if vs.get("agrupacion"):
                salida["atencion"].append({"nivel": "media", "tipo": "instalacion", "url": tb.get("url"),
                                           "texto": vs["agrupacion"]})
            if vs.get("agente_visible"):
                salida["atencion"].append({"nivel": "media", "tipo": "instalacion", "url": tb.get("url"),
                                           "texto": vs["agente_visible"]})
    else:
        salida["atencion"].append({"nivel": "media", "tipo": "instalacion", "texto": "El proyecto aún no tiene tablero",
                                   "url": None})
    if salida["activo"]:  # #58: avisos del equipo que escribe el coordinador en marcha (código sin cargar, bloqueo mutuo…)
        for a in reversed(D.leer_avisos(E.PROYECTOS / nombre / "estado")):
            salida["atencion"].insert(0, {"nivel": a.get("nivel") or "alta", "tipo": a.get("caso") or "aviso",
                                          "numero": a.get("numero"), "texto": a.get("texto") or "",
                                          "opciones": a.get("opciones") or [], "url": None,
                                          "actualizar": bool(a.get("actualizar"))})  # #161: «Actualizar ahora»
    for n, pg in prog.items():  # en curso pero la tarjeta aún no está en la caché del tablero
        if n not in vistos:
            salida["progreso"].append({**pg, "titulo": "", "url": None})
    salida["progreso"].sort(key=lambda x: x["numero"])
    for pg in salida["progreso"]:
        if pg["atasco"]:
            mins = pg["inactivo_s"] // 60
            hace = f"{mins} min" if mins else f"{pg['inactivo_s']} s"
            salida["atencion"].append({"nivel": "alta", "tipo": "atasco", "numero": pg["numero"], "url": pg["url"],
                                       "progreso": True,
                                       "texto": f"#{pg['numero']} posible atasco: sin actividad desde hace {hace} "
                                                f"(paso {pg['paso']}, {pg['agente']})"})

    with ThreadPoolExecutor(max_workers=4) as ex:
        salida["repos"] = list(ex.map(datos_repo, repos))
    for r in salida["repos"]:
        sev = (r["alertas"] or {}).get("por_severidad") or {}
        graves = sev.get("critical", 0) + sev.get("high", 0)
        if graves:
            salida["atencion"].append({"nivel": "alta", "tipo": "seguridad", "url": f"{r['url']}/security/dependabot",
                                       "texto": f"{r['repo']}: {graves} aviso(s) de seguridad crítico/alto"})
        if (r["ci"] or {}).get("conclusion") == "failure":
            salida["atencion"].append({"nivel": "alta", "tipo": "ci", "url": r["ci"].get("url"),
                                       "texto": f"{r['repo']}: CI en rojo en {r['rama']} ({r['ci'].get('nombre')})"})
        if r["secreto"] is False:
            salida["atencion"].append({"nivel": "media", "tipo": "instalacion", "url": f"{r['url']}/settings/secrets/actions",
                                       "texto": f"{r['repo']}: falta el secreto TABLERO_TOKEN (mantenimiento y Done/PRO no funcionarán)"})
    for url in (cfg.get("instalacion") or {}).get("prs", []):
        st = cacheado(f"pr:{url}", 300, lambda u=url: gh_json("pr", "view", u, "--json", "state") or {}, forzar)
        if isinstance(st, dict) and st.get("state") == "OPEN":
            salida["atencion"].append({"nivel": "media", "tipo": "instalacion", "url": url,
                                       "texto": f"PR de instalación de {nombre_equipo(cfg)} pendiente de integrar"})
    orden = {"alta": 0, "media": 1, "info": 2}
    salida["atencion"].sort(key=lambda a: orden[a["nivel"]])
    return salida


def estado_general(forzar=False) -> dict:
    lista = E.proyectos()
    with ThreadPoolExecutor(max_workers=4) as ex:
        datos = list(ex.map(lambda p: estado_proyecto(p, forzar), lista))
    return {"proyectos": datos, "generado": C.ahora(), "nombre_equipo": nombre_equipo(), "instancia": INSTANCIA,
            "actualizacion": estado_actualizacion(), "trabajos": [
                {"id": k, "titulo": v["titulo"], "estado": v["estado"]} for k, v in TRABAJOS.items()]}


# --------------------------------------------------------------------------- el equipo se actualiza solo (#161)

def estado_actualizacion() -> dict:
    """Para el panel: modo, si hay código nuevo en origin/main (ya traído por los coordinadores; el panel no usa la
    red), si está pedida o en curso, y la última actualización registrada."""
    try:
        cfg = E.cfg_actualizacion()
        nov = C.novedades_lab(cfg["git_bin"], arranque=PANEL_ARRANQUE)
    except Exception as e:  # noqa: BLE001 — el estado de la actualización nunca tumba el panel
        return {"modo": "avisar", "error": str(e)[:200]}
    est = C.leer_estado_actualizacion()
    return {"modo": cfg["actualizacion"]["modo"], "modos": list(C.MODOS_ACTUALIZACION),
            "nuevo": nov["nuevo"], "local": nov["head"][:10], "remoto": nov["remoto"][:10],
            "pedida": C.pedido_actualizar_path().exists(),
            "en_curso": (C.estado_lab_dir() / "actualizando.lock").exists(),
            "fallido": (est.get("fallido") or "")[:10], "ultimo": est.get("ultimo")}


def actualizar_ahora() -> dict:
    """POST /api/actualizar: con coordinadores en marcha, se lo pide; sin ninguno, actualiza ya (trabajo en segundo
    plano; si sale bien, el vigía relanza el panel)."""
    if E.coordinadores_activos():
        return E.actualizar_equipo(lambda _m: None)
    tid = lanzar_trabajo("Actualizar el equipo", lambda log: E.actualizar_equipo(log))
    return {"ok": True, "estado": "trabajo", "trabajo": tid, "texto": "Actualizando el laboratorio…"}


def guardar_modo(d: dict) -> tuple[dict, int]:
    try:
        act = E.guardar_modo_actualizacion(d.get("modo"))
    except ValueError as e:
        return {"ok": False, "error": str(e)}, 400
    return {"ok": True, "modo": act["modo"]}, 200


def toca_relanzar() -> bool:
    """¿El código del laboratorio ya no es el que cargó el panel? Solo fuera del modo «avisar» (o si el pull lo hizo
    «Actualizar ahora»), sin una actualización en curso y con la comprobación de humo en verde."""
    head = D.sha_codigo(E.LAB)
    if not head or not PANEL_ARRANQUE or head == PANEL_ARRANQUE or _relanzar["humo_malo"] == head:
        return False
    if (C.estado_lab_dir() / "actualizando.lock").exists():
        return False
    cfg = E.cfg_actualizacion()
    if cfg["actualizacion"]["modo"] == "avisar" and C.leer_estado_actualizacion().get("reiniciar_a") != head:
        return False
    bien, detalle = C.comprobacion_humo(cfg)
    if not bien:
        _relanzar["humo_malo"] = head
        print(f"El código nuevo ({head[:10]}) no pasa la comprobación de humo ({detalle}); el panel sigue como está")
        return False
    return True


def vigia_codigo(srv, cada_s: float = 10.0) -> None:
    """Hilo del panel: cuando toca relanzarse, para el servidor; `servir` lo relanza con el código nuevo. Sin ningún
    coordinador en marcha (que son quienes traen origin/main), trae origin/main él mismo cada
    diagnosticos.comprobar_codigo_min para poder ofrecer «Actualizar ahora»."""
    traido = time.time()
    while True:
        time.sleep(cada_s)
        try:
            minutos = D.config(E.equipo_cfg())["comprobar_codigo_min"]
            if minutos > 0 and time.time() - traido >= minutos * 60 and not E.coordinadores_activos():
                traido = time.time()
                D._git(E.cfg_actualizacion()["git_bin"], E.LAB, "fetch", "-q", "origin", "main")
            if toca_relanzar():
                _relanzar["pedido"] = True
                srv.shutdown()
                return
        except Exception as e:  # noqa: BLE001 — el vigía nunca tumba el panel
            print(f"Vigía del código: {e}")


def relanzar_panel(puerto: int) -> None:
    cmd = [sys.executable, str(E.LAB / "equipo.py"), "panel", "--puerto", str(puerto), "--sin-navegador"]
    print("Código nuevo del equipo: relanzo el panel (el navegador se reconecta solo)…", flush=True)
    if os.name == "nt":
        subprocess.Popen(cmd, cwd=E.LAB)
        sys.exit(0)
    os.execv(sys.executable, cmd)


def lanzar_trabajo(titulo: str, fn) -> str:
    tid = uuid.uuid4().hex[:8]
    t = {"titulo": titulo, "estado": "en curso", "lineas": [], "resultado": None}
    TRABAJOS[tid] = t

    def log(msg):
        t["lineas"].append(f"[{time.strftime('%H:%M:%S')}] {msg}")

    def correr():
        try:
            t["resultado"] = fn(log)
            t["estado"] = "hecho"
        except Exception as e:  # noqa: BLE001
            log(f"ERROR: {e}")
            t["estado"] = "error"
        with _cache_lock:
            _cache.clear()
    threading.Thread(target=correr, daemon=True).start()
    return tid


def arrancar(nombre: str) -> dict:
    if C.SV.pedir_arranque(E, nombre):
        return {"ok": True, "mensaje": "Arranque pedido al vigilante"}
    if E.coordinador_activo(nombre):
        return {"ok": True, "mensaje": "Ya estaba en marcha"}
    logf = E.PROYECTOS / nombre / "estado" / "vigilar.log"
    logf.parent.mkdir(parents=True, exist_ok=True)
    fh = open(logf, "a", encoding="utf-8")
    subprocess.Popen([sys.executable, str(E.LAB / "coordinador.py"), "vigilar"], cwd=E.LAB,
                     env=E.env_proyecto(nombre), stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                     start_new_session=True)
    for _ in range(20):
        time.sleep(0.25)
        if E.coordinador_activo(nombre):
            return {"ok": True, "mensaje": "Equipo en marcha"}
    return {"ok": False, "mensaje": "No arrancó; mira el log"}


def parar(nombre: str) -> dict:
    r = E.script(nombre, "coordinador.py", "parar", capturar=True, timeout=30)
    return {"ok": r.returncode == 0, "mensaje": "Se detendrá al terminar la tarea en curso"}


def sin_reintento(bloqueo: str) -> bool:
    """Bloqueos de la revisión que no converge (#71): decide Óscar entre tres opciones, sin «Reintentar con el
    agente» (rondas agotadas por segunda vez o una corrección que infla el diff)."""
    return "sin más rondas" in (bloqueo or "") or bool(re.search(r"rondas agotadas por \d+\.ª vez", bloqueo or ""))


def reintentar(nombre: str, numero: int) -> dict:
    return reanudar(nombre, numero, "--desde", "agente")


AGENTES_TAREA = ("claude", "local")  # proyecto antiguo sin agentes en la config: los de siempre
PRIORIDADES_TAREA = ("P0", "P1", "P2", "P3")


def agentes_proyecto(cfg: dict) -> list[str]:
    """Agentes con los que «Nueva tarea» puede crear la tarjeta: los activos del proyecto (equipo.json → agentes, con
    lo que cambie su config.json), los mismos que admite `tablero.py nueva --agente`."""
    ags = cfg.get("agentes")
    if not isinstance(ags, dict) or not ags:
        return list(AGENTES_TAREA)
    return C.agentes_activos(ags)


def agente_tarjeta(it: dict, etiqueta_de: dict[str, str]) -> str | None:
    """Agente asignado según su etiqueta (la fuente de verdad); sin agentes en la config, el prefijo «agent:»."""
    if etiqueta_de:
        return T.agente_por_etiquetas(it["etiquetas"], etiqueta_de)
    return next((x.split(":", 1)[1] for x in it["etiquetas"] if x.startswith("agent:")), None)


def cambiar_agente(nombre: str, d: dict) -> tuple[dict, int]:
    """POST /api/proyecto/<n>/agente {numero, agente, repo?}: reutiliza `coordinador.py agente` (sus validaciones:
    tarjeta en Backlog, Planning o To Do y agente activo). Cambia la etiqueta, el campo Agente y deja un comentario."""
    numero, agente, repo = d.get("numero"), d.get("agente"), d.get("repo")
    if isinstance(numero, bool) or not isinstance(numero, int) or numero <= 0:
        return {"ok": False, "error": "«numero» debe ser el número de la issue"}, 400
    cfg = E.cfg_proyecto(nombre)
    activos = C.agentes_activos(cfg.get("agentes"))
    if not isinstance(agente, str) or agente not in activos:
        return {"ok": False, "error": f"Agente no válido: {agente} (activos: {', '.join(activos) or 'ninguno'})"}, 400
    repos = [r for r in (cfg.get("repos") or [cfg.get("repo")]) if r]
    if repo is not None and (not isinstance(repo, str) or repo.lower() not in {r.lower() for r in repos}):
        return {"ok": False, "error": f"Repo no válido: {repo}"}, 400
    args = ["agente", str(numero), agente] + ([f"--repo={repo}"] if repo else [])
    r = E.script(nombre, "coordinador.py", *args, capturar=True, timeout=180)
    texto = (r.stdout or r.stderr or "").strip().splitlines()
    with _cache_lock:
        _cache.clear()
    if r.returncode != 0:
        return {"ok": False, "error": texto[-1] if texto else "coordinador.py agente falló"}, 400
    return {"ok": True, "numero": numero, "agente": agente, "mensaje": texto[-1] if texto else f"#{numero}: {agente}"}, 200


def _lineas(valor) -> list[str]:
    """Lista desde un array JSON o un texto con una entrada por línea; descarta vacíos."""
    if isinstance(valor, str):
        valor = valor.splitlines()
    return [str(x).strip() for x in (valor or []) if str(x).strip()]


def pruebas_proyecto(cfg: dict) -> list[str]:
    """Opciones de --prueba, incluida «ci» solo cuando hay checks configurados."""
    return list(cfg.get("pruebas") or {}) + (["ci"] if (cfg.get("ci") or {}).get("checks") else [])


def crear_tarea(nombre: str, d: dict) -> tuple[dict, int]:
    """Crea la tarjeta reutilizando `tablero.py nueva` (sus validaciones). Sin «todo» la deja en Planning."""
    titulo = (d.get("titulo") or "").strip()
    if not titulo:
        return {"error": "El título es obligatorio"}, 400
    if titulo.startswith("-"):
        return {"error": "El título no puede empezar por «-»"}, 400
    agente = (d.get("agente") or "").strip()
    validos = agentes_proyecto(E.cfg_proyecto(nombre)) if agente else []
    if agente and agente not in validos:
        return {"error": f"Agente no válido para «Nueva tarea»: {agente} "
                         f"(usa {', '.join(validos) or 'ninguno: no hay agentes activos'})"}, 400
    prioridad = (d.get("prioridad") or "P2").strip()
    if prioridad not in PRIORIDADES_TAREA:
        return {"error": f"Prioridad no válida: {prioridad}"}, 400
    deps_txt = d.get("dependencias") or []
    if isinstance(deps_txt, str):
        deps_txt = re.split(r"[\s,]+", deps_txt)
    deps = []
    for x in deps_txt:
        x = str(x).strip().lstrip("#")
        if not x:
            continue
        if not x.isdigit():
            return {"error": f"Dependencia no válida: {x} (números de issue, p. ej. 12 o #12)"}, 400
        deps.append(x)
    todo = bool(d.get("todo"))
    # Forma --opcion=valor: valores que empiecen por «-» no se confunden con opciones.
    args = ["nueva", titulo, f"--prioridad={prioridad}"]
    if (d.get("objetivo") or "").strip():
        args.append(f"--objetivo={d['objetivo'].strip()}")
    if agente:
        args.append(f"--agente={agente}")
    args += [f"--archivo={a}" for a in _lineas(d.get("archivos"))]
    args += [f"--criterio={c}" for c in _lineas(d.get("criterios"))]
    if (d.get("prueba") or "").strip():
        args.append(f"--prueba={d['prueba'].strip()}")
    args += [f"--dep={n}" for n in deps]
    if todo:
        args.append("--todo")
    r = E.script(nombre, "tablero.py", *args, capturar=True, timeout=180)
    salida = (r.stdout or "").strip()
    if r.returncode != 0:
        error = (r.stderr or r.stdout or "").strip().splitlines()
        return {"error": error[-1] if error else "tablero.py nueva falló"}, 400
    m = re.search(r"^#(\d+) creada", salida, re.M)
    if not m:
        return {"error": f"Respuesta inesperada de tablero.py nueva: {salida[-300:]}"}, 500
    numero = int(m.group(1))
    estado = T.TODO if todo else T.BACKLOG
    if not todo:
        cfg = E.cfg_proyecto(nombre)
        tb = cfg["tablero"]
        try:
            t = T.Tablero(tb["owner"], tb["numero"], tb.get("owner_tipo", "user"), E.gh_bin())
            it = t.item_de_issue(cfg["repo"], numero)
            if not it:
                raise RuntimeError("no encuentro la tarjeta en el tablero")
            t.mover(it["item_id"], T.PLANNING)
            estado = T.PLANNING
        except Exception as e:  # noqa: BLE001 — la issue ya existe; se informa sin ocultarlo
            with _cache_lock:
                _cache.clear()
            return {"ok": True, "numero": numero, "estado": estado,
                    "mensaje": f"#{numero} creada en {estado}, pero no pude moverla a Planning: {str(e)[:200]}"}, 200
    with _cache_lock:
        _cache.clear()
    url = salida.splitlines()[0].rsplit(": ", 1)[-1] if ": " in salida else None
    return {"ok": True, "numero": numero, "estado": estado, "url": url,
            "mensaje": f"#{numero} creada en {estado}"}, 200


def guardar_secreto(nombre: str, token) -> dict:
    """POST /api/proyecto/<n>/secreto: el token llega en el cuerpo y no se guarda ni se devuelve."""
    if not isinstance(token, str) or not token.strip():
        return {"ok": False, "mensaje": "Pega el token en el campo.", "guardados": [], "fallidos": []}
    try:
        res = E.guardar_secreto_tablero(nombre, token)
    except Exception as e:  # noqa: BLE001
        res = {"ok": False, "mensaje": f"Error: {E._sin_token(str(e), token.strip())[:200]}", "guardados": [], "fallidos": []}
    with _cache_lock:
        for k in [k for k in _cache if k.startswith("secreto:")]:
            _cache.pop(k, None)
    return res


def cambiar_color(nombre: str, color) -> tuple[dict, int]:
    if color not in E.PALETA:
        return {"ok": False, "error": f"Color no válido; usa uno de: {', '.join(E.PALETA)}"}, 400
    try:
        E.guardar_cfg_proyecto(nombre, {"color": color})
    except (OSError, ValueError) as e:
        return {"ok": False, "error": f"No pude guardar config.json: {str(e)[:200]}"}, 500
    return {"ok": True, "color": color, "mensaje": f"Color de {nombre}: {color}"}, 200


def escalado_proyecto(cfg: dict) -> dict:
    """Ajustes del escalado automático al senior tal como los aplicará el coordinador (config.json sobre equipo.json)."""
    return {"activo": C.normalizar_bool(cfg.get("escalar_fallos", C.AUSENTE), True, "escalar_fallos"),  # "false" también apaga
            "fallos": C.normalizar_fallos(cfg.get("fallos_para_escalar")),
            "opciones": list(C.FALLOS_PARA_ESCALAR),
            "senior": (cfg.get("revision") or {}).get("senior") or C.REVISION_DEFECTO["senior"],
            "cadena": C.normalizar_cadena(cfg.get("cadena_escalado"))}  # solo lectura: se cambia en el config.json


def guardar_escalado(nombre: str, d: dict) -> tuple[dict, int]:
    """POST /api/proyecto/<n>/escalado: cambia solo escalar_fallos y fallos_para_escalar del config.json del proyecto
    (escritura atómica: `vigilar` lo relee en el ciclo siguiente sin ver un archivo a medias)."""
    activo, fallos = d.get("activo"), d.get("fallos")
    if not isinstance(activo, bool):
        return {"ok": False, "error": "«activo» debe ser true o false"}, 400
    if isinstance(fallos, bool) or not isinstance(fallos, int) or fallos not in C.FALLOS_PARA_ESCALAR:
        return {"ok": False, "error": f"«fallos» debe ser uno de {list(C.FALLOS_PARA_ESCALAR)}"}, 400
    try:  # mismo cerrojo y escritura atómica que el color: guardados seguidos no se pisan ni dejan .tmp
        E.guardar_cfg_proyecto(nombre, {"escalar_fallos": activo, "fallos_para_escalar": fallos})
    except (OSError, ValueError) as e:
        return {"ok": False, "error": f"No pude guardar config.json: {str(e)[:200]}"}, 500
    with _cache_lock:
        _cache.clear()
    texto = (f"escala al senior tras {fallos} fallo(s) del junior" if activo
             else "desactivado: el primer fallo bloquea la tarea")
    return {"ok": True, "activo": activo, "fallos": fallos,
            "mensaje": f"Escalado de {nombre}: {texto}. Se aplica en el siguiente ciclo del equipo."}, 200


def reanudar(nombre: str, numero: int, *opciones: str) -> dict:
    r = E.script(nombre, "coordinador.py", "reanudar", str(numero), *opciones, capturar=True, timeout=60)
    return {"ok": r.returncode == 0, "mensaje": (r.stdout or r.stderr).strip()[-300:]}


def log_proyecto(nombre: str) -> str:
    p = E.PROYECTOS / nombre / "estado" / "vigilar.log"
    if not p.exists():
        return "(sin log todavía)"
    return "\n".join(p.read_text(encoding="utf-8", errors="replace").splitlines()[-60:])


def repos_disponibles() -> list[dict]:
    usados = {r.lower() for p in E.proyectos() for r in (E.cfg_proyecto(p).get("repos") or [])}
    lista = gh_json("repo", "list", "--limit", "200", "--json", "nameWithOwner,description,isPrivate,pushedAt") or []
    return [r for r in lista if r["nameWithOwner"].lower() not in usados]


# --------------------------------------------------------------------------- HTTP

class Manejador(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, datos, codigo=200):
        b = json.dumps(datos, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def do_GET(self):
        if not self._host_ok():
            return self._json({"error": "host no permitido"}, 403)
        ruta = self.path.split("?")[0]
        if ruta == "/":
            b = PAGINA.replace("__TOKEN__", TOKEN).replace("__NOMBRE_EQUIPO__", html.escape(nombre_equipo())) \
                .encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            return self.wfile.write(b)
        if ruta == "/api/estado":
            return self._json(estado_general(forzar="refrescar" in self.path))
        if ruta == "/api/motores":
            m = re.search(r"[?&]proyecto=([a-z0-9-]+)", self.path)
            if m and m.group(1) not in E.proyectos():
                return self._json({"error": "proyecto desconocido"}, 404)
            return self._json(estado_motores(m.group(1) if m else None))
        if ruta == "/api/repos":
            return self._json(repos_disponibles())
        m = re.match(r"^/api/trabajos/(\w+)$", ruta)
        if m and m.group(1) in TRABAJOS:
            return self._json(TRABAJOS[m.group(1)])
        m = re.match(r"^/api/proyecto/([a-z0-9-]+)/evaluar-equipo$", ruta)
        if m and m.group(1) in E.proyectos():
            return self._json(historial.evaluacion(E.PROYECTOS / m.group(1) / "estado"))
        m = re.match(r"^/api/proyecto/([a-z0-9-]+)/log$", ruta)
        if m and m.group(1) in E.proyectos():
            return self._json({"log": log_proyecto(m.group(1))})
        m = re.match(r"^/api/proyecto/([a-z0-9-]+)/progreso/(\d{1,9})$", ruta)
        if m and m.group(1) in E.proyectos():
            return self._json(log_progreso(m.group(1), int(m.group(2))))
        m = re.match(r"^/api/proyecto/([a-z0-9-]+)/cocina/(\d{1,9})/eventos$", ruta)
        if m and m.group(1) in E.proyectos():
            return servir_cocina(self, m.group(1), int(m.group(2)))
        self._json({"error": "no encontrado"}, 404)

    def do_POST(self):
        largo = min(int(self.headers.get("Content-Length") or 0), 1_000_000)
        crudo = self.rfile.read(largo) if largo else b""  # se lee siempre: rechazar sin leer puede cortar la conexión
        if not self._host_ok() or not secrets.compare_digest((self.headers.get("X-Token") or "").encode("utf-8", "replace"),
                                                             TOKEN.encode()):
            return self._json({"error": "no autorizado"}, 403)
        try:
            cuerpo = json.loads(crudo or b"{}")
        except ValueError:
            return self._json({"error": "cuerpo no válido"}, 400)
        if not isinstance(cuerpo, dict):
            return self._json({"error": "cuerpo no válido"}, 400)
        ruta = self.path
        if ruta == "/api/actualizar":
            return self._json(actualizar_ahora())
        if ruta == "/api/actualizacion/modo":
            return self._json(*guardar_modo(cuerpo))
        m = re.match(r"^/api/proyecto/([a-z0-9-]+)/(arrancar|parar|reintentar|reanudar|color|escalado|autonomo)$", ruta)
        if m:
            nombre, accion = m.groups()
            if nombre not in E.proyectos():
                return self._json({"error": "proyecto desconocido"}, 404)
            if accion == "autonomo":  # #240: «Gestión automática» y «Parar ya»
                return self._json(*panel_ajustes.guardar(E, nombre, cuerpo, _cache))
            if accion == "escalado":
                return self._json(*guardar_escalado(nombre, cuerpo))
            if accion == "color":
                return self._json(*cambiar_color(nombre, cuerpo.get("color")))
            if accion == "arrancar":
                return self._json(arrancar(nombre))
            if accion == "parar":
                return self._json(parar(nombre))
            if accion == "reanudar":
                opciones = ("--aceptar-revision",) if cuerpo.get("aceptar_revision") is True else ()
                return self._json(reanudar(nombre, int(cuerpo.get("numero", 0)), *opciones))
            return self._json(reintentar(nombre, int(cuerpo.get("numero", 0))))
        m = re.match(r"^/api/proyecto/([a-z0-9-]+)/tarea$", ruta)
        if m:
            if m.group(1) not in E.proyectos():
                return self._json({"error": "proyecto desconocido"}, 404)
            return self._json(*crear_tarea(m.group(1), cuerpo))
        m = re.match(r"^/api/proyecto/([a-z0-9-]+)/agente$", ruta)
        if m:
            if m.group(1) not in E.proyectos():
                return self._json({"error": "proyecto desconocido"}, 404)
            return self._json(*cambiar_agente(m.group(1), cuerpo))
        m = re.match(r"^/api/proyecto/([a-z0-9-]+)/secreto$", ruta)
        if m:
            nombre = m.group(1)
            if nombre not in E.proyectos():
                return self._json({"error": "proyecto desconocido"}, 404)
            return self._json(guardar_secreto(nombre, cuerpo.pop("token", "")))
        if ruta in ("/api/proyectos/importar", "/api/proyectos/nuevo"):
            nuevo = ruta.endswith("nuevo")
            nombre = (cuerpo.get("nombre") or "").strip()
            repos = [r.strip() for r in cuerpo.get("repos", []) if r.strip()]
            stack = cuerpo.get("stack") or "vacio"
            desc = (cuerpo.get("descripcion") or "").strip()
            if not E.NOMBRE_OK.match(nombre) or not repos:
                return self._json({"error": "Nombre (minúsculas, números, guiones) y al menos un repo"}, 400)
            tid = lanzar_trabajo(f"{'Nuevo' if nuevo else 'Importar'} {nombre}",
                                 lambda log: E.crear_proyecto(nombre, repos, nuevo, stack, desc, log))
            return self._json({"trabajo": tid})
        self._json({"error": "no encontrado"}, 404)


def servir(puerto: int = 8765, abrir: bool = True) -> None:
    srv = C.SV.servidor_panel(ThreadingHTTPServer, Manejador, E.LAB / "estado", puerto)
    url = f"http://127.0.0.1:{puerto}"
    print(f"Panel de {nombre_equipo()} en {url}  (Ctrl+C para cerrarlo; los equipos arrancados siguen en marcha)")
    if abrir:
        for cmd in (["explorer.exe", url], ["wslview", url], ["xdg-open", url]):
            try:
                subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                break
            except FileNotFoundError:
                continue
    threading.Thread(target=vigia_codigo, args=(srv,), daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("Panel cerrado.")
        return
    srv.server_close()  # libera el puerto antes de relanzar
    if _relanzar["pedido"]:
        relanzar_panel(puerto)


PAGINA = (Path(__file__).resolve().parent / "panel.html").read_text(encoding="utf-8") \
    if (Path(__file__).resolve().parent / "panel.html").exists() else "<p>Falta panel.html</p>"
