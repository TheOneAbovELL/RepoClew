import next from "eslint-config-next";
import ts from "eslint-config-next/typescript";

const config = [
  { ignores: ["out*/**", ".next/**", "public/**", "next-env.d.ts"] },
  ...next,
  ...ts,
  { rules: { "@typescript-eslint/no-explicit-any": "error", "@typescript-eslint/no-unused-vars": ["error", { argsIgnorePattern: "^_" }] } },
];
export default config;
