"""Pruebas por niveles (#224): qué grupos del ensayo (pruebas-dobles/ensayo/NN-*.sh) lanza la CI de una PR.

- **Rápido** (subtareas intermedias): solo los grupos afectados por los archivos que cambian, según `MAPA`.
- **Completo** (etiqueta `ensayo:completo`, que el coordinador pone en las tarjetas sueltas y en la última
  subtarea de una feature, y el nocturno sobre `main`): todos los grupos.

Reglas del modo rápido, en este orden:
1. Un archivo de un grupo (`pruebas-dobles/ensayo/NN-*.sh`) lanza solo ese grupo.
2. Si no, manda la primera entrada de `MAPA` cuyo patrón encaje: unos grupos concretos, ninguno (documentación,
   pruebas unitarias…) o `TODOS` (el montaje común y lo que usa todo el ensayo).
3. Un `.md` de la raíz (CHANGELOG, README…) no lanza ninguno (#525).
4. Un archivo que no está en el mapa lanza **todos** los grupos: ante la duda, se prueba todo.

Uso:
  python3 herramientas/grupos_afectados.py [--completo] [--salida-github F] [archivo…]
  git diff --name-only BASE...HEAD | python3 herramientas/grupos_afectados.py -
  python3 herramientas/grupos_afectados.py --comprobar recuentos --grupos '[1, 6]'   (juez del rápido en la CI)

Imprime qué grupos se lanzan y cuáles se saltan, con el motivo de cada archivo. Con `--salida-github` añade al
archivo (el `$GITHUB_OUTPUT` de la CI) `grupos=[…]`, `saltados=[…]` y `nivel=rapido|completo`.
Solo biblioteca estándar.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ENSAYO = RAIZ / "pruebas-dobles" / "ensayo"
TODOS = "todos"
RE_GRUPO = re.compile(r"^pruebas-dobles/ensayo/(\d{2})-[^/]+\.sh$")

# (patrón fnmatch sobre la ruta desde la raíz del repo, grupos). Gana la primera entrada que encaja.
MAPA: list[tuple[str, tuple[int, ...] | str]] = [
    # Lo que ejecutan o cargan todos los grupos
    ("pruebas-dobles/ensayo/montaje.sh", TODOS),
    ("pruebas-dobles/ensayo/ayudas.sh", TODOS),
    ("pruebas-dobles/ensayo/comun.sh", TODOS),
    ("pruebas-dobles/ensayo_completo.sh", TODOS),
    ("pruebas-dobles/montar_simulacion.sh", TODOS),
    ("pruebas-dobles/fake_gh.py", TODOS),
    ("pruebas-dobles/fake_agente.py", TODOS),
    ("pruebas-dobles/fake_ollama.py", TODOS),
    (".github/workflows/ci-equipo.yml", TODOS),
    # Módulos con un grupo propio
    ("panel.py", (6,)),
    ("panel.html", (6,)),
    ("diagnosticos.py", (8, 9)),
    ("plantillas/estandares/*", (2, 10)),
    ("pruebas-dobles/fake_codex.py", (2, 5)),
    ("pruebas-dobles/ensayo/revisor_sintaxis.py", (3,)),
    ("herramientas/evaluar_agente.py", (11,)),
    # Módulos de iateam/ que no carga el coordinador (los que sí carga siguen en TODOS, fuera del mapa)
    ("iateam/panel_ajustes.py", (6,)),
    ("iateam/panel_motores.py", (6,)),
    ("iateam/historial.py", (6, 11)),
    # Nada del ensayo: documentación, lecciones y pruebas unitarias (las corre siempre el job `unitarias`)
    ("docs/*", ()),
    ("README.md", ()),
    ("CHANGELOG.md", ()),
    ("lecciones/*", ()),
    ("pruebas/*", ()),
    ("herramientas/tamanos.py", ()),
    ("herramientas/tamanos.json", ()),
    ("herramientas/grupos_afectados.py", ()),
]


def todos_los_grupos(carpeta: Path = ENSAYO) -> list[int]:
    """Números de los grupos según los archivos NN-*.sh (como `grupos` en ensayo_completo.sh)."""
    return sorted({int(f.name[:2]) for f in carpeta.glob("[0-9][0-9]-*.sh") if f.is_file()})


def normalizar(ruta: str) -> str:
    ruta = ruta.strip().replace("\\", "/")
    while ruta.startswith("./"):
        ruta = ruta[2:]
    return ruta


def grupos_de(ruta: str) -> tuple[tuple[int, ...] | str, str]:
    """Grupos que lanza un archivo (tupla, vacía si ninguno, o TODOS) y el motivo."""
    ruta = normalizar(ruta)
    m = RE_GRUPO.match(ruta)
    if m:
        return (int(m.group(1)),), "archivo del grupo"
    for patron, grupos in MAPA:
        if fnmatch.fnmatchcase(ruta, patron):
            return grupos, f"mapa: {patron}"
    if "/" not in ruta and ruta.endswith(".md"):  # #525: documentación de la raíz
        return (), "documentación de la raíz"
    return TODOS, "no está en el mapa"


def seleccionar(archivos: list[str], todos: list[int], completo: bool = False) -> dict:
    """{"nivel", "grupos", "saltados", "motivos": [(archivo, grupos, motivo)]}. Sin archivos (diff desconocido)
    se lanzan todos: no saber qué cambió no puede ahorrar pruebas."""
    motivos = []
    elegidos: set[int] = set()
    todo = completo
    archivos = [normalizar(a) for a in archivos if normalizar(a)]
    for a in archivos:
        grupos, motivo = grupos_de(a)
        motivos.append((a, grupos, motivo))
        if grupos == TODOS:
            todo = True
        else:
            elegidos.update(g for g in grupos if g in todos)
    if not archivos:
        todo = True
    lanzados = list(todos) if todo else sorted(elegidos)
    return {"nivel": "completo" if completo else "rapido", "grupos": lanzados,
            "saltados": [g for g in todos if g not in lanzados], "motivos": motivos}


def informe(sel: dict) -> str:
    lista = lambda gs: " ".join(map(str, gs)) or "ninguno"  # noqa: E731
    lineas = [f"Nivel del ensayo: {sel['nivel']}"]
    if sel["nivel"] == "completo":
        lineas.append("  (etiqueta ensayo:completo, nocturno o lanzado a mano: todos los grupos)")
    for a, grupos, motivo in sel["motivos"]:
        lineas.append(f"  {a} → {'todos' if grupos == TODOS else lista(grupos)} ({motivo})")
    if not sel["motivos"] and sel["nivel"] != "completo":
        lineas.append("  (sin lista de archivos cambiados: todos los grupos)")
    lineas.append(f"Se lanzan: {lista(sel['grupos'])}")
    lineas.append(f"Se saltan: {lista(sel['saltados'])}")
    return "\n".join(lineas)


def comprobar_recuentos(carpeta: Path, grupos: list[int]) -> tuple[int, list[str]]:
    """Juez del modo rápido: cada grupo lanzado tiene su `*-gN-recuento.txt` con `codigo=0`. Sin `OK_MINIMO`
    (solo corre una parte del ensayo); ese mínimo lo comprueba `ensayo_completo.sh --total` en el completo.
    → (código de salida, líneas del informe)."""
    lineas, malos, oks = [], [], 0
    for n in grupos:
        archivos = sorted(carpeta.glob(f"*-g{n}-recuento.txt"))
        if not archivos:
            lineas.append(f"  grupo {n}: sin recuento (el grupo no llegó a terminar)")
            malos.append(n)
            continue
        texto = archivos[-1].read_text(encoding="utf-8").strip()
        lineas.append(f"  {texto}")
        campos = dict(x.split("=", 1) for x in texto.split() if "=" in x)
        oks += int(campos["ok"]) if campos.get("ok", "").isdigit() else 0
        if campos.get("codigo") != "0":
            malos.append(n)
    lineas.append(f"TOTAL (rápido): {oks} OK propios en {len(grupos)} grupo(s)")
    lineas.append("RESULTADO: todo en verde" if not malos else
                  "RESULTADO: grupos con fallos: " + " ".join(map(str, malos)))
    return (1 if malos else 0), lineas


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Grupos del ensayo afectados por unos archivos (#224).")
    p.add_argument("archivos", nargs="*", help="archivos cambiados; «-» los lee de la entrada, uno por línea")
    p.add_argument("--completo", action="store_true", help="ensayo completo: todos los grupos")
    p.add_argument("--salida-github", metavar="ARCHIVO", help="añade grupos, saltados y nivel (GITHUB_OUTPUT)")
    p.add_argument("--comprobar", metavar="CARPETA", help="juez del rápido: recuentos en verde de --grupos")
    p.add_argument("--grupos", default="[]", help="con --comprobar: lista JSON de los grupos lanzados")
    a = p.parse_args(argv)
    if a.comprobar:
        codigo, lineas = comprobar_recuentos(Path(a.comprobar), [int(g) for g in json.loads(a.grupos)])
        print("Recuento de los grupos lanzados:\n" + "\n".join(lineas))
        return codigo
    archivos = [x for x in a.archivos if x != "-"]
    if "-" in a.archivos:
        archivos += sys.stdin.read().splitlines()
    sel = seleccionar(archivos, todos_los_grupos(), a.completo)
    print(informe(sel))
    if a.salida_github:
        with open(a.salida_github, "a", encoding="utf-8") as f:
            f.write(f"grupos={json.dumps(sel['grupos'])}\nsaltados={json.dumps(sel['saltados'])}\n"
                    f"nivel={sel['nivel']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
