"""Vista compartida con dos coordinadores y turnos reales en un laboratorio temporal."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import panel
from iateam import laboratorio, panel_motores


def pintar(resultado):
    """Ejecuta las funciones reales de la vista con los datos del panel."""
    pagina = Path(panel.__file__).with_suffix(".html").read_text(encoding="utf-8")
    esc = next(linea for linea in pagina.splitlines() if linea.startswith("function esc("))
    inicio = pagina.index("function htmlCompartidos(")
    funcion = pagina[inicio:pagina.index("\n}", inicio) + 2]
    args = json.dumps([resultado["coordinador"]["proyectos"], resultado["compartidos"]])
    codigo = f"{esc}\n{funcion}\nconsole.log(htmlCompartidos(...{args}))"
    return subprocess.check_output(["node", "-e", codigo], encoding="utf-8")


class MotoresCompartidos(unittest.TestCase):
    def test_dos_proyectos(self):
        with tempfile.TemporaryDirectory() as carpeta:
            lab = Path(carpeta)
            estado = lab / "estado"
            estado.mkdir()
            (estado / "sesiones-agentes.json").write_text('{"Claude":{"comprobar":4102444800}}')
            (estado / "cuotas.json").write_text('{"Codex":{"renueva":4102444800}}')
            cfg = {"agentes": {"Qwen4": {"proveedor": "ollama", "modelo": "qwen4", "etiqueta": "Qwen4"}}}

            def progreso(nombre):
                return {1: {"issue": 1, "agente": "Qwen4", "motor": "Qwen4", "papel": "autor",
                            "esperando_turno": nombre == "B"}}

            with patch.multiple(panel.E, LAB=lab, proyectos=lambda: ["A", "B"],
                                cfg_proyecto=lambda n: cfg, coordinador_activo=lambda n: True), \
                    patch.multiple(panel, leer_progreso=progreso, cacheado=lambda *a: None,
                                   metricas_agente=lambda *a: {}, motores_sin_cuota=lambda *a: []), \
                    laboratorio.turno(estado, "ollama", 1, "A", 1, "Qwen4", "autor", None, None):
                with patch.object(laboratorio, "_intentar", side_effect=AssertionError("bloqueo del panel")):
                    resultado = panel.estado_motores()
            self.assertEqual(resultado["coordinador"]["proyectos"], ["A", "B"])
            filas = {f["motor"]: f for f in resultado["compartidos"]}
            self.assertEqual(filas["Qwen4"]["ocupantes"], [{"proyecto": "A", "numero": 1}])
            self.assertEqual(filas["Qwen4"]["esperan"], [{"proyecto": "B", "numero": 1}])
            self.assertTrue(filas["Claude"]["sin_sesion"])
            self.assertTrue(filas["Codex"]["sin_cuota"])
            self.assertFalse(laboratorio.ocupantes(estado))
            if shutil.which("node"):
                self.assertIn("<strong>Claude</strong> · Sin ocupante · <b>Sin sesión</b>", pintar(resultado))

    def test_pausas_vencidas(self):
        with tempfile.TemporaryDirectory() as carpeta:
            estado = Path(carpeta)
            (estado / "sesiones-agentes.json").write_text('{"Claude":{"comprobar":99}}')
            (estado / "cuotas.json").write_text('{"Codex":{"renueva":100}}')
            agentes = {"Codex": {"nombre": "Codex", "sin_cuota": [{"renueva": 99}]}}
            with patch.object(panel_motores.time, "time", return_value=100):
                fila, = panel_motores.resumen(estado, agentes, [])
            self.assertEqual(fila["motor"], "Codex")
            self.assertFalse(fila["sin_cuota"])

    def test_sin_estado(self):
        with tempfile.TemporaryDirectory() as carpeta:
            estado = Path(carpeta) / "estado"
            cfg = {"agentes": {"qwen": {"proveedor": "ollama", "modelo": "qwen4", "etiqueta": "qwen"}}}
            with patch.multiple(panel.E, LAB=estado.parent, proyectos=lambda: ["A"],
                                cfg_proyecto=lambda n: cfg, coordinador_activo=lambda n: True), \
                    patch.multiple(panel, leer_progreso=lambda n: {}, cacheado=lambda *a: None,
                                   metricas_agente=lambda *a: {}, motores_sin_cuota=lambda *a: []):
                resultado = panel.estado_motores()
            fila, = resultado["compartidos"]
            self.assertEqual(fila["ocupantes"], [])
            self.assertFalse(fila["sin_sesion"])
            self.assertFalse(estado.exists())
            if shutil.which("node"):
                html = pintar(resultado)
                self.assertIn("<strong>qwen</strong> · Sin ocupante", html)
                self.assertNotIn("Sin sesión", html)
