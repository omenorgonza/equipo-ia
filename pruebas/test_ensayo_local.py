"""Entrega del autor con grupos simulados."""

import subprocess
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from herramientas.grupos_afectados import seleccionar, todos_los_grupos
from iateam import ensayo_local as local


class EnsayoLocal(unittest.TestCase):
    def setUp(self):
        self.equipo = MagicMock()
        self.equipo.cfg = {"ensayo_local": True, "timeout_agente_s": 90}
        self.equipo.cambios.return_value = ["panel.py"]
        self.autor = MagicMock(return_value=(subprocess.CompletedProcess([], 0), {}))
        self.ejecutar = self.simular("ejecutar")
        self.log = self.simular("log")

    def simular(self, nombre):
        parche = patch.object(local, nombre)
        self.addCleanup(parche.stop)
        return parche.start()

    def entregar(self, *codigos):
        resultados = []
        for codigo in codigos:
            r = subprocess.CompletedProcess([], codigo, "detalle del fallo", "error")
            r.timeout = codigo == -9
            resultados.append(r)
        self.ejecutar.side_effect = resultados
        resultado = local.entrega(self.equipo, 42, "codex", Path(local.__file__).resolve().parents[1],
                                  "base", {"archivos": ["*"]}, "tarea", self.autor)
        self.assertIs(resultado, self.autor.return_value)
        self.assertEqual(self.ejecutar.call_count, len(codigos))

    def test_verde_mismos_grupos_que_ci(self):
        archivos = ["panel.py", "diagnosticos.py", "docs/ensayo.md"]
        self.equipo.cambios.return_value = archivos
        grupos = seleccionar(archivos, todos_los_grupos())["grupos"]
        self.entregar(*([0] * len(grupos)))
        self.assertEqual([int(c.args[0][3]) for c in self.ejecutar.call_args_list], grupos)
        self.autor.assert_called_once_with("tarea")

    def test_reintenta_con_log_y_recalcula(self):
        self.equipo.cambios.side_effect = [["panel.py"], ["diagnosticos.py"]]
        self.entregar(1, 0, 0)
        self.assertEqual(self.autor.call_count, 2)
        self.assertIn("detalle del fallo", self.autor.call_args.args[0])

    def test_dos_rojos_siguen_a_verificacion(self):
        self.entregar(1, 1)
        self.assertEqual(self.autor.call_count, 2)
        self.assertIn("segundo fallo", self.log.call_args.args[0])

    def test_tiempo_agotado(self):
        self.entregar(-9)
        self.autor.assert_called_once_with("tarea")
        self.assertIn("tiempo agotado", self.log.call_args.args[0])

    def test_desactivado(self):
        self.equipo.cfg["ensayo_local"] = False
        self.entregar()
        self.equipo.cambios.assert_not_called()

    def test_documentacion(self):
        self.equipo.cambios.return_value = ["docs/ensayo.md"]
        self.entregar()
