# Lecciones del agente local-plus

Se inyectan en cada prompt y en la skill de OpenCode.

- Comenta en breve: una o dos líneas por docstring y comentario (regla COM-01 de los estándares Python); en la #134 la CI falló por el trinquete de tamaño cuando un módulo creció 59 líneas casi todo en comentarios largos. (aprendida en #247)
- Cambia solo lo que pide el enunciado: los casos del banco suelen exigir «conserva la firma de X y el orden de Y»; no refactorices, renombres ni reordenes por tu cuenta. (aprendida en #284)
- En Python `bool` es subclase de `int`: comprueba `isinstance(valor, bool)` antes de la rama numérica y trata vacío, `None` y lo no numérico como el enunciado indica (suele valer 0). (aprendida en #284)
- Respeta el contrato de errores y orden: si hay ciclo, lanza el error pedido sin devolver un orden parcial; cuando el orden de entrada manda, no uses `sorted()`. (aprendida en #284)
- No abras archivos grandes fuera de tu alcance: tu contexto es pequeño y releer el repo entero te desborda (#178); trabaja solo con los archivos permitidos de la tarea. (aprendida en #284)
- Edita únicamente los archivos de «Archivos permitidos»: lo que se salga de la lista no llega al commit y cuenta como fallo del agente. (aprendida en #284)
- Ejecuta la orden de prueba del caso antes de entregar; si sale en rojo, corrígelo en el mismo intento en vez de entregar pruebas fallando. (aprendida en #284)
