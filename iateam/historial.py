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


MUESTRA_MINIMA = 5  # tareas por agente (o del equipo) para concluir algo distinto de «más datos»
CI_ESTADOS = {"rojo": "CI en rojo", "verde": "CI en verde", "sustituida": "CI cancelada y sustituida en verde",
              "relanzada": "CI relanzada en verde sin constancia de cancelación",
              "pendiente": "CI pendiente"}  # último desenlace de cada tarea en el log
CANCELADA = re.compile(r"ejecución \d+ de la CI cancelada\b")  # única prueba de cancelación que se acepta
ATASCOS = (("PR con conflictos", "conflicto entre tareas"), ("Revisión entre agentes", "revisión sin acuerdo"))


def _evidencias(ruta: Path) -> dict:
    """Separa por tarea los fallos propios del autor, los atascos entre roles y el desenlace de la CI."""
    tareas, propios, actual, rojo = defaultdict(set), defaultdict(Counter), {}, {}
    atascos, ci, relanzada, cancelada = defaultdict(set), {}, set(), set()
    try:
        lineas = ruta.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lineas = []
    for linea in lineas:
        evento = re.match(r"(?:\[\d\d:\d\d:\d\d\] )?#(\d+): (.*)", linea)
        if not evento:
            continue
        n, texto = int(evento[1]), evento[2]
        if quien := re.match(r"invocando agente '([^']+)'", texto):
            actual[n] = quien[1]
            tareas[quien[1]].add(n)
        elif fallo := re.match(r"'([^']+)' falló (?:\((.+)\); intento|\d+ (?:vez|veces); escala)", texto):
            propios[fallo[1]][(n, fallo[2] or "escalado por fallos")] += 1
            tareas[fallo[1]].add(n)
        elif texto.startswith("BLOQUEADA — CI en rojo"):
            ci[n] = "rojo"
            if n in actual:
                rojo[n] = actual[n]
        elif texto.startswith("esperando la CI ("):
            ci[n] = "pendiente"
            relanzada -= {n}
            cancelada -= {n}
        elif texto == "CI en verde":
            # Un relanzamiento no prueba que se cancelara nada: hace falta la línea de la cancelación.
            ci[n] = "sustituida" if n in cancelada else "relanzada" if n in relanzada else "verde"
            relanzada -= {n}
            cancelada -= {n}
        elif CANCELADA.search(texto):
            if ci.get(n) == "pendiente":
                cancelada.add(n)
        elif re.match(r"PR #\d+ con «ensayo:completo»|la rama de la PR tiene commits nuevos", texto):
            if ci.get(n) == "pendiente":  # solo pudo relanzar algo si ya corría una CI anterior
                relanzada.add(n)
        elif texto.startswith("escala de '"):
            atascos["revisión sin acuerdo"].add(n)
        elif texto.startswith("BLOQUEADA — "):
            for prefijo, tipo in ATASCOS:
                if texto[12:].startswith(prefijo):
                    atascos[tipo].add(n)
    for n, autor in rojo.items():  # el rojo solo cuenta si sigue siendo el último desenlace
        if ci.get(n) == "rojo":
            propios[autor][(n, "CI en rojo")] += 1
    return {"tareas": tareas, "propios": propios, "atascos": atascos,
            "ci": {e: {n for n, v in ci.items() if v == e} for e in CI_ESTADOS}}


def _veredicto(tareas: int, con_fallo: int) -> str:
    """Regla única: con poca muestra nunca se sugiere sustituir al agente."""
    if tareas < MUESTRA_MINIMA:
        return "recopilar más datos"
    tasa = con_fallo / tareas
    return "probar sustituto" if tasa >= 0.5 else "ajustar" if tasa >= 0.2 else "mantener"


def conclusiones(estado: Path) -> list[str]:
    """Una conclusión del equipo y una por autor, cada una con la evidencia que la sostiene."""
    ev = _evidencias(estado / "vigilar.log")
    total = len(set().union(*ev["tareas"].values()))
    atascos = ", ".join(f"{k} {_nums(v)}" for k, v in sorted(ev["atascos"].items())) or "ninguno"
    ci = ", ".join(f"{texto} {_nums(ev['ci'][e])}" for e, texto in CI_ESTADOS.items())
    n_atascos = len(set().union(*ev["atascos"].values()))
    equipo = ("recopilar más datos" if total < MUESTRA_MINIMA
              else "ajustar la coordinación" if n_atascos >= 2 else "mantener la coordinación")
    salida = [f"Equipo: {equipo} — {total} tareas en el log; atascos entre roles: {atascos}; {ci}"]
    for agente in sorted(ev["tareas"]):
        propios = ev["propios"][agente]
        fallidas = {n for n, _ in propios}
        causas = Counter(causa for _, causa in propios.elements())
        detalle = ", ".join(f"{c} ×{v}" for c, v in sorted(causas.items())) or "sin fallos propios"
        ajenas = len(ev["tareas"][agente] & set().union(*ev["atascos"].values()))
        salida.append(f"{agente}: {_veredicto(len(ev['tareas'][agente]), len(fallidas))} — "
                      f"{len(fallidas)} de {len(ev['tareas'][agente])} tareas con fallo propio ({detalle}); "
                      f"{ajenas} con atasco entre roles, que no cuentan en su contra")
    return salida


def _nums(issues) -> str:
    return "(" + ", ".join(f"#{n}" for n in sorted(issues)) + ")" if issues else "(0)"


def evaluacion(estado: Path) -> dict:
    """Devuelve los indicadores disponibles sin arrancar el coordinador."""
    autores, revisores = defaultdict(Counter), Counter()
    reintentos, esperas, relevos = _eventos(estado / "vigilar.log", autores, revisores)
    equipo = "\n".join((
        f"Sin intervención (estimación sin desbloqueos): {_actividad(estado / 'registro.db')}",
        f"Reintentos por causa: {reintentos}",
        f"Esperas: {esperas}",
        f"Relevos: {relevos}",
        "Conclusiones (solo sugerencias, no cambian nada):",
        *(f"- {c}" for c in conclusiones(estado)),
    ))
    return {"equipo": equipo, "autores": dict(autores), "revisores": revisores}


def informe(estado: Path) -> str:
    """Informe de equipo para la terminal."""
    return evaluacion(estado)["equipo"]
