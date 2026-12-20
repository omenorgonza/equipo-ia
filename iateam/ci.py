"""Lectura de las ejecuciones de Actions para evaluar los checks de una PR."""
import json
import re
from functools import cache

from iateam.niveles import T

_RE_RUN = re.compile(r"/actions/runs/(\d+)")
_JOB = re.compile(r"/actions/runs/(\d+)/job/(\d+)")
_cancelada: dict[tuple[str, ...], dict] = {}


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
    m = _RE_RUN.search(check.get("detailsUrl") or "") or _RE_RUN.search(check.get("targetUrl") or "")
    return m.group(1) if m else None


def _ejecucion(gh, repo, rid):
    if not rid:
        return {}
    try:
        run = json.loads(gh.run("api", f"repos/{repo}/actions/runs/{rid}"))
    except RuntimeError as error:
        mensaje = str(error)
        if "api no soportada:" in mensaje or re.search(r"\bHTTP 403\b", mensaje):
            return {"sin_acceso": True}
        return {}
    except Exception:  # noqa: BLE001 — se vuelve a consultar en el siguiente sondeo
        return {}
    if not isinstance(run, dict) or not isinstance(run.get("status"), str):
        return {}
    return run


def _job(repo: str, check: dict) -> tuple[str, str, str] | None:
    # Un relanzamiento conserva el run_id, pero crea jobs nuevos.
    m = _JOB.search(check.get("detailsUrl") or "") or _JOB.search(check.get("targetUrl") or "")
    if m and m[1] == _id(check):
        return repo, m[1], m[2]
    rid = _id(check)
    identidad = check.get("databaseId") or check.get("id")
    if not identidad and check.get("startedAt"):
        identidad = (check.get("name"), check["startedAt"])
    return (repo, rid, f"check:{identidad}") if rid and identidad else None


def _datos_job(repo, check, run, canceladas, sha=None):
    clave = _job(repo, check)
    if clave and sha:
        clave = (*clave, sha)
    if clave and clave in canceladas:
        return canceladas[clave]
    datos = run(_id(check))
    if clave and datos.get("status") == "completed" and datos.get("conclusion") == "cancelled":
        canceladas[clave] = datos
    return datos


def de_ejecucion_cancelada(gh, repo: str, check: dict) -> bool:
    """¿El check viene de una ejecución cancelada?"""
    if (check.get("conclusion") or "").upper() == "CANCELLED":
        return True
    datos = _datos_job(repo, check, lambda rid: _ejecucion(gh, repo, rid), _cancelada)
    return datos.get("conclusion") == "cancelled"


def estado_ci(gh, repo, rollup, sha, requeridos, terminadas=None, sha_rest=None, pr=None) -> dict:
    """Devuelve estado, motivo, ejecución, checks vigentes y nombres ambiguos de la PR."""
    # La caché opcional entre sondeos solo conserva cancelaciones de jobs identificables.
    canceladas = terminadas if terminadas is not None else _cancelada
    confirmar = False

    @cache
    def run(rid):
        return _ejecucion(gh, repo, rid)

    def datos_de(check):
        return _datos_job(repo, check, run, canceladas, sha)

    @cache
    def sin_sha_en_actions():
        # Algunas API omiten el campo en todas las ejecuciones, incluso en las canceladas.
        return all(d and "head_sha" not in d for d in (datos_de(c) for c in rollup if _id(c)))

    def sha_de(check, confirmado=False):
        nonlocal confirmar
        if (check.get("conclusion") or "").upper() == "CANCELLED":
            return None
        rid = _id(check)
        if check.get("context") and not check.get("headSha") and not check.get("sha") and sha_rest == sha:
            return sha
        if not rid:
            valor = check.get("headSha") or check.get("sha")
            return valor if isinstance(valor, str) else None
        datos = datos_de(check)
        valor = datos.get("head_sha")
        if datos.get("status") == "completed" and not datos.get("conclusion"):
            return None
        if "head_sha" not in datos and (datos.get("sin_acceso") or datos.get("status") == "completed"):
            valor = check.get("headSha") or check.get("sha")
            if not valor and (datos.get("sin_acceso") or sin_sha_en_actions()):
                confirmar = True
                return sha if confirmado else None
        return valor if isinstance(valor, str) else None

    def cancelada(check):
        return ((check.get("conclusion") or "").upper() == "CANCELLED"
                or datos_de(check).get("conclusion") == "cancelled")

    resultado = T.estado_ci(rollup, sha, cancelada, sha_de, requeridos)
    if confirmar and pr and sha_rest == sha:
        actual, rest = leer_pr(gh, repo, pr)
        nuevos = actual.get("statusCheckRollup")
        if actual.get("headRefOid") == sha and rest.get("head", {}).get("sha") == sha and isinstance(nuevos, list):
            # Evalúa la instantánea confirmada aunque algún check haya avanzado.
            rollup = nuevos
            run.cache_clear()
            sin_sha_en_actions.cache_clear()
            return T.estado_ci(rollup, sha, cancelada, lambda c: sha_de(c, confirmado=True), requeridos)
    return resultado
