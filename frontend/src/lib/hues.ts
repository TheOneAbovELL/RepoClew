/** Quiet colours that help to tell languages and kinds of symbols apart. The name or shape beside them always says the same. */
export type Hue = "blue" | "teal" | "green" | "violet" | "rose" | "orange" | "slate";
export const hueVar = (h: Hue) => `var(--hue-${h})`;

/** Share of the colour in a glyph; that of its ground is `--tile`, which differs between the themes. The letters lean towards the text colour, because they are tiny and also stand on marked rows. */
export const GLYPH = { letters: 0.3 } as const;

const HUES: Hue[] = ["blue", "teal", "violet", "orange", "green", "rose", "slate"];
const LANGUAGE: Record<string, Hue> = {
  python: "blue", typescript: "teal", tsx: "teal", javascript: "orange", jsx: "orange", vue: "green", svelte: "orange", html: "orange", css: "rose", scss: "rose", sql: "violet", prisma: "violet", graphql: "rose",
  java: "orange", kotlin: "violet", scala: "rose", go: "teal", rust: "orange", ruby: "rose", php: "violet", csharp: "green", c: "blue", cpp: "blue", swift: "orange", dart: "teal", lua: "blue", r: "blue", elixir: "violet", solidity: "slate", astro: "rose",
  bash: "green", powershell: "blue", dockerfile: "blue", terraform: "violet", hcl: "violet",
};
export const hueOf = (language: string): Hue => LANGUAGE[language] ?? "slate";

/** One colour per language of a list. Languages that share a colour get another free one, so that no two parts of a bar look the same. */
export function huesOf(languages: readonly string[]): Hue[] {
  const used = new Set<Hue>();
  return languages.map((l) => {
    const own = hueOf(l), hue = used.has(own) ? (HUES.find((h) => !used.has(h)) ?? "slate") : own;
    used.add(hue);
    return hue;
  });
}

const BY_ENDING: Record<string, string> = {
  py: "python", pyi: "python", ts: "typescript", mts: "typescript", cts: "typescript", tsx: "tsx", js: "javascript", mjs: "javascript", cjs: "javascript", jsx: "jsx", cs: "csharp", cc: "cpp", cxx: "cpp", cpp: "cpp", hpp: "cpp", h: "c", c: "c", rs: "rust", kt: "kotlin", kts: "kotlin",
  rb: "ruby", ps1: "powershell", sh: "bash", md: "markdown", mdx: "markdown", txt: "text", tf: "terraform", gql: "graphql", graphql: "graphql", swift: "swift", scala: "scala", go: "go", java: "java", php: "php", sql: "sql", css: "css", scss: "scss", html: "html", vue: "vue", svelte: "svelte", yml: "yaml", yaml: "yaml", json: "json", toml: "toml", xml: "xml", dart: "dart", lua: "lua", r: "r", ex: "elixir", exs: "elixir", sol: "solidity", astro: "astro", ipynb: "python", prisma: "prisma",
};
/** The language that a file name points to. Only for the picture beside the name: the engine decides what a file is. */
export function languageOfPath(path: string): string {
  const name = path.slice(path.lastIndexOf("/") + 1).toLowerCase();
  if (/^dockerfile\b/.test(name)) return "dockerfile";
  return BY_ENDING[name.slice(name.lastIndexOf(".") + 1)] ?? "";
}

const SHORT: Record<string, string> = { python: "py", typescript: "ts", tsx: "tx", javascript: "js", jsx: "jx", csharp: "c#", cpp: "c+", rust: "rs", kotlin: "kt", ruby: "rb", powershell: "ps", bash: "sh", markdown: "md", dockerfile: "dk", terraform: "tf", graphql: "gq", swift: "sw", scala: "sc", html: "<>", css: "#", scss: "#", sql: "sq", json: "{}", yaml: "ym", toml: "tm", java: "ja", php: "ph", text: "tt", go: "go", prisma: "pr", vue: "vu", svelte: "sv", dart: "da", elixir: "ex", solidity: "sl", astro: "as" };
/** Two letters at most. */
export const shortOf = (language: string) => SHORT[language] ?? language.slice(0, 2);
