"""Reglas del orden de integración compartido."""
import unittest

import coordinador as C
from iateam import orden_integracion as O

REPO = "oscar/demo"


def tarjeta(n, cuerpo="", prioridad="P2", estado=C.T.REVIEW, repo=REPO):
    return {"repo": repo, "numero": n, "estado": estado, "abierta": True, "titulo": f"Tarea {n}",
            "url": f"https://github.com/{repo}/issues/{n}", "prioridad": prioridad,
            "creada": f"2026-01-{n:02}", "cuerpo": cuerpo, "etiquetas": [], "bloqueo": ""}


def pr(n, *, ci="verde", conflicto=False, archivos=()):
    return {"pr": n + 100, "ci": ci, "conflicto": conflicto, "borrador": False, "archivos": list(archivos)}


class TestOrdenIntegracion(unittest.TestCase):
    def calcular(self, items, *prs, **kwargs):
        return O.calcular(items, {(REPO, p["pr"] - 100): p for p in prs}, **kwargs)

    def numeros(self, items, *prs, **kwargs):
        return [it["numero"] for it in self.calcular(items, *prs, **kwargs)]

    def test_dependencia_vence_prioridad_y_solape(self):
        items = [tarjeta(1, "### Dependencias\n#2", "P0"), tarjeta(2)]
        self.assertEqual(self.numeros(items, pr(1, archivos=["a.py"]), pr(2, archivos=["a.py"])), [2, 1])

    def test_hijas_en_el_orden_de_la_madre(self):
        items = [tarjeta(1, prioridad="P0"), tarjeta(2), tarjeta(3, "### Subtareas\n- #2\n- #1", estado=C.T.DOING)]
        self.assertEqual(self.numeros(items, pr(1), pr(2)), [2, 1])

    def test_conflicto_al_final_y_no_desbloquea_dependientes(self):
        items = [tarjeta(1, prioridad="P0"), tarjeta(2), tarjeta(3, "### Dependencias\n#1")]
        orden = self.calcular(items, pr(1, conflicto=True), pr(2), pr(3))
        self.assertEqual([it["numero"] for it in orden], [2, 1])
        self.assertTrue(orden[-1]["conflicto"])
        self.assertIn("resolver conflictos", O.linea(orden))

    def test_solape_mas_antigua_primero_con_nota(self):
        items = [tarjeta(2, prioridad="P0"), tarjeta(1)]
        orden = self.calcular(items, pr(1, archivos=["a.py"]), pr(2, archivos=["a.py"]))
        self.assertEqual([it["numero"] for it in orden], [1, 2])
        self.assertIn("comparte a.py con #1", orden[1]["nota"])

    def test_ci_roja_excluida_y_no_desbloquea_dependientes(self):
        items = [tarjeta(1), tarjeta(2, "### Dependencias\n#1"), tarjeta(3)]
        self.assertEqual(self.numeros(items, pr(1, ci="rojo"), pr(2), pr(3)), [3])

    def test_desempate_por_prioridad(self):
        items = [tarjeta(1, prioridad="P3"), tarjeta(2, prioridad="P1"), tarjeta(3, prioridad="P1")]
        self.assertEqual(self.numeros(items, pr(1), pr(2), pr(3)), [2, 3, 1])

    def test_solape_con_pr_bloqueada_no_desplaza_una_pr_lista(self):
        items = [tarjeta(1, "### Dependencias\n#4"), tarjeta(2, prioridad="P0"), tarjeta(3), tarjeta(4)]
        prs = [pr(1, archivos=["a.py"]), pr(2, archivos=["a.py"]), pr(3), pr(4, ci="rojo")]
        self.assertEqual(self.numeros(items, *prs), [2, 3])

    def test_ciclo_de_dependencias_no_aparece_en_el_orden(self):
        items = [tarjeta(1, "### Dependencias\n#2"), tarjeta(2, "### Dependencias\n#1"), tarjeta(3)]
        self.assertEqual(self.numeros(items, pr(1), pr(2), pr(3)), [3])

    def test_dependencia_nativa_entre_repos_con_mismo_numero(self):
        otro = "oscar/otro"
        items = [tarjeta(1, prioridad="P0"), tarjeta(1, repo=otro)]
        orden = O.calcular(items, {(REPO, 1): pr(1), (otro, 1): pr(1)}, {(REPO, 1): {(otro, 1)}})
        self.assertEqual([it["repo"] for it in orden], [otro, REPO])
