"use client";
import { say, word } from "@/lib/say";
import { AlertTriangle, Check, CircleHelp, Loader2, Search, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { Tooltip as T } from "radix-ui";
import { forwardRef, useId, type ButtonHTMLAttributes, type ComponentProps, type InputHTMLAttributes, type ReactNode } from "react";
import { message } from "@/lib/api";
import { cx } from "@/lib/cx";
import type { Certainty, Level } from "@/lib/types";

type Variant = "primary" | "secondary" | "ghost" | "danger";
type Size = "sm" | "md" | "lg";
/** A button is filled and its label is a verb. Information never looks like one: no border, no fill, no pill. */
export const buttonClass = (variant: Variant = "secondary", size: Size = "md", extra?: string) =>
  cx(
    "inline-flex shrink-0 items-center justify-center whitespace-nowrap rounded-md font-medium transition-colors duration-150 [&_svg]:shrink-0",
    { sm: "h-8 gap-1.5 px-2.5 text-xs", md: "h-8 gap-2 px-3 text-[0.8125rem]", lg: "h-8 gap-2 px-4 text-sm" }[size],
    {
      primary: "bg-primary font-semibold text-on-primary enabled:hover:bg-primary-hover [a&]:hover:bg-primary-hover disabled:aria-busy:opacity-70 disabled:not-aria-busy:bg-control disabled:not-aria-busy:text-faint",
      secondary: "border border-line bg-control text-text enabled:hover:bg-control-hover [a&]:hover:bg-control-hover disabled:opacity-50",
      ghost: "text-muted enabled:hover:bg-hover enabled:hover:text-text disabled:opacity-50 [a&]:hover:bg-hover [a&]:hover:text-text",
      danger: "border border-line bg-control text-danger enabled:hover:border-danger enabled:hover:bg-danger-wash disabled:opacity-50",
    }[variant],
    extra,
  );

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: Size; busy?: boolean };
export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button({ variant, size, busy, className, children, disabled, type = "button", ...rest }, ref) {
  return (
    <button ref={ref} type={type} disabled={disabled || busy} aria-busy={busy || undefined} className={buttonClass(variant, size, className)} {...rest}>
      {busy && <Loader2 className="size-3.5 animate-spin" aria-hidden />}
      {children}
    </button>
  );
});

export function ButtonLink({ variant, size, className, ...rest }: ComponentProps<typeof Link> & { variant?: Variant; size?: Size }) {
  return <Link className={buttonClass(variant, size, className)} {...rest} />;
}

export function Tip({ label, keys, side = "bottom", children }: { label: ReactNode; keys?: string; side?: "top" | "bottom" | "left" | "right"; children: ReactNode }) {
  return (
    <T.Root>
      <T.Trigger asChild>{children}</T.Trigger>
      <T.Portal>
        <T.Content side={side} sideOffset={6} collisionPadding={8} className="z-50 flex max-w-72 animate-fade items-center gap-2 rounded-md bg-raised px-2.5 py-1.5 text-xs text-text shadow-pop">
          {label}
          {keys && <Keys combo={keys} />}
        </T.Content>
      </T.Portal>
    </T.Root>
  );
}

type IconButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { label: string; keys?: string; side?: "top" | "bottom" | "left" | "right"; active?: boolean };
export const IconButton = forwardRef<HTMLButtonElement, IconButtonProps>(function IconButton({ label, keys, side, active, className, children, ...rest }, ref) {
  return (
    <Tip label={label} keys={keys} side={side}>
      <button ref={ref} type="button" aria-label={label} aria-pressed={active}
        className={cx("inline-flex size-7 shrink-0 items-center justify-center rounded-md transition-[background-color,color,transform] duration-150 enabled:hover:bg-hover enabled:hover:text-text enabled:active:scale-93 disabled:opacity-40", active ? "bg-hover text-text" : "text-muted", className)} {...rest}>
        {children}
      </button>
    </Tip>
  );
});

/** An icon that leads to another page. */
export function IconLink({ label, className, ...rest }: ComponentProps<typeof Link> & { label: string }) {
  return <Tip label={label}><Link aria-label={label} className={cx("inline-flex size-8 shrink-0 items-center justify-center rounded-md text-muted transition-colors duration-150 hover:bg-hover hover:text-text", className)} {...rest} /></Tip>;
}

const isMac = () => typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.userAgent);
/** `mod+K` is drawn as ⌘K on a Mac and Ctrl K elsewhere. */
export function Keys({ combo, className }: { combo: string; className?: string }) {
  const names: Record<string, string> = isMac() ? { mod: "⌘", shift: "⇧", alt: "⌥", enter: "↵" } : { mod: "Ctrl", shift: "Shift", alt: "Alt", enter: "Enter" };
  return (
    <span className={cx("inline-flex gap-0.5", className)} suppressHydrationWarning>
      {combo.split("+").map((k) => (
        <kbd key={k} suppressHydrationWarning className="min-w-4 text-center text-2xs font-medium text-muted">{names[k] ?? k}</kbd>
      ))}
    </span>
  );
}

