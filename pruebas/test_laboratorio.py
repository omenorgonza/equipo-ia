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

    def test_tercer_coordinador_rechazado_hasta_liberar_plaza(self):
        from iateam.laboratorio import plaza

        with plaza(self.estado):
            with plaza(self.estado), self.assertRaisesRegex(SystemExit, "2 proyectos"):
                with plaza(self.estado):
                    self.fail("Entró el tercero")
            with plaza(self.estado):
                pass

    def test_actualizacion_simultanea_un_pull_dos_reinicios(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from unittest.mock import Mock
        import coordinador as C

        salida = Barrier(2)
        cfg = {"actualizacion": {"modo": "automatica"}, "git_bin": ["git"]}
        head = "anterior"

        def novedades(*args, **kwargs):
            return dict(head=head, remoto="nuevo", nuevo=head != "nuevo", sin_cargar=head == "nuevo",
                        arranque="anterior")

        def git(_gb, _lab, orden, *args, **kwargs):
            nonlocal head
            if orden == "merge":
                head = "nuevo"
            return SimpleNamespace(returncode=0, stdout="main" if orden == "symbolic-ref" else "")

        def revisar():
            salida.wait(5)
            return C.revisar_actualizacion(cfg)

        with patch.multiple(C, LAB=self.estado, CODIGO_ARRANQUE="anterior", novedades_lab=novedades,
                            _traer_si_toca=Mock(), tareas_en_curso_lab=Mock(return_value=[]),
                            doing_tablero=Mock(return_value=[]), cambios_locales_lab=Mock(return_value=[]),
                            comprobacion_humo=Mock(return_value=(True, "")), log=Mock(),
                            _actualizacion={}, PAUSA_ACTUALIZACION=""), \
                patch.object(C.D, "sha_codigo", side_effect=lambda *_: head), \
                patch.object(C.D, "_git", side_effect=git) as llamadas, ThreadPoolExecutor(2) as grupo:
            futuros = [grupo.submit(revisar) for _ in range(2)]
            self.assertEqual([f.result(5) for f in futuros], ["reiniciar", "reiniciar"])
            self.assertEqual(sum(c.args[2] == "merge" for c in llamadas.call_args_list), 1)
            C._traer_si_toca.assert_called_once()
            C.comprobacion_humo.assert_called_once()

    def test_otra_version_remota_tras_actualizacion_del_companero(self):
        import coordinador as C
        from unittest.mock import Mock

        cfg = {"actualizacion": {"modo": "automatica"}, "git_bin": ["git"]}
        nov = dict(head="r1", remoto="r2", nuevo=True, sin_cargar=True, arranque="base")
        res = dict(ok=True, estado="hecha", texto="actualizado")
        with patch.multiple(C, LAB=self.estado, CODIGO_ARRANQUE="base", novedades_lab=Mock(return_value=nov),
                            tareas_en_curso_lab=Mock(return_value=[]), doing_tablero=Mock(return_value=[]),
                            actualizar_lab=Mock(return_value=res), registrar_actualizacion=Mock(), log=Mock(),
                            _actualizacion={}, PAUSA_ACTUALIZACION=""), patch.object(C.D, "sha_codigo", return_value="r1"):
            C._guardar_estado_actualizacion(reiniciar_a="r1")
            self.assertEqual(C.revisar_actualizacion(cfg), "reiniciar")
            C.actualizar_lab.assert_called_once()
