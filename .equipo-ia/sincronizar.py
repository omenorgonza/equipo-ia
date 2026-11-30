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
      Issue nueva → tarjeta en el tablero, en Planning. Si quien la creó ya la colocó (tablero.py nueva, el
      mantenimiento), no se toca. Así se pueden crear tarjetas sin acceso al tablero (móvil, otra sesión). Las
      etiquetas `estado:`/`prioridad:` puestas al crearla no se aplican aquí: GitHub dispara `labeled` también por
      ellas e issue-etiquetada las aplica tras comprobar quién las puso; se espera a que termine.
  issue-etiquetada --issue N --etiqueta E --autor U
      Alguien puso la etiqueta E a una issue que ya existe. `estado:backlog|planning|todo` mueve la tarjeta a esa
      columna (la añade al tablero si no está); `prioridad:p0..p3` cambia su prioridad. Después se quita la
      etiqueta y se comenta. Solo si U está en AUTORES_AUTORIZADOS (variable del repo, separados por comas; por
      defecto, el dueño del repo); si no, se quita la etiqueta y se comenta que se ignora. Las tarjetas en Doing
      o en columnas posteriores no se mueven (se comenta por qué), tampoco si pasan a Doing mientras se mueven.
      Se comenta antes de quitar la etiqueta: si falla el comentario, un reintento repite la operación entera.
      Si la timeline no confirma qué estado sustituyó el movimiento, falla sin comentar ni quitar la etiqueta. Sin
      timeline no se mueve (falla igual; solo el doble de pruebas, con SINCRONIZAR_SIN_TIMELINE=marca, se guarda
      con la marca de Bloqueo). Un reintento que encuentra la marca de un intento sin confirmar lo verifica antes.
Arrastrar una tarjeta nunca ejecuta un despliegue: ningún workflow se dispara por cambios del tablero.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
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


ETIQUETA_PRIORIDAD = re.compile(r"prioridad:p[0-3]")
NO_MOVIBLES = (T.DOING, T.REVIEW, T.DONE, T.PRO)  # desde Doing mandan el coordinador y los workflows


def etiquetas_de_tablero(etiquetas) -> set[str]:
    """Etiquetas `estado:` y `prioridad:` que procesa issue-etiquetada."""
    return {e for e in (x.lower() for x in etiquetas) if e in ESTADO_POR_ETIQUETA or ETIQUETA_PRIORIDAD.fullmatch(e)}


def ver_issue(numero: int) -> dict:
    return json.loads(gh("issue", "view", str(numero), "--repo", REPO, "--json", "id,labels,state"))


def cambios_de_estado(t: T.Tablero, numero: int) -> list[dict] | None:
    """Últimos cambios de Estado de la tarjeta en este tablero (timeline de la issue), del más antiguo al más
    reciente. None si GitHub no los ofrece (o el doble de pruebas no los conoce)."""
    owner, nombre = REPO.split("/", 1)
    q = """query($o:String!,$r:String!,$n:Int!){ repository(owner:$o,name:$r){ issue(number:$n){
           timelineItems(last:20, itemTypes:[PROJECT_V2_ITEM_STATUS_CHANGED_EVENT]){ nodes{
             ... on ProjectV2ItemStatusChangedEvent{ createdAt previousStatus status project{ id } } } } } } }"""
    try:
        nodos = t.graphql(q, o=owner, r=nombre, n=numero)["repository"]["issue"]["timelineItems"]["nodes"]
        return [x for x in nodos if x and (x.get("project") or {}).get("id") == t.id]
    except Exception:  # noqa: BLE001 — comprobación extra; sin timeline queda la relectura previa a escribir
        return None


class SinConfirmar(RuntimeError):
    """La timeline no llegó a mostrar nuestra escritura: no se sabe qué estado sustituyó."""


