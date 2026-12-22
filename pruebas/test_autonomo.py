"""Pruebas unitarias de iateam/autonomo.py: «Gestión automática», Planning → To Do (#240)."""

import contextlib
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import Mock, patch

RAIZ = Path(__file__).resolve().parents[1]
for ruta in (RAIZ, RAIZ / "repo-plantilla" / ".equipo-ia"):
    if str(ruta) not in sys.path:
        sys.path.insert(0, str(ruta))

import tablero_lib as T  # noqa: E402
import diagnosticos as D  # noqa: E402
from iateam import autonomo as A  # noqa: E402

R = "oscar/x"
AGENTES = {"local": {"etiqueta": "agent:local"}, "claude": {"etiqueta": "agent:claude"},
           "codex": {"etiqueta": "agent:codex", "activo": False}}
ACTIVO = {"activo": True, "max_a_la_vez": 1}


class EntornoEnsayo(unittest.TestCase):
    def test_montaje_no_hereda_proyecto_del_coordinador(self):
        import coordinador as C

        with patch.dict(os.environ, EQUIPO_IA_PROYECTO="equipo-ia"):
            env = C.ensayo_local.entorno_limpio()
            self.assertNotIn("EQUIPO_IA_PROYECTO", env)
            self.assertEqual(env["GIT_TERMINAL_PROMPT"], "0")
            self.assertEqual(os.environ["EQUIPO_IA_PROYECTO"], "equipo-ia")


class OpcionPausa(unittest.TestCase):
    def test_solo_aplica_la_recomendada_si_puede_completarla(self):
        diag = {"intento": {"firma": "abc"},
                "opciones": [{"accion": {"tipo": "reanudar"}}, {"accion": {"tipo": "agente"}, "recomendada": True}]}
        self.assertIsNone(A.opcion_pausa(diag))
        diag["opciones"][1]["accion"]["tipo"] = "reanudar"
        self.assertEqual(A.opcion_pausa(diag), 2)
        diag["opciones"][1]["accion"]["tipo"] = "aceptar"  # #293: aceptar el código nunca lo hace el nivel 1
        self.assertIsNone(A.opcion_pausa(diag))
        self.assertTrue(A.pide_nivel_2(diag))


SIN_AGENTE = "La issue no tiene exactamente una etiqueta de agente válida"


def diag_reanudar(causa="Error inesperado: boom", firma="F"):
    return {"causa": causa, "intento": {"firma": firma},
            "opciones": [{"accion": {"tipo": "reanudar"}, "recomendada": True}]}


