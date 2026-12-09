"""Pruebas unitarias rápidas de funciones puras de repo-plantilla/.equipo-ia/tablero_lib.py."""

import sys
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
