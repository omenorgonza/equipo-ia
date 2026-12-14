import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import coordinador as C
import diagnosticos as D
import panel as P
from iateam import vigencia as V


class ReconciliarTablero(unittest.TestCase):
    def setUp(self):
        self.estado = Path(self.enterContext(tempfile.TemporaryDirectory(dir=C.LAB)))
        self.con = sqlite3.connect(":memory:")
        self.addCleanup(self.con.close)
        self.con.execute("""CREATE TABLE tareas
                            (repo, issue, estado, pid, causa, recuperacion, actualizada)""")
        self.tablero = Mock()
        self.tablero.items.return_value = []
        self.proc = SimpleNamespace(repo="oscar/demo", cola=SimpleNamespace(nombre="tablero", t=self.tablero))

    def tarjeta(self, n, estado, *, abierta=False, bloqueo="", repo="oscar/demo"):
        tarjeta = dict(numero=n, item_id=f"item-{n}", estado=estado, abierta=abierta, bloqueo=bloqueo,
                       repo=repo, titulo=f"Issue {n}", url="", prioridad=None, cuerpo="", etiquetas=[])
        self.tablero.items.return_value.append(tarjeta)
        return tarjeta

    def reconciliar(self):
        resumen = {}
        V.reconciliar(self.proc, self.con, self.estado, resumen, C.actualizar, C.T)
        return resumen

    def test_solo_mueve_cerradas_del_repo_que_no_estan_en_done_o_pro(self):
        for n, estado in enumerate((C.T.REVIEW, C.T.BACKLOG, C.T.TODO, C.T.PRO, C.T.DONE, None), 1):
            self.tarjeta(n, estado)
        self.tarjeta(7, C.T.TODO, abierta=True, bloqueo="Pendiente")
        self.tarjeta(8, C.T.REVIEW, repo="oscar/otro", bloqueo="Pendiente")
        self.assertEqual(self.reconciliar()["reconciliadas_done"], [1, 2, 3, 6])
        self.assertEqual([llamada.args for llamada in self.tablero.mover.call_args_list],
                         [(f"item-{n}", C.T.DONE) for n in (1, 2, 3, 6)])
        self.tablero.poner_texto.assert_not_called()

    def test_integrada_limpia_pausa_y_opciones_y_sale_de_atencion_del_panel(self):
        it = self.tarjeta(1, C.T.REVIEW, abierta=True, bloqueo="CI en rojo")
        self.con.execute("INSERT INTO tareas VALUES (?, 1, 'bloqueada', 123, 'CI en rojo', 'reintentar', NULL)",
                         (self.proc.repo,))
        D._escribir(self.estado / D.MOVIL, {
            "pausas": {"issue-1": {"corte": 12}, "issue-2": {"corte": 21}},
            "opciones": {"issue-1": {"opciones": [{"titulo": "Reintentar"}]}},
            "atendidos": {"issue-1": [12]},
        })
        self.tablero.poner_texto.side_effect = lambda _id, _campo, valor: it.update(bloqueo=valor)
        self.tablero.mover.side_effect = lambda _id, estado: it.update(estado=estado)
        it["abierta"] = False  # GitHub cerró la issue al integrar su PR.
        self.reconciliar()

        self.assertEqual(D.leer_pausa(self.estado, 1), {})
        self.assertIsNone(D.leer_opciones(self.estado, 1))
        self.assertEqual(D.leer_pausa(self.estado, 2), {"corte": 21})
        self.assertEqual(D._leer(self.estado / D.MOVIL)["atendidos"], {"issue-1": [12]})
        self.assertEqual(self.con.execute("SELECT estado, pid, causa, recuperacion FROM tareas").fetchone(),
                         ("cerrada", 0, None, None))

        cfg = {"repo": self.proc.repo, "tablero": {"numero": 1}}
        with patch.multiple(P, cacheado=Mock(side_effect=[{"items": [it]}, {}]),
                            datos_repo=Mock(return_value={"alertas": {}, "ci": {}, "secreto": True}),
                            progreso_tareas=Mock(return_value={}), prs_registro=Mock(return_value={}),
                            reanudaciones=Mock(return_value={}), motores_sin_cuota=Mock(return_value=[])):
            with patch.multiple(P.E, cfg_proyecto=Mock(return_value=cfg), color_proyecto=Mock(return_value="azul"),
                                coordinador_activo=Mock(return_value=False)):
                panel = P.estado_proyecto("demo", forzar=True)
        self.assertEqual(panel["tarjetas"][C.T.DONE][0]["bloqueo"], "")
        self.assertEqual(panel["atencion"], [])

    def test_reintenta_en_la_siguiente_vuelta_si_falla_el_movimiento(self):
        it = self.tarjeta(1, C.T.REVIEW)
        self.tarjeta(2, C.T.BACKLOG)

        def mover(item_id, estado):
            if item_id == "item-1" and self.tablero.mover.call_count == 1:
                raise RuntimeError("fallo transitorio")
            next(t for t in self.tablero.items.return_value if t["item_id"] == item_id)["estado"] = estado

        self.tablero.mover.side_effect = mover
        self.reconciliar()
        self.assertEqual([t["estado"] for t in self.tablero.items.return_value], [C.T.REVIEW, C.T.DONE])
        self.reconciliar()
        self.assertEqual(it["estado"], C.T.DONE)
        self.assertEqual(self.tablero.mover.call_count, 3)
