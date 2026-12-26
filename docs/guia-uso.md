# Guía de uso: cómo trabajar con el equipo

[← Índice de la documentación](README.md)

## Comandos habituales

```bash
python3 equipo.py panel                       # http://127.0.0.1:8765 (se abre en tu navegador de Windows)
python3 equipo.py proyectos                   # lista y estado
python3 equipo.py family-finance vigilar      # arrancar el equipo en un proyecto (o el botón del panel)
python3 equipo.py family-finance parar
python3 equipo.py family-finance estado
python3 equipo.py family-finance tablero ver
python3 equipo.py family-finance reanudar 7 --desde agente
python3 equipo.py importar family-finance --repo omenorgonza/family-finance --descripcion "…"
python3 equipo.py nuevo contestspy --repo contestspy --stack vacio --descripcion "…"
```

## Dos proyectos a la vez

En Linux o WSL puedes tener varios proyectos configurados y hasta dos activos.
Sustituye `uno` y `dos` por los nombres que muestra `python3 equipo.py proyectos`.

```bash
python3 equipo.py vigilante --arrancar uno dos
# En otra terminal, para ambos al acabar sus tareas
python3 equipo.py vigilante --parar uno dos
```

El primer comando también abre el panel si el vigilante aún no está en marcha.
Los demás proyectos quedan parados. Si ya hay otro activo que impide el arranque,
páralo primero y espera a que termine. La parada se conserva al reiniciar el vigilante.
Sin opciones, el vigilante da prioridad a los proyectos activos y completa las plazas
por orden alfabético entre los que no tienen señal de parada.

Con actualización automática, un coordinador actualiza el laboratorio y comprueba
el código. El otro espera el resultado y, si ha pasado la comprobación, se reinicia
con el mismo código sin repetir la descarga.

## El día a día

