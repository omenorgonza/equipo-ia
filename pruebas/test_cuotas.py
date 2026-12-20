"""Cuotas compartidas y migración de pausas locales."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import diagnosticos as D
from iateam.cuotas import _respaldo_cuotas


class Cuotas(unittest.TestCase):
    def test_migracion_conserva_espera_mayor_y_aviso(self):
        with TemporaryDirectory() as lab:
            a, b = (Path(lab) / "proyectos" / p / "estado" for p in "ab")
            D._escribir(a / D.CUOTAS, {"claude": {"renueva": 2000, "avisado_sin_cuota": True}})
            D._escribir(b / D.CUOTAS, {"claude": {"renueva": 3000}, "otro": {"renueva": 4000}})
            respaldo = _respaldo_cuotas()
            self.assertTrue(respaldo.motor_sin_cuota(b, "claude", 2500))
            self.assertTrue(D.marcar_disponible(a, "claude")["avisado_sin_cuota"])
            self.assertEqual(respaldo.leer_cuotas(b), {"otro": {"renueva": 4000}})
            respaldo.registrar_sin_cuota(b, "claude", "Claude", "autor", "", 5000)
            self.assertTrue(D.motor_sin_cuota(a, "claude", 5100))

    def test_ruta_antigua_lee_y_actualiza_la_cuota_comun(self):
        with TemporaryDirectory() as lab:
            a, b = (Path(lab) / "proyectos" / p / "estado" for p in "ab")
            D.registrar_sin_cuota(a, "claude", "Claude", "autor", "", 1000)
            local = a / D.CUOTAS
            self.assertEqual(D._leer(local), D.leer_cuotas(b))
            D.marcar_avisado(b, "claude")
            self.assertTrue(D._leer(local)["claude"]["avisado_sin_cuota"])
            local.write_text("{}", encoding="utf-8")
            self.assertEqual(D.leer_cuotas(b), {})