def momento_de_escritura(t: T.Tablero, item_id: str) -> dict | None:
    """Valor actual del campo Estado de la tarjeta y cuándo se escribió (hora del servidor). None si GitHub no lo
    ofrece (o el doble de pruebas no lo conoce)."""
    q = f"""query($i:ID!){{ node(id:$i){{ ... on ProjectV2Item{{ fieldValueByName(name:"{T.CAMPO_ESTADO}"){{
           ... on ProjectV2ItemFieldSingleSelectValue{{ name updatedAt }} }} }} }} }}"""
    try:
        v = (t.graphql(q, i=item_id).get("node") or {}).get("fieldValueByName") or {}
        return {"estado": v.get("name"), "cuando": _instante(v.get("updatedAt"))}
    except Exception:  # noqa: BLE001 — comprobación extra; sin ella queda la relectura previa a escribir
        return None


def _instante(texto: str | None) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(texto.replace("Z", "+00:00")) if texto else None
    except ValueError:
        return None


def _consultar(consulta, intentos: int, pausa: float):
    """Repite una consulta que devuelve None al fallar (errores transitorios de GitHub)."""
    for i in range(intentos):
        r = consulta()
        if r is not None:
            return r
        if i < intentos - 1:
            time.sleep(pausa)
    return None


# Qué estado previo puede sustituir cada escritura. Con nombre (y no una función) para poder anotarlo en la marca de
# Bloqueo: un reintento debe verificar la escritura pendiente con la misma guarda con la que se hizo.
GUARDAS = {
    "vacía": lambda previo: not previo,                        # issue-abierta / prioridad: solo si no tiene columna
    "antes-de-doing": lambda previo: previo not in NO_MOVIBLES,  # estado: nunca desde Doing en adelante
}
MARCA = "⏳ sincronizar: moviendo a "
_MARCA_RE = re.compile(re.escape(MARCA) + r"(.+?) \((" + "|".join(map(re.escape, GUARDAS)) + r")\)")
PAUSA_MARCA = 3  # s: deja terminar una toma del coordinador (lee, mueve a Doing y relee) que empezó sin ver la marca


def texto_marca(estado: str, guarda: str) -> str:
    return (f"{MARCA}{estado} ({guarda}). La pone el workflow del tablero mientras confirma el movimiento para que "
            "el coordinador no la tome; si se queda, el movimiento no se confirmó: revisa la tarjeta y repite el "
            "workflow.")


def marca_de_bloqueo(t: T.Tablero, item_id: str) -> dict | None:
    """Texto del campo Bloqueo y cuándo se escribió (hora del servidor). None si GitHub no lo ofrece."""
    q = f"""query($i:ID!){{ node(id:$i){{ ... on ProjectV2Item{{ fieldValueByName(name:"{T.CAMPO_BLOQUEO}"){{
           ... on ProjectV2ItemFieldTextValue{{ text updatedAt }} }} }} }} }}"""
    try:
        v = (t.graphql(q, i=item_id).get("node") or {}).get("fieldValueByName") or {}
        return {"texto": (v.get("text") or "").strip(), "cuando": _instante(v.get("updatedAt"))}
    except Exception:  # noqa: BLE001 — sin el campo (o sin respuesta) no hay marca que leer
        return None


def _quitar_marca(t: T.Tablero, numero: int, item_id: str) -> None:
    """Borra la marca solo si sigue siendo nuestra: un Bloqueo real puesto entretanto se respeta."""
    actual = _consultar(lambda: marca_de_bloqueo(t, item_id), 3, 2)
    texto = actual["texto"] if actual else (t.item_de_issue(REPO, numero) or {}).get("bloqueo") or ""
    if not texto.startswith(MARCA):
        return
    try:
        t.poner_texto(item_id, T.CAMPO_BLOQUEO, "")
    except Exception as e:  # noqa: BLE001 — la marca queda visible; el reintento la retira
        print(f"#{numero}: no pude quitar la marca de Bloqueo ({e}); retírala a mano.", file=sys.stderr)


