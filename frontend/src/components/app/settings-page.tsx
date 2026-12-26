"use client";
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

const PARTS = [["profile", "Profile"], ["appearance", "Appearance"], ["security", "Password and sessions"], ["github", "GitHub"], ["ai", "AI providers"], ["assistants", "Coding assistants"], ["usage", "Usage"], ["account", "Delete account"]] as const;

const ICON: Record<(typeof PARTS)[number][0], LucideIcon> = { profile: UserRound, appearance: Palette, security: Shield, github: GitBranch, ai: Sparkles, assistants: Blocks, usage: ChartColumn, account: Trash2 };

export function SettingsPage() {
  return (
    <Page title="Settings">
      <div className="flex gap-10">
        <nav aria-label="Settings" className="sticky top-20 hidden h-fit w-52 shrink-0 md:block"><ul className="grid gap-0.5">{PARTS.map(([id, label]) => { const Icon = ICON[id]; return <li key={id}><a href={`#${id}`} className="flex items-center gap-2.5 rounded-md px-2.5 py-1.75 text-[0.8125rem] text-muted transition-colors hover:bg-hover hover:text-text"><Icon aria-hidden className="size-4 text-faint" />{label}</a></li>; })}</ul></nav>
        <div className="grid min-w-0 max-w-2xl flex-1 gap-4"><Profile /><Appearance /><Security /><Github /><Ai /><Assistants /><UsagePart /><Account /></div>
      </div>
    </Page>
  );
}
const Part = ({ id, about, children }: { id: (typeof PARTS)[number][0]; about?: ReactNode; children: ReactNode }) => <section id={id} aria-labelledby={`${id}-title`} className="sheet p-6 sm:p-7"><h2 id={`${id}-title`} className="text-[1.0625rem] font-semibold tracking-[-0.01em]">{PARTS.find((p) => p[0] === id)![1]}</h2>{about && <p className="mt-1 text-[0.8125rem] text-muted">{about}</p>}<div className="mt-5">{children}</div></section>;

function Profile() {
  const me = useMe(), client = useQueryClient(), [busy, setBusy] = useState(false);
  const save = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const name = String(new FormData(e.currentTarget).get("name"));
    setBusy(true);
    try { client.setQueryData(["me"], await api.patch<User>("/me", { name })); toast("Profile saved", "success"); } catch (err) { toastError(err); } finally { setBusy(false); }
  };
  return <Part id="profile"><form onSubmit={(e) => void save(e)} className="grid gap-4"><Field label="Name" htmlFor="s-name"><Input id="s-name" name="name" key={me.data?.name} defaultValue={me.data?.name} maxLength={120} autoComplete="name" data-testid="settings-name" /></Field><Field label="Email" htmlFor="s-email" hint="Used to sign in. It cannot be changed here."><Input id="s-email" value={me.data?.email ?? ""} readOnly className="text-muted" /></Field><Button type="submit" busy={busy} className="w-fit" data-testid="settings-save-profile">Save</Button></form></Part>;
}

const Ai = () => <Part id="ai" about="Optional. RepoWeave explains code and answers questions without AI. A language model can word them better and connect more. It works from the code that RepoWeave selects for it."><ProviderSettings /></Part>;

/** In quotes when a shell would split it. */
const quoted = (s: string) => (/^[\w@.+-]+$/.test(s) ? s : `"${s.replace(/["`$]/g, "")}"`);

function Assistants() {
  const me = useMe(), projects = useProjects(), names = [...new Set((projects.data ?? []).flatMap((p) => p.repositories.filter((r) => r.version).map((r) => r.name)))], [picked, setPicked] = useState(""), name = picked || names[0] || "";
  const command = `uv run --no-sync python -m repoweave mcp --account ${quoted(me.data?.email ?? "")} --repository ${quoted(name)}`;
  return (
    <Part id="assistants" about="A coding assistant that speaks the Model Context Protocol can ask RepoWeave about a repository. It can only read.">
      {!names.length ? <p className="text-[0.8125rem] text-muted">Add a repository first. Then the command for it appears here.</p> : (
        <div className="grid gap-4" data-testid="assistant-setup">
          <p className="border-l-2 border-marker-text pl-3 text-[0.8125rem]"><span className="font-medium">What the assistant reads may leave this computer.</span> <span className="text-muted">It is sent to the service behind that assistant. This has nothing to do with the AI switch of a repository. Only the repository that you name here is shown to it.</span></p>
          <div className="grid max-w-sm gap-1.5"><label htmlFor="s-assistant" className="text-[0.8125rem] font-medium">Repository</label><select id="s-assistant" data-testid="assistant-repository" className={selectClass} value={name} onChange={(e) => setPicked(e.target.value)}>{names.map((n) => <option key={n}>{n}</option>)}</select></div>
          <div><p className="mb-1.5 text-[0.8125rem] font-medium">Command for the settings of the assistant</p><div className="flex items-start gap-1 rounded-lg border border-line bg-panel py-2.5 pr-1.5 pl-3.5"><code data-testid="assistant-command" className="min-w-0 flex-1 text-xs leading-relaxed break-all">{command}</code><CopyButton text={command} label="Copy the command" /></div>
            <p className="mt-1.5 text-xs text-muted">Run it in the backend folder, on the computer that holds the data, with the same REPOWEAVE_DATA_DIR as the server. There is no access over the network.</p></div>
        </div>
      )}
    </Part>
  );
}

