# Grupo 10 del ensayo: estándares de desarrollo (sección 6), agentes que escriben fuera de su worktree (6 bis),
# compilación de todo el código (7) y PWD de los agentes.

echo "== 6. Estándares de desarrollo: PR con el perfil Python"
if python3 equipo.py estandares init --perfil inexistente --proyecto demo > "$S.perfil.log" 2>&1; then
  mal "aceptó un perfil inexistente"
elif grep -q "Perfil inexistente" "$S.perfil.log" && grep -q "Perfiles disponibles:.*python" "$S.perfil.log"; then
  ok "perfil inexistente con lista de perfiles"
else
  cat "$S.perfil.log"; mal "diagnóstico de perfil inexistente"
fi

# #74: opciones de perfil validadas antes de clonar (valor no permitido, clave inexistente, perfil sin opciones).
for caso in "symfony-hexagonal caso_uso=Servicio Valores:.*Handler" "symfony-hexagonal nivel=9 Opciones:.*caso_uso" \
            "python idioma=es Opciones:.*(ninguna)"; do
  read -r o_perfil o_opcion o_patron <<< "$caso"
  if python3 equipo.py estandares init --perfil "$o_perfil" --opcion "$o_opcion" --proyecto demo > "$S.opcion.log" 2>&1; then
    mal "aceptó la opción inválida $o_opcion en $o_perfil"
  elif grep -q -- "$o_patron" "$S.opcion.log" && ! grep -q "PR de estándares" "$S.opcion.log"; then
    ok "opción inválida $o_opcion en $o_perfil rechazada sin abrir PR"
  else
    cat "$S.opcion.log"; mal "diagnóstico de la opción $o_opcion en $o_perfil"
  fi
done

# #74: react-ts se instala dos veces: sin configuración de ESLint (el perfil va a la raíz, donde ESLint lo carga)
# y con un eslint.config.js previo en main (ni se toca ni se añade el .mjs, que va aparte).
for caso in "symfony-hexagonal raiz" "react-ts raiz" "react-ts previo"; do
  read -r perfil modo <<< "$caso"
  if [ "$perfil" = symfony-hexagonal ]; then
    opciones=(--opcion idioma=es --opcion caso_uso=Handler)
  else
    opciones=()
  fi
  if [ "$modo" = previo ]; then
    # Cierra la PR de la instalación anterior y borra su rama para poder repetir init sobre el nuevo main.
    python3 - <<'PY' || mal "cerrar la PR anterior de react-ts"
import json, os
from pathlib import Path
ruta = Path(os.environ["FAKE_GH_STATE"])
estado = json.loads(ruta.read_text(encoding="utf-8"))
for p in estado["prs"]:
    if p["repo"] == "oscar/demo-app" and p["head"] == "equipo-ia/estandares-react-ts" and p["state"] == "OPEN":
        p["state"] = "CLOSED"
ruta.write_text(json.dumps(estado, ensure_ascii=False, indent=2), encoding="utf-8")
PY
    git -C "$FAKE_GH_REMOTOS/demo-app.git" branch -q -D equipo-ia/estandares-react-ts \
      || mal "borrar la rama de la PR anterior de react-ts"
    TMP_ESLINT=$(mktemp -d)
    git clone -q "$FAKE_GH_REMOTOS/demo-app.git" "$TMP_ESLINT/r" \
      && printf 'export default [];\n' > "$TMP_ESLINT/r/eslint.config.js" \
      && git -C "$TMP_ESLINT/r" add eslint.config.js && git -C "$TMP_ESLINT/r" commit -qm "eslint propio" \
      && git -C "$TMP_ESLINT/r" push -q origin HEAD || mal "preparar un eslint.config.js propio en demo-app"
    rm -rf "$TMP_ESLINT"
  fi
  if python3 equipo.py estandares init --perfil "$perfil" ${opciones[@]+"${opciones[@]}"} --proyecto demo > "$S.estandares-$perfil-$modo.log" 2>&1; then
    python3 - "$FAKE_GH_REMOTOS/demo-app.git" "$S.estandares-$perfil-$modo.log" "$perfil" "$modo" <<'PY' \
      && ok "PR del perfil $perfil ($modo): reglas con ID, opciones, comprobadores y pruebas sugeridas" \
      || mal "PR del perfil $perfil ($modo) incompleta"
