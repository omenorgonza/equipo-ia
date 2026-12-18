"""Pruebas unitarias rápidas de funciones puras de repo-plantilla/.equipo-ia/tablero_lib.py."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

PLANTILLA = Path(__file__).resolve().parents[1] / "repo-plantilla" / ".equipo-ia"
if str(PLANTILLA) not in sys.path:
    sys.path.insert(0, str(PLANTILLA))

import tablero_lib as T  # noqa: E402


class Prioridades(unittest.TestCase):
    def test_rango_y_codigo(self):
        self.assertEqual(T.rango_prioridad("P0 urgente"), 0)
        self.assertEqual(T.rango_prioridad("P3 baja"), 3)
        self.assertEqual(T.rango_prioridad(None), 9)
        self.assertEqual(T.prioridad_por_codigo("P1"), "P1 alta")
        self.assertEqual(T.prioridad_por_codigo("P7"), "P2 normal")


class NumerosDeLista(unittest.TestCase):
    def test_solo_al_principio_de_linea_y_sin_repetir(self):
        self.assertEqual(T.numeros_de_lista("- #12 arregla lo de #5\n#3\n* #12 otra vez\ntexto #9"), [12, 3])

    def test_vacio(self):
        self.assertEqual(T.numeros_de_lista(""), [])
        self.assertEqual(T.numeros_de_lista(None), [])


class SolapeInofensivo(unittest.TestCase):
    def test_docs_readme_y_ensayos(self):
        for ruta in ("README.md", "docs/guia-uso.md", "./docs/x.md", "sub/docs/y.md",
                     "pruebas-dobles/ensayo_completo.sh"):
            with self.subTest(ruta=ruta):
                self.assertTrue(T.solape_inofensivo(ruta))

    def test_codigo(self):
        for ruta in ("coordinador.py", "panel.html", "pruebas/test_coordinador.py"):
            with self.subTest(ruta=ruta):
                self.assertFalse(T.solape_inofensivo(ruta))


class ArchivosCompartidos(unittest.TestCase):
    def test_patrones_y_concretos(self):
        self.assertEqual(T.archivos_compartidos(["a.py", "docs/*.md"], ["*.py", "docs/x.md"]), ["a.py"])

    def test_sin_comunes(self):
        self.assertEqual(T.archivos_compartidos(["a.py"], ["b.py"]), [])

    def test_archivos_de_codigo(self):
        self.assertEqual(T.archivos_de_codigo(["README.md", "a.py", "", "docs/x.md"]), ["a.py"])


def chk(run_id, conclusion="SUCCESS", nombre="ensayos", status="COMPLETED", sha="abc123"):
    return {"name": nombre, "status": status, "conclusion": conclusion, "headSha": sha,
            "startedAt": f"2026-12-14T00:00:{run_id % 60:02d}Z",
            "detailsUrl": f"https://github.com/o/r/actions/runs/{run_id}/job/9"}


class EstadoCI(unittest.TestCase):
    """#340: regla única del estado de la CI (vigente = SHA actual, ejecución más nueva y no cancelada)."""

    def estado(self, rollup, **kw):
        return T.estado_ci(rollup, "abc123", **kw)

    def test_cancelado_y_despues_verde_es_verde(self):
        r = self.estado([chk(100, "CANCELLED"), chk(101), chk(100, "CANCELLED", "unitarias"),
                         chk(101, nombre="unitarias")])
        self.assertEqual(r["estado"], "verde")
        self.assertEqual(r["ejecucion"], {"id": 101, "url": "https://github.com/o/r/actions/runs/101"})

    def test_cancelado_detectado_por_callback_y_reemplazo_pendiente(self):
        rollup = [chk(100, "FAILURE"), chk(101, "", status="IN_PROGRESS")]
        r = self.estado(rollup, cancelada=lambda c: "/runs/100/" in c["detailsUrl"])
        self.assertEqual((r["estado"], r["motivo"]), ("pendiente", "en curso: ensayos"))
        self.assertEqual(self.estado([chk(100, "CANCELLED")])["estado"], "pendiente")

    def test_unitarias_en_rojo_y_ensayos_en_verde_es_rojo(self):
        r = self.estado([chk(100), chk(100, "FAILURE", "unitarias"), chk(99, nombre="unitarias")])
        self.assertEqual(r["estado"], "rojo")
        self.assertIn("unitarias", r["motivo"])
        self.assertNotIn("ensayos", r["motivo"])
        self.assertEqual(r["ejecucion"]["id"], 100)

    def test_check_de_otro_sha_no_cuenta(self):
        rollup = [chk(100), chk(105, "FAILURE", sha="viejo99")]
        self.assertEqual(self.estado(rollup)["estado"], "verde")
        self.assertEqual(self.estado([chk(105, sha="viejo99")])["estado"], "pendiente")
        por_api = self.estado([chk(100, sha=None), chk(105, "FAILURE", sha=None)],
                              sha_de=lambda c: "abc123" if "/runs/100/" in c["detailsUrl"] else "otro")
        self.assertEqual(por_api["estado"], "verde")

    def test_sha_desconocido_no_es_verde(self):
        r = self.estado([chk(100, sha=None)], sha_de=lambda c: None)
        self.assertEqual((r["estado"], r["motivo"]), ("ambiguo", "SHA desconocido en ensayos"))
        self.assertEqual(self.estado([chk(101), chk(100, sha=None)])["estado"], "verde")  # el desconocido es anterior
        nuevo = self.estado([chk(100), chk(101, "FAILURE", sha=None)])  # el más nuevo podría ser el vigente
        self.assertEqual((nuevo["estado"], nuevo["motivo"]), ("ambiguo", "SHA desconocido en ensayos"))

    def test_cancelado_sin_sha_no_vuelve_ambiguo(self):
        r = self.estado([chk(100), chk(101, "CANCELLED", sha=None)])
        self.assertEqual((r["estado"], r["ejecucion"]["id"]), ("verde", 100))

    def test_orden_desconocido_no_es_verde(self):
        sin_datos = {"name": "ensayos", "status": "COMPLETED", "conclusion": "FAILURE", "headSha": "abc123"}
        r = self.estado([chk(100), sin_datos])
        self.assertEqual((r["estado"], r["motivo"]), ("ambiguo", "resultados contradictorios en ensayos"))
        self.assertEqual(self.estado([chk(100), dict(sin_datos, conclusion="SUCCESS")])["estado"], "verde")
        sin_fecha = dict(chk(100, "", status="IN_PROGRESS"), startedAt=None)  # misma ejecución, intento sin fecha
        self.assertEqual(self.estado([chk(100), sin_fecha])["estado"], "ambiguo")

    def test_sin_ci_y_ambiguo_no_son_verde(self):
        self.assertEqual(self.estado([])["estado"], "sin_ci")
        self.assertEqual(self.estado(None)["estado"], "sin_ci")
        self.assertEqual(self.estado([{"status": "COMPLETED"}])["estado"], "ambiguo")
        self.assertEqual(self.estado("roto")["estado"], "ambiguo")
        empate = self.estado([chk(100), chk(100, "FAILURE"), chk(100, nombre="unitarias")])
        self.assertEqual((empate["estado"], list(empate["checks"])), ("ambiguo", ["unitarias"]))

    def test_requeridos_que_faltan_dejan_pendiente(self):
        r = self.estado([chk(100)], requeridos={"ensayos", "unitarias"})
        self.assertEqual((r["estado"], r["motivo"]), ("pendiente", "sin resultado aún: unitarias"))

    def test_no_depende_del_orden(self):
        rollup = [chk(100, "FAILURE"), chk(101), chk(101, "FAILURE", "unitarias"), chk(102, nombre="unitarias")]
        self.assertEqual(self.estado(rollup), self.estado(list(reversed(rollup))))
        self.assertEqual(self.estado(rollup)["estado"], "verde")


