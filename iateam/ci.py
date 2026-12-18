"""Lectura de las ejecuciones de Actions para evaluar los checks de una PR."""
import json
import re
from functools import cache

from iateam.niveles import T

_RE_RUN = re.compile(r"/actions/runs/(\d+)")
_JOB = re.compile(r"/actions/runs/(\d+)/job/(\d+)")
_cancelada: set[tuple[str, str, str]] = set()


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


def _ejecucion(gh, repo, rid):
    if not rid:
        return {}
    try:
        run = json.loads(gh.run("api", f"repos/{repo}/actions/runs/{rid}"))
    except Exception:  # noqa: BLE001 — se vuelve a consultar en el siguiente sondeo
        return {}
    if not isinstance(run, dict) or not isinstance(run.get("status"), str):
        return {}
    return run


def _job(repo: str, check: dict) -> tuple[str, str, str] | None:
    # Un relanzamiento conserva el run_id, pero crea jobs nuevos.
    m = _JOB.search(check.get("detailsUrl") or check.get("targetUrl") or "")
    return (repo, m[1], m[2]) if m else None


def de_ejecucion_cancelada(gh, repo: str, check: dict) -> bool:
    """¿El check viene de una ejecución cancelada?"""
    clave = _job(repo, check)
    if clave in _cancelada:
        return True
    datos = _ejecucion(gh, repo, _id(check))
    cancelada = datos.get("conclusion") == "cancelled"
    if clave and cancelada and datos["status"] == "completed":
        _cancelada.add(clave)
    return cancelada


def estado_ci(gh, repo, rollup, sha, requeridos, terminadas=None, sha_rest=None) -> dict:
    """Devuelve estado, motivo, ejecución, checks vigentes y nombres ambiguos de la PR."""
    @cache
    def run(rid):
        return _ejecucion(gh, repo, rid)

    def datos_de(check):
        clave = _job(repo, check)
        if clave and terminadas is not None and clave in terminadas:
            return terminadas[clave]
        datos = run(_id(check))
        if clave and terminadas is not None and datos.get("conclusion") == "cancelled":
            terminadas[clave] = datos
        return datos

    def sha_de(check):
        rid = _id(check)
        if not rid:
            valor = check.get("headSha") or check.get("sha")
            # Los StatusContext pertenecen al commit del rollup y no incluyen su SHA.
            if not valor and check.get("context") and sha_rest == sha:
                return sha
            return valor if isinstance(valor, str) else None
        datos = datos_de(check)
        valor = datos.get("head_sha")
        if datos.get("status") == "completed" and not datos.get("conclusion"):
            return None
        return valor if isinstance(valor, str) else None

    return T.estado_ci(rollup, sha, lambda c: datos_de(c).get("conclusion") == "cancelled", sha_de, requeridos)
