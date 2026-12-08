"""Acceso al GitHub Project (v2) del equipo mediante `gh api graphql`.

Lo usan el coordinador local y los workflows de GitHub Actions. Solo biblioteca estándar.
El campo `Estado` es la fuente de verdad; `Prioridad` ordena; `Bloqueo` (texto) guarda la causa visible;
`Siguiente` (texto) dice qué hacer con cada tarjeta (lo calcula `recomendar`); `Agente` (single select con los
agentes activos) refleja la etiqueta `agent:*` y permite cambiarla desde el tablero (lo decide `plan_agentes`).
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import subprocess
import shutil

BACKLOG, PLANNING, TODO, DOING, REVIEW, DONE, PRO = (
    "Backlog", "Planning", "To Do", "Doing", "Testing / Review", "Done", "PRO")
ESTADOS = [BACKLOG, PLANNING, TODO, DOING, REVIEW, DONE, PRO]
PRIORIDADES = ["P0 urgente", "P1 alta", "P2 normal", "P3 baja"]
CAMPO_ESTADO, CAMPO_PRIORIDAD, CAMPO_BLOQUEO, CAMPO_SIGUIENTE = "Estado", "Prioridad", "Bloqueo", "Siguiente"
CAMPOS_TEXTO = (CAMPO_BLOQUEO, CAMPO_SIGUIENTE)
CAMPO_AGENTE = "Agente"
SIN_AGENTE = "sin-agente-activo"   # única opción del campo Agente si no queda ningún agente activo (se revierte)
AGENTE_EDITABLE = (BACKLOG, PLANNING, TODO)  # columnas en las que el agente de una tarjeta se puede cambiar
NOMBRE_AGENTE_OK = re.compile(r"^[a-z0-9][a-z0-9._-]{0,39}$")


def rango_prioridad(valor: str | None) -> int:
    """P0 → 0 … P3 → 3; sin prioridad, después de P3."""
    if valor and len(valor) >= 2 and valor[0] == "P" and valor[1].isdigit():
        return int(valor[1])
    return 9


def prioridad_por_codigo(codigo: str) -> str:
    for p in PRIORIDADES:
        if p.startswith(codigo):
            return p
    return "P2 normal"


class ErrorTablero(RuntimeError):
    pass


VISTA_TABLERO = "Tablero"
ARREGLO_AGRUPACION = f"Vista {VISTA_TABLERO} → Column by → {CAMPO_ESTADO} → Save"


def agrupacion_vista(vista: dict) -> list[str]:
    """Campos por los que una vista agrupa en columnas (ProjectV2View.verticalGroupByFields)."""
    nodos = ((vista or {}).get("verticalGroupByFields") or {}).get("nodes") or []
    return [n["name"] for n in nodos if n and n.get("name")]


def aviso_agrupacion(info: dict) -> str | None:
    """Aviso si la vista «Tablero» (Board) no agrupa sus columnas por Estado; None si está bien o no existe."""
    vista = next((v for v in (info.get("views") or {}).get("nodes") or []
                  if v and v.get("name") == VISTA_TABLERO), None)
    if not vista:
        return None
    if vista.get("layout") != "BOARD_LAYOUT":
        return (f"La vista «{VISTA_TABLERO}» no es de tipo Board ({vista.get('layout')}): cámbiala a Board y "
                f"después {ARREGLO_AGRUPACION}")
    campos = agrupacion_vista(vista)
    if campos == [CAMPO_ESTADO]:
        return None
    actual = ", ".join(campos) or "ningún campo"
    return f"La vista «{VISTA_TABLERO}» agrupa las columnas por {actual}, no por {CAMPO_ESTADO}: {ARREGLO_AGRUPACION}"


ARREGLO_AGENTE_VISIBLE = (f"Vista {VISTA_TABLERO} → menú ▾ de la vista → Fields → marca {CAMPO_AGENTE} → Save "
                          f"(se verá y se podrá cambiar en cada tarjeta, también en el móvil)")


def campos_visibles(vista: dict) -> list[str] | None:
    """Campos que muestra una vista (ProjectV2View.fields). None si la lectura no los trae."""
    if not isinstance((vista or {}).get("fields"), dict):
        return None
    return [n["name"] for n in vista["fields"].get("nodes") or [] if n and n.get("name")]


def aviso_agente_visible(info: dict) -> str | None:
    """Aviso si el campo Agente existe pero la vista «Tablero» no lo muestra en sus tarjetas. GitHub añade los campos
    nuevos ocultos en las vistas que ya existen y su API no permite elegir los campos visibles de una vista: el arreglo
    es manual (`ARREGLO_AGENTE_VISIBLE`). None si está bien, si no hay campo o si no hay vista «Tablero»."""
    if CAMPO_AGENTE not in {f.get("name") for f in (info.get("fields") or {}).get("nodes") or [] if f}:
        return None
    vista = next((v for v in (info.get("views") or {}).get("nodes") or []
                  if v and v.get("name") == VISTA_TABLERO), None)
    visibles = campos_visibles(vista) if vista else None
    if visibles is None or CAMPO_AGENTE in visibles:
        return None
    return f"El campo {CAMPO_AGENTE} no se ve en las tarjetas de la vista «{VISTA_TABLERO}»: {ARREGLO_AGENTE_VISIBLE}"


class Tablero:
    def __init__(self, owner: str, numero: int, owner_tipo: str = "user", gh_bin: list[str] | None = None,
                 env: dict | None = None):
        self.owner, self.numero, self.owner_tipo = owner, int(numero), owner_tipo
        gh_bin = gh_bin or ["gh"]
        exe = shutil.which(gh_bin[0])
        self.gh_bin = ([exe] if exe else [gh_bin[0]]) + list(gh_bin[1:])
        self.env = env
        self._id = None
        self._campos = None

    # ------------------------------------------------------------------ bajo nivel
    def graphql(self, query: str, **variables) -> dict:
        args = self.gh_bin + ["api", "graphql", "-f", f"query={query}"]
        for k, v in variables.items():
            if v is None:
                continue
            args += (["-F", f"{k}={v}"] if isinstance(v, int) and not isinstance(v, bool) else ["-f", f"{k}={v}"])
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=self.env or os.environ.copy(), timeout=120)
        if r.returncode != 0:
            raise ErrorTablero(f"GraphQL falló: {(r.stderr or r.stdout).strip()[:800]}")
        datos = json.loads(r.stdout)
        if datos.get("errors"):
            raise ErrorTablero(f"GraphQL errores: {json.dumps(datos['errors'], ensure_ascii=False)[:800]}")
        return datos["data"]

    @property
    def id(self) -> str:
        if not self._id:
            raiz = "organization" if self.owner_tipo == "org" else "user"
            q = f"query($owner:String!,$numero:Int!){{ {raiz}(login:$owner){{ projectV2(number:$numero){{ id }} }} }}"
            d = self.graphql(q, owner=self.owner, numero=self.numero)
            proyecto = (d.get(raiz) or {}).get("projectV2")
            if not proyecto:
                raise ErrorTablero(f"No encuentro el proyecto {self.owner}#{self.numero} (¿falta el scope 'project'?)")
            self._id = proyecto["id"]
        return self._id

    def info(self) -> dict:
        q = """query($id:ID!){ node(id:$id){ ... on ProjectV2 { title url public
          fields(first:50){ nodes{ ... on ProjectV2FieldCommon{ id name dataType }
                                   ... on ProjectV2SingleSelectField{ id name dataType options{ id name } } } }
          views(first:20){ nodes{ name layout
            fields(first:50){ nodes{ ... on ProjectV2FieldCommon{ name } } }
            verticalGroupByFields(first:5){ nodes{ ... on ProjectV2FieldCommon{ name } } } } } } } }"""
        return self.graphql(q, id=self.id)["node"]

    @property
    def campos(self) -> dict:
        if self._campos is None:
            self._campos = {f["name"]: f for f in self.info()["fields"]["nodes"] if f}
        return self._campos

    def _opcion(self, campo: str, nombre: str) -> tuple[str, str]:
        f = self.campos.get(campo)
        if not f:
            raise ErrorTablero(f"El proyecto no tiene el campo {campo!r}")
        for o in f.get("options", []):
            if o["name"] == nombre:
                return f["id"], o["id"]
        raise ErrorTablero(f"El campo {campo!r} no tiene la opción {nombre!r}")

    # ------------------------------------------------------------------ lectura
    def items(self) -> list[dict]:
        """Tarjetas del proyecto que son issues: {item_id, numero, repo, titulo, ..., campos}."""
        q = """query($id:ID!,$cursor:String){ node(id:$id){ ... on ProjectV2 {
          items(first:100, after:$cursor){ pageInfo{ hasNextPage endCursor } nodes{ id
            fieldValues(first:30){ nodes{
              ... on ProjectV2ItemFieldSingleSelectValue{ name field{ ... on ProjectV2FieldCommon{ name } } }
              ... on ProjectV2ItemFieldTextValue{ text field{ ... on ProjectV2FieldCommon{ name } } } } }
            content{ ... on Issue{ id number title body createdAt state url author{ login }
                                   repository{ nameWithOwner } labels(first:30){ nodes{ name } } } } } } } } }"""
        salida, cursor = [], None
        while True:
            d = self.graphql(q, id=self.id, cursor=cursor)["node"]["items"]
            for n in d["nodes"]:
                c = n.get("content") or {}
                if "number" not in c:
                    continue
                campos = {}
                for fv in n["fieldValues"]["nodes"]:
                    if fv and fv.get("field"):
                        campos[fv["field"]["name"]] = fv.get("name", fv.get("text"))
                salida.append({
                    "item_id": n["id"], "issue_id": c["id"], "numero": c["number"], "titulo": c["title"],
                    "cuerpo": c.get("body") or "", "creada": c["createdAt"], "abierta": c["state"] == "OPEN",
                    "url": c["url"], "autor": (c.get("author") or {}).get("login", ""),
                    "repo": c["repository"]["nameWithOwner"],
                    "etiquetas": [l["name"] for l in c["labels"]["nodes"]],
                    "estado": campos.get(CAMPO_ESTADO), "prioridad": campos.get(CAMPO_PRIORIDAD),
                    "bloqueo": (campos.get(CAMPO_BLOQUEO) or "").strip(),
                    "siguiente": (campos.get(CAMPO_SIGUIENTE) or "").strip(),
                    "agente_campo": (campos.get(CAMPO_AGENTE) or "").strip(),
                })
            if not d["pageInfo"]["hasNextPage"]:
                return salida
            cursor = d["pageInfo"]["endCursor"]

    def item_de_issue(self, repo: str, numero: int) -> dict | None:
        for it in self.items():
            if it["repo"].lower() == repo.lower() and it["numero"] == numero:
                return it
        return None

    # ------------------------------------------------------------------ escritura
    def poner_opcion(self, item_id: str, campo: str, nombre: str) -> None:
        fid, oid = self._opcion(campo, nombre)
        q = """mutation($p:ID!,$i:ID!,$f:ID!,$o:String!){ updateProjectV2ItemFieldValue(input:{
               projectId:$p, itemId:$i, fieldId:$f, value:{ singleSelectOptionId:$o } }){ projectV2Item{ id } } }"""
        self.graphql(q, p=self.id, i=item_id, f=fid, o=oid)

    def poner_texto(self, item_id: str, campo: str, texto: str) -> None:
        f = self.campos.get(campo)
        if not f:
            raise ErrorTablero(f"El proyecto no tiene el campo {campo!r}")
        if not texto:
            q = """mutation($p:ID!,$i:ID!,$f:ID!){ clearProjectV2ItemFieldValue(input:{
                   projectId:$p, itemId:$i, fieldId:$f }){ projectV2Item{ id } } }"""
            self.graphql(q, p=self.id, i=item_id, f=f["id"])
            return
        q = """mutation($p:ID!,$i:ID!,$f:ID!,$t:String!){ updateProjectV2ItemFieldValue(input:{
               projectId:$p, itemId:$i, fieldId:$f, value:{ text:$t } }){ projectV2Item{ id } } }"""
        self.graphql(q, p=self.id, i=item_id, f=f["id"], t=texto[:1000])

    def asegurar_opciones(self, campo: str, opciones: list[str]) -> str | None:
        """Campo single select `campo` con exactamente `opciones` (en ese orden): lo crea si falta y, si sus opciones
        no coinciden, las sustituye. Devuelve «creado», «opciones» o None (ya estaba al día)."""
        malos = [o for o in opciones if not NOMBRE_AGENTE_OK.match(o)]
        if malos or not opciones:
            raise ErrorTablero(f"Opciones no válidas para {campo!r}: {malos or 'ninguna'}")
        lista = ", ".join(f'{{name:{json.dumps(o)}, color:GRAY, description:""}}' for o in opciones)
        f = self.campos.get(campo)
        if not f:
            q = (f"mutation($p:ID!,$n:String!){{ createProjectV2Field(input:{{ projectId:$p, dataType:SINGLE_SELECT, "
                 f"name:$n, singleSelectOptions:[{lista}] }}){{ projectV2Field{{ ... on ProjectV2FieldCommon{{ id }} }} }} }}")
            self.graphql(q, p=self.id, n=campo)
            self._campos = None
            return "creado"
        if [o["name"] for o in f.get("options") or []] == list(opciones):
            return None
        q = (f"mutation($f:ID!){{ updateProjectV2Field(input:{{ fieldId:$f, singleSelectOptions:[{lista}] }}){{ "
             f"projectV2Field{{ ... on ProjectV2FieldCommon{{ id }} }} }} }}")
        self.graphql(q, f=f["id"])
        self._campos = None
        return "opciones"

    def anadir(self, issue_node_id: str) -> str:
        q = """mutation($p:ID!,$c:ID!){ addProjectV2ItemById(input:{ projectId:$p, contentId:$c }){ item{ id } } }"""
        return self.graphql(q, p=self.id, c=issue_node_id)["addProjectV2ItemById"]["item"]["id"]

    def mover(self, item_id: str, estado: str) -> None:
        if estado not in ESTADOS:
            raise ErrorTablero(f"Estado desconocido {estado!r}")
        self.poner_opcion(item_id, CAMPO_ESTADO, estado)

    def sonda_escritura(self) -> None:
        """Crea y borra un borrador en el tablero: prueba de escritura sin tocar tarjetas reales."""
        q = """mutation($p:ID!){ addProjectV2DraftIssue(input:{ projectId:$p, title:"sonda de acceso (se borra sola)" }){
               projectItem{ id } } }"""
        item = self.graphql(q, p=self.id)["addProjectV2DraftIssue"]["projectItem"]["id"]
        q = """mutation($p:ID!,$i:ID!){ deleteProjectV2Item(input:{ projectId:$p, itemId:$i }){ deletedItemId } }"""
        self.graphql(q, p=self.id, i=item)

    # ------------------------------------------------------------------ siguiente paso
    def siguiente(self, repos: list[str], escribir: bool = False, items: list[dict] | None = None,
                  solapes: bool = True) -> dict:
        """Calcula el siguiente paso (`recomendar`) con las PR abiertas de `repos` y, con `escribir`, rellena o
        vacía el campo Siguiente solo en las tarjetas cuyo valor cambia. Devuelve la recomendación con
        `escritas` (número de escrituras; None si no se escribió) y `error_prs` si no se pudieron leer las PR.
        `solapes` (config `solapes.respetar`): distintivo 🟢/🟡 de las tarjetas de To Do."""
        items = self.items() if items is None else items
        prs, error, sin_prs = {}, None, set()
        for repo in repos:
            try:
                for n, info in prs_abiertas(repo, self.gh_bin, self.env).items():
                    prs[(repo.lower(), n)] = info
            except ErrorTablero as e:
                error = str(e)
                sin_prs.add(repo.lower())  # solo este repo queda sin comprobar solapes, como en su coordinador
        rec = recomendar(items, prs, solapes=solapes, repos_sin_prs=sin_prs)
        rec["error_prs"], rec["escritas"] = error, None
        if escribir and not error:
            rec["escritas"] = escribir_siguiente(self, items, rec)
        elif escribir and solapes:
            # Con `solapes.respetar: false` no hay distintivos y se conserva el comportamiento anterior: sin las
            # PR no se escribe nada. Con solapes activos, sin las PR, la recomendación de Review sería falsa y no se publica; pero las tarjetas de To Do sí
            # (su distintivo o, si tienen Bloqueo, «reanudar»): si no, el campo podría seguir diciendo 🟢 mientras
            # el coordinador retiene o ha bloqueado la tarjeta. Sin el número de orden, que depende de Review.
            todo = {_clave(it) for it in items if it.get("abierta") and it.get("estado") == TODO}
            parcial = {**rec, "tarjetas": {k: re.sub(r"^▶ \d+ · ", "▶ ", v) for k, v in rec["tarjetas"].items()}}
            rec["escritas"] = escribir_siguiente(self, items, parcial, solo=todo | set(rec["distintivos"]))
        return rec


# --------------------------------------------------------------------------- siguiente paso recomendado

VACIOS = ("", "_No response_", "-", "ninguna", "ninguno", "Ninguna", "Ninguno")
CONCLUSIONES_ROJAS = {"FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE"}
CONCLUSIONES_VERDES = {"SUCCESS", "NEUTRAL", "SKIPPED"}


def datos_cuerpo(cuerpo: str) -> dict:
    """Agente, archivos permitidos, dependencias y prueba de una issue con el formato de la plantilla."""
    secciones: dict[str, str] = {}
    actual = None
    for linea in (cuerpo or "").replace("\r\n", "\n").split("\n"):
        m = re.match(r"^#{2,4}\s+(.+?)\s*$", linea)
        if m:
            actual = m.group(1).strip().lower()
            secciones[actual] = ""
        elif actual is not None:
            secciones[actual] += linea + "\n"

    def v(titulo):
        x = secciones.get(titulo, "").strip()
        return "" if x in VACIOS else x
    return {"agente": v("agente").lower(),
            "archivos": [l.strip().strip("`").lstrip("-* ").strip().strip("`")
                         for l in v("archivos permitidos").splitlines() if l.strip()],
            "dependencias": [int(n) for n in re.findall(r"#(\d+)", v("dependencias"))],
            "prueba": v("comando de prueba").strip("`"),
            "subtareas": numeros_de_lista(v(SECCION_SUBTAREAS)),
            "madre": (numeros_de_lista(v(SECCION_MADRE)) or [None])[0]}


# --------------------------------------------------------------------------- tareas grandes y subtareas (#68)

SECCION_SUBTAREAS = "subtareas"      # «### Subtareas» de la madre: una línea «- #N título» por hija, en orden
SECCION_MADRE = "tarea madre"        # «### Tarea madre» de cada hija: «#N»
SIN_DIVIDIR = "sin-dividir"          # etiqueta: la tarea grande se hace entera, sin pasar por planificar


def numeros_de_lista(texto: str) -> list[int]:
    """Números de issue al principio de cada línea («- #12 título» o «#12»): un «#5» dentro de un título no cuenta."""
    salida = []
    for l in (texto or "").splitlines():
        m = re.match(r"^\s*(?:[-*+]\s*)?#(\d+)\b", l)
        if m and int(m.group(1)) not in salida:
            salida.append(int(m.group(1)))
    return salida


def sin_dividir(etiquetas) -> bool:
    return SIN_DIVIDIR in {str(e).strip().lower() for e in etiquetas or []}


def archivos_de_codigo(archivos: list[str]) -> list[str]:
    """Archivos permitidos que son código: sin README, docs ni ensayos (los mismos que no cuentan como solape)."""
    return [a for a in archivos or [] if a and not solape_inofensivo(a)]


def es_madre(it: dict) -> bool:
    """Tarjeta dividida en subtareas (su cuerpo tiene la sección «### Subtareas»)."""
    return bool(datos_cuerpo(it.get("cuerpo") or "")["subtareas"])


def hija_hecha(it: dict) -> bool:
    """Una subtarea cuenta como hecha solo cuando su issue está cerrada: una tarjeta movida a Done o PRO con la issue
    aún abierta no basta (la madre se cerraría antes que su última hija)."""
    return it.get("abierta") is False


def progreso_subtareas(madre: dict, items: list[dict]) -> dict | None:
    """{"total", "hechas", "hijas": [{numero, estado, hecha}]} de una madre; None si no está dividida. Una hija que no
    está en `items` (fuera del tablero) queda con `hecha` None: quien llama decide si la consulta aparte."""
    hijas = datos_cuerpo(madre.get("cuerpo") or "")["subtareas"]
    if not hijas:
        return None
    repo = (madre.get("repo") or "").lower()
    indice = {(it["repo"].lower(), it["numero"]): it for it in items if it.get("repo")}
    lista = []
    for n in hijas:
        it = indice.get((repo, n))
        lista.append({"numero": n, "estado": it.get("estado") if it else None,
                      "hecha": hija_hecha(it) if it else None})
    return {"total": len(hijas), "hechas": sum(1 for x in lista if x["hecha"]), "hijas": lista}


def texto_dividida(p: dict) -> str:
    """Campo Siguiente de una madre (#192): «🧩 dividida x/N», x hijas hechas de N, en cualquier columna."""
    return f"🧩 dividida {p['hechas']}/{p['total']}"


def solape_inofensivo(ruta: str) -> bool:
    """README, docs y ensayos los tocan casi todas las tareas y se reconcilian sin problema: no hacen esperar."""
    r = ruta.strip().lstrip("./").lower()
    base = r.rsplit("/", 1)[-1]
    return base.startswith("readme") or r.startswith("docs/") or "/docs/" in r or "ensayo" in base


def archivos_compartidos(a: list[str], b: list[str]) -> list[str]:
    """Archivos (o patrones) que comparten dos listas, sin contar los de solape inofensivo."""
    comunes = set()
    for x in a:
        for y in b:
            if x == y or fnmatch.fnmatchcase(x, y) or fnmatch.fnmatchcase(y, x):
                concreto = y if any(c in x for c in "*?[") else x
                if not (solape_inofensivo(x) or solape_inofensivo(y)):
                    comunes.add(concreto)
    return sorted(comunes)


ORDEN_LIBRE = "orden:libre"   # etiqueta: la tarjeta de To Do arranca aunque comparta archivos con trabajo en curso


def orden_libre(etiquetas) -> bool:
    return ORDEN_LIBRE in {str(e).strip().lower() for e in etiquetas or []}


def respetar_solapes(cfg: dict | None) -> bool:
    """`solapes.respetar` del config.json (por defecto sí; «false», «no», 0… lo apagan)."""
    solapes = (cfg or {}).get("solapes")
    valor = solapes.get("respetar", True) if isinstance(solapes, dict) else True
    if isinstance(valor, str):
        return valor.strip().lower() not in ("false", "0", "no", "off", "falso", "")
    return valor is None or bool(valor)


def ocupantes(items: list[dict], prs: dict[tuple[str, int], dict]) -> list[dict]:
    """Trabajo que ocupa archivos para la cola de To Do: las PR abiertas (sus archivos cambiados) y las tarjetas en
    Doing que aún no tienen PR (sus archivos permitidos). [{repo, numero, pr, archivos, donde}]."""
    salida, con_pr = [], set()
    for (repo, n), pr in prs.items():
        con_pr.add((repo, n))
        salida.append({"repo": repo, "numero": n, "pr": pr.get("pr"), "archivos": pr.get("archivos") or [],
                       "donde": "pr"})
    for it in items:  # una madre dividida no ocupa archivos: los ocupan sus subtareas
        if it.get("abierta") and it.get("estado") == DOING and _clave(it) not in con_pr and not es_madre(it):
            salida.append({"repo": it["repo"].lower(), "numero": it["numero"], "pr": None,
                           "archivos": datos_cuerpo(it.get("cuerpo") or "")["archivos"], "donde": "doing"})
    return salida


def motivo_cola(repo: str, numero: int, archivos: list[str], ocupado: list[dict],
                por_delante: list[dict] = ()) -> dict | None:
    """Por qué una tarjeta de To Do espera en la cola (None si es independiente y puede arrancar).

    Espera si comparte archivos (salvo README/docs/ensayos) con una PR abierta, una tarea en curso o una tarjeta
    que va antes en To Do (`por_delante`: [{repo, numero, archivos}]). Devuelve {tras, pr, archivos, texto}."""
    repo = repo.lower()
    for o in ocupado:  # solo el trabajo del mismo repo: un archivo con igual nombre en otro repo no es solape
        if o["repo"].lower() != repo or o["numero"] == numero:
            continue
        c = archivos_compartidos(archivos, o["archivos"])
        if not c:
            continue
        lista = ", ".join(c[:3])
        if o["donde"] == "pr":
            texto = f"🟡 en cola tras #{o['numero']}: comparte {lista} con su PR #{o['pr']} (arranca al integrarla)"
        else:
            texto = f"🟡 en cola tras #{o['numero']}: comparte {lista} con esa tarea en curso"
        return {"tras": o["numero"], "pr": o["pr"], "archivos": c, "texto": texto,
                "donde": "pr" if o["donde"] == "pr" else "doing"}
    for o in por_delante:
        if o["repo"].lower() != repo or o["numero"] == numero:
            continue
        c = archivos_compartidos(archivos, o["archivos"])
        if c:
            return {"tras": o["numero"], "pr": None, "archivos": c, "donde": "todo",
                    "texto": f"🟡 en cola tras #{o['numero']}: comparte {', '.join(c[:3])} y va antes en To Do"}
    return None


def resumen_ci(rollup: list[dict] | None) -> str:
    """statusCheckRollup → «verde», «rojo», «pendiente» o «sin_ci» (la PR no tiene checks)."""
    if not rollup:
        return "sin_ci"
    pendiente = False
    for c in rollup:
        concl = (c.get("conclusion") or c.get("state") or "").upper()
        if concl in CONCLUSIONES_ROJAS:
            return "rojo"
        estado = (c.get("status") or "COMPLETED").upper()
        if estado != "COMPLETED" or concl not in CONCLUSIONES_VERDES:
            pendiente = True
    return "pendiente" if pendiente else "verde"


def prs_abiertas(repo: str, gh_bin: list[str] | None = None, env: dict | None = None) -> dict[int, dict]:
    """PR abiertas de `repo` por número de issue (rama …/issue-N o «Closes #N»): CI, conflicto y archivos."""
    r = _gh(gh_bin or ["gh"], "pr", "list", "--repo", repo, "--state", "open", "--limit", "100", "--json",
            "number,url,headRefName,body,isDraft,mergeable,statusCheckRollup,files", env=env)
    if r.returncode != 0:
        raise ErrorTablero(f"gh pr list {repo} falló: {(r.stderr or r.stdout).strip()[:300]}")
    salida: dict[int, dict] = {}
    for p in json.loads(r.stdout or "[]"):
        m = re.search(r"issue-(\d+)$", p.get("headRefName") or "")
        nums = [int(m.group(1))] if m else \
            [int(n) for n in re.findall(r"(?i)\b(?:closes|fixes|resolves)\s+#(\d+)", p.get("body") or "")]
        info = {"pr": p["number"], "url": p.get("url"), "ci": resumen_ci(p.get("statusCheckRollup")),
                "borrador": bool(p.get("isDraft")), "conflicto": p.get("mergeable") == "CONFLICTING",
                "archivos": [f["path"] for f in p.get("files") or [] if f and f.get("path")]}
        for n in nums:
            salida.setdefault(n, info)
    return salida


def _clave(it: dict) -> tuple[str, int]:
    return (it["repo"].lower(), it["numero"])


def recomendar(items: list[dict], prs: dict[tuple[str, int], dict], solapes: bool = True,
               prs_ok: bool = True, repos_sin_prs: set[str] | None = None) -> dict:
    """Siguiente paso para Óscar a partir de las tarjetas (`Tablero.items()`) y sus PR abiertas.

    Orden de las acciones: 1) integrar las PR en Review con CI verde (las de una cadena, dependencia primero);
    2) arreglar PR con conflictos o CI en rojo; 3) reanudar tarjetas bloqueadas; 4) pasar a To Do las de Planning
    que pueden empezar ya. Una de Planning espera («⏸») si su dependencia no está integrada o si comparte
    archivos (salvo README/docs/ensayos) con una PR abierta, una tarea en curso o en cola, u otra recomendada antes.
    Con `solapes`, cada tarjeta de To Do lleva su distintivo: 🟢 independiente / orden libre, o 🟡 en cola tras la
    tarea (PR abierta, en curso o antes en To Do) con la que comparte archivos; la cola del coordinador aplica la
    misma regla (`motivo_cola`). Con `prs_ok` falso (no se pudieron leer las PR abiertas) ninguna tarjeta sin
    «orden:libre» se anuncia 🟢: queda 🟡 sin comprobar, igual que la deja el coordinador. Con `repos_sin_prs`,
    lo mismo solo para las tarjetas de esos repos (cuyo listado falló): las demás se comprueban normalmente.
    Devuelve {"acciones": [...], "esperas": [...], "en_cola": [...], "tarjetas": {(repo, n): texto del campo
    Siguiente}, "distintivos": {(repo, n): {tipo, texto, motivo}}, "resumen"}.
    """
    sin_prs = {r.lower() for r in repos_sin_prs or ()}
    por_clave = {_clave(it): it for it in items}
    datos = {_clave(it): datos_cuerpo(it.get("cuerpo") or "") for it in items}
    orden = lambda it: (rango_prioridad(it.get("prioridad")), it.get("creada") or "", it["numero"])  # noqa: E731
    # Madres divididas en subtareas (#68): no se recomiendan ni ocupan archivos; su campo dice cuánto llevan.
    madres = {_clave(it): it for it in items if it["abierta"] and datos[_clave(it)]["subtareas"]}
    activas = sorted((it for it in items if it["abierta"] and it["estado"] in (PLANNING, TODO, DOING, REVIEW)
                      and _clave(it) not in madres), key=orden)
    textos: dict[tuple[str, int], str] = {}
    for k, it in madres.items():
        textos[k] = texto_dividida(progreso_subtareas(it, items))
    acciones: list[dict] = []
    esperas: list[dict] = []
    en_cola: list[dict] = []
    distintivos: dict[tuple[str, int], dict] = {}

    def agente(it):
        return next((e.split(":", 1)[1] for e in it["etiquetas"] if e.startswith("agent:")), None) \
            or datos[_clave(it)]["agente"] or None

    def accion(it, tipo, texto, comando=None):
        acciones.append({"tipo": tipo, "numero": it["numero"], "repo": it["repo"], "texto": texto,
                         "comando": comando, "url": (prs.get(_clave(it)) or {}).get("url") or it.get("url")})
        textos[_clave(it)] = (len(acciones), texto)

    def espera(it, motivo):
        esperas.append({"numero": it["numero"], "repo": it["repo"], "texto": motivo, "url": it.get("url")})
        textos[_clave(it)] = f"⏸ {motivo}"

    def deps_sin_integrar(it):
        """(#dep, dónde está) de las dependencias que aún no están integradas (Done/PRO o cerradas)."""
        faltan = []
        for d in datos[_clave(it)]["dependencias"]:
            dep = por_clave.get((it["repo"].lower(), d))
            if dep and dep["abierta"] and dep["estado"] not in (DONE, PRO):
                faltan.append((d, "en review, sin integrar" if dep["estado"] == REVIEW else f"en {dep['estado'] or 'sin estado'}"))
        return faltan

    def titulo(it):
        t = it.get("titulo") or ""
        return t if len(t) <= 60 else t[:59] + "…"

    # Trabajo ya autorizado (To Do, también bloqueado: se reanudará), en curso o en Review: sus archivos (los de
    # la PR si se conocen; si no, los permitidos) están ocupados.
    ocupados = []  # (tarjeta, archivos, descripción)
    for it in activas:
        if it["estado"] in (TODO, DOING, REVIEW):
            pr = prs.get(_clave(it))
            archivos = (pr or {}).get("archivos") or datos[_clave(it)]["archivos"]
            donde = "en curso" if it["estado"] == DOING else "bloqueada" if it["bloqueo"] else \
                "en cola" if it["estado"] == TODO else it["estado"]
            desc = f"la PR #{pr['pr']} (#{it['numero']})" if pr else f"#{it['numero']} ({donde})"
            ocupados.append((it, archivos, desc))

    # 1-2) Testing / Review: integrar en orden de cadena, o arreglar la PR.
    review = [it for it in activas if it["estado"] == REVIEW]
    pendientes_review = {it["numero"] for it in review}
    ordenadas = []
    while review:  # dependencias primero; a igualdad, prioridad y antigüedad
        sig = next((it for it in review if not any(d in pendientes_review for d, _ in deps_sin_integrar(it))),
                   review[0])
        review.remove(sig)
        pendientes_review.discard(sig["numero"])
        ordenadas.append(sig)
    arreglos, a_integrar = [], set()
    for it in ordenadas:
        pr = prs.get(_clave(it))
        n = it["numero"]
        if not pr:
            textos[_clave(it)] = "🔍 revisar en GitHub: no encuentro su PR abierta"
            continue
        if pr["conflicto"]:
            arreglos.append((it, f"PR #{pr['pr']} con conflictos: reanudar {n} --desde agente", f"reanudar {n} --desde agente"))
        elif pr["ci"] == "rojo":
            arreglos.append((it, f"CI en rojo en la PR #{pr['pr']}: reanudar {n} --desde agente", f"reanudar {n} --desde agente"))
        elif pr["ci"] == "pendiente" or pr["borrador"]:
            textos[_clave(it)] = f"⏳ espera la CI de la PR #{pr['pr']}"
        else:
            bloquea = [(d, donde) for d, donde in deps_sin_integrar(it) if (it["repo"].lower(), d) not in a_integrar]
            if bloquea:
                espera(it, f"espera dependencia #{bloquea[0][0]} ({bloquea[0][1]}) antes de integrar")
            else:
                a_integrar.add(_clave(it))
                accion(it, "integrar", f"integrar la PR #{pr['pr']} (#{n} {titulo(it)})")
    for it, texto, comando in arreglos:
        accion(it, "arreglar", texto, comando)

    # 3) Bloqueadas en To Do / Doing: reanudar. Las de To Do sin bloqueo llevan su distintivo de la cola (con
    # `solapes`): 🟢 independiente (arranca en cuanto le toque) o 🟡 en cola tras otra que toca lo mismo.
    ocupado = ocupantes(items, prs) if solapes else []
    por_delante: list[dict] = []
    for it in activas:
        if it["estado"] in (TODO, DOING) and it["bloqueo"]:
            accion(it, "reanudar", f"reanudar {it['numero']} (#{it['numero']} {titulo(it)})", f"reanudar {it['numero']}")
        elif it["estado"] == DOING:
            textos[_clave(it)] = f"⚙ en curso ({agente(it) or '?'})"
        elif it["estado"] == TODO:
            faltan = deps_sin_integrar(it)
            nota = f"; ojo: #{faltan[0][0]} está {faltan[0][1]}" if faltan else ""
            quien = agente(it) or "el equipo"
            if not solapes:
                textos[_clave(it)] = f"⏳ en cola: la cogerá {quien}{nota}"
                continue
            # Como el coordinador: una dependencia que aún no está en Review ni integrada la deja fuera antes de
            # mirar solapes, así que tampoco ocupa sus archivos para las que van detrás.
            bloquean = [(d, donde) for d, donde in faltan if not donde.startswith("en review")]
            if bloquean:
                motivo = f"🟡 espera dependencia #{bloquean[0][0]} ({bloquean[0][1]})"
                textos[_clave(it)] = motivo
                distintivos[_clave(it)] = {"tipo": "en_cola", "texto": f"🟡 espera dependencia #{bloquean[0][0]}",
                                           "motivo": motivo, "tras": bloquean[0][0]}
                en_cola.append({"numero": it["numero"], "repo": it["repo"], "texto": motivo, "tras": bloquean[0][0],
                                "causa": "dependencia", "url": it.get("url")})
                continue
            archivos = datos[_clave(it)]["archivos"]
            if orden_libre(it["etiquetas"]):
                # como en el coordinador: arranca sin esperar, pero ocupa sus archivos para las que van detrás
                por_delante.append({"repo": it["repo"], "numero": it["numero"], "archivos": archivos})
                textos[_clave(it)] = f"🟢 orden libre: la cogerá {quien} aunque comparta archivos{nota}"
                distintivos[_clave(it)] = {"tipo": "libre", "texto": "🟢 orden libre", "motivo": textos[_clave(it)]}
                continue
            if not prs_ok or it["repo"].lower() in sin_prs:
                # sin las PR abiertas de su repo el coordinador no arranca a ciegas: tampoco se anuncia 🟢
                # el motivo empieza por el distintivo, como «🟡 en cola tras #N: …», y es lo que llega a Siguiente
                motivo = ("🟡 en cola: sin comprobar solapes (no pude leer las PR abiertas de su repo); "
                          "se comprueba en la próxima vuelta")
                textos[_clave(it)] = motivo
                distintivos[_clave(it)] = {"tipo": "en_cola", "texto": "🟡 en cola: sin comprobar solapes",
                                           "motivo": motivo, "tras": None}
                en_cola.append({"numero": it["numero"], "repo": it["repo"], "texto": motivo, "tras": None,
                                "causa": "sin_prs", "url": it.get("url")})
                continue
            m = motivo_cola(it["repo"], it["numero"], archivos, ocupado, por_delante)
            por_delante.append({"repo": it["repo"], "numero": it["numero"], "archivos": archivos})
            if m:
                textos[_clave(it)] = m["texto"]
                distintivos[_clave(it)] = {"tipo": "en_cola", "texto": f"🟡 en cola tras #{m['tras']}",
                                           "motivo": m["texto"], "tras": m["tras"]}
                causa = {"pr": "pr", "doing": "en_curso", "todo": "por_delante"}[m["donde"]]
                en_cola.append({"numero": it["numero"], "repo": it["repo"], "texto": m["texto"], "tras": m["tras"],
                                "causa": causa, "url": it.get("url")})
            else:
                textos[_clave(it)] = f"🟢 independiente: la cogerá {quien}{nota}"
                distintivos[_clave(it)] = {"tipo": "independiente", "texto": "🟢 independiente",
                                           "motivo": textos[_clave(it)]}

    # 4) Planning: pasar a To Do lo que puede empezar ya; el resto espera con su motivo.
    recomendadas = []  # (tarjeta, archivos)
    for it in activas:
        if it["estado"] != PLANNING:
            continue
        d = datos[_clave(it)]
        falta = [n for n, v in (("agente", agente(it)), ("archivos permitidos", d["archivos"]),
                                ("comando de prueba", d["prueba"])) if not v]
        if falta:
            textos[_clave(it)] = f"✎ completar la issue: falta {', '.join(falta)}"
            continue
        deps = deps_sin_integrar(it)
        if deps:
            espera(it, f"espera dependencia #{deps[0][0]} ({deps[0][1]})")
            continue
        choque = next(((desc, c) for otra, archivos, desc in ocupados if otra is not it
                       for c in [archivos_compartidos(d["archivos"], archivos)] if c), None)
        if choque:
            espera(it, f"espera: comparte {', '.join(choque[1][:3])} con {choque[0]}")
            continue
        previa = next(((otra, c) for otra, archivos in recomendadas
                       for c in [archivos_compartidos(d["archivos"], archivos)] if c), None)
        if previa:
            espera(it, f"espera a #{previa[0]['numero']}: comparte {', '.join(previa[1][:3])}")
            continue
        recomendadas.append((it, d["archivos"]))
        if it["bloqueo"]:  # Bloqueo antiguo: pasarla a To Do no basta (la cola la salta); reanudar lo retira
            accion(it, "reanudar", f"reanudar {it['numero']} (#{it['numero']} {titulo(it)}, tiene un Bloqueo antiguo)",
                   f"reanudar {it['numero']}")
        else:
            accion(it, "todo", f"pasar #{it['numero']} a To Do ({titulo(it)})")

    tarjetas = {}
    for it in items:
        t = textos.get(_clave(it), "")
        if isinstance(t, tuple):
            t = f"▶ {t[0]} · {t[1]}"
        tarjetas[_clave(it)] = t
    if acciones:
        resumen = f"Siguiente paso: {acciones[0]['texto']}"
    elif any(it["estado"] == DOING for it in activas):
        resumen = "Nada que hacer ahora: el equipo está trabajando"
    elif en_cola and all(_clave(it) in distintivos and distintivos[_clave(it)]["tipo"] == "en_cola"
                         for it in activas if it["estado"] == TODO and not it["bloqueo"]):
        # El resumen nombra lo que esperan de verdad (los motivos de sus tarjetas), no siempre una PR por integrar.
        motivos = {"pr": "a que se integre la PR con la que chocan",
                   "en_curso": "a que termine la tarea en curso con la que chocan",
                   "por_delante": "a otra tarjeta de To Do que va antes y toca lo mismo",
                   "dependencia": "a que avance una dependencia que aún no está en Review",
                   "sin_prs": "a poder leer las PR abiertas para comprobar solapes"}
        causas = {e.get("causa") for e in en_cola}
        partes = [t for c, t in motivos.items() if c in causas]
        resumen = ("Nada que hacer ahora: las tareas de To Do esperan en cola " + "; otras, ".join(partes)
                   if partes else "Nada que hacer ahora: las tareas de To Do esperan en cola (mira el motivo de cada tarjeta)")
    elif any(it["estado"] == TODO for it in activas):
        resumen = "Nada que hacer ahora: hay tareas en To Do (arranca el equipo si está parado)"
    elif esperas:
        resumen = "Nada que hacer ahora: todo lo de Planning está esperando (mira el motivo de cada tarjeta)"
    else:
        resumen = "Nada pendiente: crea tareas o pasa propuestas de Backlog a Planning"
    return {"acciones": acciones, "esperas": esperas, "en_cola": en_cola, "tarjetas": tarjetas,
            "distintivos": distintivos, "resumen": resumen}


def escribir_siguiente(t: Tablero, items: list[dict], rec: dict, solo: set | None = None) -> int:
    """Rellena o vacía el campo Siguiente de cada tarjeta solo si cambia (con `solo`, únicamente las tarjetas de
    esas claves). Devuelve el número de escrituras."""
    if CAMPO_SIGUIENTE not in t.campos:
        raise ErrorTablero(f"El tablero no tiene el campo {CAMPO_SIGUIENTE!r}: python3 tablero.py siguiente lo crea")
    escritas = 0
    for it in items:
        if solo is not None and _clave(it) not in solo:
            continue
        nuevo = rec["tarjetas"].get(_clave(it), "")
        if (it.get("siguiente") or "").strip() != nuevo.strip():
            t.poner_texto(it["item_id"], CAMPO_SIGUIENTE, nuevo)
            it["siguiente"] = nuevo
            escritas += 1
    return escritas


# --------------------------------------------------------------------------- agente asignado (campo Agente)

def clave_tarjeta(it: dict) -> str:
    """Clave de una tarjeta en el recuerdo de la sincronización del campo Agente: «owner/repo#N»."""
    return f"{it['repo'].lower()}#{it['numero']}"


def agente_por_etiquetas(etiquetas, etiqueta_de: dict[str, str]) -> str | None:
    """Agente cuya etiqueta lleva la tarjeta (`etiqueta_de`: agente → etiqueta). None si no hay una sola."""
    c = [n for n, e in etiqueta_de.items() if e in set(etiquetas or [])]
    return c[0] if len(c) == 1 else None


def plan_agentes(items: list[dict], etiqueta_de: dict[str, str], activos: list[str],
                 recuerdo: dict[str, str]) -> list[dict]:
    """Qué hacer con el campo Agente de cada tarjeta. La etiqueta `agent:*` es la fuente de verdad.

    `recuerdo` guarda el valor del campo que dejó la última sincronización («» = vacío): si el campo ha cambiado desde
    entonces y la etiqueta no, alguien ha elegido otro agente en el tablero (sin recuerdo de la tarjeta, se compara
    con el campo «### Agente» del cuerpo y, si tampoco lo hay, con la etiqueta). Ese cambio se aplica (etiqueta, campo
    Agente del cuerpo y comentario) si la tarjeta está abierta en Backlog, Planning o To Do y el agente está activo; si
    no, se revierte con un comentario. En cualquier otro caso gana la etiqueta (también si cambian las dos a la vez):
    el campo se rellena con su agente, o se vacía si no tiene una sola etiqueta de agente activo.

    Devuelve una acción por tarjeta: {"tipo": "al_dia"|"rellenar"|"aplicar"|"revertir", "it", "agente" (valor final
    del campo, «» = vacío), "etiqueta" (agente de la etiqueta o None), "pedido" (lo elegido en el campo), "motivo"}.
    """
    acciones = []
    for it in items:
        etq = agente_por_etiquetas(it.get("etiquetas"), etiqueta_de)
        objetivo = etq if etq in activos else ""
        campo = (it.get("agente_campo") or "").strip()
        previo = recuerdo.get(clave_tarjeta(it))
        base = {"it": it, "etiqueta": etq, "pedido": campo, "motivo": ""}
        if campo == objetivo:
            acciones.append({**base, "tipo": "al_dia", "agente": campo})
            continue
        if previo is None:
            # Sin recuerdo de esta tarjeta (primera sincronización, tarjeta nueva o recuerdo perdido), el testigo es el
            # campo «### Agente» del cuerpo: si coincide con el campo del tablero, quien cambió fue la etiqueta (gana
            # ella); si no, alguien eligió agente en el tablero. Sin cuerpo que lo diga, el campo no lo escribió ninguna
            # sincronización (las anota todas): es una elección hecha en el tablero.
            previo = datos_cuerpo(it.get("cuerpo") or "")["agente"] or objetivo
        cambio_campo = previo is not None and campo != previo and campo != ""
        # `previo` es el agente que decía la etiqueta en la última sincronización («» si no tenía uno activo). Si la
        # etiqueta sigue diciendo ese agente y solo se ha desactivado, la etiqueta no ha cambiado: lo elegido en el
        # campo entre medias se revierte con su comentario, no se borra en silencio.
        cambio_etiqueta = previo is not None and objetivo != previo and etq != previo
        if not cambio_campo or cambio_etiqueta:
            acciones.append({**base, "tipo": "rellenar", "agente": objetivo})
            continue
        if not it.get("abierta", True):
            motivo = "la issue está cerrada"
        elif it.get("estado") not in AGENTE_EDITABLE:
            motivo = (f"el agente solo se cambia en {', '.join(AGENTE_EDITABLE[:-1])} o {AGENTE_EDITABLE[-1]} "
                      f"(la tarjeta está en {it.get('estado') or 'sin estado'})")
        elif campo not in activos or campo not in etiqueta_de:
            motivo = f"`{campo}` no es un agente activo de este proyecto"
        else:
            acciones.append({**base, "tipo": "aplicar", "agente": campo})
            continue
        acciones.append({**base, "tipo": "revertir", "agente": objetivo, "motivo": motivo})
    return acciones


def _gh(gh_bin: list[str], *args, env=None) -> subprocess.CompletedProcess:
    exe = shutil.which(gh_bin[0])
    return subprocess.run(([exe] if exe else [gh_bin[0]]) + list(gh_bin[1:]) + list(args), capture_output=True,
                          text=True, encoding="utf-8", errors="replace", env=env or os.environ.copy(), timeout=120)


def comprobar_acceso(repo: str, owner: str, numero: int | None, owner_tipo: str = "user",
                     gh_bin: list[str] | None = None, env: dict | None = None, identidad: str = "") -> list[dict]:
    """Prueba cada permiso con la identidad real (el token que tenga `gh` en este proceso)."""
    gh_bin = gh_bin or ["gh"]
    res = []

    def anotar(recurso, ok, detalle, minimo, como):
        res.append({"recurso": recurso, "ok": ok, "detalle": detalle.strip()[:300], "permiso_minimo": minimo,
                    "comprobar": como, "identidad": identidad})

    r = _gh(gh_bin, "api", "user", "--jq", ".login", env=env)
    quien = r.stdout.strip() or "(token sin acceso a /user: típico de GITHUB_TOKEN)"
    identidad = identidad or quien
    r = _gh(gh_bin, "issue", "list", "--repo", repo, "--state", "all", "--limit", "1", "--json", "number", env=env)
    anotar(f"Issues de {repo} (lectura)", r.returncode == 0, r.stderr or "OK",
           "classic: repo · fine-grained: Issues read · GITHUB_TOKEN: issues: read",
           f"gh issue list --repo {repo} --limit 1")
    r = _gh(gh_bin, "api", f"repos/{repo}/dependabot/alerts?per_page=1&state=open", env=env)
    detalle = "OK" if r.returncode == 0 else (r.stderr or r.stdout)
    if "disabled" in detalle.lower():
        detalle = "Dependabot alerts desactivado en el repo: " + detalle
    anotar(f"Avisos Dependabot de {repo} (lectura)", r.returncode == 0, detalle,
           "classic: repo (incluye security_events) · fine-grained: Dependabot alerts read",
           f"gh api 'repos/{repo}/dependabot/alerts?per_page=1'")
    if numero:
        t = Tablero(owner, numero, owner_tipo, gh_bin, env)
        try:
            t.items()
            anotar(f"Tablero {owner}#{numero} (lectura)", True, "OK", "classic: read:project (o project)",
                   "python tablero.py verificar")
            try:
                t.sonda_escritura()
                anotar(f"Tablero {owner}#{numero} (escritura)", True, "OK (borrador creado y borrado)",
                       "classic: project", "python tablero.py verificar")
            except ErrorTablero as e:
                anotar(f"Tablero {owner}#{numero} (escritura)", False, str(e), "classic: project",
                       "gh auth refresh -s project && python tablero.py verificar")
        except ErrorTablero as e:
            anotar(f"Tablero {owner}#{numero} (lectura)", False, str(e), "classic: read:project (o project)",
                   "gh auth refresh -s project && python tablero.py verificar")
    return res
