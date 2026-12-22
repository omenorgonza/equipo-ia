# CHANGELOG

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/).
Borrador de la v1.0 a partir del historial del tablero; los números (#NN) son tarjetas del
tablero de IA-Team. La etiqueta se pondrá al terminar el rodaje (22/12).

## [1.0.0] - sin etiquetar (borrador)

### Añadido

- Modo autónomo: el coordinador pasa tarjetas de Planning a To Do solo, con freno anti-bucle y casos de
  tarjeta sin agente (#240, #320).
- Integración automática de las PR en Testing/Review, con nivel 2 y desatascador cuando la revisión no converge
  (#244, #282, #293).
- Ensayo completo por grupos en la CI, con el check «ensayos» como juez y las secciones de conflicto de la base (#259).
- Pruebas por niveles de la CI: rápido (solo grupos afectados), completo con etiqueta `ensayo:completo` y nocturno
  sobre `main` (#224).
- Nota de evaluación de cada ejecución (#280).
- Dependencias entre tarjetas: cola de To Do, «Siguiente» y motivos de bloqueo visibles en el tablero, con la PR
  que desbloquea cada tarjeta (#248; épica #335, casos #365 y #366).
- Vigía de escrituras fuera del worktree de una tarea (#142).
- Paquete `iateam/`: módulos extraídos de `coordinador.py` sin cambiar su comportamiento (épica #198, caso #201).
- Solapes encadenados en el ensayo: cola de punta a punta sin red y sin agentes (épica #335, caso #367).

### Cambiado

- Las pruebas unitarias y la comprobación de tamaños de módulos corren en toda PR; el ensayo completo se reserva
  para tarjetas sueltas y la última subtarea de una feature (#224).
- El tamaño de los módulos tiene trinquete en CI: los comentarios también cuentan, así que los docstrings van en
  una o dos líneas (#247).
- Las páginas de `docs/` se mantienen en la misma PR que cambia el comportamiento; los enlaces relativos entre
  `README.md` y `docs/` se comprueban en el ensayo (#259) (ver [documentación](docs/README.md)).

### Corregido

- La CI de la PR ya no se marca como fallo cuando se cancela: la tarjeta queda en «CI pendiente» y se propone
  ejecutarla de nuevo (#259).
- La revisión entre agentes no acepta una PR con hallazgos pendientes «tal cual» (#293).
- El coordinador bloquea una tarea si el agente asignado no tiene exactamente una etiqueta de agente (#320).
- `gh pr edit` fallaba con gh 2.45 al consultar `projectCards`; ahora la descripción se actualiza por la API REST
  (#244) (ver [limitaciones](docs/limitaciones.md)).
