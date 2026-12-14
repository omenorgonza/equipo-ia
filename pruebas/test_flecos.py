"""Columna de las tarjetas de flecos de una revisión aprobada."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import coordinador as C


class TarjetaFlecos(unittest.TestCase):
    def test_columna_de_las_tarjetas_nuevas(self):
        for config, esperada in (({}, C.T.BACKLOG), ({"flecos": {"columna": "Planning"}}, C.T.PLANNING)):
            with self.subTest(config=config):
                revision = {"completa_sha": "s", "rondas": [{"autor": "local", "hallazgos": [
                    {"gravedad": "menor", "archivo": "a.py", "detalle": "Aclarar el nombre"},
                ]}]}
                cola = Mock(spec=C.ColaTablero)
                cola.t = Mock()
                cola.t.anadir.return_value = "I10"
                gh = Mock()
                gh.crear_issue.return_value = 10
                gh.run.return_value = '{"id":"N10"}'
                proc = SimpleNamespace(
                    cfg={**config, "revision": {"tarjeta_flecos": True}, "agentes": {}},
                    gh=gh, cola=cola, repo="oscar/repo",
                    _tiempos=lambda con, n: {"revision": revision}, _guardar_meta=Mock(),
                )
                hija = C.Procesador.tarjeta_flecos(proc, None, 7, "Tarea",
                                                  {"archivos": ["*.py"], "prueba": "ci"},
                                                  {"pr_numero": 8, "rama_base": "main"})
                self.assertEqual(hija, 10)
                cola.t.mover.assert_called_once_with("I10", esperada)
                self.assertEqual(proc._guardar_meta.call_args.kwargs["flecos"]["columna"], esperada)

                hija_en_tablero = {
                    "repo": proc.repo, "numero": hija, "estado": esperada, "abierta": True,
                    "item_id": "I10", "autor": "oscar", "cuerpo": gh.crear_issue.call_args.args[2],
                }
                madre = {"repo": proc.repo, "numero": 7, "estado": C.T.DONE, "abierta": False}
                cola.nombre, cola.items, cola.gh = "tablero", [hija_en_tablero, madre], gh
                cola.t.mover.reset_mock()
                with patch.object(C.A, "leer", return_value={"activo": True, "max_a_la_vez": 1}):
                    movidas = C.gestion_automatica({"repo": proc.repo, "autores_autorizados": ["oscar"]}, cola, {})
                self.assertEqual(movidas, [hija] if esperada == C.T.PLANNING else [])
