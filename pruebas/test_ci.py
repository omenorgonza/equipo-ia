"""Pruebas de iateam/ci.py (#259)."""
import json
import os
import unittest
from unittest.mock import Mock, patch
from pathlib import Path

import coordinador as C
from iateam import ci as CI, niveles as NV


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


def ejec(run_id, conclusion="", status="COMPLETED", nombre="ensayos"):
    return {"name": nombre, "status": status, "conclusion": conclusion, "startedAt": f"2026-12-14T00:00:{run_id % 60:02d}Z",
            "detailsUrl": f"https://github.com/o/r/actions/runs/{run_id}/job/9"}


class TestEstadoRollup(unittest.TestCase):
    """#259: la ejecución cancelada por `ensayo:completo` no deja la tarea en «CI en rojo»."""
    REQ = {"ensayos", "unitarias"}

    def estado(self, rollup, cancelada=lambda c: False):
        return NV.estado_ci(NV.checks_vigentes(rollup, self.REQ, cancelada), self.REQ)

    def test_cancelada_en_rojo_y_nueva_en_curso_es_pendiente(self):
        rollup = [ejec(100, "FAILURE"), ejec(100, "CANCELLED", nombre="unitarias"),
                  ejec(101, "", "IN_PROGRESS"), ejec(101, "SUCCESS", nombre="unitarias")]
        self.assertEqual(self.estado(rollup), "pendiente")
        self.assertEqual(self.estado(list(reversed(rollup))), "pendiente")  # no depende del orden

    def test_cancelada_en_rojo_y_nueva_en_verde_es_verde(self):
        rollup = [ejec(101, "SUCCESS"), ejec(101, "SUCCESS", nombre="unitarias"), ejec(100, "FAILURE")]
        self.assertEqual(self.estado(rollup), "verde")

    def test_cancelada_detectada_por_la_api_no_cuenta(self):
        rollup = [ejec(101, "SUCCESS"), ejec(101, "SUCCESS", nombre="unitarias"), ejec(102, "FAILURE")]
        self.assertEqual(self.estado(rollup, lambda c: "/runs/102/" in c["detailsUrl"]), "verde")

    def test_unica_ejecucion_roja_de_verdad_es_rojo(self):
        rollup = [ejec(100, "FAILURE"), ejec(100, "SUCCESS", nombre="unitarias")]
        self.assertEqual(self.estado(rollup), "rojo")

    def test_falta_un_requerido_es_pendiente(self):
        self.assertEqual(self.estado([ejec(100, "SUCCESS")]), "pendiente")

    def test_checks_de_otro_sha_no_cuentan(self):  # #340: delega en tablero_lib.estado_ci
        rollup = [ejec(101, "SUCCESS"), ejec(101, "SUCCESS", nombre="unitarias"), ejec(102, "FAILURE")]
        sha_de = lambda c: "nuevo" if "/runs/101/" in c["detailsUrl"] else "viejo"  # noqa: E731
        checks = NV.checks_vigentes(rollup, self.REQ, sha="nuevo", sha_de=sha_de)
        self.assertEqual(NV.estado_ci(checks, self.REQ), "verde")

    def test_empate_contradictorio_es_pendiente(self):
        rollup = [ejec(101, "SUCCESS"), ejec(101, "FAILURE"), ejec(101, "SUCCESS", nombre="unitarias")]
        self.assertEqual(self.estado(rollup), "pendiente")

    def test_sha_desconocido_mas_nuevo_no_es_verde(self):  # revisión #340: ambiguo nunca verde
        rollup = [ejec(100, "SUCCESS"), ejec(101, "FAILURE")]
        sha_de = lambda c: "abc123" if "/runs/100/" in c["detailsUrl"] else None  # noqa: E731
        checks = NV.checks_vigentes(rollup, {"ensayos"}, sha="abc123", sha_de=sha_de)
        self.assertEqual(NV.estado_ci(checks, {"ensayos"}), "pendiente")
        rollup[0]["headSha"] = "abc123"  # mismo caso sin callback: el SHA sale de headSha
        self.assertEqual(NV.T.estado_ci(rollup, "abc123", requeridos={"ensayos"})["estado"], "ambiguo")
        self.assertEqual(NV.estado_ci(NV.checks_vigentes(rollup, {"ensayos"}, sha="abc123"), {"ensayos"}), "pendiente")

    def test_sin_ci_no_es_verde(self):  # misma regla que tablero_lib: sin_ci/ambiguo nunca verde
        self.assertEqual(NV.estado_ci(NV.checks_vigentes([], set()), set()), "pendiente")
        self.assertEqual(NV.estado_ci({}, self.REQ), "pendiente")