def mover_con_guarda(t: T.Tablero, numero: int, item_id: str, estado: str, guarda: str) -> str | None:
    """Mueve la tarjeta a `estado` sin pisar un cambio ajeno. Projects no tiene escritura condicional: se lee el
    campo (valor y hora del servidor) justo antes de escribir y, después, la timeline dice qué estado sustituyó
    nuestra escritura; si era uno que la guarda no permite pisar (el coordinador la pasó a Doing, issue-etiquetada
    ya la colocó…), se restaura.
    Mientras dura la operación, la tarjeta lleva en Bloqueo una marca con el destino y la guarda: el coordinador no
    reserva ni pasa a Doing tarjetas con Bloqueo, así que, aunque nuestra escritura sustituya un Doing recién puesto,
    la tarjeta no queda disponible para otra reserva mientras se consulta la timeline. La marca se pone ANTES de la
    última lectura y, tras una pausa, se relee: una toma del coordinador que empezó sin verla ya ha terminado.
    Si el movimiento no se confirma (SinConfirmar), la marca se queda: la tarjeta sigue fuera del alcance del
    coordinador y el reintento, al verla, verifica primero la escritura pendiente (qué estado sustituyó) en vez de
    aceptar sin más el estado que dejó. Un Bloqueo real (no nuestro) ya impide la reserva y no se toca.
    Nuestra escritura se reconoce por la hora en que el servidor guardó el campo y, además, debe ser posterior a la
    hora del valor leído antes de escribir: un evento anterior con el mismo destino (p. ej. un paso a To Do de hace
    un segundo, deshecho después) es por fuerza anterior a esa lectura y nunca se toma por la confirmación, aunque la
    timeline aún no muestre los cambios que lo siguieron. Como GitHub da las horas al segundo, una escritura con la
    misma hora que ese valor también es nuestra si la timeline la muestra después del evento que lo dejó.
    Si la marca y la timeline respondieron antes de escribir, GitHub las ofrece: un fallo después de escribir es
    transitorio, se reintenta y, si persiste o la timeline no llega a mostrar nuestra escritura, se lanza
    SinConfirmar en vez de dar el movimiento por bueno. Cuando no responden ni antes de escribir, no se mueve
    (SinConfirmar); solo el doble de pruebas, que no las conoce, usa la marca de Bloqueo (`_mover_sin_timeline`).
    Restaurar también relee el campo: si cambió después de nuestra escritura, manda ese cambio.
    Devuelve el estado en que queda la tarjeta."""
    puede_pisar = GUARDAS[guarda]
    antes = _consultar(lambda: cambios_de_estado(t, numero), 2, 2)
    previa = _consultar(lambda: momento_de_escritura(t, item_id), 2, 2) if antes is not None else None
    if previa is None:  # sin hora del campo ni timeline: no se mueve (salvo el doble de pruebas, con la marca)
        return _mover_sin_timeline(t, numero, item_id, estado, guarda)
    bloqueo = _consultar(lambda: marca_de_bloqueo(t, item_id), 2, 2)
    pendiente = _MARCA_RE.match(bloqueo["texto"]) if bloqueo else None
    releer = False
    if pendiente and previa["estado"] == pendiente.group(1) and (
            not previa["cuando"] or not bloqueo["cuando"] or previa["cuando"] >= bloqueo["cuando"]):
        # una ejecución anterior escribió con la marca puesta y no llegó a confirmarlo: antes de aceptar el estado
        # que dejó, se comprueba qué sustituyó (y se restaura si no podía pisarlo). Con la misma hora que la marca
        # no se sabe cuál fue primero: se verifica igualmente (y la búsqueda incluye esa hora). Sin confirmación,
        # SinConfirmar otra vez y la marca sigue.
        print(f"#{numero}: una ejecución anterior no confirmó el paso a {pendiente.group(1)}; lo verifico.")
        _verificar(t, numero, item_id, pendiente.group(1), GUARDAS[pendiente.group(2)], previa, bloqueo["cuando"],
                   bloqueo["cuando"], incluir_desde=True)
        releer = True
    propia, marcada = False, None
    if bloqueo is not None and (not bloqueo["texto"] or pendiente):
        try:
            t.poner_texto(item_id, T.CAMPO_BLOQUEO, texto_marca(estado, guarda))
            propia = True
            marcada = (_consultar(lambda: marca_de_bloqueo(t, item_id), 2, 1) or {}).get("cuando")
            time.sleep(PAUSA_MARCA)
        except Exception as e:  # noqa: BLE001 — sin campo Bloqueo: queda la guarda de la timeline
            print(f"#{numero}: no pude marcar Bloqueo mientras se mueve ({e}); sigo sin la marca.", file=sys.stderr)
    elif bloqueo is None:
        print(f"#{numero}: GitHub no devuelve el campo Bloqueo; sigo sin la marca.", file=sys.stderr)
    # con un Bloqueo real (no nuestro) el coordinador ya no la toma: no hace falta marca
    previa = _consultar(lambda: momento_de_escritura(t, item_id), 3, 2) if propia or releer else previa
    if previa is None:
        raise SinConfirmar(f"#{numero}: GitHub no devuelve el campo Estado antes de moverla a {estado}. "
                           "Revisa la tarjeta (el reintento repetirá la operación).")
    fresco = previa["estado"] or None  # última lectura antes de escribir: valor y hora en una sola consulta
    abandonada = _tomada_con_marca(fresco, previa["cuando"], marcada)
    if abandonada:
        print(f"#{numero}: pasó a Doing con la marca ya escrita; el coordinador no lanzó trabajo (cuenta como To Do).")
    if not puede_pisar(T.TODO if abandonada else fresco) or fresco == estado:
        final = fresco
    else:
        t.mover(item_id, estado)
        marca = _consultar(lambda: momento_de_escritura(t, item_id), 5, 3)
        if marca is None:
            raise SinConfirmar(f"#{numero}: GitHub no devuelve el campo Estado tras moverla a {estado}; no sé si "
                               "pisó un cambio ajeno. Revisa la tarjeta (el reintento repetirá la operación).")
        # nuestra escritura es posterior al valor leído antes de escribir (o, con el campo vacío, al último cambio que
        # ya mostraba la timeline). GitHub da las horas con precisión de segundos: si coincide con esa hora, cuenta
        # como nuestra solo si la timeline la muestra DESPUÉS del evento que dejó ese valor (el ancla)
        if previa["cuando"]:
            desde, ancla = previa["cuando"], fresco
        else:
            desde = max(filter(None, (_instante(x.get("createdAt")) for x in antes)), default=None)
            ancla = next(((x.get("status") or None) for x in reversed(antes)
                          if desde and _instante(x.get("createdAt")) == desde), None)
        final = _verificar(t, numero, item_id, estado, puede_pisar, marca, desde, marcada, ancla=ancla)
    if propia or pendiente:  # confirmado: fuera la marca (con SinConfirmar se queda para el reintento)
        _quitar_marca(t, numero, item_id)
    return final


