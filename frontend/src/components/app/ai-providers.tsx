"use client";
import { useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Button, ErrorState, Field, Input, selectClass, SkeletonText, Switch } from "@/components/ui/basic";
import { Confirm, toast, toastError } from "@/components/ui/overlay";
import { api, message } from "@/lib/api";
import { ago, num } from "@/lib/format";
import { useAiProviders } from "@/lib/hooks";
import type { AiCheck, AiProvider, AiProviders, AiVendor } from "@/lib/types";

/** Providers with a key of one's own. The key is written here once and never shown again. */
export function ProviderSettings() {
  const q = useAiProviders(), d = q.data, [adding, setAdding] = useState(false), [models, setModels] = useState<Record<string, string[]>>({});
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (!d) return <SkeletonText lines={3} />;
  const found = (id: string, names: string[]) => setModels((m) => ({ ...m, [id]: names }));
  return (
    <div className="grid gap-5" data-testid="ai-providers">
      <Receivers d={d} />
      {d.providers.length > 0 && <ol className="grid gap-3">{d.providers.map((p, i) => <li key={p.id}><Row p={p} index={i} models={models[p.id]} found={(names) => found(p.id, names)} /></li>)}</ol>}
      {!d.vendors.length ? <p className="text-[0.8125rem] text-muted">This server does not let people add providers of their own.</p>
        : adding || !d.providers.length ? <Add vendors={d.vendors} done={(id, names) => { if (id && names) found(id, names); setAdding(false); }} first={!d.providers.length} />
        : <Button className="w-fit" onClick={() => setAdding(true)} data-testid="ai-add">Add another provider</Button>}
    </div>
  );
}

function Receivers({ d }: { d: AiProviders }) {
  const [first, ...rest] = d.receivers, some = `${num(d.repositories)} ${d.repositories === 1 ? "repository" : "repositories"}`;
  return (
    <p className="border-l-2 border-marker-text pl-3 text-[0.8125rem]" data-testid="ai-receivers">
      {!first ? <><span className="font-medium">No code leaves this server.</span> <span className="text-muted">Everything is explained and answered by static analysis.</span></>
        : <><span className="font-medium">{d.repositories ? `Code from ${some} goes to ${first}` : `${first} is ready, but receives nothing yet`}</span>{rest.length > 0 && <span className="font-medium">{`, and to ${rest.join(" or ")} when that fails`}</span>}<span className="text-muted">{d.repositories ? ", when you ask for an explanation, an answer or a document. Each repository has its own switch on its overview." : ". Switch AI on in the overview of a repository to use it there."}{d.shared ? " The operator of this server set this provider up for everyone." : ""}</span></>}
    </p>
  );
}

function useSave() {
  const client = useQueryClient();
  return async (work: () => Promise<unknown>): Promise<boolean> => {
    try { await work(); return true; } catch (e) { toastError(e); return false; } finally { await client.invalidateQueries({ queryKey: ["ai-providers"] }); }
  };
}

