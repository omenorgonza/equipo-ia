"""Pruebas unitarias del selector de grupos del ensayo (herramientas/grupos_afectados.py, #224) y de la decisión
de `ensayo:completo` del coordinador (iateam/niveles.py). Sin red ni git: carpetas temporales y un gh simulado."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
for ruta in (RAIZ / "herramientas", RAIZ):
    if str(ruta) not in sys.path:
        sys.path.insert(0, str(ruta))

import grupos_afectados as G  # noqa: E402
from iateam import niveles as NV  # noqa: E402

TODOS = list(range(1, 11))


def elegir(*archivos, completo=False):
    return G.seleccionar(list(archivos), TODOS, completo)


class Selector(unittest.TestCase):
    def test_solo_docs_no_lanza_ningun_grupo(self):
        sel = elegir("docs/ensayo.md", "docs/guia-uso.md")
        self.assertEqual(sel["grupos"], [])
        self.assertEqual(sel["saltados"], TODOS)
        self.assertEqual(sel["nivel"], "rapido")

    def test_panel_lanza_solo_el_grupo_del_panel(self):
        self.assertEqual(elegir("panel.py")["grupos"], [6])
        self.assertEqual(elegir("panel.py", "docs/x.md")["grupos"], [6])

    def test_archivo_fuera_del_mapa_lanza_todos(self):
        sel = elegir("algo/nuevo.py")
        self.assertEqual(sel["grupos"], TODOS)
        self.assertEqual(sel["saltados"], [])
        self.assertEqual(sel["motivos"][0][2], "no está en el mapa")

    def test_comun_lanza_todos(self):
        self.assertEqual(elegir("pruebas-dobles/ensayo/comun.sh")["grupos"], TODOS)
        self.assertEqual(elegir("pruebas-dobles/ensayo/montaje.sh")["grupos"], TODOS)

    def test_archivo_de_un_grupo_lanza_ese_grupo(self):
        self.assertEqual(elegir("pruebas-dobles/ensayo/04-fallos-junior.sh", "panel.html")["grupos"], [4, 6])

    def test_codigo_del_coordinador_lanza_todos(self):
        self.assertEqual(elegir("coordinador.py")["grupos"], TODOS)
        self.assertEqual(elegir("iateam/niveles.py")["grupos"], TODOS)

    def test_documentacion_no_lanza_grupos(self):  # #525
        for archivos in (["CHANGELOG.md"], ["README.md"], ["docs/x.md"], ["NOTAS.md", "./CHANGELOG.md"]):
            self.assertEqual(elegir(*archivos)["grupos"], [], archivos)
        self.assertEqual(G.grupos_de("NOTAS.md"), ((), "documentación de la raíz"))
        self.assertEqual(elegir("repo-plantilla/AGENTS.md")["grupos"], TODOS)  # solo los .md de la raíz

    def test_modulos_de_iateam_mapeados_dan_sus_grupos(self):  # #525
        doce = list(range(1, 13))
        for ruta, grupos in (("iateam/panel_ajustes.py", [6]), ("iateam/panel_motores.py", [6]),
                             ("iateam/historial.py", [6, 11]), ("herramientas/evaluar_agente.py", [11])):
            self.assertEqual(G.seleccionar([ruta], doce)["grupos"], grupos, ruta)
        self.assertEqual(G.seleccionar(["iateam/historial.py", "CHANGELOG.md"], doce)["grupos"], [6, 11])

    def test_rutas_normalizadas(self):
        self.assertEqual(elegir("./panel.py", "docs\\a.md")["grupos"], [6])

    def test_sin_archivos_o_completo_lanza_todos(self):
        self.assertEqual(elegir()["grupos"], TODOS)
        sel = elegir("docs/a.md", completo=True)
        self.assertEqual((sel["nivel"], sel["grupos"], sel["saltados"]), ("completo", TODOS, []))

    def test_grupos_inexistentes_no_se_lanzan(self):
        self.assertEqual(G.seleccionar(["diagnosticos.py"], [1, 2, 8], False)["grupos"], [8])

    def test_grupos_reales_del_repositorio(self):
        self.assertEqual(G.todos_los_grupos(), sorted(G.todos_los_grupos()))
        self.assertIn(6, G.todos_los_grupos())

    def test_informe_y_salida_github(self):
        with tempfile.TemporaryDirectory() as tmp:
            salida = Path(tmp) / "out"
            texto = io.StringIO()
            with contextlib.redirect_stdout(texto):
                self.assertEqual(G.main(["--salida-github", str(salida), "panel.py", "docs/a.md"]), 0)
            self.assertIn("Se lanzan: 6", texto.getvalue())
            self.assertIn("Se saltan: 1 2 3 4 5 7 8 9 10", texto.getvalue())
            lineas = dict(l.split("=", 1) for l in salida.read_text(encoding="utf-8").splitlines())
            self.assertEqual(json.loads(lineas["grupos"]), [6])
            self.assertEqual(lineas["nivel"], "rapido")


class JuezRapido(unittest.TestCase):
    def recuentos(self, tmp, filas):
        for n, codigo in filas:
            (Path(tmp) / f"sim-ci-g{n}-recuento.txt").write_text(
                f"grupo={n} archivo=x.sh ok=5 montaje=3 fallos=0 codigo={codigo} segundos=9\n", encoding="utf-8")

    def test_verde_si_todos_los_lanzados_terminan_bien(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.recuentos(tmp, [(3, 0), (6, 0)])
            codigo, lineas = G.comprobar_recuentos(Path(tmp), [3, 6])
        self.assertEqual(codigo, 0)
        self.assertIn("TOTAL (rápido): 10 OK propios en 2 grupo(s)", lineas)

    def test_rojo_si_falta_un_recuento_o_un_grupo_falla(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.recuentos(tmp, [(3, 1)])
            codigo, lineas = G.comprobar_recuentos(Path(tmp), [3, 6])
        self.assertEqual(codigo, 1)
        self.assertEqual(lineas[-1], "RESULTADO: grupos con fallos: 3 6")

    def test_sin_grupos_lanzados_es_verde(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(G.comprobar_recuentos(Path(tmp), [])[0], 0)


class GhFalso:
    repo = "oscar/lab"

    def __init__(self, cuerpos=None, falla_etiqueta=False):
        self.cuerpos, self.falla_etiqueta, self.llamadas = cuerpos or {}, falla_etiqueta, []

    def issue(self, n):
        if n not in self.cuerpos:
            raise RuntimeError("HTTP 404")
        return {"body": self.cuerpos[n]}

    def run(self, *args, **_kw):
        self.llamadas.append(args)
        if self.falla_etiqueta:
            raise RuntimeError("HTTP 502")
        return "[]"


def subtareas(cuerpo):
    return {"subtareas": [int(x) for x in cuerpo.split()]}


class NivelDelEnsayo(unittest.TestCase):
    def test_decision(self):
        self.assertTrue(NV.pide_completo(5, None, None))                      # suelta
        self.assertTrue(NV.pide_completo(12, 10, [11, 12]))                   # última hija
        self.assertFalse(NV.pide_completo(11, 10, [11, 12]))                  # intermedia
        self.assertFalse(NV.pide_completo(11, 10, None, "_Subtarea 1 de 2 de #10 (x)._"))
        self.assertTrue(NV.pide_completo(12, 10, None, "_Subtarea 2 de 2 de #10 (x)._"))
        self.assertTrue(NV.pide_completo(11, 10, None, "sin pistas"))          # ante la duda, completo
        self.assertTrue(NV.pide_completo(11, 10, None, "_Subtarea 1 de 2 de #99 (x)._"))

    def etiquetas(self, gh):
        return [a for a in gh.llamadas if a[:3] == ("api", "-X", "POST")]

    def test_suelta_y_ultima_llevan_la_etiqueta_y_la_intermedia_no(self):
        gh = GhFalso({10: "11 12"})
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(NV.marcar_nivel(gh, subtareas, 5, {"madre": None}, "", 40))
            self.assertFalse(NV.marcar_nivel(gh, subtareas, 11, {"madre": 10}, "", 41))
            self.assertTrue(NV.marcar_nivel(gh, subtareas, 12, {"madre": 10}, "", 42))
        self.assertEqual([a[3] for a in self.etiquetas(gh)],
                         ["repos/oscar/lab/issues/40/labels", "repos/oscar/lab/issues/42/labels"])
        self.assertEqual(self.etiquetas(gh)[0][-1], "labels[]=ensayo:completo")

    def test_fallo_de_github_no_bloquea(self):
        gh = GhFalso(falla_etiqueta=True)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertIsNone(NV.marcar_nivel(gh, subtareas, 5, {"madre": None}, "", 40))
            # madre ilegible: decide la línea «Subtarea i de n» de la hija
            self.assertFalse(NV.marcar_nivel(gh, subtareas, 11, {"madre": 10}, "_Subtarea 1 de 2 de #10 (x)._", 41))


if __name__ == "__main__":
    unittest.main()
