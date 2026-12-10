# Arquitectura hexagonal

## ARQ-01

Organiza el código en tres capas, en `src/<Contexto>/` o en `src/`:
`Domain`, `Application` e `Infrastructure`. Las dependencias apuntan
hacia dentro: `Domain` no depende de ninguna otra capa, `Application`
solo de `Domain` e `Infrastructure` de ambas. Las clases de `src/`
fuera de esas capas (como `Kernel.php`) solo pueden depender del
framework y ninguna capa puede depender de ellas. Lo
comprueba Deptrac con `deptrac.yaml`, que agrupa esas clases en la capa
`SinCapa`.

## ARQ-02

Mantén `Domain` y `Application` libres de Symfony y Doctrine: sin
atributos de ORM, rutas ni validación del framework en sus clases. Las
correspondencias de Doctrine van en `Infrastructure` (XML o PHP). Lo
comprueba Deptrac con la capa `Framework`.

## ARQ-03

Declara los puertos que necesita el dominio (como `{{ejemplo_puerto}}`)
en `Domain` y los de servicios externos en `Application`. Impleméntalos
con adaptadores en `Infrastructure` y conéctalos en
`config/services.yaml` o con el autowiring de Symfony.

## ARQ-04

Haz que los controladores, comandos de consola y consumidores de
mensajes, en `Infrastructure`, sean adaptadores de entrada finos:
convierten la petición en un `<Acción>{{entrada}}`, invocan el
`<Acción>{{caso_uso}}` y traducen el resultado. Sin reglas de negocio.

## ARQ-05

Haz que un caso de uso coordine el dominio y los puertos, sin contener
reglas de negocio que pertenezcan a las entidades. Devuelve datos
simples o DTO, no entidades, a la capa de entrada.

## ARQ-06

Crea objetos valor inmutables que validen sus invariantes en el
constructor, como `{{ejemplo_valor}}`. Elige la forma según la versión
de PHP del proyecto:

- PHP 8.0: clase `final` con propiedades `private` y sin métodos que
  las modifiquen; se leen mediante getters y cualquier cambio devuelve
  una instancia nueva (`with…()`).
- PHP 8.1: clase `final` con todas sus propiedades `readonly`.
- PHP 8.2 o posterior: `final readonly class`.

Una entidad no debe existir en un estado inválido.

bloquea:
- ARQ-01
- ARQ-02
- ARQ-04
