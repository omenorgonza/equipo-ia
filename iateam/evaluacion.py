"""Cálculo de la evaluación y del reparto de local-plus."""


def agente_para(cfg: dict, kb_subtarea: float, reparto: dict) -> str:
    """Elige el agente para una subtarea según su tamaño y el reparto."""
    local_plus = (cfg.get("agentes") or {}).get("local-plus") or {}
    valor = local_plus.get("max_kb_archivos")
    try:
        limite = 0 if isinstance(valor, bool) else int(valor)
    except (TypeError, ValueError, OverflowError):
        limite = 0
    if limite > 0 and kb_subtarea > limite:
        return "claude"
    return "local-plus" if reparto["porcentaje"] > 0 else "claude"
