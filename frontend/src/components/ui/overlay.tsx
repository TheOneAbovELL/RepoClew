"use client";
import { say } from "@/lib/say";
import { CircleCheck, Info, TriangleAlert, X } from "lucide-react";
import { ContextMenu as C, Dialog as D, DropdownMenu as M } from "radix-ui";
import { useRef, useState, type ReactNode } from "react";
import { create } from "zustand";
import { message } from "@/lib/api";
import { cx } from "@/lib/cx";
import { Button, Field, Input, Keys } from "./basic";

/** Starts in the first field, and gives the focus back on closing. Radix does that only for a trigger of its own, which dialogs opened from a menu do not have. */
export function useDialogFocus() {
  const opener = useRef<HTMLElement | null>(null);
  return {
    onOpenAutoFocus: (e: Event) => {
      opener.current = document.activeElement as HTMLElement | null;
      const field = (e.currentTarget as HTMLElement).querySelector<HTMLElement>(say("overlay.input-textarea-select"));
      if (field) { e.preventDefault(); field.focus(); }
    },
    onCloseAutoFocus: (e: Event) => {
      e.preventDefault();
      // What was done in the dialog may have moved the focus on purpose.
      if ((document.activeElement ?? document.body) === document.body && opener.current?.isConnected) opener.current.focus();
    },
  };
}

export function Dialog({ open, onOpenChange, title, description, children, wide, testid }: { open: boolean; onOpenChange: (o: boolean) => void; title: string; description?: ReactNode; children: ReactNode; wide?: boolean; testid?: string }) {
  const focus = useDialogFocus();
  return (
    <D.Root open={open} onOpenChange={onOpenChange}>
      <D.Portal>
        <D.Overlay className="fixed inset-0 z-40 animate-fade bg-scrim" />
        <D.Content {...focus} data-testid={testid} {...(description ? {} : { "aria-describedby": undefined })}
          className={cx("fixed top-[12vh] left-1/2 z-50 max-h-[76vh] w-[calc(100vw-2rem)] -translate-x-1/2 animate-dialog overflow-y-auto rounded-xl bg-bg p-6 shadow-pop focus:outline-none dark:bg-panel", wide ? "max-w-2xl" : "max-w-md")}>
          <div className="flex items-start justify-between gap-4">
            <D.Title className="text-lg font-semibold tracking-tight">{title}</D.Title>
            <D.Close className="-mt-1 -mr-1.5 rounded-md p-1.5 text-muted transition-colors hover:bg-hover hover:text-text" aria-label={say("overlay.close")}><X className="size-4" /></D.Close>
          </div>
          {description && <D.Description asChild><div className="mt-1 text-[0.8125rem] text-muted">{description}</div></D.Description>}
          <div className="mt-5">{children}</div>
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}

/** Asks before something is removed for good. With `type`, the name has to be typed first. */
export function Confirm({ open, onOpenChange, title, children, action, type, onConfirm }: { open: boolean; onOpenChange: (o: boolean) => void; title: string; children: ReactNode; action: string; type?: string; onConfirm: () => Promise<unknown> }) {
  const [typed, setTyped] = useState(""), [busy, setBusy] = useState(false), [error, setError] = useState("");
  const change = (o: boolean) => { if (busy) return; setTyped(""); setError(""); onOpenChange(o); };
  return (
    <Dialog open={open} onOpenChange={change} title={title} description={children} testid="confirm-dialog">
      <form className="grid gap-4" onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError("");
        try { await onConfirm(); setTyped(""); onOpenChange(false); } catch (err) { setError(message(err)); } finally { setBusy(false); }
      }}>
        {type && <Field label={say("overlay.type-to-confirm", type)} htmlFor="confirm-name"><Input id="confirm-name" data-testid="confirm-input" autoComplete="off" value={typed} onChange={(e) => setTyped(e.target.value)} /></Field>}
        {error && <p role="alert" className="text-[0.8125rem] text-danger">{error}</p>}
        <div className="flex justify-end gap-2">
          <Button onClick={() => change(false)} data-testid="confirm-cancel">{say("overlay.cancel")}</Button>
          <Button type="submit" variant="danger" busy={busy} disabled={!!type && typed.trim() !== type} data-testid="confirm-ok">{action}</Button>
        </div>
      </form>
    </Dialog>
  );
}

export interface MenuItem { label: string; icon?: ReactNode; keys?: string; onSelect: () => void; danger?: boolean; testid?: string; disabled?: boolean }
export type MenuEntry = MenuItem | "line" | { heading: ReactNode };
export const menuSurface = "z-50 min-w-52 origin-(--radix-popper-transform-origin) animate-pop rounded-xl bg-raised p-1.5 shadow-pop";
export const menuRow = (danger?: boolean) => cx("flex cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-1.75 text-[0.8125rem] outline-none data-disabled:opacity-40 data-highlighted:bg-hover [&_svg]:size-4 [&_svg]:shrink-0", danger ? "text-danger data-highlighted:bg-danger-wash" : "[&_svg]:text-muted");

