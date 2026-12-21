"""Gestión automática de la cola y de las opciones recomendadas en las pausas."""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing, suppress
import re
import time
from datetime import date, datetime
from pathlib import Path
from threading import Lock

from iateam import motor_local as ML
from iateam.sistema import _paginas_json, log

CLAVE = "autonomo"
MAX_A_LA_VEZ = (1, 2, 3, 4, 5)
DEFECTO = {"activo": False, "max_a_la_vez": 1}
EPICAS = ("épica", "epica", "epic")
ORIGEN_AUTO = "origen:auto"
MAX_PREVENCIONES_DIA = 3
_lock_prevencion = Lock()
CABECERA_PAUSA = "**⭐ Gestión automática**"
INTEGRACIONES_DIA = "max_integraciones_dia"
DEFECTO_INTEGRACIONES = 3
RUTAS_A_MANO = (".github/workflows/",)
AVISO_NIVEL_2 ="Pendiente de desbloqueo de nivel 2: se ha repetido el mismo fallo."
AVISO_ACEPTAR = "Pendiente de desbloqueo de nivel 2: aceptar el código con hallazgos pendientes no lo decido solo."
NECESITA_OSCAR = "Necesita a Óscar"
MANTENIMIENTO, SIN_COMPLETAR = "mantenimiento", "_A completar por el TL._"
# #331: pausas que reanudar no arregla (las corrige Óscar en la issue) y freno por firma
CAUSAS_DE_OSCAR = ("etiqueta de agente", "autor no autorizado")
REANUDADAS = "autonomo-reanudadas.json"
MAX_REANUDAR = 2
VENTANA_S = 30 * 60
MAX_POR_TAREA = 3
FRENO_S = 24 * 3600
_lock_reanudar = Lock()
_disco_avisado: set[str] = set()  # #471: proyectos ya avisados de disco lleno


def _recomendada(diag: dict) -> str | None:
    """Tipo de acción de la opción recomendada."""
    rec = next((o for o in diag.get("opciones") or [] if o.get("recomendada")), None)
    return (rec.get("accion") or {}).get("tipo") if rec else None


def necesita_oscar(diag: dict) -> bool:
    """La causa la arregla Óscar en la issue (p. ej. sin etiqueta de agente): reanudar solo repite el bloqueo."""
    causa = str(diag.get("causa") or "").lower()
    return any(c in causa for c in CAUSAS_DE_OSCAR)


def opcion_pausa(diag: dict, veces: int = 0) -> int | None:
    """Número de la opción recomendada si el nivel 1 puede aplicarla (#293: nunca «aceptar»).
    `veces`: reanudaciones automáticas previas con esta firma; desde MAX_REANUDAR, ninguna más (#331)."""
    intento = diag.get("intento") or {}
    if (not intento.get("firma") or intento.get("mismo") or _recomendada(diag) != "reanudar"
            or necesita_oscar(diag) or veces >= MAX_REANUDAR):
        return None
    return next(n for n, o in enumerate(diag["opciones"], 1) if o.get("recomendada"))


