"""Pruebas unitarias de iateam/sistema.py (R3, #198): las utilidades de base movidas desde coordinador.py siguen
funcionando igual y coordinador.py las reexporta (los demás módulos y los ensayos usan `C.ejecutar`, `C.log`…)."""

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import coordinador as C  # noqa: E402
from iateam import sistema as S  # noqa: E402

REEXPORTADOS = ("ENV_PREFIJOS_PROHIBIDOS", "IS_WIN", "_paginas_json", "_print_lock", "ahora", "ejecutar",
                "ejecutar_en_directo", "entorno_limpio", "env_con_pwd", "expandir", "fusionar", "log", "matar_arbol",
                "pid_vivo", "redactar", "reloj", "resolver_bin")


class Reexportacion(unittest.TestCase):
    def test_coordinador_reexporta_lo_mismo(self):
        for nombre in REEXPORTADOS:
            with self.subTest(nombre=nombre):
                self.assertIs(getattr(C, nombre), getattr(S, nombre))

    def test_sistema_no_importa_coordinador(self):
        texto = (RAIZ / "iateam" / "sistema.py").read_text(encoding="utf-8")
        self.assertNotRegex(texto, r"(?m)^\s*(import|from)\s+coordinador\b")


class Registro(unittest.TestCase):
    def test_log_con_hora(self):
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            S.log("hola")
        self.assertRegex(salida.getvalue(), r"^\[\d\d:\d\d:\d\d\] hola\n$")

    def test_reloj_simulado(self):
        with mock.patch.dict(os.environ, {"EQUIPO_AHORA": "1234.5"}):
            self.assertEqual(S.reloj(), 1234.5)
        with mock.patch.dict(os.environ, {"EQUIPO_AHORA": "no-es-un-numero"}):
            self.assertIsInstance(S.reloj(), float)


class Datos(unittest.TestCase):
    def test_fusionar_anidado_sin_tocar_la_base(self):
        base = {"a": 1, "b": {"x": 1, "y": 2}}
        r = S.fusionar(base, {"b": {"y": 3}, "c": 4})
        self.assertEqual(r, {"a": 1, "b": {"x": 1, "y": 3}, "c": 4})
        self.assertEqual(base, {"a": 1, "b": {"x": 1, "y": 2}})

    def test_paginas_json_concatenadas(self):
        self.assertEqual(S._paginas_json('[1, 2]\n[3]  {"no": "lista"} []'), [1, 2, 3])
        self.assertEqual(S._paginas_json(None), [])

    def test_redactar(self):
        texto = S.redactar("Bearer abcdefghijkl api_key=secreto ghp_abcdefghijk")
        self.assertNotIn("abcdefghijkl", texto)
        self.assertNotIn("secreto", texto)
        self.assertIn("ghp_ab…", texto)


class Procesos(unittest.TestCase):
    def test_expandir_y_resolver_python(self):
        self.assertEqual(S.expandir(["{python}", "-V"]), [sys.executable, "-V"])
        self.assertEqual(S.resolver_bin(["{python}", "-V"]), [sys.executable, "-V"])
        self.assertEqual(S.resolver_bin([]), [])

    def test_entorno_limpio_quita_claves_de_pago(self):
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "x", "OTRA_COSA": "y"}):
            env = S.entorno_limpio()
        self.assertNotIn("ANTHROPIC_API_KEY", env)
        self.assertEqual(env["OTRA_COSA"], "y")
        self.assertEqual(env["GIT_TERMINAL_PROMPT"], "0")

    def test_env_con_pwd(self):
        self.assertIsNone(S.env_con_pwd(None, None))
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(S.env_con_pwd({"A": "1"}, Path(d)), {"A": "1", "PWD": os.path.abspath(d)})

    def test_ejecutar(self):
        r = S.ejecutar(["{python}", "-c", "import sys; print(sys.stdin.read().upper())"], stdin_text="hola")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "HOLA"))
        self.assertEqual(S.ejecutar(["no-existe-este-ejecutable-201"]).returncode, 127)
        with self.assertRaises(RuntimeError):
            S.ejecutar(["{python}", "-c", "raise SystemExit(3)"], comprobar=True)

    def test_ejecutar_tiempo_maximo(self):
        r = S.ejecutar(["{python}", "-c", "import time; time.sleep(30)"], timeout=1)
        self.assertEqual(r.returncode, -9)
        self.assertTrue(getattr(r, "timeout", False))

    def test_ejecutar_en_directo_entrega_lineas_redactadas(self):
        lineas = []
        r = S.ejecutar_en_directo(["{python}", "-c", "print('uno'); print('token ghp_abcdefghijk')"],
                                  al_linea=lineas.append)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(lineas[0], "uno")
        # El filtro conserva el prefijo «ghp_ab» seguido de «…» y elimina el resto del token.
        self.assertEqual(lineas[1], "token ghp_ab…")
        self.assertNotIn("cdefghijk", lineas[1])

    def test_pid_vivo(self):
        self.assertTrue(S.pid_vivo(os.getpid()))
        self.assertFalse(S.pid_vivo(0))


if __name__ == "__main__":
    unittest.main()
