import os
import signal
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from iateam import vigilante as V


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
        self.assertEqual(original.returncode, -signal.SIGKILL)
        self.assertNotEqual(servicio.proceso.pid, original.pid)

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
