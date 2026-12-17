"""Lecciones generales y registro local de hallazgos corregidos."""

import re
import sqlite3
import subprocess
from argparse import ArgumentParser
from contextlib import closing
from functools import wraps
from pathlib import Path
from tempfile import NamedTemporaryFile

MAX_INYECTADAS = 10
_ORIGEN = re.compile(r"\s*\(aprendida en #(\d+)\)$")
_RUTA = re.compile(
    r"^`?((?:[\w.-]+[/\\])+[\w.-]+|[\w.-]+\.[\w-]+|Dockerfile|Makefile)"
    r"(?::\d+(?:[-:]\d+)?)?`?\s*:\s*"
)


def carpeta(lab: Path) -> Path:
    return lab / "estado" / "lecciones"


def _fuentes(lab: Path, agente: str) -> list[Path]:
    return [ruta for directorio in (carpeta(lab), lab / "lecciones")
            if (ruta := directorio / f"{agente}.md").is_file()]


def _lineas(texto: str) -> list[str]:
    return [l[2:].strip() for l in texto.splitlines() if l.startswith("- ")]


def _generales(lecciones: list[str]) -> list[str]:
    return [l for l in lecciones if not _RUTA.match(l)]


def _nuevas(locales: list[str], versionadas: list[str]) -> list[str]:
    vistas = {_ORIGEN.sub("", l) for l in locales}
    nuevas = []
    for linea in _generales(versionadas):
        clave = _ORIGEN.sub("", linea)
        if clave not in vistas:
            nuevas.append(linea)
            vistas.add(clave)
    return nuevas


def _contenido(lab: Path, agente: str) -> str:
    fuentes = _fuentes(lab, agente)
    previo = fuentes[0].read_text(encoding="utf-8") if fuentes else ""
    if len(fuentes) == 2:
        versionadas = _lineas(fuentes[1].read_text(encoding="utf-8"))
        nuevas = _nuevas(_lineas(previo), versionadas)
        previo += "".join(f"\n- {l}" for l in nuevas)
    return previo


def leer(lab: Path, agente: str) -> list[str]:
    return _lineas(_contenido(lab, agente))


def _serializar(funcion):
    """Usa un bloqueo SQLite por agente, independiente del Markdown que se reemplaza."""
    @wraps(funcion)
    def ejecutar(lab, agente, *args, **kwargs):
        carpeta(lab).mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(carpeta(lab) / f"{agente}.lock", timeout=30)) as con:
            con.execute("BEGIN IMMEDIATE")
            return funcion(lab, agente, *args, **kwargs)
    return ejecutar


def tope(cfg: dict | None) -> int:
    opciones = (cfg or {}).get("lecciones")
    valor = opciones.get("max_inyectadas") if isinstance(opciones, dict) else None
    return valor if type(valor) is int and valor >= 0 else MAX_INYECTADAS


def inyectar(lecciones: list[str], max_inyectadas: int) -> str:
    generales = _generales(lecciones)
    return "".join(f"- {l}\n" for l in generales[-max_inyectadas:]) if max_inyectadas else ""


def _guardar(ruta: Path, texto: str) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=ruta.parent, delete=False) as temporal:
        copia = Path(temporal.name)
        try:
            temporal.write(texto.encode("utf-8"))
            temporal.close()
            copia.replace(ruta)
        finally:
            copia.unlink(missing_ok=True)


@_serializar
def generar_skill(lab: Path, agente: str, max_inyectadas: int) -> Path:
    ruta = lab / ".opencode" / "skills" / f"equipo-lecciones-{agente}" / "SKILL.md"
    _guardar(ruta, f"---\nname: equipo-lecciones-{agente}\n"
             "description: Lecciones generales del equipo para esta tarea.\n"
             "---\n\n# Lecciones del equipo\n\n" + inyectar(leer(lab, agente), max_inyectadas))
    return ruta


@_serializar
def promover(lab: Path, agente: str, texto: str, issue: int | None = None) -> bool:
    texto = " ".join(texto.split())
    if not texto or _RUTA.match(texto):
        raise ValueError("Escribe una regla general sin un prefijo de ruta.")
    previo = _contenido(lab, agente) or f"# Lecciones del agente {agente}\n"
    if any(texto == _ORIGEN.sub("", l) for l in _lineas(previo)):
        return False
    linea = f"- {texto}" + (f" (aprendida en #{issue})" if issue else "")
    _guardar(carpeta(lab) / f"{agente}.md", previo.rstrip() + "\n\n" + linea + "\n")
    return True


def registrar(lab: Path, agente: str, texto: str, repo: str, issue: int | None) -> bool:
    """Deduplica reintentos y agrupa por detalle normalizado, sin la ruta inicial."""
    detalle = _RUTA.sub("", _ORIGEN.sub("", texto), count=1)
    clave = " ".join(detalle.split()).casefold()
    carpeta(lab).mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(carpeta(lab) / "candidatas.db", timeout=30)) as con, con:
        con.execute("""CREATE TABLE IF NOT EXISTS evidencias (
            agente TEXT, clave TEXT, repo TEXT, issue INTEGER, texto TEXT,
            PRIMARY KEY (agente, clave, repo, issue, texto))""")
        return con.execute("INSERT OR IGNORE INTO evidencias VALUES (?, ?, ?, ?, ?)",
                           (agente, clave, repo.casefold(), issue or 0, texto)).rowcount == 1


