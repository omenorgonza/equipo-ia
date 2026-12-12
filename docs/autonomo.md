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
parada antes de actuar. Con la gestión apagada se mantiene el flujo habitual de respuesta desde la issue o el panel.

El código está en `iateam/autonomo.py`; las pruebas, en `pruebas/test_autonomo.py` y en la sección 5f del grupo 6
del ensayo para la cola, y en el grupo 9 para las pausas.
