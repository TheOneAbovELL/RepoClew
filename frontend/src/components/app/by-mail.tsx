"use client";
import { rich, say } from "@/lib/say";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Button, ButtonLink, Field, Input, SkeletonText } from "@/components/ui/basic";
import { Logo } from "@/components/ui/logo";
import { api, message } from "@/lib/api";

const Sheet = ({ title, text, children }: { title: string; text?: string; children: ReactNode }) => (
  <main className="mx-auto flex min-h-dvh w-full max-w-sm flex-col justify-center px-4 py-12">
    <Link href="/" className="mb-10 w-fit rounded-sm"><Logo className="h-6.5" /></Link>
    <h1 className="text-[1.75rem] leading-tight font-semibold tracking-[-0.022em]">{title}</h1>
    {text && <p className="mt-1.5 text-[0.9375rem] text-muted">{text}</p>}
    <div className="mt-7">{children}</div>
    <p className="mt-6 text-[0.8125rem]"><Link className="text-muted underline underline-offset-3 hover:text-text" href="/login/">{say("by-mail.back-to-signing-in")}</Link></p>
  </main>
);
const Problem = ({ text }: { text: string }) => (text ? <p role="alert" data-testid="mail-error" className="rounded-md border border-danger/30 bg-danger-wash px-3 py-2 text-[0.8125rem]">{text}</p> : null);

/** The secret part of a link stands behind the #. It is taken out of the address at once, so that it is not left in the history. */
export function takeCode(): string {
  const code = location.hash.slice(1);
  if (code) history.replaceState(null, "", location.pathname + location.search);
  return code;
}

export const INVITATION = "rc-invitation";

/** Where an invitation leads first. The code is kept for this tab before anything asks the visitor to sign in. */
export function KeepInvitation() {
  const router = useRouter();
  useEffect(() => {
    const code = takeCode();
    if (code) sessionStorage.setItem(INVITATION, code);
    router.replace("/app/join/");
  }, [router]);
  return <Sheet title={say("by-mail.opening-your-invitation")}><SkeletonText lines={2} /></Sheet>;
}

export function Forgot() {
  const [sent, setSent] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState("");
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const email = String(new FormData(e.currentTarget).get("email") ?? "");
    setBusy(true); setError("");
    try { await api.post("/auth/forgot", { email }); setSent(true); } catch (x) { setError(message(x)); } finally { setBusy(false); }
  };
  if (sent) return <Sheet title={say("by-mail.look-at-your-messages")}><p role="status" data-testid="forgot-sent" className="text-muted">{say("by-mail.if-there-is-an-account-with")}</p></Sheet>;
  return (
    <Sheet title={say("by-mail.forgot-your-password")} text={say("by-mail.we-send-you-a-link-with")}>
      <form className="grid gap-4.5" onSubmit={(e) => void submit(e)}><Field label={say("by-mail.email")} htmlFor="email"><Input id="email" name="email" type="email" autoComplete="email" required autoFocus data-testid="forgot-email" /></Field><Problem text={error} /><Button type="submit" variant="primary" size="lg" busy={busy} data-testid="forgot-submit">{say("by-mail.send-the-link")}</Button></form>
    </Sheet>
  );
}

export function Reset() {
  const code = useRef(""), [ready, setReady] = useState<boolean | null>(null), [done, setDone] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState("");
  useEffect(() => { code.current ||= takeCode(); setReady(!!code.current); }, []);
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const password = String(new FormData(e.currentTarget).get("password") ?? "");
    setBusy(true); setError("");
    try { await api.post("/auth/reset", { token: code.current, password }); setDone(true); } catch (x) { setError(message(x)); } finally { setBusy(false); }
  };
  if (done) return <Sheet title={say("by-mail.your-password-is-changed")}><p role="status" className="mb-5 text-muted">{say("by-mail.everybody-who-was-signed-in-to")}</p><ButtonLink href="/login/" variant="primary" size="lg" data-testid="reset-done">{say("by-mail.sign-in")}</ButtonLink></Sheet>;
  if (ready === false) return <Sheet title={say("by-mail.this-link-is-not-complete")}><p className="text-muted">{rich("by-mail.open-the-link-from-the-message", <Link className="text-text underline underline-offset-3" href="/forgot/">{say("by-mail.ask-for-a-new-one")}</Link>)}</p></Sheet>;
  return (
    <Sheet title={say("by-mail.choose-a-new-password")}>
      <form className="grid gap-4.5" onSubmit={(e) => void submit(e)}><Field label={say("by-mail.new-password")} htmlFor="password" hint={say("by-mail.at-least-10-characters")}><Input id="password" name="password" type="password" autoComplete="new-password" required autoFocus data-testid="reset-password" /></Field><Problem text={error} /><Button type="submit" variant="primary" size="lg" busy={busy} data-testid="reset-submit">{say("by-mail.change-the-password")}</Button></form>
    </Sheet>
  );
}

/** A click confirms, not the opening of the page: programs that check links in messages would use the link up. */
export function Verify() {
  const code = useRef(""), [state, setState] = useState<"ask" | "done" | "none">("ask"), [busy, setBusy] = useState(false), [error, setError] = useState("");
  useEffect(() => { code.current ||= takeCode(); if (!code.current) setState("none"); }, []);
  const go = async () => { setBusy(true); setError(""); try { await api.post("/auth/verify", { token: code.current }); setState("done"); } catch (x) { setError(message(x)); } finally { setBusy(false); } };
  if (state === "none") return <Sheet title={say("by-mail.this-link-is-not-complete")}><p className="text-muted">{say("by-mail.open-the-link-from-the-message-2")}</p></Sheet>;
  if (state === "done") return <Sheet title={say("by-mail.your-address-is-confirmed")}><ButtonLink href="/app/" variant="primary" size="lg" data-testid="verify-done">{say("by-mail.go-to-your-projects")}</ButtonLink></Sheet>;
  return <Sheet title={say("by-mail.confirm-your-address")} text={say("by-mail.this-shows-that-messages-to-it")}><div className="grid gap-4"><Problem text={error} /><Button variant="primary" size="lg" busy={busy} data-testid="verify-submit" onClick={() => void go()}>{say("by-mail.this-is-my-address")}</Button></div></Sheet>;
}