def _verificar(t: T.Tablero, numero: int, item_id: str, estado: str, puede_pisar, marca: dict,
               desde: dt.datetime | None, marcada: dt.datetime | None = None,
               incluir_desde: bool = False, ancla: str | None = None) -> str | None:
    """Busca en la timeline la escritura a `estado` que dejó el campo tal como lo describe `marca` (posterior a
    `desde`, o igual con `incluir_desde`) y comprueba qué sustituyó: si la guarda no permitía pisarlo, lo restaura.
    Con la misma hora que `desde` (GitHub redondea al segundo), también cuenta si la timeline la muestra después del
    evento a `ancla` con esa hora: el que dejó el valor leído antes de escribir.
    Un Doing puesto con nuestra marca ya escrita (`marcada`) cuenta como To Do: esa toma del coordinador no lanzó
    trabajo. Devuelve el estado final."""
    if marca["estado"] != estado or not marca["cuando"]:  # alguien la movió después que nosotros: manda su cambio
        return marca["estado"]
    for intento in range(10):  # la timeline tarda un poco en reflejar el cambio
        cambios = cambios_de_estado(t, numero)
        if cambios is None:  # fallo transitorio: cuenta como un intento más
            cambios = []
        # posición del último evento con la hora `desde` que dejó el valor leído antes de escribir: lo que la
        # timeline muestra después, con esa misma hora, es posterior a la lectura
        tras = max((i for i, x in enumerate(cambios) if desde and _instante(x.get("createdAt")) == desde
                    and (x.get("status") or None) == ancla), default=None)
        propio = next((x for i, x in reversed(list(enumerate(cambios))) if (x.get("status") or None) == estado
                       and _cerca(_instante(x.get("createdAt")), marca["cuando"])
                       and (_posterior(_instante(x.get("createdAt")), desde, incluir_desde)
                            or (tras is not None and i > tras and _instante(x.get("createdAt")) == desde))), None)
        if propio:
            cuando = _instante(propio.get("createdAt"))
            if any((_instante(x.get("createdAt")) or cuando) > cuando for x in cambios):
                return (t.item_de_issue(REPO, numero) or {}).get("estado")  # cambio posterior al nuestro: manda
            previo = propio.get("previousStatus") or None
            puesto = max((c for c in (_instante(x.get("createdAt")) for x in cambios
                                      if x is not propio and (x.get("status") or None) == previo)
                          if c and c <= cuando), default=None)
            if _tomada_con_marca(previo, puesto, marcada) and puede_pisar(T.TODO):
                print(f"#{numero}: el Doing sustituido se puso con la marca ya escrita; el coordinador no lanzó "
                      "trabajo y no se restaura.")
                return estado
            if not puede_pisar(previo):
                return _restaurar(t, numero, item_id, estado, previo, marca)
            return estado
        if intento < 9:
            time.sleep(3)
    raise SinConfirmar(f"#{numero}: la timeline no muestra el paso a {estado}; no sé si pisó un cambio ajeno. "
                       "Revisa la tarjeta (el reintento repetirá la operación).")


