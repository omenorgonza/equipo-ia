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

export default tseslint.config(
  { ignores: ["dist", "build", "coverage", "node_modules"] },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ["src/**/*.{ts,tsx}"],
    plugins: { "react-hooks": reactHooks, boundaries },
    settings: {
      "import/resolver": { typescript: { alwaysTryTypes: true } },
      "boundaries/include": ["src/**/*"],
      "boundaries/elements": Object.keys(CAPAS).map((capa) => ({
        type: capa,
        pattern: `src/${capa}/**`,
        mode: "full",
      })),
    },
    rules: {
      ...reactHooks.configs.recommended.rules,
      "@typescript-eslint/no-explicit-any": "error",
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
);
