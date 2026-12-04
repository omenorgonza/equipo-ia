# Arquitectura en capas y React

## ARQ-01

Organiza `src/` en las capas `domain`, `application`,
`infrastructure`, `ui` y `app`, e importa solo en las direcciones
permitidas: `domain` de nada más; `application` de `domain`;
`infrastructure` de `domain` y `application`; `ui` de `domain` y
`application`; `app` de todas. Lo comprueba ESLint con
`boundaries/element-types`.

## ARQ-02

Mantén `domain` como TypeScript puro: tipos, reglas y cálculos, sin
React, sin `fetch` y sin almacenamiento del navegador. Lo comprueba
ESLint con `boundaries/external`.

## ARQ-03

Declara en `domain` o `application` las interfaces de los servicios
externos (API, almacenamiento) e impleméntalas en `infrastructure`.
Conecta las implementaciones en `app`, por ejemplo con un proveedor de
contexto.

## ARQ-04

Los componentes de `ui` no llaman a la red ni a clientes HTTP: obtienen
los datos y las acciones mediante hooks de `application`. Lo comprueba
ESLint, que impide a `ui` importar `infrastructure` y `axios`.

## REA-01

Escribe componentes de función. Mantén el render libre de efectos
secundarios y lleva las suscripciones y peticiones a `useEffect` o a
los hooks de `application`.

## REA-02

Cumple las reglas de los hooks: llámalos en el nivel superior y declara
todas las dependencias de `useEffect`, `useMemo` y `useCallback`. Lo
comprueba ESLint (`eslint-plugin-react-hooks`).

## REA-03

Usa como `key` de las listas un identificador estable del dato, nunca
el índice si la lista puede reordenarse o filtrarse.

bloquea:
- ARQ-01
- ARQ-02
- ARQ-04
- REA-02
