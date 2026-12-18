"""Estado de la CI de una PR a partir del statusCheckRollup de GitHub (#339/#349). Lo reexporta tablero_lib."""
from __future__ import annotations

import re

CONCLUSIONES_VERDES = {"SUCCESS", "NEUTRAL", "SKIPPED"}
_RE_RUN = re.compile(r"^(.*?/actions/runs/(\d+))")


def resumen_ci(rollup: list[dict] | None) -> str:
    """Compatibilidad con los resúmenes de checks sin nombre."""
    return estado_ci([{"name": str(i), **c} for i, c in enumerate(rollup or [])])["estado"]



def _orden_check(c: dict) -> tuple:
    """(id de ejecución o 0, fecha o "", url): GitHub da ids crecientes; a igual id manda la fecha."""
    url = c.get("detailsUrl") or c.get("targetUrl") or ""
    m = _RE_RUN.match(url)
    return int(m.group(2)) if m else 0, c.get("startedAt") or c.get("createdAt") or "", url


def _comparar(a: dict, b: dict):
    """1 si a es más nuevo, -1 si más viejo, 0 si igual; None si no hay datos para ordenarlos."""
    (ia, fa, _), (ib, fb, _) = _orden_check(a), _orden_check(b)
    x, y = (ia, ib) if ia and ib and ia != ib else (fa, fb) if fa and fb else (None, None)  # a igual id, fechas
    return None if x is None else (x > y) - (x < y)


def _resultado(c: dict) -> tuple:
    estado = (c.get("conclusion") or c.get("state") or "").upper()
    fin = (c.get("status") or "COMPLETED").upper() == "COMPLETED" and estado not in ("", "PENDING", "EXPECTED", "CANCELLED")
    return fin, estado, c.get("detailsUrl") or c.get("targetUrl") or ""


def checks_por_repo(cfg: dict) -> dict:
    """Checks del repo gestionado por esta configuración, no de otros proyectos del tablero."""
    repo = cfg.get("repo")
    checks = (cfg.get("ci") or {}).get("checks")
    return {repo.lower(): checks} if repo and checks else {}


def estado_ci(rollup, sha: str | None = None, cancelada=None, sha_de=None, requeridos=None) -> dict:
    """Rollup → {estado: verde|rojo|pendiente|sin_ci|ambiguo, motivo, ejecucion, checks} con los checks vigentes."""
    if not rollup and requeridos:
        return dict(estado="pendiente", motivo="sin resultado aún: " + ", ".join(sorted(requeridos)),
                    ejecucion=None, checks={}, ambiguos=[])
    if not rollup or not isinstance(rollup, list) or not all(isinstance(c, dict) and (c.get("name") or c.get("context"))
                                                              for c in rollup):  # sin checks o ilegibles
        return {"estado": "ambiguo" if rollup else "sin_ci", "motivo": "checks ilegibles" if rollup else
                "la PR no tiene checks", "ejecucion": None, "checks": {}, "ambiguos": []}
    candidatos, cancelados, sin_sha, elegidos = {}, {}, {}, {}
    for c in rollup:
        nombre = c.get("name") or c.get("context")
        s = (sha_de(c) if sha_de else c.get("headSha") or c.get("sha")) if sha else None
        if requeridos is not None and nombre not in requeridos or s and not (s.startswith(sha) or sha.startswith(s)):
            continue
        cancelado = _resultado(c)[1] == "CANCELLED" or (cancelada and cancelada(c))  # descartable aunque falte su SHA
        (cancelados if cancelado else sin_sha if sha and not s else candidatos).setdefault(nombre, []).append(c)
    for nombre, cs in candidatos.items():  # vigente: el que no consta como anterior a ningún otro
        cima = [c for c in cs if all(_comparar(c, d) != -1 for d in cs if d is not c)]
        if len({_resultado(c)[:2] for c in cima}) == 1:  # mismo desenlace: da igual cuál
            elegidos[nombre] = max(cima, key=_orden_check)
    empates = set(candidatos) - set(elegidos)  # resultados distintos sin orden conocido: no hay vigente
    checks = {n: _resultado(c) for n, c in elegidos.items()}
    rojos = sorted(n for n, (t, e, _) in checks.items() if t and e not in CONCLUSIONES_VERDES)
    curso = sorted(n for n, (t, _, _) in checks.items() if not t)
    faltan = sorted(set(requeridos or cancelados) - set(checks) - empates)
    ref = elegidos.get((rojos or [None])[0]) or max(elegidos.values(), key=_orden_check, default=None)
    m = _RE_RUN.match(_resultado(ref)[2]) if ref else None
    ejecucion = {"id": int(m.group(2)), "url": m.group(1)} if m else ref and {"id": None, "url": _resultado(ref)[2]}
    # SHA desconocido: solo se ignora si consta que es anterior a la vigente
    sin_sha = {n for n, us in sin_sha.items() if n not in checks or any(_comparar(u, elegidos[n]) != -1 for u in us)}
    une = lambda *ps: "; ".join(f"{k} {', '.join(sorted(v))}" for k, v in ps if v)  # noqa: E731
    if sin_sha or empates:
        estado, motivo = "ambiguo", une(("resultados contradictorios en", empates), ("SHA desconocido en", sin_sha))
    elif curso or faltan:
        estado, motivo = "pendiente", une(("en curso:", curso), ("sin resultado aún:", faltan), ("ya en rojo:", rojos))
    elif rojos:
        estado, motivo = "rojo", "en rojo: " + ", ".join(f"{n} ({checks[n][1]})" for n in rojos)
    else:
        estado, motivo = ("verde", f"en verde: {', '.join(sorted(checks))}") if checks else (
            "pendiente", "ningún check del commit actual aún")
    return dict(estado=estado, motivo=motivo, ejecucion=ejecucion, checks=checks, ambiguos=sorted(sin_sha | empates))