def _tomada_con_marca(estado: str | None, cuando: dt.datetime | None, marcada: dt.datetime | None) -> bool:
    """Doing escrito después de nuestra marca de Bloqueo. Solo el coordinador pasa tarjetas a Doing y, tras moverla,
    relee: con la marca puesta no lanza trabajo ni la devuelve a To Do, así que ese Doing no protege a nadie."""
    return estado == T.DOING and bool(cuando and marcada) and cuando > marcada


def _cerca(a: dt.datetime | None, b: dt.datetime | None) -> bool:
    return bool(a and b and abs((a - b).total_seconds()) <= 2)


def _posterior(a: dt.datetime | None, desde: dt.datetime | None, incluir: bool = False) -> bool:
    """`a` es estrictamente posterior a `desde` (o igual, con `incluir`). Sin hora previa (campo vacío) no hay
    escritura anterior con la que confundirse, pero sin hora del evento no se puede ubicar: no cuenta como nuestro."""
    return bool(a) and (desde is None or a > desde or (incluir and a == desde))


def _restaurar(t: T.Tablero, numero: int, item_id: str, estado: str, previo: str, marca: dict) -> str:
    """Devuelve la tarjeta a `previo` solo si el campo sigue con nuestra escritura (mismo valor y misma hora que
    `marca`): la timeline puede ir con retraso y no mostrar un avance posterior (el coordinador la pasó a Review, otro
    workflow la movió…); ese cambio manda y no se pisa."""
    actual = _consultar(lambda: momento_de_escritura(t, item_id), 3, 2)
    if actual is None:
        raise SinConfirmar(f"#{numero}: nuestra escritura a {estado} sustituyó {previo}, pero GitHub no devuelve el "
                           "campo Estado para restaurarlo sin pisar otro cambio. Revisa la tarjeta (el reintento "
                           "repetirá la operación).")
    if actual["estado"] != estado or not actual["cuando"] or actual["cuando"] != marca["cuando"]:
        print(f"#{numero}: sustituyó {previo}, pero otro cambio la dejó después en {actual['estado']}; se respeta.")
        return actual["estado"]
    t.mover(item_id, previo)
    print(f"#{numero}: pasó a {previo} mientras se movía a {estado}; restaurada en {previo}.")
    return previo