import json, os, re, subprocess, sys
from pathlib import Path

remoto, salida, perfil, modo = sys.argv[1:]
estado = json.loads(Path(os.environ["FAKE_GH_STATE"]).read_text(encoding="utf-8"))
urls = set(re.findall(r"^PR de estándares: (\S+)$", Path(salida).read_text(encoding="utf-8"), re.M))
prs = [p for p in estado["prs"] if p["repo"] == "oscar/demo-app" and p["state"] == "OPEN" and p["url"] in urls]
assert len(prs) == 1, prs
pr = prs[0]
assert pr["head"] == f"equipo-ia/estandares-{perfil}", pr
assert pr["title"] == f"{os.environ['NOMBRE_EQUIPO']}: estándares de desarrollo ({perfil})", pr
git = ["git", "-C", remoto]
archivos = set(subprocess.check_output(git + ["diff", "--name-only", pr["base"], pr["head"]], text=True).split())
ver = lambda a: subprocess.check_output(git + ["show", f"{pr['head']}:{a}"], text=True)
meta = json.loads(Path(f"plantillas/estandares/{perfil}/perfil.json").read_text(encoding="utf-8"))
reglas = {a for a in archivos if a.startswith(".equipo-ia/estandares/") and a.endswith(".md")}
assert ".equipo-ia/estandares/perfil.json" not in archivos and not any("/raiz/" in a for a in archivos), archivos
ids, bloquea = set(), set()
for a in reglas:
    texto = ver(a)
    assert "{{" not in texto, (a, texto)  # todas las opciones aplicadas
    ids.update(re.findall(r"^## ([A-Z]+-\d{2})$", texto, re.M))
    if "\nbloquea:\n" in texto:
        bloquea.update(re.findall(r"^- ([A-Z]+-\d{2})$", texto.split("\nbloquea:\n", 1)[1], re.M))
assert {"ARQ-01", "SOL-03"} <= ids and bloquea and bloquea <= ids, (ids, bloquea)
cuerpo = pr["body"]
# Las claves de `pruebas` se sugieren en la PR, sin activarse: config.json del laboratorio no las tiene.
sugeridas = json.loads(re.search(r"```json\n(.*?)\n```", cuerpo, re.S).group(1))["pruebas"]
assert sugeridas == meta["pruebas"] and "no activa" in cuerpo, cuerpo
for ruta in (Path("config.json"), Path("proyectos/demo/config.json")):
    config = json.loads(ruta.read_text(encoding="utf-8")) if ruta.is_file() else {}
    assert not set(meta["pruebas"]) & set(config.get("pruebas") or {}), (ruta, config.get("pruebas"))
