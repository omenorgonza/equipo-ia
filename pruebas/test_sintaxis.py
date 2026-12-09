"""Todos los módulos Python del equipo compilan (en memoria: no escribe .pyc). Detecta en segundos el error de
sintaxis que antes solo aparecía al final del ensayo completo."""

import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
CARPETAS = (RAIZ, RAIZ / "herramientas", RAIZ / "pruebas", RAIZ / "pruebas-dobles",
            RAIZ / "repo-plantilla" / ".equipo-ia")


class Sintaxis(unittest.TestCase):
    def test_modulos_compilan(self):
        rutas = sorted(r for c in CARPETAS for r in c.glob("*.py"))
        self.assertTrue(any(r.name == "coordinador.py" for r in rutas))
        for ruta in rutas:
            with self.subTest(modulo=str(ruta.relative_to(RAIZ))):
                compile(ruta.read_text(encoding="utf-8"), str(ruta), "exec")


if __name__ == "__main__":
    unittest.main()
