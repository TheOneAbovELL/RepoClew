"use client";
import { say } from "@/lib/say";
import { useSyncExternalStore } from "react";

/** The parts of the overview, in the order in which they stand on the page. */
const PARTS = [["repo-system", say("jump.how-it-fits")], ["discover", say("jump.where-to-start")], ["repo-flows", say("jump.what-it-does")], ["repo-lifecycle", say("jump.how-it-starts")], ["repo-modules", say("jump.how-it-is-divided")], ["repo-observations", say("jump.worth-knowing")], ["repo-key-files", say("jump.key-files")]] as const;

const part = (id: string) => document.querySelector(`[data-testid="${id}"]`);
const watch = (changed: () => void) => { const seen = new MutationObserver(changed); seen.observe(document.body, { childList: true, subtree: true }); return () => seen.disconnect(); };
const present = () => PARTS.filter(([id]) => part(id)).map(([id]) => id).join(" ");

/** A way to the parts of a long page. Only the parts that are on it are named: most of them arrive after the page. */
export function Jump() {
  const found = useSyncExternalStore(watch, present, () => "").split(" "), shown = PARTS.filter(([id]) => found.includes(id));
  if (shown.length < 3) return null;
  const go = (id: string) => part(id)?.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  return (
    <nav aria-label={say("jump.on-this-page")} className="sticky top-12 z-10 -mx-2 mb-7 flex gap-0.5 overflow-x-auto border-b border-line bg-canvas px-2 py-2 [scrollbar-width:none] max-md:hidden">
      {shown.map(([id, label]) => <button key={id} type="button" onClick={() => go(id)} className="shrink-0 rounded-md px-2.5 py-1 text-[0.8125rem] text-muted transition-colors hover:bg-hover hover:text-text">{label}</button>)}
    </nav>
  );
}