def candidatas(lab: Path, agente: str) -> list[tuple[str, int, str]]:
    ruta = carpeta(lab) / "candidatas.db"
    if not ruta.is_file():
        return []
    with closing(sqlite3.connect(ruta.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)) as con:
        return con.execute("""SELECT min(texto), sum(issue > 0),
            CASE WHEN sum(issue > 0) >= 3 THEN 'propuesta' ELSE 'candidata' END
            FROM (SELECT min(texto) AS texto, clave, issue FROM evidencias
                  WHERE agente = ? GROUP BY clave, repo, issue)
            GROUP BY clave ORDER BY 2 DESC, 1""", (agente,)).fetchall()


@_serializar
def limpiar(lab: Path, agente: str, repo: str = "", git: tuple[str, ...] = ("git",)) -> tuple[list[Path], int]:
    """Migra al estado local y repone la copia versionada desde el índice."""
    legado = lab / "lecciones" / f"{agente}.md"
    local = carpeta(lab) / legado.name
    carpeta(lab).mkdir(parents=True, exist_ok=True)
    conservadas, copias, movidas = [], [], set()
    for origen in (local, legado):
        if not origen.is_file():
            continue
        contenido = origen.read_bytes()
        with NamedTemporaryFile(dir=carpeta(lab), prefix=f"{agente}-", suffix=".md.bak", delete=False) as copia:
            copia.write(contenido)
            copias.append(Path(copia.name))
        for linea in contenido.decode("utf-8").splitlines():
            if linea.startswith("- ") and _RUTA.match(linea[2:].strip()):
                texto = linea[2:].strip()
                numero = _ORIGEN.search(texto)
                registrar(lab, agente, texto, repo, int(numero[1]) if numero else None)
                movidas.add(texto)
            elif origen == local or not local.is_file() or (linea.startswith("- ") and linea not in conservadas):
                conservadas.append(linea)
    if copias:
        _guardar(local, "\n".join(conservadas).strip() + "\n")
    if legado.is_file() and (lab / ".git").exists():
        relativa = str(legado.relative_to(lab))
        indice = subprocess.run([*git, "ls-files", "-z", "--stage", "--", relativa],
                                cwd=lab, check=True, capture_output=True)
        if indice.stdout:
            subprocess.run([*git, "restore", "--worktree", "--", relativa], cwd=lab, check=True)
        else:
            legado.unlink()
    return copias, len(movidas)


def diagnostico(lab: Path, cfg: dict | None) -> None:
    agentes = set((cfg or {}).get("agentes", {}))
    for directorio in (lab / "lecciones", carpeta(lab)):
        agentes.update(p.stem for p in directorio.glob("*.md"))
    maximo = tope(cfg)
    print(f"\nLecciones (tope de {maximo} por prompt)")
    for agente in sorted(agentes):
        todas = _generales(leer(lab, agente))
        fuentes = ", ".join(str(p.relative_to(lab)) for p in _fuentes(lab, agente))
        bloque = inyectar(todas, maximo)
        aviso = " — supera el tope" if len(todas) > maximo else ""
        print(f"  {agente}: {len(todas)} lecciones, {len(bloque.encode('utf-8')) / 1024:.2f} KiB inyectados{aviso}"
              f" ({fuentes or 'sin archivo'})")


def comando(lab: Path, args, cfg: dict | None) -> None:
    agente = args.agente
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", agente):
        raise SystemExit(f"Nombre de agente no válido: {agente!r}")
    if args.operacion == "candidatas":
        for texto, cantidad, estado in candidatas(lab, agente):
            print(f"{estado} ({cantidad} issues) · {texto}")
        return
    if args.operacion == "limpiar":
        copias, movidas = limpiar(lab, agente, (cfg or {}).get("repo", ""),
                                  (cfg or {}).get("git_bin", ("git",)))
        print(f"{movidas} hallazgos archivados como candidatas.")
        for copia in copias:
            print(f"Copia: {copia}")
    else:
        try:
            if not promover(lab, agente, args.texto, args.issue):
                print("Esa lección ya existe.")
        except ValueError as error:
            raise SystemExit(str(error)) from error
    skill = generar_skill(lab, agente, tope(cfg))
    print(f"Lecciones de {agente}: {len(leer(lab, agente))}. Skill actualizada: {skill}")


def argumentos(parser: ArgumentParser):
    parser.add_argument("operacion_o_agente", metavar="limpiar|promover|candidatas|AGENTE")
    parser.add_argument("agente_o_texto", metavar="AGENTE|TEXTO")
    parser.add_argument("texto", nargs="?")
    parser.add_argument("--issue", type=int)

    def interpretar(args):
        primero, segundo = args.operacion_o_agente, args.agente_o_texto
        if primero in {"limpiar", "promover", "candidatas"}:
            args.operacion, args.agente = primero, segundo
        else:
            if args.texto is not None:
                parser.error("usa leccion AGENTE TEXTO")
            args.operacion, args.agente, args.texto = "promover", primero, segundo
        if (args.operacion == "promover") != (args.texto is not None):
            parser.error("promover requiere TEXTO; limpiar y candidatas solo requieren AGENTE")
        return args

    return interpretar
