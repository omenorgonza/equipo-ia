"""Ejecuta el vigilante real con dos procesos que emiten latidos sin red."""
import os
import signal
import sqlite3
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from iateam import autonomo as A

DOBLE = """import os, sys, time
from pathlib import Path
proyecto = os.environ.get("EQUIPO_IA_PROYECTO")
base = Path("proyectos") / proyecto / "estado" if proyecto else Path("estado")
nombre = "coordinador" if proyecto else "panel-8765"
(base / f"{nombre}.pid").write_text(str(os.getpid()))
while True:
    (base / f"{nombre}.latido").touch()
    time.sleep(0.05)
"""
VIGILANTE = """import sys
from pathlib import Path
import equipo as E
E.LAB = Path(sys.argv[1])
E.PROYECTOS = E.LAB / "proyectos"
E.C.SV.PERIODO = 0.1
sys.argv[1:] = ["vigilante"]
E.main()
"""


def esperar(leer):
    limite = time.monotonic() + 10
    while time.monotonic() < limite:
        try:
            if resultado := leer():
                return resultado
        except (FileNotFoundError, ValueError):
            pass
        time.sleep(0.05)
    raise AssertionError("El vigilante no produjo el resultado esperado")


def preparar(lab, dia):
    estado = lab / "proyectos" / "demo" / "estado"
    estado.mkdir(parents=True)
    (lab / "config.example.json").write_text("{}")
    (estado.parent / "config.json").write_text("{}")
    with sqlite3.connect(estado / "registro.db") as con:
        con.execute("CREATE TABLE tareas (repo TEXT, issue INTEGER, estado TEXT, actualizada TEXT)")
        A.preparar_resumen(con)
        con.execute("INSERT INTO actividad_diaria VALUES (?, 'Integrado', 'demo/app', 1)", (str(dia),))
        con.execute("INSERT INTO tareas VALUES ('demo/app', 2, 'bloqueada', ?)", (str(dia),))
        con.execute("UPDATE tareas SET estado='pendiente' WHERE issue=2")
        con.execute("UPDATE tareas SET estado='revision' WHERE issue=2")
        con.execute("INSERT INTO tareas VALUES ('demo/app', 3, 'bloqueada', ?)", (str(dia),))
    for archivo in ("coordinador.py", "equipo.py"):
        (lab / archivo).write_text(DOBLE)
    return estado


def ensayo(lab):
    dia = date.today() - timedelta(days=1)
    estado = preparar(lab, dia)
    cmd = [sys.executable, "-c", VIGILANTE, str(lab)]
    env = dict(os.environ, EQUIPO_IA_NOTIFICAR="0")
    supervisor = subprocess.Popen(cmd, env=env)
    try:
        def pid_coordinador():
            return int((estado / "coordinador.pid").read_text())

        primero = esperar(pid_coordinador)
        panel = lab / "estado" / "panel-8765.pid"
        pid_panel = esperar(lambda: int(panel.read_text()))
        otro = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=10, check=True)
        assert "Ya hay un vigilante" in otro.stdout, otro.stdout
        os.kill(primero, signal.SIGKILL)
        segundo = esperar(lambda: pid_coordinador() != primero and pid_coordinador())
        print(f"Coordinador simulado recuperado · PID {primero} → {segundo}")
        os.kill(pid_panel, signal.SIGKILL)
        esperar(lambda: int(panel.read_text()) != pid_panel)
        informe = lab / "estado" / "resumenes" / f"{dia}.md"
        texto = esperar(informe.read_text)
        for entrada in ("Integrado: demo/app#1", "Desbloqueado: demo/app#2", "Pendiente: demo/app#3"):
            assert entrada in texto, texto
        print(texto, end="")
    finally:
        if supervisor.poll() is None:
            supervisor.terminate()
        supervisor.wait(timeout=10)


if __name__ == "__main__":
    with TemporaryDirectory(dir=Path.cwd()) as carpeta:
        ensayo(Path(carpeta))
