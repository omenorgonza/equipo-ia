# Estilo Python y nombres

## EST-01

Aplica PEP 8. Usa cuatro espacios por nivel de indentación, agrupa las
importaciones en biblioteca estándar, dependencias externas y módulos
locales, y emplea `snake_case` para funciones y variables y
`MAYUSCULAS_CON_GUIONES_BAJOS` para constantes de módulo. En código nuevo,
usa hasta 79 caracteres por línea y 72 en comentarios y docstrings.

## COM-01

Comenta en breve: una o dos líneas por docstring y comentario,
diciendo el porqué y no el cómo; el detalle que sobra va en la
PR, en la issue o en `docs/`, no en el código. En la #134 la CI
falló por el trinquete de tamaño: un módulo creció 59 líneas casi
todo en docstrings y comentarios largos que hubo que compactar a mano.

COM-01 queda fuera de `bloquea:` a propósito: es una recomendación,
porque el tope de líneas de la CI ya frena el exceso y medir «breve»
es subjetivo.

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
