"""Motivo de cada tarjeta y publicación de Siguiente con GitHub simulado."""
import unittest
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import coordinador as C
import panel as P
from iateam import orden_integracion as O

T = C.T
K = ("o/r", 1)


def tarjeta(n=1, estado=T.REVIEW, deps=""):
    return dict(numero=n, repo="O/R", estado=estado, titulo="Cambio", abierta=True,
                etiquetas=[], bloqueo="", item_id=str(n), url="issue", prioridad="P2",
                cuerpo=f"### Archivos permitidos\na.py\n### Dependencias\n{deps}")


def pr(ci="verde"):
    return dict(pr=11, ci=ci, conflicto=False, borrador=False, archivos=["a.py"], url="pr")


class Inicio(unittest.TestCase):
    def test_iniciar_crea_el_directorio_y_respeta_la_configuracion(self):
        with TemporaryDirectory(dir=".") as raiz, patch("builtins.print"):
            proyecto = Path(raiz) / "proyectos" / "equipo-ia"
            destino = proyecto / "config.json"
            with patch.object(C, "PD", proyecto):
                C.cmd_iniciar(None)
                self.assertEqual(destino.read_bytes(), (C.LAB / "config.example.json").read_bytes())
                destino.write_bytes(b"{}")
                C.cmd_iniciar(None)
                self.assertEqual(destino.read_bytes(), b"{}")


