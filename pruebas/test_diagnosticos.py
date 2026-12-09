"""Pruebas unitarias rápidas de funciones puras de diagnosticos.py."""

import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import coordinador as C  # noqa: E402
import diagnosticos as D  # noqa: E402


class FiltrarSecretos(unittest.TestCase):
    MUESTRAS = (
        "ghp_abcdefghijklmnop",
        "github_pat_abcdefghijklmnop",
        "sk-ant-abcd1234xyz",
        "sk-proj1234567890",
        "Authorization: Bearer abcdefgh12345",
        '"access_token": "valor-secreto"',
        "Token: abc123",
        "eyJhbGciOiJIUzI1NiJ9.cuerpo.firma",
    )

    def test_igual_que_redactar_del_coordinador(self):
        for texto in self.MUESTRAS:
            with self.subTest(texto=texto):
                self.assertEqual(D.filtrar_secretos(texto), C.redactar(texto))

    def test_valores_no_texto(self):
        self.assertEqual(D.filtrar_secretos(None), "")
        self.assertEqual(D.filtrar_secretos(12), "12")


class FirmaFallo(unittest.TestCase):
    def test_ignora_horas_y_lineas(self):
        a = {"caso": "pruebas", "causa": "Pruebas  fallidas", "detalle": "fallo en a.py:12 a las 14:05:33"}
        b = {"caso": "pruebas", "causa": "pruebas fallidas", "detalle": "fallo en a.py:40 a las 09:01:02"}
        self.assertEqual(D.firma_fallo(a), D.firma_fallo(b))

    def test_distingue_valores_de_asercion_y_caso(self):
        a = {"caso": "pruebas", "causa": "x", "detalle": "1000000 is 2000000"}
        b = {"caso": "pruebas", "causa": "x", "detalle": "1000000 is 3000000"}
        self.assertNotEqual(D.firma_fallo(a), D.firma_fallo(b))
        self.assertNotEqual(D.firma_fallo(a), D.firma_fallo({**a, "caso": "red"}))


class ServicioDe(unittest.TestCase):
    def test_por_alias_proveedor_o_binario(self):
        self.assertEqual(D.servicio_de("claude", {}), "Claude (Pro)")
        self.assertEqual(D.servicio_de("x", {"agentes": {"x": {"proveedor": "anthropic"}}}), "Claude (Pro)")
        self.assertEqual(D.servicio_de("x", {"agentes": {"x": {"bin": ["/usr/bin/codex.cmd"]}}}),
                         "Codex (ChatGPT Plus)")

    def test_otro_proveedor_devuelve_el_alias(self):
        cfg = {"agentes": {"local": {"proveedor": "ollama", "bin": ["opencode"]}}}
        self.assertEqual(D.servicio_de("local", cfg), "local")
        cfg = {"agentes": {"claude": {"proveedor": "ollama"}}}
        self.assertEqual(D.servicio_de("claude", cfg), "claude")


class EsperaSinHora(unittest.TestCase):
    def test_escalones(self):
        self.assertEqual(D.espera_sin_hora(0), D.ESPERAS_SIN_HORA[0])
        self.assertEqual(D.espera_sin_hora(1), D.ESPERAS_SIN_HORA[0])
        self.assertEqual(D.espera_sin_hora(2), D.ESPERAS_SIN_HORA[1])
        self.assertEqual(D.espera_sin_hora(99), D.ESPERAS_SIN_HORA[-1])


if __name__ == "__main__":
    unittest.main()