function Appearance() {
  const { theme, setTheme, level, setLevel } = usePrefs(), client = useQueryClient();
  const saveLevel = async (l: Level) => { setLevel(l); try { client.setQueryData(["me"], await api.patch<User>("/me", { preferences: { default_level: l } })); } catch (e) { toastError(e); } };
  const themes: [Theme, string][] = [["dark", "Dark"], ["light", "Light"], ["system", "Same as this device"]];
  return (
    <Part id="appearance">
      <fieldset><legend className="mb-1.5 text-[0.8125rem] font-medium">Colours</legend><div className="flex flex-wrap gap-2">{themes.map(([id, label]) => <label key={id} className={cx("flex cursor-pointer items-center gap-2.5 rounded-lg border px-3.5 py-2.5 text-[0.8125rem] transition-[border-color,box-shadow]", theme === id ? "border-text font-medium shadow-[inset_0_0_0_1px_var(--text)]" : "border-line-strong/45 shadow-key hover:border-line-strong")}><input type="radio" name="theme" checked={theme === id} onChange={() => setTheme(id)} data-testid={`settings-theme-${id}`} className="accent-(--primary)" />{label}</label>)}</div><p className="mt-1.5 text-xs text-muted">Kept in this browser.</p></fieldset>
      <div className="mt-6" data-testid="settings-level"><p className="mb-1.5 text-[0.8125rem] font-medium">Explanation level</p><LevelPicker value={level} onChange={(l) => void saveLevel(l)} testid="settings-level" className="max-w-md" /><p className="mt-1.5 text-xs text-muted">Kept with your account. You can change it at any time beside the code.</p></div>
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
    try { await api.post("/me/password", { current: f.get("current"), new: f.get("new") }); form.reset(); toast("Password changed. Other sessions were signed out.", "success"); void sessions.refetch(); } catch (err) { setError(message(err)); } finally { setBusy(false); }
  };
  const [ending, setEnding] = useState("");
  const end = async (s: Session) => { setEnding(s.id); try { await api.del(`/me/sessions/${s.id}`); await client.invalidateQueries({ queryKey: ["sessions"] }); } catch (e) { toastError(e); } finally { setEnding(""); } };
  return (
    <Part id="security">
      <form onSubmit={(e) => void change(e)} className="grid gap-4"><Field label="Current password" htmlFor="pw-now"><Input id="pw-now" name="current" type="password" required autoComplete="current-password" data-testid="password-current" /></Field><Field label="New password" htmlFor="pw-new" hint="At least 10 characters. Every other session is signed out."><Input id="pw-new" name="new" type="password" required autoComplete="new-password" data-testid="password-new" /></Field>{error && <p role="alert" className="text-[0.8125rem] text-danger">{error}</p>}<Button type="submit" busy={busy} className="w-fit" data-testid="password-save">Change password</Button></form>
      <h3 className="mt-8 mb-2.5 text-[0.8125rem] font-medium">Where you are signed in</h3>
      {sessions.isError ? <ErrorState error={sessions.error} onRetry={() => void sessions.refetch()} /> : !sessions.data ? <Skeleton className="h-12" /> : <ul className="divide-y divide-line rounded-lg border border-line">{sessions.data.map((s) => <li key={s.id} data-testid="session" className="flex items-center justify-between gap-4 px-4 py-3"><div><p className="text-[0.8125rem]">{browserName(s.user_agent)}{s.current && <span className="text-muted">, this one</span>}</p><p className="text-xs text-faint">Active {ago(s.last_seen_at)}</p></div>{!s.current && <Button size="sm" busy={ending === s.id} disabled={!!ending} onClick={() => void end(s)} data-testid="session-end">Sign out</Button>}</li>)}</ul>}
    </Part>
  );
}