class TestEsperarCi(unittest.TestCase):
    def setUp(self):
        self.p = Mock(repo="o/r", cfg={"ci": {"checks": ["ensayos", "unitarias"], "timeout_s": -1}})
        self.p.log_ci.return_value = "fallo"
        self.runs = {"100": {"status": "completed", "conclusion": "cancelled", "head_sha": "abc"},
                     "101": {"status": "completed", "conclusion": "success", "head_sha": "abc"}}
        self.checks = [ejec(100, "FAILURE"), ejec(101, "SUCCESS"), ejec(101, "SUCCESS", nombre="unitarias")]
        self.p.gh.run.side_effect = self.gh
        for nombre in ("log", "progreso_actividad", "obtener", "actualizar"):
            parche = patch.object(C, nombre, return_value={"tiempos": "{}"})
            setattr(self, nombre, parche.start())
            self.addCleanup(parche.stop)

    def gh(self, comando, ruta, *args):
        if comando == "pr":
            return json.dumps({"headRefOid": "abc", "statusCheckRollup": self.checks})
        if "/pulls/" in ruta:
            return json.dumps({"head": {"sha": "abc"}})
        return json.dumps(self.runs[ruta.split("/")[-1]])

    def esperar(self):
        C.Procesador.esperar_ci(self.p, None, 1, 2, "abc")

    def comprobar_espera(self):
        with self.assertRaisesRegex(C.Bloqueo, "no terminó a tiempo") as error:
            self.esperar()
        self.assertNotIn("Reintentar con el agente", error.exception.recuperacion)
        self.actualizar.assert_not_called()

    def test_cancelada_y_verde(self):
        self.esperar()
        self.assertIn("verde", json.loads(self.actualizar.call_args.kwargs["tiempos"])["pruebas"])
        self.assertEqual(self.p.gh.run.call_count, 4)

    @patch.dict(os.environ, FAKE_GH_STATE="simulado")
    def test_rollup_del_simulador_sin_api_de_ejecuciones(self):
        def gh(comando, ruta, *args):
            if "/actions/runs/" in ruta:
                raise RuntimeError(f"api no soportada: {ruta}")
            return self.gh(comando, ruta, *args)

        self.p.gh.run.side_effect = gh
        self.checks.pop(0)
        self.checks[1]["conclusion"] = "FAILURE"
        with self.assertRaisesRegex(C.Bloqueo, "CI en rojo.*unitarias"):
            self.esperar()
        self.assertEqual(json.loads(self.actualizar.call_args.kwargs["tiempos"])["ci_fallo"], "fallo")
        self.checks[1]["conclusion"] = "SUCCESS"
        self.esperar()
        self.assertIn("verde", json.loads(self.actualizar.call_args.kwargs["tiempos"])["pruebas"])

    def test_sha_ausente_y_lecturas_dispares(self):
        del self.runs["101"]["head_sha"]
        self.comprobar_espera()
        self.runs["101"]["head_sha"] = "abc"
        self.p.gh.run.side_effect = [self.gh("pr", "view"), '{"head":{"sha":"def"}}']
        self.comprobar_espera()

    def test_reemplazo_pendiente(self):
        self.checks[1] = ejec(101, "", "IN_PROGRESS")
        self.runs["101"].update(status="in_progress", conclusion=None)
        self.comprobar_espera()

    def test_unitarias_rojo(self):
        self.checks[2]["conclusion"] = "FAILURE"
        self.runs["101"]["conclusion"] = "failure"
        with self.assertRaisesRegex(C.Bloqueo, "CI en rojo.*unitarias.*runs/101"):
            self.esperar()

    def test_otro_sha(self):
        self.runs["101"]["head_sha"] = "def"
        for valor in ("SUCCESS", "FAILURE"):
            self.checks[2]["conclusion"] = valor
            self.comprobar_espera()

    def test_empate_y_sin_ci(self):
        self.checks.append(ejec(101, "FAILURE"))
        self.comprobar_espera()
        self.checks.clear()
        self.comprobar_espera()

    def test_reconsulta_tras_fallo_y_reutiliza_cancelada(self):
        cache = {}
        datos = self.runs.pop("101")
        args = self.p.gh, self.p.repo, self.checks, "abc", {"ensayos", "unitarias"}, cache
        self.assertEqual(CI.estado_ci(*args)["estado"], "ambiguo")
        self.runs["101"] = datos
        self.assertEqual(CI.estado_ci(*args)["estado"], "verde")
        self.assertEqual(self.p.gh.run.call_count, 3)

    def test_fallo_api(self):
        del self.runs["101"]
        self.comprobar_espera()
        self.p.gh.run.side_effect = RuntimeError("red")
        self.comprobar_espera()


class TestWorkflow(unittest.TestCase):
    def test_ensayos_con_not_cancelled_y_falla_si_falla_un_grupo(self):
        wf = (Path(__file__).resolve().parent.parent / ".github/workflows/ci-equipo.yml").read_text(encoding="utf-8")
        job = wf.split("\n  ensayos:\n", 1)[1]
        self.assertIn("if: ${{ !cancelled() }}", job.split("steps:", 1)[0])
        self.assertNotIn("always()", job.split("steps:", 1)[0])
        self.assertRegex(job, r'elif \[ "\$RES_GRUPOS" != success \]; then\n.*exit 1')


if __name__ == "__main__":
    unittest.main()
