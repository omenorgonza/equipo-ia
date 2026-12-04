# Estándares Symfony con arquitectura hexagonal

Perfil para proyectos PHP 8.x con Symfony organizados en tres capas:
`Domain`, `Application` e `Infrastructure`, en `src/<Contexto>/` o
directamente en `src/`.

Opciones elegidas al iniciar este perfil:

- Idioma del dominio: `{{idioma}}` ({{idioma_texto}}).
- Casos de uso: `<Acción>{{caso_uso}}` con entrada `<Acción>{{entrada}}`.

Cada regla empieza con un encabezado de nivel dos que contiene solo su
ID, por ejemplo `## ARQ-01`. La sección `bloquea:` de cada archivo
reúne los IDs cuya infracción bloquea la revisión.

## Comprobadores automáticos

Las reglas que una herramienta puede verificar indican cuál la
comprueba. Su configuración está en la raíz del repositorio:

- `deptrac.yaml`: capas y dependencias permitidas (ARQ-01, ARQ-02).
  Las clases de `src/` fuera de las tres capas forman la capa
  `SinCapa`: depender de ellas es una infracción, no una dependencia
  sin capa que Deptrac ignoraría.
- `phpstan.dist.neon`: tipos y errores estáticos (EST-03).
- `composer dump-autoload --optimize --strict-psr`: PSR-4 (PSR-01).

Se activan al añadir sus claves a `pruebas` del `config.json` del
equipo; esta carpeta no los ejecuta por sí sola.
