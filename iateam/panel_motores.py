"""Ocupación y pausas del laboratorio para la vista Motores."""
import time

import diagnosticos as D
from iateam import laboratorio, sesion_agentes


def resumen(estado, agentes, tareas, solo=None):
    """Cruza los turnos vivos con las esperas que publica cada coordinador."""
    filas = {}
    ahora = time.time()

    def vigente(pausa, campo):
        if not isinstance(pausa, dict):
            return False
        limite = pausa.get(campo)
        return isinstance(limite, (int, float)) and limite > ahora

    def fila(motor):
        return filas.setdefault(motor, {"motor": motor, "ocupantes": [], "esperan": [],
                                        "sin_sesion": False, "sin_cuota": False})

    for agente in agentes.values():
        datos = fila(agente["nombre"])
        datos["sin_cuota"] |= any(vigente(p, "renueva") for p in agente["sin_cuota"])

    try:
        turnos = laboratorio.ocupantes(estado)
    except OSError:
        turnos = []
    for turno in turnos:
        if not isinstance(turno, dict):
            continue
        motor, proyecto, numero = (turno.get(k) for k in ("agente", "proyecto", "issue"))
        if not isinstance(motor, str) or not isinstance(proyecto, str) or not isinstance(numero, int):
            continue
        if solo is None or proyecto == solo:
            fila(motor)["ocupantes"].append({"proyecto": proyecto, "numero": numero})

    for tarea in tareas:
        if tarea["esperando_turno"]:
            datos = fila(tarea["motor"])
            ref = {"proyecto": tarea["proyecto"], "numero": tarea["numero"]}
            if ref not in datos["ocupantes"]:
                datos["esperan"].append(ref)

    for archivo, campo, plazo in ((sesion_agentes.ARCHIVO, "sin_sesion", "comprobar"),
                                  (D.CUOTAS, "sin_cuota", "renueva")):
        for motor, pausa in D._leer(estado / archivo).items():
            if vigente(pausa, plazo) and (solo is None or motor in filas):
                fila(motor)[campo] = True
    return [filas[motor] for motor in sorted(filas)]
