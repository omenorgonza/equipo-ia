"""Acceso al GitHub Project v2 y recomendaciones para el coordinador y los workflows del equipo."""
from __future__ import annotations

from functools import cache
import fnmatch
import json
import os
import re
import subprocess
import shutil

from ci_lib import _orden_check, checks_por_repo as checks_por_repo, estado_ci as _estado_ci
from ci_lib import resumen_ci as resumen_ci  # Compatibilidad con el ensayo 06.

_CAMPOS_CI = "name context conclusion state status detailsUrl targetUrl startedAt createdAt headSha sha".split()
_terminadas: dict[str, dict] = {}


def estado_ci(rollup, sha: str | None = None, cancelada=None, sha_de=None, requeridos=None) -> dict:
    """ci_lib.estado_ci con tipos validados, SHA fiables y sin ejecución de referencia si es ambiguo (#344)."""
    if not isinstance(sha, (str, type(None))) or isinstance(rollup, list) and any(isinstance(c, dict) and any(
            not isinstance(c.get(k), (str, type(None))) for k in _CAMPOS_CI) for c in rollup):
        return dict(estado="ambiguo", motivo="checks ilegibles", ejecucion=None, checks={}, ambiguos=[])
    def fiable(c):  # idéntico a la cabeza, prefijo hexadecimal de 7+ o claramente distinto; si no, desconocido
        s = sha_de(c) if sha_de else c.get("headSha") or c.get("sha")
        hexa = isinstance(s, str) and all(re.fullmatch(r"[0-9a-fA-F]{7,}", x) for x in (s, sha))
        return s if isinstance(s, str) and s and (s == sha or hexa or s[:len(sha)] != sha[:len(s)]) else None
    r = _estado_ci(rollup, sha, cancelada, fiable if sha else None, requeridos)
    return dict(r, ejecucion=None) if r["estado"] == "ambiguo" else r


# --------------------------------------------------------------------------- campos y vistas del tablero
ESTADOS = ["Backlog", "Planning", "To Do", "Doing", "Testing / Review", "Done", "PRO"]
BACKLOG, PLANNING, TODO, DOING, REVIEW, DONE, PRO = ESTADOS
PRIORIDADES = ["P0 urgente", "P1 alta", "P2 normal", "P3 baja"]
CAMPO_ESTADO, CAMPO_PRIORIDAD, CAMPO_BLOQUEO, CAMPO_SIGUIENTE = "Estado", "Prioridad", "Bloqueo", "Siguiente"
CAMPOS_TEXTO = (CAMPO_BLOQUEO, CAMPO_SIGUIENTE)
CAMPO_AGENTE = "Agente"
SIN_AGENTE = "sin-agente-activo"   # única opción del campo Agente si no queda ningún agente activo (se revierte)
AGENTE_EDITABLE = (BACKLOG, PLANNING, TODO)  # columnas en las que el agente de una tarjeta se puede cambiar
NOMBRE_AGENTE_OK = re.compile(r"^[a-z0-9][a-z0-9._-]{0,39}$")
VISTA_TABLERO = "Tablero"
ARREGLO_AGRUPACION = f"Vista {VISTA_TABLERO} → Column by → {CAMPO_ESTADO} → Save"
ARREGLO_AGENTE_VISIBLE = (f"Vista {VISTA_TABLERO} → menú ▾ de la vista → Fields → marca {CAMPO_AGENTE} → Save "
                          f"(se verá y se podrá cambiar en cada tarjeta, también en el móvil)")


def rango_prioridad(valor: str | None) -> int:
    """P0 → 0 … P3 → 3; sin prioridad, después de P3."""
    return int(valor[1]) if valor and len(valor) >= 2 and valor[0] == "P" and valor[1].isdigit() else 9


def prioridad_por_codigo(codigo: str) -> str:
    return next((p for p in PRIORIDADES if p.startswith(codigo)), "P2 normal")


class ErrorTablero(RuntimeError):
    pass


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


