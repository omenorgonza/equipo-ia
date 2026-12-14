import os
import select
import signal
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from iateam import vigilante as V


DOBLE = """
import signal, subprocess, sys, time
from pathlib import Path

def salir(*_):
    Path("limpieza").touch()
    sys.exit(0)

signal.signal(signal.SIGINT, salir if sys.argv[1] == "normal" else signal.SIG_IGN)
agente = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                          start_new_session=True)
Path("agente.tmp").write_text(str(agente.pid))
Path("agente.tmp").replace("agente.pid")
time.sleep(60)
"""


@unittest.skipUnless(sys.platform.startswith("linux"), "vigilante de Linux y WSL")
class VigilanteTest(unittest.TestCase):
    def setUp(self):
        self.estado = Path(self.enterContext(TemporaryDirectory(dir=Path.cwd())))

    def test_latido_viejo_reinicia_proceso_vivo(self):
        ruta = self.estado / "coordinador.latido"
        servicio = V.Servicio([sys.executable, "-c", "import time; time.sleep(60)"],
                              ruta, self.estado / "vigilar.log")
        self.addCleanup(servicio.detener)
        servicio.paso(self.estado)
        original = servicio.proceso
        ruta.touch()
        servicio.paso(self.estado)
        self.assertIs(servicio.proceso, original)
        viejo = time.time() - 70
        os.utime(ruta, (viejo, viejo))
        servicio.arranque -= 70
        servicio.paso(self.estado)
        self.assertIsNotNone(original.returncode)
        self.assertNotEqual(servicio.proceso.pid, original.pid)

    def test_detener_limpia_agentes_en_otra_sesion(self):
        for modo in ("normal", "forzado"):
            with self.subTest(modo=modo):
                lab = self.estado / modo
                lab.mkdir()
                servicio = V.Servicio([sys.executable, "-c", DOBLE, modo], lab / "latido", lab / "log")
                self.addCleanup(servicio.detener)
                servicio.paso(lab)
                coordinador = servicio.proceso
                pid = lab / "agente.pid"
                limite = time.monotonic() + 5
                while not pid.exists() and time.monotonic() < limite:
                    time.sleep(0.01)
                fd = os.pidfd_open(int(pid.read_text()))
                self.addCleanup(os.close, fd)
                with patch.object(V, "PLAZO_PARADA", 1):
                    servicio.detener()
                espera = select.poll()
                espera.register(fd, select.POLLIN)
                self.assertTrue(espera.poll(0), "el agente sigue vivo")
                self.assertEqual((lab / "limpieza").exists(), modo == "normal")
                self.assertEqual(coordinador.returncode, 0 if modo == "normal" else -signal.SIGKILL)

    def test_un_vigilante_por_instalacion(self):
        with V.cerrojo(self.estado) as primero:
            with V.cerrojo(self.estado) as segundo:
                self.assertTrue(primero)
                self.assertFalse(segundo)
        with V.cerrojo(self.estado) as despues:
            self.assertTrue(despues)

    def test_parar_inhibe_el_reinicio_hasta_borrar_la_senal(self):
        parada = self.estado / "DETENER"
        servicio = V.Servicio([sys.executable, "-c", "import time; time.sleep(60)"],
                              self.estado / "latido", self.estado / "log", parada=parada)
        self.addCleanup(servicio.detener)
        parada.touch()
        servicio.paso(self.estado)
        self.assertIsNone(servicio.proceso)
        parada.unlink()
        servicio.paso(self.estado)
        self.assertIsNotNone(servicio.proceso)

    def test_autoarranque_idempotente(self):
        with patch.dict(os.environ, XDG_CONFIG_HOME=str(self.estado)), patch.object(V.subprocess, "run") as run:
            V.autoarranque(self.estado, True, 9876)
            unidad, = self.estado.glob("systemd/user/*.service")
            antes = unidad.stat().st_mtime_ns
            V.autoarranque(self.estado, True, 9876)
            self.assertEqual(antes, unidad.stat().st_mtime_ns)
            self.assertIn('"--puerto" "9876"', unidad.read_text())
            V.autoarranque(self.estado, False, 9876)
            run.reset_mock()
            V.autoarranque(self.estado, False, 9876)
            self.assertFalse(unidad.exists())
            run.assert_not_called()
