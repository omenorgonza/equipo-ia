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
                gh = Mock(repo="oscar/repo")
                gh.crear_issue.return_value = 10
                gh.run.return_value = '{"id":"N10"}'
                proc = SimpleNamespace(
                    cfg={"flecos": {"agrupar": "tarea", **config.get("flecos", {})},
                         "revision": {"tarjeta_flecos": True}, "agentes": agentes},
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
                gh.comentar.assert_not_called()
                self.assertEqual(gh.crear_issue.call_args.args[0], "Flecos de #7: Tarea")
                self.assertIn("Aclarar el nombre", hija_en_tablero["cuerpo"])

    def test_sin_agrupar_conserva_la_tarjeta_individual(self):
        gh = SimpleNamespace(crear_issue=Mock(return_value=99))
        args = ("Flecos de #7: Tarea", "agent:local", "Hallazgos")
        self.assertEqual(C.FLECOS.publicar(gh, {}, 7, *args), (99, True))
        gh.crear_issue.assert_called_once_with(*args)

    def test_una_tarjeta_por_semana(self):
        import json

        tarjetas, comentarios = [], []

        def crear(titulo, etiqueta, cuerpo):
            self.assertEqual(etiqueta, "")
            tarjetas.append({"number": len(tarjetas) + 10, "title": titulo, "body": cuerpo})
            return tarjetas[-1]["number"]

        gh = Mock(repo="oscar/repo")
        gh.run.side_effect = lambda *args: json.dumps(tarjetas)
        gh.crear_issue.side_effect = crear
        gh.comentar.side_effect = lambda n, texto: comentarios.append((n, texto))
        gh.comentarios.side_effect = lambda n: [{"cuerpo": t} for i, t in comentarios if i == n]
        revision = {"completa_sha": "s", "rondas": [{"autor": "local", "hallazgos": [
            {"gravedad": "menor", "archivo": "a.py", "detalle": "Aclarar el nombre"},
        ]}]}
        proc = SimpleNamespace(cfg={"revision": {"tarjeta_flecos": True}, "agentes": {},
                                    "flecos": {"agrupar": "semana"}},
                               gh=gh, cola=None, repo="oscar/repo", _guardar_meta=Mock(),
                               _tiempos=lambda con, n: {"revision": revision})

        def publicar(n):
            return C.Procesador.tarjeta_flecos(proc, None, n, "Tarea", {"archivos": ["*.py"], "prueba": "ci"},
                                               {"pr_numero": n + 100, "rama_base": "main"})

        with patch.object(C.FLECOS, "semana_actual", return_value="2026-W53") as semana:
            self.assertEqual(publicar(7), 10)
            self.assertEqual(publicar(8), 10)
            self.assertEqual(publicar(7), 10)
            self.assertEqual(len(tarjetas), 1)
            self.assertEqual([n for n, _ in comentarios], [10, 10])
            for n, (_, texto) in enumerate(comentarios, 7):
                self.assertIn(f"de #{n} ", texto)
                self.assertIn("Aclarar el nombre", texto)
            semana.return_value = "2027-W01"
            self.assertEqual(publicar(9), 11)
            self.assertEqual(len(tarjetas), 2)
            self.assertEqual([n for n, _ in comentarios], [10, 10, 11])

    def test_rama_base_de_los_flecos(self):
        import json

        temporal = "feat/006-import-screen"
        for base, destino, existe, enlaces, esperada in (
            ("main", "", True, [], "main"),
            (temporal, "release", True, [], "release"),
            (temporal, "", True, [(temporal, "main")], temporal),
            (temporal, "", True, [(temporal, "pila"), ("pila", "main")], temporal),
            (temporal, "", True, [], "main"),
            (temporal, "", True, [(temporal, "pila"), ("pila", temporal)], "main"),
            (temporal, "", False, [(temporal, "main")], "main"),
        ):
            with self.subTest(base=base, destino=destino, existe=existe, enlaces=enlaces):
                gh = Mock(repo="oscar/repo")

                def consultar(*args, **kwargs):
                    if args[0] == "api":
                        return json.dumps({"name": base} if existe else {"message": "Not Found"})
                    rama = args[args.index("--head") + 1]
                    return json.dumps([{"baseRefName": b, "isCrossRepository": False}
                                       for a, b in enlaces if a == rama])

                gh.run.side_effect = consultar
                datos = {"rama_destino": destino, "archivos": ["*.py"], "prueba": "ci"}
                cuerpo = C.FLECOS.contenido(57, "Tarea", datos, {"pr_numero": 81, "rama_base": base},
                                            "local", [], C.publicable, C._corto, gh)
                self.assertEqual(C.parsear_issue(cuerpo)["rama_base"], esperada)
                self.assertEqual(f"desde `{temporal}`" in cuerpo, base != esperada and not destino)
                if destino or base == "main":
                    gh.run.assert_not_called()
                elif existe:
                    args = gh.run.call_args.args
                    self.assertEqual(args[args.index("--state") + 1], "open")


class PermisosFlecos(unittest.TestCase):
    def test_patrones_de_pruebas(self):
        ruta = "frontend/src/app.ts"
        for madre, config, esperado in (
            (["frontend/tests/*"], ["otras/*"], ["frontend/tests/*"]),
            ([], ["qa/*", "qa/*"], ["qa/*"]),
            ([], None, []),
        ):
            with self.subTest(madre=madre, config=config):
                datos = {"archivos": ["frontend/src/*", *madre], "prueba": "ci"}
                cuerpo = C.FLECOS.contenido(
                    7, "Tarea", datos, {"rama_base": "main", "pr_numero": 8}, "local",
                    [{"archivo": ruta, "detalle": "Aclarar"}], C.publicable, C._corto, Mock(), config)
                self.assertEqual(C.parsear_issue(cuerpo)["archivos"], [ruta, *esperado])
