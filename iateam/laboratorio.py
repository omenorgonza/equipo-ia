"""Estado y turnos de motor compartidos por todos los proyectos del laboratorio."""
from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote


MAX_PROYECTOS = 2


@contextmanager
def plaza(estado: Path):
    """Mantiene la plaza durante toda la ejecución del coordinador."""
    estado.mkdir(parents=True, exist_ok=True)
    for numero in range(MAX_PROYECTOS):
        with (estado / f"proyecto-{numero}.lock").open("a") as archivo:
            if _intentar(archivo):
                yield
                return
    raise SystemExit(f"Ya hay {MAX_PROYECTOS} proyectos activos. Para uno antes de arrancar otro.")


@contextmanager
def revision(estado: Path, latir):
    """Espera a que termine la comprobación de humo o la reversión del otro coordinador."""
    estado.mkdir(parents=True, exist_ok=True)
    with (estado / "revision-lab.lock").open("a") as archivo:
        while not _intentar(archivo):
            latir()
            time.sleep(0.2)
        yield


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


@contextmanager
def bloqueo(estado, nombre):
    """Serializa hilos y procesos de los proyectos del mismo laboratorio."""
    import fcntl

    carpeta = Path(estado)
    if carpeta.name == "estado" and carpeta.parent.parent.name == "proyectos":
        carpeta = carpeta.parents[2] / "estado"
    carpeta.mkdir(parents=True, exist_ok=True)
    with (carpeta / (nombre + ".lock")).open("a") as archivo:
        fcntl.flock(archivo, fcntl.LOCK_EX)
        yield carpeta


@contextmanager
def registros(estado, nombre):
    """Importa las pausas locales una vez, antes de consultar o actualizar el motor."""
    import diagnosticos as D

    with bloqueo(estado, nombre) as carpeta:
        ruta = carpeta / nombre
        datos = {k: v for k, v in D._leer(ruta).items() if isinstance(v, dict)}
        if carpeta.name == "estado":
            for antigua in (carpeta.parent / "proyectos").glob(f"*/estado/{nombre}"):
                if antigua.is_symlink():
                    continue
                locales = D._leer(antigua)
                if not locales and nombre != "cuotas.json":
                    continue
                for motor, entrada in locales.items():
                    if not isinstance(entrada, dict):
                        continue
                    previa = datos.get(motor, {})
                    conjunta = max((entrada, previa), key=_vencimiento)
                    for campo in ("avisado", "avisado_sin_cuota", "avisado_disponible"):
                        if entrada.get(campo) or previa.get(campo):
                            conjunta[campo] = True
                    datos[motor] = conjunta
                D._escribir(ruta, datos)
                antigua.replace(antigua.with_suffix(".json.migrado"))
                _enlazar_cuotas(antigua, ruta)
        yield ruta, datos
        _enlazar_cuotas(Path(estado) / nombre, ruta)


def _enlazar_cuotas(local, ruta):
    """Mantiene la ruta histórica incluso cuando se sustituye el JSON común."""
    if local == ruta or ruta.name != "cuotas.json" or not ruta.exists() or local.is_symlink() or local.exists():
        return
    local.parent.mkdir(parents=True, exist_ok=True)
    local.symlink_to(os.path.relpath(ruta, local.parent))


def _vencimiento(entrada):
    valor = entrada.get("renueva", entrada.get("comprobar"))
    return valor if isinstance(valor, (float, int)) and not isinstance(valor, bool) else 0