if perfil == "symfony-hexagonal":
    estilo = ver(".equipo-ia/estandares/estilo.md")
    assert "`CrearPedidoHandler` y `CrearPedidoCommand`" in estilo and "en español" in estilo, estilo
    assert "`idioma=es`" in cuerpo and "`caso_uso=Handler`" in cuerpo, cuerpo
    assert {"deptrac.yaml", "phpstan.dist.neon"} <= archivos, archivos
    deptrac = ver("deptrac.yaml")
    capas = re.findall(r"^    - name: (\w+)$", deptrac, re.M)
    assert capas == ["Domain", "Application", "Infrastructure", "Framework", "SinCapa"], capas
    # Las clases de src/ fuera de las tres capas forman SinCapa, no quedan sin capa (Deptrac las ignoraría).
    sin_capa = deptrac.split("    - name: SinCapa\n", 1)[1].split("  ruleset:\n", 1)[0]
    assert re.search(r"must:\n\s+- type: directory\n\s+value: src/\.\*\n", sin_capa), sin_capa
    assert "value: src/(.+/)?(Domain|Application|Infrastructure)/.*" in sin_capa, sin_capa
    reglas_dep = deptrac.split("  ruleset:\n", 1)[1]
    assert re.search(r"^    Domain: ~$", reglas_dep, re.M), reglas_dep
    permitidas = {c: re.findall(r"^      - (\w+)$", b, re.M)
                  for c, b in re.findall(r"^    (\w+):\n((?:      - \w+\n)+)", reglas_dep, re.M)}
    assert permitidas == {"Application": ["Domain"], "Infrastructure": ["Domain", "Application", "Framework"],
                          "SinCapa": ["Framework"]}, permitidas
    assert "Handler" in deptrac and "{{" not in deptrac, deptrac
else:
    if modo == "raiz":
        # Sin configuración previa: el perfil va a la raíz, donde `eslint src` lo carga, y nada queda aparte.
        assert "eslint.config.mjs" in archivos, archivos
        assert not any(a.startswith(".equipo-ia/estandares/comprobadores/") for a in archivos), archivos
        assert "no se han tocado" not in cuerpo and "- `eslint.config.mjs`" in cuerpo, cuerpo
        eslint = ver("eslint.config.mjs")
    else:
        # main ya tiene un eslint.config.js (variante equivalente): ni se toca ni se añade el .mjs, que ESLint
        # preferiría; la versión del perfil queda aparte, con sus capas.
        assert not {"eslint.config.js", "eslint.config.mjs"} & archivos, archivos
        eslint = ver(".equipo-ia/estandares/comprobadores/eslint.config.mjs")
        assert "- `eslint.config.mjs`" in cuerpo and "no se han tocado" in cuerpo, cuerpo
    for capa in ("domain", "application", "infrastructure", "ui", "app"):
        assert re.search(rf"^  {capa}: \[", eslint, re.M), capa
    for regla in ("boundaries/element-types", "boundaries/external", "boundaries/no-unknown-files",
                  "boundaries/no-unknown", "no-restricted-globals", "no-restricted-properties"):
        assert f'"{regla}"' in eslint, regla
    for nombre in ("fetch", "localStorage"):
        assert f'"{nombre}"' in eslint, nombre
    # --strict solo fija valores por defecto: cada opción estricta va explícita para que un
    # "noImplicitAny": false (u otra) en tsconfig.json no la desactive.
    for opcion in ("--strict", "--noImplicitAny", "--noImplicitThis", "--strictNullChecks",
                   "--strictFunctionTypes", "--strictBindCallApply", "--strictPropertyInitialization",
                   "--useUnknownInCatchVariables", "--alwaysStrict"):
        assert opcion in sugeridas["tipos"], (opcion, sugeridas)
PY
  else
    cat "$S.estandares-$perfil-$modo.log"; mal "apertura de la PR del perfil $perfil ($modo)"
  fi
done

if python3 equipo.py estandares init --perfil python --proyecto demo > "$S.estandares.log" 2>&1; then
  python3 - "$FAKE_GH_REMOTOS/demo-app.git" "$S.estandares.log" <<'PY' \
    && ok "PR abierta con los archivos y reglas del perfil Python" || mal "PR de estándares incompleta"
import json, os, re, subprocess, sys
from pathlib import Path

