# Estilo Python y nombres

## EST-01

Aplica PEP 8. Usa cuatro espacios por nivel de indentación, agrupa las
importaciones en biblioteca estándar, dependencias externas y módulos
locales, y emplea `snake_case` para funciones y variables y
`MAYUSCULAS_CON_GUIONES_BAJOS` para constantes de módulo. En código nuevo,
usa hasta 79 caracteres por línea y 72 en comentarios y docstrings.

## COM-01

Comenta en breve. Dedica una o dos líneas a cada docstring o comentario.
Explica por qué se tomó una decisión y evita repetir lo que hace el
código. Deja el contexto del cambio en la PR o en la issue y guarda
las explicaciones de consulta habitual en `docs/`.

COM-01 es orientativa y por eso queda fuera de `bloquea:`. El revisor
puede sugerir que se acorte un comentario o docstring, pero la extensión
por sí sola no bloquea la revisión.

La CI ya limita el crecimiento de los módulos. En la #134, un módulo
creció 59 líneas, casi todas de docstrings y comentarios largos. Hubo
que acortarlos para superar el trinquete de tamaño de la CI.

Bueno:

```python
def diagnostico_agente(agente: str) -> dict:
    """Estado del agente: activo, proveedor y último error."""
```

Malo:

```python
def diagnostico_agente(agente: str) -> dict:
    """Devuelve un diccionario con el estado del agente.

    Recorre el registro de configuración, busca la entrada del
    agente indicado y copia sus campos a un diccionario nuevo. Si
    el agente no existe, devuelve un diccionario vacío sin lanzar
    excepción alguna.
    """
```

## NOM-01

Nombra las interfaces (`Protocol` o clases base abstractas) en
`CapWords` según la capacidad que exponen, como `RepositorioTareas`.
Omite el prefijo `I`.

## NOM-02

Nombra las clases concretas en `CapWords`. Usa un nombre que exprese
su responsabilidad, como `RepositorioTareasSQLite`.

## NOM-03

Usa `CapWords` para las excepciones y añade el sufijo `Error` si
representan un error, como `ConfiguracionInvalidaError`.

## NOM-04

Usa `test_<modulo>.py` para los archivos de pruebas y
`test_<comportamiento>` para funciones y métodos de prueba. Si agrupas
pruebas en una clase, usa `Test<Componente>`.

bloquea:
- NOM-01
- NOM-02
- NOM-03
- NOM-04