class FrenoReanudar(unittest.TestCase):
    """#331 (caso #320): A2 no reanuda lo que arregla Óscar y para a la tercera vez con la misma firma."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.estado, self.avisos = Path(self.dir.name), []

    def reanudar(self, diag, numero=7):
        return A.reanudar_sola(diag, self.estado, numero, self.avisos.append, "@oscar")

    def test_sin_etiqueta_de_agente_no_aplica_la_recomendada(self):
        diag = D.diagnosticar(SIN_AGENTE, 7, "", cfg={})
        self.assertEqual(next(o for o in diag["opciones"] if o.get("recomendada"))["accion"]["tipo"], "reanudar")
        diag["intento"] = {"firma": "F"}
        self.assertIsNone(A.opcion_pausa(diag))
        self.assertEqual([self.reanudar(diag) for _ in range(3)], [None] * 3)
        self.assertEqual(len(self.avisos), 1)
        self.assertIn(A.NECESITA_OSCAR, self.avisos[0])
        self.assertIn("@oscar", self.avisos[0])

    def test_la_tercera_vez_con_la_misma_firma_no_actua(self):
        self.assertEqual([self.reanudar(diag_reanudar()) for _ in range(4)], [1, 1, None, None])
        self.assertEqual(len(self.avisos), 1)
        self.assertIn("2 veces", self.avisos[0])
        self.assertIsNone(A.opcion_pausa(diag_reanudar(), veces=A.MAX_REANUDAR))
        self.assertEqual(self.reanudar(diag_reanudar(firma="G")), 1)  # otra firma u otra tarea cuentan aparte
        self.assertEqual(self.reanudar(diag_reanudar(), numero=8), 1)

    def test_cuarta_vuelta_con_errores_distintos(self):
        with patch.object(A.time, "time", return_value=1000) as reloj:
            for i in range(5):
                reloj.return_value += 95
                diag = dict(diag_reanudar(firma=str(i)), causa=f"error {i}")
                self.assertEqual(self.reanudar(diag), 1 if i < 3 else None)
            self.assertEqual(len(self.avisos), 1)
            self.assertIn("30 minutos", self.avisos[0])
            self.assertEqual(self.reanudar(diag, numero=8), 1)
            reloj.return_value = 1095 + 1800
            self.assertEqual(self.reanudar(diag), 1)

    def test_el_freno_caduca_y_sin_guardar_no_reanuda(self):
        [self.reanudar(diag_reanudar()) for _ in range(3)]
        with patch.object(A.time, "time", return_value=A.time.time() + A.FRENO_S + 1):
            self.assertEqual(self.reanudar(diag_reanudar()), 1)
        self.estado = self.estado / "no-existe" / A.REANUDADAS
        self.estado.parent.mkdir()
        self.estado.write_text("")  # `estado` es un archivo: no se puede guardar el contador
        with patch.object(A, "log"):
            self.assertIsNone(self.reanudar(diag_reanudar()))

    def test_lo_que_no_es_reanudar_no_cuenta_ni_avisa(self):
        diag = diag_reanudar()
        diag["opciones"][0]["accion"]["tipo"] = "agente"
        self.assertIsNone(self.reanudar(diag))
        self.assertEqual(self.avisos, [])
        self.assertFalse((self.estado / A.REANUDADAS).exists())


class ConCoordinador(unittest.TestCase):
    def setUp(self):
        import coordinador

        self.C = coordinador
        self.recursos = contextlib.ExitStack()
        self.addCleanup(self.recursos.close)


class DesbloqueoAutomatico(ConCoordinador):
    def setUp(self):
        super().setUp()
        recursos = self.recursos
        self.ruta = Path(recursos.enter_context(tempfile.TemporaryDirectory()))
        recursos.enter_context(patch.multiple(self.C, ESTADO=self.ruta, PD=self.ruta,
                                              DB_PATH=self.ruta / "registro.db", STOP_PATH=self.ruta / "DETENER"))
        recursos.enter_context(patch.object(self.C, "traductor_avisos", return_value=None))
        recursos.enter_context(patch.object(self.C.D, "notificar"))
        self.ejecucion = 1
        self.con = recursos.enter_context(contextlib.closing(self.C.db()))
        self.proc = object.__new__(self.C.Procesador)
        self.proc.repo, self.proc.cfg = R, {"agentes": AGENTES}
        self.proc.gh = Mock()
        self.proc.gh.comentarios.return_value = []
        self.proc.cola = Mock(nombre="tablero")
        self.proc.cola.nombre = "tablero"
        self.proc._log_archivo = Mock(return_value=self.ruta / "bloqueo.log")

    def test_parar_sin_vigilante_borra_detener(self):
        cfg = {"repo": R, "intervalo_consulta_s": 1, "actualizacion": {"modo": "manual"}}
        self.recursos.enter_context(patch.dict(os.environ, EQUIPO_IA_VIGILANTE="0"))
        self.recursos.enter_context(patch.multiple(self.C, VIGILANDO=False, cargar_config=Mock(return_value=cfg),
                                         cerrojo_coordinador=contextlib.nullcontext, log=Mock(),
                                         recargar_escalado=Mock(), revisar_actualizacion=Mock(return_value=None)))

        def parar(*args):
            self.C.STOP_PATH.touch()
            return {}

        with patch.object(self.C, "procesar_cola", side_effect=parar) as procesar:
            self.C.cmd_vigilar(None)
        procesar.assert_called_once()
        self.assertFalse(self.C.STOP_PATH.exists())

    def test_cola_diaria_conserva_ambos_repos(self):
        cola = self.proc.cola
        cola.items = [{"repo": repo, "numero": 7, "abierta": True, "estado": T.TODO}
                      for repo in (R, "oscar/y", "otro/z")]
        A.guardar_cola_diaria(self.con, cola, [R, "oscar/y"], T)
        fila = self.con.execute("SELECT tarjetas FROM cola_diaria WHERE id=1").fetchone()
        self.assertCountEqual(json.loads(fila[0]), [[R, 7], ["oscar/y", 7]])

    def test_integrada_usa_fecha_local_de_merge_o_hoy(self):
        fecha = "2020-05-04T23:30:00Z"
        local = datetime.fromisoformat(fecha).astimezone().date()
        for numero, (valor, dia) in enumerate(((fecha, local), (None, date.today()), ("error", date.today())), 1):
            with self.subTest(merged_at=valor):
                A.anotar_integrada(self.con, R, numero, valor)
                fila = self.con.execute("SELECT fecha FROM actividad_diaria WHERE tipo='Integrado' "
                                        "AND repo=? AND issue=?", (R, numero)).fetchone()
                self.assertEqual(fila[0], dia.isoformat())

    def pausar(self, activo=True, evidencia="AssertionError: 90 != 100", causa="CI en rojo: pruebas=FAILURE (PR #3)"):
        (self.ruta / "config.json").write_text(json.dumps({"autonomo": {"activo": activo}}))
        self.assertTrue(self.C.reservar(self.con, R, 1, "local", "Prueba de CI", False))
        self.C.actualizar(self.con, R, 1, paso="ci")
        (self.ruta / self.C.D.PROGRESO).write_text(json.dumps({
            "pid": os.getpid(), "tareas": {"1": {"pid": os.getpid(), "inicio_tarea_ts": self.ejecucion}},
        }), encoding="utf-8")
        self.ejecucion += 1
        self.bloqueo = self.C.Bloqueo(causa, "Reintenta", evidencia)
        self.proc._bloquear(self.con, 1, self.bloqueo)
        return self.C.obtener(self.con, R, 1)

    def test_reintenta_la_recomendada_y_marca_el_segundo_fallo_igual(self):
        fila = self.pausar()
        self.assertEqual((fila["estado"], fila["paso"]), ("pendiente", self.C.PASOS[self.C.PASOS.index("agente") - 1]))
        self.proc.cola.desbloquear.assert_called_once_with(1)
        self.assertIn("Aplicada la opción 1 (A). Reintentar con el agente", self.proc.gh.comentar.call_args.args[1])

        with patch.object(self.C.DS, "nivel_2") as nivel_2:  # #242: el nivel 2 tiene sus propias pruebas
            self.assertEqual(self.pausar()["estado"], "bloqueada")
        nivel_2.assert_called_once()
        self.proc.cola.desbloquear.assert_called_once_with(1)
        aviso = next(c.args[1] for c in self.proc.gh.comentar.call_args_list if A.AVISO_NIVEL_2 in c.args[1])
        self.assertIn("2.º intento · mismo fallo", aviso)
        movil = json.loads((self.ruta / self.C.D.MOVIL).read_text())
        self.assertEqual(movil["opciones"]["issue-1"]["desbloqueo_nivel"], 2)

    def test_un_desatasco_registra_la_prevencion_desde_el_bloqueo(self):
        evidencia = "a.py: 801 líneas, supera el tope de 800"
        self.pausar(evidencia=evidencia)
        self.proc.gh.issue.return_value = {"labels": []}
        self.proc.gh.run.return_value = '{"id":"N10"}'
        self.proc.gh.crear_issue.return_value = 10
        with patch.object(self.C.DS, "nivel_2", return_value="arreglado"), \
                patch.object(self.C, "anadir_leccion") as leccion:
            self.pausar(evidencia=evidencia)
        self.proc.gh.crear_issue.assert_called_once()
        self.assertEqual(leccion.call_args.args[::2], ("local", 1))

    def test_firma_distinta_puede_reintentarse(self):
        self.assertEqual(self.pausar()["estado"], "pendiente")
        self.assertEqual(self.pausar(evidencia="AssertionError: 7 != 9")["estado"], "pendiente")
        self.assertEqual(self.proc.cola.desbloquear.call_count, 2)

    def test_caso_320_sin_agente_no_se_reanuda_y_avisa_a_oscar(self):
        self.assertEqual(self.pausar(causa=SIN_AGENTE, evidencia="")["estado"], "bloqueada")
        self.proc.cola.desbloquear.assert_not_called()
        avisos = [c.args[1] for c in self.proc.gh.comentar.call_args_list if A.NECESITA_OSCAR in c.args[1]]
        self.assertEqual(len(avisos), 1)

    def test_bucle_sin_ejecucion_entre_medias_para_a_la_tercera(self):
        """Caso #320: el mismo bloqueo sin trabajar entre medias no suma intentos; el freno corta igual."""
        self.pausar(causa="Error inesperado: boom", evidencia="")
        [self.proc._bloquear(self.con, 1, self.bloqueo) for _ in range(3)]
        self.assertEqual(self.C.obtener(self.con, R, 1)["estado"], "bloqueada")
        self.assertEqual(self.proc.cola.desbloquear.call_count, A.MAX_REANUDAR)
        self.assertEqual(sum(A.NECESITA_OSCAR in c.args[1] for c in self.proc.gh.comentar.call_args_list), 1)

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

        self.proc.cola.desbloquear.side_effect = None
        self.proc._bloquear(self.con, 1, self.bloqueo)
        self.assertEqual(self.C.obtener(self.con, R, 1)["estado"], "pendiente")
        self.assertEqual(self.proc.cola.desbloquear.call_count, 2)

    def test_senal_de_parada_conserva_la_pausa(self):
        self.C.STOP_PATH.touch()
        self.assertEqual(self.pausar()["estado"], "bloqueada")
        self.proc.cola.desbloquear.assert_not_called()

    def test_rondas_agotadas_con_aceptar_recomendada_no_se_aplica_y_pasa_al_nivel_2(self):
        """#293 (caso #282): el freno de crecimiento recomienda «Aceptar el código tal cual»."""
        causa = "Revisión entre agentes: la corrección hace crecer el diff de 300 a 600 líneas (+100 %); sin más rondas."
        diag = self.C.D.diagnosticar(causa, 1, "", cfg={})
        self.assertEqual(next(o for o in diag["opciones"] if o.get("recomendada"))["accion"]["tipo"], "aceptar")
        with patch.object(self.C.DS, "nivel_2", return_value="nivel_3") as nivel_2, \
                patch.object(self.C.Procesador, "_orden_movil") as orden:
            fila = self.pausar(causa=causa, evidencia="hallazgo bloqueante")
        orden.assert_not_called()
        nivel_2.assert_called_once()
        self.assertEqual(fila["estado"], "bloqueada")
        self.proc.cola.desbloquear.assert_not_called()
        movil = json.loads((self.ruta / self.C.D.MOVIL).read_text())
        self.assertEqual(movil["opciones"]["issue-1"]["desbloqueo_nivel"], 2)
        self.assertTrue(any(A.AVISO_ACEPTAR in c.args[1] for c in self.proc.gh.comentar.call_args_list))



