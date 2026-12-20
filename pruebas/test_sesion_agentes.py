"""Regresión de la revisión de la #400."""
from contextlib import ExitStack, nullcontext
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

import coordinador as C
from iateam import sesion_agentes as S

ERROR = ('{"type":"result","subtype":"success","is_error":true,"result":"Failed to authenticate: '
         'this login reached its time limit and cannot be renewed. Run claude auth login to continue."}')


class Sesion(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.wt = Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(patch.object(C, "ESTADO", self.wt))
        self.reloj = stack.enter_context(patch.object(S.time, "time", return_value=1000))
        self.status = stack.enter_context(patch.object(S.subprocess, "run"))
        self.cfg = {"agentes": {"claude": {"proveedor": "anthropic", "bin": ["claude"]},
                                "local": {"proveedor": "ollama"}},
                    "revision": {"rondas_minimas": 1, "reservas": {"claude": "local"}}}
        self.p = MagicMock()
        self.p.cfg = self.cfg
        self.p._reserva_revisor.side_effect = lambda *a: C.Procesador._reserva_revisor(self.p, *a)
        self.p.turno.side_effect = lambda *a: nullcontext()
        self.p.git.run.return_value = ""
        self.p._criterio.return_value = []
        for nombre in ("log", "cocina_registrar", "prompt_revisor", "estandares_revision"):
            stack.enter_context(patch.object(C, nombre))
        stack.enter_context(patch.object(C, "revisor_de", return_value="claude"))
        self.invocar = stack.enter_context(patch.object(C, "invocar_agente"))

    def ronda(self):
        return C.Procesador._ronda(self.p, None, 400, "t", {}, "autor", self.wt, "main",
                                   {}, {}, False, [], 1, "cambios", 1)["revisor"]

    def test_reserva_aviso_y_recuperacion(self):
        fallo = CompletedProcess([], 1, ERROR, "")
        ok = CompletedProcess([], 0, '{"veredicto":"aprobada"}', "")
        claude = CompletedProcess([], 0, '{"type":"result","result":"{\\"veredicto\\":\\"aprobada\\"}"}', "")
        self.invocar.side_effect = [(r, {}) for r in (fallo, ok, ok, ok, ok, claude)]
        self.assertEqual(self.ronda(), "local")
        self.assertTrue(C.sin_sesion(self.cfg, "claude"))
        S.registrar(self.wt, "claude", self.p.gh.comentar)
        self.assertEqual(self.ronda(), "local")
        self.status.assert_not_called()
        self.reloj.return_value += S.INTERVALO
        self.status.return_value = CompletedProcess([], 0, '{"loggedIn":false}', "")
        self.assertEqual(self.ronda(), "local")
        self.assertEqual(self.ronda(), "local")
        self.status.assert_called_once()
        self.reloj.return_value += S.INTERVALO
        self.status.return_value = CompletedProcess([], 0, '{"loggedIn":true}', "")
        self.assertEqual(self.ronda(), "claude")
        self.assertEqual([c.args[1] for c in self.invocar.call_args_list], ["claude"] + ["local"] * 4 + ["claude"])
        self.p.gh.comentar.assert_called_once()
        self.assertIn("claude auth login", self.p.gh.comentar.call_args.args[1])

    def test_sin_reserva_queda_en_pausa(self):
        self.cfg["revision"]["reservas"] = {}
        self.invocar.return_value = CompletedProcess([], 1, ERROR, ""), {}
        with self.assertRaises(C.Bloqueo) as fallo:
            self.ronda()
        self.assertIn("Sin sesión", fallo.exception.causa)
        self.invocar.assert_called_once()
        self.status.assert_not_called()

    def test_otro_fallo_no_caduca_la_sesion(self):
        self.assertFalse(S.caducada(CompletedProcess([], 1, "", "error de conexión")))
        self.assertFalse(S.caducada(CompletedProcess([], 0, ERROR, "")))

    def test_dos_proyectos_comparten_sesion_y_aviso(self):
        a, b = (self.wt / "proyectos" / p / "estado" for p in "ab")
        aviso = MagicMock()
        S.registrar(a, "claude", aviso)
        with patch.object(C, "ESTADO", b):
            self.invocar.return_value = (CompletedProcess([], 0, '{"veredicto":"aprobada"}', ""), {})
            self.assertEqual(self.ronda(), "local")
            self.assertEqual(self.invocar.call_args.args[1], "local")
            S.registrar(b, "claude", aviso)
        aviso.assert_called_once()
        self.status.assert_not_called()

    def test_sesion_antigua_se_recupera_para_ambos(self):
        a, b = (self.wt / "proyectos" / p / "estado" for p in "ab")
        S.D._escribir(a / S.ARCHIVO, {"claude": {"comprobar": 1100, "avisado": True}})
        self.assertTrue(S.sin_sesion(b, self.cfg, "claude", dict))
        self.reloj.return_value = 1200
        self.status.return_value = CompletedProcess([], 0, '{"loggedIn":true}', "")
        self.assertFalse(S.sin_sesion(b, self.cfg, "claude", dict))
        self.assertFalse(S.sin_sesion(a, self.cfg, "claude", dict))
        self.status.assert_called_once()

    def test_dos_proyectos_comparten_cuota_y_aviso(self):
        a, b = (self.wt / "proyectos" / p / "estado" for p in "ab")
        for estado in (a, b):
            with patch.object(C, "ESTADO", estado), patch.object(C, "reloj", return_value=1000):
                if estado == b:
                    self.invocar.return_value = (CompletedProcess([], 0, '{"veredicto":"aprobada"}', ""), {})
                    self.assertEqual(self.ronda(), "local")
                    self.assertEqual(self.invocar.call_args.args[1], "local")
                C.Procesador._pausar_revisor_por_cuota(self.p, 466, "claude", "")
        self.p.gh.comentar.assert_called_once()
