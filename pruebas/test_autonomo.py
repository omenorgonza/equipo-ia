"""Pruebas unitarias de iateam/autonomo.py: «Gestión automática», Planning → To Do (#240)."""

import contextlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

RAIZ = Path(__file__).resolve().parents[1]
for ruta in (RAIZ, RAIZ / "repo-plantilla" / ".equipo-ia"):
    if str(ruta) not in sys.path:
        sys.path.insert(0, str(ruta))

import tablero_lib as T  # noqa: E402
import coordinador as C  # noqa: E402
from iateam import autonomo as A  # noqa: E402

R = "oscar/x"
AGENTES = {"local": {"etiqueta": "agent:local"}, "claude": {"etiqueta": "agent:claude"},
           "codex": {"etiqueta": "agent:codex", "activo": False}}
ACTIVO = {"activo": True, "max_a_la_vez": 1}


class DesbloqueoAutomatico(unittest.TestCase):
    def setUp(self):
        recursos = self.enterContext(contextlib.ExitStack())
        self.ruta = Path(recursos.enter_context(tempfile.TemporaryDirectory()))
        recursos.enter_context(patch.multiple(C, ESTADO=self.ruta, PD=self.ruta,
                                              DB_PATH=self.ruta / "registro.db", STOP_PATH=self.ruta / "DETENER"))
        recursos.enter_context(patch.object(C, "traductor_avisos", return_value=None))
        recursos.enter_context(patch.object(C.D, "notificar"))
        self.ejecucion = 1
        self.con = recursos.enter_context(contextlib.closing(C.db()))
        self.proc = object.__new__(C.Procesador)
        self.proc.repo, self.proc.cfg = R, {"agentes": AGENTES}
        self.proc.gh = Mock()
        self.proc.gh.comentarios.return_value = []
        self.proc.cola = Mock(nombre="tablero")
        self.proc.cola.nombre = "tablero"
        self.proc._log_archivo = Mock(return_value=self.ruta / "bloqueo.log")

    def pausar(self, activo=True, evidencia="AssertionError: 90 != 100"):
        (self.ruta / "config.json").write_text(json.dumps({"autonomo": {"activo": activo}}))
        self.assertTrue(C.reservar(self.con, R, 1, "local", "Prueba de CI", False))
        C.actualizar(self.con, R, 1, paso="ci")
        (self.ruta / C.D.PROGRESO).write_text(json.dumps({
            "pid": os.getpid(), "tareas": {"1": {"pid": os.getpid(), "inicio_tarea_ts": self.ejecucion}},
        }), encoding="utf-8")
        self.ejecucion += 1
        self.proc._bloquear(self.con, 1, C.Bloqueo("CI en rojo: pruebas=FAILURE (PR #3)", "Reintenta", evidencia))
        return C.obtener(self.con, R, 1)

    def test_reintenta_la_recomendada_y_marca_el_segundo_fallo_igual(self):
        fila = self.pausar()
        self.assertEqual((fila["estado"], fila["paso"]), ("pendiente", C.PASOS[C.PASOS.index("agente") - 1]))
        self.proc.cola.desbloquear.assert_called_once_with(1)
        self.assertIn("Aplicada la opción 1 (A). Reintentar con el agente", self.proc.gh.comentar.call_args.args[1])

        with patch.object(C.DS, "nivel_2") as nivel_2:  # #242: el nivel 2 tiene sus propias pruebas
            self.assertEqual(self.pausar()["estado"], "bloqueada")
        nivel_2.assert_called_once()
        self.proc.cola.desbloquear.assert_called_once_with(1)
        aviso = next(c.args[1] for c in self.proc.gh.comentar.call_args_list if A.AVISO_NIVEL_2 in c.args[1])
        self.assertIn("2.º intento · mismo fallo", aviso)
        movil = json.loads((self.ruta / C.D.MOVIL).read_text())
        self.assertEqual(movil["opciones"]["issue-1"]["desbloqueo_nivel"], 2)

    def test_firma_distinta_puede_reintentarse(self):
        self.assertEqual(self.pausar()["estado"], "pendiente")
        self.assertEqual(self.pausar(evidencia="AssertionError: 7 != 9")["estado"], "pendiente")
        self.assertEqual(self.proc.cola.desbloquear.call_count, 2)

    def test_apagado_conserva_la_pausa(self):
        self.assertEqual(self.pausar(activo=False)["estado"], "bloqueada")
        self.proc.cola.desbloquear.assert_not_called()
        self.proc.gh.comentar.assert_called_once()

    def test_si_falla_el_tablero_conserva_la_pausa_y_el_paso(self):
        self.proc.cola.desbloquear.side_effect = RuntimeError("Tablero no disponible")
        fila = self.pausar()
        self.assertEqual((fila["estado"], fila["paso"]), ("bloqueada", "ci"))
        self.assertIn("CI en rojo", fila["causa"])
        self.assertIn("Tablero no disponible", self.proc.gh.comentar.call_args.args[1])

    def test_senal_de_parada_conserva_la_pausa(self):
        C.STOP_PATH.touch()
        self.assertEqual(self.pausar()["estado"], "bloqueada")
        self.proc.cola.desbloquear.assert_not_called()

    def test_solo_aplica_la_recomendada_si_puede_completarla(self):
        diag = {"intento": {"firma": "abc"}, "opciones": [
            {"accion": {"tipo": "reanudar"}},
            {"accion": {"tipo": "agente"}, "recomendada": True},
        ]}
        self.assertIsNone(A.opcion_pausa(diag))
        diag["opciones"][1]["accion"]["tipo"] = "aceptar"
        self.assertEqual(A.opcion_pausa(diag), 2)


