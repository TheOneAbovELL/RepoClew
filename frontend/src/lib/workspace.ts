import { create } from "zustand";
import { api, message, readError, url } from "./api";
import { local } from "./hooks";
import { codeHref } from "./links";
import { sameSelection, type Selection } from "./selection";
import { readEvents } from "./sse";
import { distance, pushStop, readTrail, sameStop, type Stop, type Trail } from "./trail";
import type { AskEvent, ChatMessage, Citation, Conversation } from "./types";

export type RightTab = "explain" | "context" | "flow" | "dependencies" | "learn" | "ask";
export type LeftTab = "files" | "search" | "outline" | "recent";
export type Pane = "files" | "code" | "explain";
export type FlowPart = "calls" | "inside" | "values";
/** The three questions of the Dependencies tab. */
export type LinkPart = "uses" | "change" | "needs";
/** A name whose uses are listed. It stays while the reader visits the places. */
export interface LookUp { id?: number; path: string; line: number; name: string; column?: number }
export type ValueView = "here" | "forward" | "backward";
interface Range { start: number; end: number }
/** A value that is being followed. It stays the same while the reader jumps along its steps. */
export interface Following { path: string; line: number; name: string; direction: "forward" | "backward"; step: number; /** A step was opened, so the place it began at is already behind in the history. */ moved?: boolean }
/** A folder or the whole system, when the right side talks about that instead of code. */
export interface Place { level: "folder" | "system"; key: string }

interface State {
  repo: string; path: string; tabs: string[]; recent: string[];
  /** What the right side talks about. Shared by all of its tabs. */
  selection: Selection | null;
  /** Lines that an explanation row or list entry points at right now. */
  pointed: Range | null;
  cursor: number; word: string;
  lookUp: LookUp | null; linkPart: LinkPart; following: Following | null; place: Place | null; trail: Trail;
  explainView: "story" | "words" | "behaviour"; flowPart: FlowPart; valueView: ValueView;
  /** What can be followed in the function at the cursor. Nothing is offered that is not in here. */
  values: { names: string[]; reason: string } | null;
  /** Files can be read, but the version is still being analysed. */
  early: boolean;
  reveal: (Range & { path: string; nonce: number }) | null;
  right: RightTab; left: LeftTab; pane: Pane; leftOpen: boolean; folder: string;
}
export const useWork = create<State>(() => ({ repo: "", path: "", tabs: [], recent: [], selection: null, pointed: null, cursor: 1, word: "", lookUp: null, linkPart: "uses", following: null, place: null, trail: { stops: [], at: -1 }, explainView: "story", flowPart: "calls", valueView: "here", values: null, early: false, reveal: null, right: "explain", left: "files", pane: "code", leftOpen: true, folder: "" }));
const get = useWork.getState, set = useWork.setState;
let nonce = 0;

const key = (repo: string) => `cs-work-${repo}`;
function remember() {
  const { repo, tabs, recent } = get();
  local.set(key(repo), JSON.stringify({ tabs, recent }));
}
// The trail belongs to one browser tab, like the history it mirrors.
const trailKey = (repo: string) => `cs-trail-${repo}`;
function setTrail(trail: Trail) {
  set({ trail });
  try { sessionStorage.setItem(trailKey(get().repo), JSON.stringify(trail)); } catch { /* Private mode: the trail lasts until the page is reloaded. */ }
}
const stopOf = (s: Selection, linked: boolean): Omit<Stop, "id"> => ({ path: s.path, start: s.start, end: s.end, whole: s.whole, linked });
const stopHere = (t: Trail): number => { const id = (window.history.state as { csStop?: number } | null)?.csStop; return t.stops.findIndex((s) => s.id === id); };
const mark = () => { const { trail } = get(); return { csStop: trail.stops[trail.at]?.id }; };

export function enter(repo: string) {
  if (get().repo === repo) return;
  let saved: { tabs?: unknown; recent?: unknown } = {};
  try { saved = JSON.parse(local.get(key(repo)) ?? "{}") as typeof saved; } catch { /* Start fresh. */ }
  const list = (v: unknown) => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string").slice(0, 20) : []);
  let trail: string | null = null;
  try { trail = sessionStorage.getItem(trailKey(repo)); } catch { /* Start fresh. */ }
  set({ repo, path: "", tabs: list(saved.tabs), recent: list(saved.recent), selection: null, pointed: null, cursor: 1, word: "", lookUp: null, following: null, place: null, trail: readTrail(trail), reveal: null, folder: "" });
  newChat();
}

