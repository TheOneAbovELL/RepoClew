"use client";
import { say } from "@/lib/say";
import { Check, Copy } from "lucide-react";
import { Fragment, useMemo, useState, type ReactNode } from "react";
import { cx } from "@/lib/cx";
import { tokenLines } from "@/lib/highlight";
import { pieces } from "@/lib/rich";
import { IconButton } from "./basic";
import { copyText } from "./overlay";

/** Engine text with inline code, bold and references. */
export function Inline({ text, cite }: { text: string; cite?: (id: string) => ReactNode }) {
  return (
    <>
      {pieces(text).map((p, i) => (
        <Fragment key={i}>
          {p.kind === "code" ? <code className="ic">{p.text}</code> : p.kind === "bold" ? <strong className="font-semibold">{p.text}</strong> : p.kind === "cite" ? cite?.(p.id) : p.text}
        </Fragment>
      ))}
    </>
  );
}

/** A short passage of source with line numbers. Long lines scroll inside the block. */
export function CodeBlock({ code, language, start = 1, marked, onLine, className }: { code: string; language: string; start?: number; marked?: { start: number; end: number } | null; onLine?: (line: number) => void; className?: string }) {
  const lines = useMemo(() => tokenLines(code.replace(/\n$/, ""), language), [code, language]);
  return (
    <div className={cx("overflow-x-auto py-2 font-mono text-[0.78125rem] leading-[1.65]", className)} tabIndex={0} role="group" aria-label={say("code.source-code")}>
      <div className="w-max min-w-full">
        {lines.map((tokens, i) => {
          const n = start + i, on = !!marked && n >= marked.start && n <= marked.end;
          const body = (
            <>
              <span className="w-11 shrink-0 pr-3 text-right text-faint select-none">{n}</span>
              <span className="pr-4 whitespace-pre">{tokens.length ? tokens.map((t, k) => <span key={k} className={t.kind && `tok-${t.kind}`}>{t.text}</span>) : " "}</span>
            </>
          );
          const cls = cx("flex w-full text-left", on && "bg-marker-wash shadow-[inset_2px_0_0_var(--marker-text)]");
          return onLine ? <button key={n} type="button" data-testid="landing-preview-line" data-line={n} aria-pressed={on} className={cx(cls, !on && "hover:bg-hover", "focus-visible:-outline-offset-2")} onClick={() => onLine(n)}>{body}</button> : <div key={n} data-line={n} className={cls}>{body}</div>;
        })}
      </div>
    </div>
  );
}

export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [done, setDone] = useState(false);
  return (
    <IconButton label={done ? say("code.copied") : label} onClick={async () => {
      if (!(await copyText(text))) return;
      setDone(true);
      setTimeout(() => setDone(false), 1500);
    }}>
      {done ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
    </IconButton>
  );
}
