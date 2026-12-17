"""Lectura de las ejecuciones de Actions para evaluar los checks de una PR."""
import json
import re
from functools import cache

from iateam.niveles import T

_RE_RUN = re.compile(r"/actions/runs/(\d+)")
_cancelada = {}


def _id(check):
    m = _RE_RUN.search(check.get("detailsUrl") or check.get("targetUrl") or "")
    return m.group(1) if m else None


def _ejecucion(gh, repo, rid, terminadas):
    if not rid:
        return {}
    clave = repo, rid
    if clave in terminadas:
        return terminadas[clave]
    try:
        run = json.loads(gh.run("api", f"repos/{repo}/actions/runs/{rid}"))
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


def estado_ci(gh, repo, rollup, sha, requeridos, terminadas):
    """Comparte cada consulta entre los checks y callbacks de un mismo sondeo."""
    @cache
    def run(rid):
        return _ejecucion(gh, repo, rid, terminadas)

    def sha_de(check):
        rid = _id(check)
        if not rid:
            return check.get("headSha") or check.get("sha")
        datos = run(rid)
        valor = datos.get("head_sha")
        if datos.get("status") == "completed" and not datos.get("conclusion"):
            return None
        return valor if isinstance(valor, str) else None

    return T.estado_ci(rollup, sha, lambda c: run(_id(c)).get("conclusion") == "cancelled", sha_de, requeridos)