/** Makes the address the page was opened with, or moved back to, the current state. */
export function follow(path: string, start: number, end: number) {
  const s = get();
  const selection: Selection = start ? { path, start, end: Math.max(start, end), whole: false } : { path, start: 1, end: 1, whole: true };
  const { trail } = s, at = stopHere(trail), here = stopOf(selection, false);
  if (sameStop(trail.stops[at], here)) { if (at !== trail.at) setTrail({ ...trail, at }); }
  else { // Opened by a link from another page: a new stop, and the history entry learns its number.
    setTrail(sameStop(trail.stops[trail.at], here) ? trail : pushStop(trail, here));
    window.history.replaceState({ ...window.history.state, ...mark() }, "", window.location.href);
  }
  if (s.path === path && sameSelection(s.selection, selection)) return;
  set({
    path, selection, place: null, pointed: null, cursor: start || 1, reveal: start ? { path, start, end: selection.end, nonce: ++nonce } : null,
    tabs: s.tabs.includes(path) ? s.tabs : [...s.tabs.slice(-11), path], recent: [path, ...s.recent.filter((p) => p !== path)].slice(0, 20),
  });
  remember();
}

const inWorkspace = () => window.location.pathname.startsWith("/app/workspace");
let leave = (href: string) => window.location.assign(href);
/** How other pages get to the workspace. The frame sets it, because only a component can reach the router. */
export const onLeave = (go: (href: string) => void) => { leave = go; };

/** Opens a place in the code. The address changes, so the browser's back button returns to where you were.
 * With `quiet`, it takes the place of the stop before it: for steps that belong to one walk. */
export function openCode(path: string, start = 0, end = start, quiet = false) {
  if (!inWorkspace()) return leave(codeHref(new URLSearchParams(window.location.search).get("repo") ?? get().repo, path, start || undefined, end));
  const { repo, path: now, selection } = get(), href = codeHref(repo, path, start || undefined, end);
  const target: Selection = { path, start: start || 1, end: Math.max(start || 1, end), whole: !start };
  set({ pane: "code", place: null });
  if (now === path && sameSelection(selection, target)) {
    if (start) set({ reveal: { path, start, end: target.end, nonce: ++nonce } });
    return;
  }
  const stop = stopOf(target, true), { trail } = get();
  if (quiet && trail.at >= 0) {
    const old = trail.stops[trail.at]!;
    setTrail({ at: trail.at, stops: [...trail.stops.slice(0, trail.at), { ...stop, id: old.id, linked: old.linked }] });
    window.history.replaceState(mark(), "", href);
    return;
  }
  setTrail(pushStop(trail, stop));
  window.history.pushState(mark(), "", href);
}

/** Moves the editor to a line without changing what is selected. */
export const goTo = (path: string, start: number, end = start) => set({ pane: "code", cursor: start, reveal: { path, start, end, nonce: ++nonce } });

/** Goes to a stop of the trail. The browser's own history is used when it holds the way there. */
export function goToStop(to: number) {
  const { trail } = get(), stop = trail.stops[to], steps = distance(trail, to);
  if (!stop || to === trail.at) return;
  set({ pane: "code" });
  if (steps === null) openCode(stop.path, stop.whole ? 0 : stop.start, stop.end);
  else window.history.go(steps);
}
/** Gives the current stop the name of the function it is in, once that is known. */
export function nameStop(name: string) {
  const { trail } = get(), stop = trail.stops[trail.at];
  if (stop && stop.name !== name) setTrail({ ...trail, stops: trail.stops.map((s, i) => (i === trail.at ? { ...s, name } : s)) });
}

/** Changes what is explained without moving the editor. */
export function select(start: number, end: number, whole = false) {
  const { path, selection, repo, trail } = get();
  const next: Selection = { path, start, end, whole };
  if (!path) return;
  if (sameSelection(selection, next)) { if (get().place) set({ place: null }); return; }
  set({ selection: next, place: null, pointed: null });
  if (trail.at >= 0) setTrail({ ...trail, stops: trail.stops.map((s, i) => (i === trail.at ? { ...stopOf(next, !!s.linked), id: s.id } : s)) });
  window.history.replaceState(mark(), "", whole ? codeHref(repo, path) : codeHref(repo, path, start, end));
}

