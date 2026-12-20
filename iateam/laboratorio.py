"""Turnos de motor compartidos por todos los proyectos del laboratorio."""
from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote


def _intentar(archivo) -> bool:
    """Cada apertura compite también con los demás hilos del mismo proceso."""
    import fcntl

    try:
        fcntl.flock(archivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def ocupantes(estado: Path) -> list[dict]:
    """Ignora registros abandonados si el núcleo ya liberó la ranura."""
    activos = []
    for ruta in (estado / "turnos").glob("*.lock"):
        with ruta.open("a+", encoding="utf-8") as archivo:
            if _intentar(archivo):
                continue
            archivo.seek(0)
            try:
                activos.append(json.load(archivo))
            except ValueError:  # está entrando o saliendo
                continue
    return activos


@contextmanager
def turno(estado: Path, proveedor: str, maximo: int, proyecto: str, issue: int,
          agente: str, papel: str, al_esperar, al_latir):
    """Reserva una ranura hasta salir del contexto o morir el proceso."""
    carpeta = estado / "turnos"
    carpeta.mkdir(parents=True, exist_ok=True)
    nombre = quote(proveedor, safe="")
    registro = dict(pid=os.getpid(), proyecto=proyecto, issue=issue, proveedor=proveedor,
                    agente=agente, papel=papel)
    siguiente = None
    while True:
        for numero in range(max(1, int(maximo))):
            ruta = carpeta / f"{nombre}-{numero}.lock"
            # Nunca borrar el archivo: todos deben bloquear el mismo inodo.
            with ruta.open("a+", encoding="utf-8") as archivo:
                if not _intentar(archivo):
                    continue
                archivo.truncate(0)
                json.dump(registro, archivo)
                archivo.flush()
                try:
                    yield
                finally:
                    archivo.truncate(0)
                return
        if siguiente is None:
            al_esperar()
            siguiente = time.monotonic() + 30
        elif time.monotonic() >= siguiente:
            al_latir()
            siguiente = time.monotonic() + 30
        time.sleep(0.1)
