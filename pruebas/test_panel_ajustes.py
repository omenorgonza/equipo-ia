"""POST de gestión automática sin abrir sockets."""

import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import panel
from iateam import panel_ajustes


class Ajustes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=".")
        self.addCleanup(tmp.cleanup)
        self.lab = Path(tmp.name)
        self.proyecto = self.lab / "proyectos" / "demo"
        self.proyecto.mkdir(parents=True)
        self.ruta = self.proyecto / "config.json"
        self.cfg = {"repo": "org/demo", "autonomo": {"activo": False, "otra": {"x": 1}}}
        self.ruta.write_text(json.dumps(self.cfg), encoding="utf-8")

    def post(self, datos):
        cuerpo = json.dumps(datos).encode()
        h = object.__new__(panel.Manejador)
        h.path = "/api/proyecto/demo/autonomo"
        h.headers = {"Host": "localhost", "X-Token": panel.TOKEN, "Content-Length": str(len(cuerpo))}
        h.rfile = io.BytesIO(cuerpo)
        h._json = lambda respuesta, codigo: (respuesta, codigo)
        with patch.object(panel.E, "PROYECTOS", self.proyecto.parent), patch.object(panel.E, "LAB", self.lab):
            return h.do_POST()

    def test_guardar_y_parar(self):
        datos = {"activo": True, "max_a_la_vez": 5, "max_integraciones_dia": 20}
        r, codigo = self.post(datos)
        self.assertEqual(codigo, 200)
        self.assertEqual(r["max_integraciones_dia"], 20)
        self.cfg["autonomo"].update(datos)
        self.assertEqual(json.loads(self.ruta.read_text()), self.cfg)
        self.assertEqual(self.post({"parar": True})[1], 200)
        self.cfg["autonomo"]["activo"] = False
        self.assertEqual(json.loads(self.ruta.read_text()), self.cfg)
        self.assertEqual(list(self.lab.iterdir()), [self.proyecto.parent])

    def test_rechaza_sin_escribir(self):
        for clave, valores in (("activo", [1, "true"]), ("max_a_la_vez", [0, 6, True, 2.5]),
                               ("max_integraciones_dia", [-1, 51, False, "3", 1.5])):
            for valor in valores:
                with self.subTest(clave=clave, valor=valor):
                    r, codigo = self.post({"activo": True, clave: valor})
                    self.assertEqual(codigo, 400)
                    self.assertIn(clave, r["error"])
                    self.assertEqual(json.loads(self.ruta.read_text()), self.cfg)

    def test_cupo(self):
        r = panel_ajustes.estado(self.proyecto, self.cfg)
        self.assertEqual((r["integraciones_hoy"], r["max_integraciones_dia"]), (0, 3))
        ruta = self.proyecto / "estado" / "integraciones.json"
        self.assertFalse(ruta.exists())
        ruta.parent.mkdir()
        for fecha, esperado in (("2000-01-01", 0), (time.strftime("%Y-%m-%d"), 4)):
            ruta.write_text(json.dumps({"fecha": fecha, "n": 4}))
            r, codigo = self.post({"max_integraciones_dia": 0})
            self.assertEqual(codigo, 200)
            self.assertEqual((r["integraciones_hoy"], r["max_integraciones_dia"]), (esperado, 0))
