import sys
import unittest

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


if __name__ == "__main__":
    unittest.main()