class Espera(unittest.TestCase):
    def test_recalcula_solapes_sin_mover_ni_lanzar(self):
        items = [tarjeta(1, T.TODO)]
        original = deepcopy(items)
        t, gh = Mock(), Mock()
        gh.return_value.bloqueada_por.return_value = []
        abiertas = {2: dict(pr(), pr=275), 3: dict(pr(), pr=262)}
        with patch.object(T, "prs_abiertas", return_value=abiertas):
            for esperadas in ({275, 262}, {262}, set()):
                rec = O.lectura_panel(t, items, ["O/R"], False, True, gh, None, False)["siguiente"]
                texto = rec["tarjetas"][K]
                self.assertEqual({n for n in (275, 262) if f"PR #{n}" in texto}, esperadas)
                self.assertEqual(bool(rec["en_cola"]), bool(esperadas))
                self.assertFalse(rec["acciones"])
                self.assertEqual(items, original)
                if abiertas:
                    del abiertas[min(abiertas)]
        self.assertFalse(t.method_calls)
        self.assertEqual({c[0] for c in gh.return_value.method_calls}, {"bloqueada_por"})

    def test_dependencia_cerrada_desaparece(self):
        items = [tarjeta(1, T.TODO, "#2"), tarjeta(2, T.DOING)]
        rec = T.recomendar(items, {("o/r", 2): dict(pr(), pr=275)})
        self.assertIn("dependencia #2 (PR #275)", rec["tarjetas"][K])
        items[1]["abierta"] = False
        rec = T.recomendar(items, {("o/r", 3): dict(pr(), pr=262)})
        self.assertNotIn("dependencia", rec["tarjetas"][K])
        self.assertIn("PR #262", rec["tarjetas"][K])

    def test_review_con_dependencia_nativa_pendiente(self):
        items = [tarjeta(), tarjeta(2, T.REVIEW)]
        gh, t = Mock(), Mock()
        gh.return_value.bloqueada_por.return_value = [dict(repo="O/R", numero=2, abierta=True)]
        abiertas = {1: pr(), 2: dict(pr("pendiente"), pr=275)}
        with patch.object(T, "prs_abiertas", return_value=abiertas):
            def leer():
                return O.lectura_panel(t, items, ["O/R"], False, True, gh, None, False)["siguiente"]

            rec = leer()
            self.assertIn("dependencia #2 (PR #275)", rec["tarjetas"][K])
            self.assertFalse(rec["acciones"])
            items[1]["abierta"] = False
            del abiertas[2]
            rec = leer()
            self.assertNotIn("PR #275", rec["tarjetas"][K])
            self.assertEqual(rec["motivos"][K], "pr_por_integrar")
        self.assertFalse(t.method_calls)

    def test_descarte_sin_bloqueos_no_inventa_dependencias(self):
        items = [tarjeta()]
        rec = O.actualizar_recomendacion(T.recomendar(items, {K: pr()}), [], items)
        self.assertFalse(rec["acciones"])
        self.assertEqual(rec["motivos"][K], "pr_por_integrar")
        self.assertNotIn("dependencia", rec["tarjetas"][K])

    def test_cache_de_dependencias_entre_ciclos(self):
        gh = Mock()
        gh.return_value.bloqueada_por.return_value = []
        gh.return_value.issue.return_value = {"state": "OPEN"}
        cfg = dict(fuente_cola="tablero", tablero=dict(owner="o", numero=1), repo="O/R", gh_bin=["gh"])
        with patch.object(C, "_cache_siguiente", {}), patch.object(C, "GH", gh), patch.object(C, "log"), \
                patch.object(T, "Tablero") as tablero, patch.object(T, "prs_abiertas", return_value={}), \
                patch.object(C.A, "topes_hoy", return_value=set()), patch.object(C.time, "monotonic") as reloj:
            tablero.return_value.items.return_value = [tarjeta(1, T.TODO, "#2")]
            tablero.return_value.campos = {}
            for ahora, relaciones, issues in [(0, 1, 1), (60, 1, 1), (120, 2, 1), (300, 3, 2)]:
                reloj.return_value = ahora
                self.assertEqual(C.actualizar_siguiente(cfg)["motivos"][K], "dependencia")
                self.assertEqual(gh.return_value.bloqueada_por.call_count, relaciones)
                self.assertEqual(gh.return_value.issue.call_count, issues)

    def test_motivos(self):
        otra = tarjeta(2, T.DOING)
        casos = [
            ("en_curso", [tarjeta(1, T.DOING)], {}, ()),
            ("pr_por_integrar", [tarjeta()], {K: pr()}, ()),
            ("tope", [tarjeta()], {K: pr()}, {"o/r#11"}),
            ("solape", [tarjeta(1, T.TODO), otra], {}, ()),
            ("dependencia", [tarjeta(1, T.TODO, "#2"), otra], {}, ()),
            ("ci_pendiente", [tarjeta()], {K: pr("pendiente")}, ()),
            ("fallo_real", [tarjeta()], {K: pr("rojo")}, ()),
        ]
        for motivo, items, prs, topes in casos:
            with self.subTest(motivo=motivo):
                rec = T.recomendar(items, prs, topes=topes)
                self.assertEqual(rec["motivos"][K], motivo)
                self.assertTrue(rec["tarjetas"][K])
                self.assertEqual(any("--desde agente" in (a["comando"] or "") for a in rec["acciones"]),
                                 motivo == "fallo_real")

    def test_orden_explica_por_que_descarta_integrar(self):
        for conflicto, motivo, texto in ((True, "fallo_real", "conflictos"), (False, "tope", "tope diario")):
            rec = T.recomendar([tarjeta()], {K: pr()})
            if not conflicto:
                rec["motivos"][K] = "tope"
            orden = [dict(repo="O/R", numero=1, conflicto=conflicto)]
            resultado = O.actualizar_recomendacion(rec, orden, [tarjeta()])
            self.assertFalse(resultado["acciones"])
            self.assertEqual(resultado["motivos"][K], motivo)
            self.assertIn(texto, resultado["tarjetas"][K])

    def test_cancelada_sustituida(self):
        checks = [dict(name="test", conclusion=c, headSha="abc") for c in ("CANCELLED", "SUCCESS")]
        ci = T.estado_ci(checks, "abc")
        it = dict(tarjeta(), bloqueo="CI en rojo")
        rec = T.recomendar([it], {K: pr(ci["estado"])})
        self.assertEqual(rec["motivos"][K], "pr_por_integrar")
        self.assertEqual([a["tipo"] for a in rec["acciones"]], ["integrar"])

    def test_bloqueo_antiguo_en_doing(self):
        it = dict(tarjeta(1, T.DOING), bloqueo="CI en rojo: test")
        for ci, motivo in (("verde", "pr_por_integrar"), ("pendiente", "ci_pendiente")):
            rec = T.recomendar([it], {K: pr(ci)})
            self.assertEqual(rec["motivos"][K], motivo)
            self.assertFalse(rec["acciones"])

    def test_panel_avisa_de_pasar_a_review_solo_en_verde(self):
        it = dict(tarjeta(1, T.DOING), bloqueo="CI en rojo: test")
        cfg = dict(repo="O/R", tablero=dict(numero=1))
        for ci in ("verde", "pendiente"):
            lectura = dict(items=[it], siguiente=T.recomendar([it], {K: pr(ci)}))
            with patch.object(P.E, "cfg_proyecto", return_value=cfg), \
                    patch.object(P, "datos_repo", return_value=dict(alertas={}, ci={}, secreto=True)), \
                    patch.object(P.E, "coordinador_activo", return_value=False), \
                    patch.object(P, "cacheado", side_effect=lambda clave, *_: lectura if clave == "items:demo" else {}), \
                    patch.object(P, "prs_registro", return_value={}), patch.object(P, "progreso_tareas", return_value={}):
                avisos = P.estado_proyecto("demo")["atencion"]
            self.assertEqual([a["tipo"] for a in avisos], ["revision"] if ci == "verde" else ["espera"])
            self.assertEqual(avisos[0]["repo"], it["repo"])
            self.assertNotIn("reanudar", avisos[0])
            if ci == "verde":
                self.assertIn("pasar a Review", avisos[0]["texto"])
            else:
                self.assertIn(it["bloqueo"], avisos[0]["texto"])
                self.assertNotIn("pasar a Review", avisos[0]["texto"])

    def test_tope_caduca_al_cambiar_de_dia(self):
        cuenta = '{"fecha":"2026-01-01","n":1,"avisos_tope":["o/r#11"]}'
        with TemporaryDirectory(dir=".") as carpeta, patch.object(C.A, "leer", return_value={"activo": True}), \
                patch.object(C.A, "max_integraciones", return_value=1), \
                patch.object(C.A.time, "strftime", side_effect=["2026-01-01", "2026-01-02"]):
            proyecto = Path(carpeta)
            (proyecto / "estado").mkdir()
            (proyecto / "estado" / "integraciones.json").write_text(cuenta, encoding="utf-8")
            self.assertEqual(C.A.topes_hoy(proyecto), {"o/r#11"})
            self.assertEqual(C.A.topes_hoy(proyecto), set())

    def test_dependencia_nativa_precede_al_solape(self):
        gh = Mock()
        gh.return_value.bloqueada_por.return_value = [dict(repo="o/s", numero=3, abierta=True, url="dep")]
        items = [tarjeta(1, T.TODO), tarjeta(2, T.DOING)]
        t = Mock(campos={T.CAMPO_SIGUIENTE: {}})
        with patch.object(T, "prs_abiertas", return_value={}):
            rec = O.lectura_panel(t, items, ["O/R"], True, True, gh, None, False)["siguiente"]
        self.assertEqual(rec["motivos"][K], "dependencia")
        self.assertIn("o/s#3", items[0]["siguiente"])
        self.assertEqual(items[0]["siguiente"], rec["tarjetas"][K])
        self.assertEqual(len(rec["en_cola"]), 1)

    def test_panel_y_coordinador_escriben_el_mismo_texto(self):
        gh = Mock()
        gh.return_value.bloqueada_por.return_value = []
        cfg = dict(fuente_cola="tablero", tablero=dict(owner="o", numero=1), repo="O/R", gh_bin=["gh"])
        for ci, topes in (("verde", set()), ("verde", {"o/r#11"}), ("pendiente", set()), ("rojo", set())):
            with self.subTest(ci=ci, topes=topes), patch.object(T, "prs_abiertas", return_value={1: pr(ci)}), \
                    patch.object(T, "Tablero") as tablero, patch.object(C, "GH", gh), patch.object(C, "log"), \
                    patch.object(C.A, "topes_hoy", return_value=topes):
                t = tablero.return_value
                t.campos = {T.CAMPO_SIGUIENTE: {}}
                t.items.return_value = [tarjeta()]
                panel = O.lectura_panel(t, [tarjeta()], ["O/R"], False, True, gh, None, False, topes=topes)
                rec = C.actualizar_siguiente(cfg)
                texto = panel["siguiente"]["tarjetas"][K]
                self.assertEqual(rec["tarjetas"][K], texto)
                t.poner_texto.assert_called_once_with("1", T.CAMPO_SIGUIENTE, texto)
                if topes:
                    self.assertIn("tope", texto)
                    self.assertFalse(rec["acciones"])

    def test_dependencia_sin_distintivo_de_solapes(self):
        items = [tarjeta(1, T.TODO, "#2"), tarjeta(2, T.BACKLOG)]
        rec = T.recomendar(items, {}, solapes=False)
        self.assertEqual(rec["motivos"][K], "dependencia")
        self.assertIn("dependencia #2", rec["tarjetas"][K])
        self.assertIn("dependencia", rec["resumen"])
        self.assertFalse(rec["distintivos"])
        self.assertFalse(rec["acciones"])

    def test_lectura_parcial_comparte_el_texto_sin_numeracion(self):
        gh = Mock()
        gh.return_value.bloqueada_por.return_value = []
        t = Mock(campos={T.CAMPO_SIGUIENTE: {}})
        with patch.object(T, "prs_abiertas", side_effect=T.ErrorTablero("sin PR")):
            for escribir in (True, False):
                it = dict(tarjeta(1, T.TODO), bloqueo="Pruebas fallidas")
                rec = O.lectura_panel(t, [it], ["O/R"], escribir, True, gh, None, False)["siguiente"]
                self.assertTrue(rec["tarjetas"][K].startswith("▶ reanudar 1"))
                t.poner_texto.assert_called_once_with("1", T.CAMPO_SIGUIENTE, rec["tarjetas"][K])


