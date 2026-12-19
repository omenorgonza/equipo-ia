"""Demo sin cuota de `evaluar-equipo` (E3 de #335) con el historial de prueba de esta carpeta.

#8 tiene una CI cancelada (consta en el log) y sustituida en verde; #12 se relanza sin constancia; #3 falla de verdad.
Uso: `python3 pruebas-dobles/historial/demo.py` desde la raíz del equipo.
"""

import io
import shutil
import sys
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
import equipo  # noqa: E402

LOG = Path(__file__).with_name("vigilar.txt")  # .txt: el .gitignore excluye *.log
ESPERADO = (
    "- Equipo: mantener la coordinación — 12 tareas en el log; atascos entre roles: "
    "conflicto entre tareas (1 en total: #6), "
    "revisión sin acuerdo (1 en total: #7); CI en rojo (1 en total: #3), CI en verde (1 en total: #4), "
    "CI cancelada y sustituida en verde (1 en total: #8), "
    "CI relanzada en verde sin constancia de cancelación (1 en total: #12), CI pendiente (1 en total: #11)",
    "- claude: mantener — 0 de 6 tareas con fallo propio (sin fallos propios); 2 con atasco entre roles",
    "- local: probar sustituto — 3 de 5 tareas con fallo propio (CI en rojo ×1, escalado por fallos ×1, "
    "sin cambios ×2)",
    "- local-plus: recopilar más datos — 1 de 2 tareas con fallo propio (tests en rojo ×1)",
)


def ejecutar() -> str:
    """Lanza el comando real sobre una copia y comprueba que no lanza nada ni toca archivos."""
    with TemporaryDirectory() as carpeta:
        estado = Path(carpeta) / "demo" / "estado"
        estado.mkdir(parents=True)
        (estado.parent / "config.json").write_text("{}", encoding="utf-8")
        shutil.copyfile(LOG, estado / "vigilar.log")
        antes = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in Path(carpeta).rglob("*") if p.is_file()}
        salida = io.StringIO()
        with patch.object(equipo, "PROYECTOS", Path(carpeta)), redirect_stdout(salida), \
                patch.object(sys, "argv", ["equipo.py", "demo", "evaluar-equipo"]), \
                patch.object(equipo, "script") as script, patch.object(equipo.T, "Tablero") as tablero, \
                patch("subprocess.Popen") as proceso, patch("subprocess.run") as corre:
            equipo.main()
        for doble in (script, tablero, proceso, corre):
            doble.assert_not_called()
        despues = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in Path(carpeta).rglob("*") if p.is_file()}
        assert antes == despues, "evaluar-equipo modificó el estado"
    return salida.getvalue()


def comprobar(texto: str) -> None:
    for linea in ESPERADO:
        assert linea in texto, f"falta «{linea}» en:\n{texto}"
    assert "local-plus: probar sustituto" not in texto, texto


if __name__ == "__main__":
    informe = ejecutar()
    print(informe)
    comprobar(informe)
    print("Demo correcta: sin cuota, sin cambios y con las conclusiones esperadas.")
