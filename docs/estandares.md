# Estándares de desarrollo

[← Índice de la documentación](README.md)

Este documento describe cómo configurar y utilizar los estándares de desarrollo específicos por proyecto, los cuales funcionan como "skills" para todos los agentes.

## Cómo elegir un perfil y lanzar `estandares init`

Para configurar los estándares de un proyecto, primero debes elegir el perfil adecuado de la carpeta `plantillas/estandares/`.

El comando `estandares init` no crea simplemente una carpeta local, sino que realiza las siguientes acciones:
1. Clona el repositorio del proyecto en un directorio temporal.
2. Crea una nueva rama llamada `equipo-ia/estandares-<perfil>`.
3. Abre una Pull Request (PR) que añade la carpeta de estándares a la rama por defecto.

**Importante**:
- El comando fallará si la carpeta de estándares ya existe en el proyecto.
- Si hay más de un proyecto configurado, es obligatorio usar el flag `--proyecto`.
- Puedes ejecutarlo de la siguiente forma:
  ```bash
  python3 equipo.py <proyecto> estandares init --perfil <perfil>
  ```

## Editar o añadir reglas

Las reglas se definen con un ID único para poder referenciarlas y rastrearlas. Para añadir una nueva regla o editar una existente, debes incluir su ID correspondiente en el archivo de estándares del perfil.

### Ejemplo con NOM-02

En el perfil `python`, una regla puede definirse de la siguiente manera:

## NOM-02
NOM-02 trata de nombrar las clases en CapWords, no de SOLID.

bloquea:
- NOM-02

## Reglas de bloqueo (`bloquea:`)

Cada regla puede incluir una sección de bloqueo.

- Si una regla está en la sección `bloquea:`, la revisión del agente fallará si la regla no se cumple. Las demás reglas son orientativas y sirven como guía para el agente durante el desarrollo.

Decide incluir una regla en `bloquea:` cuando se trate de una norma crítica de seguridad, arquitectura o un requisito funcional obligatorio que no puede ser ignorado.

## Qué se genera en el worktree y qué ve el revisor

Al lanzar `estandares init`, el sistema prepara la infraestructura de estándares a través de una PR (que debe ser fusionada).

Durante la ejecución de una tarea:
- Se generan en el `git worktree` las skills `estandares-proyecto` tanto para Claude como para OpenCode (excluyendo aquellas en `info/exclude`).
- Se añade una sección especial al final de `AGENTS.md`, la cual se elimina automáticamente al terminar cada invocación.
- **Nada** de lo anterior (ni las skills ni la sección en `AGENTS.md`) se añade al commit o a la Pull Request.
- El revisor recibe las mismas skills que el agente cuando este es invocado, permitiéndole validar el cumplimiento de los estándares.

## Funcionamiento por defecto

Si no existe una carpeta de estándares en el proyecto, el equipo funcionará de la misma manera que antes, utilizando únicamente las configuraciones base y lecciones aprendidas.
