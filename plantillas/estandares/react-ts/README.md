# Estándares React con TypeScript

Perfil para aplicaciones React escritas en TypeScript y organizadas en
capas dentro de `src/`:

| Capa | Carpeta | Puede importar de |
|------|---------|-------------------|
| Dominio | `src/domain/` | `domain` |
| Aplicación | `src/application/` | `domain`, `application` |
| Infraestructura | `src/infrastructure/` | `domain`, `application`, `infrastructure` |
| Interfaz | `src/ui/` | `domain`, `application`, `ui` |
| Arranque | `src/app/` | todas |

Cada regla empieza con un encabezado de nivel dos que contiene solo su
ID, por ejemplo `## ARQ-01`. La sección `bloquea:` de cada archivo
reúne los IDs cuya infracción bloquea la revisión.

## Comprobadores automáticos

- `eslint.config.mjs` (raíz del repositorio): capas con
  `eslint-plugin-boundaries` (ARQ-01, ARQ-02, ARQ-04), `any` prohibido
  (TS-02) y reglas de hooks (REA-02).
- `tsc --noEmit --strict --noImplicitAny …`: tipos con `strict` (TS-01).
  `--strict` solo fija el valor por defecto de las opciones estrictas, así
  que el comando repite cada una (`--noImplicitAny`, `--strictNullChecks`,
  `--strictFunctionTypes`…). En la línea de comandos prevalecen sobre
  `tsconfig.json`: el comprobador falla aunque alguien desactive `strict`
  o una opción concreta como `noImplicitAny`.

Se activan al añadir sus claves a `pruebas` del `config.json` del
equipo; esta carpeta no los ejecuta por sí sola.
