"""Compatibilidad con versiones anteriores de diagnosticos."""
import contextlib
from pathlib import Path
import re
import sys
import time
from iateam.laboratorio import registros

import diagnosticos as D


def _respaldo_cuotas():
    """Cuotas por motor (#158) con las mismas funciones y el mismo estado/cuotas.json que diagnosticos.py (#175). Solo
    se usa si el diagnosticos.py cargado aún no las trae; en cuanto las trae, mandan las suyas."""
    import types
    esperas = (1800, 3600, 7200, 14400)   # 30 min, 1 h, 2 h, 4 h… y a partir de ahí siempre 4 h
    servicios = {"claude": "Claude (Pro)", "anthropic": "Claude (Pro)", "codex": "Codex (ChatGPT Plus)"}
    archivo = "cuotas.json"

    def renovacion_cuota(texto: str, ahora_: float) -> float | None:
        for m in reversed(list(D.PATRON_EPOCH.finditer(texto or ""))):
            ts = float(m.group(1))
            if ahora_ < ts < ahora_ + 7 * 86400:
                return ts + 60
        return hora_en_texto(texto or "", ahora_)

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
        with registros(estado, archivo) as (_, cuotas):
            return cuotas

    def registrar_sin_cuota(estado, motor: str, servicio: str, papel: str, texto: str, ahora_: float) -> dict:
        renueva = renovacion_cuota(texto, ahora_)
        with registros(estado, archivo) as (ruta, cuotas):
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
            D._escribir(ruta, cuotas)
        return dict(entrada)

    def motor_sin_cuota(estado, motor: str, ahora_: float) -> bool:
        renueva = (leer_cuotas(estado).get(motor) or {}).get("renueva")
        return isinstance(renueva, (int, float)) and not isinstance(renueva, bool) and ahora_ < renueva

    def marcar_avisado(estado, motor: str, campo: str = "avisado_sin_cuota") -> None:
        if campo not in ("avisado_sin_cuota", "avisado_disponible"):
            raise ValueError(campo)
        with registros(estado, archivo) as (ruta, cuotas):
            if motor in cuotas:
                cuotas[motor][campo] = True
                D._escribir(ruta, cuotas)

    def marcar_disponible(estado, motor: str) -> dict | None:
        with registros(estado, archivo) as (ruta, cuotas):
            previa = cuotas.pop(motor, None)
            if previa is not None:
                D._escribir(ruta, cuotas)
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


# --------------------------------------------------------------------------- #544: hora de Codex y reserva de autores

_EN = re.compile(r"(?:try again|retry|resets?|renew\w*)\s+in\s+(\d+\s*[a-z]+(?:[\s,]*(?:and\s+)?\d+\s*[a-z]+)*)", re.I)
_A_LAS = re.compile(r"(?:try again|resets?|renew\w*)\s+at\s+(?:([a-z]{3})[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+"
                    r"(?:(\d{4}),?\s+)?)?(\d{1,2}):(\d{2})(?:\s*([ap])\.?m\b\.?)?", re.I)
_MESES = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_SEG = {"d": 86400, "h": 3600, "m": 60, "s": 1}


def hora_en_texto(texto: str, ahora: float) -> float | None:
    """Renovación (+1 min) de «try again in 1 day 2 hours» o «try again at Dec 26th, 2026 10:58 PM» (hora local)."""
    m = _EN.search(texto)
    if m:
        seg = 0
        for n, u in re.findall(r"(\d+)\s*([a-z]+)", m.group(1), re.I):
            if u[0].lower() not in _SEG or u.lower().startswith(("mo", "ms")):
                break
            seg += int(n) * _SEG[u[0].lower()]
        if seg:
            return ahora + seg + 60
    m = _A_LAS.search(texto)
    if not m or (m.group(1) and m.group(1).lower() not in _MESES):
        return None
    mes, dia, anio, h, mi, ap = m.groups()
    h = int(h) % 12 + (12 if ap and ap.lower() == "p" else 0) if ap else int(h)
    hoy = time.localtime(ahora)
    for extra in (0, 1):  # sin fecha (o sin año) y ya pasada: la de mañana (o la del año siguiente)
        fecha = (int(anio) if anio else hoy.tm_year + extra, _MESES.index(mes.lower()) + 1, int(dia)) if mes \
            else (hoy.tm_year, hoy.tm_mon, hoy.tm_mday + extra)
        try:
            ts = time.mktime((*fecha, h, int(mi), 0, 0, 0, -1))
        except (OverflowError, ValueError):
            return None
        if ahora < ts < ahora + 7 * 86400:
            return ts + 60
        if anio:
            break
    return None


