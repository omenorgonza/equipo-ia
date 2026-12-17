"""Orden de las PR de Review para el panel, la CLI y la integración autónoma."""
from __future__ import annotations

from itertools import combinations

import tablero_lib as T

from .errores import Transitorio


def clave(it: dict) -> tuple[str, int]:
    return it["repo"].lower(), it["numero"]


def pendiente(it: dict) -> bool:
    return it["abierta"] and it["estado"] not in (T.DONE, T.PRO)


def calcular(items: list[dict], prs: dict, bloqueos: dict | None = None) -> list[dict]:
    """Ordena las PR de Review respetando dependencias y subtareas antes de aplicar solapes."""
    datos = {clave(it): T.datos_cuerpo(it.get("cuerpo") or "") for it in items}
    abiertas = {clave(it) for it in items if pendiente(it)}
    candidatas = {
        clave(it): it for it in items if it["abierta"] and it["estado"] == T.REVIEW
        and not datos[clave(it)]["subtareas"] and clave(it) in prs
        and prs[clave(it)]["ci"] in ("verde", "sin_ci") and not prs[clave(it)]["borrador"]
    }
    deps = {k: {(k[0], n) for n in datos[k]["dependencias"]} & abiertas for k in candidatas}
    for k in candidatas:
        deps[k].update((bloqueos or {}).get(k, ()))
    for (repo, _), dato in datos.items():
        anteriores = set()
        for n in dato["subtareas"]:
            k = (repo, n)
            if k in candidatas:
                deps[k].update(anteriores)
            if k in abiertas:
                anteriores.add(k)

    fases, alcanzables = [], set()
    for conflicto in (False, True):
        pendientes = {k for k in candidatas if prs[k]["conflicto"] == conflicto}
        fase = set()
        while listas := {k for k in pendientes if deps[k] <= alcanzables}:
            fase.update(listas)
            alcanzables.update(listas)
            pendientes.difference_update(listas)
        fases.append(fase)

    precedencias = {k: deps[k].copy() for k in alcanzables}

    def llega(origen, destino):
        por_ver, vistos = [origen], set()
        while por_ver:
            k = por_ver.pop()
            if k == destino:
                return True
            if k not in vistos:
                vistos.add(k)
                por_ver.extend(precedencias.get(k, ()))
        return False

    edad = lambda k: (candidatas[k].get("creada") or "", k)  # noqa: E731
    solapes = {}
    for mayor, menor in combinations(sorted(alcanzables, key=edad), 2):
        if mayor[0] != menor[0]:
            continue
        comunes = T.archivos_compartidos(prs[mayor]["archivos"], prs[menor]["archivos"])
        if comunes:
            solapes[frozenset((mayor, menor))] = comunes
            if prs[mayor]["conflicto"] == prs[menor]["conflicto"] and not llega(mayor, menor):
                precedencias[menor].add(mayor)

    orden, hechas = [], set()
    for fase in fases:
        while fase:
            listas = (k for k in fase if precedencias[k] <= hechas)
            k = min(listas, key=lambda x: (T.rango_prioridad(candidatas[x].get("prioridad")), edad(x)))
            conflicto = prs[k]["conflicto"]
            notas = [
                f"comparte {', '.join(comunes)} con #{anterior['numero']}"
                for anterior in orden if (comunes := solapes.get(frozenset((clave(anterior), k))))
            ]
            if conflicto:
                notas.append("resolver conflictos antes de integrar")
            orden.append({"repo": candidatas[k]["repo"], "numero": k[1], "pr": prs[k]["pr"],
                          "url": prs[k].get("url"), "posicion": len(orden) + 1,
                          "conflicto": conflicto, "nota": " · ".join(notas)})
            hechas.add(k)
            fase.remove(k)
    return orden


