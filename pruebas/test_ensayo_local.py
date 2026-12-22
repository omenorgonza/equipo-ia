"""Entrega del autor con grupos simulados."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import coordinador as C
from iateam import ensayo_local as local


class EnsayoLocal(unittest.TestCase):
    def setUp(self):
        self.wt = Path(local.__file__).resolve().parents[1]
        self.permitidos = ["*"]
        self.equipo = MagicMock()
        self.equipo.cfg = {"ensayo_local": True, "timeout_agente_s": 90}
        self.equipo.cambios.return_value = ["panel.py"]
        self.autor = MagicMock(return_value=(subprocess.CompletedProcess([], 0), {}))
        self.ejecutar = self.simular("ejecutar")
        self.log = self.simular("log")

    def simular(self, nombre):
        parche = patch.object(local, nombre)
        self.addCleanup(parche.stop)
        return parche.start()

    def entregar(self, *codigos):
        resultados = []
        for codigo in codigos:
            r = subprocess.CompletedProcess([], codigo, "detalle del fallo", "error")
            r.timeout = codigo == -9
            resultados.append(r)
        self.ejecutar.side_effect = resultados
        resultado = local.entrega(self.equipo, 42, "codex", self.wt,
                                  "base", {"archivos": self.permitidos}, "tarea", self.autor)
        self.assertIs(resultado, self.autor.return_value)
        self.assertEqual(self.ejecutar.call_count, len(codigos))

    def test_verde_mismos_grupos_que_ci(self):
        archivos = ["panel.py", "diagnosticos.py", "docs/ensayo.md"]
        self.equipo.cambios.return_value = archivos
        self.entregar(0, 0, 0)
        self.assertEqual([c.args[0][3] for c in self.ejecutar.call_args_list], ["6", "8", "9"])
        self.autor.assert_called_once_with("tarea")

    def test_dos_grupos(self):
        self.equipo.cambios.return_value = ["diagnosticos.py"]
        self.entregar(0, 0)
        self.assertEqual([c.args[0][3] for c in self.ejecutar.call_args_list], ["8", "9"])

    def test_limite_por_defecto(self):
        self.equipo.cambios.return_value = ["diagnosticos.py", "pruebas-dobles/fake_codex.py"]
        self.entregar()
        self.assertIn("4 grupos (máximo 3)", self.log.call_args.args[0])

    def test_limite_configurado(self):
        self.equipo.cfg["ensayo_local_max_grupos"] = 1
        self.equipo.cambios.return_value = ["diagnosticos.py"]
        self.entregar()
        self.assertIn("2 grupos (máximo 1)", self.log.call_args.args[0])

    def test_limite_invalido_conserva_entrega(self):
        for valor in ("3", None, True, 3.5):
            with self.subTest(valor=valor):
                self.equipo.cfg["ensayo_local_max_grupos"] = valor
                self.entregar()
                self.assertIn("ensayo_local_max_grupos debe ser un entero", self.log.call_args.args[0])

    def test_doce_grupos(self):
        self.equipo.cambios.return_value = ["coordinador.py"]
        self.entregar()
        self.assertIn("todos los grupos (12), decide la CI", self.log.call_args.args[0])

    def test_todos_incluso_con_limite_alto(self):
        self.equipo.cfg["ensayo_local_max_grupos"] = 100
        self.equipo.cambios.return_value = ["pruebas-dobles/ensayo/montaje.sh"]
        self.entregar()
        self.assertIn("todos los grupos", self.log.call_args.args[0])
        self.autor.assert_called_once_with("tarea")

    def test_cambios_frente_al_diff_de_ci(self):
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=self.wt, text=True).strip()

        if subprocess.call(["git", "rev-parse", "--verify", "-q", "HEAD^"], cwd=self.wt,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL):
            self.skipTest("sin historial local para comparar")
        ci = git("-c", "core.quotepath=false", "diff", "--name-only", "HEAD^...HEAD").splitlines()
        with tempfile.TemporaryDirectory() as carpeta:
            wt = Path(carpeta) / "copia"
            wt.mkdir()
            env = {"GIT_DIR": git("rev-parse", "--absolute-git-dir"), "GIT_WORK_TREE": str(wt),
                   "GIT_INDEX_FILE": str(Path(carpeta) / "indice")}
            with patch.dict(os.environ, env):
                git("read-tree", "HEAD")
                git("checkout-index", "--all")
                equipo = C.Procesador.__new__(C.Procesador)
                equipo.cfg = {"git_bin": ["git"], "clon_local": str(wt)}
                equipo.git = C.Git(equipo.cfg)
                self.assertEqual(equipo.cambios(wt, "HEAD^"), sorted(ci))
                (wt / "nuevo_419.py").touch()
                self.assertEqual(equipo.cambios(wt, "HEAD^"), sorted(ci + ["nuevo_419.py"]))

    def test_mapa_del_worktree(self):
        with tempfile.TemporaryDirectory() as carpeta:
            raiz, self.wt = self.wt, Path(carpeta)
            selector = Path("herramientas/grupos_afectados.py")
            (self.wt / selector).parent.mkdir()
            texto = (raiz / selector).read_text(encoding="utf-8")
            (self.wt / selector).write_text(texto.replace('("panel.py", (6,))', '("panel.py", (8,))'),
                                            encoding="utf-8")
            (self.wt / local.SCRIPT).parent.mkdir()
            (self.wt / local.SCRIPT).touch()
            ensayo = self.wt / "pruebas-dobles/ensayo"
            ensayo.mkdir()
            for grupo in ("06", "08"):
                (ensayo / f"{grupo}-prueba.sh").touch()
            self.entregar(0)
            self.assertEqual(self.ejecutar.call_args.args[0][3], "8")
            self.ejecutar.reset_mock()
            (ensayo / "06-prueba.sh").unlink()
            self.entregar()
            self.assertIn("1 grupo (ensayo completo)", self.log.call_args.args[0])

    def test_reintento_fallido_conserva_resultado_y_evidencia(self):
        self.autor.side_effect = [self.autor.return_value, (subprocess.CompletedProcess([], -9), {})]
        self.entregar(1)
        self.assertEqual(self.autor.call_count, 2)
        self.assertIn("código -9", self.log.call_args.args[0])

    def test_presupuesto_conjunto_agotado_entre_grupos(self):
        self.equipo.cambios.return_value = ["diagnosticos.py"]
        with patch.object(local, "time") as reloj:
            reloj.monotonic.side_effect = [0, 1, 300]
            self.entregar(0)
        self.assertEqual(self.ejecutar.call_args.kwargs["timeout"], 299)
        self.assertIn("tiempo agotado", self.log.call_args.args[0])

    def test_estandares_temporales(self):
        self.permitidos = ["panel.py"]
        self.equipo.cambios.side_effect = [["AGENTS.md", "panel.py"], ["panel.py"]]
        with patch.object(C, "quitar_estandares") as quitar:
            self.entregar(0)
        quitar.assert_called_once_with(self.equipo.cfg, self.wt)

    def test_omision_por_alcance_queda_registrada(self):
        self.permitidos = ["panel.py"]
        self.equipo.cambios.return_value = ["AGENTS.md", "panel.py"]
        with patch.object(C, "quitar_estandares"):
            self.entregar()
        self.assertIn("fuera de alcance: AGENTS.md", self.log.call_args.args[0])

    def test_reintenta_con_log_y_recalcula(self):
        self.equipo.cambios.side_effect = [["panel.py"], ["diagnosticos.py"]]
        self.entregar(1, 0, 0)
        self.assertEqual(self.autor.call_count, 2)
        self.assertIn("detalle del fallo", self.autor.call_args.args[0])

    def test_dos_rojos_siguen_a_verificacion(self):
        self.entregar(1, 1)
        self.assertEqual(self.autor.call_count, 2)
        self.assertIn("segundo fallo", self.log.call_args.args[0])

    def test_tiempo_agotado(self):
        self.entregar(-9)
        self.autor.assert_called_once_with("tarea")
        self.assertIn("tiempo agotado", self.log.call_args.args[0])

    def test_desactivado(self):
        self.equipo.cfg["ensayo_local"] = False
        self.entregar()
        self.equipo.cambios.assert_not_called()

    def test_documentacion(self):
        self.equipo.cambios.return_value = ["docs/ensayo.md"]
        self.entregar()
