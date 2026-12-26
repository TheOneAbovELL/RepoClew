import { say } from "@/lib/say";
import { cx } from "@/lib/cx";

/** The name, set in the interface typeface. A clew is the thread that leads through a maze, so that half leans. */
export function Logo({ className = "text-[1.0625rem]" }: { className?: string }) {
  return <span role="img" aria-label={say("logo.repoclew")} className={cx("leading-none font-semibold tracking-[-0.01em] whitespace-nowrap select-none", className)}>repo<span className="italic">clew</span></span>;
}

/** The "c" of the name on a tile. The tab icon (app/icon.svg) is the same drawing. */
export function Mark({ className = "size-6" }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={cx("shrink-0", className)} aria-hidden="true">
      <rect width="32" height="32" rx="7" fill="var(--text)" />
      <path transform="translate(4 0) skewX(-10)" d="M21.4 10.1A8 8 0 1 0 21.4 21.9" fill="none" stroke="var(--bg)" strokeWidth="4.4" />
    </svg>
  );
}
