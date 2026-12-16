"""Columna de las tarjetas de flecos de una revisión aprobada."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import coordinador as C


class TarjetaFlecos(unittest.TestCase):
    def test_columna_de_las_tarjetas_nuevas(self):
        planning = {"flecos": {"columna": "Planning"}}
        for config, esperada, etiquetada in (
            ({}, C.T.BACKLOG, True),
            (planning, C.T.PLANNING, True),
            (planning, C.T.PLANNING, False),
        ):
            with self.subTest(config=config, etiquetada=etiquetada):
                agentes = {"local": {"etiqueta": "agent:local"}} if etiquetada else {}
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
                    cfg={**config, "revision": {"tarjeta_flecos": True}, "agentes": agentes},
                    gh=gh, cola=cola, repo="oscar/repo",
                    _tiempos=lambda con, n: {"revision": revision}, _guardar_meta=Mock(),
                )
                hija = C.Procesador.tarjeta_flecos(proc, None, 7, "Tarea",
                                                  {"archivos": ["*.py"], "prueba": "ci"},
                                                  {"pr_numero": 8, "rama_base": "main"})
                self.assertEqual(hija, 10)
                etiqueta = gh.crear_issue.call_args.args[1]
                self.assertEqual(etiqueta, "agent:local" if etiquetada else "")
                cola.t.mover.assert_called_once_with("I10", esperada)
                self.assertEqual(proc._guardar_meta.call_args.kwargs["flecos"]["columna"], esperada)

                hija_en_tablero = {
                    "repo": proc.repo, "numero": hija, "estado": esperada, "abierta": True,
                    "item_id": "I10", "autor": "oscar", "cuerpo": gh.crear_issue.call_args.args[2],
                    "etiquetas": [etiqueta] if etiqueta else [],
                }
                madre = {"repo": proc.repo, "numero": 7, "estado": C.T.DONE, "abierta": False}
                cola.nombre, cola.items, cola.gh = "tablero", [hija_en_tablero, madre], gh
                cola.t.mover.reset_mock()
                with patch.object(C.A, "leer", return_value={"activo": True, "max_a_la_vez": 1}):
                    cfg_auto = {"repo": proc.repo, "autores_autorizados": ["oscar"], "agentes": agentes}
                    movidas = C.gestion_automatica(cfg_auto, cola, {})
                if esperada == C.T.PLANNING and etiquetada:
                    self.assertEqual(movidas, [hija])
                    cola.t.mover.assert_called_once_with("I10", C.T.TODO)
                else:
                    self.assertEqual(movidas, [])
                    cola.t.mover.assert_not_called()