def campos_visibles(vista: dict) -> list[str] | None:
    """Campos que muestra una vista (ProjectV2View.fields). None si la lectura no los trae."""
    if not isinstance((vista or {}).get("fields"), dict):
        return None
    return [n["name"] for n in vista["fields"].get("nodes") or [] if n and n.get("name")]


def aviso_agente_visible(info: dict) -> str | None:
    """Avisa si existe el campo Agente y la vista Tablero lo oculta. Solo se puede mostrar desde la interfaz."""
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
        self.gh_bin = [shutil.which(gh_bin[0]) or gh_bin[0], *gh_bin[1:]]
        self.env = env
        self._id = self._campos = None

    def graphql(self, query: str, **variables) -> dict:
        args = ["api", "graphql", "-f", f"query={query}"]
        for k, v in variables.items():
            if v is None:
                continue
            args += (["-F", f"{k}={v}"] if isinstance(v, int) and not isinstance(v, bool) else ["-f", f"{k}={v}"])
        r = _gh(self.gh_bin, *args, env=self.env)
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
        return next((it for it in self.items() if it["repo"].lower() == repo.lower() and it["numero"] == numero), None)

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
        """Sincroniza opciones en orden. Devuelve «creado», «opciones» si las sustituye o None si ya coinciden."""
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

    def siguiente(self, repos: list[str], escribir: bool = False, items: list[dict] | None = None,
                  solapes: bool = True, requeridos_por_repo: dict | None = None) -> dict:
        """Recomienda y, si se pide, actualiza Siguiente. Con solapes, comprueba archivos comunes en To Do.
        Añade escritas (número de cambios o None si no se escribe) y error_prs (último error al listar PR o None)."""
        items = self.items() if items is None else items
        prs, error, sin_prs = {}, None, set()
        for repo in repos:
            try:
                requeridos = (requeridos_por_repo or {}).get(repo.lower())
                for n, info in prs_abiertas(repo, self.gh_bin, self.env, requeridos=requeridos).items():
                    prs[(repo.lower(), n)] = info
            except ErrorTablero as e:
                error = str(e)
                sin_prs.add(repo.lower())  # solo este repo queda sin comprobar solapes, como en su coordinador
        rec = recomendar(items, prs, solapes=solapes, repos_sin_prs=sin_prs)
        rec["error_prs"], rec["escritas"] = error, None
        if escribir and not error:
            rec["escritas"] = escribir_siguiente(self, items, rec)
        elif escribir and solapes:
            # Sin las PR, Review sería falsa: solo se escriben las de To Do (para no dejar un 🟢 viejo), sin nº de orden.
            todo = {_clave(it) for it in items if it.get("abierta") and it.get("estado") == TODO}
            parcial = {**rec, "tarjetas": {k: re.sub(r"^▶ \d+ · ", "▶ ", v) for k, v in rec["tarjetas"].items()}}
            rec["escritas"] = escribir_siguiente(self, items, parcial, solo=todo | set(rec["distintivos"]))
        return rec


# --------------------------------------------------------------------------- siguiente paso recomendado
VACIOS = ("", "_No response_", "-", "ninguna", "ninguno", "Ninguna", "Ninguno")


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
ORDEN_LIBRE = "orden:libre"   # etiqueta: la tarjeta de To Do arranca aunque comparta archivos con trabajo en curso


def numeros_de_lista(texto: str) -> list[int]:
    """Números de issue al principio de cada línea («- #12 título» o «#12»): un «#5» dentro de un título no cuenta."""
    patron = re.compile(r"^\s*(?:[-*+]\s*)?#(\d+)\b")
    return list(dict.fromkeys(int(m[1]) for linea in (texto or "").splitlines() if (m := patron.match(linea))))


def sin_dividir(etiquetas) -> bool:
    return SIN_DIVIDIR in {str(e).strip().lower() for e in etiquetas or []}


def archivos_de_codigo(archivos: list[str]) -> list[str]:
    """Archivos permitidos que son código: sin README, docs ni ensayos (los mismos que no cuentan como solape)."""
    return [a for a in archivos or [] if a and not solape_inofensivo(a)]