/** Follows a value from where it stands, forward or backward, through every function it passes. */
export function followValue(path: string, line: number, name: string, direction: "forward" | "backward") {
  set({ following: { path, line, name, direction, step: 0 }, flowPart: "values", valueView: direction, right: "flow", pane: "explain", place: null });
}
/** Opens a step of the value that is being followed. All steps share one stop of the trail, so one step back leads to where it began. */
export function goToStep(step: number, at: { path: string; line: number }) {
  const { following } = get();
  if (!following) return;
  set({ following: { ...following, step, moved: true } });
  openCode(at.path, at.line, at.line, following.moved);
}
/** Lists the uses of a name, or of the selection again when nothing is given. */
export const lookUp = (at: LookUp | null) => set(at ? { lookUp: at, linkPart: "uses", right: "dependencies", pane: "explain", place: null } : { lookUp: null });
export const showLinks = (linkPart: LinkPart) => set({ linkPart, lookUp: null, right: "dependencies", pane: "explain" });
export const stopFollowing = () => set({ following: null, valueView: "here" });
/** Shows the Execution flow tab opened at one of its parts. */
export const showFlow = (flowPart: FlowPart) => { set({ flowPart }); showRight("flow"); };

export function closeTab(path: string) {
  const { tabs, path: now } = get(), i = tabs.indexOf(path), rest = tabs.filter((t) => t !== path);
  set({ tabs: rest });
  remember();
  const next = rest[Math.min(i, rest.length - 1)];
  if (path === now && next) openCode(next);
}
export const showRight = (right: RightTab) => set({ right, pane: "explain" });
export const showLeft = (left: LeftTab) => set({ left, leftOpen: true, pane: "files" });
export const point = (pointed: Range | null) => set({ pointed });

// ---- assistant ------------------------------------------------------------------
interface Chat { id: string; messages: ChatMessage[]; live: { text: string; citations: Citation[]; engine: string; stop: AbortController } | null; history: Conversation[] | null }
export const useChat = create<Chat>(() => ({ id: "", messages: [], live: null, history: null }));
let local_id = -1, opening = 0;

/** The browser's own words for a lost connection, such as "Failed to fetch", help nobody. */
export const broken = (e: unknown, begun: boolean): string => (e instanceof TypeError ? (begun ? "The connection broke before the answer was complete. Ask again to get all of it." : "RepoWeave could not be reached. Check your connection, then ask again.") : message(e));

/** Lives outside the panel, so an answer keeps arriving while another tab is open. */
export async function ask(question: string, selection: Selection | null) {
  const repo = get().repo, stop = new AbortController();
  if (useChat.getState().live) return;
  opening += 1;
  const add = (m: Omit<ChatMessage, "id">, id?: number) => useChat.setState((s) => ({ messages: [...s.messages, { id: id ?? local_id--, ...m }] }));
  const current = () => useChat.getState().live?.stop === stop;
  add({ role: "user", content: question, citations: [], engine: "" });
  useChat.setState({ live: { text: "", citations: [], engine: "", stop } });
  let finished = false;
  try {
    const res = await fetch(url(`/repositories/${repo}/ask`, { conversation_id: useChat.getState().id }), {
      method: "POST", signal: stop.signal, headers: { "Content-Type": "application/json", "X-RepoWeave": "1" },
      body: JSON.stringify({ question, selection: selection && !selection.whole ? { path: selection.path, start: selection.start, end: selection.end } : selection ? { path: selection.path, start: 1, end: 1 } : null }),
    });
    if (!res.ok || !res.body) throw await readError(res);
    for await (const e of readEvents<AskEvent>(res.body)) {
      if (!current()) return;
      const live = useChat.getState().live!;
      if (e.type === "start") useChat.setState({ id: e.conversation_id });
      else if (e.type === "meta") useChat.setState({ live: { ...live, citations: e.citations, engine: e.engine } });
      else if (e.type === "text") useChat.setState({ live: { ...live, text: live.text + e.text } });
      else if (e.type === "done") { finished = true; add({ role: "assistant", content: e.content, citations: e.citations, engine: e.engine, notice: e.notice, plan: e.plan }, e.id); }
      else throw new Error(e.message);
    }
    if (!finished) throw new Error("The connection closed before the answer was complete.");
  } catch (e) {
    if (!current()) return;
    const live = useChat.getState().live!, stopped = e instanceof DOMException && e.name === "AbortError";
    if (!finished) add({ role: "assistant", content: live.text, citations: live.citations, engine: live.engine, notice: stopped ? "Stopped. This answer was not saved." : broken(e, !!live.text) });
  } finally {
    if (current()) useChat.setState({ live: null });
  }
}
export function newChat() {
  opening += 1; // A conversation that is still being fetched must not replace this one.
  useChat.getState().live?.stop.abort();
  useChat.setState({ id: "", messages: [], live: null });
}
export async function openChat(id: string) {
  newChat();
  const mine = opening, c = await api.get<{ id: string; messages: ChatMessage[] }>(`/repositories/${get().repo}/conversations/${id}`);
  if (mine === opening) useChat.setState({ id: c.id, messages: c.messages });
}
