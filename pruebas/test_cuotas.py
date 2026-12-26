"""Cuotas compartidas y migración de pausas locales."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import time
import types
import unittest

import diagnosticos as D
from iateam import cuotas
from iateam.cuotas import _respaldo_cuotas


class Cuotas(unittest.TestCase):
    def test_migracion_conserva_espera_mayor_y_aviso(self):
        with TemporaryDirectory() as lab:
            a, b = (Path(lab) / "proyectos" / p / "estado" for p in "ab")
            D._escribir(a / D.CUOTAS, {"claude": {"renueva": 2000, "avisado_sin_cuota": True}})
            D._escribir(b / D.CUOTAS, {"claude": {"renueva": 3000}, "otro": {"renueva": 4000}})
            respaldo = _respaldo_cuotas()
            self.assertTrue(respaldo.motor_sin_cuota(b, "claude", 2500))
            self.assertTrue(D.marcar_disponible(a, "claude")["avisado_sin_cuota"])
            self.assertEqual(respaldo.leer_cuotas(b), {"otro": {"renueva": 4000}})
            respaldo.registrar_sin_cuota(b, "claude", "Claude", "autor", "", 5000)
            self.assertTrue(D.motor_sin_cuota(a, "claude", 5100))

    def test_ruta_antigua_lee_y_actualiza_la_cuota_comun(self):
        with TemporaryDirectory() as lab:
            a, b = (Path(lab) / "proyectos" / p / "estado" for p in "ab")
            D.registrar_sin_cuota(a, "claude", "Claude", "autor", "", 1000)
            local = a / D.CUOTAS
            self.assertEqual(D._leer(local), D.leer_cuotas(b))
            D.marcar_avisado(b, "claude")
            self.assertTrue(D._leer(local)["claude"]["avisado_sin_cuota"])
            local.write_text("{}", encoding="utf-8")
            self.assertEqual(D.leer_cuotas(b), {})


AHORA = time.mktime((2026, 12, 25, 23, 50, 0, 0, 0, -1))  # 25/12, cuando Codex agotó su límite
CODEX_2512 = ("You've hit your usage limit. Upgrade to Pro (https://chatgpt.com/explore/pro), visit "
              "https://chatgpt.com/codex/settings/usage to purchase more credits or try again at Dec 26th, 2026 "
              "10:58 PM.")


class RenovacionCuota(unittest.TestCase):
    def test_mensaje_real_de_codex_del_25_12(self):
        esperado = time.mktime((2026, 12, 26, 22, 58, 0, 0, 0, -1)) + 60
        for renovacion in (D.renovacion_cuota, _respaldo_cuotas().renovacion_cuota):
            self.assertEqual(renovacion(CODEX_2512, AHORA), esperado)
            self.assertEqual(renovacion(json.dumps({"type": "error", "message": CODEX_2512}), AHORA), esperado)

    def test_formatos_actuales_y_duraciones(self):
        for texto, seg in (("Try again in 2 hours.", 7200), ("resets in 30 min", 1800), ("retry in 45s", 45),
                           ("Try again in 1 day 22 hours 58 minutes.", 86400 + 22 * 3600 + 58 * 60)):
            self.assertEqual(D.renovacion_cuota(texto, AHORA), AHORA + seg + 60, texto)
        self.assertEqual(D.renovacion_cuota(f"Claude AI usage limit reached|{int(AHORA) + 5400}", AHORA),
                         int(AHORA) + 5460)
        self.assertIsNone(D.renovacion_cuota("You've hit your usage limit. Try again later.", AHORA))

    def test_solo_hora_es_hoy_o_manana(self):
        manana = time.mktime((2026, 12, 26, 9, 5, 0, 0, 0, -1)) + 60
        self.assertEqual(D.renovacion_cuota("or try again at 9:05 AM.", AHORA), manana)
        self.assertIsNone(D.renovacion_cuota("try again at Dec 20th, 2026 10:58 PM.", AHORA))  # pasada


class FalsoGH:
    def __init__(self, etiquetas):
        self.etiquetas, self.comentarios = etiquetas, []

    def issue(self, numero):
        return {"labels": [{"name": e} for e in self.etiquetas]}

    def comentar(self, numero, texto):
        self.comentarios.append(texto)


class ReservaAutor(unittest.TestCase):
    def cfg(self, reservas=None, local_plus=True):
        agentes = {n: {"etiqueta": f"agente:{n}", "activo": True} for n in ("codex", "local-plus", "claude")}
        agentes["local-plus"]["activo"] = local_plus
        return {"agentes": agentes, **({"autores": {"reservas": reservas}} if reservas is not None else {})}

    def elegir(self, cfg, horas=23.0, etiquetas=("agente:codex",), conocida=True, libres=None):
        e = {"renueva": AHORA + horas * 3600, "hora_conocida": conocida}
        return cuotas.reserva_autor(cfg, "codex", e, AHORA, set(etiquetas),
                                    lambda a: libres is None or a in libres)

    def test_sin_cuota_para_rato_pasa_a_la_primera_reserva_disponible(self):
        cfg = self.cfg({"codex": ["local-plus", "claude"]})
        self.assertEqual(self.elegir(cfg), "local-plus")
        self.assertEqual(self.elegir(cfg, libres={"claude"}), "claude")              # local-plus sin cuota/sesión
        self.assertEqual(self.elegir(self.cfg(["local-plus", "claude"], local_plus=False)), "claude")  # apagado
        self.assertEqual(self.elegir(cfg, horas=0.5, conocida=False), "local-plus")  # hora desconocida
        self.assertIsNone(self.elegir(cfg, libres=set()))                            # nadie libre: espera

    def test_espera_corta_sin_reservas_o_agente_fijo_esperan(self):
        self.assertIsNone(self.elegir(self.cfg({"codex": ["local-plus", "claude"]}), horas=20 / 60))
        self.assertIsNone(self.elegir(self.cfg()))
        self.assertIsNone(self.elegir(self.cfg({"claude": "codex"})))
        self.assertIsNone(self.elegir(self.cfg({"codex": ["local-plus"]}), etiquetas=("agente:codex", "agente-fijo")))

    def preparar(self, etiquetas, cfg, tablero=False):
        cambios, actualizados, fila = [], [], {"agente": "codex"}
        gh = FalsoGH(etiquetas)
        cola = types.SimpleNamespace(nombre="tablero" if tablero else "etiquetas", desbloquear=lambda n: None)
        proc = types.SimpleNamespace(cfg=cfg, gh=gh, cola=cola, repo="o/r",
                                     _cambiar_agente=lambda n, a, origen: cambios.append((n, a)),
                                     _tiempos=lambda con, n: {"sin_cuota": {"motor": "codex"}, "plan": 1})
        agente_de = {v["etiqueta"]: k for k, v in cfg["agentes"].items()}
        C = types.SimpleNamespace(
            reloj=lambda: AHORA, ESTADO=Path("."), json=json, log=lambda *_: None, sin_sesion=lambda c, a: False,
            CUOTAS=types.SimpleNamespace(motor_sin_cuota=lambda est, a, t: False, servicio_de=lambda m, c: "Codex",
                                         texto_aviso_cuota=D.texto_aviso_cuota, leer_cuotas=lambda est: {}),
            agente_de_etiquetas=lambda c, etq: next((agente_de[e] for e in etq if e in agente_de), None),
            obtener=lambda con, repo, n: fila, cerrojo_agentes=lambda *a, **k: open(__file__),
            actualizar=lambda con, repo, n, **campos: actualizados.append(campos))
        return proc, gh, C, cambios, actualizados

    def test_pausa_pasa_la_tarea_a_la_reserva_con_un_solo_aviso(self):
        cfg = self.cfg({"codex": ["local-plus", "claude"]})
        proc, gh, C, cambios, actualizados = self.preparar(["agente:codex", "ready"], cfg)
        e = {"renueva": AHORA + 23 * 3600, "hora_conocida": True}
        self.assertEqual(cuotas.autor_a_reserva(proc, None, 64, "codex", e, C=C), "local-plus")
        self.assertEqual(cambios, [(64, "local-plus")])
        self.assertEqual(len(gh.comentarios), 1)
        self.assertIn("local-plus", gh.comentarios[0])
        self.assertEqual(actualizados[0]["agente"], "local-plus")
        self.assertEqual(actualizados[0]["estado"], "pendiente")
        self.assertNotIn("sin_cuota", json.loads(actualizados[0]["tiempos"]))

    def test_tablero_usa_el_comentario_del_cambio_y_agente_fijo_espera(self):
        cfg = self.cfg({"codex": ["local-plus"]})
        e = {"renueva": AHORA + 23 * 3600, "hora_conocida": True}
        proc, gh, C, cambios, _ = self.preparar(["agente:codex"], cfg, tablero=True)
        self.assertEqual(cuotas.autor_a_reserva(proc, None, 9, "codex", e, C=C), "local-plus")
        self.assertEqual(gh.comentarios, [])  # el aviso es el «Agente cambiado» del tablero
        proc, gh, C, cambios, actualizados = self.preparar(["agente:codex", "agente-fijo"], cfg)
        self.assertIsNone(cuotas.autor_a_reserva(proc, None, 9, "codex", e, C=C))
        self.assertEqual((cambios, actualizados, gh.comentarios), ([], [], []))
