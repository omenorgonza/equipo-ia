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
  (TS-02) y reglas de hooks (REA-02). Revisa los archivos `.ts`, `.tsx`
  y también `.js`, `.jsx`, `.mjs` y `.cjs` de `src/`, así que un proyecto
  con `allowJs` no escapa a las reglas de capas.
- `tsc --noEmit --strict --noImplicitAny …`: tipos con `strict` (TS-01).
  `--strict` solo fija el valor por defecto de las opciones estrictas, así
  que el comando repite cada una (`--noImplicitAny`, `--strictNullChecks`,
  `--strictFunctionTypes`…). Como no recibe archivos de entrada, `tsc`
  carga el `tsconfig.json` del proyecto (falla si está mal formado), pero
  las opciones de la línea de comandos prevalecen sobre las guardadas en
  él, de modo que el código se analiza siempre en modo estricto: si
  compila con el comprobador, cumple las opciones estrictas aunque
  alguien las desactive en `tsconfig.json`. Lo que el comprobador **no**
  hace es avisar de que `tsconfig.json` tenga `strict` o una opción
  concreta como `noImplicitAny` desactivada; ese valor guardado lo
  vigila la revisión según TS-01.

Se activan al añadir sus claves a `pruebas` del `config.json` del
equipo; esta carpeta no los ejecuta por sí sola.
