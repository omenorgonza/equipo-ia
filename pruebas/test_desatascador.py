"""Pruebas unitarias de iateam/desatascador.py: desbloqueo de nivel 2 (desatascador) y nivel 3 (aviso) (#242)."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from iateam import desatascador as DS  # noqa: E402

AGENTES = {"claude": {"proveedor": "anthropic"}, "codex": {"proveedor": "codex"},
           "local-plus": {"proveedor": "ollama", "max_kb_archivos": 40}, "local": {"proveedor": "ollama"}}


def max_kb(cfg, m):
    return (cfg["agentes"].get(m) or {}).get("max_kb_archivos")


def salida(texto: str, codigo: int = 0):
    linea = json.dumps({"type": "result", "result": texto}, ensure_ascii=False)
    return subprocess.CompletedProcess([], codigo, stdout=linea + "\n", stderr="")


class EligeMotor(unittest.TestCase):
    def elegir(self, sin=(), kb=10.0, agentes=None):
        cfg = {"agentes": AGENTES if agentes is None else agentes}
        return DS.elegir_motor(cfg, lambda m: m in sin, kb, max_kb)

    def test_claude_primero(self):
        self.assertEqual(self.elegir(), ("claude", ""))

    def test_sin_cuota_de_claude_usa_codex(self):
        self.assertEqual(self.elegir(sin={"claude"}), ("codex", ""))

    def test_sin_claude_ni_codex_local_plus_si_le_caben(self):
        self.assertEqual(self.elegir(sin={"claude", "codex"}, kb=30), ("local-plus", ""))

    def test_sin_nadie_con_cuota_espera(self):
        self.assertEqual(self.elegir(sin={"claude", "codex"}, kb=90), (None, "esperar"))

    def test_sin_nadie_activo_nivel_3(self):
        agentes = {"claude": {"activo": False}, "local": {"proveedor": "ollama"}}
        self.assertEqual(self.elegir(agentes=agentes), (None, "nadie"))

    def test_agente_inactivo_no_cuenta(self):
        agentes = dict(AGENTES, claude={"activo": False})
        self.assertEqual(self.elegir(agentes=agentes), ("codex", ""))

    def test_config_por_defecto_y_valores_no_validos(self):
        self.assertEqual(DS.config({}), DS.DEFECTO)
        c = DS.config({"desatascador": {"max_sesiones": True, "timeout_s": -1, "motores": ["codex"]}})
        self.assertEqual(c, {"motores": ["codex"], "max_sesiones": 2, "timeout_s": 1800})


class Extractos(unittest.TestCase):
    def test_extracto_ci_incluye_el_error_del_job_final(self):
        log = ["ensayos\tComprobar\tcoordinador.py: 7961 líneas, supera el tope de 7902 por 59."]
        log += [f"ensayos\tPost\tlimpieza {i}" for i in range(60)]
        log += [f"ensayo (grupo 3)\tEnsayo\tlínea {i}" for i in range(100)]
        texto = DS.extracto_ci("\n".join(log))  # el check rojo puede llamarse distinto que el job final
        self.assertIn("supera el tope de 7902", texto)
        self.assertIn("línea 99", texto)
        self.assertNotIn("línea 10\n", texto)

    def test_agotar_las_rondas_otra_vez_es_el_mismo_fallo(self):
        import diagnosticos as D
        r1, r2 = (D.diagnosticar(f"Revisión entre agentes: 3 rondas agotadas{v} con 1 hallazgo(s)", 5, "", cfg={})
                  for v in ("", " por 2.ª vez"))
        self.assertEqual(D.firma_fallo(r1), D.firma_fallo(r2))  # la recomendada no sirvió: pasa al nivel 2

    def test_resultado_de_la_salida(self):
        r = salida("Hecho.\nRESULTADO: demostrado\nEXPLICACIÓN: py_compile pasa sin errores")
        self.assertEqual(DS.resultado(r.stdout), ("demostrado", "py_compile pasa sin errores"))
        self.assertEqual(DS.resultado("sin marca"), (None, ""))
        self.assertEqual(DS.prueba(salida("PRUEBA: `php -l a.php`\nRESULTADO: demostrado").stdout), "php -l a.php")

    def test_solo_valen_comprobaciones_de_la_lista(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a.py").write_text("x = 1\n", encoding="utf-8")
            self.assertEqual(DS.orden_prueba("python3 -m py_compile a.py", Path(d))[1:], ["-m", "py_compile", "a.py"])
            for mala in ("", "true", "python3 -c 'print(1)'", "python3 -m py_compile no.py", "php -l /etc/passwd",
                         "python3 -m py_compile a.py; rm -rf x", "bash -c 'exit 0'"):
                self.assertIsNone(DS.orden_prueba(mala, Path(d)), mala)


class Niveles(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        raiz = Path(self._tmp.name)
        self.wt = raiz / "wt"
        self.wt.mkdir()
        (raiz / "prompts").mkdir()
        self.sin = set()
        self.respuesta = salida("RESULTADO: arreglado\nEXPLICACIÓN: compactado")
        self.cambiados = ["src/a.py"]
        self.C = SimpleNamespace(
            ESTADO=raiz, STOP_PATH=raiz / "DETENER", PD=raiz, publicable=str,
            A=SimpleNamespace(desbloqueo_activo=lambda *_: True),
            D=SimpleNamespace(firma_fallo=lambda d: "F", mencion=lambda cfg: "@oscar", notificar=Mock(),
                              recordar=Mock(), leer_opciones=lambda e, n: None,
                              diagnosticar=lambda causa, n, t: {"caso": "ci-rojo", "opciones": []}),
            parsear_issue=lambda cuerpo: {"archivos": ["src/*.py"], "objetivo": "Arregla"},
            kb_archivos=lambda wt, pats: 10.0, max_kb_agente=max_kb,
            CUOTAS=SimpleNamespace(motor_sin_cuota=lambda e, m, t: m in self.sin),
            invocar_agente=Mock(side_effect=lambda *a, **k: (self.respuesta, {})),
            reanudar_tarea=Mock(return_value="pr"),
            obtener=lambda con, repo, n: self.fila)
        self.p = SimpleNamespace(
            cfg={"agentes": AGENTES, "timeout_agente_s": 3600, "desatascador": {"timeout_s": 600}},
            repo="oscar/x", gh=SimpleNamespace(issue=lambda n: {"body": "", "title": "T"}, comentar=Mock()),
            git=SimpleNamespace(run=Mock(return_value="")), cambios=lambda wt, c: list(self.cambiados),
            cola=SimpleNamespace(nombre="tablero", desbloquear=Mock()))
        self.fila = {"issue": 7, "worktree": str(self.wt), "estado": "bloqueada"}
        self.diag = {"caso": "ci-rojo", "intento": {"firma": "F1"},
                     "opciones": [{"titulo": "Aceptar", "accion": {"tipo": "aceptar"}}]}

    def lanzar(self, diag=None):
        return DS.nivel_2(self.p, self.C, None, self.fila, diag or self.diag, "CI en rojo", "log")

    def comentarios(self):
        return [c.args[1] for c in self.p.gh.comentar.call_args_list]

    def test_arreglado_confirma_y_vuelve_a_la_ci(self):
        self.assertEqual(self.lanzar(), "arreglado")
        self.p.git.run.assert_any_call("add", "-A", "--", "src/a.py", cwd=self.wt)
        k = self.C.reanudar_tarea.call_args.kwargs
        self.assertEqual((k["desde"], k["aceptar"], k["automatico"]), ("ci", False, True))
        self.assertTrue(self.comentarios()[-1].startswith(DS.CABECERA))

    def test_limite_de_tiempo_de_la_sesion(self):
        self.lanzar()
        cfg, motor = self.C.invocar_agente.call_args.args[:2]
        self.assertEqual((cfg["timeout_agente_s"], motor), (600, "claude"))

    def test_demostrado_acepta_la_revision_sin_cambios(self):
        self.cambiados = []
        (self.wt / "src").mkdir()
        (self.wt / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
        self.respuesta = salida("PRUEBA: `python3 -m py_compile src/a.py`\nRESULTADO: demostrado\nEXPLICACIÓN: compila")
        self.assertEqual(self.lanzar(), "demostrado")
        self.assertTrue(self.C.reanudar_tarea.call_args.kwargs["aceptar"])
        self.assertIn("Prueba repetida por el coordinador: `python3 -m py_compile src/a.py`", self.comentarios()[-1])

    def test_solo_acepta_con_demostrado(self):
        """#293: «arreglado» sin cambios, «no_puedo», o «demostrado» sin una prueba que pase al repetirla: nivel 3."""
        self.cambiados = []
        (self.wt / "src").mkdir()
        (self.wt / "src" / "mal.py").write_text("def (\n", encoding="utf-8")
        for texto in ("RESULTADO: arreglado\nEXPLICACIÓN: ya está", "RESULTADO: no_puedo\nEXPLICACIÓN: x",
                      "RESULTADO: demostrado", "Acepto el código tal cual",
                      "RESULTADO: demostrado\nEXPLICACIÓN: ya está",
                      "PRUEBA: echo ok\nRESULTADO: demostrado\nEXPLICACIÓN: ya está",
                      "PRUEBA: python3 -m py_compile ../fuera.py\nRESULTADO: demostrado\nEXPLICACIÓN: compila",
                      "PRUEBA: python3 -m py_compile src/mal.py\nRESULTADO: demostrado\nEXPLICACIÓN: compila"):
            with self.subTest(texto=texto):
                self.p.cfg["desatascador"]["max_sesiones"] = 99
                self.diag["intento"]["firma"] = texto
                self.respuesta = salida(texto)
                self.assertEqual(self.lanzar(), "nivel_3")
        self.C.reanudar_tarea.assert_not_called()

    def test_cambios_fuera_de_los_permitidos_se_deshacen_y_nivel_3(self):
        self.cambiados = ["src/a.py", "coordinador.py"]
        self.assertEqual(self.lanzar(), "nivel_3")
        self.p.git.run.assert_any_call("reset", "-q", "--hard", "HEAD", cwd=self.wt, comprobar=False)
        self.C.reanudar_tarea.assert_not_called()
        self.assertIn("fuera de los permitidos", self.comentarios()[-1])

    def repo_real(self):
        def git(*a, cwd, comprobar=True):
            return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd,
                                  capture_output=True, text=True, check=comprobar).stdout
        git("init", "-q", cwd=self.wt)
        for ruta in ("src/a.py", "otro.py"):
            (self.wt / ruta).parent.mkdir(exist_ok=True)
            (self.wt / ruta).write_text("x\n")
        git("add", "-A", cwd=self.wt)
        git("commit", "-qm", "base", cwd=self.wt)
        self.p.git.run = git
        self.p.cambios = lambda wt, c: sorted({*git("diff", "--name-only", c, cwd=wt).split(),
                                               *git("ls-files", "-o", "--exclude-standard", cwd=wt).split()})
        return git

    def test_pycache_preparado_no_se_confirma(self):
        git = self.repo_real()

        def sesion(*a, **k):
            (self.wt / "src/a.py").write_text("arreglado\n")
            (self.wt / "src/__pycache__").mkdir()
            (self.wt / "src/__pycache__/a.pyc").write_text("bin")
            git("add", "-f", "src/__pycache__/a.pyc", cwd=self.wt)
            return self.respuesta, {}
        self.C.invocar_agente.side_effect = sesion
        self.assertEqual(self.lanzar(), "arreglado")
        self.assertEqual(git("show", "--name-only", "--format=", "HEAD", cwd=self.wt).split(), ["src/a.py"])

    def test_deshacer_conserva_lo_preparado_antes_de_la_sesion(self):
        git = self.repo_real()
        (self.wt / "src/a.py").write_text("corrección previa\n")
        git("add", "src/a.py", cwd=self.wt)
        (self.wt / "src/b.py").write_text("sin versionar\n")

        def sesion(*a, **k):
            (self.wt / "otro.py").write_text("prohibido\n")
            (self.wt / "nuevo.py").write_text("y\n")
            return self.respuesta, {}
        self.C.invocar_agente.side_effect = sesion
        self.assertEqual(self.lanzar(), "nivel_3")
        self.assertEqual(git("status", "--porcelain", cwd=self.wt).splitlines(), ["M  src/a.py", "?? src/b.py"])
        self.assertEqual((self.wt / "src/a.py").read_text(), "corrección previa\n")

    def test_recorte_conserva_el_error_del_extracto(self):
        log = "ensayos\tComprobar\tcoordinador.py supera el tope de 7902\n" + "".join(
            f"ensayos\tPost\tlimpieza {i} " + "z" * 200 + "\n" for i in range(60))
        ev = DS.extracto_ci(log)
        self.assertIn("supera el tope", ev)
        self.sin = {"claude", "codex", "local-plus"}
        DS.nivel_2(self.p, self.C, None, self.fila, self.diag, "CI en rojo", ev)
        self.sin = {"claude", "local-plus"}
        DS.reintentar_esperas(self.p, self.C, None)
        self.assertIn("supera el tope de 7902", self.C.invocar_agente.call_args.args[3])
        self.assertLessEqual(len(DS.recortar(ev)), 6000)

    def test_lo_preparado_o_confirmado_fuera_de_permiso_tambien_se_deshace(self):
        def git(*a, cwd, comprobar=True):
            return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=comprobar).stdout
        git("init", "-q", cwd=self.wt)
        for ruta in ("src/a.py", "otro.py"):
            (self.wt / ruta).parent.mkdir(exist_ok=True)
            (self.wt / ruta).write_text("x\n")
        git("add", "-A", cwd=self.wt)
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base", cwd=self.wt)
        base = git("rev-parse", "HEAD", cwd=self.wt)

        def sesion(*a, **k):  # el agente prepara un cambio prohibido y confirma otro
            (self.wt / "otro.py").write_text("prohibido\n")
            git("add", "otro.py", cwd=self.wt)
            (self.wt / "nuevo.py").write_text("y\n")
            git("add", "nuevo.py", cwd=self.wt)
            git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "suyo", cwd=self.wt)
            (self.wt / "otro.py").write_text("prohibido 2\n")
            git("add", "otro.py", cwd=self.wt)
            return self.respuesta, {}
        self.p.git.run = git
        self.p.cambios = lambda wt, c: [x for x in git("diff", "--name-only", c, cwd=wt).split() if x]
        self.C.invocar_agente.side_effect = sesion
        self.assertEqual(self.lanzar(), "nivel_3")
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.wt), base)
        self.assertEqual(git("status", "--porcelain", cwd=self.wt), "")
        self.assertEqual((self.wt / "otro.py").read_text(), "x\n")

    def test_no_puede_avisa_de_error_no_controlado(self):
        self.cambiados = []
        self.respuesta = salida("RESULTADO: no_puedo\nEXPLICACIÓN: el fallo es del entorno")
        self.assertEqual(self.lanzar(), "nivel_3")
        aviso = self.comentarios()[-1]
        self.assertTrue(aviso.startswith(DS.CABECERA_N3 + " · @oscar"), aviso)
        self.assertIn("el fallo es del entorno", aviso)
        self.C.D.notificar.assert_called_once()

    def test_misma_firma_no_lanza_otra_sesion(self):
        self.lanzar()
        self.assertEqual(self.lanzar(), "nivel_3")
        self.assertEqual(self.C.invocar_agente.call_count, 1)
        self.assertEqual(self.lanzar(), "nivel_3")
        self.assertEqual(len([c for c in self.comentarios() if c.startswith(DS.CABECERA_N3)]), 1)

    def test_tope_de_sesiones_por_tarea(self):
        self.p.cfg["desatascador"]["max_sesiones"] = 1
        self.lanzar()
        otro = dict(self.diag, intento={"firma": "F2"})
        self.assertEqual(self.lanzar(otro), "nivel_3")
        self.assertEqual(self.C.invocar_agente.call_count, 1)

    def test_parar_no_lanza_nada(self):
        self.C.STOP_PATH.write_text("")
        self.assertEqual(self.lanzar(), "parado")
        self.C.invocar_agente.assert_not_called()

    def test_sin_cuota_espera_y_lo_retoma_al_volver(self):
        self.sin = {"claude", "codex", "local-plus"}
        self.assertEqual(self.lanzar(), "esperar")
        self.C.invocar_agente.assert_not_called()
        self.assertEqual(DS.reintentar_esperas(self.p, self.C, None), [])
        self.sin = {"claude"}
        self.assertEqual(DS.reintentar_esperas(self.p, self.C, None), [7])
        self.assertEqual(self.C.invocar_agente.call_args.args[1], "codex")
        self.assertIn("log", self.C.invocar_agente.call_args.args[3])  # la evidencia no se pierde en la espera

    def test_la_espera_conserva_la_evidencia(self):
        self.sin = {"claude", "codex", "local-plus"}
        DS.nivel_2(self.p, self.C, None, self.fila, self.diag, "CI en rojo", "supera el tope de 7902")
        self.assertEqual(DS.leer(self.C.ESTADO)["issue-7"]["espera"]["evidencia"], "supera el tope de 7902")
        self.sin = set()
        DS.reintentar_esperas(self.p, self.C, None)
        self.assertIn("supera el tope de 7902", self.C.invocar_agente.call_args.args[3])

    def test_sin_agentes_pasa_al_nivel_3(self):
        self.p.cfg["agentes"] = {"local": {"proveedor": "ollama"}}
        self.assertEqual(self.lanzar(), "nivel_3")
        self.C.invocar_agente.assert_not_called()


if __name__ == "__main__":
    unittest.main()