export function Field({ label, hint, error, children, htmlFor }: { label: string; hint?: ReactNode; error?: string; children: ReactNode; htmlFor: string }) {
  return (
    <div className="grid gap-1.5">
      <label htmlFor={htmlFor} className="text-[0.8125rem] font-medium">{label}</label>
      {children}
      {error ? <p id={`${htmlFor}-note`} className="text-xs text-danger">{error}</p> : hint && <p id={`${htmlFor}-note`} className="text-xs text-muted">{hint}</p>}
    </div>
  );
}
/** Without a size. Two heights in one list of classes do not add up: the larger one wins, whatever the order. */
const fieldBase = "w-full min-w-0 rounded-md border border-line-strong/60 bg-bg text-text transition-[border-color,box-shadow] duration-150 placeholder:text-faint hover:border-line-strong focus-visible:border-marker-text focus-visible:shadow-[0_0_0_3px_var(--marker-wash)] focus-visible:outline-1 focus-visible:outline-offset-0";
export const inputClass = cx(fieldBase, "h-9 px-3 text-sm");
export const smallInputClass = cx(fieldBase, "h-8 px-2.5 text-[0.8125rem]");
export const textareaClass = cx(fieldBase, "resize-y px-3 py-2 text-[0.8125rem]");
export const selectClass = cx(inputClass, "picker cursor-pointer pr-9");
export const smallSelectClass = cx(smallInputClass, "picker cursor-pointer pr-9");
export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function Input({ className, ...rest }, ref) {
  return <input ref={ref} className={cx(inputClass, className)} aria-describedby={rest.id ? `${rest.id}-note` : undefined} {...rest} />;
});

/** A field to look something up, with a magnifying glass in it. */
export function SearchInput({ className, ...rest }: InputHTMLAttributes<HTMLInputElement>) {
  return <span className="relative block min-w-0 flex-1"><Search aria-hidden className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-faint" /><input type="search" className={cx(fieldBase, "h-8 pr-2 pl-8 text-[0.8125rem]", className)} {...rest} /></span>;
}

export const Skeleton = ({ className }: { className?: string }) => <div aria-hidden className={cx("animate-pulse-soft rounded-sm bg-hover", className)} />;
export function SkeletonText({ lines = 4 }: { lines?: number }) {
  return (
    <div role="status" className="grid gap-2.5" aria-label={say("basic.loading")}>
      {Array.from({ length: lines }, (_, i) => <Skeleton key={i} className={cx("h-3", ["w-full", "w-11/12", "w-4/5", "w-2/3"][i % 4])} />)}
    </div>
  );
}

export function ErrorState({ error, onRetry, title = say("basic.this-could-not-be-loaded"), className }: { error: unknown; onRetry?: () => void; title?: string; className?: string }) {
  return (
    <div role="alert" data-testid="error-state" className={cx("flex items-start gap-3 rounded-lg border border-danger/30 bg-danger-wash p-4", className)}>
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-danger" aria-hidden />
      <div className="min-w-0">
        <p className="font-medium">{title}</p>
        <p className="mt-0.5 text-[0.8125rem] text-muted">{message(error)}</p>
        {onRetry && <Button size="sm" className="mt-3" onClick={onRetry} data-testid="error-retry">{say("basic.try-again")}</Button>}
      </div>
    </div>
  );
}

export function Empty({ title, children, action, className, icon: Icon }: { title: string; children?: ReactNode; action?: ReactNode; className?: string; icon?: LucideIcon }) {
  return (
    <div data-testid="empty-state" className={cx("py-6", className)}>
      {Icon && <Icon aria-hidden className="mb-3 size-5 text-muted" />}
      <p className="text-base font-semibold">{title}</p>
      {children && <div className="mt-1 max-w-prose text-[0.8125rem] text-muted">{children}</div>}
      {action && <div className="mt-4 flex flex-wrap gap-2">{action}</div>}
    </div>
  );
}

/** The stroke that says how sure a relationship is, wherever it is drawn. */
export const Stroke = ({ dashed }: { dashed?: boolean }) => <svg width="16" height="6" aria-hidden className="shrink-0"><line x1="0" x2="16" y1="3" y2="3" stroke="currentColor" strokeWidth="1.5" strokeDasharray={dashed ? "3 2.5" : undefined} /></svg>;

/**
 * Solid when resolved from the source, dashed when it is a best guess. Used the same way in lists and diagrams.
 * `quiet` is for places with a `Legend`: only the exception is written there, and "verified" is left to screen readers.
 */
