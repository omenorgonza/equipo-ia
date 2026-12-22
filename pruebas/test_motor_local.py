"""Recuperación y escalado del autor local sin arrancar procesos reales."""
import json
from pathlib import Path
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import Mock, patch

import coordinador as C
from iateam import autonomo as A, motor_local as ML


class MotorLocal(unittest.TestCase):
    def setUp(self):
        self.ag = {"proveedor": "ollama", "modelo": "ollama/qwen", "bin": ["opencode"]}
        self.cfg = {"ollama_url": "http://127.0.0.1:11434", "timeout_agente_s": 1,
                    "agentes": {"local-plus": self.ag, "claude": {"activo": True}},
                    "cadena_escalado": ["local-plus", "claude"], "escalar_fallos": True}
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.wt = Path(carpeta.name)
        self.simular(C, "cocina_registrar")
        self.sondeo = self.simular(C, "ollama_disponible", return_value=(True, ""))
        self.arranque = self.simular(ML, "arrancar")
        self.pausa = self.simular(ML.time, "sleep")
        self.simular(C, "ollama_ps", return_value=[])
        self.simular(C, "instalar_estandares")
        self.simular(C, "quitar_estandares")
        self.simular(C, "VigiaFuera").return_value.revisar.return_value = ([], None)
        self.lanzar = self.simular(C, "ejecutar_en_directo", return_value=CompletedProcess([], 0, "", ""))

    def simular(self, objeto, nombre, **kw):
        parche = patch.object(objeto, nombre, **kw)
        self.addCleanup(parche.stop)
        return parche.start()

    def invocar(self):
        return C.invocar_agente(self.cfg, "local-plus", self.wt, "", self.wt / "prompt", cocina=(351, "autor"))

    def test_opciones_del_modelo_elegido(self):
        self.ag.update(razonamiento="low", max_salida_tokens=32768, timeout_agente_s=2700,
                       variantes=[{"modelo": "ollama/batiai/qwen4:iq3"}])
        archivo = self.wt / "opencode.json"
        archivo.write_text("{ }")
        base = {"OPENCODE_CONFIG_CONTENT": '{"theme":"dark"}'}
        with patch.object(C, "LAB", self.wt), patch.object(C, "entorno_limpio", return_value=base.copy()):
            self.invocar()
        args = self.lanzar.call_args.kwargs
        self.assertEqual(args["timeout"], 2700)
        env = args["env"]
        self.assertEqual(env["OPENCODE_CONFIG"], str(archivo))
        self.assertEqual(archivo.read_text(), "{ }")
        self.assertEqual(env["OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX"], "32768")
        config = json.loads(env["OPENCODE_CONFIG_CONTENT"])
        self.assertEqual(config["theme"], "dark")
        ficha = config["provider"]["ollama"]["models"]["batiai/qwen4:iq3"]
        self.assertEqual(ficha["options"]["reasoningEffort"], "low")

    def test_sin_opciones_conserva_entorno_y_timeout_global(self):
        with patch.object(C, "entorno_opencode", return_value={"PATH": "bin"}):
            self.invocar()
        args = self.lanzar.call_args.kwargs
        self.assertEqual(args["timeout"], 1)
        self.assertEqual(args["env"], {"PATH": "bin"})

    def test_timeout_global_sin_ficha_del_agente(self):
        for cfg in ({"timeout_agente_s": 1}, {"timeout_agente_s": 1, "agentes": {}}):
            with self.subTest(cfg=cfg):
                self.assertEqual(ML.timeout_agente(cfg, "local"), 1)

    def test_arranca_una_vez(self):
        self.sondeo.side_effect = [(False, ""), (True, ""), (True, "")]
        self.invocar()
        self.arranque.assert_called_once()
        self.lanzar.assert_called_once()

    def comprobar_escalado(self, motivo):
        p = object.__new__(C.Procesador)
        p.cfg, p.repo = self.cfg, "demo"
        p._escalar_si_agotado = Mock()
        p._tiempos = Mock(return_value={})
        p.gh = Mock()
        p.gh.issue.return_value = {"body": ""}
        self.cfg["revision"] = {"senior": "claude"}
        for nombre, ag in self.cfg["agentes"].items():
            ag["etiqueta"] = f"agent:{nombre}"
        p._preparar_reintento = Mock()
        with self.assertRaises(ML.NoDisponible) as error:
            self.invocar()
        fallo = error.exception
        p._procesar = Mock(side_effect=[fallo, "hecha"])
        with patch.object(C, "obtener", return_value={"agente": "local-plus"}), patch.object(C, "actualizar"), \
                patch.object(C, "progreso_agente"), patch.object(C, "log"):
            self.assertEqual(p._procesar_reintentando(None, {"number": 351}, []), "hecha")
        p.gh.comentar.assert_called_once()
        comentario = p.gh.comentar.call_args.args[1]
        self.assertIn("pasa a `claude`", comentario)
        self.assertIn(fallo.causa, comentario)
        self.assertIn(motivo, fallo.causa)
        self.assertEqual(C.D.diagnosticar(fallo.causa, 351)["titulo"], "Motor local no disponible")

    def test_arranque_lento(self):
        def comprobar(cfg):
            return self.pausa.call_count >= 20, ""

        self.assertEqual(ML.preparar(self.cfg, self.ag, comprobar), self.ag["modelo"])
        self.assertEqual(self.pausa.call_count, 20)
        self.pausa.assert_called_with(1)
        self.arranque.assert_called_once()

    def test_agota_espera_y_sondeo_extra(self):
        self.cfg["ollama_arranque_s"] = 4
        self.sondeo.return_value = False, ""
        with self.assertRaisesRegex(ML.NoDisponible, "tras 4 s"):
            ML.preparar(self.cfg, self.ag, self.sondeo)
        self.assertEqual(self.pausa.call_count, 4)
        self.assertEqual(self.sondeo.call_count, 6)

    def test_windows_responde_en_sondeo_extra(self):
        self.cfg.update(_ollama_windows=True, ollama_arranque_s=25)
        self.sondeo.side_effect = [(False, ""), (False, ""), (True, "")]
        self.assertEqual(ML.preparar(self.cfg, self.ag, self.sondeo), self.ag["modelo"])
        self.assertEqual(self.sondeo.call_args_list[1].args[0]["_esperar_arranque"], 25)
        self.sondeo.assert_called_with(self.cfg)

    def test_no_arranca(self):
        self.sondeo.return_value = False, "timed out"
        self.comprobar_escalado("Ollama no responde")
        self.arranque.assert_called_once()
        self.lanzar.assert_not_called()

    def test_memoria(self):
        for codigo, texto in [(1, "CUDA error: shared object initialization failed"),
                              (0, "Error: model requires more system memory")]:
            with self.subTest(texto=texto):
                self.lanzar.return_value = CompletedProcess([], codigo, "", texto)
                self.comprobar_escalado("cargar el modelo")

    def test_ram(self):
        self.ag["ram_minima_gb"] = 21
        with patch.object(ML, "ram_libre_gb", return_value=4.5):
            self.comprobar_escalado("RAM libre")
        self.lanzar.assert_not_called()
        self.arranque.assert_not_called()

    def test_variantes_por_tarea(self):
        grande = "ollama/qwen4-64k"
        ligera = "ollama/batiai/qwen4-35b:iq3"
        self.ag["variantes"] = [{"modelo": grande, "ram_minima_gb": 21},
                                {"modelo": ligera, "ram_minima_gb": 10}]
        with patch.object(ML, "ram_libre_gb", side_effect=[30, 12, 5, 5, 5]):
            for esperado in (grande, ligera):
                self.invocar()
                cmd = self.lanzar.call_args.args[0]
                self.assertEqual(cmd[cmd.index("--model") + 1], esperado)
            self.comprobar_escalado("RAM libre")
            self.assertEqual(self.lanzar.call_count, 2)
            for residente, esperado in [("qwen4-64k:latest", grande), ("batiai/qwen4-35b:iq3", ligera)]:
                C.ollama_ps.return_value = [residente]
                self.invocar()
                self.assertIn(esperado, self.lanzar.call_args.args[0])
        self.assertEqual(self.ag["modelo"], "ollama/qwen")

    def test_residente_ajeno_no_salva(self):
        # Un modelo cargado que no es ninguna variante no evita el NoDisponible.
        self.ag["variantes"] = [{"modelo": "ollama/qwen4-64k", "ram_minima_gb": 21}]
        with patch.object(ML, "ram_libre_gb", return_value=5), \
                patch.object(C, "ollama_ps", return_value=["otro-modelo:latest"]):
            with self.assertRaises(ML.NoDisponible):
                self.invocar()

    def test_sin_variantes(self):
        with patch.object(ML, "ram_libre_gb") as memoria:
            self.invocar()
            memoria.assert_not_called()
        self.assertIn(self.ag["modelo"], self.lanzar.call_args.args[0])

    def test_variantes_sin_ram_legible(self):
        # Regresión #411: sin lectura de RAM gana la primera variante, nunca el modelo por defecto.
        grande = "ollama/qwen4-64k"
        ligera = "ollama/batiai/qwen4-35b:iq3"
        self.ag["variantes"] = [{"modelo": grande, "ram_minima_gb": 21},
                                {"modelo": ligera, "ram_minima_gb": 10}]
        residentes = Mock()
        with patch.object(ML, "ram_libre_gb", return_value=None):
            modelo = ML.elegir_modelo(self.cfg, self.ag, residentes)
        self.assertEqual(modelo, grande)
        self.assertNotEqual(modelo, self.ag["modelo"])
        residentes.assert_not_called()

    def test_remoto(self):
        self.cfg["ollama_url"] = "http://otro:11434"
        self.sondeo.return_value = False, ""
        self.comprobar_escalado("Ollama no responde")
        self.arranque.assert_not_called()


