import unittest
from runpy import run_path

ordenar = run_path("orden.py")["ordenar"]


class OrdenIntegracion(unittest.TestCase):
    def test_dependencias_encadenadas(self):
        tarjetas = [{"id": 8, "depende_de": [4, 5]}, {"id": 4, "depende_de": [3]},
                    {"id": 5, "depende_de": []}, {"id": 3, "depende_de": [99]}]
        self.assertEqual(ordenar(tarjetas), [5, 3, 4, 8])

    def test_prioriza_posicion_entre_disponibles(self):
        tarjetas = [{"id": 8, "depende_de": [4]}, {"id": 4, "depende_de": []}, {"id": 2, "depende_de": []}]
        self.assertEqual(ordenar(tarjetas), [4, 8, 2])

    def test_ciclo(self):
        with self.assertRaises(ValueError):
            ordenar([{"id": 1, "depende_de": [2]}, {"id": 2, "depende_de": [1]}])


if __name__ == "__main__":
    unittest.main()
