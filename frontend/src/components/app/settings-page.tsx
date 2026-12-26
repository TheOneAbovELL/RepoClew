"use client";
import { rich, say } from "@/lib/say";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Blocks, ChartColumn, GitBranch, Palette, Shield, Sparkles, Trash2, UserRound, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Button, buttonClass, ErrorState, Field, Input, LevelPicker, selectClass, Skeleton, SkeletonText } from "@/components/ui/basic";
import { CopyButton } from "@/components/ui/code";
import { Dialog, toast, toastError } from "@/components/ui/overlay";
import { api, message } from "@/lib/api";
import { cx } from "@/lib/cx";
import { ago, browserName, num } from "@/lib/format";
import { useAiProviders, useConfig, useMe, usePrefs, useProjects, type Theme } from "@/lib/hooks";
import type { GithubStatus, Level, Session, Usage, User } from "@/lib/types";
import { ProviderSettings } from "./ai-providers";
import { Page } from "./shell";

const PARTS = [["profile", "Profile"], ["appearance", "Appearance"], ["security", say("settings-page.password-and-sessions")], ["github", "GitHub"], ["ai", say("settings-page.ai-providers")], ["assistants", say("settings-page.coding-assistants")], ["usage", "Usage"], ["account", say("settings-page.delete-account")]] as const;

const ICON: Record<(typeof PARTS)[number][0], LucideIcon> = { profile: UserRound, appearance: Palette, security: Shield, github: GitBranch, ai: Sparkles, assistants: Blocks, usage: ChartColumn, account: Trash2 };

const IDS = PARTS.map(([id]) => id);

/** The part that is being read: the last one whose start is above the upper third, or the last of all at the end. */
function useCurrent(): string {
  const [on, setOn] = useState<string>(IDS[0]!);
  useEffect(() => {
    const look = () => {
      const passed = IDS.filter((id) => (document.getElementById(id)?.getBoundingClientRect().top ?? Infinity) < innerHeight / 3);
      setOn(scrollY > 0 && innerHeight + scrollY >= document.documentElement.scrollHeight - 4 ? IDS.at(-1)! : passed.at(-1) ?? IDS[0]!);
    };
    addEventListener("scroll", look, { passive: true });
    return () => removeEventListener("scroll", look);
  }, []);
  return on;
}

export function SettingsPage() {
  const current = useCurrent();
  return (
    <Page title={say("settings-page.settings")}>
      <div className="flex gap-10">
        <nav aria-label={say("settings-page.settings")} className="sticky top-20 hidden h-fit w-52 shrink-0 md:block"><ul className="grid gap-0.5">{PARTS.map(([id, label]) => { const Icon = ICON[id]; const here = id === current; return <li key={id}><a href={`#${id}`} aria-current={here ? "location" : undefined} className={cx("flex items-center gap-2.5 rounded-md px-2.5 py-1.75 text-[0.8125rem] transition-colors", here ? "bg-hover font-medium text-text" : "text-muted hover:bg-hover hover:text-text")}><Icon aria-hidden className={cx("size-4", here ? "text-accent" : "text-faint")} />{label}</a></li>; })}</ul></nav>
        <div className="grid min-w-0 max-w-2xl flex-1 gap-4"><Profile /><Appearance /><Security /><Github /><Ai /><Assistants /><UsagePart /><Account /></div>
      </div>
    </Page>
  );
}
const Part = ({ id, about, children }: { id: (typeof PARTS)[number][0]; about?: ReactNode; children: ReactNode }) => <section id={id} aria-labelledby={`${id}-title`} className="sheet scroll-mt-20 p-6 sm:p-7"><h2 id={`${id}-title`} className="text-[1.0625rem] font-semibold tracking-[-0.01em]">{PARTS.find((p) => p[0] === id)![1]}</h2>{about && <p className="mt-1 text-[0.8125rem] text-muted">{about}</p>}<div className="mt-5">{children}</div></section>;