SIN_TIMELINE = "SINCRONIZAR_SIN_TIMELINE"  # = "marca": solo el doble de pruebas, que no conoce la timeline


def _mover_sin_timeline(t: T.Tablero, numero: int, item_id: str, estado: str, guarda: str) -> str | None:
    """Ruta sin hora del campo Estado ni timeline. Sin ellas no se puede saber después qué sustituyó la escritura:
    una toma del coordinador que leyó la tarjeta antes de la marca puede escribir Doing entre nuestra última lectura y
    la escritura, y nada lo delataría. Por eso, con GitHub (donde la falta de timeline es un fallo transitorio) no se
    mueve: SinConfirmar, sin comentar ni quitar la etiqueta, y el reintento repetirá la operación.
    Solo el doble de pruebas, que no conoce la timeline, lo declara con SINCRONIZAR_SIN_TIMELINE=marca y usa la marca
    de Bloqueo como guarda, escrita ANTES de la última relectura: el coordinador no reserva tarjetas con Bloqueo y,
    tras pasarla a Doing, relee y no lanza trabajo si la ve (ni si ya no está en Doing). Si no se puede poner la marca,
    no se mueve (SinConfirmar). Un Bloqueo real (no nuestro) ya impide la reserva y no se toca."""
    if os.environ.get(SIN_TIMELINE) != "marca":
        raise SinConfirmar(f"#{numero}: GitHub no devuelve la timeline ni la hora del campo Estado; sin ellas no puedo "
                           f"saber si la escritura a {estado} pisaría un Doing recién puesto, así que no la muevo. "
                           "Repite el workflow (el reintento repetirá la operación).")
    puede_pisar = GUARDAS[guarda]
    it = t.item_de_issue(REPO, numero) or {}
    bloqueo = (it.get("bloqueo") or "").strip()
    pendiente = _MARCA_RE.match(bloqueo)
    if pendiente and it.get("estado") == pendiente.group(1):
        # una ejecución anterior escribió con la marca puesta y no confirmó qué sustituyó; sin timeline no se puede
        # verificar: no se da por bueno (la marca sigue y la tarjeta, fuera del alcance del coordinador)
        raise SinConfirmar(f"#{numero}: una ejecución anterior no confirmó el paso a {pendiente.group(1)} y GitHub no "
                           "ofrece la timeline para verificarlo. Revisa la tarjeta (el reintento repetirá la operación).")
    propia = not bloqueo or bloqueo.startswith(MARCA)
    if propia:
        try:
            t.poner_texto(item_id, T.CAMPO_BLOQUEO, texto_marca(estado, guarda))
        except Exception as e:  # noqa: BLE001
            raise SinConfirmar(f"#{numero}: GitHub no ofrece la timeline y no pude marcar Bloqueo ({e}); sin ninguna "
                               "de las dos no la muevo. El reintento repetirá la operación.") from e
        time.sleep(PAUSA_MARCA)
        it = t.item_de_issue(REPO, numero) or {}
        if not (it.get("bloqueo") or "").startswith(MARCA):
            # alguien puso un Bloqueo real entretanto: también impide la reserva; se respeta y se sigue
            propia = False
    fresco = it.get("estado")
    if puede_pisar(fresco) and fresco != estado:
        t.mover(item_id, estado)
        fresco = (t.item_de_issue(REPO, numero) or {}).get("estado")
    if propia:  # el movimiento ya se releyó: fuera la marca (si algo falló antes, se queda para el reintento)
        _quitar_marca(t, numero, item_id)
    return fresco


