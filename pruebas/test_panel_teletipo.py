"""Actividad del pie del panel."""

import unittest
from pathlib import Path

from iateam import panel_teletipo as teletipo

VIVAS = ("To Do", "Doing", "Testing / Review")


class Teletipo(unittest.TestCase):
    def test_dos_proyectos(self):
        todo, _, revision = VIVAS
        cola = {"99": {"tras": [98], "texto": "🟡 en cola tras #98: comparte backend.py"}}
        grupos = {todo: [{"numero": 99, "repo": "Org/App"}],
                  revision: [{"numero": 98, "motivo": "pr_por_integrar",
                              "progreso": {"paso": "integrar", "pr": 109}}]}
        proyectos = [
            {"nombre": "App", "tarjetas": teletipo.con_solapes(grupos, todo, "org/app", cola)},
            {"nombre": "Web", "sin_cuota": [{"motor": "autor", "texto": "Servicio sin cuota"}],
             "tarjetas": {todo: [{"numero": 11, "agente": "autor"}],
                          revision: [{"numero": 12, "motivo": "ci_pendiente",
                                      "siguiente": "⏳ CI pendiente en la PR #15"}]}}]
        self.assertEqual(teletipo.mensajes(proyectos, VIVAS), [
            "App #99 · 🟡 en cola tras #98: comparte backend.py",
            "App #98 · Integrando PR #109",
            "Web #11 · autor · Servicio sin cuota",
            "Web #12 · ⏳ CI pendiente en la PR #15"])

    def test_en_espera(self):
        p = {"nombre": "Web", "tarjetas": {"Done": [{"numero": 9}]}}
        self.assertEqual(teletipo.mensajes([p], VIVAS), ["Equipo en espera"])

    def test_progreso_sin_duplicar(self):
        pg = {"numero": 5, "paso": "agente", "agente": "Ada"}
        p = {"nombre": "Web", "progreso": [pg, {"numero": 7, "paso": "ci"}],
             "tarjetas": {VIVAS[1]: [{"numero": 5, "progreso": pg}]}}
        self.assertEqual(teletipo.mensajes([p], VIVAS), ["Web #5 · Ada trabajando", "Web #7 · CI pendiente"])

    def test_pagina(self):
        pagina = teletipo.insertar((Path(__file__).resolve().parents[1] / "panel.html").read_text(encoding="utf-8"))
        for marca in ("actualizarTeletipo(datos.teletipo)", "#teletipo:hover", "#teletipo:focus-within",
                      'tabindex="0"', "animation-play-state: paused", "prefers-reduced-motion: reduce", "animation: none"):
            self.assertIn(marca, pagina)
