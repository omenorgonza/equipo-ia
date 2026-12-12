"""Cerrojos de git como fallo pasajero (#229).

Dos git que actualizan a la vez la misma referencia chocan: el segundo falla con «cannot lock ref …» o con
«Unable to create '…/<algo>.lock': File exists». Pasó en la #228: su `fetch` chocó con el de la #223, que estaba
descargando un push nuevo de su rama. No es un fallo de la tarea: se espera unos segundos y se repite, hasta
INTENTOS veces en total, dejando cada reintento en el log. Si el cerrojo sigue ahí, quien llama para la tarea con
el diagnóstico de `diagnostico()`.

Solo biblioteca estándar; este módulo no importa coordinador.py.
"""
from __future__ import annotations

import re
import subprocess
import time
from typing import Callable, Sequence

from iateam.sistema import log

RE_CERROJO = re.compile(r"cannot lock ref|Unable to create '[^'\n]*\.lock': File exists", re.IGNORECASE)
INTENTOS = 3      # intentos en total (el primero y dos reintentos)
ESPERA_S = 3.0    # segundos entre intentos (config.json → espera_cerrojo_git_s)


def es_cerrojo(texto: str | None) -> bool:
    """¿El error de git es un cerrojo que otro proceso tiene un instante (referencia o índice)?"""
    return bool(RE_CERROJO.search(texto or ""))


def _linea(texto: str) -> str:
    """La línea del error que habla del cerrojo (o la primera), recortada para el log."""
    lineas = [x.strip() for x in (texto or "").splitlines() if x.strip()]
    return next((x for x in lineas if es_cerrojo(x)), lineas[0] if lineas else "")[:200]


def con_reintentos(lanzar: Callable[[], subprocess.CompletedProcess], args: Sequence[str],
                   espera_s: float = ESPERA_S, dormir: Callable[[float], None] = time.sleep
                   ) -> subprocess.CompletedProcess:
    """Ejecuta `lanzar()` (un comando git) y, si falla por un cerrojo de otro proceso, lo repite tras `espera_s`
    segundos, hasta INTENTOS veces en total. Devuelve el último resultado: si sigue fallando por el cerrojo, quien
    llama decide (para la tarea con `diagnostico()` o lo ignora si el comando era opcional)."""
    orden = " ".join(str(a) for a in list(args)[:2])
    for intento in range(1, INTENTOS + 1):
        r = lanzar()
        texto = (r.stderr or "") + (r.stdout or "")
        if r.returncode == 0 or not es_cerrojo(texto):
            return r
        if intento == INTENTOS:
            log(f"git {orden}: el cerrojo sigue tras {INTENTOS} intentos ({_linea(texto)}); agotados los "
                "reintentos")
            return r
        log(f"git {orden}: otro proceso de git tiene el cerrojo ({_linea(texto)}); es pasajero: reintento "
            f"{intento + 1}/{INTENTOS} en {espera_s:g} s")
        dormir(espera_s)
    return r  # pragma: no cover — el bucle siempre devuelve en el último intento


def diagnostico(args: Sequence[str], texto: str) -> tuple[str, str, str]:
    """(causa, recuperación, evidencia) para parar la tarea cuando el cerrojo no se ha soltado tras INTENTOS."""
    orden = " ".join(str(a) for a in args)
    causa = (f"Git ocupado: `git {orden}` chocó {INTENTOS} veces seguidas con otro proceso de git que tenía la "
             f"misma referencia o el índice bloqueados ({_linea(texto)})")
    recuperacion = ("Suele ser pasajero: otro `fetch` o `push` del equipo actualizaba la misma rama a la vez. "
                    "Comprueba que no queda ningún git colgado y ejecuta `reanudar`.")
    return causa, recuperacion, (texto or "").strip()[-1500:]
