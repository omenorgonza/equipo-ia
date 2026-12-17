"""Recuperación y escalado del autor local sin arrancar procesos reales."""
from pathlib import Path
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import Mock, patch

import coordinador as C
from iateam import motor_local as ML


class MotorLocal(unittest.TestCase):
    def setUp(self):
        self.ag = {"proveedor": "ollama", "modelo": "ollama/qwen", "bin": ["opencode"]}
        self.cfg = {"ollama_url": "http://127.0.0.1:11434", "timeout_agente_s": 1,
                    "agentes": {"local-plus": self.ag, "claude": {"activo": True}},
                    "cadena_escalado": ["local-plus", "claude"], "escalar_fallos": True}
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.wt = Path(carpeta.name)
        self.simular(C, "cocina_registrar")
        self.sondeo = self.simular(C, "ollama_disponible", return_value=(True, ""))
        self.arranque = self.simular(ML, "arrancar")
        self.simular(ML.time, "sleep")
        self.simular(C, "ollama_ps", return_value=[])
        self.simular(C, "instalar_estandares")
        self.simular(C, "quitar_estandares")
        self.simular(C, "VigiaFuera").return_value.revisar.return_value = ([], None)
        self.lanzar = self.simular(C, "ejecutar_en_directo", return_value=CompletedProcess([], 0, "", ""))

    def simular(self, objeto, nombre, **kw):
        parche = patch.object(objeto, nombre, **kw)
        self.addCleanup(parche.stop)
        return parche.start()

    def invocar(self):
        return C.invocar_agente(self.cfg, "local-plus", self.wt, "", self.wt / "prompt", cocina=(351, "autor"))

    def test_arranca_una_vez(self):
        self.sondeo.side_effect = [(False, ""), (True, ""), (True, "")]
        self.invocar()
        self.arranque.assert_called_once()
        self.lanzar.assert_called_once()

    def comprobar_escalado(self, motivo):
        p = object.__new__(C.Procesador)
        p.cfg, p.repo = self.cfg, "demo"
        p._escalar_si_agotado = Mock()
        p._tiempos = Mock(return_value={})
        p.gh = Mock()
        p.gh.issue.return_value = {"body": ""}
        self.cfg["revision"] = {"senior": "claude"}
        for nombre, ag in self.cfg["agentes"].items():
            ag["etiqueta"] = f"agent:{nombre}"
        p._preparar_reintento = Mock()
        with self.assertRaises(ML.NoDisponible) as error:
            self.invocar()
        fallo = error.exception
        p._procesar = Mock(side_effect=[fallo, "hecha"])
        with patch.object(C, "obtener", return_value={"agente": "local-plus"}), patch.object(C, "actualizar"), \
                patch.object(C, "progreso_agente"), patch.object(C, "log"):
            self.assertEqual(p._procesar_reintentando(None, {"number": 351}, []), "hecha")
        p.gh.comentar.assert_called_once()
        comentario = p.gh.comentar.call_args.args[1]
        self.assertIn("pasa a `claude`", comentario)
        self.assertIn(fallo.causa, comentario)
        self.assertIn(motivo, fallo.causa)
        self.assertEqual(C.D.diagnosticar(fallo.causa, 351)["titulo"], "Motor local no disponible")

    def test_no_arranca(self):
        self.sondeo.return_value = False, "timed out"
        self.arranque.return_value.poll.return_value = None
        self.comprobar_escalado("Ollama no responde")
        self.arranque.assert_called_once()
        self.lanzar.assert_not_called()

    def test_memoria(self):
        for codigo, texto in [(1, "CUDA error: shared object initialization failed"),
                              (0, "Error: model requires more system memory")]:
            with self.subTest(texto=texto):
                self.lanzar.return_value = CompletedProcess([], codigo, "", texto)
                self.comprobar_escalado("cargar el modelo")

    def test_ram(self):
        self.ag["ram_minima_gb"] = 21
        with patch.object(ML, "ram_libre_gb", return_value=4.5):
            self.comprobar_escalado("RAM libre")
        self.lanzar.assert_not_called()
        self.arranque.assert_not_called()

    def test_remoto(self):
        self.cfg["ollama_url"] = "http://otro:11434"
        self.sondeo.return_value = False, ""
        self.comprobar_escalado("Ollama no responde")
        self.arranque.assert_not_called()
