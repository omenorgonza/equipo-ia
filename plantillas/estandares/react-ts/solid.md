# SOLID

## SOL-01

Da a cada componente, hook o módulo una sola responsabilidad. Separa
los componentes de presentación de los hooks que obtienen y transforman
los datos.

## SOL-02

Amplía el comportamiento por composición (`children`, props de render,
componentes especializados) en vez de añadir condicionales a un
componente existente para cada variante nueva.

## SOL-03

Toda implementación de una interfaz de servicio respeta su contrato:
tipos, errores previstos y condiciones de uso. Un doble de pruebas
debe comportarse como la implementación real.

## SOL-04

Define props e interfaces pequeñas con lo que cada consumidor usa. No
pases objetos enteros a un componente que solo necesita dos campos.

## SOL-05

Haz que `application` dependa de interfaces de servicio y recibe las
implementaciones desde `app`, no importándolas directamente.

bloquea:
- SOL-03
