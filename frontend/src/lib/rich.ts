/** Inline text from the engine: `code`, **bold** and [E1] references. Never HTML. */
export type Piece = { kind: "text" | "code" | "bold"; text: string } | { kind: "cite"; id: string };

const PATTERN = /(`+)(.+?)\1|\*\*(.+?)\*\*|\[(E\d+)\]/g;

export function pieces(text: string): Piece[] {
  const out: Piece[] = [];
  let at = 0;
  for (const m of text.matchAll(PATTERN)) {
    if (m.index > at) out.push({ kind: "text", text: text.slice(at, m.index) });
    if (m[2] !== undefined) out.push({ kind: "code", text: m[2].trim() || m[2] });
    else if (m[3] !== undefined) out.push({ kind: "bold", text: m[3] });
    else out.push({ kind: "cite", id: m[4]! });
    at = m.index + m[0].length;
  }
  if (at < text.length) out.push({ kind: "text", text: text.slice(at) });
  return out;
}

/**
 * Turn [E1] markers into Markdown links that the renderer recognises. Markers inside code stay as
 * they are, and markers without evidence are dropped, so nothing links to code that was not cited.
 */
export function linkCitations(markdown: string, known: ReadonlySet<string>): string {
  return markdown
    .split(/(```[\s\S]*?(?:```|$)|`[^`\n]*`)/)
    .map((part, i) => (i % 2 ? part : part.replace(/[ \t]?\[(E\d+)\](?!\()/g, (_, id: string) => (known.has(id) ? ` [${id}](#cite-${id})` : ""))))
    .join("");
}

/** A relative link inside a generated document, such as `src/a%20b.py#L3-L9`. */
export function parseCodeLink(href: string): { path: string; start: number; end: number } | null {
  if (!href || /^([a-z][\w+.-]*:|\/\/|#|\/)/i.test(href)) return null;
  const [raw = "", hash = ""] = href.split("#");
  const m = /^L(\d+)(?:-L?(\d+))?$/.exec(hash);
  if (hash && !m) return null;
  let path: string;
  try {
    path = decodeURIComponent(raw);
  } catch {
    return null;
  }
  if (path.split("/").includes("..")) return null;
  const start = m ? Number(m[1]) : 0;
  return { path, start, end: m?.[2] ? Number(m[2]) : start };
}
