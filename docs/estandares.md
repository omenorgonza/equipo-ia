# Estándares de desarrollo

[← Índice de la documentación](README.md)

Este documento describe cómo configurar y utilizar los estándares de desarrollo específicos por proyecto, los cuales funcionan como "skills" para todos los agentes.

## Cómo elegir un perfil y lanzar `estandares init`

Para configurar los estándares de un proyecto, primero debes elegir el perfil adecuado utilizando el flag `--perfil` (por ejemplo, `python`). Una vez elegido el perfil, ejecuta el siguiente comando en tu `git worktree`:

```bash
python3 equipo.py estandares init --perfil python
```

Este comando inicializará la configuración de estándares basada en el perfil seleccionado.

## Editar o añadir reglas

Las reglas se definen con un ID único para poder referenciarlas y rastrearlas. Para añadir una nueva regla o editar una existente, debes incluir su ID correspondiente en la configuración.

### Ejemplo con NOM-02

Una regla de estándar puede verse así:

```yaml
NOM-02:
  description: "Asegurar que el código sigue los principios SOLID."
  bloquea: true
```

## Reglas de bloqueo (`bloquea:`)

Cada regla puede tener un campo opcional llamado `bloquea:`. 

- Si `bloquea: true`, el agente se detendrá y no podrá continuar con la tarea si la regla no se cumple.
- Si `bloquea: false` (o si no está presente), el agente podrá informar sobre la infracción pero continuará con su trabajo.

Decide incluir una regla en `bloquea:` cuando se trate de una norma crítica de seguridad, arquitectura o un requisito funcional obligatorio que no puede ser ignorado.

## Qué se genera en el worktree y qué ve el revisor

Al ejecutar `estandares init`, se genera una carpeta de estándares en el `git worktree` actual (en `.equipo-ia/estandares/`). Esta carpeta contiene todas las reglas y perfiles configurados.

Cuando un agente trabaja en una tarea, lee estas reglas para guiar su desarrollo. El revisor podrá ver estos estándares en la Pull Request, lo que permite validar que el desarrollo cumple con las normativas acordadas para el proyecto.

## Funcionamiento por defecto

Si no existe una carpeta de estándares en el proyecto, el equipo funcionará de la misma manera que antes, utilizando únicamente las configuraciones base y lecciones aprendidas.
