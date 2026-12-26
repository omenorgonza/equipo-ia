"""Simula las carpetas de Windows y el arranque desde WSL."""
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from iateam import accesos as A


class Accesos(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        perfil = Path(tmp.name)
        self.escritorio = perfil / "OneDrive" / "Desktop"
        self.inicio = perfil / "AppData" / "Startup"
        self.equipo = SimpleNamespace(LAB=perfil / "Laboratorio de Óscar")
        entorno = patch.dict(os.environ, USERPROFILE=str(perfil), WSL_DISTRO_NAME="Ubuntu")
        entorno.start()
        self.addCleanup(entorno.stop)

    def test_instalar_repetir_y_quitar(self):
        respuestas = ["Desktop\r\nStartup\r\n", str(self.escritorio), str(self.inicio)]
        lista = "* Debian    Running  2\r\n  Ubuntu    Running  2".encode("utf-16-le")
        llamadas = (respuestas + [lista]) * 3 + respuestas * 2
        with patch.object(A.subprocess, "check_output", side_effect=llamadas), patch("sys.stdout"):
            A.comando(self.equipo, ["instalar"])
            self.assertFalse(self.inicio.exists())
            for _ in range(2):
                A.comando(self.equipo, ["instalar", "--inicio"])
            self.assertEqual({p.name for p in self.escritorio.iterdir()}, {A.ABRIR, A.ESTADO})
            self.assertEqual(list(self.inicio.iterdir()), [self.inicio / A.INICIO])
            abrir = (self.escritorio / A.ABRIR).read_text(encoding="utf-8")
            self.assertIn(f'-d "Ubuntu" --cd "{self.equipo.LAB}"', abrir)
            self.assertIn("equipo.py accesos abrir", abrir)
            self.assertIn("&& exit 42", abrir)
            self.assertIn("if errorlevel 42 if not errorlevel 43 exit /b 0\npause", abrir)
            inicio = (self.inicio / A.INICIO).read_text(encoding="utf-8")
            self.assertIn("equipo.py accesos abrir --sin-navegador", inicio)
            ajeno = self.escritorio / A.ESTADO
            ajeno.write_bytes(b"personal")
            with self.assertRaises(FileExistsError):
                A.instalar(self.equipo.LAB, "Ubuntu", self.escritorio, self.inicio)
            for _ in range(2):
                A.comando(self.equipo, ["quitar"])
            self.assertEqual(list(self.escritorio.iterdir()), [ajeno])
            self.assertEqual(ajeno.read_bytes(), b"personal")
            self.assertFalse(list(self.inicio.iterdir()))

    def test_distribucion_predeterminada(self):
        lista = "  NAME          STATE    VERSION\r\n* Ubuntu-24.04  Running  2\r\n"
        with patch.object(A.subprocess, "check_output", return_value=lista.encode("utf-16")) as wsl:
            A.instalar(self.equipo.LAB, "Ubuntu-24.04", self.escritorio, self.inicio, True)
            wsl.assert_called_once_with(["wsl.exe", "-l", "-v"])
        for ruta in (self.escritorio / A.ABRIR, self.escritorio / A.ESTADO, self.inicio / A.INICIO):
            self.assertIn("wsl.exe --cd", ruta.read_text(encoding="utf-8"))

    def test_distribucion_secundaria(self):
        lista = "* Ubuntu  Running  2\r\n  Ubuntu-Óscar  Running  2\r\n"
        with patch.object(A.subprocess, "check_output", return_value=lista.encode("utf-16-le")):
            A.instalar(self.equipo.LAB, "ubuntu-óscar", self.escritorio, self.inicio)
        self.assertIn('wsl.exe -d "Ubuntu-Óscar" --cd', (self.escritorio / A.ABRIR).read_text())

    def test_abrir_dos_veces(self):
        with patch.object(A.socket, "create_connection") as conectar, \
                patch.object(A, "sleep"), patch.object(A.subprocess, "Popen") as lanzar:
            conectar.side_effect = [OSError(), conectar.return_value, conectar.return_value]
            A.abrir(self.equipo)
            self.assertEqual(conectar.call_count, 2)
            self.assertEqual(lanzar.call_count, 2)
            proceso = lanzar.call_args_list[0]
            self.assertEqual(proceso.args[0], [sys.executable, "-u", "equipo.py", "vigilante"])
            self.assertTrue(proceso.kwargs["start_new_session"])
            self.assertEqual(proceso.kwargs["stdin"], A.subprocess.DEVNULL)
            self.assertEqual(proceso.kwargs["stdout"].name, str(self.equipo.LAB / "estado/vigilante.log"))
            self.assertEqual(proceso.kwargs["stderr"], A.subprocess.STDOUT)
            lanzar.assert_called_with(["explorer.exe", A.URL])
            lanzar.reset_mock()
            with A.vigilante.cerrojo(self.equipo.LAB / "estado") as libre:
                self.assertTrue(libre)
                A.abrir(self.equipo)
            lanzar.assert_called_once_with(["explorer.exe", A.URL])

    def test_inicio_sin_navegador(self):
        with patch.object(A.socket, "create_connection") as conectar, patch.object(A.subprocess, "Popen") as lanzar:
            A.comando(self.equipo, ["abrir", "--sin-navegador"])
            conectar.assert_called_once()
            lanzar.assert_called_once()
            self.assertTrue(lanzar.call_args.kwargs["start_new_session"])

    def test_fuera_de_wsl(self):
        del os.environ["WSL_DISTRO_NAME"]
        with patch.object(A, "carpetas") as carpetas, patch("sys.stderr", new_callable=io.StringIO) as error:
            with self.assertRaises(SystemExit):
                A.comando(self.equipo, ["instalar"])
            self.assertIn("WSL", error.getvalue())
            carpetas.assert_not_called()
            self.assertFalse(self.escritorio.exists())
