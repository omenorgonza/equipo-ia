import unittest
from runpy import run_path

nota = run_path("calificacion.py")["nota"]


class Nota(unittest.TestCase):
    def test_resultados_mixtos(self):
        casos = [True, False, 6.5, {"nota": 8}, {"ok": True}, {"nota": 0, "ok": True}]
        self.assertEqual(nota(iter(casos)), 5.75)

    def test_extremos_y_valores_invalidos(self):
        self.assertEqual(nota([12, -1, {}, "inválido"]), 2.5)
        self.assertEqual(nota(None), 0.0)
        self.assertEqual(nota(iter(())), 0.0)


if __name__ == "__main__":
    unittest.main()
