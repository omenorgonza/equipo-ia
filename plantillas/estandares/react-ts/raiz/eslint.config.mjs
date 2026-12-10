// Comprobador de las reglas de .equipo-ia/estandares/ (ARQ-01, ARQ-02, ARQ-04, TS-02, REA-02).
// Ejecución: node_modules/.bin/eslint src
import js from "@eslint/js";
import tseslint from "typescript-eslint";
import reactHooks from "eslint-plugin-react-hooks";
import boundaries from "eslint-plugin-boundaries";

// Capas de src/ y de qué capas puede importar cada una (ARQ-01).
const CAPAS = {
  domain: ["domain"],
  application: ["domain", "application"],
  infrastructure: ["domain", "application", "infrastructure"],
  ui: ["domain", "application", "ui"],
  app: ["domain", "application", "infrastructure", "ui", "app"],
};

// Acceso a la red (ARQ-02, ARQ-04) y al almacenamiento del navegador (ARQ-02), como global o como propiedad
// de window, globalThis o self.
const RED = ["fetch", "XMLHttpRequest", "WebSocket", "EventSource"];
const ALMACENAMIENTO = ["localStorage", "sessionStorage", "indexedDB", "caches"];
// Extensiones de código de src/. Incluye JavaScript para que un proyecto con `allowJs` no pueda saltarse
// ARQ-01, ARQ-02 ni ARQ-04 desde archivos .js o .jsx.
const EXT = "{ts,tsx,mts,cts,js,jsx,mjs,cjs}";

const prohibir =(nombres, regla) => ({
  "no-restricted-globals": ["error", ...nombres.map((name) => ({ name, message: `Prohibido por ${regla}.` }))],
  "no-restricted-properties": [
    "error",
    ...["window", "globalThis", "self"].flatMap((object) =>
      nombres.map((property) => ({ object, property, message: `Prohibido por ${regla}.` })),
    ),
  ],
});

export default tseslint.config(
  { ignores: ["dist", "build", "coverage", "node_modules"] },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: [`src/**/*.${EXT}`],
    plugins: { "react-hooks": reactHooks, boundaries },
    settings: {
      "import/resolver": { typescript: { alwaysTryTypes: true } },
      "boundaries/include": ["src/**/*"],
      "boundaries/elements": [
        ...Object.keys(CAPAS).map((capa) => ({ type: capa, pattern: `src/${capa}/**`, mode: "full" })),
        // Archivos sueltos de src/ (main.tsx, main.jsx, vite-env.d.ts…): arranque.
        { type: "app", pattern: "src/*", mode: "full" },
      ],
    },
    rules: {
      ...reactHooks.configs.recommended.rules,
      "@typescript-eslint/no-explicit-any": "error",
      // ARQ-01: todo archivo de src/ pertenece a una capa, y nada importa archivos sin capa.
      "boundaries/no-unknown-files": "error",
      "boundaries/no-unknown": "error",
      "boundaries/element-types": [
        "error",
        {
          default: "disallow",
          rules: Object.entries(CAPAS).map(([capa, permitidas]) => ({ from: capa, allow: permitidas })),
        },
      ],
      "boundaries/external": [
        "error",
        {
          default: "allow",
          rules: [
            { from: "domain", disallow: ["react", "react-dom", "axios"] }, // ARQ-02
            { from: "ui", disallow: ["axios"] }, // ARQ-04
          ],
        },
      ],
    },
  },
  { files: [`src/domain/**/*.${EXT}`], rules: prohibir([...RED, ...ALMACENAMIENTO], "ARQ-02") },
  { files: [`src/ui/**/*.${EXT}`], rules: prohibir(RED, "ARQ-04") },
);
