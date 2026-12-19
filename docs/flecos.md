# Flecos de las revisiones

[← Índice de la documentación](README.md)

Con `revision.tarjeta_flecos` activo y `flecos.agrupar` en `"semana"`, cada tarea aprobada con hallazgos menores
añade un comentario a la tarjeta de la semana ISO local (de lunes a domingo).
El ejemplo activa este modo. Si falta la clave, se conserva una tarjeta por tarea.

La tarjeta se crea en Backlog o en la columna indicada en `flecos.columna`.
No lleva etiqueta de agente. Óscar puede copiar los comentarios elegidos a
tareas independientes con sus archivos, criterios y comando de prueba.

El coordinador busca entre las últimas 1000 tarjetas de su cuenta en el
repositorio, incluidas las cerradas. Conserva el título y el marcador oculto
del cuerpo para que pueda reconocer la tarjeta. Añadir comentarios no la
reabre ni la cambia de columna.

Para recuperar la tarjeta independiente por tarea con su etiqueta de agente,
configura `"flecos": {"agrupar": "tarea", "columna": "Backlog"}`.
