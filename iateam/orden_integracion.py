"""Orden de las PR de Review para el panel, la CLI y la integración autónoma."""
from __future__ import annotations

from itertools import combinations
import re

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
                f"comparte {', '.join(comunes)} con #{anterior['numero']} (PR #{anterior['pr']})"
                for anterior in orden if (comunes := solapes.get(frozenset((clave(anterior), k))))
            ]
            notas.extend(f"depende de #{a['numero']} (PR #{a['pr']})" for a in orden if clave(a) in deps[k])
            if conflicto:
                notas.append("resolver conflictos antes de integrar")
            orden.append({"repo": candidatas[k]["repo"], "numero": k[1], "pr": prs[k]["pr"],
                          "url": prs[k].get("url"), "posicion": len(orden) + 1,
                          "conflicto": conflicto, "nota": " · ".join(notas)})
            hechas.add(k)
            fase.remove(k)
    return orden


def consultar(items: list[dict], gh_bin: list[str], github, *, prs=None, cacheado=None, forzar=False,
              requeridos_por_repo=None, bloqueos=None) -> list[dict]:
    """Lee las PR y dependencias de Review sin modificar el tablero ni GitHub."""
    review = [it for it in items if it["abierta"] and it["estado"] == T.REVIEW]
    if prs is None:
        repos = {it["repo"] for it in review}
        req = requeridos_por_repo or {}
        prs = {(repo.lower(), n): pr for repo in sorted(repos)
               for n, pr in T.prs_abiertas(repo, gh_bin, requeridos=req.get(repo.lower())).items()}
    consultas = {}

    def leer(clave_cache, ttl, fn):
        if clave_cache not in consultas:
            valor = cacheado(clave_cache, ttl, fn, forzar) if cacheado else fn()
            if isinstance(valor, dict) and "error" in valor:
                raise RuntimeError(valor["error"])
            consultas[clave_cache] = valor
        return consultas[clave_cache]

    indice = {clave(it): it for it in items}
    if bloqueos is None:
        bloqueos = {}
    for it in review:
        k = clave(it)
        if k not in prs or prs[k]["ci"] not in ("verde", "sin_ci") or prs[k]["borrador"] or T.es_madre(it):
            continue
        gh = github({"repo": it["repo"], "gh_bin": gh_bin})
        relaciones = leer(f"bloqueo:{it['repo']}#{k[1]}", 120, lambda gh=gh, k=k: gh.bloqueada_por(k[1]))
        deps = {(d["repo"].lower(), d["numero"]) for d in relaciones if d["abierta"]}
        for n in T.datos_cuerpo(it.get("cuerpo") or "")["dependencias"]:
            d = (k[0], n)
            if d not in indice and d not in deps:
                estado = leer(f"orden-issue:{k[0]}#{n}", 300, lambda gh=gh, n=n: gh.issue(n)["state"])
                if estado != "CLOSED":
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


