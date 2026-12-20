# Arquitectura

[← Índice de la documentación](README.md)

Codex (TL) publica issues en GitHub → `coordinador.py` las recoge → Claude Code u OpenCode + Ollama
trabajan en un `git worktree` propio → el coordinador verifica alcance y pruebas y abre **una** PR
por issue → Codex revisa. Solo biblioteca estándar de Python 3.9+. La v3 estaba pensada para **Windows nativo**
(PowerShell), donde están tu sesión de `claude`, `gh` y el servicio de Ollama; la v4 se usa desde WSL (ver
[Instalación](instalacion.md)).

## Piezas

```
equipo-ia-lab/
  equipo.py · panel.py · panel.html     ← gestión de proyectos y panel web local
  equipo.json                            ← compartido: agentes, modelo local, límites
  lecciones/                             ← compartidas: lo que aprende el agente local sirve en todos
  proyectos/<nombre>/                    ← por proyecto: config.json, estado/, worktrees/, repo/
```

- **`equipo.py`**: un solo equipo instalado y varios proyectos configurados. `proyectos`, `panel`,
  `<proyecto> vigilar|una-vez|estado|parar|reanudar N|diagnostico|leccion …`, `<proyecto> tablero …`,
  `<proyecto> preparar` (etiquetas de todos sus agentes y el resto de la preparación de GitHub),
  `importar`, `nuevo` y `migrar`. Para cada proyecto lanza el coordinador con su configuración.
- **`coordinador.py`**: diagnóstico, una-vez, vigilar, parar, estado, reanudar, probar, configurar-local.
  Recoge las tareas de To Do, invoca al agente, verifica, publica la PR y espera la CI y la revisión.
