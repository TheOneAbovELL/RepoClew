"use client";
import { say } from "@/lib/say";
import { Fragment, useState } from "react";
import { Button } from "@/components/ui/basic";
import { cx } from "@/lib/cx";
import { preview } from "@/lib/preview";
import type { Support } from "@/lib/types";

const COLUMNS: [string, string][] = [["ast", "Syntax"], ["symbols", "Symbols"], ["definitions", "Definitions"], ["dependencies", "Imports"], ["calls", "Calls"], ["frameworks", "Frameworks"], ["explanations", "Explanations"]];
const MARK: Record<Support, string> = { full: "border-text bg-text", partial: "border-text bg-[linear-gradient(90deg,var(--text)_50%,transparent_50%)]", none: "border-line-strong", na: "h-px! rounded-none! border-0 bg-line-strong" };

const FIRST = 13;
export function LanguageTable() {
  const every = preview.languages.languages, [open, setOpen] = useState(false), languages = open ? every : every.slice(0, FIRST), groups = [...new Set(languages.map((l) => l.group))];
  return (
    <div>
      <p className="mb-4 flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted">{([["full", "Supported"], ["partial", say("languages.partly-some-cases-are-missed-or")], ["none", say("languages.not-supported-yet")], ["na", say("languages.does-not-apply-to-this-language")]] as const).map(([s, t]) => <span key={s} className="flex items-center gap-1.5"><span aria-hidden className={cx("size-2.5 rounded-full border", MARK[s])} />{t}</span>)}</p>
      <div className="sheet overflow-x-auto!" tabIndex={0} role="group" aria-label={say("languages.language-support")}>
        <table data-testid="language-table" className="w-full min-w-[46rem] text-[0.8125rem]">
          <thead><tr className="text-left text-xs text-muted"><th className="sticky left-0 bg-bg py-3 pr-4 pl-5 font-medium">{say("languages.language")}</th>{COLUMNS.map(([id, t]) => <th key={id} className="px-2 text-center font-medium">{t}</th>)}<th className="pl-4 font-medium">{say("languages.limits-and-extras")}</th></tr></thead>
          <tbody>{groups.map((g) => <Fragment key={g}><tr><th colSpan={9} scope="colgroup" className="border-t border-line bg-panel py-1.5 pl-5 text-left text-xs font-medium text-faint">{g}</th></tr>{languages.filter((l) => l.group === g).map((l) => <tr key={l.id} className="border-t border-line"><th scope="row" className="sticky left-0 bg-bg py-2 pr-4 pl-5 text-left font-medium">{l.name}</th>{COLUMNS.map(([id]) => { const s = l.capabilities[id] ?? "none"; return <td key={id} className="px-2 text-center"><span role="img" aria-label={{ full: "Supported", partial: "Partly", none: say("languages.not-supported-yet"), na: say("languages.does-not-apply") }[s]} className={cx("inline-block size-2.5 rounded-full border align-middle", MARK[s])} /></td>; })}<td className="py-2 pr-5 pl-4 text-xs text-muted">{l.notes}</td></tr>)}</Fragment>)}</tbody>
        </table>
      </div>
      {every.length > FIRST && <Button className="mt-4" aria-expanded={open} data-testid="language-more" onClick={() => setOpen(!open)}>{open ? say("languages.show-fewer") : say("languages.show-all-languages", every.length)}</Button>}
    </div>
  );
}
