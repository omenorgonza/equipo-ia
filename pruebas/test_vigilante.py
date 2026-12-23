import os
import select
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from iateam import vigilante as V


DOBLE = """
import signal, subprocess, sys, time
from pathlib import Path

def salir(*_):
    Path("limpieza").touch()
    sys.exit(0)

signal.signal(signal.SIGINT, salir if sys.argv[1] == "normal" else signal.SIG_IGN)
agente = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                          start_new_session=True)
Path("agente.tmp").write_text(str(agente.pid))
Path("agente.tmp").replace("agente.pid")
time.sleep(60)
"""


@unittest.skipUnless(sys.platform.startswith("linux"), "vigilante de Linux y WSL")
class VigilanteTest(unittest.TestCase):
    def setUp(self):
        self.estado = Path(self.enterContext(TemporaryDirectory(dir=Path.cwd())))

    def test_caida_y_recuperacion(self):
        import equipo as E

        estado = self.estado / "demo" / "estado"
        estado.mkdir(parents=True)
        (estado / "coordinador.lock").write_text('{"pid": 123}', encoding="utf-8")
        log = estado / "vigilar.log"
        error = "OSError: [Errno 28] No space left on device"
        log.write_text(f"Traceback (most recent call last):\n{error}\n", encoding="utf-8")
        hora = time.strftime("%H:%M", time.localtime(log.stat().st_mtime))
        avisos = []

        def consultar(tareas=None):
            return V.estado_coordinador(estado, E.coordinador_activo("demo"), tareas,
                                        lambda t, m: avisos.append((t, m)))

        with patch.object(E, "PROYECTOS", self.estado), patch.object(E.C, "pid_vivo") as vivo:
            vivo.return_value = False
            for _ in range(3):
                self.assertEqual(consultar(), {"estado": f"parado desde {hora}", "motivo": error})
            self.assertEqual(avisos, [(f"demo · Coordinador parado desde {hora}", error)])
            vivo.return_value = True
            reloj = self.enterContext(patch.object(V.time, "monotonic", return_value=0))
            self.assertEqual(consultar()["estado"], f"en recuperación desde {hora}")
            self.assertEqual(consultar({1: {}})["motivo"], error)
            reloj.return_value = V.ESTABILIDAD
            self.assertEqual(consultar({1: {}})["estado"], "trabajando")
            vivo.return_value = False
            consultar()
            self.assertEqual(len(avisos), 2)

    def test_reinicios_con_caidas_espaciadas(self):
        latido = self.estado / "coordinador.latido"
        log = self.estado / "vigilar.log"
        servicio = V.Servicio(["doble"], latido, log, parada=self.estado / "DETENER")
        lanzar = self.enterContext(patch.object(V.subprocess, "Popen"))
        self.enterContext(patch.object(V, "limpiar_sesion"))
        reloj = self.enterContext(patch.object(V.time, "monotonic"))
        fecha = self.enterContext(patch.object(V.time, "time"))
        avisar = Mock()
        base = 1_700_000_000

        def consultar(segundos, late=True):
            reloj.return_value = segundos
            fecha.return_value = base + segundos
            if late:
                latido.touch()
                os.utime(latido, (base + segundos,) * 2)
            return V.coordinador_panel(self.estado, servicio.proceso.pid, {}, avisar)

        servicio.proceso = Mock(pid=10)
        self.assertEqual(consultar(0), {"estado": "esperando", "motivo": "", "caida": False})
        for i, segundo in enumerate((5, 25, 115, 205)):
            log.write_text(f"OSError: fallo {i}\n", encoding="utf-8")
            servicio.proceso.poll.return_value = 1
            lanzar.return_value = Mock(pid=11 + i)
            servicio.paso(self.estado)
            if not i:
                os.utime(self.estado / "coordinador.caida", (base + segundo - 1,) * 2)
            resultado = consultar(segundo)
            if not i:
                primero = resultado
                self.assertTrue(primero["caida"])
                self.assertIn("desde ", primero["estado"])
                self.assertEqual(primero["motivo"], "OSError: fallo 0")
            self.assertEqual(resultado, primero)
            self.assertEqual(consultar(segundo + 15), primero)
            if i:
                self.assertEqual(consultar(segundo + 75), primero)
            avisar.assert_called_once()
        self.assertEqual(consultar(405, late=False), primero)
        for segundo in range(410, 410 + V.ESTABILIDAD, 30):
            self.assertEqual(consultar(segundo), primero)
        self.assertFalse(consultar(410 + V.ESTABILIDAD)["caida"])
        servicio.proceso.poll.return_value = 1
        lanzar.return_value = Mock(pid=20)
        servicio.paso(self.estado)
        self.assertTrue(consultar(600)["caida"])
        self.assertTrue(consultar(605)["caida"])
        self.assertEqual(avisar.call_count, 2)

    def test_hueco_de_actualizacion_y_reinicio_fallido(self):
        avisar = Mock()
        reloj = self.enterContext(patch.object(V.time, "monotonic", return_value=0))

        def consultar(pid):
            return V.coordinador_panel(self.estado, pid, {}, avisar)

        consultar(12)
        self.assertFalse(consultar(None)["caida"])
        log = self.estado / "vigilar.log"
        log.write_text("Reiniciando el coordinador con el código nuevo…", encoding="utf-8")
        reloj.return_value = V.CADUCIDAD - 1
        self.assertFalse(consultar(None)["caida"])
        self.assertEqual(consultar(13)["estado"], "esperando")
        self.assertFalse(consultar(None)["caida"])
        avisar.assert_not_called()
        reloj.return_value += V.CADUCIDAD
        resultado = consultar(None)
        self.assertTrue(resultado["caida"])
        self.assertIn("desde ", resultado["estado"])
        self.assertEqual(consultar(None), resultado)
        avisar.assert_called_once()

    def test_recuperacion_manual_sin_tareas(self):
        avisar = Mock()
        base = 1_700_000_000
        reloj = self.enterContext(patch.object(V.time, "monotonic"))
        fecha = self.enterContext(patch.object(V.time, "time"))
        caida = self.estado / "coordinador.caida"
        caida.touch()
        os.utime(caida, (base - 600,) * 2)
        lock = self.estado / "coordinador.lock"
        lock.write_text(f'{{"pid": {os.getpid()}}}', encoding="utf-8")
        self.enterContext(patch.dict(os.environ, {V.GESTIONADO: "0"}))

        def consultar(segundo, actividad=False):
            reloj.return_value = segundo
            fecha.return_value = base + segundo
            if actividad:
                V.latido_coordinador(self.estado)
                os.utime(self.estado / "coordinador.latido", (base + segundo,) * 2)
            return V.coordinador_panel(self.estado, os.getpid(), {}, avisar)

        self.assertTrue(consultar(0)["caida"])
        self.assertTrue(consultar(180, True)["caida"])
        self.assertTrue(consultar(360)["caida"])
        for segundo in range(390, 390 + V.ESTABILIDAD, 30):
            self.assertTrue(consultar(segundo, True)["caida"])
        self.assertEqual(consultar(390 + V.ESTABILIDAD, True)["estado"], "esperando")
        self.assertFalse(caida.exists())
        avisar.assert_not_called()
        (self.estado / "vigilar.log").write_text("OSError: disco", encoding="utf-8")
        for pid in (None, 42, None):
            resultado = V.coordinador_panel(self.estado, pid, {}, avisar)
            self.assertEqual(resultado["motivo"], "OSError: disco")
            self.assertIn("desde ", resultado["estado"])
        avisar.assert_called_once()

    def test_caida_durante_recuperacion_de_marca_antigua(self):
        avisar = Mock()
        ahora = 1_700_000_000
        self.enterContext(patch.object(V.time, "time", return_value=ahora))
        marca = self.estado / "coordinador.caida"
        marca.touch()
        os.utime(marca, (ahora - 3600,) * 2)
        log = self.estado / "vigilar.log"
        log.write_text("Vigilando demo", encoding="utf-8")
        os.utime(log, (ahora,) * 2)
        self.assertTrue(V.coordinador_panel(self.estado, 21, {}, avisar)["caida"])
        avisar.assert_not_called()
        log.write_text("RuntimeError: fallo nuevo", encoding="utf-8")
        hora = time.strftime("%H:%M", time.localtime(ahora))
        for pid in (22, None, 23):
            resultado = V.coordinador_panel(self.estado, pid, {}, avisar)
            self.assertIn(f"desde {hora}", resultado["estado"])
            self.assertEqual(resultado["motivo"], "RuntimeError: fallo nuevo")
        avisar.assert_called_once()

    def test_reinicio_normal_y_detencion_voluntaria(self):
        for pid in (12, 13):
            self.assertFalse(V.coordinador_panel(self.estado, pid, {}, self.fail)["caida"])
        (self.estado / "DETENER").touch()
        for pid in (13, None):
            self.assertEqual(V.coordinador_panel(self.estado, pid, {}, self.fail)["motivo"], V.NORMAL)

    def test_parada_normal_no_avisa(self):
        self.assertEqual(V.estado_coordinador(self.estado, None, {}, self.fail)["estado"], "parado")
        (self.estado / "vigilar.log").write_text("OSError: anterior\nCoordinador detenido.\n", encoding="utf-8")
        self.assertEqual(V.estado_coordinador(self.estado, None, {}, self.fail)["motivo"], "Parada normal.")

    def test_vigia_solo_late_al_esperar_un_hijo(self):
        # Aislamos el hilo daemon para que no sobreviva a la prueba.
        programa = """
import subprocess, sys, threading, time
from pathlib import Path
from iateam import vigilante as V

estado = Path(sys.argv[1])
V.PERIODO = 0.1
V.vigia_coordinador(estado, threading.current_thread())
time.sleep(0.4)
if (estado / "coordinador.latido").exists():
    sys.exit("El vigía latió durante time.sleep")
subprocess.run([sys.executable, "-c", "import time; time.sleep(0.5)"], check=True)
"""
        subprocess.run([sys.executable, "-c", programa, str(self.estado)], check=True, timeout=10,
                       env={**os.environ, "EQUIPO_IA_VIGILANTE": "1"})
        self.assertTrue((self.estado / "coordinador.latido").is_file())

    def test_latido_viejo_reinicia_proceso_vivo(self):
        ruta = self.estado / "coordinador.latido"
        servicio = V.Servicio([sys.executable, "-c", "import time; time.sleep(60)"],
                              ruta, self.estado / "vigilar.log")
        self.addCleanup(servicio.detener)
        servicio.paso(self.estado)
        original = servicio.proceso
        ruta.touch()
        servicio.paso(self.estado)
        self.assertIs(servicio.proceso, original)
        viejo = time.time() - 70
        os.utime(ruta, (viejo, viejo))
        servicio.arranque -= 70
        servicio.paso(self.estado)
        self.assertIsNotNone(original.returncode)
        self.assertNotEqual(servicio.proceso.pid, original.pid)

    def test_detener_limpia_agentes_en_otra_sesion(self):
        for modo in ("normal", "forzado"):
            with self.subTest(modo=modo):
                lab = self.estado / modo
                lab.mkdir()
                servicio = V.Servicio([sys.executable, "-c", DOBLE, modo], lab / "latido", lab / "log")
                self.addCleanup(servicio.detener)
                servicio.paso(lab)
                coordinador = servicio.proceso
                pid = lab / "agente.pid"
                limite = time.monotonic() + 5
                while not pid.exists() and time.monotonic() < limite:
                    time.sleep(0.01)
                fd = os.pidfd_open(int(pid.read_text()))
                self.addCleanup(os.close, fd)
                with patch.object(V, "PLAZO_PARADA", 1):
                    servicio.detener()
                espera = select.poll()
                espera.register(fd, select.POLLIN)
                self.assertTrue(espera.poll(0), "el agente sigue vivo")
                self.assertEqual((lab / "limpieza").exists(), modo == "normal")
                self.assertEqual(coordinador.returncode, 0 if modo == "normal" else -signal.SIGKILL)

    def test_un_vigilante_por_instalacion(self):
        with V.cerrojo(self.estado) as primero:
            with V.cerrojo(self.estado) as segundo:
                self.assertTrue(primero)
                self.assertFalse(segundo)
        with V.cerrojo(self.estado) as despues:
            self.assertTrue(despues)

    def test_parar_inhibe_el_reinicio_hasta_borrar_la_senal(self):
        parada = self.estado / "DETENER"
        servicio = V.Servicio([sys.executable, "-c", "import time; time.sleep(60)"],
                              self.estado / "latido", self.estado / "log", parada=parada)
        self.addCleanup(servicio.detener)
        parada.touch()
        servicio.paso(self.estado)
        self.assertIsNone(servicio.proceso)
        parada.unlink()
        servicio.paso(self.estado)
        self.assertIsNotNone(servicio.proceso)

    def test_autoarranque_idempotente(self):
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=str(self.estado), PATH="/mi ruta/bin:/usr/bin"))
        with patch.object(V.subprocess, "run") as run:
            V.autoarranque(self.estado, True, 9876)
            unidad, = self.estado.glob("systemd/user/*.service")
            antes = unidad.stat().st_mtime_ns
            V.autoarranque(self.estado, True, 9876)
            self.assertEqual(antes, unidad.stat().st_mtime_ns)
            texto = unidad.read_text()
            self.assertIn('"--puerto" "9876"', texto)
            self.assertIn(f"WorkingDirectory={self.estado}", texto.splitlines())
            self.assertIn('Environment="PATH=/mi ruta/bin:/usr/bin"', texto.splitlines())
            V.autoarranque(self.estado, False, 9876)
            run.reset_mock()
            V.autoarranque(self.estado, False, 9876)
            self.assertFalse(unidad.exists())
            run.assert_not_called()

    def test_arranque_y_parada_conjuntos(self):
        from types import SimpleNamespace

        equipo = SimpleNamespace(LAB=self.estado, PROYECTOS=self.estado / "proyectos",
                                 proyectos=lambda: ["a", "b", "c"], coordinador_activo=lambda _: None)
        rutas = V.proyectos(equipo)
        V.seleccionar(equipo, ["b", "c"])
        self.assertEqual(V.seleccionados(equipo, rutas), ["b", "c"])
        with self.assertRaisesRegex(ValueError, "Máximo 2"):
            V.seleccionar(equipo, ["a"], conservar=True)
        self.assertTrue((rutas["a"] / "DETENER").exists())
        V.seleccionar(equipo, ["b", "c"], parar=True)
        self.assertEqual(V.seleccionados(equipo, rutas), [])

    def test_panel_informa_del_tercer_proyecto(self):
        from types import SimpleNamespace

        import panel

        equipo = SimpleNamespace(LAB=self.estado, PROYECTOS=self.estado / "proyectos",
                                 proyectos=lambda: ["a", "b", "c"], coordinador_activo=lambda _: None)
        estado = self.estado / "estado"
        V.seleccionar(equipo, ["a", "b"])

        class Servidor:
            def __init__(self, direccion, manejador):
                self.peticion = object.__new__(manejador)

        peticion = V.servidor_panel(Servidor, panel.Manejador, estado, 9876).peticion
        peticion.headers = {"Host": "localhost", "X-Token": panel.TOKEN}
        peticion.path = "/api/proyecto/c/arrancar"
        peticion._json = lambda datos: datos
        with V.cerrojo(estado), patch.object(panel, "E", equipo):
            respuesta = peticion.do_POST()
        self.assertFalse(respuesta["ok"])
        self.assertIn("Máximo 2 proyectos activos", respuesta["mensaje"])
        self.assertEqual(V.seleccionados(equipo, V.proyectos(equipo)), ["a", "b"])
