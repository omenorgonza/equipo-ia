import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from iateam.evaluacion import agente_para, nota, reparto


class TestNota(unittest.TestCase):
    def test_sin_casos(self):
        self.assertEqual(nota([]), 0.0)
        self.assertEqual(nota(None), 0.0)

    def test_booleanos_y_dicts(self):
        self.assertEqual(nota([True, True, False, True]), 7.5)
        self.assertEqual(nota([{"ok": True}, {"ok": False}]), 5.0)

    def test_notas_por_caso(self):
        self.assertEqual(nota([{"nota": 9}, {"nota": 6}, 7.5]), 7.5)
        self.assertEqual(nota([15, -3, "x"]), round(10 / 3, 2))


class TestReparto(unittest.TestCase):
    def test_frontera_6_5(self):
        self.assertEqual(reparto(6.49), {"nivel": "bajo", "porcentaje": 0})
        self.assertEqual(reparto(6.5), {"nivel": "medio", "porcentaje": 25})
        self.assertEqual(reparto(6.51), {"nivel": "medio", "porcentaje": 25})

    def test_frontera_8(self):
        self.assertEqual(reparto(7.99), {"nivel": "medio", "porcentaje": 25})
        self.assertEqual(reparto(8), {"nivel": "alto", "porcentaje": 50})
        self.assertEqual(reparto(8.01), {"nivel": "alto", "porcentaje": 50})

    def test_extremos(self):
        self.assertEqual(reparto(0)["porcentaje"], 0)
        self.assertEqual(reparto(-1)["nivel"], "bajo")
        self.assertEqual(reparto(10)["nivel"], "alto")

    def test_de_resultados_a_reparto(self):
        self.assertEqual(reparto(nota([True] * 13 + [False] * 7))["nivel"], "medio")  # 6,5


class TestAgentePara(unittest.TestCase):
    def test_desborde_gana_a_nivel_alto(self):
        cfg = {"agentes": {"local-plus": {"max_kb_archivos": 40}}}
        alto = reparto(nota([True] * 10))
        self.assertEqual(alto["nivel"], "alto")
        self.assertEqual(agente_para(cfg, 40.01, alto), "claude")
        self.assertEqual(agente_para(cfg, 40, alto), "local-plus")

    def test_limite_fraccionario(self):
        cfg = {"agentes": {"local-plus": {"max_kb_archivos": 40.5}}}
        self.assertEqual(agente_para(cfg, 40.3, reparto(9)), "local-plus")
        self.assertEqual(agente_para(cfg, 40.6, reparto(9)), "claude")

    def test_sin_limite(self):
        for limite in (None, 0, "0", -1, True, "inválido"):
            with self.subTest(limite=limite):
                cfg = {"agentes": {"local-plus": {"max_kb_archivos": limite}}}
                self.assertEqual(agente_para(cfg, 400, reparto(8)), "local-plus")

    def test_sin_reparto(self):
        self.assertEqual(agente_para({}, 10, reparto(6.49)), "claude")
        self.assertEqual(agente_para({}, 10, {}), "claude")
        self.assertEqual(agente_para(None, 10, None), "claude")

    def test_no_importa_coordinador(self):
        self.assertNotIn("coordinador", sys.modules.get("iateam.evaluacion").__dict__)


class TestComandoEvaluar(unittest.TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.lab = Path(temporal.name)
        origen = Path(__file__).resolve().parents[1]
        for archivo in ("equipo.py", "coordinador.py", "diagnosticos.py", "herramientas/evaluar_agente.py"):
            copia = self.lab / archivo
            copia.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(origen / archivo, copia)
        for carpeta in ("iateam", "repo-plantilla", "evaluaciones"):
            shutil.copytree(origen / carpeta, self.lab / carpeta, ignore=shutil.ignore_patterns("__pycache__"))
        proyecto = self.lab / "proyectos" / "equipo-ia"
        proyecto.mkdir(parents=True)
        self.agente = self.lab / "agente.py"
        self.marca = self.lab / "llamadas.txt"
        (proyecto / "config.json").write_text(json.dumps({"agentes": {"local-plus": {
            "proveedor": "ollama", "bin": [sys.executable, str(self.agente), str(self.marca)],
            "modelo": "ollama/simulado", "standalone": False,
        }}}), encoding="utf-8")
        self.casos = sorted(p.name for p in (self.lab / "evaluaciones" / "casos").iterdir())

    def ejecutar(self, *args):
        return subprocess.run(
            [sys.executable, "equipo.py", "equipo-ia", "evaluar", "local-plus", *args],
            cwd=self.lab, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
            capture_output=True, encoding="utf-8", timeout=30,
        )

    def test_solo_preparar_no_lanza_el_binario(self):
        self.agente.write_text(
            "import sys\nfrom pathlib import Path\nPath(sys.argv[1]).touch()\nsys.exit(91)\n",
            encoding="utf-8",
        )
        resultado = self.ejecutar("--solo-preparar")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertEqual(resultado.stdout.splitlines(), [f"Preparado: {caso}" for caso in self.casos])
        self.assertFalse(self.marca.exists())
        self.assertFalse((self.lab / "docs" / "evaluaciones").exists())

    def test_informe_con_cambios_y_fallos_del_agente(self):
        self.agente.write_text(
            "import sys\nfrom pathlib import Path\n"
            "prompt = Path(sys.argv[sys.argv.index('--file') + 1])\n"
            "assert prompt.read_text(encoding='utf-8').startswith('# ')\n"
            "assert not Path('verificar.py').exists()\n"
            "with Path(sys.argv[1]).open('a') as marca:\n"
            "    marca.write(str(Path.cwd()) + '\\n')\n"
            "if Path('calificacion.py').exists():\n"
            "    fuente = Path(sys.argv[1]).parent / 'iateam' / 'evaluacion.py'\n"
            "    Path('calificacion.py').write_bytes(fuente.read_bytes())\n"
            "elif Path('orden.py').exists():\n"
            "    sys.exit('Fallo simulado | agente')\n",
            encoding="utf-8",
        )
        resultado = self.ejecutar()
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        informe = self.lab / "docs" / "evaluaciones" / f"local-plus-{date.today().isoformat()}.md"
        texto = informe.read_text(encoding="utf-8")
        for caso in self.casos:
            self.assertEqual(texto.count(f"| {caso} |"), 1)
        self.assertIn("Nota: **3.33/10**", texto)
        self.assertIn("| nota-evaluacion | Aprobado |", texto)
        self.assertIn("| ci-cancelada | Fallido |", texto)
        self.assertIn("Pruebas (código 1)", texto)
        self.assertIn("Fallo simulado &#124; agente", texto)
        trabajos = self.marca.read_text().splitlines()
        self.assertEqual(len(set(trabajos)), len(self.casos))
        self.assertTrue(all(not Path(trabajo).exists() for trabajo in trabajos))


if __name__ == "__main__":
    unittest.main()
