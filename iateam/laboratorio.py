"""Estado y turnos de motor compartidos por todos los proyectos del laboratorio."""
from __future__ import annotations

import errno
import json
import os
import sqlite3
import subprocess
import sys
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from urllib.parse import quote


MAX_PROYECTOS = 2
_reserva = ContextVar("reserva", default=None)


def tareas_en_curso(lab: Path, pid_vivo, excluir_pid: int | None = None) -> list[str]:
    """Combina el progreso de coordinadores vivos con las tareas pendientes de cada registro."""
    dirs = [("", lab / "estado")]
    if (lab / "proyectos").is_dir():
        dirs += [(p.name, p / "estado") for p in sorted((lab / "proyectos").iterdir()) if p.is_dir()]
    salida: list[str] = []

    def anotar(nombre: str, n) -> None:
        t = f"{nombre + ' ' if nombre else ''}#{n}"
        if t not in salida:
            salida.append(t)
    for nombre, est in dirs:
        try:
            pid = int(json.loads((est / "coordinador.lock").read_text(encoding="utf-8") or "{}").get("pid", 0))
            prog = json.loads((est / "progreso.json").read_text(encoding="utf-8"))
            if pid != excluir_pid and pid_vivo(pid) and int(prog.get("pid") or 0) == pid:
                for n in (prog.get("tareas") or {}):
                    anotar(nombre, n)
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        if (est / "registro.db").exists():
            try:
                con = sqlite3.connect((est / "registro.db").resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
                try:
                    for (n,) in con.execute("SELECT issue FROM tareas WHERE estado='en_curso' ORDER BY issue"):
                        anotar(nombre, n)
                finally:
                    con.close()
            except sqlite3.Error:
                anotar(nombre, "? (registro ilegible)")  # sin saberlo, mejor esperar que actualizar debajo
    return salida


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
def consulta(estado: Path):
    """Agrupa consultas simultáneas sin esperar a una petición de red lenta."""
    estado.mkdir(parents=True, exist_ok=True)
    with (estado / "consulta-lab.lock").open("a") as archivo:
        if not _intentar(archivo):
            time.sleep(0.1)
            yield _intentar(archivo)
        else:
            yield True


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
    """Bloqueo no bloqueante por apertura con msvcrt en Windows y flock en Linux/WSL."""
    if os.name == "nt":
        import msvcrt

        archivo.seek(0)
        try:
            msvcrt.locking(archivo.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise
            return False
    else:
        import fcntl

        try:
            fcntl.flock(archivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
    return True


def _leer(ruta):
    try:
        # Windows impide leer el primer byte bloqueado. Se reserva un espacio inicial.
        with ruta.open("rb") as archivo:
            archivo.seek(int(os.name == "nt"))
            datos = json.load(archivo)
            return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


def _escribir(archivo, datos):
    archivo.truncate(0)
    archivo.write(" " + json.dumps(datos))
    archivo.flush()


def ocupantes(estado: Path) -> list[dict]:
    """Consulta los PID publicados sin competir por los cerrojos."""
    from iateam.sistema import pid_vivo

    def vivo(pid):
        return isinstance(pid, int) and 0 < pid < 2**31 and pid_vivo(pid)

    activos = []
    for ruta in (estado / "turnos").glob("*.lock"):
        registro = _leer(ruta)
        clave = registro.pop("reserva", None)
        pid = registro.get("pid")
        if not vivo(pid):
            motor = _leer(ruta.with_suffix(".motor"))
            pid = motor.get("pid")
            if not clave or motor.get("reserva") != clave or not vivo(pid):
                continue
            registro["pid"] = pid
        activos.append(registro)
    return activos


def comando_motor(cmd):
    """El supervisor conserva el segundo cerrojo mientras vive el motor."""
    reserva = _reserva.get()
    if reserva is None:
        return cmd
    from iateam.sistema import resolver_bin

    return [sys.executable, "-I", str(Path(__file__).resolve()), *reserva, *resolver_bin(cmd)]


def _supervisar(ruta, clave, cmd):
    with ruta.with_suffix(".motor").open("a+", encoding="utf-8") as motor:
        if not _intentar(motor) or _leer(ruta).get("reserva") != clave:
            raise SystemExit("El turno de motor ha caducado")
        _escribir(motor, dict(pid=os.getpid(), reserva=clave))
        try:
            return subprocess.call(cmd, stdin=sys.stdin, stdout=sys.stdout, stderr=sys.stderr)
        except FileNotFoundError:
            print(f"No se encuentra el ejecutable: {cmd[0]}", file=sys.stderr)
            return 127
        finally:
            motor.truncate(0)


@contextmanager
def turno(estado: Path, proveedor: str, maximo: int, proyecto: str, issue: int,
          agente: str, papel: str, al_esperar, al_latir):
    """La ranura queda libre cuando terminan tanto el coordinador del turno como su motor."""
    carpeta = estado / "turnos"
    carpeta.mkdir(parents=True, exist_ok=True)
    nombre = quote(proveedor, safe="")
    registro = dict(pid=os.getpid(), proyecto=proyecto, issue=issue, proveedor=proveedor,
                    agente=agente, papel=papel, reserva=uuid.uuid4().hex)
    siguiente = None
    while True:
        for numero in range(max(1, int(maximo))):
            ruta = carpeta / f"{nombre}-{numero}.lock"
            # Nunca borrar el archivo: todos deben bloquear el mismo inodo.
            with ruta.open("a+", encoding="utf-8") as archivo:
                if not _intentar(archivo):
                    continue
                with ruta.with_suffix(".motor").open("a") as motor:
                    if not _intentar(motor):
                        continue
                    _escribir(archivo, registro)
                token = _reserva.set((str(ruta.resolve()), registro["reserva"]))
                try:
                    yield
                finally:
                    _reserva.reset(token)
                    archivo.truncate(0)
                return
        if siguiente is None:
            al_esperar()
            siguiente = time.monotonic() + 30
        elif time.monotonic() >= siguiente:
            al_latir()
            siguiente = time.monotonic() + 30
        time.sleep(0.1)


def _comun(estado):
    carpeta = Path(estado)
    if carpeta.name == "estado" and carpeta.parent.parent.name == "proyectos":
        carpeta = carpeta.parents[2] / "estado"
    return carpeta


@contextmanager
def bloqueo(estado, nombre):
    """Serializa hilos y procesos de los proyectos del mismo laboratorio."""
    carpeta = _comun(estado)
    carpeta.mkdir(parents=True, exist_ok=True)
    with (carpeta / (nombre + ".lock")).open("a") as archivo:
        while not _intentar(archivo):
            time.sleep(0.1)
        yield carpeta


def configuracion(estado):
    """Combina los agentes del laboratorio y los del proyecto como el coordinador."""
    import diagnosticos as D
    from iateam.sistema import fusionar

    carpeta = _comun(estado)
    base = D._leer(carpeta.parent / "equipo.json") if carpeta != Path(estado) else {}
    cfg = fusionar(base, D._leer(Path(estado).parent / "config.json"))
    local = (base.get("agentes") or {}).get("local") or {}
    cfg["_modelo_local_lab"] = local.get("modelo") if isinstance(local, dict) else None
    return cfg


def clave_motor(motor, cfg, servicio=None):
    """Agrupa los alias por servicio y conserva las claves históricas del JSON."""
    import diagnosticos as D

    agente = (cfg.get("agentes") or {}).get(motor)
    agente = agente if isinstance(agente, dict) else {}
    proveedor = agente.get("proveedor")
    binario = agente.get("bin")
    if servicio not in D.SERVICIOS.values() and (agente or not servicio):
        servicio = D.servicio_de(motor, cfg)
    for nombre in ("claude", "codex"):
        if servicio == D.SERVICIOS[nombre]:
            return nombre
    if proveedor:
        proveedor = str(proveedor).strip().lower()
        if proveedor == "ollama":
            # La clave histórica corresponde al modelo local del laboratorio.
            modelo = agente.get("modelo")
            if not modelo or modelo == cfg.get("_modelo_local_lab"):
                return "local"
            return f"proveedor:ollama:{modelo}"
        return f"proveedor:{proveedor}"
    if binario:
        return f"cli:{binario[0] if isinstance(binario, list) else binario}"
    return {"Claude": "claude", "Codex": "codex"}.get(servicio, motor)


def _reunir(ruta):
    """Lee primero los archivos locales por si otra escritura los migra durante la consulta."""
    import diagnosticos as D

    datos, pendientes = {}, []
    carpeta = ruta.parent
    locales = (carpeta.parent / "proyectos").glob(f"*/estado/{ruta.name}") if carpeta.name == "estado" else ()
    for origen in [*locales, ruta]:
        if origen != ruta and origen.is_symlink():
            continue
        entradas = D._leer(origen)
        if origen != ruta and (entradas or ruta.name == "cuotas.json"):
            pendientes.append(origen)
        cfg = configuracion(origen.parent) if origen != ruta else {}
        for motor, entrada in entradas.items():
            if not isinstance(entrada, dict):
                continue
            # Solo Claude genera el diagnóstico de sesión caducada.
            if ruta.name == "sesiones-agentes.json":
                clave = "claude"
            elif origen == ruta and motor.startswith(("proveedor:", "cli:")):
                clave = "local" if motor == "proveedor:ollama" else motor
            else:
                clave = clave_motor(motor, cfg, entrada.get("servicio"))
            previa = datos.get(clave, {})
            conjunta = max((entrada, previa), key=_vencimiento)
            for campo in ("avisado", "avisado_sin_cuota", "avisado_disponible"):
                if entrada.get(campo) or previa.get(campo):
                    conjunta[campo] = True
            datos[clave] = conjunta
    return datos, pendientes


def leer_registros(estado, nombre):
    """Consulta las pausas sin crear archivos, migrar ni bloquear a los escritores."""
    return _reunir(_comun(estado) / nombre)[0]


@contextmanager
def registros(estado, nombre):
    """Migra las pausas locales bajo el bloqueo de escritura."""
    import diagnosticos as D

    with bloqueo(estado, nombre) as carpeta:
        ruta = carpeta / nombre
        datos, pendientes = _reunir(ruta)
        if pendientes:
            D._escribir(ruta, datos)
            for antigua in pendientes:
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


if __name__ == "__main__":
    sys.exit(_supervisar(Path(sys.argv[1]), sys.argv[2], sys.argv[3:]))