@patch.dict(ML.os.environ, {"WSL_DISTRO_NAME": "Ubuntu"})
@unittest.skipUnless(ML.os.name == "posix", "Simula WSL sobre POSIX")
class MotorWSL(unittest.TestCase):
    cfg = {"ollama_url": "http://127.0.0.1:11434"}

    def test_arranca_windows_y_continua(self):
        comprobar = Mock(side_effect=[(False, ""), (True, "")])
        with patch.object(ML.shutil, "which", return_value="/mnt/c/ollama.exe") as buscar, \
                patch.object(ML.subprocess, "Popen") as lanzar, patch.object(ML.time, "sleep"):
            ML.preparar(self.cfg, {}, comprobar)
        buscar.assert_called_once_with("ollama.exe")
        lanzar.assert_called_once()
        self.assertEqual(lanzar.call_args.args[0], ["/mnt/c/ollama.exe", "serve"])

    def test_instalacion_fuera_del_path(self):
        with patch.object(ML.shutil, "which", return_value=None), patch.object(ML.subprocess, "Popen") as lanzar:
            ML.arrancar()
        comando = lanzar.call_args.args[0]
        self.assertEqual(comando[0], "powershell.exe")
        self.assertIn("LOCALAPPDATA", comando[-1])
        self.assertIn("ollama.exe", comando[-1])

    def test_ram_del_anfitrion(self):
        comprobar = Mock(return_value=(True, ""))
        agente = {"ram_minima_gb": 21}
        with patch.object(ML.subprocess, "check_output", side_effect=[b"4718592", b"26214400", OSError()]) as ps, \
                patch.object(Path, "read_text", side_effect=AssertionError):
            with self.assertRaisesRegex(ML.NoDisponible, "RAM libre 4.5"):
                ML.preparar(self.cfg, agente, comprobar)
            comprobar.assert_not_called()
            ML.preparar(self.cfg, agente, comprobar)
            comprobar.assert_called_once()
            self.assertIsNone(ML.ram_libre_gb())
        self.assertEqual(ps.call_args.args[0][0], "powershell.exe")
        self.assertIn("FreePhysicalMemory", ps.call_args.args[0][-1])


