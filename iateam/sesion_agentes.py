"""Pausa persistente por motor hasta que el CLI confirme una sesión válida."""
import json
import subprocess
import time
import uuid

import diagnosticos as D
from iateam.laboratorio import clave_motor, leer_registros, registros
from iateam.sistema import log

ARCHIVO = "sesiones-agentes.json"
INTERVALO = 300


def caducada(r) -> bool:
    """Claude devuelve el error en result (JSON) o en stderr."""
    if not r.returncode:
        return False
    if _error_sesion(r.stderr or ""):
        return True
    # El último evento de stream-json contiene el resultado del CLI.
    try:
        evento = json.loads((r.stdout or "").rstrip().rpartition("\n")[2])
    except ValueError:
        return False
    return (isinstance(evento, dict) and evento.get("type") == "result"
            and evento.get("is_error") is True and _error_sesion(evento.get("result")))


def _error_sesion(mensaje):
    if not isinstance(mensaje, str):
        return False
    texto = " ".join(mensaje.lower().split())
    return (texto.startswith("failed to authenticate:") and
            (texto.startswith("failed to authenticate: this login reached its time limit")
             or "claude auth login" in texto))


def registrar(estado, motor, avisar, mencion=""):
    token = uuid.uuid4().hex
    with registros(estado, ARCHIVO) as (ruta, sesiones):
        ahora = time.time()
        entrada = sesiones.setdefault("claude", {"comprobar": ahora + INTERVALO})
        entrada["comprobar"] = max(entrada["comprobar"], ahora + INTERVALO)
        entrada.pop("sondeo", None)
        ocupado = entrada.get("avisado") or entrada.get("avisando_hasta", 0) > ahora
        if not ocupado:
            entrada.update(aviso=token, avisando_hasta=ahora + INTERVALO)
        D._escribir(ruta, sesiones)
    if ocupado:
        return
    try:
        avisar(f"**Sin sesión · {motor}** {mencion}\n\nÓscar, ejecuta `claude auth login`. "
               "El motor queda en pausa hasta que el CLI confirme el inicio de sesión.")
    except Exception as ex:  # noqa: BLE001
        log(f"No pude avisar de la sesión de {motor}: {str(ex)[:160]}")
        enviado = False
    else:
        enviado = True
    with registros(estado, ARCHIVO) as (ruta, sesiones):
        entrada = sesiones.get("claude", {})
        if entrada.get("aviso") == token:
            del entrada["aviso"], entrada["avisando_hasta"]
            entrada["avisado"] = enviado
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
    clave = clave_motor(motor, cfg)
    entrada = leer_registros(estado, ARCHIVO).get(clave)
    if not entrada or time.time() < entrada["comprobar"]:
        return bool(entrada)
    with registros(estado, ARCHIVO) as (ruta, sesiones):
        entrada = sesiones.get(clave)
        if not entrada or time.time() < entrada["comprobar"]:
            return bool(entrada)
        entrada["comprobar"] = time.time() + INTERVALO
        token = entrada["sondeo"] = uuid.uuid4().hex
        D._escribir(ruta, sesiones)
    binario = cfg["agentes"][motor].get("bin") or ["claude"]
    activa = _activa(binario, entorno)
    with registros(estado, ARCHIVO) as (ruta, sesiones):
        if sesiones.get(clave, {}).get("sondeo") == token:
            if activa:
                del sesiones[clave]
            else:
                del sesiones[clave]["sondeo"]
            D._escribir(ruta, sesiones)
        return clave in sesiones
