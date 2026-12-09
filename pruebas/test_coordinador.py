"""Pruebas unitarias rápidas de funciones puras de coordinador.py (sin red, sin git, sin config.json)."""

import contextlib
import io
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import coordinador as C  # noqa: E402


class NormalizarBool(unittest.TestCase):
    def test_valores_reconocidos(self):
        self.assertTrue(C.normalizar_bool(True))
        self.assertFalse(C.normalizar_bool(False))
        self.assertFalse(C.normalizar_bool("No"))
        self.assertFalse(C.normalizar_bool(" false "))
        self.assertTrue(C.normalizar_bool("sí"))
        self.assertTrue(C.normalizar_bool(1))
        self.assertFalse(C.normalizar_bool(0))

    def test_ausente_usa_defecto_sin_aviso(self):
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            self.assertTrue(C.normalizar_bool())
            self.assertFalse(C.normalizar_bool(C.AUSENTE, False))
        self.assertEqual(salida.getvalue(), "")

    def test_null_explicito_usa_defecto_con_aviso(self):
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            self.assertFalse(C.normalizar_bool(None, False, "prueba_unitaria_null"))
        self.assertIn("prueba_unitaria_null", salida.getvalue())


class ParsearIssue(unittest.TestCase):
    CUERPO = ("### Objetivo\nHacer X\n\n"
              "### Agente\nClaude\n\n"
              "### Archivos permitidos\n- `a.py`\n- docs/*.md\n\n"
              "### Criterios de aceptación\n_No response_\n\n"
              "### Dependencias\n- #3\n- #7\n")

    def test_secciones(self):
        d = C.parsear_issue(self.CUERPO)
        self.assertEqual(d["objetivo"], "Hacer X")
        self.assertEqual(d["agente"], "claude")
        self.assertEqual(d["archivos"], ["a.py", "docs/*.md"])
        self.assertEqual(d["criterios"], "")
        self.assertEqual(d["dependencias"], [3, 7])
        self.assertEqual(d["prueba"], "")
        self.assertEqual(d["subtareas"], [])
        self.assertIsNone(d["madre"])

    def test_cuerpo_vacio(self):
        d = C.parsear_issue("")
        self.assertEqual(d["archivos"], [])
        self.assertEqual(d["dependencias"], [])


class ConstruirPrompt(unittest.TestCase):
    def test_incluye_tarea_y_pruebas_unitarias(self):
        datos = {"objetivo": "Hacer X", "archivos": ["a.py"], "criterios": ""}
        p = C.construir_prompt(7, "Título", datos)
        self.assertIn("=== TAREA (issue #7) ===", p)
        self.assertIn("- a.py", p)
        self.assertIn("(vacío)", p)
        self.assertIn("python3 -m unittest discover -s pruebas -q", p)
        self.assertNotIn("Lecciones que el equipo", p)


class ExtraerJson(unittest.TestCase):
    def test_ultimo_objeto_con_la_clave(self):
        texto = 'antes {"a": 1} y ```json\n{"veredicto": "cambios"}\n``` luego {"veredicto": "aprobada"}'
        self.assertEqual(C.extraer_json(texto, "veredicto"), {"veredicto": "aprobada"})

    def test_sin_clave(self):
        self.assertIsNone(C.extraer_json('{"a": 1} {roto', "veredicto"))
        self.assertIsNone(C.extraer_json("", "veredicto"))


class DiffLineas(unittest.TestCase):
    def test_cambio_simple(self):
        self.assertEqual(C.diff_lineas("a\nb\n", "a\nc\n"), ["@@ -1,2 +1,2 @@", " a", "-b", "+c"])

    def test_salto_final_cuenta(self):
        lineas = C.diff_lineas("a\n", "a")
        self.assertIn(C.SIN_SALTO_FINAL, lineas)

    def test_sin_cambios(self):
        self.assertEqual(C.diff_lineas("igual\n", "igual\n"), [])


class Redactar(unittest.TestCase):
    def test_oculta_credenciales(self):
        texto = ("ghp_abcdefghijklmnop sk-ant-abcd1234xyz Authorization: Bearer abcdefgh12345 "
                 "api_key=secreto123")
        r = C.redactar(texto)
        # Ningún secreto completo sobrevive (se comprueba la cola, que nunca se conserva).
        for cola in ("cdefghijklmnop", "1234xyz", "abcdefgh12345", "secreto123"):
            self.assertNotIn(cola, r)
        # Se conservan solo prefijos cortos para reconocer el tipo de credencial.
        self.assertRegex(r, r"ghp_ab(?![A-Za-z0-9])")
        self.assertIn("Bearer ***", r)
        self.assertIn("api_key=***", r)


class KbSugerido(unittest.TestCase):
    def test_valores(self):
        self.assertEqual(C.kb_sugerido(32768), 42)
        self.assertEqual(C.kb_sugerido(1000), 4)
        self.assertIsNone(C.kb_sugerido(None))
        self.assertIsNone(C.kb_sugerido(0))


if __name__ == "__main__":
    unittest.main()