export function Sure({ certainty, provenance, quiet, className }: { certainty: Certainty; provenance?: string; quiet?: boolean; className?: string }) {
  const verified = certainty === "verified";
  if (quiet && verified) return <span className="relative"><span className="sr-only">{word(certainty)}</span></span>; // The outer span keeps the hidden word inside its scroll area.
  return (
    <Tip label={<span><b className="font-semibold">{verified ? say("basic.verified") : say("basic.inferred")}</b>{provenance ? `: ${provenance}` : verified ? say("basic.resolved-in-the-source") : say("basic.a-likely-match-not-proven")}</span>}>
      <span tabIndex={0} className={cx("inline-flex items-center gap-1 rounded-sm text-2xs text-muted", quiet && "italic", className)}>
        <Stroke dashed={!verified} />
        {word(certainty)}
      </span>
    </Tip>
  );
}

/** What the two strokes mean, said once for a view. */
export function Legend({ className }: { className?: string }) {
  return (
    <p data-testid="legend" className={cx("flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted", className)}>
      <span className="inline-flex items-center gap-1.5"><Stroke />{say("basic.verified")}{say("basic.resolved-in-the-source")}</span>
      <span className="inline-flex items-center gap-1.5"><Stroke dashed />{say("basic.inferred")}{say("basic.a-likely-match-not-proven")}</span>
    </p>
  );
}

export function Help({ children }: { children: ReactNode }) {
  return (
    <Tip label={children}>
      <button type="button" aria-label={say("basic.what-does-this-mean")} className="text-faint hover:text-text"><CircleHelp className="size-3.5" /></button>
    </Tip>
  );
}

/** A choice of a few: one trough, and the chosen part is marked like everything else that is chosen. */
export const segments = "rounded-md border border-line bg-control p-0.5";
export const segment = (on: boolean) => cx("rounded-sm transition-colors duration-150", on ? "bg-raised font-medium text-text shadow-[0_0_0_1px_var(--border)]" : "text-muted hover:text-text");
/** The same choice where there is no room for a trough. */
export const pill = (on: boolean) => cx("rounded-md px-2.5 py-1 text-xs transition-colors duration-150", on ? "selected font-medium text-text" : "text-muted hover:bg-hover hover:text-text");

export const LEVELS: { id: Level; name: string; hint: string }[] = [
  { id: "beginner", name: "New", hint: say("basic.new-to-code-everyday-words-what") },
  { id: "learner", name: "Learning", hint: say("basic.learning-to-program-the-ideas-in") },
  { id: "intermediate", name: "Working", hint: say("basic.programs-but-not-here-flow-data") },
  { id: "advanced", name: "Senior", hint: say("basic.experienced-engineer-side-effects-cost-security") },
  { id: "deep", name: "Expert", hint: say("basic.about-to-change-or-judge-it") },
];
/** `explain` says in one line who the chosen level is written for: the five names alone do not tell a newcomer which one is theirs.
    Where room is short it is "unseen": read out, and shown when a level is pointed at. */
export function LevelPicker({ value, onChange, testid = "level", className, explain = true }: { value: Level; onChange: (l: Level) => void; testid?: string; className?: string; explain?: boolean | "unseen" }) {
  const about = useId(), chosen = LEVELS.find((l) => l.id === value);
  const picker = (
    <div role="radiogroup" aria-label={say("basic.explanation-level")} aria-describedby={explain ? about : undefined} className={cx(segments, "flex", !explain && className)}
      onKeyDown={(e) => {
        const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
        if (!step) return;
        e.preventDefault();
        const i = (LEVELS.findIndex((l) => l.id === value) + step + LEVELS.length) % LEVELS.length;
        onChange(LEVELS[i]!.id);
        (e.currentTarget.children[i] as HTMLElement).focus();
      }}>
      {LEVELS.map((l) => (
        <button key={l.id} type="button" role="radio" aria-checked={value === l.id} tabIndex={value === l.id ? 0 : -1} title={l.hint} data-testid={`${testid}-${l.id}`} onClick={() => onChange(l.id)}
          className={cx("flex-1 px-2 py-1 text-xs", segment(value === l.id))}>
          {l.name}
        </button>
      ))}
    </div>
  );
  if (!explain) return picker;
  return <div className={cx("min-w-0", className)}>{picker}<p id={about} className={explain === "unseen" ? "sr-only" : "mt-1.5 text-xs leading-snug text-muted"}>{chosen?.hint}</p></div>;
}

export function Switch({ checked, onChange, label, testid, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; testid?: string; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} data-testid={testid} onClick={() => onChange(!checked)}
      className={cx("relative inline-flex h-5 w-9 shrink-0 items-center rounded-full border transition-colors duration-200 disabled:opacity-50", checked ? "border-accent bg-accent" : "border-line-strong bg-hover")}>
      <span className={cx("flex size-3.5 items-center justify-center rounded-full transition-transform duration-200 ease-settle", checked ? "translate-x-[1.1rem] bg-bg" : "translate-x-0.5 bg-line-strong")}>{checked && <Check className="size-2.5 text-accent" strokeWidth={3} />}</span>
    </button>
  );
}
