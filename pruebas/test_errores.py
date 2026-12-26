"""Avisos de alcance al fallar la CI."""

import unittest

from iateam.errores import aviso_prueba_ci


class AvisoPruebaCI(unittest.TestCase):
    def test_prueba_fuera_de_la_tarjeta(self):
        ruta = "frontend/tests/movements.spec.ts"
        log = f"1) [chromium] › {ruta}:24:5 › movimientos"
        aviso = aviso_prueba_ci(log, ["frontend/src/*"])
        self.assertIn(ruta, aviso)
        self.assertIn("ampliar la tarjeta", aviso)
        self.assertEqual(aviso_prueba_ci(log, ["frontend/tests/*"]), "")

    def test_fallo_de_codigo(self):
        self.assertEqual(aviso_prueba_ci("Error en frontend/src/app.ts:10", ["backend/*"]), "")