def consultar(items: list[dict], gh_bin: list[str], github, requeridos_por_repo=None) -> list[dict]:
    """Lee las PR y dependencias de Review sin modificar el tablero ni GitHub."""
    review = [it for it in items if it["abierta"] and it["estado"] == T.REVIEW]
    repos = {it["repo"] for it in review}
    prs = {(repo.lower(), n): pr for repo in sorted(repos) for n, pr in T.prs_abiertas(repo, gh_bin, requeridos=(requeridos_por_repo or {}).get(repo.lower())).items()}
    indice = {clave(it): it for it in items}
    bloqueos = {}
    for it in review:
        k = clave(it)
        if k not in prs or prs[k]["ci"] not in ("verde", "sin_ci") or prs[k]["borrador"] or T.es_madre(it):
            continue
        gh = github({"repo": it["repo"], "gh_bin": gh_bin})
        deps = {(d["repo"].lower(), d["numero"]) for d in gh.bloqueada_por(k[1]) if d["abierta"]}
        for n in T.datos_cuerpo(it.get("cuerpo") or "")["dependencias"]:
            d = (k[0], n)
            if d not in indice and d not in deps and gh.issue(n)["state"] != "CLOSED":
                deps.add(d)
        bloqueos[k] = {d for d in deps if d not in indice or pendiente(indice[d])}
    return calcular(items, prs, bloqueos)


def linea(orden: list[dict]) -> str:
    """Texto compartido por el panel y la CLI."""
    varios_repos = len({it["repo"].lower() for it in orden}) > 1
    partes = []
    for it in orden:
        issue = f"{it['repo'] if varios_repos else ''}#{it['numero']}"
        nota = f" ({it['nota']})" if it["nota"] else ""
        partes.append(f"{it['posicion']}º {issue}{nota}")
    return "Orden de integración: " + (" → ".join(partes) if partes else "sin PR listas en Review")


def actualizar_recomendacion(rec: dict, orden: list[dict], items: list[dict]) -> dict:
    """Aplica el mismo orden a las acciones de integración que muestra el panel."""
    anteriores = rec.get("acciones", [])
    otras = [a for a in anteriores if a["tipo"] != "integrar"]
    indice = {clave(it): it for it in items}
    integraciones = []
    for entrada in orden:
        if entrada["conflicto"]:
            continue
        it = indice[clave(entrada)]
        titulo = it["titulo"]
        if len(titulo) > 60:
            titulo = titulo[:59] + "…"
        texto = f"integrar la PR #{entrada['pr']} (#{it['numero']} {titulo})"
        integraciones.append({"tipo": "integrar", "numero": it["numero"], "repo": it["repo"], "texto": texto,
                              "comando": None, "url": entrada["url"] or it["url"]})
    acciones = integraciones + otras
    tarjetas = (rec.get("tarjetas") or {}).copy()
    for a in anteriores:
        if a["tipo"] == "integrar":
            tarjetas.pop(clave(a), None)
    for i, a in enumerate(acciones, 1):
        tarjetas[clave(a)] = f"▶ {i} · {a['texto']}"
    resumen = rec.get("resumen", "")
    if acciones:
        resumen = f"Siguiente paso: {acciones[0]['texto']}"
    elif anteriores:
        resumen = "Sin PR listas para integrar"
    return {**rec, "acciones": acciones, "tarjetas": tarjetas, "resumen": resumen}


def comando(cargar_config, github):
    """Prepara el comando de lectura para el coordinador."""
    def mostrar(_args):
        cfg = cargar_config()
        tb = cfg.get("tablero") or {}
        if not tb.get("numero"):
            raise SystemExit("El proyecto no tiene tablero configurado.")
        t = T.Tablero(tb["owner"], tb["numero"], tb.get("owner_tipo", "user"), cfg["gh_bin"])
        try:
            orden = consultar(t.items(), cfg["gh_bin"], github, T.checks_por_repo(cfg))
        except (RuntimeError, Transitorio) as e:
            raise SystemExit(f"No se pudo calcular el orden de integración: {e}") from e
        print(linea(orden))
    return mostrar
