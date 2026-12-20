# Gestión automática

[← Índice de la documentación](README.md)

Primer paso (A1, #240) de la épica #87: con el interruptor encendido, el coordinador pasa tarjetas de **Planning a
To Do** por sí solo, sin que Óscar las autorice una a una. El resto del ciclo (To Do → Doing → PR) no cambia.

## Activarla

En el [panel](panel.md#gestión-automática), casilla «Gestión automática» de cada proyecto. Se guarda en su
`config.json`:

```json
"autonomo": {"activo": true, "max_a_la_vez": 1}
```

| Clave | Valores | Qué hace |
|-------|---------|----------|
| `activo` | `true` / `false` (por defecto) | Solo `true` la enciende; cualquier otro valor o un config ilegible la deja apagada. |
| `max_a_la_vez` | 1 a 5 (por defecto 1) | Tarjetas del repo que puede haber a la vez en To Do y Doing (también las bloqueadas). |

## Qué tarjeta pasa y cuándo

En cada ciclo, después de leer la cola, el coordinador mira las tarjetas abiertas del repo en Planning, en el mismo
orden que la cola: **prioridad** (P0 → P3), después **antigüedad** y después número. Pasa a To Do las primeras que
pueden empezar, hasta llenar el hueco (`max_a_la_vez` menos las que ya hay en To Do y Doing). Una tarjeta espera si:

- alguna **dependencia** de su sección «Dependencias» sigue abierta y no está en Done ni PRO (si la issue no está en el tablero, espera hasta que esté cerrada;
  si no se puede consultar, también espera);
- es una **tarea madre** dividida en subtareas (la hacen sus hijas; tampoco ocupa hueco);
- es una **épica** (etiqueta `épica`, `epica` o `epic`, o título que empieza así);
- no tiene **exactamente una etiqueta de agente** (#331, caso #320: el coordinador la bloquearía nada más cogerla);
- es una propuesta de **`mantenimiento` sin completar** (conserva «_A completar por el TL._» o no tiene archivos
  permitidos). Las propuestas nuevas del mantenimiento nacen en **Backlog**; el TL las completa y las pasa a Planning;
- tiene **Bloqueo**, su autor no está en `autores_autorizados` o su **agente** está desactivado;
- su motor está **sin cuota** (la misma información que usa la cola).

Lo que pasa a To Do lo recoge la cola en la pasada siguiente, con sus reglas de siempre (solapes, dependencias
«Blocked by», turnos por proveedor).

## Parar

- **«Parar ya»** (botón del panel con la gestión encendida) la apaga. El coordinador relee el interruptor antes de
  mover cada tarjeta, así que no mueve ni una más, aunque esté a mitad de pasada.
- Desmarcar la casilla hace lo mismo. «Parar equipo» (o `coordinador.py parar`) también corta los movimientos.

## Integración automática de Testing / Review (A4, #244)

Con la gestión activa, en cada ciclo el coordinador integra sola (`gh pr merge --merge`) cada PR de Testing / Review
que cumple todo, en el mismo **orden de integración** que muestra el panel (dependencias y cadenas primero):

- CI en verde (sin `ci.checks` en el config también vale una PR sin CI), sin borrador y sin conflictos;
- sus dependencias ya integradas (en Done o PRO, o cerradas si no están en el tablero; se comprueba cada una, el
  orden no basta); la tarjeta sin Bloqueo, de un autor de `autores_autorizados` y no es una madre;
- no toca `.github/workflows/`: esa PR **se queda en Review**, con un comentario en la issue (una sola vez, con
  mención a Óscar) y un aviso en el panel, para que la integre a mano. Esto se mira antes que lo demás, así que el
  aviso sale aunque la PR tampoco cumpla otra condición (CI en rojo, conflictos…);
- su revisión entre agentes **no se aceptó con hallazgos pendientes** (#293, caso #282): si se aceptó «tal cual»
  (lo hiciera Óscar o el desatascador), se queda en Review con un comentario «Necesita a Óscar» (una sola vez) y un
  aviso en el panel. La integra Óscar.

Tras integrar, la tarjeta pasa a **Done** y, si se integró alguna, se pide la actualización del equipo (lo mismo que
«Actualizar ahora»). En el primer hueco sin tareas en curso, el coordinador hace el pull y se reinicia, y el panel se
relanza solo en el mismo puerto con `--sin-navegador`, sin abrir otra ventana del navegador: la página abierta se
reconecta sola.

```json
"autonomo": {"activo": true, "max_a_la_vez": 1, "max_integraciones_dia": 3}
```

`max_integraciones_dia` (0 a 50, por defecto 3) es el tope de integraciones por proyecto y día natural; lo que pasa
del tope espera en Review hasta el día siguiente, con un aviso en el panel. `0` apaga solo la integración. La
cuenta se guarda en `estado/integraciones.json`. «Parar ya» corta también la integración antes de la PR siguiente.

El log registra la espera por el tope una vez por PR y día, mientras la PR siga abierta.

Las tarjetas de flecos de una revisión aprobada nacen en Backlog. Para que las nuevas entren en la gestión
automática cuando cumplan los requisitos de Planning, configura `"flecos": {"columna": "Planning"}`.

## Desbloqueo automático de nivel 1

Con la gestión activa, al publicar un aviso de pausa el coordinador aplica su opción ⭐ mediante la misma acción
que `/opcion N`, si puede completarla sin intervención. Por ejemplo, ante CI en rojo aplica «Reintentar con el
agente», retira el bloqueo y deja la tarea pendiente para el próximo ciclo. La issue recoge la opción aplicada.

El nivel 1 **nunca acepta el código** (#293): si la ⭐ es «Aceptar el código tal cual» (rondas agotadas o freno de
crecimiento), no la aplica y marca el caso como pendiente de nivel 2. Aceptar sin aprobación es cosa de Óscar o
de un desatascador que **demuestre** que el hallazgo es falso.

Si la ejecución siguiente vuelve a fallar con la misma firma, la tarea sigue en pausa. El aviso y el registro de
opciones marcan el caso como pendiente de desbloqueo de nivel 2. El nivel 1 consulta el interruptor y la señal de
parada antes de actuar. Agotar las rondas de revisión «por 2.ª vez» tras la otra vuelta recomendada cuenta
como el mismo fallo. Con la gestión apagada se mantiene el flujo habitual de respuesta desde la issue o el panel.

Freno anti-bucle (#331, caso #320: 24 bloqueos en 27 minutos):

- el nivel 1 **no reanuda** una pausa que solo arregla Óscar en la issue (sin una sola etiqueta de agente, autor no
  autorizado): reanudar repetiría el bloqueo;
- con la misma firma reanuda **como mucho 2 veces** en 24 h por tarea (`estado/autonomo-reanudadas.json`), aunque
  el registro de intentos no distinga los fallos (bloqueos sin ejecución entre medias);
- aunque cambie la firma, permite como máximo **3 reanudaciones por tarea en los últimos 30 minutos**;
- en estos casos deja la pausa y comenta una sola vez «⭐ Gestión automática · Necesita a Óscar», con mención.

## Sesión caducada de Claude

Si Claude indica que ha caducado el inicio de sesión, el coordinador guarda la pausa del motor en
`estado/sesiones-agentes.json` y avisa una vez a Óscar en la issue para que ejecute `claude auth login`.
La revisión pasa a la reserva configurada en `revision.reservas`. Si no hay sustituto válido, queda en pausa.
Cuando hay trabajo para el motor, se consulta `claude auth status --json` como máximo cada cinco minutos.
Solo vuelve a recibir trabajo cuando el comando termina correctamente y confirma `loggedIn: true`.

## Desatascador (nivel 2) y error no controlado (nivel 3)

Cuando el caso queda pendiente de nivel 2 (#242), el coordinador lanza una sesión del **desatascador** en el
worktree de la tarea, con el prompt de `plantillas/desatascador.md`: el fallo, su evidencia, el objetivo y los
archivos permitidos. Es lo que antes se hacía a mano (#134, #187, #201, #223). El agente termina con
`RESULTADO: arreglado | demostrado | no_puedo`:

- **arreglado**: se confirma su cambio y la tarea se reanuda; ante CI en rojo, desde la CI (p. ej. un módulo que
  supera su tope de líneas y se compacta).
- **demostrado**: el fallo no es real (p. ej. un «SyntaxError» de un revisor sobre un archivo que compila). Además
  debe dar una línea `PRUEBA: <orden>` de una lista cerrada (`python3 -m py_compile <archivos>`,
  `python3 -m unittest discover -s pruebas -q`, `php -l <archivo>`, `node --check <archivo>`, sobre archivos del
  worktree). El coordinador la repite él mismo, sin secretos en el entorno. Si pasa y no hay cambios, se acepta la
  revisión, pero la PR no se integra sola: la integra Óscar.
- **no_puedo**, «demostrado» sin explicación o sin una `PRUEBA:` que pase al repetirla, o cualquier otro final:
  nivel 3. Es la única vía por la que el desatascador acepta la revisión (#293).

Motor: `claude`; sin cuota, `codex`; sin ninguno de los dos, `local-plus` si le caben los archivos
(`max_kb_archivos`). Si todos están sin cuota, espera y lo reintenta al empezar cada ciclo. Si no hay ninguno
activo, pasa al nivel 3. Mientras espera, guarda la evidencia del fallo para el reintento.

Límites y permisos:

- una sola sesión por firma de fallo: si vuelve el mismo fallo, no se lanza otra sesión;
- como mucho `max_sesiones` por tarea;
- cada sesión dura como mucho `timeout_s`;
- lo que toque fuera de los archivos permitidos se deshace (también lo preparado con `git add` o confirmado:
  `git reset --hard` al commit previo a la sesión) y pasa al nivel 3;
- antes de lanzar la sesión se mira «Parar ya».

```json
"desatascador": {"motores": ["claude", "codex", "local-plus"], "max_sesiones": 2, "timeout_s": 1800}
```

En el **nivel 3** se publica en la issue «🚨 Error no controlado», con mención a Óscar y el motivo, y se envía la
notificación de Windows, una vez por firma. La tarea sigue en pausa con sus opciones.

El extracto del log de la CI conserva el final de cada job y, delante, sus líneas de error anteriores; también las del
job final aunque se llame distinto del check en rojo (#134).

El código está en `iateam/autonomo.py` e `iateam/desatascador.py`. Las pruebas están en `pruebas/test_autonomo.py`
y `pruebas/test_desatascador.py`. En el ensayo, la cola se prueba en la sección 5f del grupo 6, y la integración y el reinicio del panel con
`--sin-navegador`, en la 5g. El caso #282 se prueba en la 5g bis con el flujo real: freno de crecimiento, nivel 2,
«demostrado» sin prueba y aceptación de Óscar. Las pausas y los
niveles 2 y 3 se prueban en el grupo 9 (también el caso #320, tarjeta sin agente), con el Claude simulado `pruebas-dobles/ensayo/desatascador_simulado.py`.

## Tarjetas de prevención

Al actuar el desatascador (nivel 2) o al escalar a error no controlado (nivel 3), se registra el atasco.
La primera vez que aparece una firma, se crea una issue en Backlog con la etiqueta `origen:auto` y una
referencia a la tarea original. Si la firma se repite, se añade un comentario a esa misma issue.

El límite es de tres tarjetas nuevas por proyecto y día natural. Las repeticiones se pueden comentar aunque
se haya alcanzado el límite. Las tarjetas `origen:auto` quedan en Backlog hasta que alguien concrete el
trabajo y las mueva a To Do. Si una de ellas vuelve a atascarse, no genera otra tarjeta ni una lección.

## Vigilante del equipo

En Linux o WSL, inicia el vigilante desde la raíz de la instalación:

```bash
python3 equipo.py vigilante
python3 equipo.py vigilante --puerto 8766
```

El vigilante arranca el panel local sin abrir el navegador y un coordinador por proyecto configurado. También
admite la instalación de un solo proyecto con `config.json` en la raíz. Para que gestione los procesos desde su
arranque, cierra antes el panel y los coordinadores que tengas en marcha. El bloqueo de
`estado/vigilante.lock` limita el vigilante a una instancia por instalación.

Comprueba los procesos cada cinco segundos y los relanza si terminan o si llevan un minuto sin emitir latido.
El coordinador emite el latido durante las tareas largas. «Parar» conserva la señal de parada del proyecto y
«Arrancar» en el panel la retira para que el vigilante lo reanude. «Parar ya» sigue desactivando la gestión
automática. En primer plano, Ctrl+C detiene el vigilante y sus procesos. Al detener o reiniciar un servicio,
el vigilante envía SIGINT, espera hasta cinco segundos y termina los procesos restantes de esa ejecución,
incluidos los agentes en sesiones separadas. Esta limpieza requiere un núcleo Linux con soporte para pidfd
(Linux 5.3 o posterior). Los logs se escriben en
`estado/panel.log` y en `estado/vigilar.log` de cada proyecto.

### Autoarranque opcional

```bash
python3 equipo.py autoarranque --activar
python3 equipo.py autoarranque --desactivar
```

Requiere `systemd --user` operativo. En WSL, la distribución debe estar en ejecución y tener systemd habilitado.
La activación habilita una unidad de usuario específica de esta instalación para el próximo inicio del gestor de
usuario. Admite `--puerto` si el panel usa otro. La desactivación elimina el autoarranque. Ambos comandos se pueden
repetir y dejan la sesión actual tal como está. Los agentes y GitHub deben estar configurados para el usuario
que ejecuta el servicio.

### Resumen diario

El vigilante escribe `estado/resumenes/AAAA-MM-DD.md` una vez por fecha, al arrancar o al cambiar el día.
Lista las integraciones registradas y las tareas desbloqueadas del día anterior, junto con las pendientes al
generar el informe. Para las pendientes se usan el registro local y la última cola observada del tablero
(To Do, Doing y Testing / Review). Cada tarea aparece como `owner/repo#número`. Si hay actividad o pendientes,
se envía un único aviso con los totales mediante la notificación de Windows, cuando está disponible y habilitada.

El ensayo de recuperación local se puede ejecutar con `bash pruebas-dobles/ensayo/12-vigilante.sh`.
