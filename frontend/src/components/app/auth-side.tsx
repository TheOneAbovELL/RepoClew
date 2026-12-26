"use client";
import { useRef } from "react";
import { Tether } from "@/components/landing/tether";
import { rich, say } from "@/lib/say";
import { CodeBlock, Inline } from "@/components/ui/code";
import { preview } from "@/lib/preview";

/** What is behind the door: one passage of the sample and what the engine says about one of its lines. Written by the engine, not for this page. */
export function AuthSide() {
  const box = useRef<HTMLElement>(null);
  const file = preview.files[0]!, passage = file.passages.find((p) => p.name === "reserve_stock") ?? file.passages[0]!, line = passage.levels.beginner.lines.find((l) => l.start === 15) ?? passage.levels.beginner.lines[0]!;
  return (
    <aside aria-label={say("auth-side.an-example-from-the-sample-project")} data-theme="dark" className="stage hidden flex-col justify-center overflow-hidden px-14 py-16 text-text lg:flex xl:px-20">
      <figure ref={box} className="relative mx-auto w-full max-w-xl">
        <div className="overflow-hidden rounded-2xl border border-line-strong/40 bg-bg shadow-pop">
          <p className="border-b border-line bg-panel px-4 py-2.5 font-mono text-xs text-muted">{file.path}</p>
          <CodeBlock code={file.content.split("\n").slice(passage.start - 1, passage.end).join("\n")} language={file.language} start={passage.start} marked={{ start: line.start, end: line.end }} className="py-4" />
        </div>
        <figcaption className="mt-9 pl-4"><p data-told className="text-[1.125rem] leading-relaxed"><Inline text={line.text} /></p><p className="mt-2 text-[0.8125rem] text-muted">{rich("auth-side.line-explained-by-static-analysis-without", line.start)}</p></figcaption>
        <Tether box={box} from={`[data-line="${line.start}"]`} to="[data-told]" shape="around" redraw={file.path} />
      </figure>
    </aside>
  );
}