function Profile() {
  const me = useMe(), client = useQueryClient(), [busy, setBusy] = useState(false);
  const save = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const name = String(new FormData(e.currentTarget).get("name"));
    setBusy(true);
    try { client.setQueryData(["me"], await api.patch<User>("/me", { name })); toast(say("settings-page.profile-saved"), "success"); } catch (err) { toastError(err); } finally { setBusy(false); }
  };
  return <Part id="profile"><form onSubmit={(e) => void save(e)} className="grid gap-4"><Field label={say("settings-page.name")} htmlFor="s-name"><Input id="s-name" name="name" key={me.data?.name} defaultValue={me.data?.name} maxLength={120} autoComplete="name" data-testid="settings-name" /></Field><Field label={say("settings-page.email")} htmlFor="s-email" hint={say("settings-page.used-to-sign-in-it-cannot")}><Input id="s-email" value={me.data?.email ?? ""} readOnly className="text-muted" /></Field><Button type="submit" busy={busy} className="w-fit" data-testid="settings-save-profile">{say("settings-page.save")}</Button></form></Part>;
}

const Ai = () => <Part id="ai" about={say("settings-page.optional-repoclew-explains-code-and-answers")}><ProviderSettings /></Part>;

/** In quotes when a shell would split it. */
const quoted = (s: string) => (/^[\w@.+-]+$/.test(s) ? s : `"${s.replace(/["`$]/g, "")}"`);

function Assistants() {
  const me = useMe(), projects = useProjects(), names = [...new Set((projects.data ?? []).flatMap((p) => p.repositories.filter((r) => r.version).map((r) => r.name)))], [picked, setPicked] = useState(""), name = picked || names[0] || "";
  const command = `uv run --no-sync python -m repoclew mcp --account ${quoted(me.data?.email ?? "")} --repository ${quoted(name)}`;
  return (
    <Part id="assistants" about={say("settings-page.a-coding-assistant-that-speaks-the")}>
      {!names.length ? <p className="text-[0.8125rem] text-muted">{say("settings-page.add-a-repository-first-then-the")}</p> : (
        <div className="grid gap-4" data-testid="assistant-setup">
          <p className="border-l-2 border-marker-text pl-3 text-[0.8125rem]"><span className="font-medium">{say("settings-page.what-the-assistant-reads-may-leave")}</span> <span className="text-muted">{say("settings-page.it-is-sent-to-the-service")}</span></p>
          <div className="grid max-w-sm gap-1.5"><label htmlFor="s-assistant" className="text-[0.8125rem] font-medium">{say("settings-page.repository")}</label><select id="s-assistant" data-testid="assistant-repository" className={selectClass} value={name} onChange={(e) => setPicked(e.target.value)}>{names.map((n) => <option key={n}>{n}</option>)}</select></div>
          <div><p className="mb-1.5 text-[0.8125rem] font-medium">{say("settings-page.command-for-the-settings-of-the")}</p><div className="flex items-start gap-1 rounded-lg border border-line bg-panel py-2.5 pr-1.5 pl-3.5"><code data-testid="assistant-command" className="min-w-0 flex-1 text-xs leading-relaxed break-all">{command}</code><CopyButton text={command} label={say("settings-page.copy-the-command")} /></div>
            <p className="mt-1.5 text-xs text-muted">{say("settings-page.run-it-in-the-backend-folder")}</p></div>
        </div>
      )}
    </Part>
  );
}

function Appearance() {
  const { theme, setTheme, level, setLevel } = usePrefs(), client = useQueryClient();
  const saveLevel = async (l: Level) => { setLevel(l); try { client.setQueryData(["me"], await api.patch<User>("/me", { preferences: { default_level: l } })); } catch (e) { toastError(e); } };
  const themes: [Theme, string][] = [["dark", "Dark"], ["light", "Light"], ["system", say("settings-page.same-as-this-device")]];
  return (
    <Part id="appearance">
      <fieldset><legend className="mb-1.5 text-[0.8125rem] font-medium">{say("settings-page.colours")}</legend><div className="flex flex-wrap gap-2">{themes.map(([id, label]) => <label key={id} className={cx("flex cursor-pointer items-center gap-2.5 rounded-lg border px-3.5 py-2.5 text-[0.8125rem] transition-[border-color,box-shadow]", theme === id ? "border-text font-medium shadow-[inset_0_0_0_1px_var(--text)]" : "border-line-strong/45 shadow-key hover:border-line-strong")}><input type="radio" name="theme" checked={theme === id} onChange={() => setTheme(id)} data-testid={`settings-theme-${id}`} className="accent-(--primary)" />{label}</label>)}</div><p className="mt-1.5 text-xs text-muted">{say("settings-page.kept-in-this-browser")}</p></fieldset>
      <div className="mt-6" data-testid="settings-level"><p className="mb-1.5 text-[0.8125rem] font-medium">{say("settings-page.explanation-level")}</p><LevelPicker value={level} onChange={(l) => void saveLevel(l)} testid="settings-level" className="max-w-md" /><p className="mt-1.5 text-xs text-muted">{say("settings-page.kept-with-your-account-you-can")}</p></div>
    </Part>
  );
}