/** Runs the chosen action once the menu has closed and given focus back, so that a dialog it opens keeps the focus. */
function useAfterClose() {
  const chosen = useRef<(() => void) | null>(null);
  return { choose: (run: () => void) => () => { chosen.current = run; }, onCloseAutoFocus: () => { const run = chosen.current; chosen.current = null; if (run) setTimeout(run); } };
}

export function Menu({ trigger, items, align = "end" }: { trigger: ReactNode; items: MenuEntry[]; align?: "start" | "end" }) {
  const { choose, onCloseAutoFocus } = useAfterClose();
  return (
    <M.Root>
      <M.Trigger asChild>{trigger}</M.Trigger>
      <M.Portal>
        <M.Content onCloseAutoFocus={onCloseAutoFocus} align={align} sideOffset={4} collisionPadding={8} className={menuSurface}>
          {items.map((i, n) => i === "line" ? <M.Separator key={n} className="mx-2.5 my-1.5 h-px bg-line" /> : "heading" in i ? <M.Label key={n} className="px-2.5 py-1.5 text-xs text-muted">{i.heading}</M.Label> : (
            <M.Item key={i.label} disabled={i.disabled} onSelect={choose(i.onSelect)} data-testid={i.testid} className={menuRow(i.danger)}>{i.icon}<span className="flex-1">{i.label}</span>{i.keys && <Keys combo={i.keys} />}</M.Item>
          ))}
        </M.Content>
      </M.Portal>
    </M.Root>
  );
}

export function WithContextMenu({ items, children }: { items: MenuEntry[]; children: ReactNode }) {
  const { choose, onCloseAutoFocus } = useAfterClose();
  return (
    <C.Root>
      <C.Trigger asChild>{children}</C.Trigger>
      <C.Portal>
        <C.Content onCloseAutoFocus={onCloseAutoFocus} collisionPadding={8} className={menuSurface}>
          {items.map((i, n) => i === "line" ? <C.Separator key={n} className="mx-2.5 my-1.5 h-px bg-line" /> : "heading" in i ? <C.Label key={n} className="px-2.5 py-1.5 text-xs text-muted">{i.heading}</C.Label> : (
            <C.Item key={i.label} disabled={i.disabled} onSelect={choose(i.onSelect)} data-testid={i.testid} className={menuRow(i.danger)}>{i.icon}<span className="flex-1">{i.label}</span>{i.keys && <Keys combo={i.keys} />}</C.Item>
          ))}
        </C.Content>
      </C.Portal>
    </C.Root>
  );
}

type ToastKind = "info" | "success" | "error";
interface Toast { id: number; kind: ToastKind; text: string }
const useToasts = create<{ list: Toast[] }>(() => ({ list: [] }));
let nextId = 1;
export function toast(text: string, kind: ToastKind = "info") {
  const id = nextId++;
  useToasts.setState((s) => ({ list: [...s.list.slice(-2), { id, kind, text }] }));
  setTimeout(() => useToasts.setState((s) => ({ list: s.list.filter((t) => t.id !== id) })), kind === "error" ? 8000 : 4000);
}
export const toastError = (e: unknown) => toast(message(e), "error");
/** The clipboard is missing on a plain http address and can be refused by the browser. */
export async function copyText(text: string, done?: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    toast(say("overlay.the-browser-did-not-allow-copying"), "error");
    return false;
  }
  if (done) toast(done);
  return true;
}
const TOAST = { info: [Info, "text-muted"], success: [CircleCheck, "text-ok"], error: [TriangleAlert, "text-danger"] } as const;
export function Toaster() {
  const list = useToasts((s) => s.list);
  return (
    <div aria-live="polite" className="pointer-events-none fixed inset-x-4 bottom-16 z-[60] flex flex-col items-center gap-2 sm:bottom-5">
      {list.map((t) => { const [Icon, tone] = TOAST[t.kind]; return (
        <div key={t.id} role={t.kind === "error" ? "alert" : undefined} data-testid="toast" data-kind={t.kind} className="pointer-events-auto flex max-w-md animate-dialog items-center gap-2.5 rounded-xl bg-raised py-2.5 pr-2.5 pl-3.5 text-[0.8125rem] shadow-pop">
          <Icon aria-hidden className={cx("size-4 shrink-0", tone)} />
          <span className="min-w-0">{t.text}</span>
          <button type="button" aria-label={say("overlay.dismiss")} className="rounded-sm p-1 text-muted hover:text-text" onClick={() => useToasts.setState((s) => ({ list: s.list.filter((x) => x.id !== t.id) }))}><X className="size-3.5" /></button>
        </div>
      ); })}
    </div>
  );
}
