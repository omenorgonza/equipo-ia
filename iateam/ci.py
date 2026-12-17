"""Lectura de las ejecuciones de Actions para evaluar los checks de una PR."""
import json
import os
import re
from functools import cache

from iateam.niveles import T

_RE_RUN = re.compile(r"/actions/runs/(\d+)")
_cancelada = {}


def leer_pr(gh, repo, pr):
    """Descarta el sondeo si falla alguna de las dos lecturas de la PR."""
    try:
        datos = json.loads(gh.run("pr", "view", str(pr), "--repo", repo, "--json", "headRefOid,statusCheckRollup"))
        rest = json.loads(gh.run("api", f"repos/{repo}/pulls/{pr}"))
    except Exception:  # noqa: BLE001 — se vuelve a consultar en el siguiente sondeo
        return {}, {}
    if not isinstance(datos, dict) or not isinstance(rest, dict):
        return {}, {}
    if not all(isinstance(rest.get(k, {}), dict) for k in ("head", "base")):
        return {}, {}
    return datos, rest


def _id(check):
    m = _RE_RUN.search(check.get("detailsUrl") or check.get("targetUrl") or "")
    return m.group(1) if m else None


def _ejecucion(gh, repo, rid, terminadas, simulado=False):
    if not rid:
        return {}
    clave = repo, rid
    if clave in terminadas:
        return terminadas[clave]
    ruta = f"repos/{repo}/actions/runs/{rid}"
    try:
        run = json.loads(gh.run("api", ruta))
    except RuntimeError as error:
        # fake_gh solo ofrece los checks en la PR. Su envoltorio de #259 omite el SHA.
        if simulado and str(error).endswith(f"api no soportada: {ruta}"):
            return {"solo_rollup": True}
        return {}
    except Exception:  # noqa: BLE001 — se vuelve a consultar en el siguiente sondeo
        return {}
    if not isinstance(run, dict) or not isinstance(run.get("status"), str):
        return {}
    completo = run.get("conclusion") == "cancelled" or (run.get("conclusion") and run.get("head_sha"))
    if run["status"] == "completed" and completo:
        terminadas[clave] = run
    return run


def de_ejecucion_cancelada(gh, repo: str, check: dict) -> bool:
    """¿El check viene de una ejecución cancelada?"""
    return _ejecucion(gh, repo, _id(check), _cancelada).get("conclusion") == "cancelled"


def estado_ci(gh, repo, rollup, sha, requeridos, terminadas, sha_rest=None):
    """Comparte cada consulta entre los checks y callbacks de un mismo sondeo."""
    simulado = bool(os.getenv("FAKE_GH_STATE")) and sha_rest == sha

    @cache
    def run(rid):
        return _ejecucion(gh, repo, rid, terminadas, simulado)

    def sha_de(check):
        rid = _id(check)
        if not rid:
            return check.get("headSha") or check.get("sha")
        datos = run(rid)
        valor = datos.get("head_sha")
        if simulado and "head_sha" not in datos and (datos.get("solo_rollup") or datos.get("status")):
            valor = check.get("headSha") or check.get("sha") or sha
        if datos.get("status") == "completed" and not datos.get("conclusion"):
            return None
        return valor if isinstance(valor, str) else None

    return T.estado_ci(rollup, sha, lambda c: run(_id(c)).get("conclusion") == "cancelled", sha_de, requeridos)
