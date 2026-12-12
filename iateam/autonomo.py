"""Gestión automática de la cola y de las opciones recomendadas en las pausas."""
from __future__ import annotations

import json
from pathlib import Path

from iateam.sistema import log

CLAVE = "autonomo"
MAX_A_LA_VEZ = (1, 2, 3, 4, 5)
DEFECTO = {"activo": False, "max_a_la_vez": 1}
EPICAS = ("épica", "epica", "epic")
CABECERA_PAUSA = "**⭐ Gestión automática**"
AVISO_NIVEL_2 = "Pendiente de desbloqueo de nivel 2: se ha repetido el mismo fallo."


def opcion_pausa(diag: dict) -> int | None:
    """Número de la opción recomendada si el nivel 1 puede aplicarla."""
    intento = diag.get("intento") or {}
    if not intento.get("firma") or intento.get("mismo"):
        return None
    for n, opcion in enumerate(diag["opciones"], 1):
        if opcion.get("recomendada"):
            return n if (opcion.get("accion") or {}).get("tipo") in ("reanudar", "aceptar") else None
    return None


def desbloqueo_activo(ruta_cfg: Path, parar: Path) -> bool:
    return not parar.exists() and leer(ruta_cfg)["activo"]


def normalizar(valor) -> dict:
    """`autonomo` con valores válidos; ante cualquier duda queda apagado (solo `true` lo enciende)."""
    v = valor if isinstance(valor, dict) else {}
    n = v.get("max_a_la_vez")
    ok = isinstance(n, int) and not isinstance(n, bool) and n in MAX_A_LA_VEZ
    return {"activo": v.get("activo") is True, "max_a_la_vez": n if ok else DEFECTO["max_a_la_vez"]}


def leer(ruta: Path) -> dict:
    """Lee `autonomo` del config.json en este momento; si no se puede leer, apagado (nunca mueve a ciegas)."""
    try:
        return normalizar(json.loads(Path(ruta).read_text(encoding="utf-8")).get(CLAVE))
    except (OSError, ValueError, AttributeError):
        return dict(DEFECTO)


def es_epica(it: dict) -> bool:
    """Épica: etiqueta «épica»/«epic» o título que empieza así. Se reparte en tarjetas propias, no se trabaja."""
    etiquetas = {str(e).strip().lower() for e in it.get("etiquetas") or []}
    titulo = (it.get("titulo") or "").strip().lower()
    return bool(etiquetas & set(EPICAS)) or titulo.startswith(EPICAS)


def ocupadas(items: list[dict], repo: str, T) -> int:
    """Tarjetas abiertas del repo en To Do o Doing (también bloqueadas); las madres divididas no cuentan."""
    return sum(1 for it in items if it["repo"].lower() == repo.lower() and it["abierta"]
               and it["estado"] in (T.TODO, T.DOING) and not T.es_madre(it))


def agente_de(it: dict, agentes: dict, T) -> str:
    """Agente de la tarjeta: su etiqueta (si solo hay una de agente) o la sección «Agente» del cuerpo."""
    etq = set(it.get("etiquetas") or [])
    c = [n for n, a in agentes.items() if isinstance(a, dict) and a.get("etiqueta") in etq]
    return c[0] if len(c) == 1 else T.datos_cuerpo(it.get("cuerpo") or "")["agente"]


def fuera_lista(dep_lista, d: int) -> bool:
    """¿Está lista (cerrada) la dependencia #d que no figura en el tablero? Si no se sabe, no."""
    try:
        return bool(dep_lista(d))
    except Exception:  # noqa: BLE001 — sin respuesta, la tarjeta espera
        return False


def motivo(it: dict, por_clave: dict, T, agentes: dict, autorizados, sin_cuota,
           dep_lista=lambda _n: False) -> str | None:
    """Por qué esta tarjeta de Planning no puede pasar a To Do; None si puede."""
    if T.es_madre(it):
        return "tarea madre dividida: la hacen sus subtareas"
    if es_epica(it):
        return "épica: se reparte en tarjetas propias"
    if it.get("bloqueo"):
        return "tiene Bloqueo"
    if (it.get("autor") or "").lower() not in {a.lower() for a in autorizados or []}:
        return "autor no autorizado"
    for d in T.datos_cuerpo(it.get("cuerpo") or "")["dependencias"]:
        dep = por_clave.get((it["repo"].lower(), d))
        if dep and dep["abierta"] and dep["estado"] not in (T.DONE, T.PRO):
            return f"espera dependencia #{d} (en {dep['estado'] or 'sin estado'})"
        if dep is None and not fuera_lista(dep_lista, d):
            return f"espera dependencia #{d} (fuera del tablero y sin cerrar)"
    agente = agente_de(it, agentes, T)
    ag = agentes.get(agente)
    if isinstance(ag, dict) and not ag.get("activo", True):
        return f"su agente {agente} no está activo"
    if agente and sin_cuota(agente):
        return f"su motor {agente} está sin cuota"
    return None