function Add({ vendors, done, first }: { vendors: AiVendor[]; done: (id?: string, models?: string[]) => void; first: boolean }) {
  const [vendor, setVendor] = useState(vendors[0]!.id), [busy, setBusy] = useState(false), [error, setError] = useState(""), client = useQueryClient(), v = vendors.find((x) => x.id === vendor) ?? vendors[0]!;
  const save = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    setBusy(true);
    setError("");
    try {
      const p = await api.post<AiProvider>("/ai/providers", { vendor: v.id, key: String(form.get("key") ?? ""), base_url: String(form.get("address") ?? "") });
      const c = await api.post<AiCheck>(`/ai/providers/${p.id}/check`);
      if (!c.ok) toast(c.text);
      done(p.id, c.models);
    } catch (err) { setError(message(err)); } finally { setBusy(false); await client.invalidateQueries({ queryKey: ["ai-providers"] }); }
  };
  return (
    <form onSubmit={(e) => void save(e)} className="grid gap-4 rounded-lg border border-line bg-panel p-5" data-testid="ai-add-form" autoComplete="off">
      <div className="grid gap-1.5"><label htmlFor="ai-vendor" className="text-[0.8125rem] font-medium">Provider</label><select id="ai-vendor" data-testid="ai-vendor" className={selectClass} value={v.id} onChange={(e) => { setVendor(e.target.value); setError(""); }}>{vendors.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select>
        <p className="text-xs text-muted">{v.note}{v.local ? "" : " Prices and limits are set by the provider, not by RepoClew."}</p></div>
      {v.own_address && <Field label="Address" htmlFor="ai-address" hint={v.id === "ollama" ? "Where Ollama runs, seen from this server." : "The part before /chat/completions."}><Input key={v.id} id="ai-address" name="address" defaultValue={v.base_url} required placeholder="http://localhost:8001/v1" spellCheck={false} data-testid="ai-address" /></Field>}
      {(v.needs_key || v.id === "custom") && <Field label={v.needs_key ? "Key" : "Key, if the server wants one"} htmlFor="ai-key" hint="Stored encrypted on this server. It is not shown again and never reaches the browser."><Input id="ai-key" name="key" type="password" autoComplete="off" required={v.needs_key} data-testid="ai-key" /></Field>}
      {v.keys_at && <p className="text-xs text-muted">Make a key at <a className="text-text underline underline-offset-3" href={v.keys_at} target="_blank" rel="noreferrer">{v.keys_at.replace("https://", "")}</a>.</p>}
      {error && <p role="alert" className="text-[0.8125rem] text-danger">{error}</p>}
      <div className="flex gap-2"><Button type="submit" variant="primary" busy={busy} data-testid="ai-save">Save and look for models</Button>{!first && <Button onClick={() => done()}>Cancel</Button>}</div>
    </form>
  );
}

const STATUS: Record<string, string> = { ok: "Working", key: "Key refused", model: "Model not found", limit: "Limit reached", credit: "No credit left", down: "Not reachable" };