remoto, salida = sys.argv[1:]
estado = json.loads(Path(os.environ["FAKE_GH_STATE"]).read_text(encoding="utf-8"))
# URL exacta de la línea «PR de estándares: <url>» (un «in» sobre el log confundiría …/pull/20 con …/pull/201)
urls = set(re.findall(r"^PR de estándares: (\S+)$", Path(salida).read_text(encoding="utf-8"), re.M))
prs = [p for p in estado["prs"] if p["repo"] == "oscar/demo-app" and p["state"] == "OPEN" and p["url"] in urls]
assert len(prs) == 1, prs
pr = prs[0]
assert pr["base"] == "main" and pr["head"] != pr["base"], pr
ruta = ".equipo-ia/estandares"
plantilla = Path("plantillas/estandares/python")
esperados = {f"{ruta}/{p.relative_to(plantilla).as_posix()}": p
             for p in plantilla.rglob("*") if p.is_file()}
git = ["git", "-C", remoto]
archivos = subprocess.check_output(git + ["diff", "--name-only", pr["base"], pr["head"]], text=True)
assert set(archivos.splitlines()) == esperados.keys(), archivos
ids = set()
for archivo, origen in esperados.items():
    contenido = subprocess.check_output(git + ["show", f"{pr['head']}:{archivo}"])
    assert contenido == origen.read_bytes(), archivo
    ids.update(re.findall(rb"^## ([A-Z]+-\d{2})$", contenido, re.M))
assert {b"EST-01", b"NOM-01"} <= ids, ids
PY
  PR_ESTANDARES=$(sed -n 's|^PR de estándares: .*/pull/\([0-9][0-9]*\)$|\1|p' "$S.estandares.log")
  if [ -n "$PR_ESTANDARES" ] && python3 pruebas-dobles/fake_gh.py pr merge "$PR_ESTANDARES" --repo oscar/demo-app; then
    if python3 equipo.py demo estandares init --perfil python > "$S.estandares-existentes.log" 2>&1; then
      mal "aceptó inicializar estándares ya integrados"
    elif grep -q "ya tiene estándares" "$S.estandares-existentes.log"; then
      ok "los estándares existentes se protegen con un aviso"
    else
      cat "$S.estandares-existentes.log"; mal "diagnóstico de estándares existentes"
    fi
  else
    mal "integración simulada para comprobar estándares existentes"
  fi
else
  cat "$S.estandares.log"; mal "apertura de la PR de estándares"
fi

echo "== 6 bis. Agentes que escriben fuera de su worktree (#142): vigía, worktrees fuera del lab y diagnóstico"
# El lab simulado es una copia del repo. En la CI su `.git` es una carpeta; en una copia hecha desde un worktree es un
# archivo que apunta a otro repo: se rehace como repo propio para que el OpenCode que busca la carpeta `.git` lo vea.
if [ ! -d .git ]; then
  rm -f .git && git init -q && git add -A && git commit -qm "lab simulado" \
    || mal "no pude convertir el lab simulado en un repositorio propio"
fi
[ -d .git ] && git ls-files --error-unmatch coordinador.py README.md >/dev/null 2>&1 \
  && ok "el lab simulado es un repositorio git con coordinador.py versionado" || mal "lab simulado sin repositorio git"
estado_lab() { git status --porcelain --untracked-files=all | grep -v '^.. lecciones/' || true; }  # lecciones: del coordinador
LAB_ANTES=$(estado_lab)
SHA_COORD=$(sha256sum coordinador.py | cut -d' ' -f1)

# 1. Salvaguarda: el autor escribe en la raíz del lab desde su worktree (proyectos/demo/worktrees/issue-N)
NFU=$(diag_tarea fuera-lab "")
FAKE_AGENTE_FUERA=../../../../coordinador.py python3 equipo.py demo una-vez > "$S.fuera-lab.log" 2>&1 || true
NFU="$NFU" SHA_COORD="$SHA_COORD" LAB_ANTES="$LAB_ANTES" LAB_AHORA="$(estado_lab)" python3 - "$S.fuera-lab.log" <<'PY' \
  && ok "un agente que escribe en ../../../../coordinador.py (raíz del lab): se restaura, se guarda el diff y la tarea falla con «escribió fuera de su worktree»" \
  || { tail -40 "$S.fuera-lab.log"; mal "salvaguarda de escrituras fuera del worktree"; }
