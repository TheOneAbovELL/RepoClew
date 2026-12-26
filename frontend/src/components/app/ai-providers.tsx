"use client";
import { rich, say } from "@/lib/say";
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
      {!d.vendors.length ? <p className="text-[0.8125rem] text-muted">{say("ai-providers.this-server-does-not-let-people")}</p>
        : adding || !d.providers.length ? <Add vendors={d.vendors} done={(id, names) => { if (id && names) found(id, names); setAdding(false); }} first={!d.providers.length} />
        : <Button className="w-fit" onClick={() => setAdding(true)} data-testid="ai-add">{say("ai-providers.add-another-provider")}</Button>}
    </div>
  );
}

function Receivers({ d }: { d: AiProviders }) {
  const [first, ...rest] = d.receivers, some = `${num(d.repositories)} ${d.repositories === 1 ? "repository" : "repositories"}`;
  return (
    <p className="border-l-2 border-marker-text pl-3 text-[0.8125rem]" data-testid="ai-receivers">
      {!first ? <><span className="font-medium">{say("ai-providers.no-code-leaves-this-server")}</span> <span className="text-muted">{say("ai-providers.everything-is-explained-and-answered-by")}</span></>
        : <><span className="font-medium">{d.repositories ? say("ai-providers.code-from-goes-to", some, first) : say("ai-providers.is-ready-but-receives-nothing-yet", first)}</span>{rest.length > 0 && <span className="font-medium">{say("ai-providers.and-to-when-that-fails", rest.join(" or "))}</span>}<span className="text-muted">{d.repositories ? say("ai-providers.when-you-ask-for-an-explanation") : say("ai-providers.switch-ai-on-in-the-overview")}{d.shared ? say("ai-providers.the-operator-of-this-server-set") : ""}</span></>}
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
      <div className="grid gap-1.5"><label htmlFor="ai-vendor" className="text-[0.8125rem] font-medium">{say("ai-providers.provider")}</label><select id="ai-vendor" data-testid="ai-vendor" className={selectClass} value={v.id} onChange={(e) => { setVendor(e.target.value); setError(""); }}>{vendors.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select>
        <p className="text-xs text-muted">{v.note}{v.local ? "" : say("ai-providers.prices-and-limits-are-set-by")}</p></div>
      {v.own_address && <Field label={say("ai-providers.address")} htmlFor="ai-address" hint={v.id === "ollama" ? say("ai-providers.where-ollama-runs-seen-from-this") : say("ai-providers.the-part-before-chat-completions")}><Input key={v.id} id="ai-address" name="address" defaultValue={v.base_url} required placeholder="http://localhost:8001/v1" spellCheck={false} data-testid="ai-address" /></Field>}
      {(v.needs_key || v.id === "custom") && <Field label={v.needs_key ? say("ai-providers.key") : say("ai-providers.key-if-the-server-wants-one")} htmlFor="ai-key" hint={say("ai-providers.stored-encrypted-on-this-server-it")}><Input id="ai-key" name="key" type="password" autoComplete="off" required={v.needs_key} data-testid="ai-key" /></Field>}
      {v.keys_at && <p className="text-xs text-muted">{rich("ai-providers.make-a-key-at", <a className="text-text underline underline-offset-3" href={v.keys_at} target="_blank" rel="noreferrer">{v.keys_at.replace("https://", "")}</a>)}</p>}
      {error && <p role="alert" className="text-[0.8125rem] text-danger">{error}</p>}
      <div className="flex gap-2"><Button type="submit" variant="primary" busy={busy} data-testid="ai-save">{say("ai-providers.save-and-look-for-models")}</Button>{!first && <Button onClick={() => done()}>{say("ai-providers.cancel")}</Button>}</div>
    </form>
  );
}

const STATUS: Record<string, string> = { ok: "Working", key: "Key refused", model: say("ai-providers.model-not-found"), limit: say("ai-providers.limit-reached"), credit: say("ai-providers.no-credit-left"), down: say("ai-providers.not-reachable") };

function Row({ p, index, models, found }: { p: AiProvider; index: number; models: string[] | undefined; found: (names: string[]) => void }) {
  const save = useSave(), [busy, setBusy] = useState(false), [removing, setRemoving] = useState(false), id = `ai-${p.id}`;
  const patch = (change: Record<string, unknown>) => save(() => api.patch(`/ai/providers/${p.id}`, change));
  const check = async () => { setBusy(true); await save(async () => { const c = await api.post<AiCheck>(`/ai/providers/${p.id}/check`); found(c.models); if (c.ok) toast(say("ai-providers.answers-models-to-choose-from", p.name, num(c.models.length)), "success"); else toast(c.text); }); setBusy(false); };
  const limits = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget), key = String(f.get("key") ?? "").trim(), form = e.currentTarget;
    if (await patch({ input_tokens: Number(f.get("input")) || 0, daily_tokens: Number(f.get("daily")) || 0, ...(key ? { key } : {}) })) { toast("Saved", "success"); (form.elements.namedItem("key") as HTMLInputElement | null)?.form?.reset(); }
  };
  return (
    <div className="grid gap-3 rounded-lg border border-line bg-panel p-5" data-testid="ai-provider" data-vendor={p.vendor}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <p className="font-medium">{p.name}</p>
        <p className="text-xs text-muted">{p.has_key ? say("ai-providers.key-2", p.key_hint ? `ending in ${p.key_hint}` : "stored") : say("ai-providers.no-key")}{p.vendor === "custom" || p.vendor === "ollama" ? `, ${p.base_url}` : ""}</p>
        <div className="ml-auto flex items-center gap-2 text-xs text-muted"><span>{p.enabled ? say("ai-providers.on") : say("ai-providers.off")}</span><Switch label={say("ai-providers.use", p.name)} testid="ai-enabled" checked={p.enabled} onChange={(on) => void patch({ enabled: on })} /></div>
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Model id={`${id}-model`} label={say("ai-providers.model")} testid="ai-model" value={p.model} models={models} empty={say("ai-providers.choose-a-model")} save={(model) => void patch({ model })} />
        <Model id={`${id}-fast`} label={say("ai-providers.model-for-short-tasks")} testid="ai-fast" value={p.fast_model} models={models} empty={say("ai-providers.the-same")} save={(fast_model) => void patch({ fast_model })} />
      </div>
      {!p.model && <p className="text-[0.8125rem]">{say("ai-providers.choose-a-model-to-start-using")}{!models && say("ai-providers.check-the-connection-to-see-the")}</p>}
      <p className="text-xs text-muted" data-testid="ai-status">{p.paused_seconds > 0 ? say("ai-providers.limit-reached-it-is-left-alone", p.paused_seconds < 90 ? say("ai-providers.seconds", p.paused_seconds) : say("ai-providers.minutes", Math.round(p.paused_seconds / 60))) : p.status ? `${STATUS[p.status] ?? "Problem"}${p.status_at ? `, ${ago(p.status_at)}` : ""}. ${p.status !== "ok" ? p.status_text : ""} ` : say("ai-providers.not-checked-yet")}{num(p.used_today)}{rich("ai-providers.tokens-in-the-last-24-hours", p.daily_tokens ? ` of ${num(p.daily_tokens)}` : "")}</p>
      {index > 0 && <label className="flex items-start gap-2.5 text-[0.8125rem]"><input type="checkbox" className="mt-0.5" checked={p.fallback} data-testid="ai-fallback" onChange={(e) => void patch({ fallback: e.target.checked })} /><span>{say("ai-providers.use-it-when-the-one-before")}<span className="block text-xs text-muted">{p.local ? say("ai-providers.it-runs-in-your-own-network") : say("ai-providers.would-then-see-your-code-as", p.name)}</span></span></label>}
      <details className="text-[0.8125rem]">
        <summary className="w-fit rounded-sm text-muted hover:text-text">{say("ai-providers.limits-and-key")}</summary>
        <form onSubmit={(e) => void limits(e)} className="mt-3 grid gap-3 border-l border-line pl-4" autoComplete="off">
          <Field label={say("ai-providers.most-tokens-in-24-hours")} htmlFor={`${id}-daily`} hint={say("ai-providers.repoclew-stops-using-this-provider-when")}><Input id={`${id}-daily`} name="daily" type="number" min={0} step={1000} defaultValue={p.daily_tokens} data-testid="ai-daily" /></Field>
          <Field label={say("ai-providers.most-tokens-in-one-request")} htmlFor={`${id}-input`} hint={say("ai-providers.0-means-what-suits-this-provider", num(p.usual_input_tokens))}><Input id={`${id}-input`} name="input" type="number" min={0} step={500} defaultValue={p.input_tokens} /></Field>
          <Field label={say("ai-providers.new-key")} htmlFor={`${id}-key`} hint={say("ai-providers.leave-it-empty-to-keep-the")}><Input id={`${id}-key`} name="key" type="password" autoComplete="off" /></Field>
          <Button type="submit" className="w-fit">{say("ai-providers.save")}</Button>
        </form>
      </details>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" busy={busy} onClick={() => void check()} data-testid="ai-check">{say("ai-providers.check-the-connection")}</Button>
        {index > 0 && <Button size="sm" onClick={() => void patch({ first: true })} data-testid="ai-first">{say("ai-providers.use-it-first")}</Button>}
        <Button size="sm" onClick={() => setRemoving(true)} data-testid="ai-remove">{say("ai-providers.remove")}</Button>
      </div>
      <Confirm open={removing} onOpenChange={setRemoving} title={say("ai-providers.remove-2", p.name)} action={say("ai-providers.remove")} onConfirm={async () => { await api.del(`/ai/providers/${p.id}`); await save(async () => {}); }}>{say("ai-providers.its-key-is-deleted-from-this")}</Confirm>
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