def es_madre(it: dict) -> bool:
    """Tarjeta dividida en subtareas (su cuerpo tiene la sección «### Subtareas»)."""
    return bool(datos_cuerpo(it.get("cuerpo") or "")["subtareas"])


def hija_hecha(it: dict) -> bool:
    """Hecha solo con la issue cerrada: Done o PRO con la issue abierta no basta (la madre se cerraría antes)."""
    return it.get("abierta") is False


def progreso_subtareas(madre: dict, items: list[dict]) -> dict | None:
    """Total, hechas e hijas de una madre dividida. Las hijas fuera del tablero tienen hecha=None."""
    hijas = datos_cuerpo(madre.get("cuerpo") or "")["subtareas"]
    if not hijas:
        return None
    repo = (madre.get("repo") or "").lower()
    indice = {(it["repo"].lower(), it["numero"]): it for it in items if it.get("repo")}
    lista = [{"numero": n, "estado": it.get("estado") if it else None, "hecha": hija_hecha(it) if it else None}
             for n in hijas for it in [indice.get((repo, n))]]
    return {"total": len(hijas), "hechas": sum(1 for x in lista if x["hecha"]), "hijas": lista}


def texto_dividida(p: dict) -> str:
    """Campo Siguiente de una madre (#192): «🧩 dividida x/N», x hijas hechas de N, en cualquier columna."""
    return f"🧩 dividida {p['hechas']}/{p['total']}"


# --------------------------------------------------------------------------- solapes y cola de To Do
def solape_inofensivo(ruta: str) -> bool:
    """README, docs y ensayos los tocan casi todas las tareas y se reconcilian sin problema: no hacen esperar."""
    r = ruta.strip().lstrip("./").lower()
    base = r.rsplit("/", 1)[-1]
    return base.startswith("readme") or r.startswith("docs/") or "/docs/" in r or "ensayo" in base


def archivos_compartidos(a: list[str], b: list[str]) -> list[str]:
    """Archivos (o patrones) que comparten dos listas, sin contar los de solape inofensivo."""
    return sorted({y if any(c in x for c in "*?[") else x
                   for x in a if not solape_inofensivo(x) for y in b if not solape_inofensivo(y)
                   if x == y or fnmatch.fnmatchcase(x, y) or fnmatch.fnmatchcase(y, x)})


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
    """Lo que ocupa archivos en la cola: PR abiertas y tarjetas en Doing sin PR ([{repo, numero, pr, archivos…}])."""
    salida = [{"repo": repo, "numero": n, "pr": pr.get("pr"), "archivos": pr.get("archivos") or [], "donde": "pr"}
              for (repo, n), pr in prs.items()]
    for it in items:  # una madre dividida no ocupa archivos: los ocupan sus subtareas
        if it.get("abierta") and it.get("estado") == DOING and _clave(it) not in prs and not es_madre(it):
            salida.append({"repo": it["repo"].lower(), "numero": it["numero"], "pr": None,
                           "archivos": datos_cuerpo(it.get("cuerpo") or "")["archivos"], "donde": "doing"})
    return salida


def resumir_detalles(detalles: list[str], separador: str = " · ") -> str:
    """Muestra hasta tres detalles en 160 caracteres y cuenta los omitidos."""
    for cantidad in range(min(3, len(detalles)), 0, -1):
        texto = separador.join(detalles[:cantidad])
        resto = len(detalles) - cantidad
        sufijo = f"{separador}+{resto} más" if resto else ""
        limite = 160 - len(sufijo)
        if len(texto) <= limite:
            return texto + sufijo
        if cantidad == 1:  # Conserva la referencia a la PR al final de un solape largo.
            return texto[:limite - 61] + "…" + texto[-60:] + sufijo
    return ""


