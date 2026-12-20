"""Métricas locales de coordinación a partir del registro y del log de vigilancia."""

import argparse
import ast
import json
import re
import shutil
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from iateam.autonomo import REANUDADAS


def _ciclos(ruta):
    """Fecha todo el histórico antes de elegir la primera revisión de cada tarjeta."""
    eventos = defaultdict(lambda: {"automaticas": Counter()})
    detalles = defaultdict(set)  # reanudación y bloqueo anunciados en el log y aún sin resumen de ciclo

    def detalle(n, clave, dia):
        # Por ciclo, cada tarjeta se reanuda y se bloquea como mucho una vez, y en ese orden:
        # si no, ha empezado otro ciclo aunque no haya escrito resumen.
        vistos = detalles[n]
        if clave in vistos or (clave == "reanudadas_solas" and vistos):
            vistos.clear()
        vistos.add(clave)
        anotar(n, clave, dia)

    def anotar(n, clave, dia):
        marcas = eventos[n]
        if marcas.get("revision"):
            return
        if clave == "reanudadas_solas":
            marcas["automaticas"][dia] += 1
            marcas["bloqueada"] = 0
        elif clave == "bloqueada":
            if marcas.get("bloqueada"):
                marcas["sin_origen"] = 1
            marcas[clave] = 1
        else:
            marcas[clave] = dia

    lineas = ruta.read_text(encoding="utf-8", errors="replace").splitlines()
    for dia, linea in reversed(list(_fechadas(lineas, date.fromtimestamp(ruta.stat().st_mtime)))):
        if not dia:
            continue
        marca = _FECHA.match(linea)
        texto = re.sub(r"^\[?[ T]?\d{2}:\d{2}:\d{2}Z?", "", linea[marca.end() if marca else 0:]).lstrip("] ")
        if texto.startswith("Ciclo: "):
            try:
                ciclo = ast.literal_eval(texto[7:])
            except (ValueError, SyntaxError, RecursionError):
                continue
            if not isinstance(ciclo, dict):
                continue
            listas = {}
            for clave in ("reanudadas_solas", "ordenes_aplicadas", "bloqueada", "revision"):
                numeros = ciclo.get(clave)
                listas[clave] = [n for n in numeros if type(n) is int] if isinstance(numeros, list) else []
            for n, vistos in detalles.items():
                if n not in listas["reanudadas_solas"]:
                    vistos.discard("reanudadas_solas")  # anunciada en un ciclo anterior sin resumen
            for clave, numeros in listas.items():
                for n in numeros:
                    if clave not in detalles.get(n, ()):  # el resumen repite lo ya anunciado en el log
                        anotar(n, clave, dia)
            detalles.clear()
        elif texto.startswith(_CORTES):
            detalles.clear()  # ciclo cortado sin resumen: sus detalles no anulan resúmenes posteriores
        elif manual := re.match(r"#(\d+) marcada como pendiente \(paso completado:", texto):
            anotar(int(manual[1]), "ordenes_aplicadas", dia)  # solo si la salida de `reanudar` va al log
        elif evento := re.match(r"#(\d+): (.*)", texto):
            n, accion = int(evento[1]), evento[2]
            if accion.startswith("Óscar acepta el código") or re.fullmatch("orden desde la issue .* → aplicada", accion):
                anotar(n, "ordenes_aplicadas", dia)
            elif accion == "bloqueo retirado y tarjeta en To Do.":
                anotar(n, "ordenes_aplicadas", dia)
            elif accion.startswith("BLOQUEADA —"):
                detalle(n, "bloqueada", dia)
            elif (accion == "la cuota ya se ha renovado; reanudo la tarea"
                  or re.fullmatch(r".*index\.lock.*; reanudo la tarea", accion)
                  or re.fullmatch(r"los conflictos con .* se resuelven con un merge limpio; hecho y subido.*", accion)
                  or re.fullmatch(r"desatascador: .*; tarea reanudada", accion)):
                detalle(n, "reanudadas_solas", dia)
    return eventos


