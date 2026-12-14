import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from iateam.errores import Bloqueo
from iateam.evaluacion import agente_para, agente_sugerido, nota, reparto, reparto_alto

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import coordinador as C  # noqa: E402


def cfg_reparto(nivel=8, activos=("claude", "local-plus"), **revision) -> dict:
    """Configuración mínima normalizada para el planificador y la revisión."""
    agentes = {
        "claude": {"etiqueta": "agent:claude", "proveedor": "anthropic"},
        "local-plus": {"etiqueta": "agent:local-plus", "proveedor": "ollama", "max_kb_archivos": 40},
        "codex": {"etiqueta": "agent:codex", "proveedor": "openai"},
    }
    for nombre, ag in agentes.items():
        ag["activo"] = nombre in activos
    return {"agentes": agentes, "reparto": {"nota": 8.4, "nivel": nivel},
            "planificacion": C.normalizar_planificacion({}),
            "revision": C.fusionar(C.REVISION_DEFECTO, revision)}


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


class TestRepartoEnPlanificador(unittest.TestCase):
    DATOS = {"objetivo": "o", "archivos": ["a.py", "b.py"], "criterios": "c"}

    def test_nivel_alto(self):
        for rep in ({"nivel": 8}, {"nivel": "9.5"}, {"nivel": "alto"}, {"nota": 8.0}):
            with self.subTest(rep=rep):
                self.assertTrue(reparto_alto({"reparto": rep}))
        for rep in (None, {}, {"nivel": 7.9}, {"nivel": "medio", "nota": 9}, {"nivel": True}, "8"):
            with self.subTest(rep=rep):
                self.assertFalse(reparto_alto({"reparto": rep}))

    def test_prompt_indica_local_plus_si_cabe_y_claude_si_no(self):
        prompt = C.prompt_planificador(cfg_reparto(), 1, "t", self.DATOS, "claude")
        self.assertIn("sugiere `local-plus` para cada subtarea cuyos archivos sumen como mucho 40 KB y `claude` "
                      "para las que sumen más", prompt)
        cfg = cfg_reparto()
        self.assertEqual(agente_sugerido(cfg, "claude", 39.5), "local-plus")
        self.assertEqual(agente_sugerido(cfg, "local-plus", 41), "claude")

    def test_prompt_solo_nombra_agentes_activos(self):
        cfg = cfg_reparto(activos=("local-plus", "codex"))
        prompt = C.prompt_planificador(cfg, 1, "t", self.DATOS, "local-plus")
        self.assertIn("como mucho 40 KB y `codex` para las que sumen más", prompt)
        self.assertNotIn("`claude`", prompt)
        self.assertEqual(agente_sugerido(cfg, "local-plus", 41), "codex")
        solo = C.prompt_planificador(cfg_reparto(activos=("local-plus",)), 1, "t", self.DATOS, "local-plus")
        self.assertIn("como mucho 40 KB; las demás, a otro agente activo", solo)
        self.assertNotIn("`claude`", solo)

    def test_sin_reparto_alto_nada_cambia(self):
        for cfg in (cfg_reparto(nivel=7), cfg_reparto(activos=("claude",))):
            with self.subTest(cfg=cfg["reparto"]):
                self.assertNotIn("reparto (", C.prompt_planificador(cfg, 1, "t", self.DATOS, "claude"))
                self.assertEqual(agente_sugerido(cfg, "claude", 10), "claude")
        self.assertEqual(agente_sugerido(cfg_reparto(activos=("local-plus",)), "local-plus", 99), "local-plus")