def motivo_cola(repo: str, numero: int, archivos: list[str], ocupado: list[dict],
                por_delante: list[dict] = ()) -> dict | None:
    """Devuelve el primer bloqueo y un resumen de los solapes del mismo repositorio."""
    for grupo, en_todo in ((ocupado, False), (por_delante, True)):
        detalles = []
        for o in grupo:
            if o["repo"].lower() != repo.lower() or o["numero"] == numero:
                continue
            comunes = archivos_compartidos(archivos, o["archivos"])
            if not comunes:
                continue
            donde = "todo" if en_todo else "pr" if o["donde"] == "pr" else "doing"
            if not detalles:
                primero = {"tras": o["numero"], "pr": None if en_todo else o["pr"], "archivos": comunes, "donde": donde}
            con = f"con su PR #{o['pr']}" if donde == "pr" else "con esa tarea en curso"
            if en_todo:
                con = "y va antes en To Do"
            detalles.append(f"tras #{o['numero']}: comparte {', '.join(comunes[:3])} {con}")
            if en_todo:
                break
        if detalles:
            return {**primero, "texto": "🟡 en cola " + resumir_detalles(detalles)}


# --------------------------------------------------------------------------- PR abiertas y CI
def prs_abiertas(repo: str, gh_bin: list[str] | None = None, env: dict | None = None, requeridos=None) -> dict[int, dict]:
    """PR abiertas de `repo` por número de issue (rama …/issue-N o «Closes #N»): CI, conflicto y archivos."""
    r = _gh(gh_bin or ["gh"], "pr", "list", "--repo", repo, "--state", "open", "--limit", "100", "--json",
            "number,url,headRefName,headRefOid,body,isDraft,mergeable,statusCheckRollup,files", env=env)
    if r.returncode != 0:
        raise ErrorTablero(f"gh pr list {repo} falló: {(r.stderr or r.stdout).strip()[:300]}")
    salida, runs, terminadas, anteriores = {}, {}, {}, _terminadas.get(repo.lower(), {})
    def consultar(*args):
        try:
            resp = _gh(gh_bin or ["gh"], *args, env=env)
            datos = json.loads(resp.stdout) if not resp.returncode else {"sin_acceso": True}
            return datos if isinstance(datos, dict) else {}
        except (OSError, subprocess.TimeoutExpired):
            return {"sin_acceso": True}
        except ValueError:
            return {}

    def ejecucion(c):
        rid, fecha, url = _orden_check(c)
        if not rid or requeridos is not None and (c.get("name") or c.get("context")) not in requeridos:
            return {}
        # Un reintento conserva el run_id, pero cambia el job.
        clave = sha, url, fecha
        if clave in anteriores:
            return terminadas.setdefault(clave, anteriores[clave])
        if rid not in runs:
            runs[rid] = consultar("api", f"repos/{repo}/actions/runs/{rid}")
        run = runs[rid]
        if run.get("status") == "completed" and run.get("conclusion") and run.get("head_sha") and (fecha or "/job/" in url):
            terminadas[clave] = run
        return run

    @cache
    def confirmar(numero):
        # Sin SHA en la lista, el doble ya incluye la cabeza al consultar los checks sin simular un commit.
        campos = "headRefOid,statusCheckRollup" if sha else "statusCheckRollup"
        vista = consultar("pr", "view", str(numero), "--repo", repo, "--json", campos)
        head = vista.get("headRefOid") if vista.get("statusCheckRollup") == rollup else None
        return head if isinstance(head, str) and head and (not sha or head == sha) else None

    def sha_de(c):
        run = ejecucion(c)
        if run.get("status") == "completed" and not run.get("conclusion"):
            return None
        valor = run.get("head_sha", c.get("headSha") or c.get("sha"))
        if not valor:
            return sha_confirmado or (confirmar(p["number"]) if run.get("sin_acceso") else None)
        return valor if isinstance(valor, str) and ("head_sha" not in run or isinstance(run.get("status"), str)) else None

    cierres = re.compile(r"\b(?:closes|fixes|resolves)\s+#(\d+)", re.I)
    for p in json.loads(r.stdout or "[]"):
        nums = re.findall(r"issue-(\d+)$", p.get("headRefName") or "") or cierres.findall(p.get("body") or "")
        if not nums:
            continue
        sha, rollup = p.get("headRefOid"), p.get("statusCheckRollup")
        borrador, conflicto = bool(p.get("isDraft")), p.get("mergeable") == "CONFLICTING"
        sha_confirmado = confirmar(p["number"]) if rollup and not (sha or conflicto) else None
        sha = sha or sha_confirmado
        if not sha and rollup:
            ci = dict(estado="ambiguo", motivo="SHA de la PR desconocido", ejecucion=None)
        else:
            ci = estado_ci(rollup, sha, lambda c: ejecucion(c).get("conclusion") == "cancelled", sha_de, requeridos)
        info = {"pr": p["number"], "url": p.get("url"), "ci": ci["estado"], "ci_motivo": ci["motivo"],
                "ci_ejecucion": ci["ejecucion"], "borrador": borrador, "conflicto": conflicto,
                "archivos": [f["path"] for f in p.get("files") or [] if f and f.get("path")]}
        for n in nums:
            salida.setdefault(int(n), info)
    _terminadas[repo.lower()] = terminadas
    return salida


