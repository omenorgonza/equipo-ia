# Estándares de desarrollo

[← Índice de la documentación](README.md)

Cada proyecto puede tener sus propios estándares de desarrollo: reglas con
un ID que los agentes reciben como skill al programar y al revisar. Viven en
la carpeta `.equipo-ia/estandares/` del repositorio del proyecto.

**Sin esa carpeta todo funciona como antes**: el coordinador no genera
skills ni toca `AGENTS.md`, y la revisión no cambia.

## Elegir un perfil y lanzar `estandares init`

Los perfiles disponibles son las carpetas de
[`plantillas/estandares/`](../plantillas/estandares/) en este laboratorio.
Elige el que encaje con el stack del proyecto y lanza:

```bash
python3 equipo.py estandares init --perfil python --proyecto <proyecto>
# o, con el proyecto delante:
python3 equipo.py <proyecto> estandares init --perfil python
# con opciones del perfil (repite --opcion por cada una):
python3 equipo.py estandares init --perfil symfony-hexagonal --opcion idioma=es --opcion caso_uso=Handler
```

`--proyecto` es obligatorio si hay más de un proyecto dado de alta; con uno
solo, se usa ese. Con un perfil que no existe, el comando lista los
disponibles. Con una opción que el perfil no tiene o un valor no
permitido, el comando lista las opciones o valores válidos y no clona ni
abre nada.

### Perfiles

| Perfil | Stack | Opciones | Comprobadores |
|--------|-------|----------|---------------|
| `python` | Python (PEP 8, SOLID, capas) | ninguna | ninguno |
| `symfony-hexagonal` | PHP 8.x, Symfony, arquitectura hexagonal | `idioma`, `caso_uso` | PHPStan, Deptrac, PSR-4 de Composer |
| `react-ts` | React con TypeScript en capas | ninguna | ESLint (capas, `any`, hooks), `tsc` |

**`symfony-hexagonal`** organiza `src/` (o cada `src/<Contexto>/`) en
`Domain`, `Application` e `Infrastructure`, con las dependencias hacia
dentro, y añade reglas PSR (`PSR-01` PSR-4, `PSR-02` PER Coding Style),
de estilo (`EST-*`), nombres (`NOM-*`), arquitectura (`ARQ-*`) y SOLID
(`SOL-*`). Opciones:

- `idioma` (`es` por defecto, o `en`): idioma de los nombres del dominio.
  Cambia la regla `NOM-01` y los ejemplos de todas las reglas
  (`Pedido`/`Order`, `RepositorioPedidos`/`OrderRepository`).
- `caso_uso` (`Handler` por defecto, o `UseCase`): sufijo de los casos de
  uso de `Application` y de su entrada (`CrearPedidoHandler` +
  `CrearPedidoCommand`, o `CrearPedidoUseCase` + `CrearPedidoRequest`).
  Lo fija la regla bloqueante `NOM-03`.

**`react-ts`** organiza `src/` en `domain`, `application`,
`infrastructure`, `ui` y `app` (arranque), con reglas de TypeScript
(`TS-*`), nombres (`NOM-*`), arquitectura (`ARQ-*`), React (`REA-*`) y
SOLID (`SOL-*`). La tabla de importaciones permitidas está en su
[`README.md`](../plantillas/estandares/react-ts/README.md).

### Comprobadores automáticos

Lo que una herramienta puede verificar no depende del criterio de un
modelo: cada regla comprobable indica qué herramienta la verifica, y
el perfil trae su configuración, que `init` coloca en la **raíz** del
repositorio en la misma PR:

| Perfil | Archivo | Comprueba |
|--------|---------|-----------|
| `symfony-hexagonal` | `deptrac.yaml` | Capas `Domain`, `Application`, `Infrastructure` y `Framework` (Symfony/Doctrine solo desde `Infrastructure`); las clases de `src/` fuera de esas capas forman `SinCapa`, de la que nadie puede depender: `ARQ-01`, `ARQ-02` |
| `symfony-hexagonal` | `phpstan.dist.neon` | Tipos y errores estáticos, nivel 8: `EST-03` |
| `react-ts` | `eslint.config.mjs` | Capas con `eslint-plugin-boundaries` (todo archivo de `src/` pertenece a una capa), sin red ni almacenamiento del navegador en `domain` ni red en `ui`, sin `any`, reglas de hooks: `ARQ-01`, `ARQ-02`, `ARQ-04`, `TS-02`, `REA-02` |

