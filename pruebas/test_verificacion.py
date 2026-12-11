"""Comprobación de los avisos de compilación durante la revisión."""

import tempfile
import unittest
from pathlib import Path

from coordinador import Procesador, veredicto_final
from iateam.verificacion import verificar_compilacion


class VerificarCompilacion(unittest.TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.worktree = Path(temporal.name)
        (self.worktree / "valido.py").write_text("raise RuntimeError('No ejecutar')\n", encoding="utf-8")
        (self.worktree / "roto.py").write_text("def sin_cuerpo(:\n", encoding="utf-8")
        (self.worktree / "texto.txt").write_text("x = 1\n", encoding="utf-8")

    def hallazgo(self, archivo, detalle="SyntaxError", **campos):
        return {"archivo": archivo, "detalle": detalle, "gravedad": "bloqueante", **campos}

    def test_syntax_error_falso_se_rebaja_sin_ejecutar_el_archivo(self):
        hallazgo = self.hallazgo("`./valido.py:1`")
        verificar_compilacion([hallazgo], self.worktree)
        self.assertEqual(hallazgo["gravedad"], "menor")
        self.assertIn("el archivo compila", hallazgo["rebajado"])

    def test_conserva_errores_reales_archivos_no_comprobables_y_pruebas(self):
        casos = [
            self.hallazgo("roto.py", "El archivo no compila"),
            self.hallazgo("inexistente.py"),
            self.hallazgo("texto.txt"),
            self.hallazgo("valido.py", origen="pruebas"),
            self.hallazgo("valido.py", "El cálculo devuelve un resultado incorrecto"),
        ]
        originales = [hallazgo.copy() for hallazgo in casos]
        verificar_compilacion(casos, self.worktree)
        self.assertEqual(casos, originales)

    def test_revision_aprueba_si_solo_hay_un_error_falso(self):
        for criterio in ("normal", "laxa", "estricto"):
            with self.subTest(criterio=criterio):
                hallazgos = Procesador._criterio(
                    None, self.worktree, {}, criterio, "inicial", "", [self.hallazgo("valido.py", "IndentationError")]
                )
                self.assertEqual(hallazgos[0]["gravedad"], "menor")
                self.assertIn("rebajado", hallazgos[0])
                self.assertEqual(veredicto_final("cambios", criterio, False, hallazgos), "aprobada")

    def test_revision_estricta_conserva_los_demas_bloqueantes(self):
        hallazgos = Procesador._criterio(
            None, self.worktree, {}, "estricto", "inicial", "",
            [self.hallazgo("valido.py"), self.hallazgo("roto.py")],
        )
        self.assertEqual(veredicto_final("cambios", "estricto", False, hallazgos), "cambios")
