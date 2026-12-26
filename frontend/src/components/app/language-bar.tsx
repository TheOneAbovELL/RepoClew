import { hueVar, huesOf } from "@/lib/hues";
import type { LanguageShare } from "@/lib/types";

/** The colours of the first languages of a list, in its order. */
export const colours = (languages: LanguageShare[]) => huesOf(languages.map((l) => l.id)).map(hueVar);

export function LanguageBar({ languages, className = "h-1.5" }: { languages: LanguageShare[]; className?: string }) {
  if (!languages.length) return null;
  const shown = languages.filter((l) => l.share > 0).slice(0, 6), colour = colours(shown);
  return (
    <div className={`flex gap-0.5 overflow-hidden rounded-full ${className}`} role="img" aria-label={shown.map((l) => `${l.name} ${Math.round(l.share * 100)}%`).join(", ")}>
      {shown.map((l, i) => <div key={l.id} style={{ width: `${l.share * 100}%`, minWidth: 3, background: colour[i] }} />)}
    </div>
  );
}
