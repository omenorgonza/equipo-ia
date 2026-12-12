"""¿Sigue viva la tarea? (#229) Antes de retomar un `reanudar`, una tarea huérfana o cualquier paso pendiente de la
cola, el coordinador vuelve a preguntar a GitHub, en ese momento y no a una copia guardada, por su PR y su issue:

- PR integrada → la tarjeta pasa a Done (o se queda allí) y se descarta el trabajo pendiente, sin poner la rama al
  día ni comentar conflictos.
- issue cerrada a mano → no se reprocesa ni vuelve a To Do: la tarjeta queda en Done, como la deja GitHub al cerrar.

En los dos casos el registro la da por cerrada y queda una línea en el log con el motivo. Si GitHub no responde, la
tarea espera a la vuelta siguiente: retomarla a ciegas es justo lo que se quiere evitar.

Solo biblioteca estándar; este módulo no importa coordinador.py (recibe lo que necesita como argumentos).
"""
from __future__ import annotations

import json

from iateam.sistema import log


def motivo_terminada(gh, repo: str, numero: int, fila) -> str | None:
    """Motivo para no retomar la tarea (PR integrada o issue cerrada) o None si sigue viva. Consulta GitHub ahora;
    los errores de gh (red, permisos, PR que no existe) suben a quien llama. Sin `fila` (tarea aún sin reservar)
    solo queda la issue por mirar."""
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


def descartar(proc, con, fila, resumen: dict, actualizar, T, numero: int | None = None) -> bool | None:
    """True: la tarea ya está terminada; su tarjeta pasa a Done y el registro queda «cerrada» (no se retoma).
    False: sigue viva, se puede retomar. None: no se ha podido comprobar; se deja para la vuelta siguiente.
    `proc` es el Procesador (gh, repo, cola), `actualizar` la del registro y `T` el módulo tablero_lib.
    `fila` es None si la tarjeta aún no está en el registro: se pasa `numero` y la consulta se hace igual, justo
    antes de reservarla, aunque no haya registro que cerrar."""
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
    if proc.cola.nombre == "tablero":
        try:
            it = proc.cola._item(n)
            if it and it.get("bloqueo"):
                proc.cola.t.poner_texto(it["item_id"], T.CAMPO_BLOQUEO, "")
            if it and it["estado"] not in (T.DONE, T.PRO):
                proc.cola.t.mover(it["item_id"], T.DONE)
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
