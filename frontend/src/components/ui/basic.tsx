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
export const buttonClass = (variant: Variant = "secondary", size: Size = "md", extra?: string) =>
  cx(
    "inline-flex shrink-0 items-center justify-center whitespace-nowrap font-medium transition-[background-color,border-color,color,box-shadow,transform] duration-150 enabled:active:translate-y-px [a&]:active:translate-y-px [&_svg]:shrink-0",
    { sm: "h-7.5 gap-1.5 rounded-md px-2.5 text-xs", md: "h-9 gap-2 rounded-lg px-3.5 text-[0.8125rem]", lg: "h-12 gap-2 rounded-xl px-6 text-[1rem]" }[size],
    {
      primary: "bg-primary font-semibold text-on-primary shadow-primary enabled:active:translate-y-0.5 enabled:active:shadow-none [a&]:active:translate-y-0.5 [a&]:active:shadow-none enabled:hover:bg-primary-hover disabled:aria-busy:opacity-70 disabled:not-aria-busy:bg-hover disabled:not-aria-busy:text-faint disabled:not-aria-busy:shadow-none [a&]:hover:bg-primary-hover",
      secondary: "border border-line-strong/45 bg-raised text-text shadow-key enabled:hover:border-line-strong enabled:hover:bg-hover disabled:opacity-50 [a&]:hover:border-line-strong [a&]:hover:bg-hover",
      ghost: "text-muted enabled:hover:bg-hover enabled:hover:text-text disabled:opacity-50 [a&]:hover:bg-hover [a&]:hover:text-text",
      danger: "border border-danger/45 bg-danger-wash text-danger enabled:hover:border-danger enabled:hover:bg-danger/15 disabled:opacity-50",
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
        <kbd key={k} suppressHydrationWarning className="min-w-5 rounded-[4px] border border-line bg-panel px-1 text-center text-2xs font-medium text-muted shadow-key">{names[k] ?? k}</kbd>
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

/** A loose end of thread, leading out of whatever it stands beside and ending in a knot. */
export function LooseEnd({ className }: { className?: string }) {
  return <svg viewBox="0 0 76 26" fill="none" aria-hidden="true" className={cx("h-6.5 w-19 shrink-0 text-thread", className)}><path d="M0 13c9 0 12-9 22-8s6 15 16 14 7-13 17-12 6 9 14 9" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" /><circle cx="71.5" cy="16" r="3" fill="currentColor" /></svg>;
}

export function Empty({ title, children, action, className, icon: Icon }: { title: string; children?: ReactNode; action?: ReactNode; className?: string; icon?: LucideIcon }) {
  return (
    <div data-testid="empty-state" className={cx("py-6", className)}>
      {Icon && <span aria-hidden className="mb-4 flex items-center"><span className="inline-flex size-11 items-center justify-center rounded-xl border border-line bg-raised text-accent shadow-key"><Icon className="size-5" /></span><LooseEnd /></span>}
      <p className="font-display text-[1.0625rem] font-semibold">{title}</p>
      {children && <div className="mt-1 max-w-prose text-[0.8125rem] text-muted">{children}</div>}
      {action && <div className="mt-4 flex flex-wrap gap-2">{action}</div>}
    </div>
  );
}

/** Solid when resolved from the source, dashed when it is a best guess. Used the same way in lists and diagrams. */
export function Sure({ certainty, provenance, className }: { certainty: Certainty; provenance?: string; className?: string }) {
  const verified = certainty === "verified";
  return (
    <Tip label={<span><b className="font-semibold">{verified ? say("basic.verified") : say("basic.inferred")}</b>{provenance ? `: ${provenance}` : verified ? say("basic.resolved-in-the-source") : say("basic.a-likely-match-not-proven")}</span>}>
      <span tabIndex={0} className={cx("inline-flex items-center gap-1 rounded-sm text-2xs text-muted", className)}>
        <svg width="16" height="6" aria-hidden><line x1="0" x2="16" y1="3" y2="3" stroke="currentColor" strokeWidth="1.5" strokeDasharray={verified ? undefined : "3 2.5"} /></svg>
        {word(certainty)}
      </span>
    </Tip>
  );
}

export function Help({ children }: { children: ReactNode }) {
  return (
    <Tip label={children}>
      <button type="button" aria-label={say("basic.what-does-this-mean")} className="text-faint hover:text-text"><CircleHelp className="size-3.5" /></button>
    </Tip>
  );
}

/** A choice of a few: one trough, and the chosen part lies raised in it. */
export const segments = "rounded-lg border border-line bg-hover/60 p-0.75 dark:bg-canvas";
export const segment = (on: boolean) => cx("rounded-md transition-[background-color,color,box-shadow] duration-150", on ? "bg-raised font-medium text-text shadow-[0_0_0_1px_var(--border),var(--lift-key)]" : "text-muted hover:text-text");
/** The same choice where there is no room for a trough. */
export const pill = (on: boolean) => cx("rounded-full border px-2.5 py-0.5 text-xs transition-colors duration-150", on ? "border-line-strong/60 bg-raised font-medium text-text shadow-key" : "border-transparent text-muted hover:bg-hover hover:text-text");

export const LEVELS: { id: Level; name: string; hint: string }[] = [
  { id: "beginner", name: "New", hint: say("basic.new-to-code-everyday-words-what") },
  { id: "learner", name: "Learning", hint: say("basic.learning-to-program-the-ideas-in") },
  { id: "intermediate", name: "Working", hint: say("basic.programs-but-not-here-flow-data") },
  { id: "advanced", name: "Senior", hint: say("basic.experienced-engineer-side-effects-cost-security") },
  { id: "deep", name: "Expert", hint: say("basic.about-to-change-or-judge-it") },
];
/** `explain` says in one line who the chosen level is written for: the five names alone do not tell a newcomer which one is theirs. */
export function LevelPicker({ value, onChange, testid = "level", className, explain = true }: { value: Level; onChange: (l: Level) => void; testid?: string; className?: string; explain?: boolean }) {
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
  return <div className={cx("min-w-0", className)}>{picker}<p id={about} className="mt-1.5 text-xs leading-snug text-muted">{chosen?.hint}</p></div>;
}

export function Switch({ checked, onChange, label, testid, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; testid?: string; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} data-testid={testid} onClick={() => onChange(!checked)}
      className={cx("relative inline-flex h-5 w-9 shrink-0 items-center rounded-full border transition-colors duration-200 disabled:opacity-50", checked ? "border-primary bg-primary" : "border-line-strong bg-hover")}>
      <span className={cx("flex size-3.5 items-center justify-center rounded-full shadow-key transition-transform duration-200 ease-settle", checked ? "translate-x-[1.1rem] bg-on-primary" : "translate-x-0.5 bg-line-strong")}>{checked && <Check className="size-2.5 text-primary" strokeWidth={3} />}</span>
    </button>
  );
}
