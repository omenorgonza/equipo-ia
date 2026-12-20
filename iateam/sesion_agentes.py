"""Pausa persistente por motor hasta que el CLI confirme una sesión válida."""
import json
from pathlib import Path
import subprocess
from threading import Lock
import time

import diagnosticos as D
from iateam.sistema import log

ARCHIVO = "sesiones-agentes.json"
INTERVALO = 300
_cerrojo = Lock()


def caducada(r) -> bool:
    """Claude devuelve el error en result (JSON) o en stderr."""
    if not r.returncode:
        return False
    texto = f"{r.stdout}\n{r.stderr}".lower()
    return ("failed to authenticate" in texto and
            ("this login reached its time limit" in texto or "claude auth login" in texto))


def registrar(estado, motor, avisar, mencion=""):
    ruta = Path(estado) / ARCHIVO
    with _cerrojo:
        sesiones = D._leer(ruta)
        entrada = sesiones.setdefault(motor, {"comprobar": time.time() + INTERVALO})
        if entrada.get("avisado"):
            return
        D._escribir(ruta, sesiones)
        try:
            avisar(f"**Sin sesión · {motor}** {mencion}\n\nÓscar, ejecuta `claude auth login`. "
                   "El motor queda en pausa hasta que el CLI confirme el inicio de sesión.")
        except Exception as ex:  # noqa: BLE001
            log(f"No pude avisar de la sesión de {motor}: {str(ex)[:160]}")
        else:
            entrada["avisado"] = True
            D._escribir(ruta, sesiones)


def _activa(binario, entorno):
    try:
        r = subprocess.run([*binario, "auth", "status", "--json"], env=entorno(),
                           capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL)
        datos = json.loads(r.stdout)
        return r.returncode == 0 and isinstance(datos, dict) and datos.get("loggedIn") is True
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


def sin_sesion(estado, cfg, motor, entorno):
    ruta = Path(estado) / ARCHIVO
    with _cerrojo:
        sesiones = D._leer(ruta)
        if motor not in sesiones:
            return False
        entrada = sesiones[motor]
        if time.time() < entrada["comprobar"]:
            return True
        binario = cfg["agentes"][motor].get("bin") or ["claude"]
        if _activa(binario, entorno):
            del sesiones[motor]
        else:
            entrada["comprobar"] = time.time() + INTERVALO
        D._escribir(ruta, sesiones)
        return motor in sesiones
