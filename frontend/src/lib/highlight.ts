/** A small tokenizer for short snippets outside the editor. It colours; it does not claim to parse. */
export interface Token { text: string; kind: "" | "k" | "s" | "n" | "c" | "t" }

const HASH = new Set(["python", "ruby", "bash", "powershell", "yaml", "toml", "dockerfile", "r", "terraform", "hcl", "graphql", "env", "ini"]);
const KEYWORDS = new Set(
  ("abstract and as async await begin break case catch class const continue def default defer del do elif else elsif end enum except export extends extern false False final finally fn for foreach from func function global go if impl implements import in instanceof interface is lambda let match mod module mut namespace new nil None nonlocal not null of or override package pass private protected pub public raise readonly record ref rescue return self static struct super switch this throw throws trait true True try type typeof undefined unless until use using val var virtual void when where while with yield " +
    "SELECT FROM WHERE CREATE TABLE PRIMARY KEY NOT NULL REFERENCES INSERT INTO VALUES UPDATE DELETE JOIN ON AND OR DEFAULT UNIQUE FOREIGN INTEGER TEXT WORKDIR COPY RUN CMD EXPOSE ENV ENTRYPOINT").split(" "),
);

export function tokenize(code: string, language: string): Token[] {
  const comment = language === "sql" || language === "lua" ? "--[^\\n]*" : HASH.has(language) ? "#[^\\n]*" : "\\/\\/[^\\n]*|\\/\\*[\\s\\S]*?(?:\\*\\/|$)|<!--[\\s\\S]*?-->";
  const rx = new RegExp(`(${comment})|("""[\\s\\S]*?(?:"""|$)|'''[\\s\\S]*?(?:'''|$)|"(?:\\\\.|[^"\\\\\\n])*"?|'(?:\\\\.|[^'\\\\\\n])*'?|\`(?:\\\\.|[^\`\\\\])*\`?)|(\\b\\d[\\w.]*\\b)|([A-Za-z_$][\\w$]*)`, "g");
  const out: Token[] = [];
  let at = 0;
  if (language === "markdown" || language === "text") return [{ text: code, kind: "" }];
  for (const m of code.matchAll(rx)) {
    if (m.index > at) out.push({ text: code.slice(at, m.index), kind: "" });
    const word = m[4];
    out.push({ text: m[0], kind: m[1] ? "c" : m[2] ? "s" : m[3] ? "n" : word && KEYWORDS.has(word) ? "k" : word && /^[A-Z][a-zA-Z\d]*[a-z]/.test(word) ? "t" : "" });
    at = m.index + m[0].length;
  }
  if (at < code.length) out.push({ text: code.slice(at), kind: "" });
  return out;
}

/** Tokens per line, so that each line can be drawn, numbered and highlighted on its own. */
export function tokenLines(code: string, language: string): Token[][] {
  const lines: Token[][] = [[]];
  for (const t of tokenize(code, language)) {
    t.text.split("\n").forEach((text, i) => {
      if (i) lines.push([]);
      if (text) lines.at(-1)!.push({ text, kind: t.kind });
    });
  }
  return lines;
}
