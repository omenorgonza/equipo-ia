"""Vista compartida con dos coordinadores y turnos reales en un laboratorio temporal."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import panel
from iateam import laboratorio, panel_motores


class MotoresCompartidos(unittest.TestCase):
    def test_dos_proyectos(self):
        with tempfile.TemporaryDirectory() as carpeta:
            lab = Path(carpeta)
            estado = lab / "estado"
            estado.mkdir()
            (estado / "sesiones-agentes.json").write_text('{"Claude":{"comprobar":123}}')
            (estado / "cuotas.json").write_text('{"Codex":{"renueva":456}}')
            cfg = {"agentes": {"Qwen4": {"proveedor": "ollama", "modelo": "qwen4"}}}

            def progreso(nombre):
                return {1: {"issue": 1, "agente": "Qwen4", "motor": "Qwen4", "papel": "autor",
                            "esperando_turno": nombre == "B"}}

            with patch.multiple(panel.E, LAB=lab, proyectos=lambda: ["A", "B"],
                                cfg_proyecto=lambda n: cfg, coordinador_activo=lambda n: True), \
                    patch.multiple(panel, leer_progreso=progreso, cacheado=lambda *a: None,
                                   metricas_agente=lambda *a: {}, motores_sin_cuota=lambda *a: []), \
                    laboratorio.turno(estado, "ollama", 1, "A", 1, "Qwen4", "autor", None, None):
                resultado = panel.estado_motores()
            self.assertEqual(resultado["coordinador"]["proyectos"], ["A", "B"])
            filas = {f["motor"]: f for f in resultado["compartidos"]}
            self.assertEqual(filas["Qwen4"]["ocupantes"], [{"proyecto": "A", "numero": 1}])
            self.assertEqual(filas["Qwen4"]["esperan"], [{"proyecto": "B", "numero": 1}])
            self.assertTrue(filas["Claude"]["sin_sesion"])
            self.assertTrue(filas["Codex"]["sin_cuota"])
            self.assertFalse(laboratorio.ocupantes(estado))

    def test_sin_estado(self):
        with tempfile.TemporaryDirectory() as carpeta:
            estado = Path(carpeta) / "estado"
            agentes = {"Qwen4": {"nombre": "Qwen4", "sin_cuota": []}}
            fila, = panel_motores.resumen(estado, agentes, [])
            self.assertEqual(fila["ocupantes"], [])
            self.assertFalse(fila["sin_sesion"])
            self.assertFalse(estado.exists())
