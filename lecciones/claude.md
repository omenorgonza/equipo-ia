# Lecciones del agente claude

Se inyectan en cada prompt y en la skill de OpenCode.

- En pruebas PHPUnit no declares métodos auxiliares con nombres que ya existen en TestCase (name, run, getName, setUp sin parent…): renómbralos, p. ej. householdName(). No puedes ejecutar las pruebas en local, así que revisa estas colisiones antes de terminar. (aprendida en #24)
- Comenta en breve: una o dos líneas por docstring y comentario (regla COM-01 de los estándares Python); en la #134 la CI falló por el trinquete de tamaño cuando un módulo creció 59 líneas casi todo en comentarios largos. (aprendida en #247)