def cmd_issue_abierta(a) -> None:
    """Coloca en Planning la issue nueva si nadie la ha colocado. No aplica las etiquetas `estado:`/`prioridad:`:
    GitHub dispara `labeled` también por las que se ponen al crear la issue, e issue-etiquetada las aplica tras
    comprobar quién las puso. Aquí se espera a que las procese para no adelantarse a ese control."""
    time.sleep(max(0, a.espera))  # deja que quien creó la issue la coloque antes (tablero.py nueva, --todo)
    datos = ver_issue(a.issue)
    plazo = time.monotonic() + max(0, a.espera_etiquetas)
    while etiquetas_de_tablero(l["name"] for l in datos.get("labels", [])) and time.monotonic() < plazo:
        time.sleep(5)
        datos = ver_issue(a.issue)
    etiquetas = {l["name"] for l in datos.get("labels", [])}
    if datos.get("state", "OPEN").upper() != "OPEN" or etiquetas & ETIQUETAS_PROPIAS:
        print(f"#{a.issue}: cerrada o del mantenimiento; nada que hacer.")
        return
    pendientes = etiquetas_de_tablero(etiquetas)
    if pendientes:
        print(f"#{a.issue}: {sorted(pendientes)} siguen sin procesar; no se aplican aquí (las decide issue-etiquetada).")
    t = tablero()
    it = t.item_de_issue(REPO, a.issue)
    if it and it.get("estado") and not (it.get("bloqueo") or "").startswith(MARCA):
        print(f"#{a.issue}: ya está en el tablero ({it['estado']}); no se toca.")
        return
    # con una marca pendiente (un intento anterior escribió sin confirmar), mover_con_guarda verifica primero esa
    # escritura y retira la marca; con la guarda «vacía» no mueve una tarjeta ya colocada
    item_id = it["item_id"] if it else t.anadir(datos["id"])
    final = mover_con_guarda(t, a.issue, item_id, T.PLANNING, "vacía")
    if it and it.get("estado"):
        print(f"#{a.issue}: ya está en el tablero ({final}); escritura pendiente verificada, no se toca.")
        return
    if final != T.PLANNING:
        print(f"#{a.issue}: otro proceso la colocó en {final} entretanto; no se toca.")
        return
    print(f"#{a.issue}: añadida al tablero en {T.PLANNING}.")


def autores_autorizados() -> set[str]:
    crudo = os.environ.get("AUTORES_AUTORIZADOS") or ""
    autores = {x.strip().lower() for x in crudo.split(",") if x.strip()}
    return autores or {REPO.split("/")[0].lower()}


def quitar_etiqueta(numero: int, etiqueta: str) -> None:
    gh("issue", "edit", str(numero), "--repo", REPO, "--remove-label", etiqueta)


def cerrar_etiqueta(numero: int, etiqueta: str, texto: str) -> None:
    """Comenta y después quita la etiqueta. En este orden, si falla el comentario la etiqueta sigue puesta y un
    reintento repite la operación entera; al revés, el reintento vería la etiqueta quitada y no comentaría."""
    comentar(numero, texto)
    quitar_etiqueta(numero, etiqueta)


def no_se_mueve(estado: str, actual: str, autor: str) -> str:
    return (f"⚠️ No se mueve a {estado}: la tarjeta está en {actual} y desde Doing la mueven el coordinador y los "
            f"workflows (PR, integración, despliegue). Etiqueta quitada · {autor}")


