"""Cálculo de la evaluación y del reparto de local-plus (#226). Puro: sin E/S ni modelos."""

EVALUADO = "local-plus"
UMBRAL_ALTO = 8.0  # reparto.nivel desde el que el planificador le da subtareas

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


def _numero(valor) -> float | None:
    if isinstance(valor, bool):
        return None
    try:
        return float(valor)
    except (TypeError, ValueError, OverflowError):
        return None


def _limite(cfg: dict) -> float:
    """max_kb_archivos de local-plus en KB; sin valor válido (o ≤ 0), 0: sin límite."""
    valor = _numero((((cfg or {}).get("agentes") or {}).get(EVALUADO) or {}).get("max_kb_archivos"))
    return valor if valor and valor > 0 else 0.0


def _activo(cfg: dict, nombre: str) -> bool:
    ag = ((cfg or {}).get("agentes") or {}).get(nombre)
    return isinstance(ag, dict) and ag.get("activo", True) not in (False, "false", "False")


def agente_para(cfg: dict, kb_subtarea: float, reparto_: dict) -> str:
    """Elige el agente: si la subtarea no cabe en max_kb_archivos, va a claude."""
    limite = _limite(cfg)
    if limite > 0 and kb_subtarea > limite:
        return "claude"
    return "local-plus" if (reparto_ or {}).get("porcentaje", 0) > 0 else "claude"


def reparto_alto(cfg: dict) -> bool:
    """Clave 'reparto' con nivel ≥ 8 (o nivel "alto"; sin nivel, la nota ≥ 8)."""
    rep = (cfg or {}).get("reparto")
    if not isinstance(rep, dict):
        return False
    nivel = rep.get("nivel")
    if isinstance(nivel, str) and _numero(nivel) is None:
        return nivel.strip().lower() == "alto"
    valor = _numero(rep.get("nota") if nivel is None else nivel)
    return valor is not None and valor >= UMBRAL_ALTO


def pauta_planificador(cfg: dict) -> str:
    """Línea del prompt del planificador con reparto alto y local-plus activa; si no, vacía."""
    if not reparto_alto(cfg) or not _activo(cfg, EVALUADO):
        return ""
    limite, cab = _limite(cfg), f"- reparto (evaluación de {EVALUADO}, nivel ≥ 8): sugiere `{EVALUADO}`"
    if not limite:
        return f"{cab} para todas las subtareas\n"
    cab += f" para cada subtarea cuyos archivos sumen como mucho {limite:g} KB"
    otro = _alternativa(cfg)
    return f"{cab} y `{otro}` para las que sumen más\n" if otro else f"{cab}; las demás, a otro agente activo\n"


def _alternativa(cfg: dict) -> str | None:
    """Agente activo para lo que no cabe a local-plus: claude si lo está; si no, el primero activo; o None."""
    otros = [n for n in ((cfg or {}).get("agentes") or {}) if n != EVALUADO and _activo(cfg, n)]
    return "claude" if "claude" in otros else (otros[0] if otros else None)


def agente_sugerido(cfg: dict, agente: str, kb: float | None) -> str:
    """Con reparto alto, el agente de una subtarea de `kb` KB según agente_para (solo activos); si no, el sugerido."""
    if not reparto_alto(cfg) or not _activo(cfg, EVALUADO) or kb is None:
        return agente
    elegido = agente_para(cfg, kb, {"porcentaje": 1})
    return elegido if elegido == EVALUADO else (_alternativa(cfg) or agente)


def autorrevision(autor: str, revisor: str | None) -> bool:
    """¿Revisaría local-plus su propio trabajo? Eso nunca vale."""
    return autor == EVALUADO and revisor == autor


def aceptable(autor: str, rev: dict) -> bool:
    """La gestión automática no acepta trabajo de local-plus que ningún otro agente haya revisado."""
    if autor != EVALUADO or rev.get("aceptar") != "autonomo":
        return True
    return any(r.get("revisor") not in (None, autor) for r in rev.get("rondas") or [])


def exigir_revisor(autor: str, revisor: str) -> str:
    """El revisor de la ronda; para local-plus sin otro revisor, Bloqueo: nunca se integra sin revisar."""
    if autorrevision(autor, revisor):
        from iateam.errores import Bloqueo  # aquí: el módulo se copia suelto en el banco de casos
        raise Bloqueo(f"Revisión entre agentes: el trabajo de `{autor}` debe revisarlo otro agente y no hay "
                      "ninguno activo", "Activa otro agente (p. ej. claude) o pon otro revisor en "
                      f"revision.revisores.{autor} y ejecuta `reanudar`.")
    return revisor