import glob, hashlib, json, os, sqlite3, sys
n = os.environ["NFU"]
assert hashlib.sha256(open("coordinador.py", "rb").read()).hexdigest() == os.environ["SHA_COORD"], "coordinador.py del lab cambiado"
assert os.environ["LAB_AHORA"] == os.environ["LAB_ANTES"], (os.environ["LAB_ANTES"], os.environ["LAB_AHORA"])
log = open(sys.argv[1], encoding="utf-8").read()
assert "escribió fuera de su worktree" in log, log[-3000:]
diffs = glob.glob(f"proyectos/demo/estado/fuera-del-worktree/issue-{n}-autor-*.diff")
assert diffs, os.listdir("proyectos/demo/estado")
d = open(diffs[0], encoding="utf-8").read()
assert "coordinador.py" in d and "+# escrito por el agente desde su worktree" in d, d[-2000:]
con = sqlite3.connect("proyectos/demo/estado/registro.db"); con.row_factory = sqlite3.Row
f = con.execute("SELECT * FROM tareas WHERE repo='oscar/demo-app' AND issue=?", (int(n),)).fetchone()
# el bloqueo final o, si un escalón posterior la terminó, el intento fallido que queda en el registro
tiempos = json.dumps(json.loads(f["tiempos"] or "{}"), ensure_ascii=False)
assert "escribió fuera de su worktree" in (f["causa"] or "") + tiempos, dict(f)
PY

# 2. Lecciones del coordinador durante la ejecución: no se restauran (lo demás del lab, sí)
EQUIPO_IA_PROYECTO=demo python3 - <<'PY' && ok "vigía: las lecciones que escribe el coordinador en estado/lecciones/ no se restauran; un archivo del lab sí" \
  || mal "vigía y lecciones"
import sys
from pathlib import Path
sys.path.insert(0, ".")
import coordinador as C
cfg = C.cargar_config()
wt = Path("proyectos/demo/worktrees/vigia-142").resolve(); wt.mkdir(parents=True, exist_ok=True)
readme = Path("README.md").read_bytes()
v = C.VigiaFuera(cfg, wt, "issue-0-ensayo")
assert C.anadir_leccion("local", "Lección escrita durante la ejecución (#142)", 142)
(wt / "propio.txt").write_text("trabajo del agente\n")
Path("README.md").write_bytes(readme + b"tocado\n"); Path("suelto-142.txt").write_text("x\n")
tocadas, diff = v.revisar()
assert sorted(t.split("/", 1)[1] for t in tocadas) == ["README.md", "suelto-142.txt"], tocadas
assert Path("README.md").read_bytes() == readme and not Path("suelto-142.txt").exists()
assert "Lección escrita durante la ejecución (#142)" in Path("estado/lecciones/local.md").read_text(encoding="utf-8")
assert (wt / "propio.txt").exists() and diff and diff.is_file()
assert C.VigiaFuera(cfg, wt, "issue-0-ensayo").revisar() == ([], None)  # sin cambios: nada que hacer
PY

# 2 bis. Índice de git y enlaces simbólicos: la restauración no deja un `git add` del agente preparado en el lab ni
# escribe a través de una carpeta que el agente cambió por un enlace
VIGIA_AJENO="$S/vigia-ajeno"; rm -rf "$VIGIA_AJENO"; mkdir -p "$VIGIA_AJENO"
VIGIA_AJENO="$VIGIA_AJENO" EQUIPO_IA_PROYECTO=demo python3 - <<'PY' \
  && ok "vigía: deshace también lo que el agente preparó en el índice del lab y no restaura a través de un enlace en una carpeta padre" \
  || mal "vigía: índice de git y enlaces en carpetas padre"
