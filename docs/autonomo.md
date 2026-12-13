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
- tiene **Bloqueo**, su autor no está en `autores_autorizados` o su **agente** está desactivado;
- su motor está **sin cuota** (la misma información que usa la cola).

Lo que pasa a To Do lo recoge la cola en la pasada siguiente, con sus reglas de siempre (solapes, dependencias
«Blocked by», turnos por proveedor).

## Parar

- **«Parar ya»** (botón del panel con la gestión encendida) la apaga. El coordinador relee el interruptor antes de
  mover cada tarjeta, así que no mueve ni una más, aunque esté a mitad de pasada.
- Desmarcar la casilla hace lo mismo. «Parar equipo» (o `coordinador.py parar`) también corta los movimientos.

## Desbloqueo automático de nivel 1

Con la gestión activa, al publicar un aviso de pausa el coordinador aplica su opción ⭐ mediante la misma acción
que `/opcion N`, si puede completarla sin intervención. Por ejemplo, ante CI en rojo aplica «Reintentar con el
agente», retira el bloqueo y deja la tarea pendiente para el próximo ciclo. La issue recoge la opción aplicada.

Si la ejecución siguiente vuelve a fallar con la misma firma, la tarea sigue en pausa. El aviso y el registro de
opciones marcan el caso como pendiente de desbloqueo de nivel 2. El nivel 1 consulta el interruptor y la señal de
parada antes de actuar. Agotar las rondas de revisión «por 2.ª vez» tras la otra vuelta recomendada cuenta
como el mismo fallo. Con la gestión apagada se mantiene el flujo habitual de respuesta desde la issue o el panel.

## Desatascador (nivel 2) y error no controlado (nivel 3)

Cuando el caso queda pendiente de nivel 2 (#242), el coordinador lanza una sesión del **desatascador** en el
worktree de la tarea, con el prompt de `plantillas/desatascador.md`: el fallo, su evidencia, el objetivo y los
archivos permitidos. Es lo que antes se hacía a mano (#134, #187, #201, #223). El agente termina con
`RESULTADO: arreglado | demostrado | no_puedo`:

- **arreglado**: se confirma su cambio y la tarea se reanuda; ante CI en rojo, desde la CI (p. ej. un módulo que
  supera su tope de líneas y se compacta).
- **demostrado**: el fallo no es real (p. ej. un «SyntaxError» de un revisor sobre un archivo que compila). Sin
  cambios, se acepta la revisión.
- **no_puedo**, o cualquier otro final: nivel 3.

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
y `pruebas/test_desatascador.py`. En el ensayo, la cola se prueba en la sección 5f del grupo 6. Las pausas y los
niveles 2 y 3 se prueban en el grupo 9, con el Claude simulado `pruebas-dobles/ensayo/desatascador_simulado.py`.
