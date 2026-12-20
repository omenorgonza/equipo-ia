"""Comprueba la vigencia del trabajo pendiente y reconcilia las tarjetas cerradas."""
from __future__ import annotations

import json
import time
from weakref import WeakKeyDictionary

import diagnosticos as D

from iateam.sistema import log


_INTERVALO_VACIO_S = 90
_vacio_hasta = WeakKeyDictionary()


class _LecturaCompartida:
    """Entrega una sola lectura a candidatos. Cualquier otra operación la invalida."""

    def __init__(self, cola, items):
        self.cola, self.tablero, self.tarjetas = cola, cola.t, items

    def items(self):
        if self.cola.t is not self:
            return self.tablero.items()
        self.cola.t = self.tablero
        return self.tarjetas

    def __getattr__(self, nombre):
        if self.cola.t is self:
            self.cola.t = self.tablero
        return getattr(self.tablero, nombre)


def _hay_pausas(estado):
    try:
        return bool(json.loads((estado / D.MOVIL).read_text(encoding="utf-8")).get("pausas"))
    except FileNotFoundError:
        return False
    except (OSError, ValueError, AttributeError):
        return True  # Si no podemos comprobarlo, consultamos el tablero.


def limpiar_pausas(estado, numeros) -> None:
    """Quita la pausa y las opciones sin perder los comentarios atendidos."""
    try:
        D.olvidar_pausas(estado, numeros)
    except OSError as e:
        log(f"No pude limpiar las pausas de las tareas terminadas ({str(e)[:160]})")


def _pasar_a_done(t, it, T) -> None:
    if it["estado"] == T.PRO:
        return
    if it.get("bloqueo"):
        t.poner_texto(it["item_id"], T.CAMPO_BLOQUEO, "")
    if it["estado"] != T.DONE:
        t.mover(it["item_id"], T.DONE)


def reconciliar(proc, con, estado, resumen, actualizar, T) -> None:
    """Reconcilia el tablero antes de que el ciclo atienda órdenes de pausa."""
    if proc.cola.nombre != "tablero":
        return
    bloqueadas = con.execute("SELECT issue FROM tareas WHERE repo=? AND estado='bloqueada'", (proc.repo,)).fetchall()
    cola = proc.cola
    if isinstance(cola.t, _LecturaCompartida):  # La vuelta anterior pudo terminar antes de candidatos.
        cola.t = cola.t.tablero
    t = cola.t
    ahora = time.monotonic()
    if (not bloqueadas and ahora < _vacio_hasta.get(t, 0)
            and not getattr(cola, "items", None) and not _hay_pausas(estado)):
        if hasattr(cola, "candidatos"):
            cola.t = _LecturaCompartida(cola, [])
        return
    _vacio_hasta.pop(t, None)
    try:
        items = t.items()
        if not items:
            _vacio_hasta[t] = ahora + _INTERVALO_VACIO_S
        cerradas = {it["numero"]: it for it in items if not it["abierta"]
                    and it["repo"].lower() == proc.repo.lower() and it["estado"] != T.PRO}
    except Exception as e:  # noqa: BLE001
        log(f"No pude leer el tablero para reconciliar las issues cerradas ({str(e)[:160]})")
        return
    if items:
        limpiar_pausas(estado, cerradas)
    for (n,) in bloqueadas:
        if n in cerradas:
            actualizar(con, proc.repo, n, estado="cerrada", pid=0, causa=None, recuperacion=None)
    for n, it in cerradas.items():
        pendiente = it["estado"] != T.DONE
        try:
            _pasar_a_done(t, it, T)
            it.update(estado=T.DONE, bloqueo="")
        except Exception as e:  # noqa: BLE001
            log(f"#{n}: no pude reconciliar su tarjeta ({str(e)[:160]}); reintento en la próxima vuelta")
            continue
        if pendiente:
            resumen.setdefault("reconciliadas_done", []).append(n)
            log(f"#{n}: issue cerrada; tarjeta movida a Done")
    if hasattr(cola, "candidatos"):
        cola.t = _LecturaCompartida(cola, items)


def motivo_terminada(gh, repo: str, numero: int, fila) -> str | None:
    """Comprueba PR integrada o issue cerrada. Con fila=None aún no hay reserva y solo se consulta la issue."""
    pr_n = fila["pr_numero"] if fila else None
    if fila and not pr_n and fila["rama"]:  # la PR pudo crearse justo antes de una caída, sin llegar al registro
        pr_n = (gh.pr_de_rama(fila["rama"]) or {}).get("number")
    if pr_n:
        pr = json.loads(gh.run("pr", "view", str(pr_n), "--repo", repo, "--json", "state,mergedAt") or "{}")
        if pr.get("mergedAt") or pr.get("state") == "MERGED":
            return f"su PR #{pr_n} ya está integrada"
    issue = json.loads(gh.run("issue", "view", str(numero), "--repo", repo, "--json", "state") or "{}")
    if str(issue.get("state", "")).upper() == "CLOSED":
        return "la issue está cerrada"
    return None


def descartar(proc, con, fila, resumen: dict, actualizar, T, numero: int | None = None,
              *, estado=None) -> bool | None:
    """Usa GitHub, repo y cola de proc y las constantes de tablero T. Devuelve True si terminó o False si sigue viva.
    Si GitHub falla, devuelve None y espera a la próxima vuelta para no retomar trabajo ya terminado."""
    n = fila["issue"] if fila else numero
    try:
        motivo = motivo_terminada(proc.gh, proc.repo, n, fila)
    except Exception as e:  # noqa: BLE001 — red, permisos…: nunca para el ciclo
        log(f"#{n}: no pude comprobar en GitHub si su PR o su issue siguen abiertas ({str(e)[:160]}); no la retomo "
            "hasta la próxima vuelta")
        if n not in resumen.setdefault("sin_comprobar_estado", []):
            resumen["sin_comprobar_estado"].append(n)
        return None
    if motivo is None:
        return False
    if estado is not None:
        limpiar_pausas(estado, [n])
    if proc.cola.nombre == "tablero":
        try:
            it = proc.cola._item(n)
            if it:
                _pasar_a_done(proc.cola.t, it, T)
        except Exception as e:  # noqa: BLE001 — el registro sigue igual: la vuelta siguiente lo repite
            log(f"#{n}: {motivo}, pero no pude pasar su tarjeta a Done ({str(e)[:160]}); lo reintento en la próxima "
                "vuelta y no la retomo")
            return True
    if fila:
        actualizar(con, proc.repo, n, estado="cerrada", pid=0, causa=None, recuperacion=None)
    tarjeta = "La tarjeta queda en Done; " if proc.cola.nombre == "tablero" else ""
    paso = (fila["paso"] or "reservada") if fila else "sin reservar"
    log(f"#{n}: descarto el trabajo pendiente (paso {paso}): {motivo}. {tarjeta}no se retoma "
        "ni se pone la rama al día")
    resumen.setdefault("descartadas_terminadas", []).append(n)
    return True
