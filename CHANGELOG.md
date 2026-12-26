# CHANGELOG

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/).
Los números (#NN) son tarjetas del tablero de IA-Team. La v1.0 se cerró tras el rodaje con dos proyectos activos
(equipo-ia y family-finance, del 21 al 26/12).

## [1.0.0] - 2026-12-26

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
- Dos proyectos a la vez (máximo 2): turnos de motor, cuota y sesión comunes a todo el laboratorio, arranque
  conjunto y una sola actualización automática del laboratorio (#465, #466, #467); el panel muestra los proyectos
  activos y qué proyecto ocupa cada motor (#468), con ensayo de dos proyectos simulados compitiendo por los motores
  sin gastar cuota (#469).
- Ajustes de la gestión automática desde el panel: activa, tareas a la vez e integraciones al día (#460).
- Panel: coordinador parado o caído bien visible, desde cuándo y por qué, con un solo aviso (#470), y salud del PC
  en Motores (disco libre, RAM libre y modelo local cargado), con freno si falta disco (#471).
- «Evaluar equipo» en el panel: métricas de coordinación de solo lectura, vistas de equipo y por agente/rol y
  conclusiones con evidencia, sin lanzar agentes ni gastar cuota (#381, #382, #383), con el origen de las
  reanudaciones y los desbloqueos manuales o automáticos (#403, #405, #416, #453, #456).
- Motor local: elige la variante de Qwen4 (grande o ligera) según la memoria libre antes de cada tarea (#406, #411)
  y arranca Ollama si está apagado, esperando el primer arranque lento antes de escalar (#376, #529).
- Ensayo en local de los grupos afectados antes de subir la rama, con un reintento; se salta cuando afecta a más de
  3 grupos y la documentación no lanza grupos (#415, #458, #525).
- Sesión caducada de un agente: se detecta, no se repite en bucle, se usa el revisor de reserva y se avisa (#442).
- Tarjetas con «Rama destino» distinta de la rama base de trabajo (#524).
- Los hallazgos menores se agrupan en tarjetas de flecos (#417).
- Accesos de Windows para la versión instalada: «Abrir IA-Team» arranca el vigilante (panel y coordinadores) en
  segundo plano y abre el panel; «Estado IA-Team» lista los proyectos (#537, #543).
- Autor sin cuota: si la cuota vuelve tarde, la tarea pasa al agente de reserva de `autores.reservas`, y se lee la
  hora de renovación que da Codex en su aviso (#544).

### Cambiado

- Las pruebas unitarias y la comprobación de tamaños de módulos corren en toda PR; el ensayo completo se reserva
  para tarjetas sueltas y la última subtarea de una feature (#224).
- El tamaño de los módulos tiene trinquete en CI: los comentarios también cuentan, así que los docstrings van en
  una o dos líneas (#247).
- Las páginas de `docs/` se mantienen en la misma PR que cambia el comportamiento; los enlaces relativos entre
  `README.md` y `docs/` se comprueban en el ensayo (#259) (ver [documentación](docs/README.md)).
- Qwen4 (local-plus) trabaja con razonamiento bajo, un límite de salida y un tiempo máximo por agente (#422).

### Corregido

- Las tarjetas de flecos ya no heredan una rama base muerta de la tarea madre: si su rama no llega a la rama por
  defecto, van contra ella (#539).
- La CI de la PR ya no se marca como fallo cuando se cancela: la tarjeta queda en «CI pendiente» y se propone
  ejecutarla de nuevo (#259).
- La revisión entre agentes no acepta una PR con hallazgos pendientes «tal cual» (#293).
- El coordinador bloquea una tarea si el agente asignado no tiene exactamente una etiqueta de agente (#320).
- `gh pr edit` fallaba con gh 2.45 al consultar `projectCards`; ahora la descripción se actualiza por la API REST
  (#244) (ver [limitaciones](docs/limitaciones.md)).