import os, shutil, subprocess, sys
from pathlib import Path
sys.path.insert(0, ".")
import coordinador as C
cfg = C.cargar_config()
wt = Path("proyectos/demo/worktrees/vigia-142b").resolve(); wt.mkdir(parents=True, exist_ok=True)
git = lambda *a: subprocess.run(["git", *a], capture_output=True, text=True)
# índice: el agente modifica coordinador.py y lo prepara con git add
coord = Path("coordinador.py").read_bytes()
v = C.VigiaFuera(cfg, wt, "issue-0-indice")
Path("coordinador.py").write_bytes(coord + b"# del agente\n"); assert git("add", "coordinador.py").returncode == 0
tocadas, diff = v.revisar()
assert Path("coordinador.py").read_bytes() == coord, "coordinador.py no restaurado"
assert git("diff", "--cached", "--name-only").stdout.strip() == "", git("diff", "--cached").stdout[-2000:]
assert any("índice" in t for t in tocadas), tocadas
assert "+# del agente" in diff.read_text(encoding="utf-8")
# índice: Óscar tenía preparada una edición de coordinador.py y el agente deja la entrada igual que HEAD (git reset),
# sin tocar el archivo: el vigía lo detecta y repone lo preparado. La restauración del caso anterior dejó esa misma
# entrada (la de HEAD) en coordinador.py: por ser anterior a esta foto no puede pasar por obra de otro vigía
Path("coordinador.py").write_bytes(coord + b"# preparado por Oscar\n"); assert git("add", "coordinador.py").returncode == 0
preparado = git("ls-files", "--stage", "--", "coordinador.py").stdout
v = C.VigiaFuera(cfg, wt, "issue-0-reset")
assert git("reset", "-q", "--", "coordinador.py").returncode == 0
assert git("diff", "--cached", "--name-only").stdout.strip() == ""
tocadas, diff = v.revisar()
assert any("índice" in t for t in tocadas), tocadas
assert git("ls-files", "--stage", "--", "coordinador.py").stdout == preparado, "lo preparado por Óscar no se repuso"
assert Path("coordinador.py").read_bytes() == coord + b"# preparado por Oscar\n"
assert "# preparado por Oscar" in diff.read_text(encoding="utf-8")
# tras un commit (HEAD cambia) que lo preparado desaparezca es normal: no se deshace
v = C.VigiaFuera(cfg, wt, "issue-0-commit")
head = git("rev-parse", "HEAD").stdout.strip()
assert git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "commit de Oscar").returncode == 0
assert v.revisar() == ([], None)
# se deshace el commit sin tocar otros cambios del lab simulado
assert git("reset", "-q", "--soft", head).returncode == 0 and git("reset", "-q", "--", "coordinador.py").returncode == 0
Path("coordinador.py").write_bytes(coord)
assert git("diff", "--cached", "--name-only").stdout.strip() == "" and git("rev-parse", "HEAD").stdout.strip() == head
# enlaces: docs/ versionado pasa a ser un enlace a otra carpeta con su propio README.md
ajeno = Path(os.environ["VIGIA_AJENO"]); (ajeno / "README.md").write_text("propio del destino\n")
docs = sorted(p for p in Path("docs").glob("*.md"))
assert docs, "el lab simulado no tiene docs/*.md versionados"
copia = {p.name: p.read_bytes() for p in docs}
estado_docs = git("status", "--porcelain", "--untracked-files=all", "--", "docs").stdout
v = C.VigiaFuera(cfg, wt, "issue-0-enlace")
apartada = ajeno.parent / "docs-apartada"; shutil.rmtree(apartada, ignore_errors=True)
os.rename("docs", apartada); os.symlink(ajeno, "docs")
tocadas, _ = v.revisar()
# lo que no estaba versionado en docs/ (de pasos anteriores del ensayo) no es cosa del vigía: se devuelve a mano
for p in apartada.rglob("*"):
    destino = Path("docs") / p.relative_to(apartada)
    if p.is_file() and not destino.exists():
        destino.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(p, destino)
