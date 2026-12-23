"""Supervisa los procesos del equipo en Linux y WSL."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import select
import signal
import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable
from concurrent.futures import wait
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from threading import Event, Lock, Thread, main_thread
from uuid import uuid4

from iateam import autonomo, laboratorio, sistema

PERIODO = 5
CADUCIDAD = 60
PLAZO_PARADA = 5
GESTIONADO = "EQUIPO_IA_VIGILANTE"
SESION = "EQUIPO_IA_VIGILANTE_SESION"


_paradas = {}
ESTABILIDAD = 3 * CADUCIDAD
_vivos = {}
_reinicios = {}
NORMAL = "Parada normal."
SIN_MOTIVO = "Sin motivo registrado."
_cerrojo_avisos = Lock()


def coordinador_panel(estado: Path, pid, tareas, avisar) -> dict:
    """Aísla los fallos de diagnóstico de cada proyecto y distingue las caídas en el panel."""
    try:
        coord = estado_coordinador(estado, pid, tareas, avisar)
    except Exception:  # noqa: BLE001
        coord = {"estado": "activo" if pid else "parado", "motivo": SIN_MOTIVO}
    coord["caida"] = coord["motivo"] not in ("", NORMAL, SIN_MOTIVO)
    return coord


def _fecha(ruta):
    try:
        return ruta.stat().st_mtime
    except OSError:
        return 0


def estado_coordinador(estado: Path, pid, tareas, avisar) -> dict:
    """Conserva el primer diagnóstico hasta confirmar actividad estable del mismo proceso."""
    caida = estado / "coordinador.caida"
    aviso = estado / "coordinador.avisado"
    detenido = (estado / "DETENER").exists()
    activo = {"estado": "trabajando" if tareas else "esperando", "motivo": ""}
    with _cerrojo_avisos:
        anterior, inicio, antiguo = _vivos.pop(estado, (None, None, False))
        if detenido or pid:
            _reinicios.pop(estado, None)
        incidente = caida.exists() or aviso.exists() or estado in _paradas
        if detenido:
            _olvidar(estado)
        elif pid:
            ahora = time.monotonic()
            if anterior != pid or not incidente:
                inicio = None
            if incidente:
                fecha = time.time()
                fallo = _fecha(caida)
                if anterior is None:
                    antiguo = bool(fallo and fecha - fallo >= ESTABILIDAD)
                latido = _fecha(estado / "coordinador.latido")
                actividad = fallo < latido <= fecha and fecha - latido < CADUCIDAD
                if not actividad:
                    registro = _fecha(estado / "vigilar.log")
                    actividad = fallo < registro <= fecha and fecha - registro < CADUCIDAD
                if not fallo and not latido and tareas:
                    actividad = True
                if not actividad:
                    inicio = None
                elif inicio is None:
                    inicio = ahora
                elif ahora - inicio >= ESTABILIDAD:
                    _olvidar(estado)
                    incidente = False
            _vivos[estado] = pid, inicio, antiguo and incidente
            if not incidente:
                return activo
            if estado in _paradas:
                marca, motivo = _paradas[estado]
                texto = time.strftime("en recuperación desde %H:%M", time.localtime(marca))
                return {"estado": texto, "motivo": motivo}

    marca, ultima = 0, ""
    try:
        with (estado / "vigilar.log").open("rb") as log:
            datos = os.fstat(log.fileno())
            log.seek(max(0, datos.st_size - 8192))
            lineas = log.read().decode("utf-8", "replace").rstrip().splitlines()
            if lineas:
                marca, ultima = datos.st_mtime, lineas[-1].strip()
    except OSError:
        pass
    muerto = (estado / "coordinador.lock").is_file()
    if not marca:
        for archivo in ("coordinador.latido", "coordinador.lock"):
            try:
                marca = (estado / archivo).stat().st_mtime
                break
            except OSError:
                continue
    fallo = caida.is_file()
    if antiguo and anterior and anterior != pid and not aviso.exists():
        marca = time.time()
        antiguo = False
    elif fallo or aviso.exists():
        with contextlib.suppress(OSError):
            marca = (aviso if aviso.exists() else caida).stat().st_mtime
    elif anterior and not muerto and not pid:
        marca = time.time()
    guardado = _paradas.get(estado)
    if guardado:
        marca = guardado[0]
    texto = "parado"
    if marca:
        texto += time.strftime(" desde %H:%M", time.localtime(marca))
    error = re.match(r"^(?:[\w.]+(?:Error|Exception|Interrupt|Exit)|Exception|Error)(?::|$)", ultima)
    if detenido or (not pid and not fallo and not muerto and ultima.endswith("Coordinador detenido.")):
        with _cerrojo_avisos:
            _olvidar(estado)
            _reinicios.pop(estado, None)
        return {"estado": texto, "motivo": NORMAL}
    if (not pid and not incidente and not muerto and not error
        and (anterior or estado in _reinicios or "Reiniciando el coordinador" in ultima)):
        ahora = time.monotonic()
        comienzo, marca = _reinicios.setdefault(estado, (ahora, time.time()))
        if ahora - comienzo < CADUCIDAD:
            return {"estado": "reiniciando", "motivo": ""}
        texto = time.strftime("parado desde %H:%M", time.localtime(marca))
    elif not (error or muerto or fallo or anterior or aviso.exists() or estado in _paradas):
        return {"estado": texto, "motivo": SIN_MOTIVO}
    motivo = "El proceso del coordinador ya no está vivo."
    if error:
        motivo = sistema.redactar(re.sub(r"(://)[^/\s]+@", r"\1***@", ultima))[:300]
    with _cerrojo_avisos:
        if pid and antiguo and not aviso.exists():
            return {"estado": texto.replace("parado", "en recuperación"), "motivo": motivo}
        nuevo = estado not in _paradas and not aviso.exists()
        if guardado:
            motivo = guardado[1]
        elif not nuevo:
            with contextlib.suppress(OSError, UnicodeError):
                motivo = aviso.read_text(encoding="utf-8")[:300] or motivo
        marca = marca or time.time()
        _paradas[estado] = marca, motivo
        if nuevo:
            with contextlib.suppress(OSError):
                aviso.write_text(motivo, encoding="utf-8")
                os.utime(aviso, (marca, marca))
    if nuevo:
        try:
            avisar(f"{estado.parent.name} · Coordinador {texto}", motivo)
        except Exception:  # noqa: BLE001 — conserva el diagnóstico aunque falle Windows
            with _cerrojo_avisos:
                _paradas.pop(estado, None)
                with contextlib.suppress(OSError):
                    aviso.unlink(missing_ok=True)
    if pid:
        texto = texto.replace("parado", "en recuperación")
    return {"estado": texto, "motivo": motivo}


def _olvidar(estado):
    _paradas.pop(estado, None)
    for nombre in ("coordinador.avisado", "coordinador.caida"):
        with contextlib.suppress(OSError):
            (estado / nombre).unlink(missing_ok=True)


@contextlib.contextmanager
def cerrojo(estado: Path):
    """El núcleo libera el bloqueo al morir el vigilante, incluso con SIGKILL."""
    import fcntl

    estado.mkdir(parents=True, exist_ok=True)
    with (estado / "vigilante.lock").open("a") as archivo:
        try:
            fcntl.flock(archivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


def latir(ruta: Path) -> None:
    try:
        ruta.touch()
    except OSError as exc:
        print(f"No pude escribir el latido {ruta}: {exc}", flush=True)


def latido_coordinador(estado: Path) -> None:
    if os.environ.get(GESTIONADO) != "1":
        try:
            if json.loads((estado / "coordinador.lock").read_text(encoding="utf-8"))["pid"] != os.getpid():
                return
        except (OSError, ValueError, KeyError, TypeError):
            return
    latir(estado / "coordinador.latido")


def _esperando_hijo(marco) -> bool:
    while marco is not None:
        if marco.f_code.co_filename == subprocess.__file__:
            return True
        marco = marco.f_back
    return False


def vigia_coordinador(estado: Path, hilo: Thread | None = None) -> None:
    """Late solo mientras el hilo principal espera a un proceso hijo (agente, git, gh: todos con tiempo máximo).
    Un cuelgue en el propio Python deja caducar el latido y el vigilante reinicia el coordinador."""
    ident = (hilo or main_thread()).ident

    def bucle():
        while True:
            time.sleep(PERIODO)
            if _esperando_hijo(sys._current_frames().get(ident)):
                latido_coordinador(estado)

    Thread(target=bucle, daemon=True).start()


def esperar_agentes(estado: Path, futuros) -> None:
    """El bucle sigue respondiendo mientras los agentes trabajan en paralelo."""
    pendientes = set(futuros)
    while pendientes:
        latido_coordinador(estado)
        _, pendientes = wait(pendientes, timeout=PERIODO)


def limpiar_sesion(identificador: str) -> None:
    """Recoge los hijos que abrieron otra sesión, aunque ya sean huérfanos."""
    marca = os.fsencode(f"{SESION}={identificador}")
    while True:
        eliminados = False
        for ruta in Path("/proc").iterdir():
            if not ruta.name.isdecimal():
                continue
            with contextlib.suppress(ProcessLookupError, FileNotFoundError, PermissionError):
                fd = os.pidfd_open(int(ruta.name))
                try:
                    if marca not in (ruta / "environ").read_bytes().split(b"\0"):
                        continue
                    signal.pidfd_send_signal(fd, signal.SIGKILL)
                    espera = select.poll()
                    espera.register(fd, select.POLLIN)
                    espera.poll()
                    eliminados = True
                finally:
                    os.close(fd)
        if not eliminados:
            return


@dataclass
class Servicio:
    cmd: list[str]
    latido: Path
    log: Path
    proyecto: str = ""
    ocupado: Callable[[], bool] = lambda: False
    parada: Path | None = None
    es_panel: bool = False  # sin sesión ni señal al grupo: los trabajos de `lanzar_trabajo` sobreviven al reinicio
    proceso: subprocess.Popen | None = field(default=None, init=False)
    arranque: float = field(default=0, init=False)
    identificador: str = field(default="", init=False)

    def paso(self, lab: Path, caducidad: float = CADUCIDAD) -> None:
        if self.proceso is not None:
            codigo = self.proceso.poll()
            if codigo is None:
                try:
                    edad = time.time() - self.latido.stat().st_mtime
                except FileNotFoundError:
                    edad = caducidad
                if edad < caducidad or time.monotonic() - self.arranque < caducidad:
                    return
                print(f"{self.latido}: latido caducado, reinicio PID {self.proceso.pid}", flush=True)
            if codigo and self.parada and not self.parada.exists():
                # Reutiliza el latido si el disco no admite archivos nuevos.
                caida = self.latido.with_suffix(".caida")
                if not caida.exists():
                    with contextlib.suppress(OSError):
                        if self.latido.exists():
                            self.latido.replace(caida)
                        caida.touch()
            self.detener()
        if (self.parada and self.parada.exists()) or self.ocupado():
            return
        self.latido.parent.mkdir(parents=True, exist_ok=True)
        self.latido.unlink(missing_ok=True)
        env = dict(os.environ, EQUIPO_IA_PROYECTO=self.proyecto, PYTHONUNBUFFERED="1", **{GESTIONADO: "1"})
        if self.es_panel:
            env.pop(SESION, None)
        else:
            self.identificador = env[SESION] = uuid4().hex
        with self.log.open("a", encoding="utf-8") as salida:
            self.proceso = subprocess.Popen(self.cmd, cwd=lab, env=env, stdin=subprocess.DEVNULL,
                                            stdout=salida, stderr=subprocess.STDOUT, start_new_session=True)
        self.arranque = time.monotonic()

    def detener(self) -> None:
        if self.proceso is None:
            return
        enviar = os.kill if self.es_panel else os.killpg
        if self.proceso.poll() is None:
            with contextlib.suppress(ProcessLookupError):
                enviar(self.proceso.pid, signal.SIGINT)
        try:
            self.proceso.wait(timeout=PLAZO_PARADA)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                enviar(self.proceso.pid, signal.SIGKILL)
            self.proceso.wait()
        if self.identificador:
            limpiar_sesion(self.identificador)
        self.proceso = None


class ArranqueRechazado(ValueError):
    """El vigilante ha rechazado la petición de arranque del panel."""


def servidor_panel(base, manejador, estado: Path, puerto: int):
    class ManejadorPanel(manejador):
        def do_POST(self):
            try:
                return super().do_POST()
            except ArranqueRechazado as error:
                return self._json({"ok": False, "mensaje": str(error)})

    if os.environ.get(GESTIONADO) != "1":
        return base(("127.0.0.1", puerto), ManejadorPanel)

    class PanelConLatido(base):
        ultimo = float("-inf")

        def service_actions(self):
            ahora = time.monotonic()
            if ahora - self.ultimo >= PERIODO:
                latir(estado / f"panel-{puerto}.latido")
                self.ultimo = ahora

    return PanelConLatido(("127.0.0.1", puerto), ManejadorPanel)


def pedir_arranque(E, nombre: str) -> bool:
    estado = E.LAB / "estado"
    if sys.platform.startswith("linux") and (estado / "vigilante.lock").is_file():
        with cerrojo(estado) as libre:
            if not libre:
                try:
                    seleccionar(E, [nombre], conservar=True)
                except ValueError as error:
                    raise ArranqueRechazado(str(error)) from error
                return True
    if not E.coordinador_activo(nombre):
        try:
            with laboratorio.plaza(estado):
                pass  # El hijo volverá a comprobar la disponibilidad al arrancar.
        except SystemExit as error:
            raise ArranqueRechazado(str(error)) from error
    return False


def _pendiente(ruta):
    """Una solicitud explícita reserva plaza hasta el primer arranque o dos ciclos."""
    try:
        return time.time() - (ruta / "ARRANCAR").stat().st_mtime < 2 * PERIODO
    except FileNotFoundError:
        return False


def proyectos(E):
    if nombres := E.proyectos():
        return {n: E.PROYECTOS / n / "estado" for n in nombres}
    return {"": E.LAB / "estado"} if (E.LAB / "config.json").is_file() else {}


def seleccionados(E, rutas):
    """Prioriza los coordinadores vivos y completa las plazas por orden de proyecto."""
    activos = [n for n in rutas if n and E.coordinador_activo(n)]
    disponibles = [n for n, ruta in rutas.items() if n not in activos and not (ruta / "DETENER").exists()]
    return (activos + disponibles)[:laboratorio.MAX_PROYECTOS]


def seleccionar(E, nombres, parar=False, conservar=False):
    """Valida la petición completa antes de modificar las señales de parada."""
    with laboratorio.bloqueo(E.LAB / "estado", "seleccion"):
        rutas = proyectos(E)
        elegidos = set(nombres)
        if desconocidos := elegidos - rutas.keys():
            raise ValueError(f"Proyectos desconocidos: {', '.join(sorted(desconocidos))}")
        if parar:
            for nombre in elegidos:
                rutas[nombre].mkdir(parents=True, exist_ok=True)
                (rutas[nombre] / "ARRANCAR").unlink(missing_ok=True)
                (rutas[nombre] / "DETENER").touch()
            return
        vivos = {n for n in rutas if n and E.coordinador_activo(n)}
        if conservar:
            elegidos.update(n for n, ruta in rutas.items() if n not in vivos and _pendiente(ruta)
                            and not (ruta / "DETENER").exists())
        if len(elegidos | vivos) > laboratorio.MAX_PROYECTOS:
            raise ValueError("Máximo 2 proyectos activos. Para uno antes de arrancar otro.")
        for nombre, ruta in rutas.items():
            if nombre in elegidos:
                if nombre in nombres and nombre not in vivos:
                    ruta.mkdir(parents=True, exist_ok=True)
                    (ruta / "ARRANCAR").touch()
                (ruta / "DETENER").unlink(missing_ok=True)
            elif nombre not in vivos:
                ruta.mkdir(parents=True, exist_ok=True)
                (ruta / "ARRANCAR").unlink(missing_ok=True)
                (ruta / "DETENER").touch()


def coordinador(E, nombre, estado):
    def ocupado():
        try:
            datos = json.loads((estado / "coordinador.lock").read_text(encoding="utf-8"))
            return E.C.pid_vivo(int(datos["pid"]))
        except (OSError, ValueError, KeyError, TypeError):
            return False

    return Servicio([sys.executable, str(E.LAB / "coordinador.py"), "vigilar"],
                    estado / "coordinador.latido", estado / "vigilar.log", nombre, ocupado, estado / "DETENER")


def vigilar(E, puerto):
    estado = E.LAB / "estado"
    with cerrojo(estado) as disponible:
        if not disponible:
            print("Ya hay un vigilante en marcha.")
            return
        panel = Servicio([sys.executable, str(E.LAB / "equipo.py"), "panel", "--puerto", str(puerto),
                          "--sin-navegador"], estado / f"panel-{puerto}.latido", estado / "panel.log", es_panel=True)
        servicios = {}
        fin = Event()
        anteriores = {s: signal.signal(s, lambda *_: fin.set()) for s in (signal.SIGINT, signal.SIGTERM)}
        try:
            while not fin.is_set():
                rutas = proyectos(E)
                for nombre in servicios.keys() - rutas.keys():
                    servicios.pop(nombre).detener()
                with laboratorio.bloqueo(estado, "seleccion"):
                    elegidos = seleccionados(E, rutas)
                for nombre in elegidos:
                    if nombre in servicios:
                        continue
                    servicios[nombre] = coordinador(E, nombre, rutas[nombre])
                for servicio in (panel, *servicios.values()):
                    if not servicio.es_panel and servicio.proyecto not in elegidos and not servicio.proceso:
                        continue
                    try:
                        servicio.paso(E.LAB)
                    except OSError as exc:
                        print(f"{servicio.log}: {exc}", flush=True)
                dia = date.today() - timedelta(days=1)
                try:
                    autonomo.publicar_resumen(estado, rutas.values(), dia,
                                              lambda t, m: E.C.D.notificar(t, m, E.equipo_cfg()))
                except (OSError, ValueError, sqlite3.Error) as exc:
                    print(f"No pude publicar el resumen diario: {exc}", flush=True)
                fin.wait(PERIODO)
        finally:
            try:
                for servicio in (panel, *servicios.values()):
                    servicio.detener()
            finally:
                for s, manejador in anteriores.items():
                    signal.signal(s, manejador)


def autoarranque(lab: Path, activar: bool, puerto: int) -> None:
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    ident = hashlib.sha256(os.fsencode(lab)).hexdigest()[:16]
    unidad = config / "systemd" / "user" / f"equipo-ia-{ident}.service"
    orden = ["systemctl", "--user"]
    if activar:
        args = (sys.executable, lab / "equipo.py", "vigilante", "--puerto", puerto)
        comando = " ".join(json.dumps(str(arg).replace("%", "%%").replace("$", "$$"), ensure_ascii=False)
                           for arg in args)
        ruta = json.dumps("PATH=" + os.environ.get("PATH", os.defpath).replace("%", "%%"), ensure_ascii=False)
        texto = ("[Unit]\nDescription=Vigilante de Equipo IA\n\n[Service]\n"
                 f"WorkingDirectory={str(lab).replace('%', '%%')}\nEnvironment={ruta}\n"
                 f"ExecStart={comando}\nKillMode=mixed\nRestart=on-failure\nRestartSec=5\n"
                 "\n[Install]\nWantedBy=default.target\n")
        unidad.parent.mkdir(parents=True, exist_ok=True)
        if not unidad.exists() or unidad.read_text(encoding="utf-8") != texto:
            temp = unidad.with_suffix(".tmp")
            temp.write_text(texto, encoding="utf-8")
            temp.replace(unidad)
        subprocess.run([*orden, "daemon-reload"], check=True)
        subprocess.run([*orden, "enable", unidad.name], check=True)
    elif unidad.exists():
        subprocess.run([*orden, "disable", unidad.name], check=True)
        unidad.unlink()
        subprocess.run([*orden, "daemon-reload"], check=True)


def comando(E, args):
    nombre, *resto = args
    p = argparse.ArgumentParser(prog=f"equipo.py {nombre}")
    p.add_argument("--puerto", type=int, default=8765)
    if nombre == "autoarranque":
        grupo = p.add_mutually_exclusive_group(required=True)
        grupo.add_argument("--activar", action="store_true")
        grupo.add_argument("--desactivar", action="store_true")
    else:
        grupo = p.add_mutually_exclusive_group()
        grupo.add_argument("--arrancar", nargs="+", metavar="PROYECTO")
        grupo.add_argument("--parar", nargs="+", metavar="PROYECTO")
    a = p.parse_args(resto)
    if not 1 <= a.puerto <= 65535:
        p.error("el puerto debe estar entre 1 y 65535")
    if not sys.platform.startswith("linux"):
        p.error("disponible en Linux y WSL")
    try:
        if nombre == "autoarranque":
            autoarranque(E.LAB, a.activar, a.puerto)
            print("Autoarranque activado." if a.activar else "Autoarranque desactivado.")
        else:
            if a.arrancar or a.parar:
                seleccionar(E, a.arrancar or a.parar, parar=bool(a.parar))
                if a.parar:
                    return
            vigilar(E, a.puerto)
    except ValueError as exc:
        p.error(str(exc))
    except (OSError, subprocess.CalledProcessError) as exc:
        p.exit(1, f"{nombre}: {exc}\n")
