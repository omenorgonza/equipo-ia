"""Ensayo rápido opcional antes de verificar la entrega del autor."""

import fnmatch
import json
import sys
import tempfile
import time
from pathlib import Path

from . import sistema
from .sistema import ejecutar, entorno_limpio, log, redactar

SCRIPT = "pruebas-dobles/ensayo_completo.sh"


def ensayar(wt, archivos, limite, anotar, max_grupos=3):
    """Devuelve el extracto del primer fallo. El presupuesto cubre todos los grupos."""
    if type(max_grupos) is not int:
        raise ValueError("ensayo_local_max_grupos debe ser un entero")
    fin = time.monotonic() + limite
    with tempfile.TemporaryDirectory(prefix="ensayo-") as carpeta:
        salida = Path(carpeta) / "grupos"
        cmd = [sys.executable, "herramientas/grupos_afectados.py", "--salida-github", str(salida), "-"]
        seleccion = sistema.ejecutar(cmd, cwd=wt, timeout=limite, env=entorno_limpio(),
                                     stdin_text="\n".join(archivos))
        if seleccion.returncode:
            motivo = "tiempo agotado" if getattr(seleccion, "timeout", False) else "error del selector"
            anotar(f"{motivo} al elegir grupos, sigo con la entrega")
            return
        campos = dict(linea.split("=", 1) for linea in salida.read_text(encoding="utf-8").splitlines())
        grupos = json.loads(campos.get("grupos", ""))
        if not isinstance(grupos, list) or not all(type(g) is int for g in grupos):
            raise ValueError("lista de grupos inválida")
        cubre_todos = grupos and json.loads(campos.get("saltados", "null")) == []
        if cubre_todos or len(grupos) > max_grupos:
            # Solo el informe del selector distingue TODOS de la unión de grupos concretos.
            motivo = "1 grupo" if len(grupos) == 1 else f"{len(grupos)} grupos"
            if cubre_todos and any(linea.rpartition(" → ")[2].startswith("todos (")
                                   for linea in seleccion.stdout.splitlines()):
                motivo = f"todos los grupos ({len(grupos)})"
            elif len(grupos) > max_grupos:
                motivo += f" (máximo {max_grupos})"
            else:
                motivo += " (ensayo completo)"
            anotar(f"omitido por afectar a {motivo}, decide la CI")
            return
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
            actual = invocar(prompt)
        if intento and actual[0].returncode:
            anotar(f"falló el reintento del autor (código {actual[0].returncode}), conservo la primera entrega")
            return resultado
        resultado = actual
        if (resultado[0].returncode or cfg.get("ensayo_local") is not True
                or not (wt / SCRIPT).is_file()):
            break
        try:
            archivos = equipo.cambios(wt, commit)
            if "AGENTS.md" in archivos:
                from coordinador import quitar_estandares

                quitar_estandares(cfg, wt)
                archivos = equipo.cambios(wt, commit)
            fuera = [a for a in archivos if not any(fnmatch.fnmatchcase(a, p) for p in datos["archivos"])]
            if fuera:
                anotar(f"omitido por cambios fuera de alcance: {redactar(', '.join(fuera))}")
                break
            if not archivos:
                break
            equipo._paso(numero, "agente", limite)
            fallo = ensayar(wt, archivos, limite, anotar, cfg.get("ensayo_local_max_grupos", 3))
        except (OSError, ImportError, ValueError) as error:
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