class DemoCierre(unittest.TestCase):
    def test_pausa_y_reanudacion_sin_duplicar(self):
        cfg = dict(repo="O/R", tablero=dict(owner="o", numero=1), gh_bin=[],
                   fuente_cola="tablero", autores_autorizados=["demo"], agentes={},
                   solapes=dict(respetar=False), max_trabajadores=1, max_por_proveedor=1)
        it = dict(tarjeta(1, T.TODO), creada="2026-01-01", autor="demo",
                  bloqueo="Pruebas fallidas")
        motor, github = Mock(), Mock()
        motor.dependencias_de.return_value = []

        def trabajar(issue):
            self.assertEqual(issue["number"], 1)
            self.assertEqual(it["estado"], T.DOING)
            github.crear_pr(1, 11)
            cola.a_review(1)
            return "revision"

        def panel(prs):
            lectura = dict(items=[it], siguiente=T.recomendar([it], prs))
            P.cacheado.side_effect = lambda k, *_: lectura if k == "items:demo" else {}
            ficha = P.estado_proyecto("demo")["tarjetas"][it["estado"]][0]
            self.assertEqual(ficha["numero"], 1)
            return ficha

        with ExitStack() as pila:
            def doble(obj, nombre, valor=None):
                return pila.enter_context(patch.object(obj, nombre, return_value=valor))

            for nombre in ("sincronizar_agentes_cfg gestion_automatica integracion_automatica "
                           "avisos_del_equipo actualizar_siguiente obtener toca_planificar").split():
                doble(C, nombre)
            doble(C, "db", Mock()).return_value.execute.return_value.fetchall.return_value = []
            doble(C, "reservar", True)
            doble(C.V, "reconciliar")
            doble(C.V, "descartar", False)
            doble(C.A, "reintentar_desatascos")
            doble(C.A, "guardar_cola_diaria")
            doble(C.CUOTAS, "motor_sin_cuota", False)
            doble(C.SV, "esperar_agentes")
            doble(P.E, "cfg_proyecto", cfg)
            doble(P.E, "coordinador_activo", False)
            doble(P, "datos_repo", dict(alertas={}, ci={}, secreto=True))
            for nombre in ("cacheado", "prs_registro", "progreso_tareas"):
                doble(P, nombre, {})
            t = doble(T, "Tablero", Mock()).return_value
            t.items.return_value = [it]
            t.item_de_issue.return_value = it
            t.mover.side_effect = lambda id, estado: it.update(estado=estado)
            cola = C.ColaTablero(cfg, github)
            motor.procesar.side_effect = trabajar

            def ciclo(esperado, estado):
                with ExitStack() as cerrojo:
                    C._procesar_cola(cfg, motor, cola, cerrojo)
                self.assertEqual(motor.procesar.call_count, esperado)
                self.assertEqual(github.crear_pr.call_count, esperado)
                self.assertEqual(it["estado"], estado)

            ficha = panel({})
            self.assertEqual(ficha["bloqueo"], "Pruebas fallidas")
            self.assertEqual(ficha["motivo"], "fallo_real")
            self.assertIn("reanudar 1", ficha["siguiente"])
            ciclo(0, T.TODO)
            t.mover.assert_not_called()

            it["bloqueo"] = ""
            ciclo(1, T.REVIEW)
            ciclo(1, T.REVIEW)
            github.crear_pr.assert_called_once_with(1, 11)

            it["bloqueo"] = "CI en rojo: test"
            for resultados, motivo, paso in [
                (("FAILURE",), "fallo_real", "reanudar 1 --desde agente"),
                (("CANCELLED", "SUCCESS"), "pr_por_integrar", "integrar la PR #11"),
            ]:
                checks = [dict(name="test", conclusion=r, headSha="abc") for r in resultados]
                ficha = panel({K: pr(T.estado_ci(checks, "abc")["estado"])})
                self.assertEqual(ficha["motivo"], motivo)
                self.assertIn(paso, ficha["siguiente"])
