"""Métricas locales de coordinación a partir del registro y del log de vigilancia."""

import re
import shutil
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory


def _actividad(ruta: Path) -> str:
    """Cuenta integraciones únicas sin desbloqueos registrados, incluso con varios repos."""
    if not ruta.is_file():
        return "sin datos"
    try:
        # SQLite puede crear -shm incluso en modo ro. Solo abrimos una copia privada.
        with TemporaryDirectory() as carpeta:
            copia = Path(carpeta) / ruta.name
            wal = ruta.with_name(ruta.name + "-wal")
            antes = _firma(ruta, wal)
            shutil.copyfile(ruta, copia)
            if wal.exists():
                shutil.copyfile(wal, copia.with_name(wal.name))
            if antes != _firma(ruta, wal):
                return "sin datos (registro en actualización)"
            with closing(sqlite3.connect(copia.as_uri() + "?mode=ro", uri=True)) as con:
                filas = con.execute("""
                    SELECT repo, issue, MAX(tipo = 'Desbloqueado')
                    FROM actividad_diaria GROUP BY repo, issue HAVING MAX(tipo = 'Integrado')
                """).fetchall()
    except (OSError, sqlite3.Error):
        return "sin datos"
    total = len(filas)
    if total < 5:
        return f"datos insuficientes ({total} integradas)"
    return f"{sum(1 for _, _, pausa in filas if not pausa)} de {total}"


def _firma(*rutas):
    firmas = []
    for ruta in rutas:
        if ruta.exists():
            info = ruta.stat()
            firmas.append((ruta, info.st_size, info.st_mtime_ns))
    return firmas


def _eventos(ruta: Path, autores, revisores):
    """Agrupa los mensajes del coordinador sin contar cada consulta de una espera."""
    causas, esperas, relevos = Counter(), Counter(), Counter()
    try:
        if not ruta.stat().st_size:
            return ("sin datos",) * 3
        with ruta.open(encoding="utf-8", errors="replace") as log:
            for linea in log:
                evento = re.match(r"(?:\[\d\d:\d\d:\d\d\] )?#\d+: (.*)", linea)
                if not evento:
                    continue
                texto = evento[1]
                fallo = re.match(r"'([^']+)' falló \((.+)\); intento \d+/\d+", texto)
                if fallo:
                    causas[fallo[2]] += 1
                    autores[fallo[1]]["reintentos"] += 1
                elif texto.startswith("error transitorio de red; reintento en "):
                    causas["red"] += 1
                elif texto.startswith("esperando la CI ("):
                    esperas["CI"] += 1
                elif texto.startswith("sin cuota; la reanudo") or "vuelve a To Do (sin Bloqueo)" in texto:
                    esperas["cuota"] += 1
                elif origen := re.match(r"'([^']+)' falló \d+ (?:vez|veces); escala ", texto):
                    relevos["fallos"] += 1
                    autores[origen[1]]["relevos"] += 1
                elif texto.startswith("escala de '"):
                    relevos["revisión"] += 1
                elif texto.startswith("los archivos suman ") and "; salta a " in texto:
                    relevos["tamaño"] += 1
                elif revision := re.match(r"revisión \d+ \((.+?)\): \d+ hallazgo", texto):
                    revisores[revision[1]] += 1
                if texto.startswith(("escala de '", "los archivos suman ")):
                    origen = re.search(r"de '([^']+)'(?: al senior|; salta a )", texto)
                    if origen:
                        autores[origen[1]]["relevos"] += 1
    except OSError:
        return ("sin datos",) * 3
    return tuple(", ".join(f"{k} ({v})" for k, v in sorted(c.items())) or "0"
                 for c in (causas, esperas, relevos))


def evaluacion(estado: Path) -> dict:
    """Devuelve los indicadores disponibles sin arrancar el coordinador."""
    autores, revisores = defaultdict(Counter), Counter()
    reintentos, esperas, relevos = _eventos(estado / "vigilar.log", autores, revisores)
    equipo = "\n".join((
        f"Sin intervención (estimación sin desbloqueos): {_actividad(estado / 'registro.db')}",
        f"Reintentos por causa: {reintentos}",
        f"Esperas: {esperas}",
        f"Relevos: {relevos}",
    ))
    return {"equipo": equipo, "autores": dict(autores), "revisores": revisores}


def informe(estado: Path) -> str:
    """Informe de equipo para la terminal."""
    return evaluacion(estado)["equipo"]
