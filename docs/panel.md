# Panel local

[← Índice de la documentación](README.md)

```bash
python3 equipo.py panel          # http://127.0.0.1:8765 (se abre en tu navegador de Windows)
python3 equipo.py panel --puerto 8790 --sin-navegador   # --no-abrir también vale
```

Cuando el código del equipo se actualiza (p. ej. tras una integración automática, #244), el panel se relanza solo en
segundo plano en el mismo puerto y con `--sin-navegador`: no abre otra ventana y la página abierta se reconecta.

Solo escucha en 127.0.0.1 y las acciones exigen un token que cambia en cada arranque (cabecera `X-Token`).

## Qué muestra

Cada proyecto muestra **Coordinador trabajando** si hay tareas en curso o **esperando** si el proceso
sigue vivo sin tareas. En rojo aparece **parado desde HH:MM** con el motivo. La hora local es aproximada,
según la última escritura de `estado/vigilar.log` o, en su defecto, el último latido o el archivo de bloqueo.
Sin esas referencias se omite la hora. Si el log termina en una excepción o queda un bloqueo con el proceso
muerto, el panel intenta avisar una vez por proyecto en Windows, si está habilitado. Vuelve a avisar tras
observar el proceso vivo y otra caída, o si se reinicia el panel y la caída persiste.

El panel y el coordinador usan el mismo texto que el campo **Siguiente**. Cada tarjeta indica si hay trabajo
en curso, una PR por integrar, un tope diario alcanzado, un solape, una dependencia, CI pendiente o un fallo real.
En cada lectura, **Siguiente** muestra las PR abiertas que comparten archivos con la tarjeta en cola.
Al integrarse una, la siguiente lectura conserva las demás. Las dependencias cerradas dejan de aparecer.
Una dependencia que impide arrancar tiene prioridad sobre el solape. Si una ejecución cancelada ya tiene
sustituta en verde, cuenta la nueva. Solo una CI en rojo vigente propone `--desde agente` en Siguiente.

- **¿Qué hago ahora?**: el siguiente paso de cada proyecto (ver [Guía de uso](guia-uso.md#qué-hago-ahora)).
- **Requiere tu atención**: PR por revisar, tarjetas bloqueadas, avisos de seguridad críticos/altos y CI en rojo
  en la rama principal, de todos los proyectos a la vez. También avisa cuando una tarea de To Do espera a otra
  que no está ni en To Do, ni en curso, ni en review (Backlog, Planning o fuera del tablero): se quedaría
  esperando para siempre.
- **Puesta a punto pendiente** (plegable): vistas del tablero, vista «Tablero» con columnas por otro campo
  que no es Estado (p. ej. Status), secreto TABLERO_TOKEN, PR de instalación, campo Siguiente que falta.
- **Una tarjeta por proyecto**: estado del README, resumen, contadores por columna, repos con su CI, tareas en
  curso, enlaces al tablero y botones Arrancar/Parar/Ver log. Las tareas de To Do que esperan una dependencia
  (sección o «Blocked by») muestran «espera a #N» con enlace a la dependencia. Cada tarea de To Do lleva su
  distintivo de la cola: 🟢 independiente / orden libre o 🟡 en cola tras #N, con el motivo al pasar el ratón
  (ver [Dejar varias tareas en To Do](guia-uso.md#dejar-varias-tareas-en-to-do)).
- **Motores** (botón de la cabecera): el esquema del equipo en directo, con qué modelo trabaja ahora, en qué papel
  y en qué tarea (ver [Vista Motores](#vista-motores)).
- **Motores sin cuota**: «⏸ Claude (Pro) sin cuota hasta HH:MM» en la tarjeta del proyecto, en sus tareas de To Do
  y en el nodo del motor (ver [Motores sin cuota](#motores-sin-cuota)).

## Arrancar / Parar / Ver log

- **Arrancar** lanza el coordinador del proyecto (`equipo.py <proyecto> vigilar`): toma las tarjetas de To Do.
- **Parar** es suave: termina la tarea en curso y luego se detiene (`equipo.py <proyecto> parar`). Si se queda
  esperando algo que no llega, ver [Parar el equipo](guia-uso.md#parar-el-equipo).
- **Ver log** muestra las últimas 60 líneas del log del coordinador (`proyectos/<p>/estado/vigilar.log`).

## Continuar, corregir con el agente o aceptar la revisión

El panel destaca con ⭐ el botón recomendado para cada pausa y muestra el motivo junto a los botones.
Con la CI en rojo, **🔧 Corregir con el agente** (`reanudar N --desde agente`) le pasa el fallo al agente
para que intente corregirlo. Con la cuota agotada o un error de conexión con GitHub, **▶ Continuar**
(`reanudar N`) retoma el paso pendiente cuando se resuelve la causa. Si eliges el otro botón cuando
está disponible, el panel te pide confirmación y te recuerda el motivo.

Cuando se agotan las rondas de revisión, el panel recomienda **Aceptar el código tal cual**.
El botón envía `{"numero": N, "aceptar_revision": true}` a `POST /api/proyecto/<p>/reanudar`,
que ejecuta `coordinador.py reanudar N --aceptar-revision`. En el siguiente ciclo, el coordinador
lleva la tarjeta a Testing / Review con los hallazgos pendientes visibles en la PR y sin más rondas.
Si aún se puede pedir otra corrección al agente, el panel ofrece ese botón como alternativa.

`GET /api/estado` incluye `recomendada` (`reanudar`, `reintentar` o `aceptar`) y
`motivo_recomendacion` en la tarjeta en pausa y en su aviso de atención.

## Escalado al senior

Cada proyecto tiene la casilla «Escalar al senior» y el selector «tras N fallo(s) del junior», con los valores de
su `config.json`. «Guardar escalado» cambia solo `escalar_fallos` y `fallos_para_escalar` y el equipo en marcha los
aplica en el ciclo siguiente. Detalles en
[Activar y ajustar el escalado](agentes-y-lecciones.md#activar-y-ajustar-el-escalado).

Si el proyecto tiene `cadena_escalado`, la casilla dice «Escalar por la cadena (local → local-plus → claude)»; la
cadena se cambia en el `config.json` ([Cadena de escalado](agentes-y-lecciones.md#cadena-de-escalado)). El selector
de agente de «Nueva tarea» ofrece los agentes activos del proyecto (`claude`, `local`, `codex`, `local-plus`…), los
mismos que admite `tablero.py nueva --agente`.

## Gestión automática

Cada cambio se guarda al momento en `autonomo` del `config.json` del proyecto. Activa «Gestión automática»
para que el equipo en marcha pase tarjetas de Planning a To Do según haya hueco (de 1 a 5 tareas a la vez).
«Integraciones al día» limita las PR que integra automáticamente (de 0 a 50, por defecto 3). Con 0 solo
se desactivan las integraciones. «Hoy: 2 de 5» indica que el equipo ha integrado 2 PR del cupo de 5.
«Parar ya» apaga la gestión automática y conserva ambos límites. Las PR que se quedan en Review (tocan `.github/workflows/` o superan el tope) salen
en «Requiere tu atención». Reglas y límites en [Gestión automática](autonomo.md).

## Agente de cada tarjeta

La lista de tareas de cada proyecto (todas sus columnas: Review, Doing, To Do, Planning, Backlog, Done y PRO)
muestra el agente asignado según su etiqueta `agent:*`. En **Backlog, Planning y To Do** es un desplegable con los agentes activos: al elegir otro,
el panel ejecuta `coordinador.py agente N <agente>`, que cambia la etiqueta, el campo «Agente» del cuerpo de la
issue y el del tablero, y deja un comentario. En Doing o después es solo texto, y un agente inactivo no aparece
como opción (el panel y el coordinador lo rechazan). API: `POST /api/proyecto/<nombre>/agente` con
`{"numero": N, "agente": "claude"}` y la cabecera `X-Token`. Con el equipo parado, el panel también aplica los
cambios hechos en el campo Agente del tablero. Más en
[Cambiar el agente de una tarea](tablero.md#cambiar-el-agente-de-una-tarea).

## Guardar TABLERO_TOKEN

Botón en cada tarjeta: pegas un token clásico en un campo de contraseña; el panel comprueba con GitHub que es
de tu usuario y que tiene los scopes `repo` y `project`, y solo entonces lo guarda con `gh secret set
TABLERO_TOKEN` (por stdin) en **todos** los repos del proyecto, indicando en cuáles. El token no se escribe en
disco, en logs, en la URL ni en las respuestas; la acción es un POST que exige el token del panel.

## Color propio por proyecto

La tarjeta lleva una franja superior y un fondo suave del color del proyecto, y su etiqueta en «Requiere tu
atención» usa el mismo color. Se cambia con las 8 muestras de la tarjeta (azul, verde, naranja, violeta,
turquesa, rosa, ámbar, rojo; legibles en modo claro y oscuro) y se guarda en `proyectos/<p>/config.json`
(clave `color`). `nuevo`/`importar`/`migrar` asignan el primero libre de la paleta.

El color y el escalado se guardan igual: bajo un mismo cerrojo (leer, cambiar solo sus claves y escribir) y con
escritura atómica en un temporal propio que se renombra sobre `config.json`. Aunque los guardes seguidos, o a la
vez desde dos pestañas, no se pisa ninguno de los dos cambios, `vigilar` nunca lee un archivo a medias y no queda
ningún `.tmp`. Una recarga del panel que empezó antes de guardar y llega después se descarta, para no pintar los
valores viejos.

## Nueva tarea

Botón en la tarjeta del proyecto: formulario con título, objetivo, agente, archivos permitidos, criterios,
prueba, dependencias y prioridad. Por defecto la tarjeta va a **Planning**; con «Directa a To Do» queda
autorizada. Usa `tablero.py nueva` por debajo (ver [Tablero](tablero.md#crear-una-tarea)), así que aplica las
mismas validaciones (To Do exige agente, archivos, criterios y prueba; `ci` solo si el proyecto tiene
`ci.checks`) y sus errores se muestran en el formulario sin crear nada. El campo Dependencias crea también la
relación «Blocked by». API: `POST /api/proyecto/<nombre>/tarea` con la cabecera `X-Token`.

## Nuevo proyecto y Añadir proyecto existente

- **Nuevo proyecto** (`equipo.py nuevo`): crea uno o varios repos privados con andamiaje (vacío o Python), el
  tablero, los workflows y la configuración.
- **Añadir proyecto existente** (`equipo.py importar`): no toca tu código; detecta la CI y abre una PR con la
  instalación.

## Progreso en directo de las tareas en Doing

En la tarjeta del proyecto, cada tarea en curso muestra «#23 · claude · paso agente · 7 min (límite 30) ·
última actividad hace 20 s · 3 archivos cambiados», más la última línea del agente y, si hay tareas
anteriores, el tiempo medio de ese paso («estimado ~N min», de `tiempos` en `registro.db`). Los archivos salen
de `git status --porcelain` en el worktree. Sin actividad durante más de 5 minutos (`umbral_atasco_s` en el
`config.json` del proyecto) la tarea se marca en ámbar como **posible atasco** y sale en «Requiere tu
atención». **Ver progreso** muestra las últimas 60 líneas de `estado/agentes/issue-N.log` y se refresca cada
5 s mientras está abierto; con tareas en curso, el panel refresca el progreso cada 10 s. API: `GET /api/estado`
(campo `progreso` del proyecto y de cada tarjeta) y `GET /api/proyecto/<nombre>/progreso/<N>`.

- El coordinador guarda en `estado/progreso.json`, por tarea en curso: paso (de `PASOS`, ver
  [Arquitectura](arquitectura.md#pasos-del-coordinador)), inicio de la tarea y del paso, agente, límite de
  tiempo del paso y última actividad. La entrada desaparece al salir de Doing (revisión, bloqueo o parada); las
  de un coordinador que ya no está vivo no se muestran.
- La salida del agente se escribe **mientras se ejecuta** en `estado/agentes/issue-N.log`. Claude Code se
  lanza con `--output-format stream-json --verbose` (se fuerza aunque `config.json` diga `json`) y cada evento
  se resume en una línea legible (herramienta usada, archivo leído o editado, texto, resultado); OpenCode se
  registra tal cual. En la espera de la CI, cada consulta cuenta como actividad y queda en el mismo log.
- Mientras Claude piensa, stream-json manda un evento `system`/`thinking_tokens` por segundo. No se escribe
  una línea por evento: la línea viva «pensando… N s» va en `progreso.json` (`ultima_linea` y `pensando_s`),
  y «Ver progreso» y la tarjeta de Doing la muestran al final del log, sumando segundos en cada refresco. Al
  llegar otro evento, `issue-N.log` recibe una sola línea «pensó N s». `init` se muestra como «sesión iniciada
  · modelo X»; los demás eventos de sistema cuentan como actividad (no hay aviso de atasco), sin escribir líneas.
- Los tokens (`sk-ant-…`, `ghp_…`, `github_pat_…`, `Bearer …`) se filtran antes de escribir el log, igual que en
  el resto de logs del coordinador.

## Cocina abierta

«Ver progreso» enseña líneas de log cada 5 s; **Cocina abierta** enseña el trabajo mismo, en directo, como en una
cocina abierta: qué archivo abre el agente, qué cambia (el diff de cada edición, con las líneas quitadas en rojo y
las añadidas en verde), qué busca, qué orden ejecuta, qué dice, cuándo piensa y, después, cómo lo revisa el revisor
(qué lee y su veredicto por ronda, con los hallazgos). Se abre con el botón **Cocina abierta** de la cabecera (elige
la primera tarea en curso; el desplegable cambia de tarea) o con el de cada tarea en curso, junto a «Ver progreso».
La casilla «Ver cuándo piensa» oculta o muestra los momentos en que piensa. Sin tarea en curso, la vista lo dice
(«No hay ninguna tarea en curso…»); con una tarea que ya salió de curso, enseña sus últimas acciones y lo indica.

- **Eventos.** El coordinador escribe cada acción en `estado/agentes/issue-N.eventos.jsonl`, una línea JSON por
  acción: `n` (número creciente, sigue aunque el coordinador se reinicie), `ts` y `hora`, `issue`, `papel`
  (`autor`, `revisor` o `planificador`), `agente`, `tipo`, `archivo` (si lo hay) y `datos`. Tipos: `turno` y `fin`
  (empieza y termina cada invocación del agente), `sesion`, `lee`, `edita` y `escribe` (con `datos.diff`: líneas
  `-` quitadas, `+` añadidas, contexto y `@@`; si un Edit añade o quita el salto de línea final, la línea sin salto
  va seguida de `\ Sin salto de línea al final`, como en git), `busca` (`patron`, `filtro`), `ejecuta` (`comando`), `piensa`,
  `dice` (`texto`), `resultado`, `veredicto` (del revisor: `ronda`, `veredicto`, `hallazgos`, `riesgos`), `error`,
  `aviso` (una línea de stderr) y `salida` (texto suelto, p. ej. de OpenCode).
- **Un evento por acción.** Una racha de eventos `thinking_tokens` de Claude (uno por segundo) es un solo
  «piensa». De Codex se recogen órdenes, mensajes, razonamiento y archivos cambiados; de OpenCode, cada línea.
- **Sin secretos.** Todo el texto pasa por el mismo filtro de tokens que los logs antes de escribirse, y el panel
  lo vuelve a filtrar al servirlo. El archivo se recorta (últimas 2000 líneas) al empezar la tarea si pasa de 2 MB.
- **En directo, sin recargar.** `GET /api/proyecto/<nombre>/cocina/<N>/eventos` es un flujo SSE
  (`text/event-stream`): al conectar envía los últimos 200 eventos (o, si el navegador reconecta con
  `Last-Event-ID`, todos los posteriores, sin ese límite, para no perder ninguno) y `event: listo` con `{issue, en_curso, eventos}`; después, cada evento
  nuevo según se escribe (`id:` = `n`), `event: estado` cuando la tarea entra o sale de curso y un latido cada
  15 s. Cada conexión dura como mucho una hora; el navegador reconecta solo y no repite eventos.

## Vista Motores

En la parte superior se ven los proyectos con coordinador activo y una fila por motor. Las ranuras bloqueadas en `estado/turnos/` indican quién lo ocupa. El progreso de cada proyecto indica quién espera. Los avisos **Sin cuota** y **Sin sesión** reflejan las pausas registradas en `estado/cuotas.json` y `estado/sesiones-agentes.json`. La ausencia de avisos no confirma el acceso al proveedor.

### Salud del PC

Encima de los motores, la línea **Salud del PC** (#471) muestra el disco libre de la unidad del laboratorio, la RAM
libre y los modelos que Ollama tiene cargados (`api/ps`); sin Ollama dice «sin Ollama» y el resto sigue. Se mide
como mucho cada 15 s. Umbrales (`UMBRALES` en `iateam/motor_local.py`):

| Dato | Aviso (ámbar) | Alerta (rojo) |
|---|---|---|
| Disco libre | < 15 GB | < 5 GB |
| RAM libre | < 21 GB (no cabe la variante grande de Qwen4, #406) | < 10 GB (no cabe ninguna) |

Con el disco **en alerta** no se lanza nada nuevo: el coordinador no coge las tarjetas que ya esperan en To Do ni
la gestión automática pasa nada de Planning a To Do (lo ya empezado sí se termina). Lo dice una vez en el log del
coordinador y vuelve a funcionar solo en cuanto se libera espacio.

El botón **Motores** de la cabecera abre el diagrama del equipo, de izquierda a derecha como el
[flujo de la arquitectura](arquitectura.md#flujo-backlog--pro): **Coordinador → Autores → Revisores → CI**.

- **Autores**: todos los agentes activos de la configuración de los proyectos (`agentes` de `equipo.json` con lo que
  cambie cada `config.json`). **Revisores**: los que revisan a otro según `revision.revisores` (o el que elige el
  coordinador si no está configurado), y además cualquier agente que esté revisando ahora mismo aunque no sea el
  revisor configurado (p. ej. el sustituto cuando Codex agota su cuota), con su flecha. Un mismo agente puede salir
  en las dos columnas.
- En la vista de todos los proyectos, un alias que usa **modelos distintos** según el proyecto (p. ej. «local» con
  dos modelos de Ollama) sale como un nodo por modelo, con el proyecto al lado y sus propias métricas: el trabajo de
  cada proyecto se atribuye a su modelo.
- Cada nodo dice qué hace ahora: **rojo** = trabajando en ese papel, **ámbar** = esperando turno de su proveedor
  (`max_por_proveedor`), gris = inactivo. Debajo, sus tareas («demo#2 · paso revision-agentes · 3 min») y sus
  métricas.
- Las **flechas** son coordinador → autor, autor → su revisor y autor → CI. La que está en uso ahora mismo (p. ej.
  claude → codex revisor mientras codex revisa una tarea de claude) se pinta en rojo, y bajo el diagrama sale la
  lista «Ahora: claude → codex (revisor) demo#2». El nodo CI se ilumina mientras alguna tarea espera sus checks; el
  coordinador, solo mientras hace sus pasos (worktree, commit, push, PR…) sin ningún modelo trabajando. Las
  tareas que esperan turno salen aparte («esperan turno: local (autor) demo#3»), sin atribuirlas al coordinador.
- Sin tareas en curso, todo sale inactivo, también el coordinador aunque esté arrancado (su subtítulo dice «en
  marcha»): «Sin tareas en curso: todos inactivos.». La vista se refresca cada 5 s mientras está abierta.

**Métricas, solo las que se pueden medir:**

| Motor | Qué se muestra |
|---|---|
| Local (Ollama) | Si el modelo del agente está cargado (`/api/ps` de `ollama_url`): la **VRAM** que ocupa y el **% en GPU** (`size_vram / size`, lo mismo que `ollama ps`). Si no está cargado, «modelo no cargado»; si Ollama no responde, el motivo. |
| GPU | El **% de uso** de la GPU con `nvidia-smi` (la más ocupada). Sin `nvidia-smi`, «uso GPU —» con el motivo, sin errores. |
| Claude, Codex | Ningún porcentaje: su CLI no da la cuota, así que sale «cuota: —» con ese motivo. |

**De dónde sale:** el coordinador anota en `estado/progreso.json`, en cada tarea en curso, `motor` (el modelo que
corre ahora), `papel` (`autor` o `revisor`) y `esperando_turno`, al pedir y soltar el turno del proveedor antes de
llamar al agente (autor, corrección o revisión). Las entradas de un coordinador anterior sin estos campos se leen
igual: en el paso `agente` trabaja el autor de la tarea.

API: `GET /api/motores` (todos los proyectos) o `GET /api/motores?proyecto=<nombre>`. Devuelve `agentes` (cada
nodo con `id` —el alias, o `alias@modelo` si el alias tiene varios modelos; si ese ID ya lo usa otro nodo, `alias@proyecto` y, en último
caso, `alias@proyecto#2`…; un ID nunca se reutiliza—, `nombre`, `modelo`, `proyectos`,
`estado`, `por_papel`, `carga`, sus `tareas` con `papel`, `paso`, `minutos` y `autor`, y `metricas`), `autores` y
`revisores` (ids), `flechas` (`de`, `a` como ids, `de_nombre`, `a_nombre`, `tipo`: `reparte` / `revisa` / `ci`,
`activa` y sus `tareas`), `coordinador` (`estado`, `en_marcha`, `proyectos`, `tareas`), `ci`, `gpu` y `errores`.
Cada nodo lleva además `sin_cuota` y la respuesta, la lista `sin_cuota` de todos los proyectos (ver abajo).

## Motores sin cuota

Cuando Claude o Codex agotan su cuota, el coordinador anota el motor en `proyectos/<nombre>/estado/cuotas.json` y
solo pausa ese motor (ver [Cuando se acaba la cuota](guia-uso.md#cuando-se-acaba-la-cuota)). El panel lo lee y lo
muestra junto al motor afectado:

- en la **tarjeta del proyecto**, una línea por motor: «claude ⏸ Claude (Pro) sin cuota hasta 15:31 (al hacer de
  autor · desde las 13:12)»;
- en cada **tarea de To Do** asignada a ese agente, el mismo aviso: espera ahí, sin Bloqueo;
- en el **nodo** del agente de la vista Motores (con borde discontinuo) y en la línea «Ahora: … en pausa por cuota».

Si el CLI no dio la hora, sale «Claude (Pro) sin cuota · hora desconocida, reintento a las 14:02». Llegar la hora
no basta para quitar el aviso: mientras el coordinador no compruebe que el motor vuelve a tener cuota, sigue
saliendo como «Claude (Pro) sin cuota · reintento pendiente (previsto a las 14:02)». Desaparece solo cuando el motor
vuelve a estar disponible, es decir, cuando el coordinador lo quita de `cuotas.json`. Sin el archivo, o si está
ilegible, no se muestra nada.

API: `GET /api/estado` (cada proyecto) y `GET /api/motores` (cada nodo y el total) devuelven `sin_cuota`, una lista
con `proyecto`, `motor`, `servicio`, `papel` (`autor` / `revisor`), `desde` y `renueva` (epoch), `desde_hora` y
`renueva_hora` (HH:MM, o «dd/mm HH:MM» si no es hoy), `hora_conocida`, `reintento_pendiente` (ya pasó la hora pero
falta confirmar la cuota), `intentos` y `texto` (el aviso ya redactado).

## Orden de integración

En la tarjeta de cada proyecto, la línea **Orden de integración** resume la secuencia
de PR en Testing / Review. Las tarjetas llevan el mismo número (1º, 2º, …).
`python3 equipo.py <proyecto> orden-integracion` imprime esa línea en la terminal.

Las dependencias pendientes y el orden de las subtareas van primero. Cuando dos PR
tocan los mismos archivos, el panel indica el solape y da preferencia a la issue más
antigua. Para las demás, desempata por prioridad y antigüedad. Las PR con conflictos
quedan al final con una nota para resolverlos. Las PR con CI roja o pendiente y los
borradores quedan fuera del orden.

## Actividad del equipo

El rótulo inferior se actualiza con el panel. Muestra el proyecto y el número de cada tarjeta viva,
el paso en curso o el motivo de espera. Por ejemplo, «App #99 · 🟡 en cola tras #98: comparte backend.py».
El orden de integración indica el próximo paso previsto. Cuando no hay tareas vivas aparece «Equipo en espera».

Para detener el movimiento, coloca el puntero sobre el rótulo o selecciónalo con Tab.
Si tienes activada la reducción de movimiento, puedes recorrer los mensajes con desplazamiento horizontal.