# --------------------------------------------------------------------------- recomendaciones del tablero
def _clave(it: dict) -> tuple[str, int]:
    return (it["repo"].lower(), it["numero"])


def titulo(it: dict) -> str:
    """Recorta el título de la tarjeta a un máximo de 60 caracteres."""
    t = it.get("titulo") or ""
    return t if len(t) <= 60 else t[:59] + "…"


def recomendar(items: list[dict], prs: dict[tuple[str, int], dict], solapes: bool = True,
               prs_ok: bool = True, repos_sin_prs: set[str] | None = None, topes=(), pendientes=None) -> dict:
    """Siguiente paso para Óscar (integrar, arreglar, reanudar, pasar a To Do) y distintivo 🟢/🟡 de la cola.
    Sin PR legibles (`prs_ok` falso o repo en `repos_sin_prs`) nada se anuncia 🟢."""
    sin_prs = {r.lower() for r in repos_sin_prs or ()}
    por_clave = {_clave(it): it for it in items}
    datos = {_clave(it): datos_cuerpo(it.get("cuerpo") or "") for it in items}
    orden = lambda it: (rango_prioridad(it.get("prioridad")), it.get("creada") or "", it["numero"])  # noqa: E731
    # Madres divididas en subtareas (#68): no se recomiendan ni ocupan archivos; su campo dice cuánto llevan.
    madres = {_clave(it): it for it in items if it["abierta"] and datos[_clave(it)]["subtareas"]}
    activas = sorted((it for it in items if it["abierta"] and it["estado"] in (PLANNING, TODO, DOING, REVIEW)
                      and _clave(it) not in madres), key=orden)
    textos = {k: texto_dividida(progreso_subtareas(it, items)) for k, it in madres.items()}
    acciones, esperas, en_cola, distintivos, motivos = [], [], [], {}, {}

    def agente(it):
        return next((e.split(":", 1)[1] for e in it["etiquetas"] if e.startswith("agent:")), None) \
            or datos[_clave(it)]["agente"] or None

    def accion(it, tipo, texto, comando=None):
        acciones.append({"tipo": tipo, "numero": it["numero"], "repo": it["repo"], "texto": texto,
                         "comando": comando, "url": (prs.get(_clave(it)) or {}).get("url") or it.get("url")})
        textos[_clave(it)] = (len(acciones), texto)

    def espera(it, motivo, tipo="solape"):
        motivos[_clave(it)] = tipo
        esperas.append({"numero": it["numero"], "repo": it["repo"], "texto": motivo, "url": it.get("url")})
        textos[_clave(it)] = f"⏸ {motivo}"

    def encolar(it, causa, tras, texto, motivo):
        k = _clave(it)
        motivos[k] = "dependencia" if causa == "dependencia" else "solape"
        textos[k] = motivo
        if solapes:
            distintivos[k] = {"tipo": "en_cola", "texto": texto, "motivo": motivo, "tras": tras}
        en_cola.append({"numero": it["numero"], "repo": it["repo"], "texto": motivo, "tras": tras,
                        "causa": causa, "url": it.get("url")})

    def deps_sin_integrar(it):
        """(#dep, dónde está) de las dependencias que aún no están integradas (Done/PRO o cerradas)."""
        faltan = []
        for d in datos[_clave(it)]["dependencias"]:
            dep = por_clave.get((it["repo"].lower(), d))
            if dep and dep["abierta"] and dep["estado"] not in (DONE, PRO):
                faltan.append((d, "en review, sin integrar" if dep["estado"] == REVIEW else f"en {dep['estado'] or 'sin estado'}"))
        return faltan

    def dependencia(repo, numero, nombre):
        pr = prs.get((repo.lower(), numero))
        return f"{nombre} (PR #{pr['pr']})" if pr else nombre

    def describir(it, deps):
        return resumir_detalles([f"{dependencia(it['repo'], n, f'#{n}')} ({estado})" for n, estado in deps], ", ")

    # Lo autorizado (To Do, también bloqueado), en curso o en Review ocupa sus archivos (los de la PR o los permitidos).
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
        k, n = _clave(it), it["numero"]
        pr = prs.get(k)
        if not pr:
            textos[_clave(it)] = "🔍 revisar en GitHub: no encuentro su PR abierta"
            continue
        if pr["conflicto"] or pr["ci"] == "rojo":
            motivos[k] = "fallo_real"
            comando = f"reanudar {n} --desde agente"
            fallo = f"PR #{pr['pr']} con conflictos" if pr["conflicto"] else f"CI en rojo en la PR #{pr['pr']}"
            arreglos.append((it, f"{fallo}: {comando}", comando))
        elif pr["ci"] in ("verde", "sin_ci") and not pr["borrador"] and f"{k[0]}#{pr['pr']}" in topes:
            espera(it, f"PR #{pr['pr']}: tope diario de integraciones alcanzado, espera a mañana", "tope")
        elif pr["ci"] != "verde" or pr["borrador"]:
            motivos[k] = "ci_pendiente"
            aviso = "⏳ espera" if pr["ci"] == "pendiente" else "🔍 revisa"
            if pr["borrador"]:
                textos[k] = f"⏳ PR #{pr['pr']} en borrador"
            else:
                textos[k] = f"{aviso} la CI de la PR #{pr['pr']}: {pr.get('ci_motivo', pr['ci'])}"
        else:
            bloquea = [(d, donde) for d, donde in deps_sin_integrar(it) if (it["repo"].lower(), d) not in a_integrar]
            if bloquea:
                espera(it, f"espera dependencia {describir(it, bloquea)} antes de integrar", "dependencia")
            else:
                motivos[k] = "pr_por_integrar"
                a_integrar.add(_clave(it))
                accion(it, "integrar", f"integrar la PR #{pr['pr']} (#{n} {titulo(it)})")
    for it, texto, comando in arreglos:
        accion(it, "arreglar", texto, comando)

    # 3) Bloqueadas en To Do / Doing: reanudar. Las de To Do sin bloqueo llevan su distintivo 🟢/🟡 (con `solapes`).
    ocupado, por_delante = (ocupantes(items, prs) if solapes else []), []
    for it in activas:
        k = _clave(it)
        pr = prs.get(k)
        if it["estado"] in (TODO, DOING) and pr and not pr["conflicto"] and pr["ci"] != "rojo" and (
                it["bloqueo"] or "").startswith(("CI en rojo", "La CI no terminó a tiempo")):
            if pr["ci"] == "verde" and not pr["borrador"]:
                motivos[k] = "pr_por_integrar"
                textos[k] = f"⏸ PR #{pr['pr']} en verde, pendiente de pasar a Review"
            else:
                motivos[k] = "ci_pendiente"
                textos[k] = f"⏳ espera la CI de la PR #{pr['pr']}: {pr.get('ci_motivo', pr['ci'])}"
        elif it["estado"] in (TODO, DOING) and it["bloqueo"]:
            motivos[k] = "fallo_real"
            accion(it, "reanudar", f"reanudar {it['numero']} (#{it['numero']} {titulo(it)})", f"reanudar {it['numero']}")
        elif it["estado"] == DOING:
            motivos[k] = "en_curso"
            textos[k] = f"⚙ en curso ({agente(it) or '?'})"
        elif it["estado"] == TODO:
            faltan = deps_sin_integrar(it)
            nota = f"; ojo: #{faltan[0][0]} está {faltan[0][1]}" if faltan else ""
            quien = agente(it) or "el equipo"
            # Como el coordinador: una dependencia aún fuera de Review la deja fuera antes de mirar solapes.
            bloquean = [(d, donde) for d, donde in faltan if not donde.startswith("en review")]
            externas = (pendientes or {}).get(k)
            if externas or bloquean:
                if externas:
                    numero, nombre = externas[0]["numero"], externas[0]["texto"]
                    detalle = resumir_detalles([
                        dependencia(d["repo"], d["numero"], d["texto"]) +
                        (f" (en {d['estado']})" if d["estado"] else " (fuera del tablero)") for d in externas], ", ")
                else:
                    numero = bloquean[0][0]
                    nombre, detalle = f"#{numero}", describir(it, bloquean)
                prefijo = "🟡 espera dependencia" if solapes else "⏳ espera dependencia"
                encolar(it, "dependencia", numero, f"{prefijo} {nombre}", f"{prefijo} {detalle}")
                continue
            if not solapes:
                textos[k] = f"⏳ en cola: la cogerá {quien}{nota}"
                continue
            archivos = datos[k]["archivos"]
            if orden_libre(it["etiquetas"]):
                # como en el coordinador: arranca sin esperar, pero ocupa sus archivos para las que van detrás
                por_delante.append({"repo": it["repo"], "numero": it["numero"], "archivos": archivos})
                textos[k] = f"🟢 orden libre: la cogerá {quien} aunque comparta archivos{nota}"
                distintivos[k] = {"tipo": "libre", "texto": "🟢 orden libre", "motivo": textos[k]}
                continue
            if not prs_ok or it["repo"].lower() in sin_prs:
                encolar(it, "sin_prs", None, "🟡 en cola: sin comprobar solapes",
                        "🟡 en cola: sin comprobar solapes (no pude leer las PR abiertas de su repo); "
                        "se comprueba en la próxima vuelta")
                continue
            m = motivo_cola(it["repo"], it["numero"], archivos, ocupado, por_delante)
            por_delante.append({"repo": it["repo"], "numero": it["numero"], "archivos": archivos})
            if m:
                causa = {"pr": "pr", "doing": "en_curso", "todo": "por_delante"}[m["donde"]]
                encolar(it, causa, m["tras"], f"🟡 en cola tras #{m['tras']}", m["texto"])
            else:
                textos[k] = f"🟢 independiente: la cogerá {quien}{nota}"
                distintivos[k] = {"tipo": "independiente", "texto": "🟢 independiente", "motivo": textos[k]}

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
            espera(it, f"espera dependencia {describir(it, deps)}", "dependencia")
            continue
        choques = [f"comparte {', '.join(c[:3])} con {desc}" for otra, archivos, desc in ocupados
                   if otra is not it and (c := archivos_compartidos(d["archivos"], archivos))]
        if choques:
            espera(it, "espera: " + resumir_detalles(choques))
            continue
        previa = next(((otra, c) for otra, archivos in recomendadas
                       for c in [archivos_compartidos(d["archivos"], archivos)] if c), None)
        if previa:
            espera(it, f"espera a #{previa[0]['numero']}: comparte {', '.join(previa[1][:3])}")
            continue
        recomendadas.append((it, d["archivos"]))
        if it["bloqueo"]:  # Bloqueo antiguo: pasarla a To Do no basta (la cola la salta); reanudar lo retira
            motivos[_clave(it)] = "fallo_real"
            accion(it, "reanudar", f"reanudar {it['numero']} (#{it['numero']} {titulo(it)}, tiene un Bloqueo antiguo)",
                   f"reanudar {it['numero']}")
        else:
            accion(it, "todo", f"pasar #{it['numero']} a To Do ({titulo(it)})")

    tarjetas = {_clave(it): (lambda t: f"▶ {t[0]} · {t[1]}" if isinstance(t, tuple) else t)(textos.get(_clave(it), ""))
                for it in items}
    if acciones:
        resumen = f"Siguiente paso: {acciones[0]['texto']}"
    elif "en_curso" in motivos.values():
        resumen = "Nada que hacer ahora: el equipo está trabajando"
    elif en_cola and all(motivos.get(_clave(it)) in ("dependencia", "solape")
                         for it in activas if it["estado"] == TODO and not it["bloqueo"]):
        # El resumen nombra lo que esperan de verdad (los motivos de sus tarjetas), no siempre una PR por integrar.
        causas_cola = {"pr": "a que se integre la PR con la que chocan",
                   "en_curso": "a que termine la tarea en curso con la que chocan",
                   "por_delante": "a otra tarjeta de To Do que va antes y toca lo mismo",
                   "dependencia": "a que avance una dependencia que aún no está en Review",
                   "sin_prs": "a poder leer las PR abiertas para comprobar solapes"}
        causas = {e.get("causa") for e in en_cola}
        partes = [t for c, t in causas_cola.items() if c in causas]
        resumen = ("Nada que hacer ahora: las tareas de To Do esperan en cola " + "; otras, ".join(partes)
                   if partes else "Nada que hacer ahora: las tareas de To Do esperan en cola (mira el motivo de cada tarjeta)")
    elif any(it["estado"] == TODO and not it["bloqueo"] for it in activas):
        resumen = "Nada que hacer ahora: hay tareas en To Do (arranca el equipo si está parado)"
    elif esperas or motivos:
        resumen = "Nada que hacer ahora: mira el motivo de espera de cada tarjeta"
    else:
        resumen = "Nada pendiente: crea tareas o pasa propuestas de Backlog a Planning"
    return {"acciones": acciones, "esperas": esperas, "en_cola": en_cola, "tarjetas": tarjetas,
            "distintivos": distintivos, "resumen": resumen, "motivos": motivos}