1. Apunta ideas en **Backlog** (web, móvil o el formulario «Nueva tarea» del [panel](panel.md)). Una issue abierta en el
   repo entra sola en **Planning** (`tablero-issue.yml`); con la etiqueta `estado:backlog` o `estado:todo` cae en
   esa columna, y con `prioridad:p0`…`p3`, con esa prioridad (ver [Tablero](tablero.md#etiquetas-estado-y-prioridad)).
2. Cuando una tarjeta tiene agente, archivos, criterios y prueba, **arrástrala a To Do**: eso la autoriza.
3. Pulsa **Arrancar** en el panel. El equipo toma las tarjetas de To Do y, al terminar, la PR queda en
   **Testing / Review** con la CI en verde.
4. Revisa la PR en GitHub e **intégrala**. La tarjeta pasa sola a **Done**.

## Cola y prioridades

**Qué tarjeta coge primero.** Solo las de **To Do**, por prioridad (P0 → P3; sin prioridad, al final) y, a
igual prioridad, la más antigua. Se salta las que tienen Bloqueo, esperan una dependencia o comparten archivos
con trabajo abierto ([varias tareas en To Do](#dejar-varias-tareas-en-to-do)). Hay **un trabajador
por agente**: Claude y el local trabajan en paralelo, pero cada uno con una sola tarea a la vez. Una P0 no
interrumpe la tarea en curso del mismo agente: espera a que termine.

## Dependencias

Se escriben en la sección «Dependencias» de la issue (`#12`) **o** con la relación nativa
**«Blocked by»** de GitHub (en la propia tarjeta: *Relationships → Mark as blocked by*). El coordinador usa la
unión de las dos: la sección y las relaciones «blocked by» abiertas, que lee por REST
(`GET repos/<repo>/issues/<n>/dependencies/blocked_by`; si esa API falla, solo cuenta la sección). Una
«blocked by» de otro repo hace esperar mientras siga abierta. `tablero.py nueva --dep N` (y el campo
Dependencias de «Nueva tarea» en el panel) escribe la sección y además crea la relación
(`POST …/dependencies/blocked_by` con el id numérico de #N); si la API falla, avisa y la tarea se crea igual.

En cada vuelta, el coordinador pasa a **Done** las tarjetas del proyecto cuya issue ya está cerrada y limpia sus
pausas y opciones de reanudación. Si un movimiento falla, vuelve a intentarlo en la vuelta siguiente.
Las tarjetas en **PRO** conservan su estado.

Una dependencia cuenta como lista cuando está en **Testing / Review** o más allá, aunque no esté integrada. La
tarea dependiente parte de `main`, sin los cambios de la anterior, así que si las dos tocan los mismos archivos,
integra antes la primera. Si la dependencia sigue en Backlog o Planning, la dependiente espera indefinidamente:
muévelas juntas o deja la dependiente fuera de To Do (el panel lo avisa en «Requiere tu atención»). El log lo
muestra como `esperando_dependencias: [N]`.

## Tarea de specs (SDD)

En proyectos con specs (`specs/*/tasks.md`, como family-finance), la issue puede llevar la sección opcional
**«Tarea de specs»** con `specs/<carpeta>/tasks.md#<ID>`, p. ej. `specs/001-hogar/tasks.md#T016`
(`tablero.py nueva --specs …` la escribe). Cuando las pruebas pasan, y antes del commit, el coordinador cambia
`- [ ] T016` por `- [x] T016` partiendo de la versión de tasks.md del commit base, y deja esa misma versión en el
worktree: la casilla va en el mismo commit que el trabajo y **es lo único que cambia en tasks.md**. Lo que el
agente o las pruebas escriban en él no entra en el commit; si «Archivos permitidos» cubre tasks.md y el agente lo
ha editado, esos cambios se descartan **antes de las pruebas** (así las pruebas ven el tasks.md que se publica) y
la PR lo avisa (lo mismo en las correcciones de la revisión). tasks.md no
necesita estar en «Archivos permitidos»: la casilla no cuenta como fuera de alcance, pero cualquier otro cambio
del agente en un tasks.md no permitido, incluido su modo o bit ejecutable, sí. Solo se marca la primera línea con
ese ID exacto (`T016` no marca `T0160` ni `T016.1`; un ID no puede terminar en punto, porque en
`- [ ] T016. Crear…` ese punto es de la frase) y solo cambia ese byte: el resto del archivo se conserva tal cual,
sea cual sea su codificación.

Con **`--prueba ci`** las pruebas son la CI, que juzga el commit ya subido: por eso el commit de la tarea no lleva
la casilla. Cuando la CI está en verde y la revisión entre agentes aprobada, el coordinador sube un commit propio
que solo marca la casilla y espera su CI; si esa CI no sale en verde, retira el commit de la rama y la casilla
queda sin marcar hasta el siguiente intento. Mientras tanto, la PR indica que la casilla se marcará entonces.

Si el archivo no existe, la línea no está o la referencia no tiene ese formato, la tarea **no se bloquea**: la PR
lo avisa en su sección «Tarea de specs» y puedes marcarla a mano. Sin la sección, todo funciona como siempre.

## Dejar varias tareas en To Do

Puedes autorizar **varias tarjetas a la vez**: no hace falta integrar cada PR antes de pasar la siguiente a To Do.
El equipo las coge en el orden de la cola (prioridad y antigüedad) y decide, para cada una, si puede arrancar ya:

- **🟢 independiente**: no comparte archivos con nada abierto. Arranca en cuanto le toque al agente, aunque las
  PR anteriores sigan sin integrar. Con dos tarjetas del mismo agente, se hacen una detrás de otra.
- **🟡 en cola tras #N**: comparte archivos permitidos con trabajo abierto: la PR abierta de #N, #N en curso
  (Doing) o #N, que va antes en To Do. Se queda **sola en To Do**, sin Bloqueo, hasta que eso se libere; cuando
  integras la PR de #N, arranca en el ciclo siguiente **desde el `main` actualizado** (con los cambios de #N), así
  que no choca. No tienes que hacer nada.
- **🟢 orden libre**: la tarjeta tiene la etiqueta `orden:libre` y arranca aunque comparta archivos. Úsala cuando
  sepas que los cambios no se pisan (por ejemplo, funciones distintas del mismo archivo); si al final chocan, la PR
  queda con Bloqueo por conflictos al integrar la otra (ver abajo). Mientras tanto ocupa sus archivos: las tarjetas
  que van detrás y los comparten esperan con 🟡 en cola tras ella.
- **🟡 en cola: sin comprobar solapes**: GitHub no ha devuelto las PR abiertas de su repo. Ninguna tarjeta de ese
  repo sin `orden:libre` arranca a ciegas; se vuelve a comprobar en la próxima vuelta. Las de los demás repos se
  comprueban con normalidad. Aun así, el campo Siguiente de las tarjetas de To Do se actualiza (con este aviso, su
  distintivo o «reanudar» si tienen Bloqueo); el de las demás no se toca.
- **🟡 espera dependencia #N**: su dependencia aún no está en Review ni integrada. El coordinador no la mira
  todavía, así que tampoco hace esperar a las que van detrás.

Solo cuentan los solapes con trabajo del **mismo repo**: un archivo con el mismo nombre en otro repo no hace esperar.

README, `docs/` y los ensayos **no cuentan** como solape: casi todas las tareas los tocan y se reconcilian sin
problema. Se comparan los archivos permitidos de la tarjeta con los archivos cambiados de verdad en cada PR
abierta del repo y con los permitidos de las tareas en Doing.

**Dónde se ve.** En el panel, cada tarjeta de To Do lleva su distintivo (🟢 / 🟡; el motivo, al pasar el ratón) y el
banner «¿Qué hago ahora?» lista las que están en cola. En el tablero, el campo **Siguiente** dice lo mismo con el
motivo (`🟡 en cola tras #24: comparte coordinador.py con su PR #33 (arranca al integrarla)`). En el log del
coordinador aparece la espera (`en_cola_tras_solape: [N]`) y la salida de la cola.

**Al integrar una PR del equipo**, en ese mismo ciclo el coordinador pone al día las demás PR abiertas del equipo:

- sin conflictos con el nuevo `main`, hace **Update branch** él solo (la CI vuelve a pasar y la tarjeta sigue en
  Testing / Review: espera a verla en verde antes de integrarla);
- con conflictos, la tarjeta vuelve a To Do con **Bloqueo** («PR con conflictos con main tras integrar #N … »,
  con los archivos) y la sugerencia: «Reintentar con el agente» en el panel o `reanudar N --desde agente`. El
  agente parte del `main` actualizado y recibe los archivos en conflicto.

Si el coordinador no puede traer `origin` o se corta a mitad de esta puesta al día, no da la integración por
procesada: la repite en la vuelta siguiente (las PR que ya están al día se saltan).

Si GitHub rechaza el Update branch por otro motivo (red, permisos, rama protegida), se anota en el log
(`prs_sin_actualizar`) y se reintenta en las vueltas siguientes, aunque no se integre nada más; tras 5 intentos
fallidos se deja: púlsalo tú en la PR. GitHub aplica el Update branch en diferido, así que aceptar la solicitud no
basta: en la vuelta siguiente el coordinador comprueba que el `main` ya está dentro de la rama y, si no, lo vuelve a
pedir (con el mismo límite de 5). Una tarjeta que esperó en cola arranca siempre desde el `main` actual, aunque
tuviera un commit base de un intento anterior o ya existiera su rama o su worktree. Si la rama tiene commits propios,
no se descartan: se les incorpora el `main` actual con un merge (si chocan, la tarjeta queda en Bloqueo para que lo
resuelvas). Si el worktree tiene cambios sin confirmar (un agente interrumpido), tampoco se borran: Bloqueo hasta que
los confirmes o descartes. Si el listado de PR abiertas omite una PR, el coordinador pregunta por ella antes de
olvidar su puesta al día. Solo se vigilan las PR integradas que abrió el equipo; si integras
otra cosa en `main`, GitHub mostrará **Update branch** en las PR abiertas como siempre.

**Apagarlo.** Con `"solapes": {"respetar": false}` en el `config.json` del proyecto, el equipo vuelve al
comportamiento anterior: coge las tarjetas de To Do sin mirar los solapes, no actualiza las PR y el campo
Siguiente dice `⏳ en cola: la cogerá …`. Solo se aplica con la cola en el tablero (`fuente_cola: tablero`).

## Tareas grandes y subtareas

Una tarea con muchos archivos acaba en una PR enorme: revisiones de muchas rondas, conflictos con `main`, cuota
agotada a mitad y nada que pueda hacer el junior. Por eso, antes de trabajarla, el equipo la **divide en subtareas
pequeñas** (paso `planificar`).

**Cuándo.** Una tarjeta de To Do con **más de 5 archivos de código** en «Archivos permitidos» (README, `docs/` y
ensayos no cuentan) no arranca: pasa a Doing y el planificador la divide. Las hijas se encolan solas en To Do
(salvo si `planificacion.autorizar_hijas` es `false` o si su agente está inactivo, que quedan en Planning con el motivo)
y la madre vuelve a Planning con «🧩 dividida x/N».
Para hacer una grande entera, ponle la etiqueta **`sin-dividir`**.

**Qué hace el planificador.** Por defecto es el senior (`revision.senior`). Lee el código en modo **solo
lectura**, en un worktree aparte que se borra al terminar, y devuelve un JSON con 2 a 6 subtareas: título, objetivo,
archivos (siempre dentro de los permitidos de la tarea), criterios y un agente sugerido (el junior para las piezas
sencillas). Ninguna subtarea puede quedarse más de la mitad de los archivos de código de la madre (ni más de
`max_archivos`): un plan que deja casi todo el código en una hija no divide nada y no vale. El texto del plan entra
en las hijas como datos: sus encabezados se neutralizan, así que no puede añadir campos como «Comando de prueba».
Si escribe archivos (o lo intenta) o el JSON no vale, la ronda no cuenta y se le pide otra vez. A la
segunda, la tarjeta queda en **Bloqueo** sin subtareas: `reanudar` pide otro plan; con `sin-dividir` se hace entera.

**Qué ves en el tablero.**

- Las subtareas se encolan en **To Do** (con la prioridad de la madre, su etiqueta de agente y la sección
  «Tarea madre»). Van **encadenadas**: cada una depende de la anterior (sección «Dependencias»), así que «¿Qué hago
  ahora?» te propone las acciones siguientes. La primera subtarea arranca sola; las demás esperan a que se integre
  la anterior. Revísalas antes: puedes cambiar el agente o el texto.
- La madre vuelve a **Planning** con la sección «Subtareas» y un comentario con la lista. Su campo Siguiente dice
  `🧩 dividida en N subtareas · x/N hechas`, y el panel muestra `🧩 x/N subtareas` (cada hija, `↳ de #N`).
- La madre no cuenta como en curso ni frena la actualización automática: los archivos los ocupan sus subtareas.
- Una madre que estaba en Doing pasa a Planning al arrancar la primera hija.
- **Al cerrarse la issue de la última subtarea**, el coordinador mueve la madre a **Done** y la cierra con un
  comentario. Una hija movida a Done con la issue aún abierta no cuenta como hecha.

**Configuración** (`config.json` del proyecto):

```json
"planificacion": {"activa": true, "max_archivos": 5, "max_subtareas": 6, "planificador": ""}
```

`max_archivos` es el umbral de archivos de código; `max_subtareas`, el máximo del plan (2 a 12); `planificador`, un
agente concreto (vacío: el senior). Con `"activa": false` el equipo se comporta como antes: ninguna tarea se divide.
Solo funciona con la cola en el tablero (`fuente_cola: tablero`), porque las subtareas van a Planning.

## Integrar varias PR seguidas

Hazlo de una en una y en el orden de la cadena. Después de cada integración, el coordinador actualiza las demás
PR del equipo (ver [Dejar varias tareas en To Do](#dejar-varias-tareas-en-to-do)); espera a que su CI vuelva a
salir en verde antes de integrar la siguiente. Si GitHub muestra **Update branch** en alguna (una PR que no es del
equipo o con `solapes.respetar` en false), púlsalo. Si dice que hay **conflictos**, no lo resuelvas a mano:
pídeselo al TL o usa «Reintentar con el agente». Con conflictos, GitHub no lanza la CI y la tarea se queda
esperando (el coordinador lo detecta: ver
[CI y pruebas](ci-y-pruebas.md#la-ci-del-proyecto-como-juez---prueba-ci)).

## Parar el equipo

«Parar» es suave: termina la tarea en curso y luego se detiene. Si esa tarea está esperando algo que no llega
(por ejemplo, una CI que no se lanzó), córtalo a mano:

```bash
python3 equipo.py proyectos          # equipo-ia … ● en marcha (PID 12345)
kill 12345
python3 equipo.py equipo-ia reanudar N --desde ci   # o el paso que toque; la tarjeta vuelve a To Do
```

## Tarjetas bloqueadas

El campo **Bloqueo** dice la causa y cómo seguir. En el panel: **Reanudar** continúa desde el paso pendiente
sin volver a llamar al agente; **Reintentar con el agente** le pasa el fallo (por ejemplo, el log de la CI) para
que lo corrija. Para reintentar también basta con **vaciar Bloqueo** en el tablero (o
`python coordinador.py reanudar N`). Qué significa cada causa y qué conviene hacer: [Cuando algo falla](#cuando-algo-falla).
Desde el móvil, responde al aviso de la issue con `/opcion N`: [Responder desde el móvil](#responder-desde-el-móvil).

## Cuando algo falla

No hace falta preguntar por el chat: el equipo **avisa solo**. Cuando una tarea se pausa, el coordinador comenta en
la issue (mencionando al dueño, el primero de `autores_autorizados` o `diagnosticos.dueno`) con:

- **qué ha pasado** en lenguaje sencillo y **si se ha perdido algo**;
- una **tabla de opciones** A, B, C… con qué hace cada una, cuánto cuesta y su riesgo, con la recomendada marcada
  con ⭐, y qué pasa **si no haces nada**;
- plegados al final, los **detalles técnicos** (causa exacta, log y árbol de soluciones con a dónde ir si una opción
  no funciona). Ejemplo completo y cómo leerlo: [Cómo leer el aviso](#cómo-leer-el-aviso).

El mismo comentario **no se repite** mientras la causa no cambie (una tarea que vuelve a pausarse por lo mismo solo
actualiza el campo Bloqueo). El panel muestra el diagnóstico y las opciones junto a cada tarjeta bloqueada y, en
Windows (también desde WSL), sale un globo de notificación si existe `powershell.exe` (si no, no se intenta).

**Lo que el equipo arregla solo** (casos seguros; al empezar cada ciclo, con un comentario «Arreglado solo 🔧»):

| Caso | Qué hace el equipo |
|---|---|
| **Conflictos con `main`** que un merge resuelve limpio | Hace el merge de `main` en la rama, lo sube y sigue (CI y revisión) **sin llamar al agente**. Un conflicto real no se toca: se ofrecen las opciones. |
| **`index.lock` olvidado** | Solo el del **worktree de la tarea**: si es más viejo que `index_lock_viejo_s` **y** comprueba que ningún proceso git trabaja en ese worktree (tampoco uno abierto en tu terminal, como un `git add -p`), lo retira y reanuda. Uno reciente, uno con un git en marcha o uno que no se puede comprobar (sin `/proc`, o un `git.exe` de Windows abierto si el worktree está en `/mnt/c/…`) se deja para el ciclo siguiente; uno de otro repositorio no se toca nunca. En esos casos decides tú. |
| **«fatal error in commit_refs»** al subir la rama | Comprueba en GitHub: si la rama ya tiene el commit, la tarea sigue. Si no, Bloqueo con opciones. |
| **Cuota agotada** | Programa la reanudación a la hora que da el CLI (o tras `espera_cuota_min`) y la tarea sigue sola entonces. Con `arreglar_solos: false` no se programa: el comentario lo dice y recomienda reanudarla tú cuando se renueve la cuota. Si se agota haciendo de autor, no hay Bloqueo: ver [Cuando se acaba la cuota](#cuando-se-acaba-la-cuota). |

Lo que se cita del log en los comentarios (p. ej. la aserción de la CI) pasa antes por el filtro de secretos y de
menciones. El globo de Windows recibe el texto como datos (variables de entorno), nunca dentro del código de PowerShell.

**Lo que decides tú** (el comentario trae las opciones; la ⭐ es la recomendada):

| Caso | Recomendado | Si no funciona |
|---|---|---|
| CI en rojo (p. ej. una línea en una prueba) | «Reintentar con el agente»: recibe el log | Corregir tú la línea y `reanudar N --desde ci`; si es intermitente, relanzar la CI |
| Conflicto real con `main` | «Reintentar con el agente» desde la base actualizada | Resolverlo tú en el worktree; o rehacer la tarea |
| Rondas de revisión agotadas | 1.ª vez: otra vuelta con el agente; 2.ª: `reanudar N --aceptar-revision` | Replantear la tarea (dividirla, concretar criterios, `revision:laxa`) |

**Avisos del equipo** (no son de una tarea; arriba del todo en «Requiere tu atención»):

- **Equipo parado con tareas en To Do**: el coordinador no está en marcha (botón «Arrancar equipo») o su agente está
  desactivado (cambia el agente de la tarjeta o reactívalo).
- **Coordinador con código sin cargar**: `origin/main` del laboratorio tiene commits más nuevos que el código con el
  que arrancó el coordinador (típico tras integrar una PR del propio equipo). Haz `git pull` y reinicia
  («Parar» y «Arrancar»); el aviso desaparece al reiniciar. `vigilar` trae `origin/main` cada `comprobar_codigo_min`.
  Con el botón «Actualizar ahora» o los modos `pausar` y `automatica` no tienes que hacerlo a mano: ver
  [Actualizar el equipo](#actualizar-el-equipo).
- **Bloqueo mutuo**: tarjetas en cola 🟡 que esperan a una PR cuya tarea está en pausa; nadie avanza. La **primera
  acción es la tarea raíz** (la que está en pausa): desbloquéala y las demás arrancan solas al integrarse su PR. El
  comentario en cada tarjeta en espera ofrece también `orden:libre` o descartar la raíz.

Ajustes en el `config.json` del proyecto (todos opcionales):

```jsonc
"diagnosticos": {
  "arreglar_solos": true,        // false: solo avisa, no arregla nada
  "notificar_windows": true,     // globo de Windows (solo si existe powershell.exe)
  "index_lock_viejo_s": 120,     // edad mínima para retirar un index.lock (y sin ningún git en su worktree)
  "espera_cuota_min": 60,        // reanudación sin cuota si el CLI no dice la hora
  "comprobar_codigo_min": 10,    // cada cuánto se mira origin/main (0 apaga el aviso de código sin cargar)
  "dueno": "",                   // a quién mencionar (vacío: el primero de autores_autorizados)
  "traductor": "",               // quién redacta «Qué ha pasado»: vacío = la plantilla; o un agente LOCAL de «agentes»
  "traductor_timeout_s": 30      // segundos máximos del traductor; si se pasa o su texto no vale, la plantilla
}
```

**El traductor** (`traductor`, `traductor_timeout_s`): redacta el «Qué ha pasado» del aviso a partir de la causa y un
extracto del log. Solo admite un agente activo de `agentes` con proveedor `ollama` (p. ej. gpt-oss o Gemma). El
equipo **no comprueba dónde corre ese Ollama**: el extracto filtrado va a la dirección que tenga configurada. Si
apunta a tu PC, los logs no salen de él; si apunta a un servidor de la red o de internet, el extracto se envía allí,
así que usa solo un Ollama en el que confíes. El traductor se lanza desde una carpeta temporal vacía para que no
arranque dentro de un proyecto, pero eso **no lo aísla**: el proceso conserva los permisos de tu usuario y podría
leer otros archivos si el programa lo intentara. Un agente
de la nube (`claude`, `codex`), uno desactivado, uno que no existe o uno sin `bin`/`modelo` se ignora con un aviso en
el log y se usa la plantilla. Si tarda más de `traductor_timeout_s` segundos o su respuesta no vale (más de dos
frases, Markdown, enlaces, menciones o palabras técnicas como «CI», «git» o «rama»), también se usa la plantilla. La
petición y la respuesta pasan por el filtro de secretos. Por ejemplo, con un agente `gemma` de proveedor `ollama`
definido en `agentes`:

```jsonc
"diagnosticos": { "traductor": "gemma", "traductor_timeout_s": 30 }
```

Los avisos vigentes están en `proyectos/<p>/estado/avisos.json` y las huellas de los comentarios ya publicados en
`estado/diagnosticos.json` (bórralo para que el equipo vuelva a avisar de todo).

### Cómo leer el aviso

El comentario «Tarea en pausa» empieza por lo que necesitas para decidir, en lenguaje sencillo, y deja lo técnico
plegado al final. Ejemplo completo (una CI en rojo que vuelve a fallar igual tras reintentar con el agente), tal
como queda escrito en la issue:

```markdown
### Qué ha pasado · 2.º intento · mismo fallo

Una comprobación del proyecto falló después de enviar los cambios.

### ¿Se ha perdido algo?

Los cambios enviados siguen guardados.

| Opción | Qué hace | Cuesta | Riesgo |
| --- | --- | --- | --- |
| A. Reintentar con el agente | Pide al asistente que intente resolver el fallo. | Una nueva intervención del asistente. | El fallo puede repetirse o la corrección puede necesitar revisión. |
| B. Corregir tú la línea | Tú corriges el fallo y pides que se vuelva a comprobar. | Tiempo para revisar y corregir el cambio. | La corrección puede causar otro fallo. |
| C. Relanzar la CI | Vuelve a ejecutar las comprobaciones. | Una espera mientras se ejecutan. | Si el fallo es del cambio, volverá a aparecer. |
| D. Cambiar de agente ⭐ (recomendada) | Encarga la tarea a otro asistente, porque este ha fallado igual más de una vez. | Elegir otro asistente y gastar parte de su uso disponible. | El nuevo asistente puede tardar en retomar el trabajo. |

### Si no haces nada

La tarea seguirá en pausa hasta que alguien la reanude.

📱 **Desde el móvil**: responde con un comentario que empiece por la orden (`/opcion 1` = A, `/opcion 2` = B, `/opcion 3` = C, `/opcion 4` = D); `/agente <nombre>` cambia de agente y reanuda. Solo cuenta lo que escribe el dueño del proyecto.

<details>
<summary>Tarea en pausa — detalles técnicos</summary>

**Diagnóstico: CI en rojo** · @dueno

- Causa: CI en rojo en la PR
- Recuperación: reanudar 42 --desde agente
- Evidencia local: `proyectos/demo/logs/issue-42-ci.log`
- Cambios conservados en: `../equipo-ia-lab-worktrees/demo/issue-42`

La CI del proyecto ha fallado en la PR. El primer error del log es: `AssertionError: 3 != 4`. Suele ser un fallo pequeño (una línea en una prueba) que el agente corrige con el log.

**Qué hacer** (árbol de soluciones):
- **A. Reintentar con el agente**: «Reintentar con el agente» en el panel o `reanudar 42 --desde agente`: recibe el extracto del log de la CI.
  - ↳ ya falló 2 veces seguidas en lo mismo: mejor otra opción
- **B. Corregir tú la línea**: arregla la línea en la rama de la PR (o en el worktree), súbela y `reanudar 42 --desde ci`.
- **C. Relanzar la CI**: si el fallo es intermitente, «Re-run failed jobs» en GitHub y `reanudar 42 --desde ci`.
- ⭐ **D. Cambiar de agente** (recomendada): cambia el agente de la tarjeta (panel, `agente 42 <otro>` o `/agente <otro>` en la issue) y `reanudar 42 --desde agente`.
  - ↳ si el otro agente también falla, revisa tú el fallo

</details>
```

Cómo se lee, de arriba abajo:

- **Qué ha pasado**: una o dos frases sin jerga. Las escribe el traductor (`diagnosticos.traductor`, ver los ajustes
  de arriba) o, si no hay traductor o su texto no vale, una plantilla fija para cada tipo de fallo.
- **¿Se ha perdido algo?**: si el trabajo hecho sigue guardado (casi siempre sí: en la rama, la PR o el worktree).
- **Tabla de opciones**: cada fila es una salida, con **Qué hace**, lo que **Cuesta** (tu tiempo, otra vuelta del
  agente, una espera…) y su **Riesgo**. La ⭐ es la recomendada.
- **Si no haces nada**: qué pasará solo (seguir en pausa, reanudarse a una hora, volver a comprobarse…).
- **Detalles técnicos** (el desplegable `<details>`): la causa exacta, el paso desde el que se reanuda, el log, la
  carpeta con los cambios, el árbol de soluciones con «si no funciona» y, si lo hay, el historial de intentos. Solo
  hace falta abrirlo para investigar a fondo. Lo que viene del fallo pasa por el filtro de secretos y no puede
  cerrar el desplegable antes de tiempo.

**«N.º intento · mismo fallo» o «fallo distinto».** El equipo apunta la firma de cada fallo de la tarea en
`estado/intentos.json`. En el primer fallo el título es solo «Qué ha pasado»; desde el segundo, lleva detrás:

- **2.º intento · mismo fallo**: tras reanudar, la tarea ha vuelto a fallar exactamente igual. Reintentar con el
  mismo agente deja de ser la recomendada: la ⭐ pasa a **Cambiar de agente** (se añade a la tabla si no estaba) y
  la opción de reintentar indica «ya falló 2 veces seguidas en lo mismo». Cambia de agente o corrígelo tú.
- **2.º intento · fallo distinto**: esta vez se ha registrado un fallo diferente al anterior. **No significa que el
  anterior se haya resuelto**: puede que el nuevo fallo haya ocurrido antes de llegar a ese punto (por ejemplo, si
  falla la instalación de dependencias, la prueba que falló antes ni siquiera se ha vuelto a ejecutar). La
  recomendada es la habitual para el tipo de fallo nuevo (normalmente, reintentar con el agente); cuando se arregle,
  el fallo anterior puede volver a aparecer.

El número sube con cada fallo después de volver a trabajar en la tarea (3.º, 4.º…). Si la tarea vuelve a pausarse
por lo mismo sin haber trabajado entre medias (por ejemplo, al reprocesar un bloqueo que sigue en pausa), no cuenta
como otro intento ni se repite el aviso.

**Cómo elegir una opción:**

- **Desde el panel**: en «Requiere tu atención», la tarjeta bloqueada muestra el diagnóstico y las opciones (la ⭐
  primero). Los botones **Reintentar con el agente** y **Reanudar** aplican esas opciones. Para cambiar de agente,
  elige otro en el desplegable Agente de la tarjeta y pulsa «Reintentar con el agente». Las opciones que haces tú
  (corregir una línea, relanzar la CI en GitHub) se hacen fuera del panel y después se pulsa «Reanudar».
- **Desde la issue (también en el móvil)**: responde al aviso con `/opcion N`, donde N es la posición en la tabla
  (`/opcion 1` = A, `/opcion 2` = B…; `/opcion A` también vale). En el ejemplo, `/opcion 4` elige cambiar de agente
  y el equipo te contesta pidiendo el nombre: responde `/agente codex`. Reglas y detalles en
  [Responder desde el móvil](#responder-desde-el-móvil).

## Cuando se acaba la cuota

Claude (Pro) y Codex (ChatGPT Plus) tienen cuota; cuando el CLI de un agente dice que se ha agotado, **no es un
fallo de la tarea** y el equipo no activa nunca uso de pago.

**Qué avisa el equipo:**

- En la issue de la tarea donde se agotó, un comentario **«⏸ Sin cuota: Claude (Pro) · autor · se renueva a las
  15:31»**: qué servicio, en qué papel (autor o revisor) y cuándo vuelve. Si el CLI no dio la hora: «… · hora de
  renovación desconocida, reintento a las 14:02». El aviso se publica una sola vez por pausa, aunque haya varias
  tareas del mismo motor.
- Las demás tareas de ese motor que esperan llevan su propio comentario **«⏳ En espera: `claude` no tiene cuota
  ahora»** con la hora del próximo intento.
- Cuando el motor vuelve a trabajar, **«▶️ `claude` vuelve a estar disponible»**.
- En el panel, junto al motor afectado: en la tarjeta del proyecto, en sus tareas de To Do y en su nodo de la vista
  Motores sale **«⏸ Claude (Pro) sin cuota hasta 15:31»** (o «… sin cuota · hora desconocida, reintento a las
  14:02»), con el papel y desde qué hora. Si llega la hora y aún no se ha comprobado la cuota, sigue ahí como
  «reintento pendiente»; desaparece solo cuando el motor vuelve a estar disponible (ver
  [Panel](panel.md#motores-sin-cuota)).

**Solo se pausa ese motor.** El coordinador deja de darle tareas a ese agente y sigue con las de los demás
(p. ej. `local`). El motor y su hora quedan en `proyectos/<nombre>/estado/cuotas.json`: la pausa es de cada
proyecto, así que otro proyecto que use el mismo servicio lo descubre en su propia tarea y se pausa igual.

**Sus tareas esperan en To Do, sin Bloqueo.** La tarea donde se agotó vuelve a To Do (los intentos del agente y el
worktree se conservan: no cuenta como fallo suyo) y las demás del mismo motor no arrancan; no tienes que hacer
nada. Cuando llega la hora, el reparto las vuelve a coger solas.

**Cómo se reintenta:**

- Si el CLI dijo la hora (Claude la da en el aviso; «try again in 2 hours», «try again in 1 day 3 hours» o la de
  Codex, «try again at Dec 26th, 2026 10:58 PM», en hora local), se reintenta a **esa hora del servicio** (con un
  minuto de margen).
- Si no la dijo, se prueba con **esperas crecientes: 30 min, 1 h, 2 h y 4 h**, y a partir de ahí cada 4 h. Cada
  reintento que vuelve a encontrar la cuota agotada alarga la espera, sin repetir el aviso.
- El primer trabajo que el motor hace sin quejarse de la cuota lo da por disponible: sale de `cuotas.json`, se avisa
  y vuelve a recibir tareas.

**La revisión pasa a la reserva.** Si el que se queda sin cuota es un **revisor** (p. ej. Codex), revisa en esa
ronda su reserva de `revision.reservas` (p. ej. `{"codex": "claude"}`) y la PR lleva una nota que lo dice; la
tarea no se para. Reglas completas en [Agentes y lecciones](agentes-y-lecciones.md).

**La tarea del autor pasa a su reserva (#544).** Con `autores.reservas` (p. ej.
`"autores": {"reservas": {"codex": ["local-plus", "claude"]}}`), si el **autor** se queda sin cuota para más de
`autores.espera_max_min` minutos (60 por defecto) o sin hora conocida, la tarea pasa al primer agente de la lista que
esté activo, con cuota y con sesión: cambia la etiqueta y el campo Agente, vuelve a To Do y lleva **un solo aviso**
(«🔀 Sin cuota: … la tarea pasa a `local-plus`» o, en el tablero, el «Agente cambiado»). Las demás tareas de ese
autor que esperan en To Do pasan igual. Si la cuota vuelve antes, si nadie de la lista está libre, sin
`autores.reservas` o con la etiqueta **`agente-fijo`** en la tarjeta, la tarea espera como siempre.

**Forzar el reintento (`reanudar`):**

- Las tareas que esperan por cuota no tienen Bloqueo, tampoco cuando se agota al aplicar las correcciones de una
  revisión (ahí el agente sigue siendo el autor): están en To Do y no hay nada que reanudar.
- **Reanudar** en el panel, `/opcion` o `python3 equipo.py <proyecto> reanudar N` son para tareas en pausa con
  Bloqueo por otra causa, y no levantan la pausa del motor.
- Para forzar que un motor pausado vuelva a intentarlo antes de su hora (p. ej. has renovado el plan), borra su entrada de `proyectos/<nombre>/estado/cuotas.json` (o el archivo entero
  si solo está ese motor). En el ciclo siguiente vuelve a recibir tareas; si sigue sin cuota, se pausa otra vez y
  avisa con la hora nueva.

## Responder desde el móvil

Para elegir una solución no hace falta abrir el panel ni la terminal: **responde al aviso «Tarea en pausa» en la
issue de GitHub** (también desde la app del móvil) con un comentario que empiece por la orden. El final del aviso
recuerda cuál es cada número.

| Orden | Qué hace |
|---|---|
| `/opcion 1` (o `/opcion A`) | Aplica la opción A del árbol; `/opcion 2` = B, `/opcion 3` = C… |
| `/agente codex` | Pasa la tarea a ese agente (etiqueta, campo «### Agente» y campo Agente del tablero) y la reanuda |

En el ciclo siguiente (`vigilar` hace en cada vuelta una sola consulta de los comentarios nuevos del repo y solo lee
las issues en pausa que tienen alguno; el punto por el que va se guarda en `estado/movil.json`) el coordinador aplica
la orden y **contesta en la issue** con lo que ha hecho («📱 Respuesta a tu orden»). Lo que significa cada opción:

- las que reanudan («Reintentar con el agente», «Reanudar», «Relanzar la CI»…) hacen lo mismo que
  `reanudar N --desde …` y la tarea vuelve a la cola en esa misma vuelta;
- «Aceptar el código tal cual» equivale a `reanudar N --aceptar-revision`;
- «Esperar» no toca nada (por ejemplo, la cuota que se reanuda sola);
- «Cambiar de agente» te pide el nombre: responde `/agente <nombre>`;
- las que haces tú a mano (por ejemplo, «Rehacer la tarea») se contestan con los pasos; cuando estén hechas, responde
  con otra opción.

Reglas:

- **Solo cuenta lo que escribe el dueño** (`diagnosticos.dueno` o, si está vacío, el primero de
  `autores_autorizados`). El comentario de cualquier otro usuario con `/opcion 1` se ignora (queda en el log).
- Solo cuentan las respuestas **escritas después de que la tarea se pausara**, y solo mientras sigue en pausa. Al
  pausar, el coordinador apunta en `movil.json` el id del aviso (o del último comentario, si no repite el aviso); no
  busca el aviso por su texto, así que un comentario que lo imite no tapa tu orden, y si se borra el aviso una orden
  antigua no se cuela. Una orden escrita antes de la pausa no vale: repítela. Puedes responder citando el aviso: las
  líneas citadas (`> …`) se saltan.
- **Cada comentario se aplica una sola vez**, aunque la tarea vuelva a pausarse por lo mismo: los ya atendidos se
  anotan en `proyectos/<p>/estado/movil.json` antes de actuar. Para repetir una opción, escribe un comentario nuevo.
  Si escribiste varias órdenes seguidas, vale la primera que reanuda la tarea; las demás de esa pausa se ignoran.
- Una orden **no válida** (`/opcion 9`, `/opcion` sin número) recibe la lista de opciones con su número.
- `/agente X` con un agente **desactivado** (`"activo": false`) o que no existe se **rechaza con el motivo** y la
  lista de agentes activos. En modo tablero, el agente solo se cambia con la tarjeta en To Do (donde queda al pausarse).
- Tras aplicar una opción, si la tarea vuelve a pausarse, el equipo avisa otra vez aunque la causa sea la misma.

## Done y PRO

Done = integrado en `main` con la CI en verde. PRO = funcionando en producción: lo pone solo
`despliegue.yml`/`mantenimiento.yml` cuando un despliegue **correcto** incluye el cambio. No se arrastra a mano
(el sistema lo devuelve a Done). En `equipo-ia` no hay despliegue: **Done es el final**. En los proyectos sin
servidor todavía, el despliegue es simulado. Más detalle en [Mantenimiento](mantenimiento.md#despliegue-y-pro).

## Nombre del equipo

El equipo se llama **IA-Team** (un guiño al Equipo A). El nombre sale de un solo sitio, la clave `nombre_equipo`,
y se usa en el título del panel, en las notificaciones de Windows («IA-Team · #12 en pausa: …») y en el título del
tablero (`IA-Team · <repo>`).

```json
{
  "nombre_equipo": "IA-Team",
  "frase_done": "¡Me encanta que los planes salgan bien!"
}
```

- **`nombre_equipo`**: valor por defecto «IA-Team»; si falta, está vacío o no es un texto, se usa ese. Para
  cambiarlo, edita `equipo.json` (vale para el panel y para todos los proyectos) o el `config.json` de un proyecto
  (solo afecta a su coordinador y su tablero; el panel lee siempre el de `equipo.json`). Reinicia el panel y el
  coordinador (`parar` y `vigilar`) para que lo lean, y después renombra el tablero con
  `python3 equipo.py <proyecto> tablero renombrar` (muestra el cambio) y `… tablero renombrar --si` (lo aplica):
  ver [Nombre del tablero](tablero.md#nombre-del-tablero).
- **`frase_done`**: frase opcional que se añade al final del comentario con el que el coordinador da por hecha una
  [tarea grande](#tareas-grandes-y-subtareas) cuando se cierran todas sus subtareas. Vacía (`""`, el valor de
  `config.example.json`) o ausente, no se añade nada.

## Actualizar el equipo

Cuando se integra una mejora del propio equipo, `origin/main` del laboratorio trae código que los coordinadores y el
panel aún no han cargado. El equipo lo **detecta** solo (`vigilar` trae `origin/main` cada
`diagnosticos.comprobar_codigo_min`, 10 min por defecto; sin coordinadores en marcha lo trae el panel) y hace lo que
elijas en el recuadro **Actualización** del panel (arriba, antes de «¿Qué hago ahora?»), o en `equipo.json`:

```jsonc
"actualizacion": {
  "modo": "avisar",   // avisar · pausar · automatica
  "humo": []          // comprobaciones extra tras el pull, p. ej. ["python3 -m unittest -q"]
}
```

| Modo | Qué hace con código nuevo |
|---|---|
| `avisar` (por defecto) | Solo el aviso «Coordinador con código sin cargar». Actualizas tú con «Actualizar ahora». |
| `pausar` | El coordinador **no coge tareas nuevas** (las que están en marcha terminan) y el panel muestra el motivo. Al pulsar **«Actualizar ahora»**, actualiza, se reinicia y vuelve a coger tareas. |
| `automatica` | En el primer **hueco sin tareas en curso** actualiza y se reinicia solo. Si hay algo en Doing en cualquier proyecto, espera a que termine y, mientras, no coge tareas nuevas, para que el hueco llegue. |

«Algo en curso» es cualquiera de estas cosas: una tarea que un coordinador vivo está haciendo, una tarea que el
registro de algún proyecto da por empezada y sin terminar (aunque su coordinador esté parado) o una tarjeta en
**Doing** del tablero de **cualquier proyecto** del laboratorio, aunque nadie la esté trabajando y su coordinador
esté parado: el código es el mismo para todos, así que el coordinador que actualiza mira los tableros de todos los
proyectos, no solo el suyo. Las tareas empezadas sí se retoman y terminan durante la espera; si una tarjeta se quedó
en Doing a mano, la actualización espera hasta que la muevas. Si un tablero no se puede leer (sin red) o el
`config.json` de un proyecto está roto, también espera: no se cambia el código sin saber qué hay en marcha.

También desde la terminal: `python3 equipo.py actualizar` (lo mismo que el botón) y
`python3 equipo.py actualizar modo automatica` (cambia el modo).

**Qué pasa al actualizar** (lo hace un solo proceso a la vez):

1. **Cambios locales**: si la copia del laboratorio tiene cambios sin confirmar (por ejemplo en `coordinador.py`),
   **no actualiza** y avisa con la lista de archivos. Confírmalos o apártalos y vuelve a pulsar «Actualizar ahora»
   (en `automatica` lo reintenta solo). En `pausar` la pausa **sigue**: no coge tareas nuevas hasta que se pueda
   actualizar, y el aviso del panel muestra la lista. Los cambios **solo en `lecciones/`** no lo impiden: las lecciones las escribe
   el equipo y se conservan tal cual. La excepción es que ese mismo archivo de lecciones también cambie en
   `origin/main`: entonces avisa para que decidas tú.
2. **Pull**: `git merge --ff-only` de `origin/main`, solo si el laboratorio está en `main`.
3. **Comprobación de humo**: el código nuevo compila, `coordinador.py --help` arranca y el panel se importa (más lo que
   pongas en `humo`). Si falla, **vuelve al commit anterior**, avisa y no reintenta ese commit hasta que
   `origin/main` cambie (o pulses «Actualizar ahora»). El equipo sigue trabajando con el código anterior.
4. **Reinicio**: el coordinador que actualizó se relanza con el mismo log; los de los demás proyectos ven el código
   nuevo y se reinician en su siguiente hueco. El **panel se relanza solo** (sin abrir otra pestaña) y el navegador
   se **reconecta** y recarga la página al ver que el panel es otro.

**Queda registrado**: cada intento (hecho, rechazado por cambios locales o deshecho por la comprobación de humo) va a
`estado/actualizaciones.jsonl` del laboratorio y al log del coordinador; la última aparece en el recuadro del panel.

Sin panel ni coordinadores, a mano:

```bash
cd "/mnt/c/Users/neo_s/Documents/30 Proyectos/equipo-ia-lab"
python3 equipo.py equipo-ia parar    # o kill <PID> si está esperando
git pull --ff-only
python3 equipo.py panel              # reinicia el panel (cierra antes el anterior con Ctrl+C)
```

## ¿Qué hago ahora?

No hace falta deducirlo mirando el tablero: el equipo calcula **el siguiente paso** y lo enseña en dos sitios.

- **En el panel**, el bloque «¿Qué hago ahora?» (arriba del todo) muestra por proyecto la primera acción en
  negrita («Siguiente paso: integrar la PR #33 (#24 …)»), las siguientes («Después: 2. … · 3. …») y las tarjetas
  que conviene esperar con su motivo. Si la acción es reanudar o reintentar, el botón está ahí mismo; si es
  integrar una PR, el enlace la abre. En la lista de tareas de cada proyecto, cada tarjeta lleva debajo su texto.
- **En el tablero de GitHub** (también desde el móvil), el campo de texto **Siguiente** de cada tarjeta dice lo
  mismo. Añádelo como columna en la vista «Planning» (Table → `+` → Siguiente) y, si quieres, muéstralo en las
  tarjetas de la vista «Tablero» (Board → View → Fields → Siguiente).

El orden de las acciones es siempre el mismo:

1. **Integrar** las PR de **Testing / Review** con la CI en verde (o sin CI). En una cadena, la dependencia primero.
2. **Arreglar** las PR con conflictos o con la CI en rojo: `reanudar N --desde agente` («Reintentar con el agente»).
3. **Reanudar** las tarjetas con Bloqueo: `reanudar N`.
4. **Pasar a To Do** las de **Planning** que pueden empezar ya. Una de Planning con un Bloqueo antiguo se
   recomienda como `reanudar N` (retira el Bloqueo y la deja en To Do; moverla sin más no basta, la cola la salta).

Qué significa cada texto del campo Siguiente:

| Texto | Qué hacer |
|---|---|
| `▶ 1 · integrar la PR #33 (#24 …)` | La acción número 1 (la de arriba del banner). Hazla en ese orden. |
| `⏸ espera: comparte coordinador.py con la PR #33 (#24)` | No la pases a To Do hasta integrar esa PR: chocarían. |
| `⏸ espera a #21: comparte panel.py` | Otra tarjeta de Planning recomendada antes toca lo mismo: primero esa. |
| `⏸ espera dependencia #24 (en review, sin integrar)` | La dependencia aún no está en `main`: intégrala antes. |
| `⏳ espera la CI de la PR #33` · `🟢 independiente: la cogerá claude` · `⚙ en curso (local)` | Nada: el equipo sigue solo. |
| `🟡 en cola tras #24: comparte coordinador.py con su PR #33 (arranca al integrarla)` | Nada: arranca sola al integrar esa PR ([varias tareas en To Do](#dejar-varias-tareas-en-to-do)). |
| `✎ completar la issue: falta agente, comando de prueba` | Rellena esos campos de la issue antes de autorizarla. |

Las esperas por **archivos compartidos** comparan los archivos permitidos de la tarjeta con los de las PR abiertas
(los archivos cambiados de verdad) y con los de las tareas en To Do, Doing o Review. README, `docs/` y los
ensayos no cuentan: casi todas las tareas los tocan y se reconcilian sin problema.

**Quién lo escribe.** El coordinador lo recalcula en cada ciclo (al elegir tareas y al terminarlas) y el panel,
cuando el equipo está parado, al refrescar el tablero. Solo se escriben las tarjetas cuyo texto cambia (sin
escrituras repetidas) y el campo se **vacía** cuando la tarjeta ya no necesita nada (Done, PRO, Backlog). Sin
poder leer las PR abiertas no se escribe nada, para no publicar una recomendación falsa. A mano:

```bash
python3 equipo.py equipo-ia tablero siguiente        # muestra la lista y actualiza el campo (lo crea si falta)
python3 equipo.py equipo-ia tablero siguiente --ver  # solo mostrar
```

Los tableros nuevos traen el campo (`tablero.py crear`); en uno antiguo, `tablero siguiente` lo crea y el panel
avisa en «Puesta a punto pendiente» mientras falte.

## Comandos del coordinador (un proyecto, estilo v3)

`coordinador.py` se puede usar directamente sobre el proyecto configurado (en la v4, `equipo.py <proyecto> …`
hace lo mismo para cada proyecto):

| Acción | Comando |
|---|---|
| Arrancar (modo continuo) | `python coordinador.py vigilar` |
| Parar (desde otra terminal) | `python coordinador.py parar`  ·  o Ctrl+C |
| Procesar la cola una vez | `python coordinador.py una-vez` |
| Consultar estado | `python coordinador.py estado` |
| Reanudar una issue | `python coordinador.py reanudar 7` (o volver a poner `ready` en GitHub) |
| Repetir un paso | `python coordinador.py reanudar 7 --desde agente` (`worktree`, `agente`, `verificada`, `commit`, `push`, `pr`, `ci`, `revision-agentes`) |

Las reglas que aplica el coordinador en cada tarea están en [Arquitectura](arquitectura.md#reglas-que-aplica-el-coordinador).
