"""Pruebas unitarias de herramientas/tamanos.py (el trinquete de R1) con un repositorio ficticio en una carpeta
temporal: no lee git ni toca herramientas/tamanos.json."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERRAMIENTAS = Path(__file__).resolve().parents[1] / "herramientas"
if str(HERRAMIENTAS) not in sys.path:
    sys.path.insert(0, str(HERRAMIENTAS))

import tamanos  # noqa: E402


class Trinquete(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.raiz = Path(self._tmp.name)
        self.registro = self.raiz / "tamanos.json"

    def tearDown(self):
        self._tmp.cleanup()

    def escribir(self, ruta: str, lineas: int) -> None:
        (self.raiz / ruta).write_text("x = 1\n" * lineas, encoding="utf-8")

    def ejecutar(self, topes: dict, *args: str) -> tuple[int, str]:
        self.registro.write_text(json.dumps(topes), encoding="utf-8")
        rutas = sorted(p.name for p in self.raiz.glob("*.py"))
        salida = io.StringIO()
        with mock.patch.object(tamanos, "RAIZ", self.raiz), \
                mock.patch.object(tamanos, "REGISTRO", self.registro), \
                mock.patch.object(tamanos, "archivos_python", return_value=rutas), \
                mock.patch.object(sys, "argv", ["tamanos.py", *args]), \
                contextlib.redirect_stdout(salida):
            codigo = tamanos.main()
        return codigo, salida.getvalue()

    def test_dentro_de_los_topes(self):
        self.escribir("grande.py", 10)
        self.escribir("nuevo.py", 5)
        codigo, salida = self.ejecutar({"grande.py": 10})
        self.assertEqual(codigo, 0)
        self.assertIn("cumplen", salida)

    def test_crecer_por_encima_del_tope_falla(self):
        self.escribir("grande.py", 11)
        codigo, salida = self.ejecutar({"grande.py": 10})
        self.assertEqual(codigo, 1)
        self.assertIn("grande.py: 11 líneas", salida)

    def test_modulo_nuevo_sobre_el_limite_falla(self):
        self.escribir("nuevo.py", tamanos.LIMITE + 1)
        codigo, _ = self.ejecutar({})
        self.assertEqual(codigo, 1)

    def test_actualizar_baja_el_tope(self):
        self.escribir("grande.py", 7)
        codigo, _ = self.ejecutar({"grande.py": 10}, "--actualizar")
        self.assertEqual(codigo, 0)
        self.assertEqual(json.loads(self.registro.read_text(encoding="utf-8")), {"grande.py": 7})

    def test_sin_actualizar_no_escribe(self):
        self.escribir("grande.py", 7)
        self.ejecutar({"grande.py": 10})
        self.assertEqual(json.loads(self.registro.read_text(encoding="utf-8")), {"grande.py": 10})


if __name__ == "__main__":
    unittest.main()
