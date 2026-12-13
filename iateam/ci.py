"""Lectura de la CI de una PR (#259): un check de una ejecución cancelada no cuenta como rojo."""
import json
import re

_RE_RUN = re.compile(r"/actions/runs/(\d+)")
_cancelada: dict[str, bool] = {}


def de_ejecucion_cancelada(gh, repo: str, check: dict) -> bool:
    """¿El check viene de una ejecución de Actions cancelada (p. ej. sustituida por otra más nueva)?"""
    m = _RE_RUN.search(check.get("detailsUrl") or check.get("targetUrl") or "")
    if not m:
        return False
    if m.group(1) not in _cancelada:
        try:
            run = json.loads(gh.run("api", f"repos/{repo}/actions/runs/{m.group(1)}") or "{}")
        except Exception:  # noqa: BLE001 — sin datos, el check cuenta como siempre
            return False
        if run.get("status") != "completed":
            return False
        _cancelada[m.group(1)] = run.get("conclusion") == "cancelled"
    return _cancelada[m.group(1)]
