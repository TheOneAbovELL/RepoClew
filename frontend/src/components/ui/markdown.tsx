"use client";
import { say } from "@/lib/say";
import { memo, useMemo } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { Cite } from "@/components/workspace/shared";
import { cx } from "@/lib/cx";
import { linkCitations, parseCodeLink } from "@/lib/rich";
import type { Citation } from "@/lib/types";

const NONE: Citation[] = [];

/** Markdown without raw HTML or images. Links lead to code in this repository, or are shown as text. */
export const Markdown = memo(function Markdown({ text, citations = NONE, onOpen, small }: { text: string; citations?: Citation[]; onOpen: (path: string, start?: number, end?: number) => void; small?: boolean }) {
  const byId = useMemo(() => new Map(citations.map((c) => [c.id, c])), [citations]);
  const source = useMemo(() => linkCitations(text, new Set(byId.keys())), [text, byId]);
  const components: Components = useMemo(() => ({
    a({ href = "", children }) {
      const cite = href.startsWith("#cite-") ? byId.get(href.slice(6)) : undefined;
      if (cite) return <Cite c={cite} short />;
      const code = parseCodeLink(href);
      if (code) return <a href={`#${code.path}`} onClick={(e) => { e.preventDefault(); onOpen(code.path, code.start, code.end); }}>{children}</a>;
      return <span title={href}>{children}</span>;
    },
    code({ children, className }) { return className || String(children).includes("\n") ? <code>{children}</code> : <code className="ic">{children}</code>; },
    pre({ children }) { return <pre tabIndex={0}>{children}</pre>; },
    table({ children }) { return <div className="overflow-x-auto" tabIndex={0} role="group" aria-label={say("markdown.table")}><table>{children}</table></div>; },
    img: () => null,
  }), [byId, onOpen]);
  return <div className={cx("prose-doc", small && "prose-small")}><ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml components={components}>{source}</ReactMarkdown></div>;
});
