# Estándares de desarrollo

[← Índice de la documentación](README.md)

Cada proyecto puede tener sus propios estándares de desarrollo: reglas con
un ID que los agentes reciben como skill al programar y al revisar. Viven en
la carpeta `.equipo-ia/estandares/` del repositorio del proyecto.

**Sin esa carpeta todo funciona como antes**: el coordinador no genera
skills ni toca `AGENTS.md`, y la revisión no cambia.

## Elegir un perfil y lanzar `estandares init`

Los perfiles disponibles son las carpetas de
[`plantillas/estandares/`](../plantillas/estandares/) en este laboratorio
(por ahora, `python`). Elige el que encaje con el lenguaje del proyecto y
lanza:

```bash
python3 equipo.py estandares init --perfil python --proyecto <proyecto>
# o, con el proyecto delante:
python3 equipo.py <proyecto> estandares init --perfil python
```

`--proyecto` es obligatorio si hay más de un proyecto dado de alta; con uno
solo, se usa ese. Con un perfil que no existe, el comando lista los
disponibles.

El comando no escribe nada en tu worktree. Clona el repositorio del
proyecto en un directorio temporal, crea la rama
`equipo-ia/estandares-<perfil>` con la carpeta `.equipo-ia/estandares/` y
abre una PR contra la rama por defecto. **Revisa y fusiona esa PR**: hasta
entonces, los agentes no ven los estándares. Si la carpeta ya existe en el
proyecto, el comando falla y no la sobrescribe. Si ya hay una PR abierta
desde esa rama, muestra su enlace en vez de abrir otra.

## Editar o añadir reglas

Las reglas se editan en los archivos `.md` de `.equipo-ia/estandares/` del
repositorio del proyecto, con un commit o PR normal. Es lo único que lee el
coordinador: cambiar `plantillas/estandares/` no afecta a proyectos ya
iniciados.

El formato (detallado en
[`plantillas/estandares/python/README.md`](../plantillas/estandares/python/README.md)):

- Cada regla empieza con un encabezado de nivel dos que contiene **solo**
  su ID, por ejemplo `## NOM-02`. El texto sigue debajo, puede ocupar varios
  párrafos y termina en la siguiente regla, en la sección `bloquea:` o al
  final del archivo.
- El ID es un prefijo en mayúsculas, un guion y dos dígitos
  (`[A-Z]+-[0-9]{2}`: `NOM-02`, `SEG-10`). Debe ser único en toda la
  carpeta; si se repite, vale la primera definición (por orden de archivo y
  línea) y el coordinador avisa en su log.
- Para añadir una regla, elige un prefijo que agrupe el tema y el siguiente
  número libre. Para editarla, cambia su texto sin tocar el ID, así los
  hallazgos antiguos siguen apuntando a la misma regla.

### Ejemplo con NOM-02

Así está NOM-02 en `.equipo-ia/estandares/estilo.md` tras iniciar el
perfil `python` (resumido a esa regla):

```markdown
## NOM-02

Nombra las clases concretas en `CapWords`. Usa un nombre que exprese
su responsabilidad, como `RepositorioTareasSQLite`.

bloquea:
- NOM-02
```

Para cambiar la regla, edita el párrafo bajo `## NOM-02`. Para que deje de
bloquear, quita la línea `- NOM-02` de la lista `bloquea:` y la regla pasa
a ser orientativa. Para que vuelva a bloquear, añade de nuevo la línea.

## Decidir qué reglas van en `bloquea:`

`bloquea:` no va dentro de cada regla: es una sección del archivo que
empieza con la línea literal `bloquea:` (sin `##`) y reúne, con una viñeta
`- ID` por línea, los IDs de las reglas que bloquean. Puede citar reglas
definidas en cualquier archivo de la carpeta. Si cita un ID que no existe,
el coordinador avisa en su log y lo ignora. Una lista vacía deja todas las
reglas del archivo como orientativas, salvo que otra lista las cite.

- **Bloqueante**: si el revisor detecta que el cambio la incumple, la
  revisión pide cambios. No detiene al agente mientras programa.
- **Orientativa** (fuera de `bloquea:`): el agente y el revisor la conocen,
  pero un incumplimiento no impide aprobar.

Pon una regla en `bloquea:` si incumplirla causa errores, problemas de
seguridad o un coste alto de arreglar más tarde, y si se puede comprobar en
el diff sin discutir gustos. Deja como orientativas las preferencias de
estilo o las reglas que tengan excepciones razonables. En caso de duda,
empieza por orientativa y pásala a `bloquea:` cuando veas que se incumple.

## Qué se genera en el worktree y qué ve el revisor

Si el worktree de una tarea tiene `.equipo-ia/estandares/`, el coordinador
genera con sus reglas, en cada invocación de un agente:

- La skill `estandares-proyecto` para Claude
  (`.claude/skills/estandares-proyecto/SKILL.md`) y para OpenCode
  (`.opencode/skills/estandares-proyecto/SKILL.md`). Se añaden a
  `.git/info/exclude` para que no entren en el commit.
- Una sección marcada al final de `AGENTS.md`, que el coordinador quita al
  terminar cada invocación.

En ambas, cada regla aparece con su ID y las de `bloquea:` llevan la marca
«(bloquea)». Ninguna de las dos llega al commit ni a la PR: en el diff solo
está el trabajo de la tarea.

El revisor recibe las mismas skills cuando se le invoca. Así puede citar el
ID en sus hallazgos (por ejemplo, «incumple NOM-02») y tratar como
bloqueantes solo los de las reglas marcadas «(bloquea)».
