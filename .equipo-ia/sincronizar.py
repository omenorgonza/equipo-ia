#!/usr/bin/env python3
"""Movimientos del tablero que dependen de hechos verificables en GitHub (corre en Actions).

  pr-cerrada --pr N
      PR integrada en la rama objetivo con pruebas verdes → sus issues pasan a Done.
      Integrada sin pruebas verdes o cerrada sin integrar → se marca Bloqueo y se queda en Testing / Review.
  produccion
      Lee el último despliegue CORRECTO del entorno configurado (Deployments API) y reconcilia:
        Done con el cambio incluido → PRO
        PRO cuyo cambio ya no está en producción (reversión) o sin despliegue que lo acredite
        (movimiento manual) → vuelve a Done con una nota.
  issue-abierta --issue N [--espera S]
      Issue nueva → tarjeta en el tablero, en Planning (o el estado de una etiqueta `estado:backlog|planning|todo`)
      y con la prioridad de una etiqueta `prioridad:p0..p3`. Si quien la creó ya la colocó (tablero.py nueva, el
      mantenimiento), no se toca. Así se pueden crear tarjetas sin acceso al tablero (móvil, otra sesión).
  issue-etiquetada --issue N --etiqueta E --autor U
      Alguien puso la etiqueta E a una issue que ya existe. `estado:backlog|planning|todo` mueve la tarjeta a esa
      columna (la añade al tablero si no está); `prioridad:p0..p3` cambia su prioridad. Después se quita la
      etiqueta y se comenta. Solo si U está en AUTORES_AUTORIZADOS (variable del repo, separados por comas; por
      defecto, el dueño del repo); si no, se quita la etiqueta y se comenta que se ignora. Las tarjetas en Doing
      o en columnas posteriores no se mueven (se comenta por qué).
Arrastrar una tarjeta nunca ejecuta un despliegue: ningún workflow se dispara por cambios del tablero.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import tablero_lib as T  # noqa: E402

RAIZ = AQUI.parent
CONFIG = json.loads((AQUI / "mantenimiento.json").read_text(encoding="utf-8"))
GH = json.loads(os.environ.get("EQUIPO_IA_GH_BIN", '["gh"]'))
REPO = os.environ.get("GITHUB_REPOSITORY") or CONFIG["repo"]
RUN_URL = (f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{REPO}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
           if os.environ.get("GITHUB_RUN_ID") else "(ejecución local)")


def gh(*args, stdin_text=None, comprobar=True) -> str:
    r = subprocess.run(GH + list(args), capture_output=True, text=True, encoding="utf-8", errors="replace",
                       input=stdin_text, timeout=120)
    if comprobar and r.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args[:3])}: {(r.stderr or r.stdout).strip()[:500]}")
    return r.stdout


def es_ancestro(commit: str, sha: str) -> bool:
    return subprocess.run(["git", "merge-base", "--is-ancestor", commit, sha], cwd=RAIZ).returncode == 0


def tablero() -> T.Tablero:
    tb = CONFIG.get("tablero", {})
    owner = os.environ.get("TABLERO_OWNER") or tb.get("owner")
    numero = os.environ.get("TABLERO_NUMERO") or tb.get("numero")
    if not (owner and numero):
        sys.exit("Falta TABLERO_OWNER / TABLERO_NUMERO")
    return T.Tablero(owner, int(numero), tb.get("owner_tipo", "user"), GH)


def comentar(numero: int, texto: str) -> None:
    gh("issue", "comment", str(numero), "--repo", REPO, "--body-file", "-", stdin_text=texto)


def rama_por_defecto() -> str:
    return json.loads(gh("repo", "view", REPO, "--json", "defaultBranchRef"))["defaultBranchRef"]["name"]


def cmd_pr_cerrada(a) -> None:
    pr = json.loads(gh("pr", "view", str(a.pr), "--repo", REPO, "--json",
                       "number,url,state,mergedAt,baseRefName,mergeCommit,closingIssuesReferences,statusCheckRollup"))
    issues = [i["number"] for i in pr.get("closingIssuesReferences") or []]
    if not issues:
        print("La PR no cierra ninguna issue; nada que mover.")
        return
    t = tablero()
    objetivo = CONFIG.get("rama_objetivo") or rama_por_defecto()
    checks = pr.get("statusCheckRollup") or []
    requeridos = set(CONFIG.get("pruebas_requeridas", []))
    nombres_ok = {c.get("name") or c.get("context") for c in checks
                  if (c.get("conclusion") or c.get("state")) in ("SUCCESS", "NEUTRAL", "SKIPPED")}
    faltan = sorted(requeridos - nombres_ok)
    fallidos = [c.get("name") for c in checks if (c.get("conclusion") or c.get("state")) in ("FAILURE", "ERROR", "TIMED_OUT")]
    for n in issues:
        it = t.item_de_issue(REPO, n)
        if not it:
            print(f"#{n} no está en el tablero")
            continue
        if not pr.get("mergedAt"):
            t.poner_texto(it["item_id"], T.CAMPO_BLOQUEO, f"PR #{pr['number']} cerrada sin integrar")
            print(f"#{n}: PR cerrada sin integrar → Bloqueo")
        elif pr["baseRefName"] != objetivo:
            print(f"#{n}: PR integrada en {pr['baseRefName']}, no en {objetivo}: sigue en {it['estado']}")
        elif faltan or fallidos:
            t.poner_texto(it["item_id"], T.CAMPO_BLOQUEO,
                          f"PR #{pr['number']} integrada sin pruebas verdes (faltan {faltan}, fallidas {fallidos})")
            print(f"#{n}: integrada sin pruebas requeridas verdes → Bloqueo, sigue en {it['estado']}")
        else:
            t.mover(it["item_id"], T.DONE)
            t.poner_texto(it["item_id"], T.CAMPO_BLOQUEO, "")
            comentar(n, f"✅ Integrada en `{objetivo}` con la PR #{pr['number']} "
                        f"(commit `{pr['mergeCommit']['oid'][:10]}`) y pruebas verdes. ¡Buen trabajo, equipo! → Done")
            print(f"#{n} → Done")


def ultimo_despliegue_correcto(entorno: str) -> dict | None:
    for d in json.loads(gh("api", f"repos/{REPO}/deployments?environment={entorno}&per_page=50")):
        estados = json.loads(gh("api", f"repos/{REPO}/deployments/{d['id']}/statuses?per_page=10"))
        if estados and estados[0]["state"] == "success":
            return {**d, "simulado": "SIMULADO" in (d.get("description") or ""), "log_url": estados[0].get("log_url")}
    return None


def commit_de_issue(n: int) -> str | None:
    """Merge commit de la PR que cerró la issue."""
    datos = json.loads(gh("issue", "view", str(n), "--repo", REPO, "--json", "closedByPullRequestsReferences"))
    for ref in datos.get("closedByPullRequestsReferences") or []:
        pr = json.loads(gh("pr", "view", str(ref["number"]), "--repo", REPO, "--json", "mergeCommit,mergedAt"))
        if pr.get("mergedAt") and pr.get("mergeCommit"):
            return pr["mergeCommit"]["oid"]
    return None


def cmd_produccion(_a) -> None:
    entorno = CONFIG["produccion"]["entorno"]
    dep = ultimo_despliegue_correcto(entorno)
    t = tablero()
    movidos = []
    sha = dep["sha"] if dep else None
    etiqueta = f"{entorno}{' [SIMULADO]' if dep and dep['simulado'] else ''}"
    print(f"Producción ({etiqueta}): {sha or 'sin despliegue correcto'}")
    for it in t.items():
        if it["repo"].lower() != REPO.lower() or it["estado"] not in (T.DONE, T.PRO):
            continue
        commit = commit_de_issue(it["numero"])
        incluido = bool(sha and commit and es_ancestro(commit, sha))
        if it["estado"] == T.DONE and incluido:
            t.mover(it["item_id"], T.PRO)
            comentar(it["numero"], f"🚀 En producción ({etiqueta}): el despliegue {dep['id']} de `{sha[:10]}` "
                                   f"contiene `{commit[:10]}`. {RUN_URL}")
            movidos.append((it["numero"], "PRO"))
        elif it["estado"] == T.PRO and not incluido:
            motivo = ("el último despliegue correcto ya no contiene el cambio (reversión)" if sha and commit
                      else "no hay un despliegue correcto que acredite el cambio (movimiento manual)")
            destino = T.DONE if commit else T.REVIEW
            if not commit:
                motivo = "su PR no está integrada y ningún despliegue la contiene (movimiento manual)"
            t.mover(it["item_id"], destino)
            comentar(it["numero"], f"↩️ Vuelve a {destino}: {motivo}. Producción: `{(sha or '-')[:10]}`. {RUN_URL}")
            movidos.append((it["numero"], destino))
    print(json.dumps({"sha_produccion": sha, "movidos": movidos}, ensure_ascii=False))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write(f"## Sincronización PRO\n\nProducción {etiqueta}: `{sha}`\n\nMovidos: {movidos}\n")


ESTADO_POR_ETIQUETA = {"estado:backlog": T.BACKLOG, "estado:planning": T.PLANNING, "estado:todo": T.TODO}
ETIQUETAS_PROPIAS = {"mantenimiento", "registro-mantenimiento", "simulado"}  # las coloca mantenimiento.py


def cmd_issue_abierta(a) -> None:
    import time
    time.sleep(max(0, a.espera))  # deja que quien creó la issue la coloque antes (tablero.py nueva, --todo)
    datos = json.loads(gh("issue", "view", str(a.issue), "--repo", REPO, "--json", "id,labels,state"))
    etiquetas = {l["name"] for l in datos.get("labels", [])}
    if datos.get("state", "OPEN").upper() != "OPEN" or etiquetas & ETIQUETAS_PROPIAS:
        print(f"#{a.issue}: cerrada o del mantenimiento; nada que hacer.")
        return
    t = tablero()
    it = t.item_de_issue(REPO, a.issue)
    if it and it.get("estado"):
        print(f"#{a.issue}: ya está en el tablero ({it['estado']}); no se toca.")
        return
    estado = next((ESTADO_POR_ETIQUETA[e] for e in sorted(etiquetas) if e in ESTADO_POR_ETIQUETA), T.PLANNING)
    item_id = it["item_id"] if it else t.anadir(datos["id"])
    t.mover(item_id, estado)
    pri = next((e.split(":", 1)[1].upper() for e in sorted(etiquetas) if re.fullmatch(r"prioridad:p[0-3]", e)), None)
    if pri and not (it and it.get("prioridad")):
        t.poner_opcion(item_id, T.CAMPO_PRIORIDAD, T.prioridad_por_codigo(pri))
    print(f"#{a.issue}: añadida al tablero en {estado}{', ' + T.prioridad_por_codigo(pri) if pri else ''}.")


NO_MOVIBLES = (T.DOING, T.REVIEW, T.DONE, T.PRO)  # desde Doing mandan el coordinador y los workflows


def autores_autorizados() -> set[str]:
    crudo = os.environ.get("AUTORES_AUTORIZADOS") or ""
    autores = {x.strip().lower() for x in crudo.split(",") if x.strip()}
    return autores or {REPO.split("/")[0].lower()}


def quitar_etiqueta(numero: int, etiqueta: str) -> None:
    gh("issue", "edit", str(numero), "--repo", REPO, "--remove-label", etiqueta)


def cmd_issue_etiquetada(a) -> None:
    etiqueta, autor = a.etiqueta.strip().lower(), a.autor.strip()
    estado = ESTADO_POR_ETIQUETA.get(etiqueta)
    pri = etiqueta.split(":", 1)[1].upper() if re.fullmatch(r"prioridad:p[0-3]", etiqueta) else None
    if not (estado or pri):
        print(f"#{a.issue}: «{a.etiqueta}» no es una etiqueta de estado ni de prioridad; nada que hacer.")
        return
    datos = json.loads(gh("issue", "view", str(a.issue), "--repo", REPO, "--json", "id,labels,state"))
    puestas = {l["name"].lower(): l["name"] for l in datos.get("labels", [])}
    if etiqueta not in puestas:  # ya la quitó otra ejecución (o una persona): no se repite el trabajo
        print(f"#{a.issue}: la etiqueta {a.etiqueta} ya no está; nada que hacer.")
        return
    original = puestas[etiqueta]
    if autor.lower() not in autores_autorizados():
        quitar_etiqueta(a.issue, original)
        comentar(a.issue, f"🚫 Etiqueta `{original}` ignorada: {autor} no está entre los autores autorizados "
                          f"para mover tarjetas. Se ha quitado.")
        print(f"#{a.issue}: {autor} no autorizado; etiqueta {original} quitada.")
        return
    if datos.get("state", "OPEN").upper() != "OPEN":
        quitar_etiqueta(a.issue, original)
        comentar(a.issue, f"ℹ️ Etiqueta `{original}` ignorada: la issue está cerrada. Se ha quitado · {autor}")
        print(f"#{a.issue}: cerrada; etiqueta {original} quitada.")
        return
    t = tablero()
    it = t.item_de_issue(REPO, a.issue)
    actual = (it or {}).get("estado")
    if estado:
        if actual in NO_MOVIBLES:
            quitar_etiqueta(a.issue, original)
            comentar(a.issue, f"⚠️ No se mueve a {estado}: la tarjeta está en {actual} y desde Doing la mueven el "
                              f"coordinador y los workflows (PR, integración, despliegue). Etiqueta quitada · {autor}")
            print(f"#{a.issue}: en {actual}; no se mueve.")
            return
        item_id = it["item_id"] if it else t.anadir(datos["id"])
        t.mover(item_id, estado)
        texto = f"Movida a {estado} por etiqueta · {autor}" if actual != estado else f"Ya estaba en {estado} · {autor}"
    else:
        item_id = it["item_id"] if it else t.anadir(datos["id"])
        if not actual:  # sin columna no se vería en el tablero
            t.mover(item_id, T.PLANNING)
        nombre = T.prioridad_por_codigo(pri)
        t.poner_opcion(item_id, T.CAMPO_PRIORIDAD, nombre)
        texto = f"Prioridad {nombre} por etiqueta · {autor}" + ("" if actual else f" (en {T.PLANNING})")
    quitar_etiqueta(a.issue, original)
    comentar(a.issue, texto)
    print(f"#{a.issue}: {texto}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    x = sp.add_parser("pr-cerrada")
    x.add_argument("--pr", type=int, required=True)
    x.set_defaults(f=cmd_pr_cerrada)
    sp.add_parser("produccion").set_defaults(f=cmd_produccion)
    x = sp.add_parser("issue-abierta")
    x.add_argument("--issue", type=int, required=True)
    x.add_argument("--espera", type=int, default=20, help="Segundos de espera antes de mirar el tablero")
    x.set_defaults(f=cmd_issue_abierta)
    x = sp.add_parser("issue-etiquetada")
    x.add_argument("--issue", type=int, required=True)
    x.add_argument("--etiqueta", required=True)
    x.add_argument("--autor", required=True, help="Quien puso la etiqueta (github.event.sender.login)")
    x.set_defaults(f=cmd_issue_etiquetada)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
