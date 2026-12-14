import unittest

from iateam.evaluacion import agente_para


class TestAgentePara(unittest.TestCase):
    def test_desborde(self):
        cfg = {"agentes": {"local-plus": {"max_kb_archivos": 40}}}
        reparto_alto = {"porcentaje": 100}
        self.assertEqual(agente_para(cfg, 40.01, reparto_alto), "claude")
        self.assertEqual(agente_para(cfg, 40, reparto_alto), "local-plus")

    def test_sin_limite(self):
        for limite in (None, 0, "0", -1, True, "inválido"):
            with self.subTest(limite=limite):
                cfg = {"agentes": {"local-plus": {"max_kb_archivos": limite}}}
                self.assertEqual(agente_para(cfg, 400, {"porcentaje": 100}), "local-plus")

    def test_sin_reparto(self):
        self.assertEqual(agente_para({}, 10, {"porcentaje": 0}), "claude")