class Prevencion(ConCoordinador):
    def setUp(self):
        super().setUp()
        self.ruta = Path(self.recursos.enter_context(tempfile.TemporaryDirectory()))
        self.recursos.enter_context(patch.multiple(self.C, LAB=self.ruta, ESTADO=self.ruta / "estado"))
        self.C.ESTADO.mkdir()
        self.p = Mock(repo=R, cfg={"agentes": AGENTES})
        self.p.cola.nombre = "tablero"
        self.p.gh.issue.return_value = {"labels": [{"name": "agent:claude"}]}
        self.p.gh.crear_issue.return_value = 10
        self.p.gh.run.return_value = '{"id":"N10"}'
        self.p.cola.t.anadir.return_value = "I10"

    def registrar(self, firma="abc", numero=1, resultado="arreglado", evidencia=""):
        A.prevenir_atasco(self.p, self.C, {"issue": numero, "agente": "local"}, firma,
                          "CI en rojo: pruebas=FAILURE", evidencia, resultado)

    def test_crea_en_backlog_y_la_misma_firma_solo_comenta(self):
        self.registrar()
        titulo, etiqueta, cuerpo = self.p.gh.crear_issue.call_args.args
        self.assertIn("Prevención de #1", titulo)
        self.assertEqual(etiqueta, "origen:auto")
        self.assertIn("CI en rojo", cuerpo)
        self.p.cola.t.mover.assert_called_once_with("I10", T.BACKLOG)
        self.registrar(numero=2, resultado="nivel_3")
        self.p.gh.crear_issue.assert_called_once()
        self.p.cola.t.mover.assert_called_once()
        self.assertEqual(self.p.gh.comentar.call_args.args[0], 10)
        self.assertIn("#2", self.p.gh.comentar.call_args.args[1])
        self.assertFalse((self.C.ESTADO / "lecciones").exists())

    def test_tope_diario_y_repeticiones(self):
        for i in range(A.MAX_PREVENCIONES_DIA + 1):
            self.registrar(firma=str(i), resultado="nivel_3")
        self.assertEqual(self.p.gh.crear_issue.call_count, A.MAX_PREVENCIONES_DIA)
        self.registrar(firma="0")
        self.p.gh.comentar.assert_called_once()
        ruta = self.C.ESTADO / "prevenciones.json"
        fichas = json.loads(ruta.read_text())
        for ficha in fichas.values():
            ficha["fecha"] = "2000-01-01"
        ruta.write_text(json.dumps(fichas))
        self.registrar(firma="nueva")
        self.assertEqual(self.p.gh.crear_issue.call_count, A.MAX_PREVENCIONES_DIA + 1)

    def test_tope_por_repo_en_estado_compartido(self):
        with patch.object(self.C, "PD", self.C.LAB):
            for i in range(A.MAX_PREVENCIONES_DIA):
                self.registrar(firma=str(i))
            self.p.repo = "oscar/y"
            self.registrar()
            self.assertEqual(self.p.gh.crear_issue.call_count, A.MAX_PREVENCIONES_DIA + 1)

    def test_origen_auto_queda_fuera_de_la_cola(self):
        it = {"etiquetas": ["origen:auto"]}
        self.assertEqual(A.motivo(it, {}, T, AGENTES, [], []), "prevención automática pendiente de concretar")

    def test_recupera_por_marca_la_issue_de_una_ficha_incompleta(self):
        ruta = self.C.ESTADO / "prevenciones.json"
        clave = f"{R}:abc"
        ruta.write_text(json.dumps({clave: {"fecha": date.today().isoformat()}}))
        issues = [{"number": 8, "body": "<!-- prevencion:otra -->"},
                  {"number": 9, "body": "<!-- prevencion:abc -->\nObjetivo"}]
        self.p.gh.run.side_effect = [json.dumps(issues), '{"id":"N9"}']
        self.registrar()
        self.p.gh.crear_issue.assert_not_called()
        self.assertEqual(json.loads(ruta.read_text())[clave]["issue"], 9)
        self.p.cola.t.anadir.assert_called_once_with("N9")

    def test_origen_auto_no_genera_prevencion_ni_leccion(self):
        self.p.gh.issue.return_value = {"labels": [{"name": "origen:auto"}]}
        self.registrar(evidencia="a.py: 801 líneas, supera el tope de 800")
        self.p.gh.crear_issue.assert_not_called()
        self.p.gh.comentar.assert_not_called()
        self.assertFalse((self.C.ESTADO / "lecciones").exists())

    def test_la_leccion_va_al_agente_de_la_tarea(self):
        for n in (1, 2):
            self.registrar(numero=n, evidencia="a.py: 801 líneas, supera el tope de 800")
        leccion = self.C.ESTADO / "lecciones" / "local.md"
        self.assertIn("topes de tamaño", leccion.read_text())
        self.assertEqual(leccion.read_text().count("aprendida en #"), 1)
        self.assertFalse(leccion.with_name("claude.md").exists())

    def reintentar(self, tiempos):
        (self.ruta / "config.json").write_text('{"autonomo":{"activo":true}}')
        self.recursos.enter_context(patch.multiple(self.C, PD=self.ruta, STOP_PATH=self.ruta / "DETENER"))
        espera = {"firma": "abc", "causa": "CI en rojo", "evidencia": "supera el tope de 800"}
        self.C.DS.anotar(self.C.ESTADO, 1, espera=espera)

        def reintentar(*args):
            self.C.DS.anotar(self.C.ESTADO, 1, espera=None, firmas=["abc"])
            return [1]

        fila = {"issue": 1, "agente": "local", "tiempos": json.dumps(tiempos)}
        with patch.object(self.C.DS, "reintentar_esperas", side_effect=reintentar), \
                patch.object(self.C, "obtener", return_value=fila):
            A.reintentar_desatascos(self.p, self.C, None)
        self.p.gh.crear_issue.assert_called_once()

    def test_demostrado_tras_esperar_cuota_no_genera_leccion(self):
        self.reintentar({"revision": {"aceptar": "autonomo"}})
        self.assertIn("demostrado", self.p.gh.crear_issue.call_args.args[2])
        self.assertFalse((self.C.ESTADO / "lecciones").exists())

    def test_prepara_la_prevencion_al_reintentar_tras_esperar_cuota(self):
        self.reintentar({})
        self.assertTrue((self.C.ESTADO / "lecciones/local.md").is_file())

    def test_reintenta_colocar_la_tarjeta_sin_duplicarla(self):
        self.p.cola.t.mover.side_effect = [RuntimeError("Tablero no disponible"), None]
        self.registrar()
        self.registrar()
        self.p.gh.crear_issue.assert_called_once()
        self.assertEqual(self.p.cola.t.mover.call_count, 2)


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
        # La 6 comparte prioridad y fecha con la 2 y va antes en la lista: solo el número las desempata.
        items = [card(5, prioridad="P3 baja"), card(4), card(3, prioridad="P0 urgente"), card(6, creada="2026-01-02"),
                 card(2)]
        self.assertEqual(numeros(items, auto={"activo": True, "max_a_la_vez": 5}), [3, 2, 6, 4, 5])

    def test_solo_planning_abiertas_del_repo(self):
        items = [card(1, repo="otro/y"), card(2, abierta=False), card(3, estado=T.BACKLOG), card(4)]
        self.assertEqual(numeros(items, auto={"activo": True, "max_a_la_vez": 5}), [4])