def _actividad(ruta: Path, periodo) -> str:
    """Cruza entradas a revisión con desbloqueos hasta el día de llegada."""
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
                filas = con.execute("SELECT repo, issue, fecha FROM actividad_diaria "
                                    "WHERE tipo = 'Desbloqueado'").fetchall()
                repos = con.execute("SELECT DISTINCT repo, issue FROM tareas").fetchall()
        eventos = _ciclos(ruta.parent / "vigilar.log")
    except (OSError, sqlite3.Error):
        return "sin datos"
    nivel_1 = _nivel_1(ruta.parent / REANUDADAS)
    # actividad_diaria guarda como mucho un «Desbloqueado» por tarjeta y día: basta con los días.
    pausas, propietarios = defaultdict(set), defaultdict(set)
    for repo, n in repos:
        propietarios[n].add(repo)
    for repo, n, fecha in filas:
        propietarios[n].add(repo)
        try:
            pausas[n].add(date.fromisoformat(fecha).isoformat())
        except (ValueError, TypeError):
            pausas[n].add("")
    total = desconocidas = libres = 0
    for n, marcas in eventos.items():
        llegada = marcas.get("revision")
        if not llegada or (periodo and not periodo[0] <= llegada <= periodo[1]):
            continue
        total += 1
        if marcas.get("ordenes_aplicadas"):
            continue
        sin_cubrir = [d for d in pausas[n] if d <= llegada and not marcas["automaticas"][d]]
        sin_pareja = marcas.get("sin_origen") or marcas.get("bloqueada")
        if len(propietarios[n]) != 1:
            desconocidas += 1
        elif not sin_cubrir and not sin_pareja:
            libres += 1
        # Un bloqueo sin reanudación en el log y un desbloqueo en un día sin automáticas: reanudación manual
        # (la del panel no llega al log), salvo que la gestión automática la reanudara sin anotarlo.
        elif not (sin_pareja and sin_cubrir and all(sin_cubrir)) or n in nivel_1:
            desconocidas += 1
    if not total:
        return "sin datos"
    muestra = " · datos insuficientes" if total < 5 else ""
    return f"{libres} de {total} en revisión (origen desconocido: {desconocidas}){muestra}"


def _firma(*rutas):
    firmas = []
    for ruta in rutas:
        if ruta.exists():
            info = ruta.stat()
            firmas.append((ruta, info.st_size, info.st_mtime_ns))
    return firmas


def _nivel_1(ruta):
    """Tarjetas que la gestión automática reanudó con la opción recomendada (no queda en el log)."""
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {int(k[6:]) for k, v in (datos if isinstance(datos, dict) else {}).items()
            if re.fullmatch(r"tarea:\d+", k) and isinstance(v, dict) and v.get("vueltas")}


_CORTES = ("Vigilando ", "Interrumpido por el usuario.", "Coordinador detenido.", "Error de red consultando la cola")
_FECHA = re.compile(r"^\[?(\d{4}-\d{2}-\d{2})(?=[ T\]])")
_HORA = re.compile(r"^\[((?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d)\]")
_ROTA = re.compile(r"^\[\d{1,2}:\d{2}:\d{2}\]")  # marca de reloj imposible: esa línea no se rellena
DESORDEN_S = 3600  # un salto atrás del reloj de hasta una hora es desorden entre procesos, no una medianoche


def _segundos(hora):
    h, m, s = map(int, hora.split(":"))
    return h * 3600 + m * 60 + s


def _fechadas(lineas, dia):
    """Retrocede desde la última modificación y detecta medianoches por el reloj."""
    pares, hora = [], None
    for linea in reversed(lineas):
        marca = _FECHA.match(linea)
        reloj = _HORA.match("[" + linea[marca.end() + 1:] if marca else linea)
        if marca:
            try:
                dia = date.fromisoformat(marca[1])
            except ValueError:
                pares.append((None, linea))
                continue
        elif not reloj:
            pares.append((None, linea))
            continue
        elif hora and _segundos(reloj[1]) - _segundos(hora) > DESORDEN_S:
            dia -= timedelta(days=1)
        hora = reloj[1] if reloj else None
        pares.append((dia.isoformat(), linea))
    # Una línea sin marca entre dos marcas del mismo día (salida de varias líneas) es de ese día.
    antes, previa = [None] * len(pares), None
    for i in range(len(pares) - 1, -1, -1):
        antes[i] = previa
        previa = pares[i][0] or previa
    despues = None
    for i, (fecha, linea) in enumerate(pares):
        if fecha:
            despues = fecha
        elif linea.strip() and despues == antes[i] and not (_ROTA.match(linea) or _FECHA.match(linea)):
            fecha = despues
        yield fecha, linea


