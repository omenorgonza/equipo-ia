# Agentes y lecciones

[← Índice de la documentación](README.md)

## Perfiles

| Quién | Papel | Qué hace |
|---|---|---|
| **Óscar** | Decide | Captura ideas en Backlog, autoriza pasando a To Do, integra las PR. |
| **Codex** | Team Leader (TL) | Prepara las issues (Planning) con agente, archivos permitidos, criterios y prueba; revisa las PR. |
| **Claude** (`agent:claude`) | Desarrollador senior | Claude Code con la sesión Pro. Es el `revision.senior`: revisa, recibe las tareas escaladas y puede delegar subtareas. |
| **local** (`agent:local`) | Desarrollador junior | OpenCode + Ollama en tu PC. Sus fallos se reintentan y escalan al senior. |
| **codex** (`agent:codex`, opcional) | Revisor y, a veces, autor | Codex CLI (`codex exec`) con tu sesión de ChatGPT. Ver [Motores del equipo](#motores-del-equipo). |
| **local-plus** (`agent:local-plus`, opcional) | Desarrollador local para tareas medianas | Un segundo modelo de Ollama más potente, sin coste. Ver [Motores del equipo](#motores-del-equipo). |

Para Codex (TL): usa `plantillas/plantilla-tarea-codex.md`, con la misma cuenta de `gh` que `autor_autorizado` y
el repo de `config.json → repo`. Para reencolar una issue bloqueada tras corregirla, basta con volver a poner
`ready` (piloto con etiquetas) o vaciar Bloqueo en el tablero.

Cómo instalar y aceptar cada agente: [Instalación](instalacion.md#agentes-configurar-y-aceptar-los-desarrolladores-fase-2).

## Revisión entre agentes (paso `revision-agentes`)

Antes de que una PR llegue a **Testing / Review**, otro agente la revisa en **dos rondas como mínimo**. La PR
sigue en borrador (proyectos con `--prueba ci`) hasta que la revisión la aprueba. Configuración en `equipo.json`
(o en el `config.json` del proyecto; sin nada escrito se aplican estos valores):

```json
"revision": {"rondas_minimas": 2, "rondas_maximas": 3, "revisores": {"local": "claude", "claude": "claude"}, "senior": "claude"}
```

- **Revisor**: el que diga `revisores` para ese autor; si no hay, otro agente activo distinto del autor. Con
  `claude → claude` es una sesión nueva. Arranca sin la conversación del autor: recibe objetivo, criterios, diff,
  resultado de la CI o de las pruebas, lecciones del autor y hallazgos anteriores. Va en **solo lectura**; si
  modifica archivos o lo intenta, o su veredicto no es un JSON válido, la ronda no cuenta (se descarta lo que haya
  escrito y se repite una vez; a la segunda, Bloqueo). Los revisores respetan `max_por_proveedor`.
- **Rondas**: cada una se publica en la PR («Revisión 1/2 · revisor: claude»). Con hallazgos **bloqueantes**, el autor
  los recibe y corrige, se repiten las pruebas y la CI, y va la siguiente ronda. Los **menores** se anotan y no frenan.
  La ronda 2 se hace siempre. Si entran commits nuevos tras aprobarse, hay rondas nuevas.
- **Escalado**: si tras la ronda 2 quedan bloqueantes y el autor no es el `senior`, la etiqueta cambia a la del senior,
  se explica en la issue y el senior sigue en la misma rama con el historial. Puede delegar hasta 3 subtareas en el
  junior: issues hijas, sin autorizar hasta que Óscar las pase a To Do.
- **Rondas agotadas** (`rondas_maximas`) → Bloqueo con los hallazgos pendientes. `reanudar N --desde agente` se los pasa
  al agente; si los corriges tú en el worktree, `reanudar N`. `reanudar N --desde revision-agentes` pide rondas nuevas.
  `reanudar N --aceptar-revision` acepta el código tal cual. Si las rondas se agotan **por segunda vez** en la misma
  tarea, el Bloqueo ya no ofrece «Reintentar con el agente», solo las tres opciones de
  [Revisión que converge](#revisión-que-converge-carreras-ronda-3-y-crecimiento-del-diff).
- **Candidatas**: cada hallazgo bloqueante corregido deja una evidencia asociada al autor y a la issue.
- La descripción de la PR lleva la sección «Revisión entre agentes» con rondas, revisores y resultado.

### Qué bloquea: solo fallos reales (`criterio`)

La revisión no debe alargar cada tarea con casos rarísimos ni con mejoras que la tarjeta no pide (en la #35 se agotaron
las tres rondas con una tarea que cumplía sus criterios). Con `"criterio": "normal"` (por defecto), un hallazgo
**bloquea solo** si es de una de estas tres clases:

1. **Incumple un criterio de aceptación** de la tarjeta (o deja sin probar lo que la tarea exige probar).
2. **Rompe el uso normal**: algo que falla usando el cambio como se espera, con datos y pasos habituales.
3. **Seguridad o privacidad**: secretos, permisos, datos personales, ejecución no prevista.

No bloquean (van como **menores**): carreras con escrituras parciales de GitHub, combinaciones improbables de agentes
inactivos, caídas justo entre dos pasos, mejoras, estilo, deuda, y lo que la plataforma no permite (p. ej. configurar
una vista del tablero que la API de Projects no expone). El coordinador lo comprueba, no solo se lo pide al revisor:

- Cada bloqueante debe traer **`como_reproducir`** (pasos de uso normal, o el criterio exacto, y qué se ve mal). Sin él,
  **cuenta como menor**.
- Desde la ronda 2 (rondas de regresiones), el revisor indica la `relacion` de cada bloqueante: `pendiente`, `regresion`
  o `nuevo`. Solo siguen bloqueando los **pendientes** (marcados así y en un archivo que ya tenía un bloqueante en
  una ronda anterior del ciclo) y las **regresiones** (marcadas así, en cualquier archivo: una corrección puede romper
  a un consumidor que no edita). Un bloqueante **nuevo** cuenta como menor, aunque esté en un archivo que ya tenía un
  bloqueante en otra ronda, y uno **sin `relacion`** también. La ronda intensiva (`intensiva_cada`) sí puede abrir bloqueantes nuevos, con `como_reproducir`.
- Las pruebas en rojo bloquean siempre.
- La PR lo dice: el comentario de la ronda marca cada uno con «el revisor lo marcó bloqueante; cuenta como menor:
  _motivo_», y la sección «Revisión entre agentes» indica el criterio y cuántos se han rebajado. Los rebajados no
  generan candidatas (el autor no tuvo que corregirlos).

`"criterio": "estricto"` acepta los bloqueantes del revisor sin exigir `como_reproducir` ni `relacion`, con las
excepciones de compilación y estándares del proyecto. La tarjeta de flecos se activa con `"tarjeta_flecos": true`.

En todos los modos, incluido el estricto, si el revisor marca un archivo `.py` como bloqueante porque «no compila»
(por ejemplo, `SyntaxError` o `IndentationError`), el coordinador intenta compilarlo en memoria en el worktree,
sin ejecutarlo. Si compila, el hallazgo pasa a menor y `rebajado` indica el motivo. Un error de compilación real
sigue bloqueando y, si el archivo no se puede comprobar, esta verificación conserva el hallazgo original.
Los hallazgos con origen `pruebas` quedan fuera de esta comprobación.

`"criterio": "laxa"` (o la etiqueta **`revision:laxa`** en la issue, que manda sobre el `config.json` solo para esa
tarea) es aún más corta: **solo bloquean los criterios de aceptación incumplidos** (el revisor cita el criterio en el
campo `criterio`) **y la seguridad** (`"clase": "seguridad"`). Un fallo del uso normal que ningún criterio pide cuenta
como menor («revisión laxa: solo bloquean criterios de aceptación incumplidos y seguridad»).

### Revisión que converge: carreras, ronda 3 y crecimiento del diff

En la #62 (9 rondas, 447 líneas de guardas) y la #12 (una casilla de `tasks.md`, 6 rondas y 713 líneas), cada ronda
encontraba otra carrera entre procesos («haz que el coordinador mueva la tarjeta justo entre la última lectura y
`t.mover`…»), el autor añadía otra guarda y aparecía otra carrera, con la CI en verde todo el tiempo. Para un equipo
de una persona eso gasta cuota y tiempo sin mejorar nada. Con `normal` y `laxa`, el coordinador lo corta así:

- **Carreras y fallos transitorios son menores.** Un bloqueante cuyo detalle o `como_reproducir` describe una carrera
  (otro proceso que escribe entre la lectura y la escritura, dos procesos a la vez) o un fallo transitorio
  (escrituras parciales, cortes o caídas a mitad de un paso, «haz fallar dos veces la consulta a GitHub») cuenta como
  menor, con la nota «carrera entre procesos o fallo transitorio: no es un fallo del uso normal (patrón: «…»)», que
  indica la frase que lo delató. Va a la tarjeta de flecos. Se detecta por frases concretas («condición de carrera»,
  «carrera entre procesos», «entre la lectura y la escritura»…), no por la palabra «carrera» suelta: un criterio como
  «el formulario guarda la carrera profesional» sigue pudiendo bloquear. Las palabras «justo entre/antes/después»,
  «mientras», «entre dos pasos» o «entre el paso… y» solo cuentan si además interviene otro actor («haz que el
  coordinador…», «alguien», «otro usuario», «GitHub cambia…»): «el asistente muestra un resumen entre los pasos 2 y
  3», reproducido por un solo usuario, sigue bloqueando (#75). El actor tiene que estar nombrado: «haz que el
  asistente muestre…» no cuenta como otro actor.
- **Desde la ronda 3, solo criterios.** En la ronda 3 y siguientes (salvo la intensiva), un bloqueante que no cita un
  criterio de aceptación de la tarea en su campo `criterio` (el texto, un fragmento reconocible o su número en la
  lista) cuenta como menor. El prompt del revisor se lo dice en esa ronda.
- **Freno al crecimiento del diff.** Tras una corrección, si el diff de la PR supera en más de
  `crecimiento_max` % (50 por defecto) el primer diff revisado del autor actual, hay **Bloqueo sin más rondas**.
  Se aplica si ese primer diff tiene al menos 10 líneas añadidas o eliminadas. Tras un escalado, la primera
  ronda que revisa el trabajo del nuevo autor fija su referencia. `"crecimiento_max": 0` lo apaga.
  También vale con `estricto`.
- **Reintento sin cambios.** Si «Reintentar con el agente» recibe hallazgos pendientes y termina sin modificar
  archivos, el diff ya confirmado pasa a un ciclo nuevo de revisión con una nota en la PR.
- **Las tres opciones de Óscar.** Ese Bloqueo, y el de unas rondas agotadas por segunda vez en la misma tarea, no
  ofrecen «Reintentar con el agente» (ni en el texto ni en el panel), solo:
  1. **Aceptar el código tal cual**: `reanudar N --aceptar-revision`. La PR pasa a Testing / Review y su sección dice
     «aceptada por Óscar», con los hallazgos pendientes a la vista.
  2. **Corregirlo tú** en el worktree y `reanudar N` (rondas nuevas).
  3. **Replantear la tarea**: dividirla o concretar sus criterios en la issue, o ponerle la etiqueta `revision:laxa`, y
     `reanudar N` (o cerrarla).

```json
"revision": {"criterio": "normal", "crecimiento_max": 50}
```

### Tarjeta de flecos (`tarjeta_flecos`)

Los menores no se pierden. Cuando la PR queda aprobada y hay hallazgos menores (también los rebajados) en las rondas
del ciclo, el coordinador crea **una sola** issue «Flecos de #N: …» en **Planning** (prioridad P3), con la etiqueta
del autor, la lista completa sin repetir (si son muchos se acortan los textos, nunca se quita ninguno), los archivos
permitidos, un criterio por fleco (o uno que remite a la lista si no caben) y la dependencia de #N. Óscar borra
los que no merecen arreglo y la pasa a To Do si quiere. La sección de la PR enlaza la tarjeta. Sin menores no crea
nada; con `"tarjeta_flecos": false`, tampoco. Una por tarea: rondas nuevas después no crean otra. Si GitHub falla al
crearla, la tarea sigue (ya está aprobada) y el log lo dice.

Sin la clave, `tarjeta_flecos` sigue al criterio que resulte (equipo.json con el `config.json` del proyecto encima):
activada con `normal`, desactivada con `estricto`. Por eso `config.example.json` no la escribe: un `true` en
`equipo.json` se impondría a un proyecto que solo cambie a `"criterio": "estricto"`. Escríbela solo para forzarla.

```json
"revision": {"criterio": "normal", "tarjeta_flecos": false}
```

**Revisión previa obligatoria (p. ej. AcademIA)**, en el `config.json` del proyecto:

```json
"revision": {"antes_de_pr": true, "pruebas_locales": ["phpunit", "vitest"], "intensiva_cada": 3}
```

- Las rondas van **antes de subir la rama y abrir la PR**, sobre el diff local y con las pruebas en el worktree: en la
  ronda 1, la de la issue; desde la 2, además todas las de `pruebas_locales` (claves de `pruebas`). Una prueba en rojo
  es un hallazgo bloqueante. Si alguna no se puede ejecutar, o no hay ninguna, **no se abre la PR**: Bloqueo.
- La descripción incluye las rondas, comandos ejecutados, resultados y riesgos residuales.
- `intensiva_cada: 3` añade una ronda intensiva (arquitectura, seguridad, deuda) antes de la 3.ª, 6.ª, 9.ª… PR.

## Reintento y escalado automáticos cuando el junior falla

Si el agente junior (cualquiera que no sea `revision.senior`, normalmente `local`) falla la tarea **por su culpa**, el
equipo no se para a la primera ni hace falta tocar etiquetas, worktrees ni el registro:

1. **Reintento**: se descarta lo que dejó el intento (los cambios sin confirmar del worktree, incluidos los archivos
   fuera de alcance, que nunca llegan al commit) y el junior lo intenta otra vez. Su prompt lleva la causa del fallo.
2. **Escalado**: si vuelve a fallar, la tarea pasa al `senior` (claude): cambia la etiqueta (`agent:claude`), el campo
   **Agente** de la issue y se comenta en ella con los intentos. El senior parte de un worktree limpio en la misma rama.
3. **Si también falla el senior** → Bloqueo como siempre, con el historial de los intentos en el campo Bloqueo, el
   comentario y el log `bloqueo`.

Cuenta como culpa del agente: terminar con código ≠ 0 o por tiempo máximo, no modificar nada, el diff fuera de
«Archivos permitidos» y las pruebas de la issue en rojo. **No** se reintenta ni se escala (Bloqueo como hasta ahora):
cuota agotada, ejecutable no encontrado, permisos, red, pruebas que no llegan a ejecutarse (código
126/127, tiempo de pruebas agotado o clave no declarada) o fallos de la revisión entre agentes (que tiene
su propio escalado). Un agente **desbordado** (contexto lleno o salida cortada) no repite: escala al primer fallo
([Qué tareas dar a los agentes locales](#qué-tareas-dar-a-los-agentes-locales)). Cada fallo del junior anota una
lección pendiente en `estado/lecciones-pendientes.md`. Si el
senior no está activo, cuando el junior gasta sus intentos la tarea queda en Bloqueo.

### Activar y ajustar el escalado

**Desde el panel.** Cada proyecto tiene la casilla «Escalar al senior» y el selector «tras N fallo(s) del junior».
Pulsa «Guardar escalado»: el panel cambia solo esas dos claves del `config.json` del proyecto y el equipo en marcha
las aplica en el ciclo siguiente, sin reiniciar.

**A mano, en `proyectos/<nombre>/config.json`** (o en `equipo.json` para todos los proyectos):

```jsonc
"escalar_fallos": true,      // false: el primer fallo bloquea la tarea, sin reintento ni escalado
"fallos_para_escalar": 2     // intentos del junior antes de pasar al senior (1–5; con 1 escala al primer fallo)
```

`escalar_fallos` también entiende `"false"`, `"no"` o `0` escritos a mano (y `"true"`, `"sí"`, `1`). Con un valor
que no entiende —también un `null` explícito—, lo deja **activado** y lo avisa una vez en el log; si la clave no
está, queda activado sin aviso. Lo mismo vale para `activo` y `standalone` de
cada agente y para `revision.antes_de_pr` (este, si no se entiende, queda apagado).

Los intentos gastados se guardan en el registro: tras un Bloqueo y `reanudar`, el junior solo tiene los que le
quedaban (si ya los gastó, la tarea pasa directamente al senior). Cuando el agente **termina** la tarea (su trabajo
llega al commit), el contador vuelve a cero: si después la CI sale en rojo y ejecutas `reanudar N --desde agente`,
empieza con todos sus intentos (si la tarea ya había escalado, sigue con quien la terminó). Si después de escalar
devuelves la etiqueta al junior, manda la etiqueta: el coordinador pone el campo Agente al día y el junior empieza
con todos sus intentos.

Si una issue no tiene exactamente una etiqueta de agente, el Bloqueo dice cuáles valen: solo las de los agentes
activos.

## Motores del equipo

Además de Claude y del agente local, el equipo admite más motores. Cada uno es una entrada de `agentes` en
`equipo.json` (para todos los proyectos) o en el `config.json` de un proyecto; `config.example.json` trae `codex`
y `local-plus` apagados (`"activo": false`). **Sin estas claves todo funciona como siempre**: sin cadena de
escalado, sin reservas y sin agentes nuevos. Nada de esto guarda cuentas ni datos personales en el repo.

### Añadir Codex (sesión de ChatGPT)

1. Instala Codex CLI e inicia sesión con tu cuenta de ChatGPT: `codex login`. La sesión queda en tu perfil de
   usuario (`~/.codex`), fuera del repo.
2. En `agentes`, activa la entrada:

   ```json
   "codex": {"activo": true, "etiqueta": "agent:codex", "proveedor": "codex", "bin": ["codex"],
             "args": ["exec", "--sandbox", "workspace-write"]}
   ```

3. `python3 equipo.py <proyecto> diagnostico` muestra la versión y el estado de la sesión (`codex login status`)
   sin secretos: tokens y claves salen enmascarados. Avisa si no hay sesión o si Codex usa una API key (de pago).
4. `python3 equipo.py <proyecto> probar codex` hace la prueba de aceptación.

El coordinador lanza `codex exec … --json -` con el prompt por la entrada estándar y sin las variables `OPENAI_*` ni
`CODEX_API_KEY`: siempre usa la sesión de ChatGPT, nunca la API de pago. **Como autor** (`agent:codex`) trabaja
con el sandbox `workspace-write` en su worktree y sigue el camino de siempre: commit → PR → CI → revisión. **Como
revisor** va con `--sandbox read-only`, sin aprobaciones automáticas ni sesiones anteriores; si aun así escribe, o
lo intenta (un evento `file_change`), la ronda no cuenta y se descartan sus cambios.

> Para una tarea de Codex: `tablero.py nueva --agente codex` (admite cualquier agente activo), el desplegable del
> panel o el campo Agente del tablero ([Cambiar el agente de una tarea](tablero.md#cambiar-el-agente-de-una-tarea)).

### Revisores y reservas

Para que el trabajo de Claude lo mire otro modelo (y repartir la cuota), en `revision`:

```json
"revision": {"revisores": {"claude": "codex", "local": "claude", "codex": "claude"}, "reservas": {"codex": "claude"}}
```

- `revisores`: quién revisa a cada autor (si el revisor está apagado, revisa otro agente activo, el senior primero).
- `reservas`: si un revisor se queda **sin cuota**, revisa su reserva en esa ronda y la PR lleva una nota
  («el revisor `codex` no tiene cuota: revisa `claude` (reserva)»); la ronda sigue contando.
  Si la reserva es **el propio autor** (p. ej. Claude escribió el cambio y `codex` → `claude`), revisa otro agente
  activo (el senior primero) y la nota lo explica («su reserva `claude` es el autor del cambio, así que revisa
  `local`»). Si no hay ninguno, el autor revisa su propio cambio en una sesión nueva y la nota lo dice claramente
  («⚠ `claude` revisa su propio cambio»), para que lo mires con más cuidado.
  Si el **sustituto también se queda sin cuota**, vale su propia reserva o, si no tiene, la del revisor original, y
  se siguen las mismas reglas sin repetir a nadie en esa ronda (p. ej. `codex` y `local` sin cuota: revisa
  `local-plus`; si no queda nadie, el autor con la nota de autorrevisión). Solo se bloquea si no queda ninguno.
- Un **autor sin cuota** (Codex o Claude) no es culpa del agente: la tarea espera en To Do a que se renueve, o pasa
  a su reserva de `autores.reservas` (p. ej. `{"codex": ["local-plus", "claude"]}`) si la cuota no vuelve en
  `autores.espera_max_min` (60) minutos. La etiqueta `agente-fijo` la hace esperar siempre
  ([Cuando se acaba la cuota](guia-uso.md#cuando-se-acaba-la-cuota)).

### Añadir un segundo agente local

Si Ollama no responde en HTTP local por el puerto 11434, el coordinador intenta arrancar
`ollama serve` una vez por invocación. Si sigue apagado o el modelo falla al cargar por CUDA o memoria,
con `escalar_fallos` activo la tarea pasa directamente al siguiente agente disponible. El comentario
indica el motivo. Si no queda otro agente, se pausa con el diagnóstico **Motor local no disponible**.

Desde WSL se arranca `ollama.exe` de Windows y se consulta la RAM de Windows con `powershell.exe`.
Si el ejecutable de Ollama no está en el PATH, PowerShell busca la instalación en `%LOCALAPPDATA%\Programs\Ollama`.

En Windows, WSL y Linux puedes fijar `"ram_minima_gb": 21` en el agente para saltarlo si hay menos de
21 GiB disponibles antes de arrancar. Con cero, sin dato de memoria o con un servidor remoto se omite la comprobación.

Para tareas medianas sin coste, un modelo de Ollama más grande (por ejemplo `gpt-oss:20b` con 32k de contexto):

1. `ollama pull gpt-oss:20b` y, si su contexto por defecto es corto, una variante con `num_ctx 32768`
   (`diagnostico` y `configurar-local` te dan los comandos).
2. Añade el agente en `agentes` (copia `local-plus` de `config.example.json` y pon `"activo": true`).
3. Fija su modelo: `python3 equipo.py <proyecto> configurar-local --agente local-plus --modelo gpt-oss:20b-32k:latest`.
   Solo cambia ese agente (en el archivo donde está definido); el agente `local` y el modelo por defecto de
   `opencode.json` no se tocan. Si `opencode.json` tiene su propio catálogo de modelos, el nuevo se añade.

Cada agente local se lanza con `opencode run --standalone --model <su modelo>`: su propia ejecución, sin compartir
sesión con el otro. Si tu OpenCode no conoce `--standalone`, pon `"standalone": false` en el agente.
`diagnostico` lista el catálogo de OpenCode (`opencode models`) y avisa si el modelo de un agente local no está
instalado en Ollama o no aparece en ese catálogo, que es lo que haría fallar al agente al arrancar. Si el servicio de
OpenCode no arranca, usa lo que `opencode models` llegara a listar o, si no listó nada, el catálogo propio de
`opencode.json` (`provider.ollama.models`), y dice de dónde lo ha sacado.

`probar <agente>` trabaja en una carpeta nueva de `estado/pruebas/` que es su propio repo git: OpenCode escribe en
la raíz git del directorio actual, así que sin ese repo el archivo de la prueba caería en la raíz del laboratorio.
Si no puede crear ese repo (`git init` falla, p. ej. por un `git_bin` mal puesto), `probar` se detiene con `FALLO`
antes de lanzar el agente.

Si añades un agente solo en el `config.json` de un proyecto, `python3 equipo.py <proyecto> preparar` crea su
etiqueta (`agent:<nombre>`) en los repos del proyecto; repite también el resto de la preparación de GitHub
(variables y comprobación del secreto `TABLERO_TOKEN`) sin tocar el código. Solo dice «etiquetas al día» si GitHub
las aceptó todas: si rechaza alguna (token sin permiso de escritura, red…), lista cada etiqueta con su motivo, la deja
en «Pendiente para Óscar» y termina con error.

### Cadena de escalado

Con varios agentes, el junior no tiene por qué saltar directamente al senior:

```json
"cadena_escalado": ["local", "local-plus", "claude"]
```

Cuando un agente de la cadena gasta sus `fallos_para_escalar` intentos, la tarea pasa al **siguiente agente activo**
de la cadena (etiqueta, campo Agente y comentario «pasa a `local-plus` (siguiente en la cadena de escalado)»). Con el
valor por defecto (2), dos fallos de `local` → `local-plus`; dos de `local-plus` → `claude`. Los agentes que no
están en la cadena escalan al `senior`, como siempre. El panel muestra la cadena junto al ajuste del escalado; se
cambia en el `config.json` y `vigilar` la relee en cada ciclo.

### Qué tareas dar a los agentes locales

Un modelo local (Gemma, gpt-oss…) tiene un contexto pequeño: con 32k tokens caben unos 120 KB de texto **en total**,
y de ahí salen también el prompt, las herramientas, lo que piensa y lo que escribe. Si lee archivos grandes, se
le llena el contexto, **olvida la tarea** («the user hasn't asked anything») y se corta. Fue lo que pasó en la #178:
gpt-oss leyó trozos de `diagnosticos.py`, `panel.py` y `panel.html` (más de 60 KB cada uno) y terminó con
`Error: Response still truncated after two output token limit continuations`.

**Dales** tareas de 1 a 3 archivos pequeños, con criterios muy concretos: una función nueva, una prueba, una página
de `docs/`, un ajuste en un archivo que no pase de unas pocas decenas de KB. **No les des** tareas que toquen los
archivos grandes del laboratorio (`coordinador.py`, `diagnosticos.py`, `panel.py`, `panel.html`, el ensayo) ni
patrones amplios (`src/**`): para eso, `claude` o `codex`, o que el planificador las divida.

El equipo lo aplica solo:

- **`max_kb_archivos`** en cada agente (KB que pueden sumar los archivos permitidos de una tarea para dársela;
  `config.example.json` trae 40 en `local` y `local-plus`):

  ```json
  "local-plus": {"proveedor": "ollama", "modelo": "ollama/gpt-oss:20b-32k", "max_kb_archivos": 40}
  ```

  Antes de llamar al autor, el coordinador suma lo que ocupan en la base los archivos versionados que encajan con
  «Archivos permitidos». Si pasan del límite, la tarea **salta al primer agente de la cadena al que le caben** (o al
  senior) **sin gastar intentos** del que no puede con ella, con un comentario «La tarea pasa a `claude`…» que da las
  dos cifras. P. ej. con 40 en `local-plus` y una tarea de 120 KB: `local-plus` → `claude` directamente. Si no le
  caben a **ningún** agente activo, la tarea no se le da a uno que no puede con ella: queda en Bloqueo (sin gastar
  intentos) pidiendo dividirla o activar un agente con más contexto. Sin la clave (o con 0), sin límite. Solo se
  comprueba antes de la primera entrega: las correcciones las hace quien escribió el código.
- **El planificador** recibe el límite de cada agente («solo si los archivos de la subtarea suman como mucho 40 KB»)
  y, si aun así sugiere un local para una subtarea que no le cabe, el coordinador la sube por la cadena hasta el
  primero al que le cabe (o el senior, u otro agente activo al que le quepa). Si no le cabe a ninguno, ese plan no
  vale: se pide otro y, si el segundo tampoco, Bloqueo.
- **Si se desborda igualmente** (OpenCode termina con «Response still truncated…», «context length exceeded»,
  «prompt is too long»…), salga con código 1 o con 0 —con o sin cambios a medias, que se descartan—, el equipo lo
  reconoce como **Agente
  desbordado**: repetir con el mismo agente no ayuda, así que gasta todos sus intentos de golpe y **escala ya** al
  siguiente de la cadena. El comentario del escalado lleva el «Diagnóstico de espacio» con su texto sencillo. Solo
  si no queda nadie más se pausa la tarea, con el diagnóstico «Agente desbordado» (no «sin diagnóstico») y la opción
  recomendada «Cambiar de agente».
- **`diagnostico`** muestra, para cada agente local, su contexto (`num_ctx` del modelo), su `max_kb_archivos` y la
  cifra recomendada para ese contexto (~un tercio del contexto para los archivos: 32k tokens → ~40 KB); avisa si el
  límite falta o es demasiado alto.

### Evaluar a local-plus y su reparto

El banco de `evaluaciones/casos/` mide al agente con tareas reales: cada caso trae su enunciado, los archivos de
partida en `inicio/` y la orden de verificación en `caso.json`. La evaluación la lanza Óscar en su PC:

```bash
python3 equipo.py <proyecto> evaluar local-plus                 # ejecuta el banco y escribe el informe
python3 equipo.py <proyecto> evaluar local-plus --solo-preparar # solo comprueba el montaje
```

Con `--solo-preparar` no se lanza el agente ni las pruebas y no se escribe informe: solo prepara cada caso en una
carpeta temporal para comprobar que el montaje es válido. La ejecución real usa los tiempos `timeout_agente_s` y
`timeout_pruebas_s` de la configuración, prepara una copia temporal por caso y deja el informe en
`docs/evaluaciones/<agente>-<AAAA-MM-DD>.md` (una evaluación del mismo agente y día sustituye la del día).

**La nota** es la media de los casos en escala 0–10 (caso aprobado: 10, fallido: 0), redondeada a dos decimales; sin
casos, 0. La nota se traduce a reparto con la clave `reparto` del `config.json` (`{"nota": X, "nivel": "…"}`), que
Óscar fija tras leer el informe (tarjeta de seguimiento):

| Nota | Nivel | Reparto de referencia |
|---|---|---|
| < 6,5 | bajo | 0 % |
| 6,5 ≤ nota < 8 | medio | 25 % |
| ≥ 8 | alto | 50 % |

El planificador no aplica cuotas porcentuales. **El nivel medio todavía no cambia el reparto**. Solo con nivel
alto y `local-plus` activo, el planificador sugiere `local-plus` para las subtareas cuyos archivos permitidos caben
en su `max_kb_archivos` y `claude` (o, si está inactivo, otro agente activo) para las demás. Si falta `nivel`,
`reparto_alto` usa la nota (8 o más). Sin la clave `reparto`, nada cambia.

**Desborde a claude**: si los archivos permitidos de una tarea superan el `max_kb_archivos` de `local-plus`, la tarea
salta al siguiente agente de la cadena al que le quepan (normalmente `claude`) sin gastar intentos. Y si `local-plus`
se desborda igualmente (contexto lleno, salida cortada), no repite: escala ya al siguiente de `cadena_escalado`
(`local-plus` → `claude`).

**Revisión obligatoria de local-plus**. Para todos los agentes, `cargar_config` fija un mínimo de dos rondas,
incluso con `rondas_minimas: 0`. Si `local-plus` figura como revisor de su propio trabajo, el coordinador lo
sustituye por otro agente activo. Si no hay ninguno, `exigir_revisor` deja la tarea en **Bloqueo** al iniciar la ronda.

- Con `revision.antes_de_pr: false` (por defecto), la PR ya está abierta. El bloqueo impide pasar a **Review** o integrar la PR.
- Con `revision.antes_de_pr: true`, la tarea se bloquea antes de subir la rama y abrir la PR.

La regla `aceptable` exige al menos una ronda con otro revisor para que la gestión automática pueda aceptar el
trabajo de `local-plus`. Óscar puede aceptarlo manualmente con `reanudar N --aceptar-revision`.

**Ciclo completo**: evaluar → nota → reparto → lecciones (`estado/lecciones/local-plus.md`) → revisión obligatoria. Tras cada
evaluación, Óscar sube el informe a `docs/evaluaciones/`, fija `reparto` en la configuración (tarjeta de seguimiento)
y los fallos típicos del banco se convierten en lecciones para el agente.

### Turnos de GPU

`max_por_proveedor` (1 por defecto) limita cuántos agentes de un **mismo proveedor** trabajan a la vez, contando a
los revisores. Los dos agentes locales comparten el proveedor `ollama`, así que con `1` **nunca corren a la vez**
y no se pelean por la GPU: el segundo espera su turno («esperando turno de local-plus (ollama)»). Claude, Codex y
Ollama son proveedores distintos y sí pueden trabajar en paralelo.

## Lecciones y skills

Una **lección** es una regla general revisada por una persona. Cada prompt de autor o revisión incluye
las reglas más recientes del autor hasta `lecciones.max_inyectadas` (10 por defecto, 0 para omitirlas).
`diagnostico` muestra el total de lecciones, el tamaño del bloque que se inyecta y el exceso sobre el tope.
Al promover o limpiar se regenera la skill de OpenCode con el mismo límite de la configuración usada.

Una **candidata** conserva el texto de un hallazgo corregido y su issue en `estado/lecciones/candidatas.db`.
Cuando el mismo detalle normalizado, sin la ruta inicial, aparece para un agente en tres issues distintas,
figura como **propuesta**. Las candidatas y propuestas quedan fuera de los prompts y de las skills.
Los fallos de calidad del agente local también dejan notas en `estado/lecciones-pendientes.md` del proyecto
que pueden servir para redactar una regla.

```bash
python3 equipo.py <proyecto> leccion candidatas claude
python3 equipo.py <proyecto> leccion promover claude "Comprueba la persistencia antes de confirmar un cambio" --issue 256
python3 equipo.py <proyecto> leccion limpiar claude
```

En una instalación de un solo proyecto, usa `python3 coordinador.py leccion …`. La forma
`leccion AGENTE "REGLA"` sigue disponible para promoción manual.

`limpiar` guarda una copia `.md.bak` con el contenido original en `estado/lecciones/`, archiva como
candidatas las viñetas que empiezan por una ruta de archivo y conserva las reglas generales en
`estado/lecciones/<agente>.md`. Si había una copia antigua en `lecciones/`, repone la versión del índice
de Git o retira el archivo antiguo si Git no lo seguía. Las reglas locales son compartidas por los proyectos
del laboratorio y se guardan en la carpeta ignorada `estado/`. Hasta tener un archivo local para un agente,
se leen las lecciones versionadas de `lecciones/<agente>.md`.

### Lecciones automáticas tras un atasco

Tras un desbloqueo de nivel 2 o 3, el coordinador puede guardar una regla para el agente que llevaba la tarea.
Por ejemplo, una CI que identifica un exceso de líneas produce una lección para comprobar los topes antes de
entregar cambios. Las lecciones se deduplican y se guardan en `estado/lecciones/<agente>.md`, igual que las
promovidas manualmente. Si el desatascador demuestra que el hallazgo era falso, el coordinador omite
la lección, incluso si tuvo que esperar a recuperar cuota.
