import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  // Only lib/supabase.ts may import Supabase. It gives out the auth part
  // only, so features cannot read the database past the backend API
  // (API_DESIGN §2.1, MEMORY D-145).
  {
    ignores: ["lib/supabase.ts"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              group: ["@supabase/*"],
              message:
                "Import the auth client from '@/lib/supabase'; all other data goes through '@/lib/api'.",
            },
          ],
        },
      ],
    },
  },
  // Only lib/class-name-merge.ts may import the cn package: it teaches cn
  // the Design System tokens. A separate rule, so the Supabase block above
  // keeps its no-restricted-imports options (flat config would replace them).
  {
    ignores: ["lib/class-name-merge.ts"],
    rules: {
      "no-restricted-syntax": [
        "error",
        {
          selector: "ImportDeclaration[source.value=/^cn(\\/.*)?$/]",
          message:
            "Import cn from @/lib/class-name-merge " +
            "(it knows the Design System tokens).",
        },
      ],
    },
  },
  // Override default ignores of eslint-config-next.
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    "out/**",
    "build/**",
    "next-env.d.ts",
    // Generated coverage report of Vitest.
    "coverage/**",
    // Generated Playwright results and HTML report.
    "test-results/**",
    "playwright-report/**",
    // Generated API types; never edited by hand (RULES §5, MEMORY D-144).
    "lib/api/schema.d.ts",
  ]),
]);

export default eslintConfig;