def _filtrar_periodo(lineas, periodo, dia):
    sin_fecha, seleccion = 0, []
    for fecha, linea in _fechadas(lineas, dia):
        if not fecha:
            sin_fecha += bool(linea.strip())  # las líneas en blanco no son datos perdidos
        elif periodo[0] <= fecha <= periodo[1]:
            seleccion.append(linea)
    return reversed(seleccion), sin_fecha


def _leer(ruta, periodo):
    """Filtra una sola vez para que todos los indicadores usen las mismas líneas."""
    try:
        log = ruta.read_text(encoding="utf-8", errors="replace")
        lineas, sin_fecha = log.splitlines(), 0
        if periodo:
            lineas, sin_fecha = _filtrar_periodo(lineas, periodo, date.fromtimestamp(ruta.stat().st_mtime))
    except OSError:
        return None, 0
    eventos = []
    for linea in lineas:
        marca = _FECHA.match(linea)
        if marca:
            linea = re.sub(r"^[ T]?\d{2}:\d{2}:\d{2}(?:Z)?", "", linea[marca.end():]).lstrip("] ")
        if evento := re.match(r"(?:\[\d\d:\d\d:\d\d\] )?#(\d+): (.*)", linea):
            eventos.append((int(evento[1]), evento[2]))
    return eventos if log else None, sin_fecha


def _eventos(eventos, autores, revisores):
    """Agrupa los mensajes del coordinador sin contar cada consulta de una espera."""
    causas, esperas, relevos = Counter(), Counter(), Counter()
    if eventos is None:
        return ("sin datos",) * 3
    for _, texto in eventos:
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
    return tuple(", ".join(f"{k} ({v})" for k, v in sorted(c.items())) or "0"
                 for c in (causas, esperas, relevos))


MUESTRA_MINIMA = 5  # tareas por agente (o del equipo) para concluir algo distinto de «más datos»
CI_ESTADOS = {"rojo": "CI en rojo", "verde": "CI en verde", "sustituida": "CI cancelada y sustituida en verde",
              "relanzada": "CI relanzada en verde sin constancia de cancelación",
              "pendiente": "CI pendiente"}  # último desenlace; «rojo» incluye los rojos ya arreglados
CANCELADA = re.compile(r"ejecución \d+ de la CI cancelada\b")  # única prueba de cancelación que se acepta
ATASCOS = (("PR con conflictos", "conflicto entre tareas"), ("Revisión entre agentes", "revisión sin acuerdo"))


def _evidencias(eventos) -> dict:
    """Separa por tarea los fallos propios del autor, los atascos entre roles y el desenlace de la CI."""
    tareas, propios, actual, rojo = defaultdict(set), defaultdict(Counter), {}, {}
    atascos, ci, relanzada, cancelada, rojas = defaultdict(set), {}, set(), set(), set()
    for n, texto in eventos or ():
        if quien := re.match(r"invocando agente '([^']+)'", texto):
            actual[n] = quien[1]
            tareas[quien[1]].add(n)
        elif fallo := re.match(r"'([^']+)' falló (?:\((.+)\); intento|\d+ (?:vez|veces); escala)", texto):
            propios[fallo[1]][(n, fallo[2] or "escalado por fallos")] += 1
            tareas[fallo[1]].add(n)
        elif texto.startswith("BLOQUEADA — CI en rojo"):
            ci[n] = "rojo"
            rojas.add(n)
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
    for n, autor in rojo.items():  # contra el autor, solo el rojo que sigue siendo el último desenlace
        if ci.get(n) == "rojo":
            propios[autor][(n, "CI en rojo")] += 1
    estados = {e: {n for n, v in ci.items() if v == e} for e in CI_ESTADOS}
    return {"tareas": tareas, "propios": propios, "atascos": atascos, "ci": {**estados, "rojo": rojas}}


