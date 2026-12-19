"""Consulta del informe desde el panel, sin servidor ni red."""

import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import panel
from iateam import historial


class EvaluarEquipo(unittest.TestCase):
    def setUp(self):
        carpeta = TemporaryDirectory(dir=".")
        self.addCleanup(carpeta.cleanup)
        self.raiz = Path(carpeta.name)
        self.estado = self.raiz / "demo" / "estado"
        self.estado.mkdir(parents=True)
        (self.estado.parent / "config.json").write_text("{}")

    def consultar(self):
        peticion = object.__new__(panel.Manejador)
        peticion.headers = {"Host": "localhost"}
        peticion.path = "/api/proyecto/demo/evaluar-equipo"
        peticion._json = Mock()

        def archivos():
            return {p: (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                    for p in self.raiz.rglob("*")}

        antes = archivos()
        with patch.object(panel.E, "PROYECTOS", self.raiz), patch.object(panel.E.T, "Tablero") as tablero, \
                patch.object(panel, "gh_json") as gh, patch("subprocess.Popen") as proceso:
            peticion.do_GET()
        tablero.assert_not_called()
        gh.assert_not_called()
        proceso.assert_not_called()
        self.assertEqual(antes, archivos())
        peticion._json.assert_called_once()
        return peticion._json.call_args.args[0]

    def test_vacio(self):
        datos = self.consultar()
        self.assertEqual(datos["equipo"].count("sin datos"), 4)
        self.assertEqual(datos["autores"], {})
        self.assertEqual(datos["revisores"], {})

    def test_solo_lectura_y_roles(self):
        con = sqlite3.connect(self.estado / "registro.db")
        con.execute("CREATE TABLE actividad_diaria (repo, issue, tipo, fecha)")
        con.execute("CREATE TABLE tareas (repo, issue)")
        con.execute("INSERT INTO tareas VALUES ('org/a', 1)")
        con.commit()
        con.close()
        (self.estado / "vigilar.log").write_text(
            "[2026-01-01 12:00:00] Ciclo: {'revision': [1]}\n"
            "#1: 'local' falló (sin cambios); intento 2/3\n"
            "#1: escala de 'local' al senior 'pro': revisión\n"
            "#2: revisión 1 (pro): 0 hallazgo(s) bloqueante(s)\n", encoding="utf-8")
        datos = self.consultar()
        self.assertEqual(datos["equipo"], historial.informe(self.estado))
        self.assertIn("Sin intervención humana: 1 de 1", datos["equipo"])
        self.assertIn("sin cambios (1)", datos["equipo"])
        self.assertEqual(datos["autores"], {"local": {"reintentos": 1, "relevos": 1}})
        self.assertEqual(datos["revisores"], {"pro": 1})
