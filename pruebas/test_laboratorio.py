"""Turnos de proveedores entre coordinadores independientes."""
import multiprocessing
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from iateam.laboratorio import ocupantes, turno


def _trabajar(estado, proyecto, esperando, dentro, salir):
    with turno(estado, "local", 1, proyecto, 42, "qwen", "autor", esperando.set, lambda: None):
        dentro.set()
        salir.wait(15)


class Turnos(unittest.TestCase):
    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.estado = Path(carpeta.name)

    def iniciar(self, proyecto):
        ctx = multiprocessing.get_context("spawn")
        esperando, dentro, salir = (ctx.Event() for _ in range(3))
        proceso = ctx.Process(target=_trabajar, args=(self.estado, proyecto, esperando, dentro, salir))
        proceso.start()
        self.addCleanup(proceso.join, 5)
        self.addCleanup(proceso.kill)
        return proceso, esperando, dentro, salir

    def test_espera_y_registro(self):
        primero, _, dentro, salir = self.iniciar("uno")
        self.assertTrue(dentro.wait(5))
        segundo, espera, entra, termina = self.iniciar("dos")
        self.assertTrue(espera.wait(5))
        self.assertFalse(entra.wait(0.25))
        self.assertEqual(ocupantes(self.estado), [
            dict(pid=primero.pid, proyecto="uno", issue=42, proveedor="local", agente="qwen", papel="autor")
        ])
        salir.set()
        self.assertTrue(entra.wait(5))
        self.assertEqual(ocupantes(self.estado)[0]["pid"], segundo.pid)
        termina.set()
        for proceso in (primero, segundo):
            proceso.join(5)
            self.assertEqual(proceso.exitcode, 0)
        self.assertEqual(ocupantes(self.estado), [])

    def test_muerte_libera_ranura(self):
        primero, _espera, dentro, _salir = self.iniciar("uno")
        self.assertTrue(dentro.wait(5))
        primero.kill()
        primero.join(5)
        self.assertLess(primero.exitcode, 0)
        self.assertEqual(ocupantes(self.estado), [])
        segundo, _, entra, salir = self.iniciar("dos")
        self.assertTrue(entra.wait(5))
        salir.set()
        segundo.join(5)
        self.assertEqual(segundo.exitcode, 0)

    def test_dos_ranuras_y_otro_proveedor(self):
        def reservar(proveedor):
            return turno(self.estado, proveedor, 2, "uno", 1, "motor", "revisor", self.fail, self.fail)

        with reservar("a"), reservar("a"), reservar("b"):
            self.assertCountEqual([r["proveedor"] for r in ocupantes(self.estado)], ["a", "a", "b"])

    def test_turno_sin_proyecto_ni_repo(self):
        import coordinador as C

        procesador = SimpleNamespace(cfg={"agentes": {"codex": {"proveedor": "codex"}}, "max_por_proveedor": 1})
        with patch.multiple(C, PROYECTO=None, LAB=self.estado), patch.object(C, "progreso_motor") as motor:
            with C.Procesador.turno(procesador, 7, "codex", "revisor"):
                motor.assert_called_once_with(7, "codex", "revisor")
                self.assertEqual(ocupantes(C.estado_lab_dir())[0]["proyecto"], self.estado.name)
            motor.assert_called_with(7, None)
            self.assertEqual(ocupantes(C.estado_lab_dir()), [])