- **`iateam/`**: paquete al que se va moviendo `coordinador.py` por partes (épica #198; ver
  [El paquete `iateam/`](#el-paquete-iateam)).
- **`tablero.py`**: el GitHub Project del proyecto: `crear`, `verificar`, `rehacer`, `migrar`, `ver`, `nueva`,
  `siguiente` (ver [Tablero](tablero.md)). Su lógica compartida está en `repo-plantilla/.equipo-ia/tablero_lib.py`.
- **`panel.py` + `panel.html`**: el [panel](panel.md) web local (127.0.0.1).
- **`repo-plantilla/`**: lo que se instala en cada repo gestionado: `.github/workflows/` (ver
  [Mantenimiento](mantenimiento.md#workflows-de-github-actions)) y `.equipo-ia/` (`tablero_lib.py`,
  `mantenimiento.py`, `mantenimiento.json`, `sincronizar.py`, `aviso_critico.py`, `plantilla-propuesta.md`).
- **`proyectos/<nombre>/`**: `config.json`, `estado/` (registro, logs, prompts, progreso) y `repo/` de cada
  proyecto. Queda fuera de git. Los worktrees de sus tareas, normalmente fuera del lab (ver
  [Dónde viven los worktrees](#dónde-viven-los-worktrees)).
- **`ensayo.py`, `ensayo_tablero.py`, `pruebas-dobles/`**: ensayos y dobles de GitHub, agentes y Ollama (ver
  [CI y pruebas](ci-y-pruebas.md)). El ensayo completo (`pruebas-dobles/ensayo_completo.sh`) se reparte en
  grupos independientes en `pruebas-dobles/ensayo/` que la CI ejecuta a la vez (ver [Ensayo por grupos](ensayo.md)).

Disposición de una instalación de un solo proyecto (v3; en la v4 `config.json`, `repo/`, `worktrees/` y `estado/`
viven dentro de `proyectos/<nombre>/`):

```
equipo-ia-lab/
  coordinador.py      diagnóstico, una-vez, vigilar, parar, estado, reanudar, probar, configurar-local
  ensayo.py           fases 3-4: preparar-repo, crear-issues, caida-tras-push, unicidad, integrar, ollama-caida
  config.json         configuración de confianza (repo, autor, agentes, comandos de prueba)
  opencode.json       modelo y permisos de OpenCode; se le pasa a cada OpenCode (OPENCODE_CONFIG)
  plantillas/         issue form, plantilla para Codex, contrato del piloto, opencode v1/v2
  repo/               clon del repositorio de ensayo        (se crea)
  worktrees/issue-N   un worktree y una rama por tarea      (se crea)
  estado/             registro.db, logs/issue-N, prompts, ensayo-resultados.json
  pruebas-dobles/     gh/claude/opencode/Ollama falsos para probar el coordinador sin red
```

## Tamaño de los módulos Python

La CI ejecuta `python3 herramientas/tamanos.py` antes del ensayo completo.
La comprobación cuenta líneas físicas de los archivos Python de Git y de los
archivos nuevos que Git no ignora. El límite general es de 800 líneas.
`herramientas/tamanos.json` registra los topes individuales de los módulos
que ya superaban ese límite cuando se introdujo la regla.

Al acortar uno de esos módulos, ejecuta `python3 herramientas/tamanos.py --actualizar`
e incluye el cambio del JSON en la misma PR. El comando solo reduce topes y
conserva las reducciones incluso por debajo de 800 líneas.

## El paquete `iateam/`

`coordinador.py` se parte en módulos del paquete `iateam/` sin cambiar su comportamiento (épica #198). Cada
corte sigue el mismo patrón, fijado en R3 (#201):

- El código se **mueve tal cual** a `iateam/<módulo>.py`. En `coordinador.py` solo se borra lo movido y se
  añade un `from iateam.<módulo> import (…)` que lo **reexporta**: `import coordinador as C; C.ejecutar` sigue
  valiendo para `panel.py`, `equipo.py`, `tablero.py`, los ensayos y las pruebas.
- Los módulos de `iateam/` no importan `coordinador.py`: las dependencias van de `coordinador.py` hacia el paquete.
- Se mueve junto lo que se llama entre sí, para que sustituir `C.<función>` en un ensayo siga afectando a quien la
  usa desde `coordinador.py`.
- Cada corte baja el tope de `coordinador.py` en `herramientas/tamanos.json` y trae sus pruebas en
  `pruebas/test_<módulo>.py`.

| Módulo | Contenido |
|---|---|
| `iateam/sistema.py` | `log`, `ahora`, `reloj`, `fusionar`, `_paginas_json`, `redactar`, `IS_WIN`, `entorno_limpio` y el lanzamiento de procesos: `resolver_bin`, `expandir`, `env_con_pwd`, `ejecutar`, `ejecutar_en_directo`, `matar_arbol`, `pid_vivo` |

## Turnos de motor

Los proyectos de un mismo laboratorio comparten `max_por_proveedor` de `equipo.json`.
Cada autor o revisor reserva con `flock` una ranura en `estado/turnos/<proveedor>-<n>.lock`.
El archivo guarda el PID, proyecto, issue, proveedor, agente y papel. El núcleo libera el
cerrojo al cerrar el archivo o morir el proceso. `iateam.laboratorio.ocupantes(estado_lab_dir())`
ignora los registros que hayan quedado en ranuras libres. No borres los archivos durante la ejecución.

## Dónde viven los worktrees

Un worktree tiene un **archivo** `.git`, no una carpeta. Si vive dentro de otro repositorio (el lab es un repo
git), OpenCode busca hacia arriba la carpeta `.git`, salta el worktree y toma el lab como proyecto: escribe en
`coordinador.py` del lab en vez de en la tarea (#142). Por eso:

- **`carpeta_worktrees`** en `config.json` (vacía por defecto): automática. Si `proyectos/<nombre>/worktrees` está
  dentro de otro repositorio, los worktrees van a `<carpeta del lab>-worktrees/<nombre>/issue-N`, junto al lab (p. ej.
  `30 Proyectos/equipo-ia-lab-worktrees/equipo-ia/issue-N`). Si esa carpeta también queda dentro de un repositorio
  (el lab vive dentro de otro repo), sube junto a ese: `<repo>-worktrees/<ruta del lab dentro del repo>/<nombre>`,
  hasta quedar fuera de cualquier repositorio. Con una ruta (absoluta, o relativa a la carpeta del proyecto) manda
  esa. Las tareas que ya tenían worktree siguen en el suyo.
- OpenCode recibe `opencode.json` y `.opencode/` del lab con `OPENCODE_CONFIG` y `OPENCODE_CONFIG_DIR`: ya no
  dependen de que el worktree esté debajo del lab.
- **Vigía**: mientras trabaja un agente (autor, revisor, planificador o `probar`), el coordinador vigila con
  `git status` el repositorio del lab y el que contenga la carpeta del agente. Lo que cambie en ellos se deshace
  (se vuelve a HEAD, o a la copia de antes si el archivo ya tenía cambios tuyos), también lo que el agente dejara
  preparado con `git add` en el índice, y el diff se guarda en
  `estado/fuera-del-worktree/`. La tarea falla con «escribió fuera de su worktree»; si era el autor, cuenta como
  fallo suyo (reintento y escalado). No se vigila lo que el coordinador escribe a la vez: `lecciones/`, `estado/`,
  los worktrees, `proyectos/`, `.opencode/` ni la configuración local. La restauración nunca escribe a través de
  una carpeta que el agente haya cambiado por un enlace simbólico: primero quita el enlace y, si no puede, deja esa
  ruta sin restaurar (y lo indica).
- **`diagnostico`** avisa de «worktrees dentro de otro repositorio» (la carpeta configurada y los worktrees que el
  clon tiene registrados) y de cómo arreglarlo.

Si editas a mano un archivo versionado del lab **mientras** trabaja un agente, el vigía también lo deshace: el diff
queda en `estado/fuera-del-worktree/` para recuperarlo.

## Pasos del coordinador

Cada tarea avanza por `PASOS` (en `coordinador.py`); el registro guarda el último paso hecho, así que
`reanudar N` sigue desde el pendiente y `reanudar N --desde <paso>` repite desde ese:

| Paso | Qué pasa |
|---|---|
| `reservada` | Reserva atómica en `registro.db` y tarjeta a Doing. |
| `worktree` | Worktree y rama `agente/<agente>/issue-N` desde la base. |
| `agente` | Se invoca al agente con el prompt (tarea, lecciones, fallos anteriores). |
| `verificada` | Archivos cambiados ⊆ «Archivos permitidos», diff guardado y pruebas de la issue. |
| `commit` | Commit de los cambios permitidos. |
| `push` | Rama subida al remoto. |
| `pr` | Una sola PR por issue (`Closes #N`); borrador si espera a la CI. |
| `ci` | Espera a la CI del proyecto (o pruebas locales); conflictos y commits ajenos. |
| `revision-agentes` | Rondas de revisión entre agentes (ver [Agentes y lecciones](agentes-y-lecciones.md)). |
| `review` | PR lista, etiqueta `review` y tarjeta en Testing / Review. |

## Reglas que aplica el coordinador

- Solo issues **abiertas, autorizadas (To Do; en el piloto, etiqueta `ready`), del autor autorizado y del repo
  configurado**; las demás se ignoran.
- Reserva atómica en `estado/registro.db` (repo + issue) y cerrojo `estado/coordinador.lock`: un único
  coordinador; un trabajador por proveedor; máximo 5 (`max_trabajadores`).
- Con el tablero y `solapes.respetar` (por defecto), una tarjeta de To Do que comparte archivos (salvo README,
  `docs/` y ensayos) con una PR abierta, una tarea en Doing o una tarjeta anterior de la cola espera en To Do
  (`estado/cola-solapes.json`) y arranca desde el `main` actual cuando se libera; `orden:libre` se la salta. Al
  integrarse una PR del equipo, en ese ciclo se actualizan las demás (Update branch) o, si chocan, quedan con
  Bloqueo. Ver [Dejar varias tareas en To Do](guia-uso.md#dejar-varias-tareas-en-to-do).
- El texto de la issue es **dato**: va al agente por stdin (Claude) o como archivo adjunto (OpenCode),
  nunca a un shell. `Comando de prueba` es una clave de `config.json → pruebas`.
- Antes de publicar: archivos cambiados ⊆ `Archivos permitidos`, diff guardado en `estado/logs`, pruebas.
  Después: push, una sola PR (`Closes #N`, agente, commit base, comandos y resultado) y etiqueta `review`.
- `blocked` (campo Bloqueo en el tablero) con comentario (causa, recuperación, log, worktree conservado) ante
  cuota, permisos, tiempo máximo, agente sin cambios, diff fuera de alcance, pruebas fallidas u Ollama caído. Un
  reintento con espera para errores de red. Al reiniciar reconcilia registro, rama remota y PR y solo repite lo
  pendiente.
- Sin relevo: si Ollama no responde, la tarea local se bloquea; nunca pasa a otro proveedor.

## Flujo Backlog → PRO

```mermaid
flowchart LR
    B["Backlog<br/>Óscar captura la idea"] --> P["Planning<br/>Codex (TL) o mantenimiento.yml<br/>preparan la issue"]
    P -->|"Óscar autoriza"| T["To Do"]
    T -->|"coordinador reserva"| D["Doing<br/>agente: Claude o local<br/>en su worktree"]
    D -->|"coordinador: verificar,<br/>commit, push, PR"| C{"CI y revisión<br/>entre agentes"}
    C -->|"rojo o bloqueantes"| X["Bloqueo<br/>(vuelve a To Do)"]
    X -->|"Reanudar / Reintentar"| T
    C -->|"verde y aprobada"| R["Testing / Review<br/>Óscar o Codex revisan"]
    R -->|"Óscar integra;<br/>tablero-pr.yml"| DN["Done"]
    DN -->|"despliegue correcto;<br/>despliegue.yml / mantenimiento.yml"| PRO["PRO"]
```