Si la raíz ya tiene ese archivo, o una variante que la herramienta leería
en su lugar (`phpstan.neon`, `deptrac.yml`, `eslint.config.js`,
`.eslintrc.*`…), **no se toca**: la versión del perfil queda en
`.equipo-ia/estandares/comprobadores/` y la PR lo indica para que la
integres a mano.

**Los comprobadores no se activan solos.** La PR de instalación incluye
una sección «Comprobadores sugeridos (no activados)» con las claves de
`pruebas` listas para copiar y el comando para instalar las herramientas:

| Perfil | Clave | Comando |
|--------|-------|---------|
| `symfony-hexagonal` | `phpstan` | `vendor/bin/phpstan analyse --no-progress` |
| `symfony-hexagonal` | `deptrac` | `vendor/bin/deptrac analyse --no-progress` |
| `symfony-hexagonal` | `psr4` | `composer dump-autoload --optimize --strict-psr` |
| `react-ts` | `eslint` | `node_modules/.bin/eslint src` |
| `react-ts` | `tipos` | `node_modules/.bin/tsc --noEmit --strict --noImplicitAny --noImplicitThis --strictNullChecks --strictFunctionTypes --strictBindCallApply --strictPropertyInitialization --useUnknownInCatchVariables --alwaysStrict` (fuerza cada opción estricta aunque `tsconfig.json` la desactive: `TS-01`) |

Para activarlos:

1. Instala las herramientas en el proyecto con el comando de la PR
   (`composer require --dev phpstan/phpstan deptrac/deptrac` o el
   `npm install --save-dev …` de `react-ts`) e intégralo.
2. Copia las claves a `pruebas` en `proyectos/<proyecto>/config.json`
   (o en el `config.json` del laboratorio). Son listas de argumentos,
   como el resto de `pruebas`.
3. Úsalas: como «Comando de prueba» de las tareas (ver
   [CI y pruebas](ci-y-pruebas.md)) o, en proyectos con CI propia, como
   pasos del workflow del proyecto, para que la CI las ejecute en cada PR.

`--strict` solo fija el valor por defecto de las opciones estrictas: un
`"noImplicitAny": false` en `tsconfig.json` seguiría ganando. Por eso el
comando repite cada opción (`--noImplicitAny`, `--strictNullChecks`…), que
en la línea de comandos sí prevalece sobre `tsconfig.json`.

En proyectos Vite con `tsconfig` por referencias, añade `"-p",
"tsconfig.app.json"` tras `node_modules/.bin/tsc` en `tipos`, conservando
todas las opciones estrictas del perfil.

### Crear un perfil con opciones o comprobadores

Un perfil es una carpeta con archivos `.md` de reglas. Opcionalmente:

- `perfil.json` (no se copia al proyecto) con `opciones` (cada una con
  `defecto` y `valores`; cada valor puede definir variables extra),
  `pruebas` (claves sugeridas), `equivalentes` (variantes de un
  archivo de raíz que impiden añadirlo) y `dependencias` (comando de
  instalación). Si existe, `{{clave}}` en cualquier archivo del perfil se
  sustituye por la opción o variable elegida, y una marca desconocida es
  un error.
- `raiz/`: archivos que van a la raíz del repositorio del proyecto.

Sin `perfil.json` (como `python`), los archivos se copian tal cual.

El comando no escribe nada en tu worktree. Clona el repositorio del
proyecto en un directorio temporal, crea la rama
`equipo-ia/estandares-<perfil>` con la carpeta `.equipo-ia/estandares/`
(y, si el perfil los trae, los archivos de sus comprobadores en la raíz)
y abre una PR contra la rama por defecto, que indica las opciones
aplicadas. **Revisa y fusiona esa PR**: hasta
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
- El ID debe seguir el formato de un prefijo en mayúsculas, un guion y dos dígitos
  (`[A-Z]+-[0-9]{2}`, por ejemplo `NOM-02`, `SEG-10`). El ID debe ser único en
  toda la carpeta; si se repite, vale la primera definición (por orden de archivo
  y línea) y el coordinador avisa en su log.
- La sección `bloquea:` puede citar IDs de otros archivos; su formato y qué
  ocurre con los IDs sin definición se explica en
  [«Decidir qué reglas van en `bloquea:`»](#decidir-qué-reglas-van-en-bloquea).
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
