"""Cálculo de la evaluación y del reparto de local-plus (#226). Puro: sin E/S ni modelos."""

# Umbrales de nota (0-10) y reparto de cada nivel, de menor a mayor.
NIVELES = (
    (8.0, "alto", 50),
    (6.5, "medio", 25),
    (0.0, "bajo", 0),
)


def _puntos(caso) -> float:
    """Puntos de un caso (0-10): bool, número o dict con 'ok' o 'nota'."""
    if isinstance(caso, dict):
        caso = caso.get("nota", caso.get("ok", False))
    if isinstance(caso, bool):
        return 10.0 if caso else 0.0
    try:
        return min(max(float(caso), 0.0), 10.0)
    except (TypeError, ValueError):
        return 0.0


def nota(resultados) -> float:
    """Media de los casos en escala 0-10, redondeada a 2 decimales; sin casos, 0."""
    casos = list(resultados or [])
    if not casos:
        return 0.0
    return round(sum(_puntos(c) for c in casos) / len(casos), 2)


def reparto(nota_: float) -> dict:
    """Nivel y porcentaje de reparto para una nota; cada umbral es inclusivo."""
    for umbral, nivel, porcentaje in NIVELES:
        if nota_ >= umbral:
            return {"nivel": nivel, "porcentaje": porcentaje}
    return {"nivel": "bajo", "porcentaje": 0}


def agente_para(cfg: dict, kb_subtarea: float, reparto_: dict) -> str:
    """Elige el agente: si la subtarea no cabe en max_kb_archivos, va a claude."""
    local_plus = ((cfg or {}).get("agentes") or {}).get("local-plus") or {}
    valor = local_plus.get("max_kb_archivos")
    try:
        limite = 0.0 if isinstance(valor, bool) else float(valor)
    except (TypeError, ValueError, OverflowError):
        limite = 0.0
    if limite > 0 and kb_subtarea > limite:
        return "claude"
    return "local-plus" if (reparto_ or {}).get("porcentaje", 0) > 0 else "claude"
