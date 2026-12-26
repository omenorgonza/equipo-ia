"""Lanzadores de Windows para la instalación actual de IA-Team en WSL."""
import argparse
import os
import socket
import subprocess
import sys
from pathlib import Path
from time import sleep

from iateam import vigilante

ABRIR = "Abrir IA-Team.cmd"
ESTADO = "Estado IA-Team.cmd"
INICIO = "IA-Team.cmd"
MARCA = b"@rem IA-Team #537\r\n"
URL = "http://127.0.0.1:8765/"


def carpetas():
    """Respeta la redirección del escritorio a OneDrive."""
    script = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
              "[Environment]::GetFolderPath('DesktopDirectory'); "
              "[Environment]::GetFolderPath('Startup')")
    rutas = subprocess.check_output(
        ["powershell.exe", "-NoProfile", "-Command", script], encoding="utf-8").splitlines()
    if len(rutas) != 2 or not all(rutas):
        raise ValueError("Windows no pudo localizar el Escritorio y la carpeta de Inicio.")
    return tuple(Path(subprocess.check_output(
        ["wslpath", "-u", ruta], encoding="utf-8").strip()) for ruta in rutas)


def _destino(distro):
    listado = subprocess.check_output(["wsl.exe", "-l", "-v"]).decode("utf-16-le")
    for linea in listado.lstrip("\ufeff").splitlines():
        fila = linea.strip()
        predeterminada = fila.startswith("*")
        columnas = fila.removeprefix("*").rsplit(None, 2)
        if len(columnas) == 3 and columnas[0].strip().casefold() == distro.casefold():
            return None if predeterminada else columnas[0].strip()
    return distro


def _cmd(lab, distro, orden):
    def citar(valor):
        if any(c in valor for c in '"\r\n'):
            raise ValueError("Nombre incompatible con un acceso de Windows.")
        return '"' + valor.replace("%", "%%") + '"'

    destino = f" -d {citar(distro)}" if distro else ""
    base = f'wsl.exe{destino} --cd {citar(str(lab))} --exec'
    orden = f"python3 equipo.py {orden}"
    pausa = "pause"
    if orden != "python3 equipo.py proyectos":
        # WSL puede devolver cero sin ejecutar la orden. Solo el shell de Linux confirma el éxito.
        orden = f'sh -c "{orden} && exit 42 || exit 1"'
        pausa = "if errorlevel 42 if not errorlevel 43 exit /b 0\r\npause\r\nexit /b 1"
    return MARCA + (f"@echo off\r\nsetlocal DisableDelayedExpansion\r\nchcp 65001 >nul\r\n"
                    f"{base} {orden}\r\n{pausa}\r\n").encode("utf-8")


def _propio(ruta):
    if ruta.is_symlink() or not ruta.is_file():
        return False
    with ruta.open("rb") as archivo:
        return archivo.readline() == MARCA


def instalar(lab, distro, escritorio, inicio, con_inicio=False):
    archivos = {escritorio / ABRIR: "accesos abrir", escritorio / ESTADO: "proyectos"}
    if con_inicio:
        archivos[inicio / INICIO] = "accesos abrir --sin-navegador"
    for ruta in archivos:
        if (ruta.exists() or ruta.is_symlink()) and not _propio(ruta):
            raise FileExistsError(f"Ya existe un archivo ajeno en {ruta}")
    distro = _destino(distro)
    for ruta, orden in archivos.items():
        datos = _cmd(lab, distro, orden)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_bytes(datos)


def quitar(escritorio, inicio):
    for ruta in (escritorio / ABRIR, escritorio / ESTADO, inicio / INICIO):
        if _propio(ruta):
            ruta.unlink()


def _esperar_panel():
    for _ in range(100):
        try:
            with socket.create_connection(("127.0.0.1", 8765), timeout=0.2):
                break
        except OSError:
            sleep(0.2)
    else:
        raise TimeoutError("El panel aún no responde. Comprueba estado/panel.log.")


def abrir(equipo, sin_navegador=False):
    estado = equipo.LAB / "estado"
    with vigilante.cerrojo(estado) as libre:
        pass
    if libre:
        with (estado / "vigilante.log").open("ab") as log:
            subprocess.Popen(
                [sys.executable, "-u", "equipo.py", "vigilante"], cwd=equipo.LAB,
                start_new_session=True, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
    _esperar_panel()
    if not sin_navegador:
        subprocess.Popen(["explorer.exe", URL])


def comando(equipo, args):
    parser = argparse.ArgumentParser(prog="equipo.py accesos")
    acciones = parser.add_subparsers(dest="accion", required=True)
    acciones.add_parser("instalar").add_argument("--inicio", action="store_true")
    acciones.add_parser("quitar")
    acciones.add_parser("abrir").add_argument("--sin-navegador", action="store_true")
    opciones = parser.parse_args(args)
    distro = os.environ.get("WSL_DISTRO_NAME")
    if not distro:
        parser.error("Ejecuta esta orden desde Ubuntu en WSL.")
    try:
        if opciones.accion == "abrir":
            return abrir(equipo, opciones.sin_navegador)
        escritorio, inicio = carpetas()
        if opciones.accion == "quitar":
            quitar(escritorio, inicio)
            print("Accesos de IA-Team retirados.")
        else:
            instalar(equipo.LAB, distro, escritorio, inicio, opciones.inicio)
            print(f"Accesos de IA-Team instalados en {escritorio}.")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Error de accesos de Windows en WSL: {exc}\n")