def escribir_siguiente(t: Tablero, items: list[dict], rec: dict, solo: set | None = None) -> int:
    """Escribe el campo Siguiente que cambie (con `solo`, solo esas claves); devuelve cuántas escrituras hizo."""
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
    """Acción por tarjeta para el campo Agente ({tipo: al_dia|rellenar|aplicar|revertir, it, agente, etiqueta, pedido,
    motivo}): gana la etiqueta `agent:*` salvo un cambio hecho en el tablero desde `recuerdo` en columna editable."""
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
            # Sin recuerdo, el testigo es «### Agente» del cuerpo; sin él, el campo lo eligió alguien en el tablero.
            previo = datos_cuerpo(it.get("cuerpo") or "")["agente"] or objetivo
        cambio_campo = previo is not None and campo != previo and campo != ""
        # Etiqueta igual pero agente desactivado no es cambio de etiqueta: lo elegido en el campo se revierte con aviso.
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


# --------------------------------------------------------------------------- acceso a GitHub
def _gh(gh_bin: list[str], *args, env=None) -> subprocess.CompletedProcess:
    return subprocess.run([shutil.which(gh_bin[0]) or gh_bin[0], *gh_bin[1:], *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", env=env or os.environ.copy(), timeout=120)


def comprobar_acceso(repo: str, owner: str, numero: int | None, owner_tipo: str = "user",
                     gh_bin: list[str] | None = None, env: dict | None = None, identidad: str = "") -> list[dict]:
    """Prueba cada permiso con la identidad real (el token que tenga `gh` en este proceso)."""
    gh_bin, res = gh_bin or ["gh"], []

    def anotar(recurso, ok, detalle, minimo, como):
        res.append({"recurso": recurso, "ok": ok, "detalle": detalle.strip()[:300], "permiso_minimo": minimo,
                    "comprobar": como, "identidad": identidad})

    r = _gh(gh_bin, "api", "user", "--jq", ".login", env=env)
    identidad = identidad or r.stdout.strip() or "(token sin acceso a /user: típico de GITHUB_TOKEN)"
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
