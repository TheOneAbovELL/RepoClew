"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, LogOut, Trash2, UserPlus } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, ButtonLink, Empty, ErrorState, Field, IconButton, Input, SkeletonText } from "@/components/ui/basic";
import { Dialog, toast, toastError } from "@/components/ui/overlay";
import { api, message } from "@/lib/api";
import type { Members, Project, Role } from "@/lib/types";
import { INVITATION } from "./by-mail";
import { Page } from "./shell";

const MAY: Record<Role, [string, string]> = { owner: ["Owner", "Everything, and who else gets in"], editor: ["Editor", "Reads, updates the code, shares notes and tours, writes reasons"], reader: ["Reader", "Reads, and keeps notes of their own"] };
const pick = "h-8 rounded-md border border-line-strong/60 bg-bg px-2 text-[0.8125rem]";

/** Who may see a project. The owner invites and removes; everybody else can look and leave. */
export function People({ project, open, onClose }: { project: Project; open: boolean; onClose: () => void }) {
  return <Dialog open={open} onOpenChange={(o) => { if (!o) onClose(); }} title={`People in ${project.name}`} description={project.role === "owner" ? "They see all repositories of this project. Conversations and progress stay private for each person." : `${project.owner} owns this project.`} wide testid="people">{open && <Inside project={project} onClose={onClose} />}</Dialog>;
}

function Inside({ project, onClose }: { project: Project; onClose: () => void }) {
  const key = ["project", project.id, "members"], q = useQuery({ queryKey: key, queryFn: ({ signal }) => api.get<Members>(`/projects/${project.id}/members`, undefined, signal) }), client = useQueryClient(), router = useRouter();
  const [role, setRole] = useState<Role>("reader"), [label, setLabel] = useState(""), [link, setLink] = useState(""), [busy, setBusy] = useState(false), mine = project.role === "owner", base = `/projects/${project.id}`;
  const run = async (f: () => Promise<unknown>) => { setBusy(true); try { await f(); await client.invalidateQueries({ queryKey: key }); return true; } catch (e) { toastError(e); return false; } finally { setBusy(false); } };
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (!q.data) return <SkeletonText lines={4} />;
  return (
    <div className="grid gap-6">
      <ul className="divide-y divide-line border-y border-line" data-testid="member-list">{q.data.members.map((m) => (
        <li key={m.id} className="flex items-center gap-3 py-2.5"><div className="min-w-0 flex-1"><p className="truncate font-medium">{m.name}{m.you && <span className="font-normal text-muted"> (you)</span>}</p>{m.email && <p className="truncate text-xs text-muted">{m.email}</p>}</div>
          {mine && m.role !== "owner" ? <><select aria-label={`Role of ${m.name}`} className={pick} value={m.role} disabled={busy} onChange={(e) => void run(() => api.patch(`${base}/members/${m.id}`, { role: e.target.value }))}><option value="reader">Reader</option><option value="editor">Editor</option></select><IconButton label={`Remove ${m.name}`} disabled={busy} onClick={() => void run(() => api.del(`${base}/members/${m.id}`))}><Trash2 className="size-3.5" /></IconButton></> : <span title={MAY[m.role][1]} className="text-[0.8125rem] text-muted">{MAY[m.role][0]}</span>}
        </li>))}</ul>
      {mine && <form className="grid gap-3" onSubmit={async (e) => { e.preventDefault(); await run(async () => { setLink((await api.post<{ link: string }>(`${base}/invitations`, { role, label: label.trim() })).link); setLabel(""); }); }}>
        <h3 className="font-semibold">Invite somebody</h3>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-[1fr_auto_auto] sm:items-end"><Field label="Who is it for?" htmlFor="invite-label"><Input id="invite-label" value={label} maxLength={120} placeholder="Only you see this" onChange={(e) => setLabel(e.target.value)} /></Field>
          <Field label="Role" htmlFor="invite-role"><select id="invite-role" className={`${pick} h-9`} value={role} onChange={(e) => setRole(e.target.value as Role)}><option value="reader">Reader</option><option value="editor">Editor</option></select></Field>
          <Button type="submit" variant="primary" busy={busy} data-testid="invite-make"><UserPlus className="size-4" />Make a link</Button></div>
        <p className="text-xs text-muted">{MAY[role][1]}.</p>
        {link && <div className="rounded-md border border-line bg-panel p-3" data-testid="invite-link"><p className="mb-2 text-[0.8125rem]">Send this link yourself. It works once, for seven days, and is not shown again.</p><div className="flex items-center gap-2"><code className="min-w-0 flex-1 truncate text-xs">{link}</code><Button size="sm" onClick={() => { void navigator.clipboard.writeText(link).then(() => toast("Link copied", "success"), () => toast("Mark the link and copy it yourself", "error")); }}><Copy className="size-3.5" />Copy</Button></div></div>}
      </form>}
      {q.data.invitations.length > 0 && <section><h3 className="mb-1 font-semibold">Open invitations</h3><ul className="divide-y divide-line">{q.data.invitations.map((i) => <li key={i.id} className="flex items-center gap-3 py-2 text-[0.8125rem]"><span className="min-w-0 flex-1 truncate">{i.label || "Without a name"}</span><span className="text-muted">{MAY[i.role][0]}, until {new Date(i.expires_at).toLocaleDateString()}</span><IconButton label="Take back this invitation" disabled={busy} onClick={() => void run(() => api.del(`${base}/invitations/${i.id}`))}><Trash2 className="size-3.5" /></IconButton></li>)}</ul></section>}
      {!mine && <Button className="w-fit" busy={busy} data-testid="leave-project" onClick={async () => { const me = q.data.members.find((m) => m.you)!; setBusy(true); try { await api.del(`${base}/members/${me.id}`); onClose(); router.push("/app/"); await client.invalidateQueries({ queryKey: ["projects"] }); } catch (e) { toastError(e); setBusy(false); } }}><LogOut className="size-4" />Leave this project</Button>}
    </div>
  );
}

