"use client";
import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Button, Field, Input } from "@/components/ui/basic";
import { Logo } from "@/components/ui/logo";
import { api, ApiError, message } from "@/lib/api";
import { safeNext } from "@/lib/format";
import { useConfig, useMe } from "@/lib/hooks";
import type { User } from "@/lib/types";

export function AuthForm({ mode, side }: { mode: "login" | "register"; side?: ReactNode }) {
  const router = useRouter(), params = useSearchParams(), client = useQueryClient(), config = useConfig(), me = useMe();
  const next = safeNext(params.get("next"), location.origin);
  const [error, setError] = useState<{ text: string; field?: string } | null>(null), [busy, setBusy] = useState(false), [sent, setSent] = useState("");
  const creating = mode === "register", closed = creating && config.data?.registration_open === false;
  const known = !!me.data && !me.isError; // After a session ends, the old account is still remembered next to the error.
  useEffect(() => { if (known) router.replace(next); }, [known, next, router]);

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget), get = (k: string) => String(f.get(k) ?? "");
    setBusy(true);
    setError(null);
    try {
      const user = await api.post<User & { confirm?: boolean }>(`/auth/${mode}`, { email: get("email"), password: get("password"), ...(creating ? { name: get("name") } : {}) });
      if (user.confirm) { setSent(get("email")); setBusy(false); return; }
      client.removeQueries({ predicate: (q) => q.queryKey[0] !== "config" && q.queryKey[0] !== "me" });
      client.setQueryData(["me"], user);
      router.replace(next);
    } catch (err) {
      setError({ text: message(err), field: err instanceof ApiError ? err.field : undefined });
      setBusy(false);
    }
  };
  const at = (field: string) => (error?.field === field ? error.text : undefined);
  const other = `${creating ? "/login/" : "/register/"}${params.get("next") ? `?next=${encodeURIComponent(next)}` : ""}`;
  return (
    <div className="grid grid-cols-1 min-h-dvh bg-bg lg:grid-cols-[minmax(26rem,1fr)_minmax(0,1.25fr)]">
    <main className="mx-auto flex w-full max-w-sm flex-col justify-center px-4 py-12">
      <Link href="/" className="mb-10 w-fit rounded-sm"><Logo className="h-6.5" /></Link>
      <h1 className="text-[1.75rem] leading-tight font-semibold tracking-[-0.022em]">{creating ? "Create an account" : "Sign in"}</h1>
      <p className="mt-1.5 text-[0.9375rem] text-muted">{creating ? config.data?.mail ? "Accounts live on this server only." : "Accounts live on this server only. No email is sent." : "Continue reading where you left off."}</p>
      {sent ? (
        <p role="status" data-testid="auth-confirm" className="mt-6 rounded-md border border-line bg-panel p-4">We have sent a message to {sent}. Open the link in it, then sign in.</p>
      ) : closed ? (
        <p className="mt-6 rounded-md border border-line bg-panel p-4">New accounts are not being accepted on this server. Ask the person who runs it{config.data?.support_email ? ` (${config.data.support_email})` : ""}.</p>
      ) : (
        <form className="mt-7 grid gap-4.5" onSubmit={(e) => void submit(e)} noValidate>
          {creating && <Field label="Name" htmlFor="name" hint="Optional. People you share a project with see it."><Input id="name" name="name" autoComplete="name" maxLength={120} data-testid="auth-name" /></Field>}
          <Field label="Email" htmlFor="email" error={at("email")}><Input id="email" name="email" type="email" autoComplete="email" required autoFocus data-testid="auth-email" aria-invalid={!!at("email")} /></Field>
          <Field label="Password" htmlFor="password" error={at("password")} hint={creating ? "At least 10 characters." : undefined}><Input id="password" name="password" type="password" autoComplete={creating ? "new-password" : "current-password"} required data-testid="auth-password" aria-invalid={!!at("password")} /></Field>
          {error && !error.field && <p role="alert" data-testid="auth-error" className="rounded-md border border-danger/30 bg-danger-wash px-3 py-2 text-[0.8125rem]">{error.text}</p>}
          <Button type="submit" variant="primary" size="lg" className="mt-1" busy={busy} data-testid="auth-submit">{creating ? "Create account" : "Sign in"}</Button>
        </form>
      )}
      <p className="mt-6 text-[0.8125rem] text-muted">{creating ? "Already have an account?" : "New here?"} <Link className="font-medium text-text underline underline-offset-3" href={other}>{creating ? "Sign in" : "Create an account"}</Link></p>
      {creating && <p className="mt-2 text-xs text-muted">By creating an account you accept the <Link className="underline underline-offset-3" href="/terms/">terms</Link> and the <Link className="underline underline-offset-3" href="/privacy/">privacy notice</Link> of this server.</p>}
      {!creating && (config.data?.mail ? <p className="mt-2 text-[0.8125rem]"><Link data-testid="auth-forgot" className="text-muted underline underline-offset-3 hover:text-text" href="/forgot/">Forgot your password?</Link></p> : <p className="mt-2 text-xs text-muted">Forgot your password? The person who runs this server can set a new one for you.</p>)}
    </main>
    {side}
    </div>
  );
}
