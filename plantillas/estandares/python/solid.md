# SOLID

## SOL-01

Agrupa en cada clase o módulo las responsabilidades que cambian por el
mismo motivo. Por ejemplo, separa las decisiones del dominio de la
persistencia de sus resultados.

## SOL-02

Cuando haya variantes de un comportamiento, encapsula el punto de
variación para poder añadir otra implementación sin editar las existentes.

## SOL-03

Toda implementación de una interfaz debe respetar su contrato, incluidos
los resultados, las excepciones previstas y las condiciones de uso.

## SOL-04

Define interfaces pequeñas según las operaciones que necesita cada
consumidor.

## SOL-05

Haz que la lógica de negocio dependa del contrato de sus colaboradores.
Inyecta las implementaciones concretas desde el punto de entrada cuando
la lógica necesite acceso a servicios externos.

bloquea:
- SOL-03