function Github() {
  const config = useConfig(), params = useSearchParams(), router = useRouter(), client = useQueryClient(), [busy, setBusy] = useState(false), [error, setError] = useState("");
  const status = useQuery({ queryKey: ["github"], queryFn: () => api.get<GithubStatus>("/github") }), result = params.get("github");
  useEffect(() => {
    if (!result) return;
    if (result === "connected") toast("GitHub is connected", "success");
    else toast(result === "declined" ? "GitHub was not connected, because access was declined." : "GitHub could not be connected. Please try again.", result === "declined" ? "info" : "error");
    router.replace("/app/settings/#github");
  }, [result, router]);
  const save = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const token = new FormData(e.currentTarget).get("token");
    setBusy(true);
    setError("");
    try { await api.put("/github/token", { token }); await client.invalidateQueries({ queryKey: ["github"] }); toast("GitHub is connected", "success"); } catch (err) { setError(message(err)); } finally { setBusy(false); }
  };
  const d = status.data;
  return (
    <Part id="github" about="Needed only for private repositories, and for more requests per hour. The token is stored encrypted on this server and used only to talk to GitHub.">
      {status.isError ? <ErrorState error={status.error} onRetry={() => void status.refetch()} /> : !d ? <Skeleton className="h-9" /> : d.connected ? (
        <div className="flex items-center justify-between gap-4" data-testid="github-status"><p>Connected as <span className="font-medium">{d.login}</span> <span className="text-muted">({d.kind === "oauth" ? "through GitHub" : "with a token"})</span></p><Button busy={busy} data-testid="github-disconnect" onClick={async () => { setBusy(true); try { await api.del("/github"); await client.invalidateQueries({ queryKey: ["github"] }); } catch (e) { toastError(e); } finally { setBusy(false); } }}>Disconnect</Button></div>
      ) : (
        <div className="grid gap-5" data-testid="github-status">
          {config.data?.github_oauth && <a href="/api/github/oauth/start" className={buttonClass("primary", "md", "w-fit")}>Connect with GitHub</a>}
          <form onSubmit={(e) => void save(e)} className="grid gap-3"><Field label="Access token" htmlFor="gh-token" error={error || undefined} hint="Create a fine-grained token on GitHub with read access to the contents of the repositories you want to import."><Input id="gh-token" name="token" type="password" autoComplete="off" required minLength={20} data-testid="github-token" /></Field><Button type="submit" busy={busy} className="w-fit" data-testid="github-save">Connect with token</Button></form>
        </div>
      )}
    </Part>
  );
}

const FEATURES: Record<string, string> = { explain: "Explanations", ask: "Questions", document: "Documents", summary: "Summaries" };
function UsagePart() {
  const q = useQuery({ queryKey: ["usage"], queryFn: () => api.get<Usage>("/usage") }), ai = useAiProviders().data, d = q.data;
  return (
    <Part id="usage" about="Questions, documents and AI explanations of the last 30 days.">
      {q.isError ? <ErrorState error={q.error} onRetry={() => void q.refetch()} /> : !d ? <SkeletonText lines={3} /> : (
        <>
          {ai?.shared && <p className="mb-3 text-[0.8125rem]">{num(d.today_tokens)} of {num(d.daily_limit)} tokens of the AI provider of this server used in the last 24 hours.</p>}
          {d.rows.length === 0 ? <p className="text-[0.8125rem] text-muted">Nothing yet.</p> : (
            <div className="overflow-x-auto"><table data-testid="usage-table" className="w-full text-[0.8125rem] tabular-nums"><thead><tr className="border-b border-line text-left text-xs text-muted"><th className="py-2 pr-4 font-medium">What</th><th className="py-2 pr-4 font-medium">Answered by</th><th className="py-2 pr-4 text-right font-medium">Requests</th><th className="py-2 text-right font-medium">Tokens</th></tr></thead><tbody>{d.rows.map((r, i) => <tr key={i} className="border-b border-line"><td className="py-2 pr-4">{FEATURES[r.feature] ?? r.feature}</td><td className="py-2 pr-4 text-muted">{r.engine}</td><td className="py-2 pr-4 text-right">{num(r.requests)}</td><td className="py-2 text-right">{num(r.input_tokens + r.output_tokens)}</td></tr>)}</tbody></table></div>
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
    <Part id="account" about={<>Removes your account with all projects, stored source, conversations, notes and progress. Read what is stored in the <Link href="/privacy/" className="underline underline-offset-3">privacy notice</Link>.</>}>
      <Button variant="danger" onClick={() => setOpen(true)} data-testid="account-delete">Delete my account</Button>
      <Dialog open={open} onOpenChange={setOpen} title="Delete your account?" description="Everything in it is removed from this server at once. It cannot be undone."><form onSubmit={(e) => void remove(e)} className="grid gap-4"><Field label="Your password" htmlFor="del-pw" error={error || undefined}><Input id="del-pw" name="password" type="password" required autoComplete="current-password" data-testid="account-delete-password" /></Field><div className="flex justify-end gap-2"><Button onClick={() => setOpen(false)}>Keep my account</Button><Button type="submit" variant="danger" busy={busy} data-testid="account-delete-confirm">Delete everything</Button></div></form></Dialog>
    </Part>
  );
}