def card(n, estado=T.PLANNING, prioridad="P2 normal", deps=(), agente="local", autor="oscar", **extra):
    cuerpo = (f"### Agente\n\n{agente}\n\n### Archivos permitidos\n\na{n}.py\n\n### Dependencias\n\n"
              + (" ".join(f"#{d}" for d in deps) or "ninguna"))
    return {"item_id": f"I{n}", "numero": n, "repo": R, "titulo": f"Tarea {n}", "cuerpo": cuerpo,
            "creada": f"2026-01-{n:02d}", "abierta": True, "etiquetas": [f"agent:{agente}"], "estado": estado,
            "prioridad": prioridad, "bloqueo": "", "autor": autor, **extra}


def elegir(items, auto=ACTIVO, sin_cuota=lambda _a: False):
    return A.elegir(items, R, auto, T, AGENTES, ["oscar"], sin_cuota)


def numeros(items, **kw):
    return [it["numero"] for it in elegir(items, **kw)[0]]


class Normalizar(unittest.TestCase):
    def test_solo_true_enciende_y_limites_validos(self):
        self.assertEqual(A.normalizar(None), {"activo": False, "max_a_la_vez": 1})
        self.assertEqual(A.normalizar({"activo": "true", "max_a_la_vez": 9}), {"activo": False, "max_a_la_vez": 1})
        self.assertEqual(A.normalizar({"activo": True, "max_a_la_vez": 3}), {"activo": True, "max_a_la_vez": 3})
        self.assertEqual(A.normalizar({"activo": True, "max_a_la_vez": True})["max_a_la_vez"], 1)

    def test_leer_config_ilegible_queda_apagado(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "config.json"
            self.assertFalse(A.leer(p)["activo"])
            p.write_text("{a medias", encoding="utf-8")
            self.assertFalse(A.leer(p)["activo"])
            p.write_text(json.dumps({"autonomo": ACTIVO}), encoding="utf-8")
            self.assertTrue(A.leer(p)["activo"])


class OrdenDeSeleccion(unittest.TestCase):
    def test_prioridad_despues_antiguedad_y_numero(self):
        items = [card(5, prioridad="P3 baja"), card(4), card(3, prioridad="P0 urgente"), card(2)]
        self.assertEqual(numeros(items, auto={"activo": True, "max_a_la_vez": 5}), [3, 2, 4, 5])

    def test_solo_planning_abiertas_del_repo(self):
        otro = dict(card(1), repo="otro/y")
        items = [otro, card(2, abierta=False), card(3, estado=T.BACKLOG), card(4)]
        self.assertEqual(numeros(items, auto={"activo": True, "max_a_la_vez": 5}), [4])


class Limites(unittest.TestCase):
    def test_apagado_no_mueve_nada(self):
        elegidas, esperas = elegir([card(1), card(2)], auto={"activo": False, "max_a_la_vez": 5})
        self.assertEqual((elegidas, esperas), ([], {}))

    def test_max_a_la_vez_cuenta_todo_y_doing(self):
        items = [card(1, estado=T.TODO), card(2, estado=T.DOING), card(3), card(4), card(5)]
        self.assertEqual(numeros(items, auto={"activo": True, "max_a_la_vez": 3}), [3])
        self.assertEqual(numeros(items, auto={"activo": True, "max_a_la_vez": 2}), [])
        self.assertIn("sin hueco", elegir(items)[1][3])

    def test_madre_dividida_no_ocupa_ni_se_mueve(self):
        madre = card(1, estado=T.DOING)
        madre["cuerpo"] += "\n\n### Subtareas\n\n- #2 hija\n"
        otra = card(3)
        otra["cuerpo"] += "\n\n### Subtareas\n\n- #4 hija\n"
        elegidas, esperas = elegir([madre, otra, card(5)])
        self.assertEqual([it["numero"] for it in elegidas], [5])
        self.assertIn("madre", esperas[3])

    def test_epicas_por_etiqueta_o_titulo(self):
        items = [card(1, etiquetas=["épica"]), dict(card(2), titulo="Épica: todo"), card(3)]
        elegidas, esperas = elegir(items)
        self.assertEqual([it["numero"] for it in elegidas], [3])
        self.assertIn("épica", esperas[1])
        self.assertIn("épica", esperas[2])

    def test_dependencias_hasta_done(self):
        for estado, pasa in ((T.PLANNING, False), (T.TODO, False), (T.REVIEW, False), (T.DONE, True)):
            with self.subTest(estado=estado):
                dep = card(1, estado=estado, prioridad="P3 baja")
                items = [dep, card(2, prioridad="P0 urgente", deps=(1,))]
                auto = {"activo": True, "max_a_la_vez": 5}
                self.assertEqual(2 in numeros(items, auto=auto), pasa)
        cerrada = card(1, estado=T.REVIEW, abierta=False)
        self.assertEqual(numeros([cerrada, card(2, deps=(1,))]), [2])

    def test_dependencia_fuera_del_tablero(self):
        items = [card(2, deps=(9,))]
        self.assertIn("fuera del tablero", elegir(items)[1][2])  # sin saber su estado, espera

        def falla(_n):
            raise RuntimeError("sin red")
        for lista, pasa in ((lambda n: n != 9, False), (lambda n: n == 9, True), (falla, False)):
            with self.subTest(pasa=pasa):
                elegidas, _ = A.elegir(items, R, ACTIVO, T, AGENTES, ["oscar"], dep_lista=lista)
                self.assertEqual(bool(elegidas), pasa)

    def test_dependencia_espera_y_pasa_otra(self):
        items = [card(1, prioridad="P2 normal"), card(2, prioridad="P0 urgente", deps=(1,)), card(3, prioridad="P3 baja")]
        elegidas, esperas = elegir(items)
        self.assertEqual([it["numero"] for it in elegidas], [1])
        self.assertIn("dependencia #1", esperas[2])

    def test_cuota_agente_inactivo_bloqueo_y_autor(self):
        items = [card(1, agente="claude"), card(2, agente="codex"), card(3, bloqueo="falló"),
                 card(4, autor="otro"), card(5)]
        elegidas, esperas = elegir(items, auto={"activo": True, "max_a_la_vez": 5},
                                   sin_cuota=lambda a: a == "claude")
        self.assertEqual([it["numero"] for it in elegidas], [5])
        self.assertIn("sin cuota", esperas[1])
        self.assertIn("no está activo", esperas[2])
        self.assertIn("Bloqueo", esperas[3])
        self.assertIn("autor", esperas[4])


class ColaFalsa:
    nombre = "tablero"

    def __init__(self, items, al_mover=None, cerradas=()):
        self.items, self.movidas, self.al_mover, self.cerradas = items, [], al_mover, set(cerradas)
        self.t = self.gh = self

    def mover(self, item_id, estado):
        self.movidas.append((item_id, estado))
        if self.al_mover:
            self.al_mover()

    def issue(self, numero):
        return {"number": numero, "state": "CLOSED" if numero in self.cerradas else "OPEN"}


class Paso(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.cfg_path = Path(self.dir.name) / "config.json"
        self.parar = Path(self.dir.name) / "DETENER"
        self.cfg = {"repo": R, "agentes": AGENTES, "autores_autorizados": ["oscar"]}

    def tearDown(self):
        self.dir.cleanup()

    def guardar(self, auto):
        self.cfg_path.write_text(json.dumps({"autonomo": auto}), encoding="utf-8")

    def paso(self, cola):
        resumen = {}
        movidas = A.paso(self.cfg, cola, self.cfg_path, self.parar, T, lambda _a: False, resumen)
        return movidas, resumen

    def test_mueve_en_orden_y_respeta_hueco(self):
        self.guardar({"activo": True, "max_a_la_vez": 2})
        cola = ColaFalsa([card(1, prioridad="P3 baja"), card(2, prioridad="P1 alta"), card(3)])
        movidas, resumen = self.paso(cola)
        self.assertEqual(movidas, [2, 3])
        self.assertEqual(cola.movidas, [("I2", T.TODO), ("I3", T.TODO)])
        self.assertEqual(resumen, {"auto_a_todo": [2, 3]})
        self.assertEqual(self.paso(cola)[0], [])  # ya no hay hueco

    def test_dependencia_externa_cerrada_se_consulta_en_github(self):
        self.guardar({"activo": True, "max_a_la_vez": 5})
        self.assertEqual(self.paso(ColaFalsa([card(2, deps=(9,))], cerradas={9}))[0], [2])
        self.assertEqual(self.paso(ColaFalsa([card(2, deps=(9,))]))[0], [])

    def test_apagado_no_mueve(self):
        self.guardar({"activo": False, "max_a_la_vez": 5})
        cola = ColaFalsa([card(1)])
        self.assertEqual(self.paso(cola), ([], {}))
        self.assertEqual(cola.movidas, [])

    def test_parar_ya_corta_a_la_primera(self):
        self.guardar({"activo": True, "max_a_la_vez": 5})
        cola = ColaFalsa([card(1), card(2), card(3)],
                         al_mover=lambda: self.guardar({"activo": False, "max_a_la_vez": 5}))
        self.assertEqual(self.paso(cola)[0], [1])

    def test_senal_de_parada(self):
        self.guardar({"activo": True, "max_a_la_vez": 5})
        self.parar.write_text("ya", encoding="utf-8")
        cola = ColaFalsa([card(1)])
        self.assertEqual(self.paso(cola)[0], [])


class EquipoFalso:
    def __init__(self, cfg):
        self.cfg, self.guardado = cfg, None

    def cfg_proyecto(self, _nombre):
        return self.cfg

    def guardar_cfg_proyecto(self, _nombre, cambios):
        self.guardado = cambios


class GuardarPanel(unittest.TestCase):
    def test_activar_validar_y_parar_ya(self):
        E = EquipoFalso({"autonomo": {"activo": True, "max_a_la_vez": 3}})
        cache = {"x": 1}
        r, codigo = A.guardar_panel(E, "demo", {"parar": True}, cache)
        self.assertEqual((codigo, r["activo"], r["max_a_la_vez"]), (200, False, 3))
        self.assertEqual(E.guardado, {"autonomo": {"activo": False, "max_a_la_vez": 3}})
        self.assertEqual(cache, {})
        for malo in ({"activo": "sí"}, {"max_a_la_vez": 7}, {"max_a_la_vez": 2.0}, {"max_a_la_vez": True}):
            with self.subTest(malo=malo):
                self.assertEqual(A.guardar_panel(E, "demo", malo)[1], 400)
        r, codigo = A.guardar_panel(E, "demo", {"activo": True, "max_a_la_vez": 2})
        self.assertEqual(E.guardado, {"autonomo": {"activo": True, "max_a_la_vez": 2}})


if __name__ == "__main__":
    unittest.main()