def _veredicto(tareas: int, con_fallo: int) -> str:
    """Regla única: con poca muestra nunca se sugiere sustituir al agente."""
    if tareas < MUESTRA_MINIMA:
        return "recopilar más datos"
    tasa = con_fallo / tareas
    return "probar sustituto" if tasa >= 0.5 else "ajustar" if tasa >= 0.2 else "mantener"


def _conclusiones(eventos) -> list[str]:
    """Una conclusión del equipo y una por autor, cada una con la evidencia que la sostiene."""
    ev = _evidencias(eventos)
    bloqueadas = set().union(*ev["atascos"].values())
    total = len(bloqueadas.union(*ev["tareas"].values(), *ev["ci"].values()))
    atascos = ", ".join(f"{k} {_nums(v)}" for k, v in sorted(ev["atascos"].items())) or "ninguno"
    ci = ", ".join(f"{texto} {_nums(ev['ci'][e])}" for e, texto in CI_ESTADOS.items())
    ajustar = len(bloqueadas) >= 2 and len(bloqueadas) / total >= 0.2
    equipo = ("recopilar más datos" if total < MUESTRA_MINIMA
              else "ajustar la coordinación" if ajustar else "mantener la coordinación")
    salida = [f"Equipo: {equipo} — {total} tareas en el log; atascos entre roles: {atascos}; {ci}"]
    for agente in sorted(ev["tareas"]):
        propios = ev["propios"][agente]
        fallidas = {n for n, _ in propios}
        causas = Counter(causa for _, causa in propios.elements())
        detalle = ", ".join(f"{c} ×{v}" for c, v in sorted(causas.items())) or "sin fallos propios"
        ajenas = len(ev["tareas"][agente] & bloqueadas)
        salida.append(f"{agente}: {_veredicto(len(ev['tareas'][agente]), len(fallidas))} — "
                      f"{len(fallidas)} de {len(ev['tareas'][agente])} tareas con fallo propio ({detalle}); "
                      f"{ajenas} con atasco entre roles, que no cuentan en su contra")
    return salida


def _nums(issues) -> str:
    ejemplos = ", ".join(f"#{n}" for n in sorted(issues)[:5])
    return f"({len(issues)} en total: {ejemplos})" if issues else "(0)"


def _periodo(dias):
    if dias is None:
        return ()
    hoy = date.today()
    if not 1 <= dias <= hoy.toordinal():
        raise ValueError("--dias debe ser positivo y estar dentro del calendario")
    return (hoy - timedelta(days=dias - 1)).isoformat(), hoy.isoformat()


def conclusiones(estado: Path, dias=None) -> list[str]:
    return _conclusiones(_leer(estado / "vigilar.log", _periodo(dias))[0])


def evaluacion(estado: Path, dias=None) -> dict:
    """Devuelve los indicadores disponibles sin arrancar el coordinador."""
    autores, revisores = defaultdict(Counter), Counter()
    periodo = _periodo(dias)
    eventos, sin_fecha = _leer(estado / "vigilar.log", periodo)
    reintentos, esperas, relevos = _eventos(eventos, autores, revisores)
    equipo = "\n".join((
        f"Sin intervención humana: {_actividad(estado / 'registro.db', periodo)}",
        f"Reintentos por causa: {reintentos}",
        f"Esperas: {esperas}",
        f"Relevos: {relevos}",
        "Conclusiones (solo sugerencias, no cambian nada):",
        *(f"- {c}" for c in _conclusiones(eventos)),
    ))
    if periodo:
        equipo = f"Periodo: {periodo[0]} a {periodo[1]} · líneas sin fecha: {sin_fecha} (excluidas)\n" + equipo
    return {"equipo": equipo, "autores": dict(autores), "revisores": revisores}


def informe(estado: Path, dias=None) -> str:
    """Informe de equipo para la terminal."""
    return evaluacion(estado, dias)["equipo"]


def comando(estado, argumentos):
    ap = argparse.ArgumentParser(prog="evaluar-equipo")
    ap.add_argument("--dias", type=int, help="últimos N días, incluido hoy")
    opciones = ap.parse_args(argumentos)
    try:
        print(informe(estado, opciones.dias))
    except ValueError as error:
        ap.error(str(error))
