"""Simula las carpetas de Windows y el arranque desde WSL."""
import io
import os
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
        with patch.object(A.subprocess, "check_output", side_effect=respuestas * 5), patch("sys.stdout"):
            A.comando(self.equipo, ["instalar"])
            self.assertFalse(self.inicio.exists())
            for _ in range(2):
                A.comando(self.equipo, ["instalar", "--inicio"])
            self.assertEqual({p.name for p in self.escritorio.iterdir()}, {A.ABRIR, A.ESTADO})
            self.assertEqual(list(self.inicio.iterdir()), [self.inicio / A.INICIO])
            abrir = (self.escritorio / A.ABRIR).read_text(encoding="utf-8")
            self.assertIn(f'-d "Ubuntu" --cd "{self.equipo.LAB}"', abrir)
            self.assertIn("equipo.py accesos abrir", abrir)
            self.assertIn("equipo.py vigilante", (self.inicio / A.INICIO).read_text(encoding="utf-8"))
            ajeno = self.escritorio / A.ESTADO
            ajeno.write_bytes(b"personal")
            with self.assertRaises(FileExistsError):
                A.instalar(self.equipo.LAB, "Ubuntu", self.escritorio, self.inicio)
            for _ in range(2):
                A.comando(self.equipo, ["quitar"])
            self.assertEqual(list(self.escritorio.iterdir()), [ajeno])
            self.assertEqual(ajeno.read_bytes(), b"personal")
            self.assertFalse(list(self.inicio.iterdir()))

    def test_abrir_dos_veces(self):
        with patch.object(A.socket, "create_connection"), patch.object(A.subprocess, "Popen") as abrir, \
                patch.object(A.vigilante, "vigilar") as vigilar:
            A.abrir(self.equipo)
            with A.vigilante.cerrojo(self.equipo.LAB / "estado") as libre:
                self.assertTrue(libre)
                A.abrir(self.equipo)
            vigilar.assert_called_once_with(self.equipo, 8765)
            self.assertEqual(abrir.call_count, 2)
            abrir.assert_called_with(["explorer.exe", "http://127.0.0.1:8765/"])

    def test_fuera_de_wsl(self):
        del os.environ["WSL_DISTRO_NAME"]
        with patch.object(A, "carpetas") as carpetas, patch("sys.stderr", new_callable=io.StringIO) as error:
            with self.assertRaises(SystemExit):
                A.comando(self.equipo, ["instalar"])
            self.assertIn("WSL", error.getvalue())
            carpetas.assert_not_called()
            self.assertFalse(self.escritorio.exists())