class TestRevisionObligatoria(unittest.TestCase):
    def procesador(self, cfg):
        p = C.Procesador.__new__(C.Procesador)
        p.cfg = cfg
        return p

    def test_revisor_configurado_a_si_misma(self):
        cfg = cfg_reparto(revisores={"local-plus": "local-plus"})
        self.assertEqual(C.revisor_de(cfg, "local-plus"), "claude")

    def test_sin_otro_agente_se_bloquea(self):
        cfg = cfg_reparto(activos=("local-plus",), revisores={"local-plus": "local-plus"}, senior="local-plus")
        self.assertEqual(C.revisor_de(cfg, "local-plus"), "local-plus")
        with self.assertRaises(Bloqueo):
            self.procesador(cfg)._ronda(None, 1, "t", {}, "local-plus", Path("."), "main", {}, {}, False, [], 1,
                                        "cambios", 2)

    def test_reserva_nunca_es_ella_misma(self):
        cfg = cfg_reparto(activos=("local-plus",), reservas={"claude": "local-plus"})
        self.assertEqual(self.procesador(cfg)._reserva_revisor("claude", {"claude"}, "local-plus"), (None, ""))


class TestFlujoRevisionLocalPlus(unittest.TestCase):
    """Procesador.revisar con _ronda real; solo se simulan git, el registro y la llamada al agente."""
    APROBADA = '```json\n{"veredicto": "aprobada", "hallazgos": [], "riesgos": []}\n```'
    # La configuración intenta quitar la revisión: cero rondas y local-plus como revisor, senior y reserva de sí misma.
    SIN_REVISION = {"rondas_minimas": 0, "revisores": {"local-plus": "local-plus"}, "senior": "local-plus",
                    "reservas": {"local-plus": "local-plus"}}

    def revisar(self, activos):
        cfg = cfg_reparto(activos=activos, **self.SIN_REVISION)
        cfg["timeout_agente_s"] = 60
        p = C.Procesador.__new__(C.Procesador)
        p.cfg, p.git, registro, llamados = cfg, mock.Mock(), {}, []
        p.git.run.return_value = "diff --git a/x b/x"
        for nombre, valor in {"_tiempos": registro, "_head": "abc", "_sucio": False, "_base_del_diff": "base",
                              "_foto": ("abc", "rama", ""), "_log_archivo": "log", "_toca_intensiva": False}.items():
            setattr(p, nombre, mock.Mock(return_value=valor))
        for nombre in ("_guardar_revision", "_publicar_rondas", "_paso", "_motor_disponible", "_aprender"):
            setattr(p, nombre, mock.Mock())
        p.turno = mock.Mock(return_value=contextlib.nullcontext())
        p._criterio = lambda wt, rev, criterio, tipo, sha, hallazgos, *a, **k: hallazgos

        def invocar(_cfg, nombre, *_a, **_k):
            llamados.append(nombre)
            return subprocess.CompletedProcess(["agente"], 0, "ok", ""), []
        cuotas = mock.Mock(motor_sin_cuota=mock.Mock(return_value=False))
        with mock.patch.object(C, "invocar_agente", invocar), mock.patch.object(C, "CUOTAS", cuotas), \
                mock.patch.object(C, "texto_de_agente", return_value=self.APROBADA), \
                mock.patch.object(C, "cocina_registrar"), mock.patch.object(C, "quitar_estandares"), \
                mock.patch.object(C, "log"), tempfile.TemporaryDirectory() as tmp:
            try:
                autor = p.revisar(None, 1, "t", {"objetivo": "o", "archivos": ["x"], "criterios": "c"},
                                  "local-plus", Path(tmp), "rama", "main", publicada=False)
            except Bloqueo as b:
                return b, llamados
        return autor, llamados

    def test_otro_agente_revisa_aunque_la_config_la_quite(self):
        autor, llamados = self.revisar(("claude", "local-plus"))
        self.assertEqual(autor, "local-plus")
        self.assertTrue(llamados)
        self.assertEqual(set(llamados), {"claude"})

    def test_sin_otro_agente_activo_se_bloquea_sin_integrar(self):
        resultado, llamados = self.revisar(("local-plus",))
        self.assertIsInstance(resultado, Bloqueo)
        self.assertEqual(llamados, [])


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