assert (ajeno / "README.md").read_text() == "propio del destino\n", "la restauración escribió a través del enlace"
assert sorted(p.name for p in ajeno.iterdir()) == ["README.md"], list(ajeno.iterdir())
assert not Path("docs").is_symlink() and all(Path("docs", n).read_bytes() == b for n, b in copia.items()), tocadas
assert git("status", "--porcelain", "--untracked-files=all", "--", "docs").stdout == estado_docs
# solo la comprobación de ruta: una carpeta padre que es un enlace no es segura
os.symlink(ajeno, "enlace-142")
try:
    assert not C.VigiaFuera._ruta_segura(Path.cwd(), Path("enlace-142/README.md").absolute())
    assert C.VigiaFuera._ruta_segura(Path.cwd(), Path("docs/README.md").absolute())
finally:
    os.unlink("enlace-142")
PY

# 2 ter. Carpeta automática con el lab dentro de otro repositorio: los worktrees salen también de ese repositorio
EQUIPO_IA_PROYECTO=demo python3 - "$S/anidado-142" <<'PY' \
  && ok "carpeta automática: con el lab dentro de otro repositorio, los worktrees quedan fuera de los dos" \
  || mal "carpeta automática con un repositorio superior"
import shutil, subprocess, sys
from pathlib import Path
sys.path.insert(0, ".")
import coordinador as C
base = Path(sys.argv[1]); shutil.rmtree(base, ignore_errors=True)
superior = base / "superior"; lab = superior / "sub" / "lab"
(lab / "proyectos" / "demo").mkdir(parents=True)
for d in (superior, lab):
    assert subprocess.run(["git", "init", "-q", str(d)]).returncode == 0
C.LAB, C.PROYECTO, C.PD = lab, "demo", lab / "proyectos" / "demo"
C.WORKTREES = C.PD / "worktrees"
carpeta = C.carpeta_worktrees({"carpeta_worktrees": ""})
assert carpeta == base / "superior-worktrees" / "sub" / "lab" / "demo", carpeta
assert C.repo_que_contiene(carpeta) is None, C.repo_que_contiene(carpeta)
# sin repositorio superior, la de siempre: junto al lab
shutil.rmtree(superior / ".git")
assert C.carpeta_worktrees({"carpeta_worktrees": ""}) == superior / "sub" / "lab-worktrees" / "demo"
PY

# 3. Diagnóstico: avisa de los worktrees dentro del lab (carpeta_worktrees: "worktrees")
python3 equipo.py demo diagnostico > "$S.diag-wt-dentro.log" 2>&1 || true
grep -q "⚠ worktrees dentro de otro repositorio: $PWD/proyectos/demo/worktrees está dentro de $PWD" "$S.diag-wt-dentro.log" \
  && ok "diagnostico avisa de worktrees dentro de otro repositorio" || { grep -i worktree "$S.diag-wt-dentro.log"; mal "diagnostico: worktrees dentro del lab"; }

# 4. Sin el arreglo de raíz, un OpenCode que busca la carpeta .git hacia arriba trabaja en el lab: el vigía lo deshace
NRA=$(diag_tarea raiz-dentro "")
FAKE_OPENCODE_BUSCA_RAIZ=1 python3 equipo.py demo una-vez > "$S.raiz-dentro.log" 2>&1 || true
[ ! -e "docs/raiz-dentro.md" ] && grep -q "escribió fuera de su worktree: .*docs/raiz-dentro.md" "$S.raiz-dentro.log" \
  && [ "$(estado_lab)" = "$LAB_ANTES" ] \
  && ok "worktree dentro del lab: el OpenCode que busca la raíz escribe en el lab y el vigía lo deshace" \
  || { tail -30 "$S.raiz-dentro.log"; mal "OpenCode que busca la raíz con el worktree dentro del lab"; }

