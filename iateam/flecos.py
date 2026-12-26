"""Tarjetas de hallazgos menores de revisiones aprobadas."""

import datetime as dt
import fnmatch
import json
from threading import Lock
from urllib.parse import quote

from .errores import Transitorio, es_prueba
from .verificacion import ruta_hallazgo as _ruta_hallazgo

_cerrojo = Lock()


def semana_actual():
    anio, semana, _ = dt.date.today().isocalendar()
    return f"{anio}-W{semana:02d}"


def publicar(gh, config, numero, titulo, etiqueta, cuerpo):
    """Devuelve el número de tarjeta y si hay que añadirla al tablero."""
    if config.get("agrupar") != "semana":
        return gh.crear_issue(titulo, etiqueta, cuerpo), True

    semana = semana_actual()
    nombre = f"Flecos de la semana {semana}"
    marca = f"<!-- flecos:{semana} -->"
    with _cerrojo:
        salida = gh.run("issue", "list", "--repo", gh.repo, "--state", "all", "--author", "@me",
                        "--limit", "1000", "--json", "number,title,body")
        hija = next((i["number"] for i in json.loads(salida)
                     if i["title"] == nombre and marca in (i["body"] or "")), None)
        nueva = hija is None
        if nueva:
            hija = gh.crear_issue(nombre, "", marca + "\nHallazgos menores agrupados por tarea en los comentarios. "
                                  "Óscar decide cuáles pasan a una tarea de desarrollo.")
        origen = f"<!-- flecos:tarea:{numero} -->"
        if nueva or not any(c["cuerpo"].startswith(origen) for c in gh.comentarios(hija)):
            gh.comentar(hija, origen + "\n" + cuerpo)
        return hija, nueva


def _base_flecos(gh, base, destino):
    """Respeta el destino explícito y sigue las PR abiertas de la pila hasta main."""
    if destino or not base or base == "main":
        return destino or "main", ""
    try:
        remoto = gh.run("api", f"repos/{gh.repo}/branches/{quote(base, safe='')}", comprobar=False)
        if remoto and json.loads(remoto).get("name") == base:
            pendientes, vistas = {base}, set()
            while pendientes:
                rama = pendientes.pop()
                vistas.add(rama)
                salida = gh.run("pr", "list", "--repo", gh.repo, "--head", rama, "--state", "open",
                                "--json", "baseRefName,isCrossRepository")
                for pr in json.loads(salida):
                    if pr["isCrossRepository"]:
                        continue
                    siguiente = pr["baseRefName"]
                    if siguiente == "main":
                        return base, ""
                    if siguiente not in vistas:
                        pendientes.add(siguiente)
    except (RuntimeError, ValueError, Transitorio):
        pass
    return "main", f"\n\nSe usa `main` porque no se confirmó una ruta de PR abiertas desde `{base}` hasta `main`."


def contenido(numero, titulo, datos, f, autor, menores, publicable, _corto, gh, pruebas_patrones=()):
    """Prepara el cuerpo de la tarjeta individual o del comentario semanal."""
    base, aviso = _base_flecos(gh, f["rama_base"], datos.get("rama_destino"))
    archivos = list(dict.fromkeys(_ruta_hallazgo(h["archivo"]) for h in menores
                                  if any(fnmatch.fnmatchcase(_ruta_hallazgo(h["archivo"]), p) for p in datos["archivos"])))

    pruebas = [p for p in datos["archivos"] if es_prueba(p)]
    if not pruebas and isinstance(pruebas_patrones, list):
        pruebas = [p.strip() for p in pruebas_patrones if isinstance(p, str) and p.strip()]
    archivos = list(dict.fromkeys((archivos or datos["archivos"]) + pruebas))

    def armar(largo_detalle: int, largo_criterio: int, largo_ruta: int) -> str:
        """Incluye todos los menores. Con largo_criterio cero, un único criterio remite a la lista."""
        lista = []
        for h in menores:
            ruta = _corto(publicable(h["archivo"]), largo_ruta).replace("`", "'")
            nota = (" (el revisor lo marcó bloqueante; cuenta como menor por el criterio de revisión)"
                    if h.get("rebajado") else "")
            lista.append(f"- `{ruta}`: {_corto(publicable(h['detalle']), largo_detalle)}{nota}")
        criterios = ("\n".join(f"- Resuelto: `{_corto(publicable(h['archivo']), largo_ruta).replace('`', chr(39))}`: "
                               f"{_corto(publicable(h['detalle']), largo_criterio)}" for h in menores)
                     if largo_criterio else
                     f"- Resueltos (o borrados de la lista por Óscar) los {len(menores)} hallazgos del objetivo.")
        return (f"### Objetivo\n\nFlecos de la revisión entre agentes de #{numero} ({_corto(publicable(titulo), 120)}): "
                f"{len(menores)} hallazgo(s) menor(es) que no bloquearon la PR #{f['pr_numero']}. Óscar decide cuáles "
                "merecen arreglo (borra los que no) antes de pasar la tarjeta a To Do.\n\n" + "\n".join(lista)
                + f"{aviso}\n\n### Agente\n\n{autor}\n\n### Rama base\n\n{base}\n\n### Commit base\n\n_No response_"
                "\n\n### Archivos permitidos\n\n" + "\n".join(archivos)
                + "\n\n### Criterios de aceptación\n\n" + criterios
                + f"\n\n### Comando de prueba\n\n{datos['prueba']}\n\n### Dependencias\n\n#{numero}\n")

    # GitHub admite cuerpos de hasta 65536 caracteres: se acortan los textos, nunca se quitan hallazgos.
    for largos in ((600, 300, 200), (300, 150, 160), (300, 0, 160), (150, 0, 120), (60, 0, 80)):
        cuerpo = armar(*largos)
        if len(cuerpo) <= 60000:
            break
    return cuerpo