def cmd_issue_etiquetada(a) -> None:
    etiqueta, autor = a.etiqueta.strip().lower(), a.autor.strip()
    estado = ESTADO_POR_ETIQUETA.get(etiqueta)
    pri = etiqueta.split(":", 1)[1].upper() if ETIQUETA_PRIORIDAD.fullmatch(etiqueta) else None
    if not (estado or pri):
        print(f"#{a.issue}: «{a.etiqueta}» no es una etiqueta de estado ni de prioridad; nada que hacer.")
        return
    datos = ver_issue(a.issue)
    puestas = {l["name"].lower(): l["name"] for l in datos.get("labels", [])}
    if etiqueta not in puestas:  # ya la procesó otra ejecución (comenta antes de quitarla) o la quitó una persona
        print(f"#{a.issue}: la etiqueta {a.etiqueta} ya no está; nada que hacer.")
        return
    original = puestas[etiqueta]
    if autor.lower() not in autores_autorizados():
        cerrar_etiqueta(a.issue, original, f"🚫 Etiqueta `{original}` ignorada: {autor} no está entre los autores "
                                           f"autorizados para mover tarjetas. Se ha quitado.")
        print(f"#{a.issue}: {autor} no autorizado; etiqueta {original} quitada.")
        return
    if datos.get("state", "OPEN").upper() != "OPEN":
        cerrar_etiqueta(a.issue, original,
                        f"ℹ️ Etiqueta `{original}` ignorada: la issue está cerrada. Se ha quitado · {autor}")
        print(f"#{a.issue}: cerrada; etiqueta {original} quitada.")
        return
    t = tablero()
    it = t.item_de_issue(REPO, a.issue)
    actual = (it or {}).get("estado")
    if estado:
        if actual in NO_MOVIBLES:
            if (it.get("bloqueo") or "").startswith(MARCA):  # marca de un intento anterior: ya no hay nada pendiente
                _quitar_marca(t, a.issue, it["item_id"])
            cerrar_etiqueta(a.issue, original, no_se_mueve(estado, actual, autor))
            print(f"#{a.issue}: en {actual}; no se mueve.")
            return
        item_id = it["item_id"] if it else t.anadir(datos["id"])
        final = mover_con_guarda(t, a.issue, item_id, estado, "antes-de-doing")
        if final in NO_MOVIBLES:  # el coordinador la tomó entre la lectura y la escritura
            cerrar_etiqueta(a.issue, original, no_se_mueve(estado, final, autor))
            print(f"#{a.issue}: pasó a {final} entretanto; no se mueve.")
            return
        if final != estado:  # otra operación la movió después que nosotros: manda su cambio, no se anuncia el nuestro
            cerrar_etiqueta(a.issue, original, f"ℹ️ No queda en {estado}: mientras se movía, otro cambio la dejó en "
                                               f"{final or 'ninguna columna'} y se respeta. Etiqueta quitada · {autor}")
            print(f"#{a.issue}: quedó en {final} por otro cambio; no se anuncia {estado}.")
            return
        texto = f"Movida a {estado} por etiqueta · {autor}" if actual != estado else f"Ya estaba en {estado} · {autor}"
    else:
        item_id = it["item_id"] if it else t.anadir(datos["id"])
        nueva = False
        # sin columna no se vería en el tablero; con una marca pendiente, se verifica antes esa escritura
        if not actual or (it.get("bloqueo") or "").startswith(MARCA):
            nueva = mover_con_guarda(t, a.issue, item_id, T.PLANNING, "vacía") == T.PLANNING and not actual
        nombre = T.prioridad_por_codigo(pri)
        t.poner_opcion(item_id, T.CAMPO_PRIORIDAD, nombre)
        texto = f"Prioridad {nombre} por etiqueta · {autor}" + (f" (en {T.PLANNING})" if nueva else "")
    cerrar_etiqueta(a.issue, original, texto)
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
    x.add_argument("--espera-etiquetas", type=int, default=120,
                   help="Segundos máximos esperando a que issue-etiquetada procese las etiquetas estado:/prioridad:")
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
