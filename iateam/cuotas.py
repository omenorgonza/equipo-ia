"""Compatibilidad con versiones anteriores de diagnosticos."""
from pathlib import Path
import re
import threading

import diagnosticos as D


def _respaldo_cuotas():
    """Cuotas por motor (#158) con las mismas funciones y el mismo estado/cuotas.json que diagnosticos.py (#175). Solo
    se usa si el diagnosticos.py cargado aún no las trae; en cuanto las trae, mandan las suyas."""
    import types
    esperas = (1800, 3600, 7200, 14400)   # 30 min, 1 h, 2 h, 4 h… y a partir de ahí siempre 4 h
    servicios = {"claude": "Claude (Pro)", "anthropic": "Claude (Pro)", "codex": "Codex (ChatGPT Plus)"}
    cerrojo = threading.Lock()

    def ruta(estado) -> Path:
        return Path(estado) / "cuotas.json"

    def renovacion_cuota(texto: str, ahora_: float) -> float | None:
        for m in reversed(list(D.PATRON_EPOCH.finditer(texto or ""))):
            ts = float(m.group(1))
            if ahora_ < ts < ahora_ + 7 * 86400:
                return ts + 60
        m = D.PATRON_EN.search(texto or "")
        if m:
            n, u = int(m.group(1)), m.group(2).lower()
            return ahora_ + n * (3600 if u.startswith("h") else 60 if u.startswith("m") else 1) + 60
        return None

    def servicio_de(agente: str, cfg: dict | None = None) -> str:
        ag = ((cfg or {}).get("agentes") or {}).get(agente)
        ag = ag if isinstance(ag, dict) else {}
        binario = ag.get("bin")
        binario = binario[0] if isinstance(binario, list) and binario else binario
        candidatos = [ag.get("proveedor")]
        if isinstance(binario, str) and binario.strip():
            candidatos.append(re.sub(r"\.(exe|cmd|bat)$", "", Path(binario.strip()).name.lower()))
        if not any(isinstance(c, str) and c.strip() for c in candidatos):
            candidatos.append(agente)
        for c in candidatos:
            if isinstance(c, str) and c.strip().lower() in servicios:
                return servicios[c.strip().lower()]
        return agente

    def espera_sin_hora(n_intento: int) -> int:
        return esperas[min(max(1, int(n_intento or 1)), len(esperas)) - 1]

    def leer_cuotas(estado) -> dict:
        return {k: v for k, v in D._leer(ruta(estado)).items() if isinstance(k, str) and isinstance(v, dict)}

    def registrar_sin_cuota(estado, motor: str, servicio: str, papel: str, texto: str, ahora_: float) -> dict:
        renueva = renovacion_cuota(texto, ahora_)
        with cerrojo:
            cuotas = leer_cuotas(estado)
            previa = cuotas.get(motor) or {}
            n = previa.get("intentos")
            n = (n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else 0) + 1
            conocida = renueva is not None
            if not conocida:
                renueva = ahora_ + espera_sin_hora(n)
            desde = previa.get("desde") if isinstance(previa.get("desde"), (int, float)) else ahora_
            entrada = {"servicio": servicio, "papel": papel, "desde": desde, "renueva": renueva,
                       "hora_conocida": conocida, "intentos": n,
                       "avisado_sin_cuota": bool(previa.get("avisado_sin_cuota")) and previa.get("renueva") == renueva,
                       "avisado_disponible": False}
            cuotas[motor] = entrada
            D._escribir(ruta(estado), cuotas)
        return dict(entrada)

    def motor_sin_cuota(estado, motor: str, ahora_: float) -> bool:
        renueva = (leer_cuotas(estado).get(motor) or {}).get("renueva")
        return isinstance(renueva, (int, float)) and not isinstance(renueva, bool) and ahora_ < renueva

    def marcar_avisado(estado, motor: str, campo: str = "avisado_sin_cuota") -> None:
        if campo not in ("avisado_sin_cuota", "avisado_disponible"):
            raise ValueError(campo)
        with cerrojo:
            cuotas = leer_cuotas(estado)
            if motor in cuotas:
                cuotas[motor][campo] = True
                D._escribir(ruta(estado), cuotas)

    def marcar_disponible(estado, motor: str) -> dict | None:
        with cerrojo:
            cuotas = leer_cuotas(estado)
            previa = cuotas.pop(motor, None)
            if previa is not None:
                D._escribir(ruta(estado), cuotas)
        return previa

    def texto_aviso_cuota(servicio: str, papel: str, renueva: float | None, hora_conocida: bool = True) -> str:
        partes = ["Sin cuota: " + (servicio or "servicio desconocido")] + ([papel] if papel else [])
        if renueva is None:
            partes.append("hora de renovación desconocida")
        elif hora_conocida:
            partes.append(f"se renueva a las {D.hora_local(renueva)}")
        else:
            partes.append(f"hora de renovación desconocida, reintento a las {D.hora_local(renueva)}")
        return " · ".join(partes)

    return types.SimpleNamespace(**{f.__name__: f for f in (
        renovacion_cuota, servicio_de, espera_sin_hora, leer_cuotas, registrar_sin_cuota, motor_sin_cuota,
        marcar_avisado, marcar_disponible, texto_aviso_cuota)})