function Row({ p, index, models, found }: { p: AiProvider; index: number; models: string[] | undefined; found: (names: string[]) => void }) {
  const save = useSave(), [busy, setBusy] = useState(false), [removing, setRemoving] = useState(false), id = `ai-${p.id}`;
  const patch = (change: Record<string, unknown>) => save(() => api.patch(`/ai/providers/${p.id}`, change));
  const check = async () => { setBusy(true); await save(async () => { const c = await api.post<AiCheck>(`/ai/providers/${p.id}/check`); found(c.models); if (c.ok) toast(`${p.name} answers. ${num(c.models.length)} models to choose from.`, "success"); else toast(c.text); }); setBusy(false); };
  const limits = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget), key = String(f.get("key") ?? "").trim(), form = e.currentTarget;
    if (await patch({ input_tokens: Number(f.get("input")) || 0, daily_tokens: Number(f.get("daily")) || 0, ...(key ? { key } : {}) })) { toast("Saved", "success"); (form.elements.namedItem("key") as HTMLInputElement | null)?.form?.reset(); }
  };
  return (
    <div className="grid gap-3 rounded-lg border border-line bg-panel p-5" data-testid="ai-provider" data-vendor={p.vendor}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <p className="font-medium">{p.name}</p>
        <p className="text-xs text-muted">{p.has_key ? `Key ${p.key_hint ? `ending in ${p.key_hint}` : "stored"}` : "No key"}{p.vendor === "custom" || p.vendor === "ollama" ? `, ${p.base_url}` : ""}</p>
        <div className="ml-auto flex items-center gap-2 text-xs text-muted"><span>{p.enabled ? "On" : "Off"}</span><Switch label={`Use ${p.name}`} testid="ai-enabled" checked={p.enabled} onChange={(on) => void patch({ enabled: on })} /></div>
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Model id={`${id}-model`} label="Model" testid="ai-model" value={p.model} models={models} empty="Choose a model" save={(model) => void patch({ model })} />
        <Model id={`${id}-fast`} label="Model for short tasks" testid="ai-fast" value={p.fast_model} models={models} empty="The same" save={(fast_model) => void patch({ fast_model })} />
      </div>
      {!p.model && <p className="text-[0.8125rem]">Choose a model to start using this provider.{!models && " Check the connection to see the list."}</p>}
      <p className="text-xs text-muted" data-testid="ai-status">{p.paused_seconds > 0 ? `Limit reached. It is left alone for ${p.paused_seconds < 90 ? `${p.paused_seconds} seconds` : `${Math.round(p.paused_seconds / 60)} minutes`}. ` : p.status ? `${STATUS[p.status] ?? "Problem"}${p.status_at ? `, ${ago(p.status_at)}` : ""}. ${p.status !== "ok" ? p.status_text : ""} ` : "Not checked yet. "}{num(p.used_today)}{p.daily_tokens ? ` of ${num(p.daily_tokens)}` : ""} tokens in the last 24 hours.</p>
      {index > 0 && <label className="flex items-start gap-2.5 text-[0.8125rem]"><input type="checkbox" className="mt-0.5" checked={p.fallback} data-testid="ai-fallback" onChange={(e) => void patch({ fallback: e.target.checked })} /><span>Use it when the one before it fails<span className="block text-xs text-muted">{p.local ? "It runs in your own network." : `${p.name} would then see your code as well, and it may cost money.`}</span></span></label>}
      <details className="text-[0.8125rem]">
        <summary className="w-fit rounded-sm text-muted hover:text-text">Limits and key</summary>
        <form onSubmit={(e) => void limits(e)} className="mt-3 grid gap-3 border-l border-line pl-4" autoComplete="off">
          <Field label="Most tokens in 24 hours" htmlFor={`${id}-daily`} hint="RepoClew stops using this provider when it is reached. 0 means no limit here."><Input id={`${id}-daily`} name="daily" type="number" min={0} step={1000} defaultValue={p.daily_tokens} data-testid="ai-daily" /></Field>
          <Field label="Most tokens in one request" htmlFor={`${id}-input`} hint={`0 means what suits this provider: ${num(p.usual_input_tokens)}. More code gives better answers, but uses up limits faster.`}><Input id={`${id}-input`} name="input" type="number" min={0} step={500} defaultValue={p.input_tokens} /></Field>
          <Field label="New key" htmlFor={`${id}-key`} hint="Leave it empty to keep the present one."><Input id={`${id}-key`} name="key" type="password" autoComplete="off" /></Field>
          <Button type="submit" className="w-fit">Save</Button>
        </form>
      </details>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" busy={busy} onClick={() => void check()} data-testid="ai-check">Check the connection</Button>
        {index > 0 && <Button size="sm" onClick={() => void patch({ first: true })} data-testid="ai-first">Use it first</Button>}
        <Button size="sm" onClick={() => setRemoving(true)} data-testid="ai-remove">Remove</Button>
      </div>
      <Confirm open={removing} onOpenChange={setRemoving} title={`Remove ${p.name}?`} action="Remove" onConfirm={async () => { await api.del(`/ai/providers/${p.id}`); await save(async () => {}); }}>Its key is deleted from this server. To make the key useless everywhere, also delete it at the provider.</Confirm>
    </div>
  );
}

function Model({ id, label, value, models, empty, save, testid }: { id: string; label: string; value: string; models: string[] | undefined; empty: string; save: (name: string) => void; testid: string }) {
  const names = models?.length ? (value && !models.includes(value) ? [value, ...models] : models) : null;
  return (
    <div className="grid gap-1.5">
      <label htmlFor={id} className="text-xs font-medium">{label}</label>
      {names ? <select id={id} data-testid={testid} className={selectClass} value={value} onChange={(e) => save(e.target.value)}><option value="">{empty}</option>{names.map((n) => <option key={n}>{n}</option>)}</select>
        : <Input id={id} key={value} data-testid={testid} defaultValue={value} placeholder={empty} spellCheck={false} onBlur={(e) => { const v = e.target.value.trim(); if (v !== value) save(v); }} />}
    </div>
  );
}