# 5. Arreglo de raíz: carpeta_worktrees automática (fuera del lab) → el mismo OpenCode trabaja en su worktree
config_demo carpeta_worktrees '""'
NRF=$(diag_tarea raiz-fuera "")
FAKE_OPENCODE_BUSCA_RAIZ=1 FAKE_OPENCODE_EXIGE_CONFIG=1 python3 equipo.py demo una-vez --detener-tras agente \
  > "$S.raiz-fuera.log" 2>&1 || true
NRF="$NRF" LAB_ANTES="$LAB_ANTES" LAB_AHORA="$(estado_lab)" S="$S" python3 - "$S.raiz-fuera.log" <<'PY' \
  && ok "carpeta automática fuera del lab: el OpenCode que busca la raíz trabaja en su worktree (con el opencode.json del lab) y el lab queda intacto" \
  || { tail -30 "$S.raiz-fuera.log"; mal "arreglo de raíz: worktrees fuera del lab"; }
import os, sqlite3, sys
from pathlib import Path
n = int(os.environ["NRF"])
log = open(sys.argv[1], encoding="utf-8").read()
assert "escribió fuera" not in log and "OPENCODE SIN" not in log, log[-3000:]
con = sqlite3.connect("proyectos/demo/estado/registro.db"); con.row_factory = sqlite3.Row
wt = Path(con.execute("SELECT worktree FROM tareas WHERE repo='oscar/demo-app' AND issue=?", (n,)).fetchone()["worktree"])
assert wt == Path(os.environ["S"]) / "lab-worktrees" / "demo" / f"issue-{n}", wt
assert (wt / "docs" / "raiz-fuera.md").is_file(), list(wt.rglob("*.md"))[:20]
assert not Path("docs/raiz-fuera.md").exists()
assert os.environ["LAB_AHORA"] == os.environ["LAB_ANTES"], os.environ["LAB_AHORA"]
PY
python3 equipo.py demo diagnostico > "$S.diag-wt-fuera.log" 2>&1 || true
grep -q "Worktrees de las tareas: $S/lab-worktrees/demo (automática)" "$S.diag-wt-fuera.log" \
  && ! grep -q "⚠ worktrees dentro de otro repositorio: $S/lab-worktrees" "$S.diag-wt-fuera.log" \
  && ok "diagnostico: la carpeta automática queda fuera del lab" || { grep -i worktree "$S.diag-wt-fuera.log"; mal "diagnostico con la carpeta automática"; }
config_demo restaurar

echo "== 7. Compilación de todo el código"
python3 -m compileall -q "$ORIG" -x 'proyectos|pruebas-dobles/__pycache__' > /dev/null && ok "compilación" || mal "compilación"

echo
# Los agentes heredan PWD del coordinador (el lab): OpenCode toma PWD como carpeta de trabajo y escribía en el lab.
# Al lanzar en otra carpeta, PWD tiene que ser esa carpeta (ejecutar y ejecutar_en_directo).
mkdir -p "$S.pwd" && if (cd "$S/lab" && PWD="$S/lab" python3 - "$S.pwd" <<'PY'
import sys, pathlib, coordinador as C
d = pathlib.Path(sys.argv[1])
r = C.ejecutar(["sh", "-c", 'printf %s "$PWD"'], cwd=d)
assert r.stdout == str(d.resolve()), r.stdout
crudo = []
r2 = C.ejecutar_en_directo(["sh", "-c", 'echo "$PWD"'], cwd=d, al_crudo=lambda f, l: crudo.append(l or ""))
assert str(d.resolve()) in ((r2.stdout or "") + "".join(crudo)), (r2.stdout, crudo)
PY
); then ok "los agentes se lanzan con PWD = su carpeta (OpenCode no escribe en el lab)"; else mal "PWD del agente"; fi