def reserva_autor(cfg: dict, motor: str, entrada: dict, ahora: float, etiquetas, disponible) -> str | None:
    """Agente de `autores.reservas` que hereda la tarea de un autor sin cuota para rato; None si toca esperar."""
    autores = cfg.get("autores") if isinstance(cfg.get("autores"), dict) else {}
    reservas = autores.get("reservas") or []
    cadena = reservas.get(motor) if isinstance(reservas, dict) else reservas
    cadena = [cadena] if isinstance(cadena, str) else list(cadena or [])
    espera = max(0.0, float(autores.get("espera_max_min", 60))) * 60
    corta = entrada.get("hora_conocida") and float(entrada.get("renueva") or 0) - ahora <= espera
    if not cadena or corta or "agente-fijo" in set(etiquetas or ()):
        return None
    agentes = cfg.get("agentes") or {}
    return next((a for a in dict.fromkeys(cadena) if a != motor and isinstance(agentes.get(a), dict)
                 and agentes[a].get("activo", True) and disponible(a)), None)


def autor_a_reserva(proc, con, numero: int, motor: str, entrada: dict | None, etiquetas=None, pausa: bool = True,
                    C=None) -> str | None:
    """Pasa la tarea del autor sin cuota a su reserva con un solo aviso; None si espera como hasta ahora (#176).
    `pausa`: viene de `_pausar_por_cuota` (tarea en curso); si no, del reparto, que ya tiene el cerrojo de agentes."""
    C = C or sys.modules.get(type(proc).__module__)
    C = C if hasattr(C, "reloj") else sys.modules.get("coordinador") or sys.modules["__main__"]
    cfg, ahora = proc.cfg, C.reloj()
    try:
        entrada = entrada or C.CUOTAS.leer_cuotas(C.ESTADO).get(motor) or {}
        if not reserva_autor(cfg, motor, entrada, ahora, (), lambda a: True):  # sin reserva posible: ni se consulta
            return None
        etq = {e["name"] for e in proc.gh.issue(numero).get("labels", [])} if etiquetas is None else set(etiquetas)
        nuevo = reserva_autor(cfg, motor, entrada, ahora, etq, lambda a: not C.CUOTAS.motor_sin_cuota(
            C.ESTADO, a, ahora) and not C.sin_sesion(cfg, a)) if C.agente_de_etiquetas(cfg, etq) == motor else None
        if not nuevo:
            return None
        aviso = C.CUOTAS.texto_aviso_cuota(C.CUOTAS.servicio_de(motor, cfg), "autor", entrada.get("renueva"),
                                           bool(entrada.get("hora_conocida")))
        tablero = proc.cola.nombre == "tablero"
        if pausa:
            proc.cola.desbloquear(numero)  # el agente solo se cambia fuera de Doing
        with C.cerrojo_agentes(C.ESTADO, espera=60) if tablero and pausa else contextlib.nullcontext():
            proc._cambiar_agente(numero, nuevo, f"la reserva de autores ({aviso})")
    except Exception as ex:  # noqa: BLE001 — sin reserva, la tarea espera su cuota como antes
        C.log(f"#{numero}: no pude pasar la tarea a la reserva de `{motor}` ({str(ex)[:160]})")
        return None
    try:
        if not tablero:  # en el tablero, el aviso es el comentario del cambio de agente
            proc.gh.comentar(numero, f"**🔀 {aviso}: la tarea pasa a `{nuevo}`**\n\n`{motor}` no tiene cuota para "
                                     f"rato y su reserva (`autores.reservas`) sigue con la tarea, sin Bloqueo. Para "
                                     f"esperar a `{motor}`, devuélvesela con la etiqueta `agente-fijo`. No se activa "
                                     "uso de pago.\n")
    except Exception as ex:  # noqa: BLE001 — el cambio ya está hecho: solo falta el aviso
        C.log(f"#{numero}: no pude publicar el aviso de la reserva ({str(ex)[:160]})")
    if C.obtener(con, proc.repo, numero):
        t = proc._tiempos(con, numero)
        t.pop("sin_cuota", None)  # ya no espera al motor sin cuota
        campos = dict(estado="pendiente", causa=None, recuperacion=None, pid=0) if pausa else {}
        C.actualizar(con, proc.repo, numero, agente=nuevo, tiempos=C.json.dumps(t), **campos)
    C.log(f"#{numero}: {aviso}; pasa a su reserva `{nuevo}`")
    return nuevo
