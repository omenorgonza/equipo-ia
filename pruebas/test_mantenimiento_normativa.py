import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

RAIZ = Path(__file__).resolve().parents[1]


def cargar(raiz):
    ruta = raiz / ".equipo-ia" / "mantenimiento.py"
    spec = importlib.util.spec_from_file_location("mantenimiento", ruta)
    modulo = importlib.util.module_from_spec(spec)
    with patch.object(sys, "path", sys.path.copy()), patch.dict(sys.modules):
        sys.modules.pop("tablero_lib", None)
        spec.loader.exec_module(modulo)
    return modulo


class Normativa(unittest.TestCase):
    def test_activacion(self):
        self.assertFalse(cargar(RAIZ).CONFIG["categorias"]["normativa"])
        self.assertTrue(cargar(RAIZ / "repo-plantilla").CONFIG["categorias"]["normativa"])

    def test_sumario(self):
        orden = "Orden por la que se nombran vocales del Consejo de Inteligencia Artificial"
        ley = "Ley Orgánica de protección de datos personales"
        titulos = [
            "Anuncio de formalización de contratos de la Agencia de Inteligencia Artificial",
            "Resolución de la Universidad de León por la que se publica el plan de estudios de Ciberseguridad",
            orden,
            "Corrección de errores de la " + orden,
            "Corrección de errores del nombramiento de vocales de la Agencia de Inteligencia Artificial",
            ley,
            "Real Decreto sobre protección de datos",
            "Corrección de errores de la " + ley,
            "Ley de pesca",
        ]
        items = [{"identificador": f"BOE-{'A' if i else 'B'}-2026-{i}", "titulo": titulo}
                 for i, titulo in enumerate(titulos)]
        for raiz in (RAIZ, RAIZ / "repo-plantilla"):
            with self.subTest(raiz=raiz):
                modulo = cargar(raiz)
                modulo.CONFIG["normativa"]["fuentes"][0]["dias"] = 1
                with patch.dict("os.environ", NORMATIVA_PALABRAS=""), patch.object(
                    modulo, "http_json", return_value={"sumario": {"seccion": [{"item": items}]}}
                ):
                    propuestas = modulo.fuente_normativa(None)
                self.assertEqual([p["clave"].split(":")[-1] for p in propuestas],
                                 [f"BOE-A-2026-{i}" for i in (5, 6, 7)])