class Limites(unittest.TestCase):
    def test_apagado_no_mueve_nada(self):
        self.assertEqual(elegir([card(1), card(2)], auto={"activo": False, "max_a_la_vez": 5}), ([], {}))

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

    def test_sin_una_sola_etiqueta_de_agente_no_se_mueve(self):
        """#331 (caso #320): el cuerpo dice el agente, pero sin etiqueta el coordinador la bloquearía."""
        items = [card(1, etiquetas=["normativa"]), card(2, etiquetas=["agent:local", "agent:claude"]), card(3)]
        elegidas, esperas = elegir(items, auto={"activo": True, "max_a_la_vez": 5})
        self.assertEqual([it["numero"] for it in elegidas], [3])
        self.assertIn("etiqueta de agente", esperas[1])
        self.assertIn("etiqueta de agente", esperas[2])

    def test_mantenimiento_sin_completar_no_se_mueve(self):
        sin_completar = card(1, etiquetas=["mantenimiento", "agent:local"])
        sin_completar["cuerpo"] += "\n\n### Objetivo\n\n_A completar por el TL._\n"
        sin_archivos = card(2, etiquetas=["mantenimiento", "agent:local"])
        sin_archivos["cuerpo"] = sin_archivos["cuerpo"].replace("a2.py", "_No response_")
        completa = card(3, etiquetas=["mantenimiento", "agent:local"])
        elegidas, esperas = elegir([sin_completar, sin_archivos, completa], auto={"activo": True, "max_a_la_vez": 5})
        self.assertEqual([it["numero"] for it in elegidas], [3])
        self.assertIn("mantenimiento sin completar", esperas[1])
        self.assertIn("mantenimiento sin completar", esperas[2])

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


