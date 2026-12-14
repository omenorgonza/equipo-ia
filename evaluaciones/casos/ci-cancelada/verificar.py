import unittest
from runpy import run_path

fallos_ci = run_path("ci.py")["fallos_ci"]


class FallosCI(unittest.TestCase):
    def test_solo_descarta_fallos_de_ejecuciones_canceladas(self):
        def check(numero, conclusion="failure"):
            return {"conclusion": conclusion, "detailsUrl": f"https://github.com/a/b/actions/runs/{numero}/job/6"}

        runs = {
            "1": {"status": "completed", "conclusion": "cancelled"},
            "2": {"status": "completed", "conclusion": "failure"},
            "3": {"status": "in_progress", "conclusion": "cancelled"},
        }
        sin_url = {"conclusion": "failure"}
        checks = [check(1), check(2), check(3), check(4), sin_url, check(2, "success")]
        self.assertEqual(fallos_ci(checks, runs.__getitem__), checks[1:5])


if __name__ == "__main__":
    unittest.main()
