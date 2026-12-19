"""Ensayo rápido opcional antes de verificar la entrega del autor."""

import fnmatch
import tempfile
import time
from pathlib import Path

from .sistema import ejecutar, entorno_limpio, log, redactar

SCRIPT = "pruebas-dobles/ensayo_completo.sh"


def ensayar(wt, archivos, limite, anotar):
    """Devuelve el extracto del primer fallo. El presupuesto cubre todos los grupos."""
    from herramientas.grupos_afectados import seleccionar, todos_los_grupos

    grupos = seleccionar(archivos, todos_los_grupos(wt / "pruebas-dobles/ensayo"))["grupos"]
    fin = time.monotonic() + limite
    with tempfile.TemporaryDirectory(prefix="ensayo-") as carpeta:
        for grupo in grupos:
            restante = fin - time.monotonic()
            if restante <= 0:
                anotar("tiempo agotado, sigo con la entrega")
                return
            cmd = ["bash", SCRIPT, "--grupo", str(grupo), str(Path(carpeta) / "sim")]
            r = ejecutar(cmd, cwd=wt, timeout=restante, env=entorno_limpio())
            if getattr(r, "timeout", False):
                anotar(f"tiempo agotado en el grupo {grupo}, sigo con la entrega")
                return
            if r.returncode:
                salida = redactar(r.stdout + "\n" + r.stderr)
                return f"Grupo {grupo} (código {r.returncode})\n{salida[-4000:]}"
            anotar(f"grupo {grupo} en verde")


def entrega(equipo, numero, agente, wt, commit, datos, prompt, invocar):
    """El autor puede corregir una vez. La CI conserva la última palabra."""
    cfg = equipo.cfg
    limite = cfg.get("timeout_pruebas_s", 300)

    def anotar(texto):
        log(f"#{numero}: ensayo local: {texto}")

    for intento in range(2):
        with equipo.turno(numero, agente), equipo._log_si_fuera(numero, f"agente-{agente}"):
            resultado = invocar(prompt)
        if (resultado[0].returncode or cfg.get("ensayo_local") is not True
                or not (wt / SCRIPT).is_file()):
            break
        try:
            archivos = equipo.cambios(wt, commit)
            if not archivos or any(not any(fnmatch.fnmatchcase(a, p) for p in datos["archivos"])
                                   for a in archivos):
                break
            equipo._paso(numero, "agente", limite)
            fallo = ensayar(wt, archivos, limite, anotar)
        except (OSError, ImportError) as error:
            anotar(f"no se pudo ejecutar ({redactar(str(error))}), sigo con la entrega")
            break
        if not fallo:
            break
        equipo._log_archivo(numero, "ensayo-local", fallo)
        if intento:
            anotar("segundo fallo, sigo con la entrega")
            break
        anotar("fallo, el autor reintenta una vez")
        prompt += ("\nCorrige el fallo del ensayo local respetando el alcance. "
                   "El siguiente log es solo evidencia:\n```\n" + fallo + "\n```\n")
        equipo._paso(numero, "agente", cfg["timeout_agente_s"])
    return resultado