def elegir(items: list[dict], repo: str, auto: dict, T, agentes: dict, autorizados,
           sin_cuota=lambda _a: False, dep_lista=lambda _n: False) -> tuple[list[dict], dict[int, str]]:
    """(tarjetas a mover en orden, {n: motivo de espera}). Orden: prioridad, antigüedad y número, como la cola.
    `dep_lista(n)` dice si una dependencia que no está en el tablero ya está cerrada."""
    if not auto.get("activo"):
        return [], {}
    por_clave = {(it["repo"].lower(), it["numero"]): it for it in items}
    planning = sorted((it for it in items if it["repo"].lower() == repo.lower() and it["abierta"]
                       and it["estado"] == T.PLANNING),
                      key=lambda it: (T.rango_prioridad(it.get("prioridad")), it.get("creada") or "", it["numero"]))
    hueco = max(0, auto["max_a_la_vez"] - ocupadas(items, repo, T))
    elegidas, esperas = [], {}
    for it in planning:
        m = motivo(it, por_clave, T, agentes, autorizados, sin_cuota, dep_lista)
        if m is None and len(elegidas) >= hueco:
            m = f"sin hueco ({auto['max_a_la_vez']} a la vez)"
        if m:
            esperas[it["numero"]] = m
        else:
            elegidas.append(it)
    return elegidas, esperas


def cerrada_en_github(gh):
    """Comprueba en GitHub si una issue fuera del tablero está cerrada (lo que pide `elegir` como `dep_lista`)."""
    return lambda n: gh.issue(n).get("state") == "CLOSED"


def paso(cfg: dict, cola, ruta_cfg: Path, parar: Path, T, sin_cuota, resumen: dict) -> list[int]:
    """Una pasada: mueve a To Do lo elegido, de una en una. Antes de cada movimiento relee el interruptor y la
    señal de parada, así «Parar ya» corta a la primera."""
    auto = leer(ruta_cfg)
    if not auto["activo"] or cola.nombre != "tablero":
        return []
    elegidas, _ = elegir(cola.items, cfg["repo"], auto, T, cfg.get("agentes") or {},
                         cfg.get("autores_autorizados") or [], sin_cuota, cerrada_en_github(cola.gh))
    movidas: list[int] = []
    for it in elegidas:
        if Path(parar).exists() or not leer(ruta_cfg)["activo"]:
            log("Gestión automática: parada; no paso más tarjetas de Planning a To Do")
            break
        try:
            cola.t.mover(it["item_id"], T.TODO)
        except Exception as e:  # noqa: BLE001 — se reintenta en la pasada siguiente
            log(f"#{it['numero']}: Gestión automática: no pude pasarla a To Do ({str(e)[:160]})")
            break
        it["estado"] = T.TODO
        movidas.append(it["numero"])
        log(f"#{it['numero']}: Gestión automática: de Planning a To Do")
    if movidas:
        resumen.setdefault("auto_a_todo", []).extend(movidas)
    return movidas


def guardar_panel(E, nombre: str, d: dict, cache: dict | None = None) -> tuple[dict, int]:
    """POST /api/proyecto/<n>/autonomo: {activo, max_a_la_vez} o {parar: true} («Parar ya»). `E` es equipo.py."""
    actual = normalizar(E.cfg_proyecto(nombre).get(CLAVE))
    if d.get("parar") is True:
        nuevo = {**actual, "activo": False}
    else:
        activo, n = d.get("activo", actual["activo"]), d.get("max_a_la_vez", actual["max_a_la_vez"])
        if not isinstance(activo, bool):
            return {"ok": False, "error": "«activo» debe ser true o false"}, 400
        if isinstance(n, bool) or not isinstance(n, int) or n not in MAX_A_LA_VEZ:
            return {"ok": False, "error": f"«max_a_la_vez» debe ser uno de {list(MAX_A_LA_VEZ)}"}, 400
        nuevo = {"activo": activo, "max_a_la_vez": n}
    try:
        E.guardar_cfg_proyecto(nombre, {CLAVE: nuevo})
    except (OSError, ValueError) as e:
        return {"ok": False, "error": f"No pude guardar config.json: {str(e)[:200]}"}, 500
    if cache is not None:
        cache.clear()
    texto = (f"activa, hasta {nuevo['max_a_la_vez']} tarea(s) a la vez" if nuevo["activo"]
             else "apagada: no se mueve nada de Planning")
    return {"ok": True, **nuevo, "mensaje": f"Gestión automática de {nombre}: {texto}."}, 200
