# Estilo PHP, PSR y nombres

## PSR-01

Sigue PSR-4: el namespace de cada clase coincide con su ruta bajo el
directorio declarado en `autoload` de `composer.json` (por ejemplo,
`App\Pedidos\Domain\{{ejemplo_entidad}}` en
`src/Pedidos/Domain/{{ejemplo_entidad}}.php`). Declara una sola clase,
interfaz, enum o trait por archivo, con el mismo nombre que el archivo.
Lo comprueba `composer dump-autoload --optimize --strict-psr`.

## PSR-02

Formatea el código según PER Coding Style (sucesor de PSR-12): cuatro
espacios, llaves de clases y métodos en línea propia, una sentencia
`use` por importación y sin etiqueta de cierre `?>` en archivos solo PHP.

## EST-01

Empieza cada archivo PHP con `declare(strict_types=1);`.

## EST-02

Marca como `final` las clases que no están pensadas para heredarse y
como `readonly` las propiedades o clases que no cambian tras
construirse. Prefiere la promoción de propiedades en el constructor.

## EST-03

Declara el tipo de todos los parámetros, retornos y propiedades. Usa
anotaciones PHPDoc solo para lo que el lenguaje no expresa, como
`list<{{ejemplo_entidad}}>`. El código debe pasar PHPStan con la
configuración de `phpstan.dist.neon`, sin añadir ignorados nuevos.

## NOM-01

Escribe en {{idioma_texto}} los nombres del dominio: entidades, objetos
valor, casos de uso, puertos, métodos y variables, como
`{{ejemplo_entidad}}` o `{{ejemplo_valor}}`. Las palabras clave, los
sufijos técnicos (`{{caso_uso}}`, `{{entrada}}`, `Exception`) y las
APIs de Symfony y PHP conservan su nombre.

## NOM-02

Nombra los puertos (interfaces) según la capacidad que exponen, como
`{{ejemplo_puerto}}`, sin prefijo `I` ni sufijo `Interface`. Nombra cada
adaptador con la tecnología delante, como
`Doctrine{{ejemplo_puerto}}`.

## NOM-03

Nombra cada caso de uso `<Acción>{{caso_uso}}`, con un único método
público `__invoke`, y su objeto de entrada `<Acción>{{entrada}}`, por
ejemplo `{{ejemplo_accion}}{{caso_uso}}` y `{{ejemplo_accion}}{{entrada}}`.
No mezcles otros sufijos (`Service`, `Manager`) para casos de uso.

## NOM-04

Termina en `Exception` las excepciones y nómbralas por la situación que
representan, como `{{ejemplo_excepcion}}`. Las del dominio extienden una
excepción del propio dominio, no de Symfony.

## NOM-05

Coloca las pruebas en `tests/` reflejando el namespace de `src/`, con
archivos `<Clase>Test.php`. Nombra los métodos de prueba por el
comportamiento (`testRechazaImporteNegativo`) y no reutilices nombres de
métodos de `TestCase` para métodos auxiliares.

bloquea:
- PSR-01
- EST-01
- EST-03
- NOM-03
