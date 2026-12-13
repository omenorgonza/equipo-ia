"""Pruebas por niveles (#224): qué PR pide el ensayo completo en la CI del equipo.

- Tarjeta suelta (sin «### Tarea madre») → **completo**.
- Subtarea de una feature: solo la **última** de la madre pide el completo; las intermedias se quedan en el
  **rápido** (tamaños, unitarias y los grupos del ensayo afectados, `herramientas/grupos_afectados.py`).

El coordinador lo marca con la etiqueta `ensayo:completo` en la PR recién creada; la CI (`ci-equipo.yml`) la lee.
Si no se puede saber si una hija es la última (madre ilegible y sin la línea «Subtarea i de n»), se pide el completo:
ante la duda, se prueba todo.

Solo biblioteca estándar; este módulo no importa coordinador.py (recibe lo que necesita como argumentos).
"""
from __future__ import annotations

import re

from iateam.sistema import log

ETIQUETA_COMPLETO = "ensayo:completo"
# Línea que `cuerpo_subtarea` escribe en cada hija: «_Subtarea 2 de 3 de #40 (…)._»
RE_SUBTAREA = re.compile(r"_Subtarea (\d+) de (\d+) de #(\d+)")


def pide_completo(numero: int, madre: int | None, hijas_de_madre: list[int] | None, cuerpo: str = "") -> bool:
    """¿La PR de la issue `numero` necesita el ensayo completo? `hijas_de_madre` es la sección «Subtareas» de la
    madre en orden (None o vacía si no se pudo leer)."""
    if not madre:
        return True  # tarjeta suelta
    if hijas_de_madre and numero in hijas_de_madre:
        return numero == hijas_de_madre[-1]
    m = RE_SUBTAREA.search(cuerpo or "")
    if m and int(m.group(3)) == madre:
        return m.group(1) == m.group(2)
    return True


def marcar_nivel(gh, parsear, numero: int, datos: dict, cuerpo: str, pr: int) -> bool | None:
    """Pone `ensayo:completo` en la PR `pr` si le toca. Devuelve si le toca (None si GitHub falló al etiquetar).
    `parsear` es `parsear_issue` del coordinador. Un fallo aquí no bloquea la tarea: la PR sigue con el rápido
    y queda una línea en el log para ponerle la etiqueta a mano."""
    hijas = None
    if datos.get("madre"):
        try:
            hijas = parsear(gh.issue(datos["madre"]).get("body") or "")["subtareas"]
        except Exception as e:  # noqa: BLE001 — sin la madre se decide con el cuerpo de la hija
            log(f"#{numero}: no pude leer la tarea madre #{datos['madre']} ({str(e)[:200]})")
    completo = pide_completo(numero, datos.get("madre"), hijas, cuerpo)
    if not completo:
        log(f"#{numero}: subtarea intermedia de #{datos['madre']}; la CI hará el ensayo rápido")
        return False
    try:
        # REST: sirve para PR (son issues), crea la etiqueta si no existe y evita `gh pr edit` (falla en gh 2.45)
        gh.run("api", "-X", "POST", f"repos/{gh.repo}/issues/{pr}/labels", "-f", f"labels[]={ETIQUETA_COMPLETO}")
    except Exception as e:  # noqa: BLE001
        log(f"#{numero}: no pude poner «{ETIQUETA_COMPLETO}» en la PR #{pr} ({str(e)[:200]}); ponla a mano")
        return None
    log(f"#{numero}: PR #{pr} con «{ETIQUETA_COMPLETO}» ("
        + ("tarjeta suelta" if not datos.get("madre") else f"última subtarea de #{datos['madre']}") + ")")
    return True


# --- La CI de la PR (#259) ---------------------------------------------------------------------------------------
# Con `ensayo:completo` la PR lanza dos ejecuciones (`opened` y `labeled`) y la concurrencia cancela la primera: sus
# checks siguen en el rollup. Por cada check requerido cuenta solo el de la ejecución más nueva no cancelada.
VERDES = ("SUCCESS", "NEUTRAL", "SKIPPED")
_RE_RUN = re.compile(r"/actions/runs/(\d+)")


def _orden(c: dict) -> tuple:
    """Más nueva = id de ejecución mayor (GitHub los da crecientes); a igual id, la que empezó después."""
    m = _RE_RUN.search(c.get("detailsUrl") or c.get("targetUrl") or "")
    return int(m.group(1)) if m else 0, c.get("startedAt") or c.get("createdAt") or ""


def checks_vigentes(rollup: list | None, requeridos, cancelada=lambda c: False) -> dict:
    """statusCheckRollup → {nombre: (terminado, estado, url)} de los checks requeridos vigentes."""
    elegidos: dict[str, dict] = {}
    for c in rollup or []:
        nombre = c.get("name") or c.get("context")
        if nombre in requeridos and not cancelada(c) and \
                (nombre not in elegidos or _orden(c) >= _orden(elegidos[nombre])):
            elegidos[nombre] = c
    res = {}
    for nombre, c in elegidos.items():
        estado = (c.get("conclusion") or c.get("state") or "").upper()
        terminado = (c.get("status") or "COMPLETED").upper() == "COMPLETED" and \
            estado not in ("", "PENDING", "EXPECTED", "CANCELLED")
        res[nombre] = (terminado, estado, c.get("detailsUrl") or c.get("targetUrl") or "")
    return res


def estado_ci(checks: dict, requeridos) -> str:
    """«pendiente» (falta algún requerido o sigue en curso), «verde» o «rojo»."""
    if not set(requeridos) <= set(checks) or not all(t for t, _, _ in checks.values()):
        return "pendiente"
    return "verde" if all(e in VERDES for _, e, _ in checks.values()) else "rojo"
