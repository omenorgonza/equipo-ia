"""Pruebas del informe local de coordinación."""

import importlib.util
import io
import os
import sqlite3
import sys
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import coordinador as C

import equipo
from iateam import autonomo, historial

FECHA_PRUEBA = date(2025, 1, 15)  # fecha fija: congelar «hoy» evita fallos intermitentes al correr a medianoche


class _FechaFija(date):
    """date cuyo today() es siempre FECHA_PRUEBA, para que el resultado no dependa de la hora."""

    @classmethod
    def today(cls):
        return FECHA_PRUEBA


class Historial(unittest.TestCase):
    def setUp(self):
        carpeta = TemporaryDirectory(dir=".")
        self.addCleanup(carpeta.cleanup)
        self.raiz = Path(carpeta.name)
        self.estado = self.raiz / "demo" / "estado"
        self.estado.mkdir(parents=True)
        (self.estado.parent / "config.json").write_text("{}")

    def registro(self, n):
        con = sqlite3.connect(self.estado / "registro.db", isolation_level=None)
        self.addCleanup(con.close)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("CREATE TABLE tareas (estado, repo, issue, actualizada)")
        autonomo.preparar_resumen(con)
        for i in range(n):
            autonomo.anotar_integrada(con, "org/a", i)
        con.execute("INSERT INTO actividad_diaria VALUES ('2025-01-01','Desbloqueado','org/a',0)")
        con.execute("INSERT INTO actividad_diaria VALUES ('2025-01-02','Integrado','org/a',0)")
        return con

    def revisiones(self):
        con = self.registro(0)
        hoy = date.today()
        antes = hoy - timedelta(days=15)
        for n in range(1, 6):
            con.execute("INSERT INTO tareas VALUES ('revision', 'org/a', ?, ?)", (n, hoy.isoformat()))
        for n in (1, 2, 3):
            con.execute("INSERT INTO actividad_diaria VALUES (?, 'Desbloqueado', 'org/a', ?)", (hoy.isoformat(), n))
        autonomo.anotar_integrada(con, "org/a", 5)
        (self.estado / "vigilar.log").write_text(
            f"[{antes} 12:00:00] Ciclo: {{'revision': [4]}}\n"
            f"[{hoy} 12:00:00] Ciclo: {{'revision': [1, 2, 3], 'reanudadas_solas': [1], "
            "'ordenes_aplicadas': [2]}\n"
            f"[{hoy} 13:00:00] Ciclo: {{'revision': [1], 'ya_en_revision': [5]}}\n", encoding="utf-8")
        return con

    def test_revisiones_por_periodo(self):
        self.revisiones()
        for dias, cifra in ((7, "1 de 3"), (30, "2 de 4")):
            informe = historial.informe(self.estado, dias)
            self.assertIn(f"Sin intervención humana: {cifra} en revisión (origen desconocido: 1)", informe)
            self.assertIn("datos insuficientes", informe)

    def test_ciclos_del_coordinador_cruzan_medianoche(self):
        self.revisiones()
        ruta = self.estado / "vigilar.log"
        ruta.write_text(
            "[23:59:00] Ciclo: {'revision': [4]}\n"
            "[00:01:00] Ciclo: {'revision': [1, 2, 3], 'reanudadas_solas': [1], "
            "'ordenes_aplicadas': [2]}\n"
            "[00:02:00] Ciclo: {'revision': [1, 4], 'ya_en_revision': [5]}\n", encoding="utf-8")
        self.assertIn("1 de 3 en revisión (origen desconocido: 1)", historial.informe(self.estado, 1))
        self.assertIn("2 de 4 en revisión", historial.informe(self.estado, 7))
        antes = (datetime.now() - timedelta(days=15)).timestamp()
        os.utime(ruta, (antes, antes))
        self.assertIn("Sin intervención humana: sin datos", historial.informe(self.estado, 7))
        self.assertIn("de 4 en revisión", historial.informe(self.estado, 30))

    def test_reanudar_cli_registra_hora_y_origen(self):
        cfg = {"repo": "org/a", "fuente_cola": "tablero"}
        fila = {"estado": "bloqueada", "paso": "commit"}
        with patch.multiple(C, ESTADO=self.estado, cargar_config=lambda: cfg, db=lambda: None,
                            obtener=lambda *args: fila, actualizar=lambda *args, **kwargs: None,
                            ahora=lambda: "2025-01-15T12:00:00"), patch.object(C, "GH"), \
                patch.object(C, "ColaTablero"), patch.object(C, "log") as log:
            C.cmd_reanudar(SimpleNamespace(issue=1, desde=None))
        log.assert_any_call("#1: bloqueo retirado y tarjeta en To Do.")
        self.assertIn("#1 marcada como pendiente", log.call_args.args[0])
        self.assertEqual((self.estado / "vigilar.log").read_text(encoding="utf-8").strip(),
                         "[2025-01-15T12:00:00] #1 marcada como pendiente (paso completado: commit). Origen: manual")

    def test_registro_aviso_y_ciclo_cuentan_un_solo_desbloqueo(self):
        (self.estado / "vigilar.log").write_text(
            "[12:00:00] #1 reanudada automáticamente (paso completado: commit). Origen: automático\n"
            "[12:00:01] #1: la cuota ya se ha renovado; reanudo la tarea\n"
            "[12:00:02] Ciclo: {'reanudadas_solas': [1], 'revision': [1]}\n", encoding="utf-8")
        marcas = historial._ciclos(self.estado / "vigilar.log")[1]
        self.assertEqual(sum(marcas["automaticas"].values()), 1)

    def test_cli_sin_hora_entre_marcas_no_cuenta(self):
        self.revisiones()
        (self.estado / "vigilar.log").write_text(
            "[12:00:00] #1: BLOQUEADA — cuota\n"
            "#1: bloqueo retirado y tarjeta en To Do.\n"
            "#1 marcada como pendiente (paso completado: commit).\n"
            "[12:01:00] Ciclo: {'revision': [1]}\n", encoding="utf-8")
        self.assertIn("0 de 1 en revisión (origen desconocido: 1)", historial.informe(self.estado, 7))

    def test_origen_hasta_la_primera_revision(self):
        self.revisiones()
        auto = "#1: la cuota ya se ha renovado; reanudo la tarea"
        bloqueo = "#1: BLOQUEADA — cuota"
        manual = "#1 marcada como pendiente (paso completado: commit)."
        resumen = "Ciclo: {'reanudadas_solas': [1]}"
        revision = "Ciclo: {'revision': [1]}"
        registro = "#1 reanudada automáticamente (paso completado: commit). Origen: automático"
        casos = [
            ([bloqueo, manual], 0, 0),
            ([bloqueo, registro], 1, 0),
            ([bloqueo, "#1: desatascador: arreglo; tarea reanudada"], 1, 0),
            ([bloqueo], 0, 1),
            ([manual, auto], 0, 0),
            ([auto, manual], 0, 0),
            ([bloqueo, auto, resumen, bloqueo, auto], 1, 0),
            ([bloqueo, auto, bloqueo, resumen], 0, 1),
            ([bloqueo, bloqueo, auto], 0, 1),
            (["Ciclo: {'reanudadas_solas': [2]}"], 0, 1),
            ([revision, auto, manual], 0, 1),
            ([auto, revision, manual], 1, 0),
        ]
        for acciones, libres, inciertas in casos:
            with self.subTest(acciones=acciones):
                lineas = [f"[{date.today()} 12:00:{i:02}] {accion}"
                          for i, accion in enumerate(acciones + [revision])]
                (self.estado / "vigilar.log").write_text("\n".join(lineas), encoding="utf-8")
                esperado = f"{libres} de 1 en revisión (origen desconocido: {inciertas})"
                self.assertIn(esperado, historial.informe(self.estado, 7))

    def test_desbloqueo_sin_fecha_no_se_atribuye_al_automatico(self):
        con = self.revisiones()
        con.execute("INSERT INTO actividad_diaria VALUES (NULL, 'Desbloqueado', 'org/a', 1)")
        self.assertIn("0 de 3 en revisión (origen desconocido: 2)", historial.informe(self.estado, 7))

    def test_fuentes_independientes(self):
        self.assertEqual(historial.informe(self.estado).count("sin datos"), 4)
        self.assertFalse(list(self.estado.iterdir()))
        self.registro(5)
        ruta = self.estado / "vigilar.log"
        for linea in ("", "Ciclo: {'revision': [1]}", "[25:00:00] Ciclo: {'revision': [1]}"):
            ruta.write_text(linea, encoding="utf-8")
            self.assertIn("Sin intervención humana: sin datos", historial.informe(self.estado, 7))
        ruta.write_text("[12:00:00] Ciclo: {'revision': [1]}", encoding="utf-8")
        self.assertIn("0 de 1 en revisión (origen desconocido: 1)", historial.informe(self.estado, 7))

    def test_log(self):
        (self.estado / "vigilar.log").write_text(
            "[12:00:00] #1: 'local' falló (sin cambios); intento 2/3 desde un worktree limpio\n"
            "#2: 'otro' falló (sin cambios); intento 3/3 desde un worktree limpio\n"
            "#2: error transitorio de red; reintento en 30 s\n"
            "#2: 'otro' falló 1 vez; escala al senior 'pro'\n"
            "#3: esperando la CI (test) en la PR #4\n"
            "#4: sin cuota; la reanudo sola a las 10:00\n", encoding="utf-8")
        informe = historial.informe(self.estado)
        self.assertIn("Reintentos por causa: red (1), sin cambios (2)", informe)
        self.assertIn("Esperas: CI (1), cuota (1)", informe)
        self.assertIn("Relevos: fallos (1)", informe)
        self.assertIn("sin datos", informe)

    def test_comando_solo_lectura(self):
        self.revisiones().close()

        def contenido():
            return {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.estado.iterdir()}

        antes = contenido()
        salida = io.StringIO()
        with patch.object(equipo, "PROYECTOS", self.raiz), redirect_stdout(salida), \
                patch.object(sys, "argv", ["equipo.py", "demo", "evaluar-equipo"]), \
                patch.object(equipo, "script") as script, patch.object(equipo.T, "Tablero") as tablero, \
                patch("subprocess.Popen") as proceso:
            equipo.main()
        script.assert_not_called()
        tablero.assert_not_called()
        proceso.assert_not_called()
        self.assertEqual(antes, contenido())
        self.assertIn("2 de 4", salida.getvalue())

    def test_demo_distingue_atascos_y_cancelaciones(self):
        ruta = Path(__file__).resolve().parents[1] / "pruebas-dobles" / "historial" / "demo.py"
        spec = importlib.util.spec_from_file_location("demo_historial", ruta)
        demo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(demo)
        demo.comprobar(demo.ejecutar())

    def test_ci_pendiente_y_sustituida(self):
        (self.estado / "vigilar.log").write_text(
            "#1: esperando la CI (test) en la PR #11\n#2: esperando la CI (test) en la PR #12\n#2: CI en verde\n"
            "#3: esperando la CI (test) en la PR #13\n#3: PR #13 con «ensayo:completo» (tarjeta suelta)\n"
            "#3: ejecución 31 de la CI cancelada\n"
            "#3: CI en verde\n#4: PR #14 con «ensayo:completo» (tarjeta suelta)\n"
            "#4: esperando la CI (test) en la PR #14\n#4: CI en verde\n"
            "#5: esperando la CI (test) en la PR #15\n"
            "#5: la rama de la PR tiene commits nuevos (5a5a5a5a5a); cuenta la CI de ese commit\n#5: CI en verde\n",
            encoding="utf-8")
        equipo_ = historial.conclusiones(self.estado)[0]
        # #4: etiqueta antes de la primera CI; #5: commit nuevo sin constancia de que se cancelara la anterior
        self.assertIn("CI en verde (2 en total: #2, #4), CI cancelada y sustituida en verde (1 en total: #3), "
                      "CI relanzada en verde sin constancia de cancelación (1 en total: #5), CI pendiente (1 en total: #1)",
                      equipo_)

    def test_rojo_superado_no_cuenta_como_fallo(self):
        log = "".join(f"#{n}: invocando agente 'local'\n" for n in range(1, 6))
        log += "#1: 'local' falló (sin cambios); intento 2/3\n#2: 'local' falló (sin cambios); intento 2/3\n"
        log += ("#3: BLOQUEADA — CI en rojo en la PR #13\n#3: esperando la CI (test) en la PR #13\n#3: CI en verde\n"
                "#4: BLOQUEADA — CI en rojo en la PR #14\n")
        (self.estado / "vigilar.log").write_text(log, encoding="utf-8")
        equipo_, local = historial.conclusiones(self.estado)
        self.assertTrue(local.startswith("local: probar sustituto — 3 de 5"), local)
        self.assertIn("CI en rojo (2 en total: #3, #4)", equipo_)
        (self.estado / "vigilar.log").write_text(log.replace("#4: BLOQUEADA — CI en rojo en la PR #14\n", ""),
                                                 encoding="utf-8")
        equipo_, local = historial.conclusiones(self.estado)
        self.assertTrue(local.startswith("local: ajustar — 2 de 5"), local)
        # el rojo ya arreglado no cuenta contra el autor, pero sí en «CI en rojo» del equipo
        self.assertIn("CI en rojo (1 en total: #3), CI en verde (1 en total: #3)", equipo_)

    def test_muestra_pequena_pide_mas_datos(self):
        (self.estado / "vigilar.log").write_text(
            "".join(f"#{n}: invocando agente 'local'\n#{n}: 'local' falló (sin cambios); intento 2/3\n"
                    for n in range(1, 5)), encoding="utf-8")
        equipo_, local = historial.conclusiones(self.estado)
        self.assertTrue(equipo_.startswith("Equipo: recopilar más datos — 4 tareas"))
        self.assertTrue(local.startswith("local: recopilar más datos — 4 de 4 tareas"))
        self.assertNotIn("sustituto", historial.informe(self.estado))

    def test_periodo_comando(self):
        con = self.registro(0)
        log = []
        for n in reversed(range(30)):
            dia = FECHA_PRUEBA - timedelta(days=n)
            con.execute("INSERT INTO actividad_diaria VALUES (?, 'Integrado', 'org/b', ?)", (dia.isoformat(), n))
            log.append(f"[12:00:00] #{n}: invocando agente 'local'")
            # 18:00 → 12:00 es otro día; un salto atrás de segundos sería desorden entre procesos
            log.append(f"[18:00:00] #{n}: esperando la CI (test)")
        log.append("#99: invocando agente 'otro'")
        ruta = self.estado / "vigilar.log"
        ruta.write_text("\n".join(log), encoding="utf-8")
        # El ancla de las líneas [HH:MM:SS] es la fecha de modificación; fijarla a FECHA_PRUEBA
        # evita que el recuento dependa del día en que corre la prueba.
        instante = datetime.combine(FECHA_PRUEBA, datetime.min.time()).replace(hour=12).timestamp()
        os.utime(ruta, (instante, instante))
        salida = io.StringIO()
        with patch.object(historial, "date", _FechaFija), \
                patch.object(equipo, "PROYECTOS", self.raiz), redirect_stdout(salida), \
                patch.object(sys, "argv", ["equipo.py", "demo", "evaluar-equipo", "--dias", "7"]):
            equipo.main()
        for dato in ("Sin intervención humana: sin datos", "7 tareas en el log", "sin fecha: 1", "Esperas: CI (7)", "local: mantener"):
            self.assertIn(dato, salida.getvalue())
        self.assertNotIn("otro", salida.getvalue())

    def test_fecha_de_modificacion_y_marcas_explicitas(self):
        hoy = FECHA_PRUEBA
        ayer = hoy - timedelta(days=1)
        ruta = self.estado / "vigilar.log"
        ruta.write_text(f"[{hoy} 10:00:00] #1: hoy\n[25:00:00] #2: inválida\n"
                        "[11:00:00] #3: ayer\n[11:00:00] #4: también ayer", encoding="utf-8")
        instante = datetime.combine(ayer, datetime.min.time()).replace(hour=12).timestamp()
        os.utime(ruta, (instante, instante))
        with patch.object(historial, "date", _FechaFija):
            self.assertEqual(historial._leer(ruta, historial._periodo(1)), ([(1, "hoy")], 1))
            self.assertEqual(historial._leer(ruta, historial._periodo(2)),
                             ([(1, "hoy"), (3, "ayer"), (4, "también ayer")], 1))

    def test_madrugada_es_del_dia_siguiente(self):
        ruta = self.estado / "vigilar.log"
        ruta.write_text("[23:50:00] #1: antes\n[00:10:00] #2: después\n#3: salida sin marca\n\n"
                        "[03:40:00] #4: madrugada\n[03:39:58] #5: otro proceso, desordenado\n", encoding="utf-8")
        instante = datetime.combine(date.today(), datetime.min.time()).replace(hour=4).timestamp()
        os.utime(ruta, (instante, instante))
        madrugada = [(2, "después"), (3, "salida sin marca"), (4, "madrugada"), (5, "otro proceso, desordenado")]
        self.assertEqual(historial._leer(ruta, historial._periodo(1)), (madrugada, 0))
        self.assertEqual(historial._leer(ruta, historial._periodo(2)), ([(1, "antes")] + madrugada, 0))
        self.assertIn("líneas sin fecha: 0", historial.informe(self.estado, 1))

    def test_ejemplos_y_atascos_reales(self):
        log = "".join(f"#{n}: CI en verde\n" for n in range(40))
        ruta = self.estado / "vigilar.log"
        ruta.write_text(log, encoding="utf-8")
        self.assertIn("atascos entre roles: ninguno", historial.conclusiones(self.estado)[0])
        log += "".join(f"#{n}: BLOQUEADA — PR con conflictos\n" for n in range(6))
        ruta.write_text(log, encoding="utf-8")
        linea = historial.conclusiones(self.estado)[0]
        self.assertIn("Equipo: mantener", linea)
        for total in (6, 40):
            self.assertIn(f"({total} en total: #0, #1, #2, #3, #4)", linea)
        ruta.write_text(log + "#6: BLOQUEADA — PR con conflictos\n#7: BLOQUEADA — PR con conflictos", encoding="utf-8")
        self.assertIn("Equipo: ajustar", historial.conclusiones(self.estado)[0])