def actualizar_recomendacion(rec: dict, orden: list[dict], items: list[dict],
                              bloqueos=None, prs=None) -> dict:
    """Aplica el mismo orden a las acciones de integración que muestra el panel."""
    anteriores = rec.get("acciones", [])
    otras = [a for a in anteriores if a["tipo"] != "integrar"]
    indice = {clave(it): it for it in items}
    motivos = rec.get("motivos", {}).copy()
    conflictos = {clave(e) for e in orden if e["conflicto"]}
    numeros_pr = {clave(e): e.get("pr") for e in orden}
    integraciones = []
    for entrada in orden:
        k = clave(entrada)
        actual = (prs or {}).get(k, {})
        if (k in conflictos or motivos.get(k) == "tope" or actual.get("conflicto")
                or actual.get("borrador") or actual.get("ci") in ("rojo", "pendiente")):
            continue
        it = indice[k]
        texto = f"integrar la PR #{entrada['pr']} (#{it['numero']} {T.titulo(it)})"
        if entrada.get("nota"):
            texto += " · " + T.resumir_detalles(entrada["nota"].split(" · "))
        integraciones.append({"tipo": "integrar", "pr": entrada["pr"], "numero": it["numero"], "repo": it["repo"],
                              "texto": texto, "comando": None, "url": entrada["url"] or it["url"]})
    acciones = integraciones + otras
    tarjetas = (rec.get("tarjetas") or {}).copy()
    for a in anteriores:
        if a["tipo"] == "integrar":
            k = clave(a)
            referencias = []
            for repo, n in sorted((bloqueos or {}).get(k, ())):
                nombre = f"#{n}" if repo == k[0] else f"{repo}#{n}"
                pr = (prs or {}).get((repo, n))
                referencias.append(f"{nombre} (PR #{pr['pr']})" if pr else nombre)
            actual = (prs or {}).get(k, {})
            numero_pr = actual.get("pr") or numeros_pr.get(k) or a.get("pr")
            pr = f"PR #{numero_pr}" if numero_pr else "PR"
            conflicto = k in conflictos or actual.get("conflicto")
            if conflicto or actual.get("ci") == "rojo":
                tarea = "resolver conflictos" if conflicto else "corregir la CI en rojo"
                tarjetas[k] = f"⏸ {tarea} en la {pr}: reanudar {k[1]} --desde agente"
                motivos[k] = "fallo_real"
            elif actual.get("borrador") or actual.get("ci") == "pendiente":
                tarjetas[k] = f"⏳ {pr} en borrador" if actual.get("borrador") else f"⏳ CI pendiente en la {pr}"
                motivos[k] = "ci_pendiente"
            elif motivos.get(k) == "tope":
                tarjetas[k] = "⏸ tope diario de integraciones alcanzado, espera a mañana"
            elif referencias:
                detalle = T.resumir_detalles(referencias, ", ")
                tarjetas[k] = f"⏸ espera dependencia {detalle} antes de integrar"
                motivos[k] = "dependencia"
            else:
                tarjetas[k] = "⏸ PR pendiente de entrar en el orden de integración"
                motivos[k] = "pr_por_integrar"
    for i, a in enumerate(acciones, 1):
        if a["tipo"] == "integrar":
            motivos[clave(a)] = "pr_por_integrar"
        tarjetas[clave(a)] = f"▶ {i} · {a['texto']}"
    resumen = rec.get("resumen", "")
    if acciones:
        resumen = f"Siguiente paso: {acciones[0]['texto']}"
    elif anteriores:
        resumen = "Sin PR listas para integrar"
    esperas = [e for e in rec.get("esperas", []) if motivos.get(clave(e)) != "pr_por_integrar"]
    return {**rec, "motivos": motivos, "esperas": esperas, "acciones": acciones, "tarjetas": tarjetas, "resumen": resumen}


def dependencias_pendientes(it: dict, indice: dict, github, gh_bin, cacheado, forzar) -> list[dict]:
    """Combina las dependencias del cuerpo y los bloqueos de GitHub que aún impiden empezar."""
    repo, n = it["repo"], it["numero"]
    deps: dict[tuple[str, int], dict] = {}
    for d in T.datos_cuerpo(it.get("cuerpo") or "")["dependencias"]:
        deps[(repo.lower(), d)] = {"repo": repo, "numero": d}

    def leer(k, ttl, fn):
        try:
            return cacheado(k, ttl, fn, forzar) if cacheado else fn()
        except Exception:  # noqa: BLE001 — conserva las dependencias del cuerpo si falla GitHub
            return None

    gh = github({"repo": repo, "gh_bin": gh_bin})
    rel = leer(f"bloqueo:{repo}#{n}", 120, lambda: gh.bloqueada_por(n))
    for r in rel if isinstance(rel, list) else []:
        deps[(r["repo"].lower(), r["numero"])] = r
    pendientes = []
    for clave, d in deps.items():
        otro = indice.get(clave)
        if otro:
            estado, abierta, url = otro["estado"], otro["abierta"], otro["url"]
        elif "abierta" in d:
            estado, abierta, url = None, d["abierta"], d["url"]
        else:
            st = leer(f"estado-issue:{d['repo']}#{d['numero']}", 300, lambda d=d: gh.issue(d["numero"]))
            st = st if isinstance(st, dict) else {}
            estado, abierta = None, st.get("state") != "CLOSED"
            url = st.get("url") or f"https://github.com/{d['repo']}/issues/{d['numero']}"
        if abierta and estado not in (T.REVIEW, T.DONE, T.PRO):
            pendientes.append({"numero": d["numero"], "repo": d["repo"], "url": url, "estado": estado,
                               "texto": f"#{d['numero']}" if d["repo"].lower() == repo.lower()
                               else f"{d['repo']}#{d['numero']}"})
    return pendientes