function Security() {
  const client = useQueryClient(), sessions = useQuery({ queryKey: ["sessions"], queryFn: () => api.get<Session[]>("/me/sessions") }), [busy, setBusy] = useState(false), [error, setError] = useState("");
  const change = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget, f = new FormData(form);
    setBusy(true);
    setError("");
    try { await api.post("/me/password", { current: f.get("current"), new: f.get("new") }); form.reset(); toast(say("settings-page.password-changed-other-sessions-were-signed"), "success"); void sessions.refetch(); } catch (err) { setError(message(err)); } finally { setBusy(false); }
  };
  const [ending, setEnding] = useState("");
  const end = async (s: Session) => { setEnding(s.id); try { await api.del(`/me/sessions/${s.id}`); await client.invalidateQueries({ queryKey: ["sessions"] }); } catch (e) { toastError(e); } finally { setEnding(""); } };
  return (
    <Part id="security">
      <form onSubmit={(e) => void change(e)} className="grid gap-4"><Field label={say("settings-page.current-password")} htmlFor="pw-now"><Input id="pw-now" name="current" type="password" required autoComplete="current-password" data-testid="password-current" /></Field><Field label={say("settings-page.new-password")} htmlFor="pw-new" hint={say("settings-page.at-least-10-characters-every-other")}><Input id="pw-new" name="new" type="password" required autoComplete="new-password" data-testid="password-new" /></Field>{error && <p role="alert" className="text-[0.8125rem] text-danger">{error}</p>}<Button type="submit" busy={busy} className="w-fit" data-testid="password-save">{say("settings-page.change-password")}</Button></form>
      <h3 className="mt-8 mb-2.5 text-[0.8125rem] font-medium">{say("settings-page.where-you-are-signed-in")}</h3>
      {sessions.isError ? <ErrorState error={sessions.error} onRetry={() => void sessions.refetch()} /> : !sessions.data ? <Skeleton className="h-12" /> : <ul className="divide-y divide-line rounded-lg border border-line">{sessions.data.map((s) => <li key={s.id} data-testid="session" className="flex items-center justify-between gap-4 px-4 py-3"><div><p className="text-[0.8125rem]">{browserName(s.user_agent)}{s.current && <span className="text-muted">{say("settings-page.this-one")}</span>}</p><p className="text-xs text-faint">{rich("settings-page.active", ago(s.last_seen_at))}</p></div>{!s.current && <Button size="sm" busy={ending === s.id} disabled={!!ending} onClick={() => void end(s)} data-testid="session-end">{say("settings-page.sign-out")}</Button>}</li>)}</ul>}
    </Part>
  );
}

function Github() {
  const config = useConfig(), params = useSearchParams(), router = useRouter(), client = useQueryClient(), [busy, setBusy] = useState(false), [error, setError] = useState("");
  const status = useQuery({ queryKey: ["github"], queryFn: () => api.get<GithubStatus>("/github") }), result = params.get("github");
  useEffect(() => {
    if (!result) return;
    if (result === "connected") toast(say("settings-page.github-is-connected"), "success");
    else toast(result === "declined" ? say("settings-page.github-was-not-connected-because-access") : say("settings-page.github-could-not-be-connected-please"), result === "declined" ? "info" : "error");
    router.replace("/app/settings/#github");
  }, [result, router]);
  const save = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const token = new FormData(e.currentTarget).get("token");
    setBusy(true);
    setError("");
    try { await api.put("/github/token", { token }); await client.invalidateQueries({ queryKey: ["github"] }); toast(say("settings-page.github-is-connected"), "success"); } catch (err) { setError(message(err)); } finally { setBusy(false); }
  };
  const d = status.data;
  return (
    <Part id="github" about={say("settings-page.needed-only-for-private-repositories-and")}>
      {status.isError ? <ErrorState error={status.error} onRetry={() => void status.refetch()} /> : !d ? <Skeleton className="h-9" /> : d.connected ? (
        <div className="flex items-center justify-between gap-4" data-testid="github-status"><p>{rich("settings-page.connected-as", <span className="font-medium">{d.login}</span>, <span className="text-muted">({d.kind === "oauth" ? say("settings-page.through-github") : say("settings-page.with-a-token")})</span>)}</p><Button busy={busy} data-testid="github-disconnect" onClick={async () => { setBusy(true); try { await api.del("/github"); await client.invalidateQueries({ queryKey: ["github"] }); } catch (e) { toastError(e); } finally { setBusy(false); } }}>{say("settings-page.disconnect")}</Button></div>
      ) : (
        <div className="grid gap-5" data-testid="github-status">
          {config.data?.github_oauth && <a href="/api/github/oauth/start" className={buttonClass("primary", "md", "w-fit")}>{say("settings-page.connect-with-github")}</a>}
          <form onSubmit={(e) => void save(e)} className="grid gap-3"><Field label={say("settings-page.access-token")} htmlFor="gh-token" error={error || undefined} hint={say("settings-page.create-a-fine-grained-token-on")}><Input id="gh-token" name="token" type="password" autoComplete="off" required minLength={20} data-testid="github-token" /></Field><Button type="submit" busy={busy} className="w-fit" data-testid="github-save">{say("settings-page.connect-with-token")}</Button></form>
        </div>
      )}
    </Part>
  );
}