class SaludPC(unittest.TestCase):
    """#471: salud del PC con valores simulados, sin disco, RAM ni Ollama reales."""

    def setUp(self):
        ML._salud.clear()
        A._disco_avisado.clear()

    def test_umbrales_de_aviso_y_alerta(self):
        casos = {("disco", 20): "ok", ("disco", 14.9): "aviso", ("disco", 4.9): "alerta", ("disco", None): "desconocido",
                 ("ram", 24): "ok", ("ram", 12): "aviso", ("ram", 9.5): "alerta"}
        for (clave, gb), esperado in casos.items():
            self.assertEqual(ML.nivel(clave, gb), esperado, (clave, gb))

    def test_sin_ollama_no_se_rompe(self):
        with patch.object(ML, "disco_libre_gb", return_value=30.0), patch.object(ML, "ram_libre_gb", return_value=None), \
                patch.object(ML, "ollama_get", side_effect=OSError("conexión rechazada")):
            s = ML.salud("/x", ["http://127.0.0.1:11434"])
        self.assertEqual((s["disco_nivel"], s["ram_nivel"], s["modelos"]), ("ok", "desconocido", []))
        self.assertIn("conexión rechazada", s["ollama_error"])

    def test_modelo_cargado_y_cache(self):
        with patch.object(ML, "disco_libre_gb", return_value=10.0), patch.object(ML, "ram_libre_gb", return_value=8.0), \
                patch.object(ML, "ollama_get", return_value={"models": [{"name": "qwen4-64k:latest"}]}) as get:
            s = ML.salud("/x")
            ML.salud("/x")
        self.assertEqual((s["disco_nivel"], s["ram_nivel"], s["modelos"]), ("aviso", "alerta", ["qwen4-64k:latest"]))
        get.assert_called_once()

    def test_disco_lleno_no_lanza_nada_y_avisa_una_vez(self):
        cola = Mock(nombre="tablero", items=[])
        with tempfile.TemporaryDirectory() as d:
            ruta, parar = Path(d) / "config.json", Path(d) / "DETENER"
            ruta.write_text(json.dumps({"autonomo": {"activo": True}}), encoding="utf-8")
            resumen = {}
            with patch.object(ML, "disco_libre_gb", return_value=4.0), patch.object(A, "elegir") as elegir, \
                    patch.object(A, "log") as log:
                self.assertEqual(A.paso({"repo": "o/r"}, cola, ruta, parar, Mock(), None, resumen), [])
                A.paso({"repo": "o/r"}, cola, ruta, parar, Mock(), None, {})
            elegir.assert_not_called()
            self.assertTrue(resumen["disco_lleno"])
            log.assert_called_once()
            self.assertIn("GB libres", log.call_args.args[0])
            with patch.object(ML, "disco_libre_gb", return_value=50.0):
                self.assertFalse(A.frenar_por_disco(Path(d), {}))
            self.assertEqual(A._disco_avisado, set())

    def test_disco_lleno_no_lanza_lo_que_ya_estaba_en_todo(self):
        tablero = Mock(return_value=[{"number": 7}])
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p, C = Mock(), Mock(PD=Path(d.name), STOP_PATH=Path(d.name) / "DETENER")
        (C.PD / "config.json").write_text(json.dumps({"autonomo": {"activo": True}}), encoding="utf-8")
        p.cola.candidatos = tablero
        with patch.object(ML, "disco_libre_gb", return_value=4.0), patch.object(A, "log") as log:
            A.reintentar_desatascos(p, C, None)
            self.assertEqual(p.cola.candidatos(), [])  # la tarea elegible de To Do no se lanza
            tablero.assert_called_once()  # pero el tablero se sigue leyendo
            A.paso({"repo": "o/r"}, Mock(nombre="tablero"), C.PD / "config.json", C.STOP_PATH, Mock(), None, {})
        C.DS.reintentar_esperas.assert_not_called()
        log.assert_called_once()  # un solo aviso aunque frenen los dos ganchos
        p.cola.candidatos = tablero
        C.DS.reintentar_esperas.return_value = []
        with patch.object(ML, "disco_libre_gb", return_value=50.0):
            A.reintentar_desatascos(p, C, None)
        self.assertIs(p.cola.candidatos, tablero)
        C.DS.reintentar_esperas.assert_called_once()