def lectura_panel(t, items, repos, parado, solapes, github, cacheado, forzar, requeridos_por_repo=None, topes=()):
    """Calcula y publica una única recomendación con las mismas PR que usa el orden."""
    prs, errores = {}, {}
    rec, orden, deps = {}, None, {}
    try:
        por_repo = {repo.lower(): repo for repo in repos}
        for it in items:
            if it["abierta"] and it["estado"] == T.REVIEW:
                por_repo.setdefault(it["repo"].lower(), it["repo"])
        for nombre, repo in por_repo.items():
            try:
                for n, pr in T.prs_abiertas(repo, t.gh_bin, t.env,
                                            requeridos=(requeridos_por_repo or {}).get(nombre)).items():
                    prs[nombre, n] = pr
            except T.ErrorTablero as e:
                errores[nombre] = str(e)
        indice = {clave(it): it for it in items}
        deps = {clave(it): dependencias_pendientes(it, indice, github, t.gh_bin, cacheado, forzar)
                for it in items if it["abierta"] and it["estado"] == T.TODO}
        for pendientes in deps.values():
            for d in pendientes:
                if pr := prs.get(clave(d)):
                    d["pr"] = pr["pr"]
        rec = T.recomendar(items, prs, solapes=solapes, repos_sin_prs=set(errores), topes=topes, pendientes=deps)
        escribir = parado and T.CAMPO_SIGUIENTE in t.campos
        rec["escritas"] = None
        if errores:
            rec["error_prs"] = " · ".join(errores.values())
            orden = {"error": rec["error_prs"]}
            if solapes:
                # Sin todas las PR, el orden de las acciones de To Do es provisional.
                todo = {clave(it) for it in items if it["abierta"] and it["estado"] == T.TODO}
                for k in todo:
                    rec["tarjetas"][k] = re.sub(r"^▶ \d+ · ", "▶ ", rec["tarjetas"][k])
                if escribir:
                    rec["escritas"] = T.escribir_siguiente(t, items, rec, solo=todo)
        else:
            disponibles = {k: pr for k, pr in prs.items() if rec["motivos"].get(k) != "tope"}
            bloqueos = {}
            orden = consultar(items, t.gh_bin, github, prs=disponibles, cacheado=cacheado,
                              forzar=forzar, bloqueos=bloqueos)
            rec = actualizar_recomendacion(rec, orden, items, bloqueos, prs)
            if escribir:
                rec["escritas"] = T.escribir_siguiente(t, items, rec)
    except Exception as e:  # noqa: BLE001 — conserva las tarjetas aunque falle GitHub
        rec["error"] = str(e)[:300]
        if orden is None:
            orden = {"error": rec["error"]}
    return {"items": items, "dependencias": deps, "siguiente": rec, "orden_integracion": orden}


def comando(cargar_config, github):
    """Prepara el comando de lectura para el coordinador."""
    def mostrar(_args):
        cfg = cargar_config()
        tb = cfg.get("tablero") or {}
        if not tb.get("numero"):
            raise SystemExit("El proyecto no tiene tablero configurado.")
        t = T.Tablero(tb["owner"], tb["numero"], tb.get("owner_tipo", "user"), cfg["gh_bin"])
        try:
            orden = consultar(t.items(), cfg["gh_bin"], github, requeridos_por_repo=T.checks_por_repo(cfg))
        except (RuntimeError, Transitorio, T.ErrorTablero) as e:
            raise SystemExit(f"No se pudo calcular el orden de integración: {e}") from e
        print(linea(orden))
    return mostrar