class PanelCI(unittest.TestCase):
    def test_coincide_con_esperar_ci(self):
        import coordinador as C

        item = dict(repo="o/r", numero=1, estado=T.REVIEW, abierta=True, titulo="CI", etiquetas=[], bloqueo="")
        runs = {100: dict(status="completed", conclusion="success", head_sha="abc123"),
                101: dict(status="completed", conclusion="cancelled", head_sha="abc123"),
                102: dict(status="completed", conclusion="failure", head_sha="otro"),
                103: dict(status="completed", conclusion="failure", head_sha="abc123")}
        casos = [
            ("verde", [chk(100), chk(101, "FAILURE"), chk(102, "FAILURE")]),
            ("rojo", [chk(103), chk(103, "FAILURE", "unitarias")]),
            ("pendiente", [chk(101, "FAILURE")]),
            ("pendiente", [chk(102, "FAILURE")]),
            ("ambiguo", [chk(104, "FAILURE", sha=None)]),
            ("sin_ci", []),
        ]
        for estado, checks in casos:
            with self.subTest(estado=estado, checks=checks):
                pr = dict(number=2, headRefName="fix/issue-1", headRefOid="abc123", statusCheckRollup=checks)
                requeridos = {c["name"] for c in checks}

                def gh(cmd, ruta, *args):
                    if cmd == "pr":
                        return json.dumps([pr] if ruta == "list" else pr)
                    if "/pulls/" in ruta:
                        return json.dumps({"head": {"sha": "abc123"}})
                    return json.dumps(runs.get(int(ruta.split("/")[-1]), {}))

                def panel(binario, *args, **kw):
                    return Mock(returncode=0, stdout=gh(*args))

                with patch.object(T, "_gh", side_effect=panel) as consulta:
                    info = T.prs_abiertas("o/r", requeridos=requeridos)[1]
                self.assertIn("headRefOid", consulta.call_args_list[0].args[-1])
                self.assertEqual(consulta.call_count, 1 + len({c["detailsUrl"] for c in checks}))
                procesador = Mock(repo="o/r", cfg={"ci": {"checks": requeridos, "timeout_s": -1}})
                procesador.gh.run.side_effect = gh
                procesador.log_ci.return_value = "fallo"
                evaluar = C.CI.estado_ci
                resultado = {}

                def capturar(*args):
                    resultado.update(evaluar(*args))
                    return resultado

                with patch.object(C.CI, "estado_ci", side_effect=capturar), patch.object(C, "log"), \
                        patch.object(C, "progreso_actividad"), patch.object(C, "actualizar"), \
                        patch.object(C, "obtener", return_value={"tiempos": "{}"}):
                    if estado == "verde":
                        C.Procesador.esperar_ci(procesador, None, 1, 2, "abc123")
                    else:
                        with self.assertRaises(C.Bloqueo):
                            C.Procesador.esperar_ci(procesador, None, 1, 2, "abc123")
                self.assertEqual(info["ci"], estado)
                self.assertEqual((info["ci"], info["ci_motivo"], info["ci_ejecucion"]),
                                 (resultado["estado"], resultado["motivo"], resultado["ejecucion"]))
                rec = T.recomendar([item], {("o/r", 1): info})
                acciones = rec["acciones"]
                if estado == "verde":
                    self.assertEqual(acciones[0]["tipo"], "integrar")
                elif estado == "rojo":
                    self.assertIn("unitarias", info["ci_motivo"])
                    self.assertEqual(acciones[0]["comando"], "reanudar 1 --desde agente")
                else:
                    self.assertFalse(acciones)
                    self.assertIn(info["ci_motivo"], rec["tarjetas"][("o/r", 1)])


    def test_tablero_y_orden_usan_la_configuracion_real(self):
        from iateam import orden_integracion as O

        cfg = {"repo": "O/R", "ci": {"checks": ["ensayos", "unitarias"]}}
        requeridos = T.checks_por_repo(cfg)
        tablero = T.Tablero("o", 1)
        item = dict(repo="o/r", numero=1, estado=T.REVIEW, abierta=True, titulo="CI", etiquetas=[], bloqueo="")
        casos = [
            ([], False, False),
            ([chk(100)], False, False),
            ([chk(100), chk(100, nombre="unitarias"), chk(103, "FAILURE", "opcional")], False, True),
            ([], True, False),
        ]
        for checks, conflicto, integrar in casos:
            with self.subTest(checks=checks, conflicto=conflicto):
                pr = dict(number=2, headRefName="fix/issue-1", headRefOid="abc123", statusCheckRollup=checks, url="https://github.com/o/r/pull/2",
                          mergeable="CONFLICTING" if conflicto else "MERGEABLE")

                def gh(_bin, *args, **_kw):
                    payload = [pr] if args[0] == "pr" else dict(
                        status="completed", conclusion="success", head_sha="abc123")
                    return Mock(returncode=0, stdout=json.dumps(payload))

                github = Mock()
                github.return_value.bloqueada_por.return_value = []
                with patch.object(T, "_gh", side_effect=gh):
                    rec = tablero.siguiente(["o/r"], items=[item], requeridos_por_repo=requeridos)
                    orden = O.consultar([item], ["gh"], github, requeridos_por_repo=requeridos)
                rec = O.actualizar_recomendacion(rec, orden, [item])
                self.assertEqual(any(a["tipo"] == "integrar" for a in rec["acciones"]), integrar)
                if conflicto:
                    self.assertIn("conflictos", rec["tarjetas"][("o/r", 1)])


if __name__ == "__main__":
    unittest.main()
