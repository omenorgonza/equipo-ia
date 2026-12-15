"""Desbloqueo de niveles 2 y 3 (#242, épica #87): un agente desatascador y, si no basta, aviso de error no controlado.

Recibe el procesador `p` y el módulo coordinador `C` como argumentos (no importa coordinador.py).
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import shlex
import string
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from iateam.sistema import log

REGISTRO = "desatascador.json"   # estado/: {"issue-N": {"firmas": [...], "sesiones": n, "espera": {...}}}
PLANTILLA = Path(__file__).resolve().parents[1] / "plantillas" / "desatascador.md"
DEFECTO = {"motores": ["claude", "codex", "local-plus"], "max_sesiones": 2, "timeout_s": 1800}
CABECERA = "**🧰 Desatascador (nivel 2)**"
CABECERA_N3 = "**🚨 Error no controlado (nivel 3)**"
_RE_RESULTADO = re.compile(r"RESULTADO:\s*(arreglado|demostrado|no_puedo)", re.I)
_RE_EXPLICACION = re.compile(r"EXPLICACI[OÓ]N:\s*(.+)", re.I)
_RE_PRUEBA = re.compile(r"PRUEBA:\s*`?([^`\n]+)`?", re.I)
PIDE_PRUEBA = ("\n\nSi respondes «demostrado», añade antes una línea `PRUEBA: <orden>` con la comprobación que lo "
               "demuestra; el coordinador la repetirá y sin ella no se acepta nada. Solo valen: "
               "`python3 -m py_compile <archivos>`, `python3 -m unittest discover -s pruebas -q`, "
               "`php -l <archivo>` y `node --check <archivo>`.\n")
_RE_ERROR = re.compile(r"##\[error\]|\berror\b|supera el tope|Traceback|FAILED|FAILURES!|exit code [1-9]", re.I)


def config(cfg: dict) -> dict:
    """`desatascador` del config.json con valores válidos (lo que falte o no valga, por defecto)."""
    d = cfg.get("desatascador") if isinstance(cfg.get("desatascador"), dict) else {}
    motores = d.get("motores")
    ok = isinstance(motores, list) and all(isinstance(m, str) for m in motores)
    lim = {k: d[k] if isinstance(d.get(k), int) and not isinstance(d.get(k), bool) and d[k] > 0 else DEFECTO[k]
           for k in ("max_sesiones", "timeout_s")}
    return {"motores": motores if ok else list(DEFECTO["motores"]), **lim}


def elegir_motor(cfg: dict, sin_cuota, kb: float | None, max_kb) -> tuple[str | None, str]:
    """(motor, "") o (None, "esperar"|"nadie"). Orden: claude, codex y local-plus (si le caben los archivos)."""
    agentes, espera = cfg.get("agentes") or {}, False
    for m in config(cfg)["motores"]:
        ag = agentes.get(m)
        if not isinstance(ag, dict) or not ag.get("activo", True):
            continue
        if sin_cuota(m):
            espera = True
            continue
        limite = max_kb(cfg, m)
        if limite is not None and kb and kb > limite:
            continue
        return m, ""
    return None, "esperar" if espera else "nadie"


def extracto_ci(texto: str, por_job: int = 40) -> str:
    """Extracto de `--log-failed`: el final de cada job y, antes, sus líneas de error (#134: el del job final)."""
    jobs: dict[str, list[str]] = {}
    for linea in (texto or "").splitlines():
        job = linea.split("\t", 1)[0] if "\t" in linea else ""
        jobs.setdefault(job, []).append(linea)
    partes = []
    for job, lineas in jobs.items():
        errores = [x for x in lineas[:-por_job] if _RE_ERROR.search(x)][-20:]
        partes.append("\n".join(errores + (["…"] if errores else []) + lineas[-por_job:]))
    return "\n".join(partes)


def recortar(texto: str, tope: int = 6000) -> str:
    """Final del texto hasta `tope` caracteres, con sus líneas de error delante si el corte las deja fuera."""
    if len(texto or "") <= tope:
        return texto or ""
    errores = "\n".join(x for x in texto.splitlines() if _RE_ERROR.search(x))[-(tope // 3):]
    cola = texto[-(tope - len(errores) - 3):]
    return f"{errores}\n…\n{cola}" if errores and errores not in cola else texto[-tope:]


def foto(p, wt: Path) -> tuple[str, str, dict]:
    """Estado previo a la sesión: commit, cambios sin confirmar (índice incluido) y no versionados con su contenido."""
    head = p.git.run("rev-parse", "HEAD", cwd=wt, comprobar=False).strip() or "HEAD"
    wip = p.git.run("stash", "create", cwd=wt, comprobar=False).strip()  # no toca la pila de stash
    return head, wip, {x: _contenido(Path(wt) / x) for x in _otros(p, wt)}


def _contenido(ruta: Path) -> bytes | None:
    """Bytes del archivo regular, sin seguir enlaces simbólicos (None si falta o no es un archivo)."""
    try:
        return ruta.read_bytes() if ruta.is_file() and not ruta.is_symlink() else None
    except OSError:
        return None


def _otros(p, wt: Path) -> list[str]:
    salida = p.git.run("ls-files", "--others", "--exclude-standard", cwd=wt, comprobar=False)
    return [x for x in salida.splitlines() if x.strip()]


def deshacer(p, wt: Path, previa: tuple[str, str, dict]) -> None:
    """Vuelve al estado de `foto`: quita commits, índice, cambios y archivos nuevos de la sesión."""
    head, wip, otros = previa
    p.git.run("reset", "-q", "--hard", head, cwd=wt, comprobar=False)
    if wip:
        p.git.run("stash", "apply", "-q", "--index", wip, cwd=wt, comprobar=False)
    nuevos = [x for x in _otros(p, wt) if x not in otros]
    if nuevos:
        p.git.run("clean", "-fdq", "--", *nuevos, cwd=wt, comprobar=False)
    raiz = Path(wt).resolve()
    for x, datos in (otros.items() if isinstance(otros, dict) else ()):  # no versionados que la sesión cambió
        ruta = Path(wt) / x
        if datos is None or _contenido(ruta) == datos:
            continue
        try:  # sin seguir enlaces: nunca se escribe fuera del worktree
            if not ruta.parent.resolve().is_relative_to(raiz):
                continue
            ruta.parent.mkdir(parents=True, exist_ok=True)
            if ruta.is_symlink():
                ruta.unlink()
            fd = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o644)
            with os.fdopen(fd, "wb") as fh:
                fh.write(datos)
        except OSError as e:
            log(f"desatascador: no pude restaurar {x} ({str(e)[:120]})")


def leer(estado: Path) -> dict:
    try:
        d = json.loads((Path(estado) / REGISTRO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def guardar(estado: Path, d: dict) -> None:
    ruta = Path(estado) / REGISTRO
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(ruta)


def anotar(estado: Path, numero: int, **campos) -> dict:
    d = leer(estado)
    t = d.setdefault(f"issue-{numero}", {})
    t.update(campos)
    guardar(estado, d)
    return t


def _texto(salida: str) -> str:
    """Texto de la salida del agente (texto plano o líneas JSON con `result`)."""
    textos = []
    for linea in (salida or "").splitlines():
        try:
            x = json.loads(linea)
        except ValueError:
            textos.append(linea)
            continue
        if isinstance(x, dict) and isinstance(x.get("result"), str):
            textos.append(x["result"])
    return "\n".join(textos)


def resultado(salida: str) -> tuple[str | None, str]:
    """(«arreglado»|«demostrado»|«no_puedo»|None, explicación) de la salida del agente (texto o líneas JSON)."""
    texto = _texto(salida)
    r = _RE_RESULTADO.findall(texto)
    e = _RE_EXPLICACION.findall(texto)
    return (r[-1].lower() if r else None), (e[-1].strip()[:600] if e else "")


def prueba(salida: str) -> str:
    """Orden de la línea `PRUEBA:` con la que el agente dice demostrar que el fallo es falso ("" si no hay)."""
    p = _RE_PRUEBA.findall(_texto(salida))
    return p[-1].strip()[:300] if p else ""


def orden_prueba(texto: str, wt: Path) -> list[str] | None:
    """La orden de `PRUEBA:` si es una comprobación permitida sobre archivos del worktree (si no, None)."""
    try:
        a = shlex.split(texto or "")
    except ValueError:
        return None
    raiz = Path(wt).resolve()

    def archivo(x: str) -> bool:
        r = (raiz / x).resolve()
        return not x.startswith("-") and not Path(x).is_absolute() and r.is_relative_to(raiz) and r.is_file()
    if a[:1] in (["python3"], ["python"]):
        if a[1:3] == ["-m", "py_compile"] and len(a) > 3 and all(archivo(x) for x in a[3:]):
            return [sys.executable, *a[1:]]
        if a[1:] in (["-m", "unittest", "discover", "-s", "pruebas", o] for o in ("-q", "-v")):
            return [sys.executable, *a[1:]] if (raiz / "pruebas").is_dir() else None
    if len(a) == 3 and a[:2] in (["php", "-l"], ["node", "--check"]) and archivo(a[2]):
        return a
    return None


def comprobar_prueba(texto: str, wt: Path) -> str:
    """Repite en el worktree la prueba de «demostrado»: "" si pasa; si no, el motivo."""
    orden = orden_prueba(texto, wt)
    if orden is None:
        return "no ha dado una `PRUEBA:` que se pueda repetir" + (f" (`{texto[:120]}`)" if texto else "")
    env = {k: v for k, v in os.environ.items() if not re.search(r"TOKEN|SECRET|KEY|PASS", k, re.I)}
    try:
        with tempfile.TemporaryDirectory(prefix="prueba-") as cache:  # sin __pycache__ en el worktree
            r = subprocess.run(orden, cwd=wt, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=600, stdin=subprocess.DEVNULL, env={**env, "PYTHONPYCACHEPREFIX": cache})
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"su prueba `{texto[:120]}` no se pudo repetir ({str(e)[:120]})"
    return "" if r.returncode == 0 else f"su prueba `{texto[:120]}` falla al repetirla (código {r.returncode})"


def prompt(p, C, f, diag: dict, causa: str, evidencia: str, datos: dict) -> str:
    """Prompt del desatascador desde plantillas/desatascador.md (datos del fallo, sin secretos)."""
    opciones = "\n".join(f"- {o.get('titulo')}: {o.get('como')}" for o in diag.get("opciones") or [])
    return string.Template(PLANTILLA.read_text(encoding="utf-8")).safe_substitute(
        numero=f["issue"], titulo=C.publicable(datos.get("titulo") or ""), caso=diag.get("caso") or "otro",
        causa=C.publicable(causa), explicacion=C.publicable(diag.get("explicacion") or ""),
        evidencia=recortar(C.publicable(evidencia or "")), objetivo=C.publicable(datos.get("objetivo") or ""),
        archivos="\n".join(f"- {a}" for a in datos.get("archivos") or []) or "- (ninguno)", opciones=opciones
    ) + PIDE_PRUEBA


def nivel_2(p, C, con, f, diag: dict, causa: str, evidencia: str) -> str:
    """Lanza una sesión del desatascador para la pausa de `f`. Devuelve qué pasó (para el log y las pruebas)."""
    n, estado = f["issue"], C.ESTADO
    firma = (diag.get("intento") or {}).get("firma") or C.D.firma_fallo(diag)
    if Path(C.STOP_PATH).exists():
        return "parado"
    lim, previo = config(p.cfg), leer(estado).get(f"issue-{n}") or {}
    if firma in (previo.get("firmas") or []):
        log(f"#{n}: desatascador: ya hubo una sesión con esta misma firma; no lanzo otra")
        return nivel_3(p, C, n, firma, "el desatascador ya lo intentó con este mismo fallo y ha vuelto a pasar")
    if (previo.get("sesiones") or 0) >= lim["max_sesiones"]:
        return nivel_3(p, C, n, firma, f"la tarea ya gastó sus {lim['max_sesiones']} sesiones del desatascador")
    wt = Path(f["worktree"]) if f["worktree"] else None
    if wt is None or not wt.is_dir():
        return nivel_3(p, C, n, firma, "no queda worktree donde trabajar")
    issue = p.gh.issue(n)
    datos = {**C.parsear_issue(issue.get("body") or ""), "titulo": issue.get("title") or ""}
    kb = C.kb_archivos(wt, datos["archivos"])
    motor, porque = elegir_motor(p.cfg, lambda m: C.CUOTAS.motor_sin_cuota(estado, m, time.time()), kb,
                                 C.max_kb_agente)
    if motor is None:
        if porque == "esperar":
            anotar(estado, n, espera={"firma": firma, "causa": causa, "caso": diag.get("caso"),
                                      "evidencia": recortar(evidencia or ""), "pausa": _pausa(C, f),
                                      "opciones": [{k: o.get(k) for k in ("titulo", "como", "recomendada", "accion")}
                                                   for o in diag.get("opciones") or []]})  # para el reintento
            log(f"#{n}: desatascador: ningún motor con cuota; espero a que vuelva alguno")
            return "esperar"
        return nivel_3(p, C, n, firma, "no hay ningún agente desatascador activo (claude, codex ni local-plus)")
    anotar(estado, n, firmas=[*(previo.get("firmas") or []), firma], sesiones=(previo.get("sesiones") or 0) + 1,
           espera=None)
    log(f"#{n}: desatascador: sesión con '{motor}' (nivel 2)")
    previa = foto(p, wt)  # por si hace commits o hay que deshacer la sesión
    try:
        r, _ = C.invocar_agente(dict(p.cfg, timeout_agente_s=min(p.cfg.get("timeout_agente_s") or lim["timeout_s"],
                                                                  lim["timeout_s"])),
                                motor, wt, prompt(p, C, f, diag, causa, evidencia, datos),
                                C.ESTADO / "prompts" / f"issue-{n}-desatascador.md", cocina=(n, "desatascador"))
    except Exception as e:  # noqa: BLE001 — incluye FueraDelWorktree (ya deshecho por el vigía)
        return nivel_3(p, C, n, firma, f"la sesión de `{motor}` falló: {C.publicable(str(e))[:300]}")
    que, explicacion = resultado(r.stdout or "")
    if r.returncode != 0 or getattr(r, "timeout", False):
        que = None
    return aplicar(p, C, con, f, diag, firma, motor, que, explicacion, wt, datos, previa, prueba(r.stdout or ""))


def aplicar(p, C, con, f, diag, firma, motor, que, explicacion, wt: Path, datos: dict, previa=None,
            orden: str = "") -> str:
    """Comprueba los permisos de lo que hizo la sesión y reanuda la tarea (o pasa al nivel 3)."""
    previa = previa or ("HEAD", "", {})
    n, antes = f["issue"], previa[0]
    todos = p.cambios(wt, antes)
    basura = [c for c in todos if "__pycache__/" in c]  # restos de compilar al comprobar: nunca se confirman
    cambiados = [c for c in todos if c not in basura]
    fuera = [c for c in cambiados if not any(fnmatch.fnmatchcase(c, pat) for pat in datos["archivos"])]
    if fuera or (cambiados and que != "arreglado"):
        deshacer(p, wt, previa)
        motivo = (f"`{motor}` tocó archivos fuera de los permitidos ({', '.join(fuera[:5])}); deshecho" if fuera
                  else f"`{motor}` cambió archivos sin dar el fallo por arreglado; deshecho")
        return nivel_3(p, C, n, firma, motivo)
    acc = None
    if que == "arreglado" and cambiados:
        # Índice = `antes`: solo entra lo comprobado (ni basura ni cambios prohibidos que dejara preparados)
        p.git.run("reset", "-q", antes, cwd=wt, comprobar=False)
        p.git.run("add", "-A", "--", *cambiados, cwd=wt)
        p.git.run("commit", "-m", f"Issue #{n}: desatascador ({motor})\n\nAgente-IA: {motor}", cwd=wt,
                  comprobar=False)
        acc = {"desde": "ci" if diag.get("caso") == "ci-rojo" else None, "aceptar": False}
    elif que == "demostrado" and explicacion.strip() and any(
            (o.get("accion") or {}).get("tipo") == "aceptar" for o in diag["opciones"]):
        fallo = comprobar_prueba(orden, wt)  # #293: solo se acepta si su prueba, repetida aquí, pasa
        if fallo:
            return nivel_3(p, C, n, firma, f"`{motor}` dice que el fallo no es real, pero {fallo}")
        acc = {"desde": None, "aceptar": True}
    if acc is None:
        return nivel_3(p, C, n, firma, f"`{motor}` no ha podido desatascarla"
                       + (f": {C.publicable(explicacion)}" if explicacion else ""))
    try:
        desbloquear = p.cola.desbloquear if p.cola.nombre == "tablero" else None
        C.reanudar_tarea(con, p.repo, n, desde=acc["desde"], aceptar=acc["aceptar"], automatico=True,
                         desbloquear=desbloquear)
    except Exception as e:  # noqa: BLE001
        return nivel_3(p, C, n, firma, f"no pude reanudarla tras el desatascador: {C.publicable(str(e))[:300]}")
    C.D.recordar(C.ESTADO, f"issue-{n}", None)
    if acc["aceptar"]:
        hecho = "ha demostrado que el hallazgo no es real: se acepta la revisión"
    else:
        hecho = "ha corregido " + ", ".join(f"`{c}`" for c in cambiados[:6]) + (
            " y la tarea vuelve a la CI" if acc["desde"] == "ci" else "")
    p.gh.comentar(n, f"{CABECERA}\n\n✅ `{motor}` {hecho}."
                  + (f"\n\n{C.publicable(explicacion)}" if explicacion else "")
                  + (f"\n\nPrueba repetida por el coordinador: `{C.publicable(orden)}`" if acc["aceptar"] else ""))
    log(f"#{n}: desatascador: {que}; tarea reanudada")
    return que


def nivel_3(p, C, n: int, firma: str, motivo: str) -> str:
    """Aviso a Óscar de un error no controlado (una vez por firma): comentario con mención y notificación."""
    t = leer(C.ESTADO).get(f"issue-{n}") or {}
    if t.get("aviso_n3") == firma:
        return "nivel_3"
    anotar(C.ESTADO, n, aviso_n3=firma)
    quien = C.D.mencion(p.cfg)
    texto = (f"{CABECERA_N3}" + (f" · {quien}" if quien else "") + f"\n\nNo he podido desatascar la tarea: {motivo}. "
             "Sigue en pausa: elige una opción del último aviso o reanúdala cuando lo hayas mirado.")
    try:
        p.gh.comentar(n, texto)
    except Exception as e:  # noqa: BLE001
        log(f"#{n}: no pude publicar el aviso de nivel 3 ({str(e)[:160]})")
    C.D.notificar(f"#{n}: error no controlado", motivo, p.cfg)
    log(f"#{n}: nivel 3: {motivo}")
    return "nivel_3"


def _pausa(C, f) -> list:
    """Marca de la pausa (causa de la fila e inicio de la pausa): distingue una pausa de la siguiente."""
    leer_pausa = getattr(C.D, "leer_pausa", None)
    return [f["causa"] if "causa" in f.keys() else None,
            (leer_pausa(C.ESTADO, f["issue"]) or {}).get("desde") if leer_pausa else None]


def reintentar_esperas(p, C, con) -> list[int]:
    """Al empezar el ciclo: las tareas cuyo desatascador esperaba cuota lo lanzan si ya hay motor."""
    hechas = []
    if not C.A.desbloqueo_activo(C.PD / "config.json", C.STOP_PATH):
        return hechas
    for clave, t in leer(C.ESTADO).items():
        esp = t.get("espera") if isinstance(t, dict) else None
        f = C.obtener(con, p.repo, int(clave.split("-")[1])) if esp and clave.startswith("issue-") else None
        # Sin «pausa» u «opciones» (esperas antiguas) no se sabe si es la misma pausa: caduca
        if (not f or f["estado"] != "bloqueada" or "opciones" not in esp or "pausa" not in esp
                or esp["pausa"] != _pausa(C, f)):
            if esp and clave.startswith("issue-"):  # ya no está en esa pausa (o es otra): la espera caduca
                anotar(C.ESTADO, int(clave.split("-")[1]), espera=None)
            continue
        ev = esp.get("evidencia") or ""
        diag = C.D.diagnosticar(esp.get("causa") or "", f["issue"], ev)
        diag["intento"] = {"firma": esp.get("firma")}
        diag["opciones"] = esp["opciones"]  # las de esa misma pausa, nunca mezcladas con las actuales
        if nivel_2(p, C, con, f, diag, esp.get("causa") or "", ev) != "esperar":
            hechas.append(f["issue"])
    return hechas
