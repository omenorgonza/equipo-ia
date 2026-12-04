# Estilo TypeScript y nombres

## TS-01

Mantén `"strict": true` en `tsconfig.json` y no desactives ninguna opción
estricta (`noImplicitAny`, `strictNullChecks`…). El proyecto debe compilar
sin errores con el comprobador `tipos` (`tsc --noEmit --strict` más cada
opción estricta explícita).

## TS-02

No uses `any`. Para datos de origen desconocido usa `unknown` y
estréchalo con una comprobación o un validador. Lo comprueba ESLint
(`@typescript-eslint/no-explicit-any`).

## TS-03

Declara el tipo de retorno de las funciones exportadas y de los hooks.
Modela los estados alternativos con uniones discriminadas
(`{ estado: "cargando" } | { estado: "listo"; datos: T }`) en vez de
varios booleanos.

## NOM-01

Nombra los componentes en `PascalCase`, con un componente exportado por
archivo `.tsx` del mismo nombre, como `ListaPedidos.tsx`.

## NOM-02

Empieza los hooks por `use` y colócalos en un archivo con su nombre,
como `usePedidos.ts`.

## NOM-03

Nombra tipos e interfaces en `PascalCase` sin prefijo `I`. Usa
`camelCase` para funciones y variables y `MAYUSCULAS_CON_GUIONES` para
constantes de módulo.

## NOM-04

Coloca las pruebas junto al código, con el sufijo `.test.ts` o
`.test.tsx`, y descríbelas por el comportamiento observable.

bloquea:
- TS-01
- TS-02
- NOM-01
