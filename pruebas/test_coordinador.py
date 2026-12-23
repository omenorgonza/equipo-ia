"""Pruebas unitarias rápidas de funciones puras de coordinador.py (sin red, sin git, sin config.json)."""

import contextlib
import io
import json
import sys
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import coordinador as C  # noqa: E402


GH_REAL = C.GH


class Reanudaciones(unittest.TestCase):
    def setUp(self):
        carpeta = TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        estado = Path(carpeta.name)
        self.ruta = estado / "vigilar.log"
        cfg = {"repo": "org/repo", "fuente_cola": "tablero"}
        self.cola = Mock()
        ajustes = patch.multiple(C, ESTADO=estado, DB_PATH=estado / "registro.db",
                                 ahora=lambda: "2026-03-01T10:00:00", cargar_config=lambda: cfg,
                                 GH=Mock(), ColaTablero=Mock(return_value=self.cola))
        ajustes.start()
        self.addCleanup(ajustes.stop)
        self.con = C.db()
        self.addCleanup(self.con.close)
        self.args = SimpleNamespace(issue=7, desde=None)
        C.reservar(self.con, "org/repo", 7, "demo", "prueba", False)
        C.actualizar(self.con, "org/repo", 7, estado="bloqueada")

    def test_rama_destino(self):
        self.comprobar_ramas("### Rama destino\n\n`main`", "main")

    def test_sin_rama_destino(self):
        self.comprobar_ramas("", "feat/010-category-rules")

    def test_rama_destino_vacia(self):
        self.comprobar_ramas("### Rama destino\n\n_No response_", "feat/010-category-rules")

    def comprobar_ramas(self, seccion, destino):
        base = "feat/010-category-rules"
        madre = C.parsear_issue(f"### Rama base\n\n{base}\n\n{seccion}")
        p = object.__new__(C.Procesador)
        p.cfg = {"revision": {"antes_de_pr": True}, "agentes": {"demo": {"etiqueta": "agente:demo"}},
                 "planificacion": {"max_subtareas": 4, "max_archivos": 3}}
        p.repo, p.cola = "org/repo", self.cola
        p.git, p.git_lock, p.gh = Mock(), contextlib.nullcontext(), Mock(repo=p.repo)
        prompt = C.prompt_planificador(p.cfg, 6, "madre", madre, "demo")
        self.assertIn(f"Rama base del worktree: {base}", prompt)
        self.assertIn(f"Rama destino de la PR: {destino}", prompt)
        plan = [{"titulo": nombre, "objetivo": nombre, "archivos": ["a.py"], "criterios": ["ok"],
                 "agente": "demo"} for nombre in ("uno", "dos")]
        C.reservar(self.con, p.repo, 6, "madre", "demo", False)
        C.actualizar(self.con, p.repo, 6, tiempos=json.dumps({"plan": {"subtareas": plan}}))
        p.gh.crear_issue.side_effect = [7, 8]
        p.gh.run.return_value = '{"id":"nodo"}'
        self.cola.t.items.return_value = []
        with patch.object(C, "log"):
            p._crear_subtareas(self.con, 6, "madre", madre)
        cuerpos = [c.args[2] for c in p.gh.crear_issue.call_args_list]
        self.assertEqual(len(cuerpos), 2)
        for cuerpo in cuerpos:
            hija = C.parsear_issue(cuerpo)
            self.assertEqual((hija["rama_base"], hija["rama_destino"]), (base, madre["rama_destino"]))
        issue = {"number": 7, "title": "demo", "body": cuerpos[0]}
        datos = C.parsear_issue(issue["body"])
        p.git.run.side_effect = lambda *args, **kw: {
            ("rev-parse", "--verify", f"origin/{base}^{{commit}}"): "abc",
            ("rev-parse", "--verify", "abc^{commit}"): "abc",
        }.get(args, "")
        p.gh.pr_de_rama.side_effect = [None, {"url": "pr/8", "number": 8}]
        p.gh.crear_o_actualizar_pr = GH_REAL.crear_o_actualizar_pr.__get__(p.gh)
        p._estado_escalada_fallos, p.dependencias_listas = Mock(return_value=None), Mock(return_value=[])
        p.dependencias_de, p.reconciliar, p._paso, p._subir = Mock(), Mock(), Mock(), Mock()
        p.cuerpo_pr, p.revisar = Mock(return_value="demo"), Mock(side_effect=["demo", C.DetenerTrasPaso("revision")])
        with patch.multiple(C, validar_issue=lambda *a: ("demo", datos), toca_planificar=lambda *a: False,
                            carpeta_worktrees=lambda cfg: self.ruta.parent, instalar_estandares=lambda *a: False,
                            log=Mock(), progreso_iniciar=Mock()), patch.object(C.NV, "marcar_nivel"):
            p.detener_tras = "worktree"
            with self.assertRaises(C.DetenerTrasPaso):
                p._procesar(self.con, issue)
            fila = C.obtener(self.con, p.repo, 7)
            p.git.run.assert_any_call("worktree", "add", "-b", fila["rama"], fila["worktree"], "abc")
            C.actualizar(self.con, p.repo, 7, paso="commit")
            p.detener_tras = None
            with self.assertRaises(C.DetenerTrasPaso):
                p._procesar(self.con, issue)
        args = p.gh.run.call_args.args
        self.assertEqual(args[:2], ("pr", "create"))
        self.assertEqual(args[args.index("--base") + 1], destino)
        self.assertEqual([c.args[-1] for c in p.revisar.call_args_list], [destino, destino])

    def test_panel_y_recuperacion_el_mismo_dia(self):
        with contextlib.redirect_stdout(io.StringIO()):
            C.cmd_reanudar(self.args)
            C.cmd_reanudar(self.args)
        self.assertEqual(C.obtener(self.con, "org/repo", 7)["estado"], "pendiente")
        C.actualizar(self.con, "org/repo", 7, estado="bloqueada", causa="Cuota agotada",
                     tiempos='{"reanudar_en": 1}')
        p = object.__new__(C.Procesador)
        p.cfg, p.repo, p.cola = {}, "org/repo", self.cola
        with patch.object(C.D, "config", return_value={"arreglar_solos": True}), \
                patch.object(p, "_avisar_arreglo"), patch.object(C.time, "time", return_value=2):
            p.arreglos_automaticos(self.con, {})
            p.arreglos_automaticos(self.con, {})
        self.assertEqual(C.obtener(self.con, "org/repo", 7)["estado"], "pendiente")
        self.assertEqual(self.ruta.read_text(encoding="utf-8").splitlines(), [
            "[2026-03-01T10:00:00] #7 marcada como pendiente (paso completado: reservada). Origen: manual",
            "[2026-03-01T10:00:00] #7 reanudada automáticamente (paso completado: reservada). Origen: automático"])

    def test_recuperacion_fallida_conserva_bloqueo_sin_registrar_exito(self):
        p = object.__new__(C.Procesador)
        p.repo, p.cola = "org/repo", self.cola
        self.cola.desbloquear.side_effect = RuntimeError("fallo del tablero")
        with self.assertRaisesRegex(RuntimeError, "fallo del tablero"):
            p._reanudar_solo(self.con, 7)
        self.assertEqual(C.obtener(self.con, p.repo, 7)["estado"], "bloqueada")
        self.assertFalse(self.ruta.exists())

    def test_rechazo_y_fallo_del_tablero_sin_exito(self):
        self.args.desde = "inexistente"
        with self.assertRaises(SystemExit):
            C.cmd_reanudar(self.args)
        self.args.desde = None
        self.cola.desbloquear.side_effect = RuntimeError("fallo del tablero")
        with self.assertRaises(RuntimeError):
            C.cmd_reanudar(self.args)
        self.assertFalse(self.ruta.exists())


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