const FEATURES: Record<string, string> = { explain: "Explanations", ask: "Questions", document: "Documents", summary: "Summaries" };
function UsagePart() {
  const q = useQuery({ queryKey: ["usage"], queryFn: () => api.get<Usage>("/usage") }), ai = useAiProviders().data, d = q.data;
  return (
    <Part id="usage" about={say("settings-page.questions-documents-and-ai-explanations-of")}>
      {q.isError ? <ErrorState error={q.error} onRetry={() => void q.refetch()} /> : !d ? <SkeletonText lines={3} /> : (
        <>
          {ai?.shared && <p className="mb-3 text-[0.8125rem]">{rich("settings-page.of-tokens-of-the-ai-provider", num(d.today_tokens), num(d.daily_limit))}</p>}
          {d.rows.length === 0 ? <p className="text-[0.8125rem] text-muted">{say("settings-page.nothing-yet")}</p> : (
            <div className="overflow-x-auto"><table data-testid="usage-table" className="w-full text-[0.8125rem] tabular-nums"><thead><tr className="border-b border-line text-left text-xs text-muted"><th className="py-2 pr-4 font-medium">{say("settings-page.what")}</th><th className="py-2 pr-4 font-medium">{say("settings-page.answered-by")}</th><th className="py-2 pr-4 text-right font-medium">{say("settings-page.requests")}</th><th className="py-2 text-right font-medium">{say("settings-page.tokens")}</th></tr></thead><tbody>{d.rows.map((r, i) => <tr key={i} className="border-b border-line"><td className="py-2 pr-4">{FEATURES[r.feature] ?? r.feature}</td><td className="py-2 pr-4 text-muted">{r.engine}</td><td className="py-2 pr-4 text-right">{num(r.requests)}</td><td className="py-2 text-right">{num(r.input_tokens + r.output_tokens)}</td></tr>)}</tbody></table></div>
          )}
        </>
      )}
    </Part>
  );
}

function Account() {
  const [open, setOpen] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState(""), client = useQueryClient(), router = useRouter();
  const remove = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try { await api.post("/me/delete", { password: new FormData(e.currentTarget).get("password") }); client.clear(); router.replace("/"); } catch (err) { setError(message(err)); setBusy(false); }
  };
  return (
    <Part id="account" about={<>{rich("settings-page.removes-your-account-with-all-projects", <Link href="/privacy/" className="underline underline-offset-3">{say("settings-page.privacy-notice")}</Link>)}</>}>
      <Button variant="danger" onClick={() => setOpen(true)} data-testid="account-delete">{say("settings-page.delete-my-account")}</Button>
      <Dialog open={open} onOpenChange={setOpen} title={say("settings-page.delete-your-account")} description={say("settings-page.everything-in-it-is-removed-from")}><form onSubmit={(e) => void remove(e)} className="grid gap-4"><Field label={say("settings-page.your-password")} htmlFor="del-pw" error={error || undefined}><Input id="del-pw" name="password" type="password" required autoComplete="current-password" data-testid="account-delete-password" /></Field><div className="flex justify-end gap-2"><Button onClick={() => setOpen(false)}>{say("settings-page.keep-my-account")}</Button><Button type="submit" variant="danger" busy={busy} data-testid="account-delete-confirm">{say("settings-page.delete-everything")}</Button></div></form></Dialog>
    </Part>
  );
}
