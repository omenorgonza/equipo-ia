# Estilo Python y nombres

## EST-01

Aplica PEP 8. Usa cuatro espacios por nivel de indentación, agrupa las
importaciones en biblioteca estándar, dependencias externas y módulos
locales, y emplea `snake_case` para funciones y variables y
`MAYUSCULAS_CON_GUIONES_BAJOS` para constantes de módulo. En código nuevo,
usa hasta 79 caracteres por línea y 72 en comentarios y docstrings.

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