interface Look { project: string; owner: string; role: Role; already: Role | null }

/** The page behind an invitation. The code survives signing in, and is forgotten when the tab is closed. */
export function Join() {
  const [code, setCode] = useState<string | null>(null), [look, setLook] = useState<Look | null>(null), [error, setError] = useState(""), [busy, setBusy] = useState(false), router = useRouter(), client = useQueryClient();
  useEffect(() => {
    const now = sessionStorage.getItem(INVITATION) ?? "";
    const read = async () => { if (now) try { setLook(await api.post<Look>("/invitations/look", { code: now })); } catch (e) { setError(message(e)); } setCode(now); };
    void read();
  }, []);
  const accept = async () => {
    setBusy(true);
    try { const { project_id } = await api.post<{ project_id: string }>("/invitations/accept", { code }); sessionStorage.removeItem(INVITATION); await client.invalidateQueries({ queryKey: ["projects"] }); router.replace(`/app/project/?project=${project_id}`); } catch (e) { setError(message(e)); setBusy(false); }
  };
  return (
    <Page narrow title="Invitation">
      {(code === "" && !look) || error ? <Empty title="This invitation cannot be used" action={<ButtonLink href="/app/">Your projects</ButtonLink>}>{error || "The link is not complete. Open it again from the message you got."}</Empty>
        : !look ? <SkeletonText lines={3} />
          : <div className="sheet p-7" data-testid="invitation"><h2 className="text-lg font-semibold">{look.owner} invites you to {look.project}</h2><p className="mt-1.5 max-w-prose text-muted">{look.already ? "You are in this project already." : `You come in as ${look.role === "editor" ? "an editor" : "a reader"}: ${MAY[look.role][1].toLowerCase()}. People in the project see your name.`}</p><Button className="mt-5" variant="primary" busy={busy} data-testid="invitation-accept" onClick={() => void accept()}>{look.already ? "Open the project" : "Join the project"}</Button></div>}
    </Page>
  );
}