class ConfigTemporal(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        base = Path(self.dir.name)
        self.cfg_path, self.parar = base / "config.json", base / "DETENER"
        self.cfg = {"repo": R, "agentes": AGENTES, "autores_autorizados": ["oscar"]}

    def guardar(self, auto):
        self.cfg_path.write_text(json.dumps({"autonomo": auto}), encoding="utf-8")


class Paso(ConfigTemporal):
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

    def cola_con_disco_lleno(self, *items):
        from coordinador import ColaTablero
        self.guardar({"activo": True, "max_a_la_vez": 2})
        cola = ColaTablero.__new__(ColaTablero)
        cola.cfg, cola.gh, cola.t = self.cfg, Mock(), Mock()
        cola.t.items.return_value = list(items)
        self.enterContext(patch.object(A, "log"))
        return cola, self.enterContext(patch.object(A.ML, "disco_libre_gb", return_value=4.0))

    def test_disco_lleno_frena_y_recupera_una_sola_vez_la_tarjeta_en_todo(self):  # #495
        tarjeta = card(6, T.TODO)
        cola, libre = self.cola_con_disco_lleno(tarjeta)
        cola.t.item_de_issue.return_value = tarjeta
        cola.t.mover.side_effect = lambda item_id, estado: tarjeta.update(estado=estado)
        self.assertEqual([it["number"] for it in cola.candidatos()], [6])
        A.frenar_lanzamientos(Mock(cola=cola), self.cfg_path.parent)
        self.assertEqual(cola.candidatos(), [])
        libre.return_value = 50.0
        recuperadas = [it["number"] for it in cola.candidatos()]
        self.assertEqual(recuperadas, [6])
        self.assertTrue(cola.a_doing(recuperadas[0]))
        self.assertEqual(cola.candidatos(), [])
        cola.t.mover.assert_called_once_with("I6", T.DOING)

    def test_disco_lleno_misma_cola_sin_acumular_filtros(self):  # #491
        cola, libre = self.cola_con_disco_lleno(card(6, T.DOING), card(7))
        p, C = Mock(cola=cola), Mock(PD=self.cfg_path.parent, STOP_PATH=self.parar)
        original, C.DS.reintentar_esperas.return_value = cola.candidatos, []
        for _ in range(2):
            A.reintentar_desatascos(p, C, None)
            self.assertEqual((cola.candidatos(), cola.candidatos.leer), ([], original))
            self.assertEqual(self.paso(cola), ([], {"disco_lleno": True}))
        C.DS.reintentar_esperas.assert_not_called()
        cola.t.mover.assert_not_called()
        libre.return_value = 50.0
        self.assertEqual(self.paso(cola)[0], [7])
        self.assertEqual([it["number"] for it in cola.candidatos()], [7])
        cola.items[1]["estado"] = T.DOING
        A.reintentar_desatascos(p, C, None)
        self.assertEqual((cola.candidatos, cola.candidatos(), self.paso(cola)[0]), (original, [], []))
        cola.t.mover.assert_called_once_with("I7", T.TODO)


class ColaIntegrar(ColaFalsa):
    """Cola con lo que usa la integración: `gh pr merge` y comentarios en la issue."""

    def __init__(self, items, fallan=()):
        super().__init__(items)
        self.merges, self.comentarios, self.fallan = [], [], set(fallan)

    def run(self, *args):
        if args[2] in self.fallan:
            raise RuntimeError("Pull request is not mergeable")
        self.merges.append(args)

    def comentar(self, numero, cuerpo):
        self.comentarios.append((numero, cuerpo))


def pr(n, ci="verde", archivos=None, **extra):
    return {"pr": 100 + n, "ci": ci, "borrador": False, "conflicto": False, "archivos": archivos or [f"a{n}.py"],
            **extra}


class Integrar(ConfigTemporal):
    def setUp(self):
        super().setUp()
        self.cuenta = self.cfg_path.with_name("integraciones.json")
        self.cfg = {"repo": R, "gh_bin": ["gh"], "autores_autorizados": ["oscar"], "ci": {"checks": ["pruebas"]}}
        self.pedidas = 0
        self.guardar({"activo": True, "max_a_la_vez": 1})

    def pedir(self):
        self.pedidas += 1

    def integrar(self, cola, prs, hoy="2026-12-14", aceptadas=()):
        resumen = {}
        orden = [{"repo": R, "numero": it["numero"], "pr": 100 + it["numero"], "conflicto": False}
                 for it in cola.items if it["estado"] == T.REVIEW]
        with patch.object(T, "prs_abiertas", return_value=prs):
            hechas = A.integrar(self.cfg, cola, self.cfg_path, self.parar, T, lambda _i: orden, self.cuenta,
                                resumen, self.pedir, hoy, "@oscar", pendientes=lambda n: n in aceptadas)
        return hechas, resumen

    def test_aceptada_con_hallazgos_pendientes_necesita_a_oscar(self):
        """#293 (caso #282): la PR aceptada tras agotar la revisión no se integra sola."""
        cola = ColaIntegrar([card(1, T.REVIEW), card(2, T.REVIEW)])
        for esperadas in ([2], []):
            hechas, resumen = self.integrar(cola, {1: pr(1), 2: pr(2)}, aceptadas={1})
            self.assertEqual((hechas, resumen.get("auto_pendientes")), (esperadas, [1]))
        self.assertEqual([m[2] for m in cola.merges], ["102"])
        self.assertEqual(len(cola.comentarios), 1)
        self.assertIn(A.NECESITA_OSCAR, cola.comentarios[0][1])
        self.assertIn("hallazgos bloqueantes pendientes", cola.comentarios[0][1])
        avisos = A.avisos_integracion(resumen, D.huella)
        self.assertEqual([a["id"] for a in avisos], ["auto_pendientes"])
        self.assertIn(A.NECESITA_OSCAR, avisos[0]["texto"])

    def test_aceptada_con_pendientes_segun_el_registro(self):
        self.assertTrue(A.aceptada_con_pendientes({"revision": {"aceptada": True, "aceptada_por": "Óscar"}}))
        self.assertFalse(A.aceptada_con_pendientes({"revision": {"completa_sha": "abc"}}))
        self.assertFalse(A.aceptada_con_pendientes({}))

    def test_integra_pasa_a_done_y_pide_actualizacion(self):
        cola = ColaIntegrar([card(1, T.REVIEW), card(2, T.REVIEW)])
        hechas, resumen = self.integrar(cola, {1: pr(1), 2: pr(2)})
        self.assertEqual(hechas, [1, 2])
        self.assertEqual([m[:5] for m in cola.merges], [("pr", "merge", "101", "--repo", R), ("pr", "merge", "102",
                                                                                              "--repo", R)])
        self.assertEqual(cola.movidas, [("I1", T.DONE), ("I2", T.DONE)])
        self.assertEqual((self.pedidas, resumen), (1, {"auto_integradas": [1, 2]}))

    def test_workflows_se_quedan_en_review_con_un_solo_aviso(self):
        cola = ColaIntegrar([card(1, T.REVIEW)])
        prs = {1: pr(1, archivos=["docs/x.md", ".github/workflows/ci.yml"])}
        for _ in range(2):
            hechas, resumen = self.integrar(cola, prs)
            self.assertEqual((hechas, resumen), ([], {"auto_a_mano": [1]}))
        self.assertEqual((cola.merges, cola.movidas, self.pedidas), ([], [], 0))
        self.assertEqual(len(cola.comentarios), 1)
        self.assertIn(".github/workflows/ci.yml", cola.comentarios[0][1])
        self.assertIn("@oscar", cola.comentarios[0][1])
        avisos = A.avisos_integracion(resumen, D.huella)
        self.assertEqual([a["id"] for a in avisos], ["auto_a_mano"])

    def test_workflow_avisa_aunque_falle_otro_filtro(self):
        cola = ColaIntegrar([card(1, T.REVIEW)])
        hechas, resumen = self.integrar(cola, {1: pr(1, ci="rojo", archivos=[".github/workflows/ci.yml"])})
        self.assertEqual((hechas, resumen, len(cola.comentarios)), ([], {"auto_a_mano": [1]}, 1))

    def test_no_integra_si_su_dependencia_sigue_pendiente(self):
        cola = ColaIntegrar([card(1, T.REVIEW), card(2, T.REVIEW, deps=(1,)), card(3, T.REVIEW, deps=(9,))])
        prs = {1: pr(1, archivos=[".github/workflows/ci.yml"]), 2: pr(2), 3: pr(3)}
        self.assertEqual(self.integrar(cola, prs)[0], [])
        cola = ColaIntegrar([card(1, T.REVIEW), card(2, T.REVIEW, deps=(1,)), card(3, T.REVIEW, deps=(9,))])
        cola.cerradas = {9}
        self.assertEqual(self.integrar(cola, {1: pr(1), 2: pr(2), 3: pr(3)})[0], [1, 2, 3])  # en la misma pasada

    def test_tope_diario(self):
        self.guardar({"activo": True, "max_integraciones_dia": 1})
        cola = ColaIntegrar([card(1, T.REVIEW), card(2, T.REVIEW)])
        hechas, resumen = self.integrar(cola, {1: pr(1), 2: pr(2)})
        self.assertEqual((hechas, resumen["auto_tope_integraciones"]), ([1], [2]))
        self.assertEqual(self.integrar(cola, {2: pr(2)})[0], [])
        self.assertEqual(self.integrar(cola, {2: pr(2)}, hoy="2026-12-15")[0], [2])  # otro día, otro cupo

    def test_aviso_del_tope_una_vez_por_pr_y_dia(self):
        self.guardar({"activo": True, "max_integraciones_dia": 1})
        cola = ColaIntegrar([card(n, T.REVIEW) for n in range(1, 5)])
        prs = {n: pr(n) for n in range(1, 5)}
        with patch.object(A, "log") as log:
            self.integrar(cola, prs)
            _, resumen = self.integrar(cola, prs)
            self.assertEqual(resumen["auto_tope_integraciones"], [2, 3, 4])
            _, resumen = self.integrar(cola, {3: prs[3], 4: prs[4]}, hoy="2026-12-15")
            self.assertEqual(resumen["auto_tope_integraciones"], [4])
        avisos = [c.args[0].split("; ")[1] for c in log.call_args_list if "tope de" in c.args[0]]
        self.assertEqual(avisos, [f"#{n} espera a mañana" for n in (2, 3, 4, 4)])

    def test_tope_ignora_pr_integrada_con_tarjeta_aun_en_review(self):
        self.guardar({"activo": True, "max_integraciones_dia": 1})
        cola = ColaIntegrar([card(1, T.REVIEW), card(2, T.REVIEW)])
        self.integrar(cola, {1: pr(1)})
        for abiertas in ({}, {2: pr(9)}):
            with self.subTest(abiertas=abiertas), patch.object(A, "log") as log:
                self.assertEqual(self.integrar(cola, abiertas), ([], {}))
                log.assert_not_called()

    def test_cero_o_apagada_no_integra(self):
        cola = ColaIntegrar([card(1, T.REVIEW)])
        self.guardar({"activo": True, "max_integraciones_dia": 0})
        self.assertEqual(self.integrar(cola, {1: pr(1)}), ([], {}))
        self.guardar({"activo": False})
        self.assertEqual(self.integrar(cola, {1: pr(1)}), ([], {}))
        self.assertEqual(cola.merges, [])

    def test_no_integra_lo_que_no_cumple(self):
        casos = {1: pr(1, ci="rojo"), 2: pr(2, borrador=True), 3: pr(3, conflicto=True), 4: pr(4, ci="sin_ci")}
        items = [card(n, T.REVIEW) for n in (1, 2, 3, 4)] + [card(5, T.REVIEW, bloqueo="x"),
                                                              card(6, T.REVIEW, autor="otro"), card(7, T.REVIEW)]
        cola = ColaIntegrar(items, fallan={"107"})
        self.assertEqual(self.integrar(cola, {**casos, 5: pr(5), 6: pr(6), 7: pr(7)})[0], [])
        self.cfg["ci"] = {}
        self.assertEqual(self.integrar(ColaIntegrar([card(4, T.REVIEW)]), {4: pr(4, ci="sin_ci")})[0], [4])

    def test_parar_ya_no_integra(self):
        self.parar.write_text("ya", encoding="utf-8")
        cola = ColaIntegrar([card(1, T.REVIEW)])
        self.assertEqual(self.integrar(cola, {1: pr(1)})[0], [])

    def test_max_integraciones_validado(self):
        for valor, esperado in ((None, 3), (5, 5), (0, 0), (51, 3), (True, 3), ("2", 3)):
            with self.subTest(valor=valor):
                self.guardar({"activo": True, "max_integraciones_dia": valor})
                self.assertEqual(A.max_integraciones(self.cfg_path), esperado)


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

    def test_conserva_max_integraciones_dia(self):
        E = EquipoFalso({"autonomo": {"activo": True, "max_a_la_vez": 3, "max_integraciones_dia": 0}})
        A.guardar_panel(E, "demo", {"parar": True})
        self.assertEqual(E.guardado["autonomo"]["max_integraciones_dia"], 0)


if __name__ == "__main__":
    unittest.main()