def reanudar_sola(diag: dict, estado: Path, numero: int, comentar, mencion: str = "") -> int | None:
    """A2 con freno (#331): la opción a aplicar, o None. Si no reanuda por necesitar a Óscar o por haber
    reanudado ya MAX_REANUDAR veces con la misma firma, se lo dice una vez en la issue con `comentar(texto)`."""
    firma = (diag.get("intento") or {}).get("firma")
    if not firma or (opcion_pausa(diag) is None and not necesita_oscar(diag)):
        return None
    ruta, ahora = Path(estado) / REANUDADAS, time.time()
    with _lock_reanudar:
        try:
            d = json.loads(ruta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        d = {k: v for k, v in (d if isinstance(d, dict) else {}).items()
             if isinstance(v, dict) and ahora - (v.get("desde") or 0) < FRENO_S}
        tarea = d.setdefault(f"tarea:{numero}", {"desde": ahora})
        recientes = [t for t in tarea.get("vueltas", []) if ahora - t < VENTANA_S]
        limite = len(recientes) >= MAX_POR_TAREA and not necesita_oscar(diag)
        e = tarea if limite else d.setdefault(f"{numero}:{firma}", {"desde": ahora, "veces": 0})
        opcion = None if limite else opcion_pausa(diag, e.get("veces") or 0)
        if opcion:
            tarea.update(desde=ahora, vueltas=recientes + [ahora], avisado=False)
            e["veces"] = (e.get("veces") or 0) + 1
        elif e.get("avisado"):
            return None
        else:
            e["avisado"] = True
        try:
            ruta.parent.mkdir(parents=True, exist_ok=True)
            ruta.with_suffix(".tmp").write_text(json.dumps(d), encoding="utf-8")
            ruta.with_suffix(".tmp").replace(ruta)
        except OSError as ex:  # sin el contador guardado no se reanuda: el freno manda
            log(f"#{numero}: Gestión automática: no pude guardar {REANUDADAS} ({str(ex)[:160]})")
            return None
    if opcion:
        return opcion
    motivo_txt = ("esta pausa no se arregla reanudando: hay que corregir la issue (p. ej. dejarle una sola "
                  "etiqueta de agente)" if necesita_oscar(diag) else
                  "ya la reanudé 3 veces en los últimos 30 minutos" if limite else
                  f"ya la reanudé {MAX_REANUDAR} veces y vuelve a fallar igual")
    try:
        comentar(f"{CABECERA_PAUSA} · {NECESITA_OSCAR}{(' · ' + mencion) if mencion else ''}\n\n"
                 f"#{numero}: {motivo_txt}. No la reanudo sola; sigue en pausa hasta que la revises.")
    except Exception as ex:  # noqa: BLE001 — el aviso no cambia la decisión: no se reanuda
        log(f"#{numero}: Gestión automática: no pude avisar en la issue ({str(ex)[:160]})")
    return None


def pide_nivel_2(diag: dict) -> bool:
    """El nivel 1 no basta: mismo fallo repetido o la recomendada es aceptar el código (#293)."""
    return bool((diag.get("intento") or {}).get("mismo")) or _recomendada(diag) == "aceptar"


def texto_nivel_2(diag: dict) -> str:
    return AVISO_NIVEL_2 if (diag.get("intento") or {}).get("mismo") else AVISO_ACEPTAR


def aceptada_con_pendientes(tiempos: dict) -> bool:
    """Revisión aceptada sin aprobación de los revisores (hallazgos pendientes): la integra Óscar."""
    return bool((tiempos.get("revision") or {}).get("aceptada"))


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
    etiquetas = set(it.get("etiquetas") or [])
    if ORIGEN_AUTO in etiquetas:
        return "prevención automática pendiente de concretar"
    cuerpo = it.get("cuerpo") or ""
    if MANTENIMIENTO in etiquetas and (SIN_COMPLETAR in cuerpo or not T.datos_cuerpo(cuerpo)["archivos"]):
        return "propuesta de mantenimiento sin completar"
    # #331: el coordinador la bloquearía nada más cogerla (como la #320)
    if sum(isinstance(a, dict) and a.get("etiqueta") in etiquetas for a in agentes.values()) != 1:
        return "sin una sola etiqueta de agente"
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


def frenar_por_disco(ruta: Path, resumen: dict) -> bool:
    """#471: con el disco bajo el umbral de alerta no se lanza nada nuevo; se avisa una vez hasta que se libere."""
    if not ML.disco_lleno(ruta):
        _disco_avisado.discard(str(ruta))
        return False
    resumen["disco_lleno"] = True
    if str(ruta) not in _disco_avisado:
        _disco_avisado.add(str(ruta))
        log(f"Disco: menos de {ML.UMBRALES['disco'][1]} GB libres; no lanzo tareas nuevas ni paso nada a To Do")
    return True


class _SinNuevas:
    """#491: `candidatos` con el disco lleno: lee el tablero (items al día) y no ofrece nada nuevo."""

    def __init__(self, leer, ruta: Path):
        self.leer, self.ruta = leer, ruta

    def __call__(self):
        lista = self.leer()  # se comprueba en cada lectura: al liberar espacio vuelve a ofrecer sin reiniciar
        return lista if not frenar_por_disco(self.ruta, {}) else []


def frenar_lanzamientos(p, ruta: Path) -> bool:
    """#471: con el disco lleno la cola de To Do no ofrece nada; una sola envoltura, que se quita al liberar."""
    leer = p.cola.candidatos
    leer = leer.leer if isinstance(leer, _SinNuevas) else leer
    frena = frenar_por_disco(ruta, {})
    if frena or isinstance(p.cola.candidatos, _SinNuevas):
        p.cola.candidatos = _SinNuevas(leer, ruta) if frena else leer
    return frena


def paso(cfg: dict, cola, ruta_cfg: Path, parar: Path, T, sin_cuota, resumen: dict) -> list[int]:
    """Una pasada: mueve a To Do lo elegido, de una en una. Antes de cada movimiento relee el interruptor y la
    señal de parada, así «Parar ya» corta a la primera."""
    auto = leer(ruta_cfg)
    if not auto["activo"] or cola.nombre != "tablero" or frenar_por_disco(Path(ruta_cfg).parent, resumen):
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


def max_integraciones(ruta: Path) -> int:
    """`autonomo.max_integraciones_dia` (0 a 50; por defecto 3). 0 apaga la integración automática."""
    try:
        v = (json.loads(Path(ruta).read_text(encoding="utf-8")).get(CLAVE) or {}).get(INTEGRACIONES_DIA)
    except (OSError, ValueError, AttributeError):
        return 0
    return v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 50 else DEFECTO_INTEGRACIONES


def toca_a_mano(archivos) -> list[str]:
    """Archivos de la PR que solo integra Óscar (los workflows de GitHub)."""
    return [a for a in archivos or [] if str(a).replace("\\", "/").startswith(RUTAS_A_MANO)]


def motivo_integrar(it: dict, pr: dict | None, cfg: dict, por_clave: dict | None = None, T=None,
                    dep_lista=lambda _n: False, pendientes: bool = False, con_pr=()) -> str | None:
    """Por qué esta tarjeta de Review no se integra sola; None si cumple todo. Lo que pide a Óscar va primero.
    `con_pr`: issues con PR abierta; una dependencia así espera aunque su issue esté cerrada (#275)."""
    if pr and pendientes:
        return "se aceptó con hallazgos bloqueantes pendientes"
    if pr and toca_a_mano(pr.get("archivos")):
        return f"toca {', '.join(toca_a_mano(pr.get('archivos'))[:3])}"
    ci_ok = ("verde",) if (cfg.get("ci") or {}).get("checks") else ("verde", "sin_ci")
    if it.get("bloqueo"):
        return "tiene Bloqueo"
    if (it.get("autor") or "").lower() not in {a.lower() for a in cfg.get("autores_autorizados") or []}:
        return "autor no autorizado"
    if not pr or pr.get("borrador") or pr.get("conflicto") or pr.get("ci") not in ci_ok:
        return "PR sin abrir, en borrador, con conflictos o sin CI en verde"
    for d in (T.datos_cuerpo(it.get("cuerpo") or "")["dependencias"] if T else []):
        dep = (por_clave or {}).get((it["repo"].lower(), d))
        if dep and (dep["abierta"] or d in con_pr) and dep["estado"] not in (T.DONE, T.PRO):
            return f"espera dependencia #{d} (en {dep['estado'] or 'sin estado'})"
        if dep is None and not fuera_lista(dep_lista, d):
            return f"espera dependencia #{d} (fuera del tablero y sin cerrar)"
    return None


def _cuenta(ruta: Path, hoy: str) -> dict:
    """Lee el cupo y los avisos diarios, además de los avisos de integración manual."""
    try:
        d = json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    n = d.get("n") if d.get("fecha") == hoy and isinstance(d.get("n"), int) else 0
    avisos_tope = d.get("avisos_tope") if d.get("fecha") == hoy else None
    return {"fecha": hoy, "n": n, "avisadas": list(d.get("avisadas") or [])[-200:],
            "avisos_tope": avisos_tope[-200:] if isinstance(avisos_tope, list) else []}


def topes_hoy(proyecto: Path) -> set[str]:
    """PR aplazadas por el coordinador mientras siga agotado el cupo de hoy."""
    ruta = proyecto / "config.json"
    if not leer(ruta)["activo"] or not (tope := max_integraciones(ruta)):
        return set()
    cuenta = _cuenta(proyecto / "estado" / "integraciones.json", time.strftime("%Y-%m-%d"))
    return set(cuenta["avisos_tope"]) if cuenta["n"] >= tope else set()


def _guardar_cuenta(ruta: Path, d: dict) -> bool:
    try:
        Path(ruta).parent.mkdir(parents=True, exist_ok=True)
        Path(ruta).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        return True
    except OSError as e:
        log(f"Gestión automática: no pude guardar {Path(ruta).name} ({e})")
        return False


def _avisar_a_mano(cola, it: dict, pr: dict, motivo_txt: str, cuenta: dict, mencion: str) -> None:
    """Comenta una vez en la issue por qué su PR se queda en Testing / Review."""
    clave = f"{it['repo'].lower()}#{pr['pr']}"
    if clave in cuenta["avisadas"]:
        return
    try:
        cola.gh.comentar(it["numero"], f"{CABECERA_PAUSA} · {NECESITA_OSCAR}{(' · ' + mencion) if mencion else ''}"
                         f"\n\nLa PR #{pr['pr']} "
                         f"{motivo_txt}: no la integro sola. Se queda en Testing / Review para que la integres a mano.")
        cuenta["avisadas"].append(clave)
    except Exception as e:  # noqa: BLE001 — se reintenta en la pasada siguiente
        log(f"#{it['numero']}: Gestión automática: no pude avisar en la issue ({str(e)[:160]})")


def integrar(cfg: dict, cola, ruta_cfg: Path, parar: Path, T, ordenar, ruta_cuenta: Path, resumen: dict,
             pedir_actualizacion, hoy: str, mencion: str = "", pendientes=lambda _n: False, al_integrar=lambda _n: None) -> list[int]:
    """A4 (#244): integra las PR de Review que cumplen todo, en el orden de integración y hasta el tope diario;
    la tarjeta pasa a Done y, si se integró alguna, se pide la actualización del equipo. `ordenar(items)` es
    `orden_integracion.consultar`; `pendientes(n)`: su revisión se aceptó con hallazgos (#293)."""
    tope = max_integraciones(ruta_cfg)
    if not leer(ruta_cfg)["activo"] or cola.nombre != "tablero" or tope == 0:
        return []
    repo = cfg["repo"].lower()
    review = {it["numero"]: it for it in cola.items if it["repo"].lower() == repo and it["abierta"]
              and it["estado"] == T.REVIEW and not T.es_madre(it)}
    if not review:
        return []
    orden = ordenar(cola.items)
    prs = dict(T.prs_abiertas(cfg["repo"], cfg["gh_bin"], requeridos=T.checks_por_repo(cfg).get(repo)))
    cuenta, integradas = _cuenta(ruta_cuenta, hoy), []
    por_clave = {(it["repo"].lower(), it["numero"]): it for it in cola.items}
    for e in orden:
        it = review.get(e["numero"]) if e["repo"].lower() == repo else None
        if it is None:
            continue
        pr = prs.get(it["numero"])
        # El orden puede quedar desactualizado si se cierra o sustituye la PR.
        if not pr or pr["pr"] != e["pr"]:
            continue
        pend = pendientes(it["numero"])
        m = motivo_integrar(it, pr, cfg, por_clave, T, cerrada_en_github(cola.gh), pend, prs)
        if m and (pend or m.startswith("toca ")):
            resumen.setdefault("auto_pendientes" if pend else "auto_a_mano", []).append(it["numero"])
            _avisar_a_mano(cola, it, pr, m, cuenta, mencion)
        if m or e.get("conflicto"):
            continue
        if cuenta["n"] >= tope:
            clave = f"{repo}#{pr['pr']}"
            if clave not in cuenta["avisos_tope"]:
                log(f"Gestión automática: tope de {tope} integraciones hoy; #{it['numero']} espera a mañana")
                cuenta["avisos_tope"].append(clave)
                del cuenta["avisos_tope"][:-200]
            resumen.setdefault("auto_tope_integraciones", []).append(it["numero"])
            continue
        if Path(parar).exists() or not leer(ruta_cfg)["activo"]:
            log("Gestión automática: parada; no integro más PR")
            break
        cuenta["n"] += 1  # reserva el cupo en disco antes de fusionar: sin guardarlo, no se integra
        if not _guardar_cuenta(ruta_cuenta, cuenta):
            cuenta["n"] -= 1
            log("Gestión automática: sin la cuenta diaria guardada no integro más PR")
            break
        try:  # se fusiona la misma PR cuyo CI, borrador y archivos se validaron
            cola.gh.run("pr", "merge", str(pr["pr"]), "--repo", cfg["repo"], "--merge")
        except Exception as ex:  # noqa: BLE001 — se reintenta en la pasada siguiente
            cuenta["n"] -= 1
            _guardar_cuenta(ruta_cuenta, cuenta)
            log(f"#{it['numero']}: Gestión automática: no pude integrar la PR #{pr['pr']} ({str(ex)[:160]})")
            continue
        al_integrar(it["numero"])
        integradas.append(it["numero"])
        prs.pop(it["numero"], None)
        log(f"#{it['numero']}: Gestión automática: PR #{pr['pr']} integrada ({cuenta['n']}/{tope} hoy)")
        try:
            cola.t.mover(it["item_id"], T.DONE)
            it["estado"] = T.DONE
        except Exception as ex:  # noqa: BLE001 — tablero-pr.yml también la mueve al integrarse
            log(f"#{it['numero']}: Gestión automática: no pude pasarla a Done ({str(ex)[:160]})")
    _guardar_cuenta(ruta_cuenta, cuenta)
    if integradas:
        resumen.setdefault("auto_integradas", []).extend(integradas)
        pedir_actualizacion()
        log("Gestión automática: pido la actualización del equipo (coordinador y panel se reinician solos)")
    return integradas


def avisos_integracion(resumen: dict, huella) -> list[dict]:
    """Avisos del panel: PR que se quedan en Review por hallazgos aceptados, workflows o el tope diario."""
    salida = []
    for clave, texto in (("auto_pendientes", f"se aceptó con hallazgos pendientes: {NECESITA_OSCAR}"),
                         ("auto_a_mano", "toca .github/workflows/: intégrala a mano"),
                         ("auto_tope_integraciones", "espera: ya se alcanzó max_integraciones_dia")):
        ns = sorted(set(resumen.get(clave) or []))
        if ns:
            lista = ", ".join(f"#{n}" for n in ns)
            salida.append({"id": clave, "caso": "gestion-automatica", "nivel": "media", "opciones": [],
                           "texto": f"Gestión automática: {lista} en Testing / Review {texto}",
                           "huella": huella(clave, lista)})
    return salida



def _regla_prevencion(causa: str, evidencia: str) -> str:
    if "fuera de alcance" in causa:
        return "Revisa el diff antes de entregarlo y limita los cambios a los archivos permitidos."
    if "sin modificar" in causa:
        return "Comprueba que el diff incluye los cambios pedidos antes de dar la tarea por terminada."
    if causa.startswith("Pruebas fallidas"):
        return "Ejecuta el comando de prueba de la tarea y corrige los fallos antes de entregar el cambio."
    if causa.startswith("CI en rojo") and re.search(r"supera el tope de \d+", evidencia, re.I):
        return "Comprueba los topes de tamaño de los archivos modificados antes de entregar el cambio."
    return ""


def _tarjeta_prevencion(p, C, registro: Path, firma: str, numero: int, causa: str, resultado: str) -> None:
    try:
        fichas = json.loads(registro.read_text(encoding="utf-8"))
    except FileNotFoundError:
        fichas = {}
    hoy = date.today().isoformat()
    clave = f"{p.repo.lower()}:{firma}"
    marca = f"<!-- prevencion:{firma} -->"
    ficha = fichas.get(clave)

    def guardar():
        tmp = registro.with_suffix(".tmp")
        tmp.write_text(json.dumps(fichas, ensure_ascii=False), encoding="utf-8")
        tmp.replace(registro)

    def tope_alcanzado():
        compartido = C.PD == C.LAB
        return sum(x["fecha"] == hoy for k, x in fichas.items()
                   if not compartido or k.startswith(f"{p.repo.lower()}:")) >= MAX_PREVENCIONES_DIA

    repetida = ficha is not None
    if ficha is None:
        if tope_alcanzado():
            return
        ficha = fichas[clave] = {"fecha": hoy}
        guardar()
    gh = p.gh
    if "issue" not in ficha:
        existente = None
        if repetida:
            issues = _paginas_json(gh.run("api", f"repos/{p.repo}/issues?state=all&per_page=100", "--paginate"))
            existente = next((i["number"] for i in issues if "pull_request" not in i
                              and (i.get("body") or "").startswith(marca)), None)
        if existente is None:
            if ficha["fecha"] != hoy:
                if tope_alcanzado():
                    return
                ficha["fecha"] = hoy
                guardar()
            gh.run("label", "create", ORIGEN_AUTO, "--repo", p.repo, "--color", "d4c5f9", "--force")
            causa = C.publicable(causa)
            cuerpo = (f"{marca}\n\n### Objetivo\n\nEvitar que se repita el atasco de #{numero}.\n\n"
                      f"- Causa: {causa}\n- Resultado del desbloqueo: {resultado}\n\n"
                      "### Criterios de aceptación\n\nIdentificar la causa raíz y comprobar la medida preventiva.")
            titulo = f"Prevención de #{numero}: {' '.join(causa.split())}"[:120]
            existente = gh.crear_issue(titulo, ORIGEN_AUTO, cuerpo)
        ficha["issue"] = existente
        guardar()
    n = ficha["issue"]
    if not (ficha.get("colocada") or ficha.get("planning")):
        nodo = json.loads(gh.run("issue", "view", str(n), "--repo", p.repo, "--json", "id"))["id"]
        p.cola.t.mover(p.cola.t.anadir(nodo), C.T.BACKLOG)
        ficha["colocada"] = True
        guardar()
    elif repetida:
        gh.comentar(n, f"El mismo atasco se ha repetido en #{numero} (desbloqueo: {resultado}).")


def prevenir_atasco(p, C, f, firma: str, causa: str, evidencia: str, resultado: str) -> None:
    """Registra un atasco escalado y, cuando hay una regla verificable, enseña al agente de la tarea."""
    if resultado not in ("arreglado", "demostrado", "nivel_3", "reanudado"):
        return
    numero, agente = f["issue"], f["agente"]
    try:
        with _lock_prevencion:
            etiquetas = {e["name"] for e in p.gh.issue(numero).get("labels", [])}
            if ORIGEN_AUTO in etiquetas:
                return
            regla = _regla_prevencion(causa, evidencia) if resultado != "demostrado" else ""
            if regla and agente in p.cfg.get("agentes", {}) and re.fullmatch(r"[a-z0-9][a-z0-9_-]*", agente):
                try:
                    C.anadir_leccion(agente, regla, numero)
                except (OSError, ValueError) as e:
                    log(f"#{numero}: no pude guardar la lección preventiva ({str(e)[:160]})")
            if p.cola.nombre == "tablero":
                _tarjeta_prevencion(p, C, C.ESTADO / "prevenciones.json", firma, numero, causa, resultado)
    except Exception as e:  # noqa: BLE001 — la prevención no interrumpe el desbloqueo
        log(f"#{numero}: no pude registrar la prevención ({str(e)[:160]})")


def reintentar_desatascos(p, C, con) -> None:
    """Conserva el contexto anterior al reintento, que puede reanudar y cambiar la tarea."""
    if frenar_lanzamientos(p, C.PD) or not desbloqueo_activo(C.PD / "config.json", C.STOP_PATH):
        return
    esperas = C.DS.leer(C.ESTADO)
    for numero in C.DS.reintentar_esperas(p, C, con):
        clave = f"issue-{numero}"
        esp = esperas[clave]["espera"]
        actual = C.DS.leer(C.ESTADO)[clave]
        if actual == esperas[clave] and C.STOP_PATH.exists():
            continue
        f = C.obtener(con, p.repo, numero)
        if actual.get("espera"):
            C.DS.anotar(C.ESTADO, numero, espera=None)
        if f:
            tiempos = json.loads(dict(f).get("tiempos") or "{}")
            if actual.get("aviso_n3") == esp["firma"]:
                resultado = "nivel_3"
            elif (tiempos.get("revision") or {}).get("aceptar") == "autonomo":
                resultado = "demostrado"
            else:
                resultado = "arreglado"
            prevenir_atasco(p, C, f, esp["firma"], esp["causa"], esp["evidencia"], resultado)


def guardar_panel(E, nombre: str, d: dict, cache: dict | None = None) -> tuple[dict, int]:
    """POST /api/proyecto/<n>/autonomo: {activo, max_a_la_vez} o {parar: true} («Parar ya»). `E` es equipo.py."""
    crudo = E.cfg_proyecto(nombre).get(CLAVE)
    actual = normalizar(crudo)
    extra = {INTEGRACIONES_DIA: crudo[INTEGRACIONES_DIA]} if isinstance(crudo, dict) and INTEGRACIONES_DIA in crudo \
        else {}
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
        E.guardar_cfg_proyecto(nombre, {CLAVE: {**nuevo, **extra}})
    except (OSError, ValueError) as e:
        return {"ok": False, "error": f"No pude guardar config.json: {str(e)[:200]}"}, 500
    if cache is not None:
        cache.clear()
    texto = (f"activa, hasta {nuevo['max_a_la_vez']} tarea(s) a la vez" if nuevo["activo"]
             else "apagada: no se mueve nada de Planning")
    return {"ok": True, **nuevo, "mensaje": f"Gestión automática de {nombre}: {texto}."}, 200


def preparar_resumen(con: sqlite3.Connection) -> None:
    con.executescript("""
        CREATE TABLE IF NOT EXISTS actividad_diaria (
            fecha TEXT, tipo TEXT, repo TEXT, issue INTEGER,
            PRIMARY KEY (fecha, tipo, repo, issue)
        );
        CREATE TABLE IF NOT EXISTS cola_diaria (id INTEGER PRIMARY KEY, tarjetas TEXT);
        CREATE TRIGGER IF NOT EXISTS resumen_desbloqueo AFTER UPDATE OF estado ON tareas
        WHEN OLD.estado = 'bloqueada' AND NEW.estado = 'pendiente'
        BEGIN
            INSERT OR IGNORE INTO actividad_diaria
            VALUES (substr(NEW.actualizada, 1, 10), 'Desbloqueado', NEW.repo, NEW.issue);
        END;
    """)


def anotar_integrada(con, repo, issue, merged_at=None):
    dia = date.today()
    with suppress(AttributeError, ValueError):  # formato raro: cuenta el día en que se detecta
        dia = datetime.fromisoformat(merged_at.replace("Z", "+00:00")).astimezone().date()
    con.execute("INSERT OR IGNORE INTO actividad_diaria VALUES (?, 'Integrado', ?, ?)",
                (dia.isoformat(), repo, issue))


def guardar_cola_diaria(con, cola, repos, T):
    if cola.nombre == "tablero":
        permitidos = {r.lower() for r in repos}
        tarjetas = [(i["repo"], i["numero"]) for i in cola.items if i["repo"].lower() in permitidos
                    and i["abierta"] and i["estado"] in (T.TODO, T.DOING, T.REVIEW) and not T.es_madre(i)]
        con.execute("INSERT OR REPLACE INTO cola_diaria VALUES (1, ?)", (json.dumps(tarjetas),))


def resumen_diario(estados, dia: date) -> dict:
    datos = {tipo: set() for tipo in ("Integrado", "Desbloqueado", "Pendiente")}
    for estado in estados:
        ruta = estado / "registro.db"
        if not ruta.exists():
            continue
        with closing(sqlite3.connect(ruta.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as con:
            tablas = {fila[0] for fila in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "actividad_diaria" in tablas:
                for tipo, repo, issue in con.execute(
                        "SELECT tipo, repo, issue FROM actividad_diaria WHERE fecha=?", (dia.isoformat(),)):
                    datos[tipo].add((repo, issue))
            if "cola_diaria" in tablas:
                fila = con.execute("SELECT tarjetas FROM cola_diaria WHERE id=1").fetchone()
                if fila:
                    datos["Pendiente"].update(map(tuple, json.loads(fila[0])))
            if "tareas" in tablas:
                datos["Pendiente"].update(con.execute(
                    "SELECT repo, issue FROM tareas WHERE estado IN ('bloqueada','pendiente','en_curso')"))
    return {tipo: [f"{repo}#{n}" for repo, n in sorted(tareas)] for tipo, tareas in datos.items()}


def publicar_resumen(estado: Path, estados, dia: date, notificar) -> Path:
    carpeta = estado / "resumenes"
    ruta = carpeta / f"{dia.isoformat()}.md"
    if ruta.exists():
        return ruta
    datos = resumen_diario(estados, dia)
    titulo = f"Resumen diario del equipo · {dia.isoformat()}"
    texto = "\n".join(f"- {tipo}: {', '.join(tareas) or '—'}" for tipo, tareas in datos.items())
    carpeta.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(f"# {titulo}\n\n{texto}\n", encoding="utf-8")
    temporal.replace(ruta)
    if any(datos.values()):
        notificar(titulo, " · ".join(f"{tipo}: {len(tareas)}" for tipo, tareas in datos.items()))
    return ruta
