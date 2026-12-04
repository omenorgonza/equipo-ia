# SOLID

## SOL-01

Da a cada clase un único motivo de cambio. Un `<Acción>{{caso_uso}}`
resuelve una sola acción; separa las decisiones del dominio de su
persistencia y de su presentación.

## SOL-02

Cuando haya variantes de un comportamiento, define un puerto o una
estrategia y añade implementaciones nuevas sin editar las existentes.
Usa los servicios etiquetados de Symfony para registrarlas.

## SOL-03

Toda implementación de un puerto respeta su contrato: tipos de retorno,
excepciones documentadas y condiciones de uso. Un adaptador de pruebas
en memoria debe comportarse igual que el de producción.

## SOL-04

Define puertos pequeños con las operaciones que necesita cada
consumidor, en vez de un repositorio con todos los métodos posibles.

## SOL-05

Inyecta las dependencias por constructor y tipadas con el puerto, no con
la clase concreta. No uses el contenedor de servicios como localizador
ni instancies adaptadores dentro de `Domain` o `Application`.

bloquea:
- SOL-03
- SOL-05
