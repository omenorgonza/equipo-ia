"""Pruebas de iateam/ci.py (#259)."""
import json
import unittest

from iateam import ci as CI


class GhFalso:
    def __init__(self, runs):
        self.runs, self.llamadas = runs, 0

    def run(self, *args):
        self.llamadas += 1
        rid = args[1].rsplit("/", 1)[1]
        return json.dumps(self.runs[rid])


def check(run_id):
    return {"name": "ensayos", "detailsUrl": f"https://github.com/o/r/actions/runs/{run_id}/job/1"}


class TestCiCancelada(unittest.TestCase):
    def setUp(self):
        CI._cancelada.clear()

    def test_ejecucion_cancelada_no_cuenta(self):
        gh = GhFalso({"11": {"status": "completed", "conclusion": "cancelled"}})
        self.assertTrue(CI.de_ejecucion_cancelada(gh, "o/r", check(11)))

    def test_ejecucion_fallida_de_verdad_cuenta(self):
        gh = GhFalso({"12": {"status": "completed", "conclusion": "failure"}})
        self.assertFalse(CI.de_ejecucion_cancelada(gh, "o/r", check(12)))

    def test_en_curso_y_sin_url_cuentan(self):
        gh = GhFalso({"13": {"status": "in_progress", "conclusion": None}})
        self.assertFalse(CI.de_ejecucion_cancelada(gh, "o/r", check(13)))
        self.assertFalse(CI.de_ejecucion_cancelada(gh, "o/r", {"name": "ensayos"}))

    def test_consulta_una_vez_por_ejecucion(self):
        gh = GhFalso({"14": {"status": "completed", "conclusion": "cancelled"}})
        CI.de_ejecucion_cancelada(gh, "o/r", check(14))
        CI.de_ejecucion_cancelada(gh, "o/r", check(14))
        self.assertEqual(gh.llamadas, 1)

    def test_error_de_github_cuenta_como_siempre(self):
        class GhRoto:
            def run(self, *a):
                raise RuntimeError("red")
        self.assertFalse(CI.de_ejecucion_cancelada(GhRoto(), "o/r", check(15)))


if __name__ == "__main__":
    unittest.main()
