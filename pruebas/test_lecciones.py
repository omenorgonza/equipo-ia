import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import coordinador as C
from iateam import lecciones as L


class Lecciones(unittest.TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory(dir=".")
        self.addCleanup(temporal.cleanup)
        self.lab = Path(temporal.name).resolve()
        self.versionadas = self.lab / "lecciones"
        self.versionadas.mkdir()
        self.archivo = self.versionadas / "claude.md"

    def test_bloqueante_corregido_se_archiva_sin_tocar_lecciones(self):
        contenido = b"# Lecciones\n- Comprueba los permisos.\n"
        self.archivo.write_bytes(contenido)
        proc = object.__new__(C.Procesador)
        proc.repo = "equipo/lab"
        meta = {}
        h = {"gravedad": "bloqueante", "archivo": "src/ejemplo.py", "detalle": "Falta validar permisos."}
        with patch.object(C, "LAB", self.lab):
            proc._aprender(12, {"autor": "claude", "hallazgos": [h]}, meta)
            self.assertEqual(L.candidatas(self.lab, "claude"), [])
            proc._aprender(12, {"autor": "claude", "hallazgos": []}, meta)
            self.assertEqual(C.lecciones_de("claude"), ["Comprueba los permisos."])
        self.assertEqual(L.candidatas(self.lab, "claude"),
                         [("src/ejemplo.py: Falta validar permisos.", 1, "candidata")])
        self.assertEqual(self.archivo.read_bytes(), contenido)
        self.assertFalse((L.carpeta(self.lab) / self.archivo.name).exists())
        self.assertFalse((self.lab / ".opencode").exists())

    def test_tope_en_autor_revision_y_diagnostico(self):
        lecciones = [f"Regla general {i:02}." for i in range(30)]
        self.archivo.write_text("".join(f"- {l}\n" for l in lecciones), encoding="utf-8")
        cfg = {"lecciones": {"max_inyectadas": 4}}
        maximo = L.tope(cfg)
        datos = {"objetivo": "", "criterios": "", "archivos": []}
        with patch.object(C, "LAB", self.lab):
            autor = C.construir_prompt(1, "Prueba", datos, "claude", maximo)
            revision = C.prompt_revisor(1, "Prueba", datos, "claude", 1, 2, "cambios", "", "", {}, 2,
                                        max_inyectadas=maximo)
        for prompt in (autor, revision):
            self.assertEqual([l for l in lecciones if l in prompt], lecciones[-4:])
        self.assertEqual(L.inyectar(lecciones, 0), "")
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            L.diagnostico(self.lab, cfg)
        self.assertIn("claude: 30 lecciones, 0.08 KiB inyectados — supera el tope", salida.getvalue())

    def test_limpiar_conserva_generales_y_hace_copia(self):
        original = ("# Lecciones\r\n\r\n- Revisa los permisos.\r\n"
                    "- coordinador.py: Faltó revisar. (aprendida en #21)\r\n"
                    "- `src/validar.py:12`: Falló la comprobación.\r\n"
                    "- En Python, comprueba los retornos:\r\n")
        self.archivo.write_bytes(original.encode())
        copias, movidas = L.limpiar(self.lab, "claude", "equipo/lab")
        self.assertEqual(movidas, 2)
        self.assertEqual(copias[0].read_bytes(), original.encode())
        self.assertEqual(L.leer(self.lab, "claude"), ["Revisa los permisos.", "En Python, comprueba los retornos:"])
        self.assertCountEqual(L.candidatas(self.lab, "claude"), [
            ("coordinador.py: Faltó revisar. (aprendida en #21)", 1, "candidata"),
            ("`src/validar.py:12`: Falló la comprobación.", 0, "candidata")])

    def test_limpiar_migra_un_archivo_seguido_por_git(self):
        def git(*args):
            return subprocess.run(["git", *args], cwd=self.lab, check=True, capture_output=True).stdout

        git("init", "--quiet")
        base = b"- Revisa los permisos.\n"
        self.archivo.write_bytes(base)
        git("add", "lecciones/claude.md")
        hallazgos = "".join(f"- src/archivo{i}.py: Fallo {i}. (aprendida en #{i})\n" for i in range(1, 166))
        original = base + hallazgos.encode()
        self.archivo.write_bytes(original)

        copias, movidas = L.limpiar(self.lab, "claude", "equipo/lab")

        self.assertEqual(movidas, 165)
        self.assertEqual(copias[0].read_bytes(), original)
        self.assertEqual(len(L.candidatas(self.lab, "claude")), 165)
        self.assertEqual(L.leer(self.lab, "claude"), ["Revisa los permisos."])
        self.assertEqual(self.archivo.read_bytes(), base)
        self.assertEqual(git("diff", "--", "lecciones"), b"")
        self.assertEqual(git("show", ":lecciones/claude.md"), base)

    def test_promover_anade_una_regla_general_local(self):
        self.archivo.write_bytes(b"- Revisa los permisos.\n")
        self.assertTrue(L.promover(self.lab, "claude", "Valida  los límites.", 256))
        self.assertFalse(L.promover(self.lab, "claude", "Valida los límites."))
        self.assertEqual(self.archivo.read_bytes(), b"- Revisa los permisos.\n")
        self.assertEqual(L.leer(self.lab, "claude"),
                         ["Revisa los permisos.", "Valida los límites. (aprendida en #256)"])
        skill = L.generar_skill(self.lab, "claude", 1).read_text(encoding="utf-8")
        self.assertIn("Valida los límites.", skill)
        self.assertNotIn("Revisa los permisos.", skill)

    def test_tres_issues_distintas_crean_propuesta(self):
        for ruta, repo, numero in [("a.py", "a/lab", 1), ("b.py", "a/lab", 1), ("c.py", "a/lab", 2)]:
            L.registrar(self.lab, "claude", f"{ruta}: Valida los límites", repo, numero)
        self.assertEqual(L.candidatas(self.lab, "claude"), [("a.py: Valida los límites", 2, "candidata")])
        self.assertFalse(L.registrar(self.lab, "claude", "a.py: Valida los límites", "a/lab", 1))
        L.registrar(self.lab, "claude", "src/d.py: Valida los límites", "b/lab", 1)
        self.assertEqual(L.candidatas(self.lab, "claude"), [("a.py: Valida los límites", 3, "propuesta")])
