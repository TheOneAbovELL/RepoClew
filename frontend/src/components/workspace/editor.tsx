"use client";
import { say } from "@/lib/say";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import type { editor as E, IDisposable, IRange, Uri } from "monaco-editor";
import { useEffect, useRef, useState } from "react";
import { ErrorState, Skeleton } from "@/components/ui/basic";
import { toast } from "@/components/ui/overlay";
import { api, message } from "@/lib/api";
import { fileQuery, useDark, useRepoData } from "@/lib/hooks";
import { applyMonacoTheme, loadMonaco, type M } from "@/lib/monaco";
import { notAnalysed } from "@/lib/format";
import { enclosing, linesOf, widen } from "@/lib/selection";
import { has, type Definition, type FileData, type Note, type References } from "@/lib/types";
import { followValue, lookUp, openCode, select, showLinks, showRight, useWork } from "@/lib/workspace";
import { IS_FUNCTION, IS_TYPE } from "./scope";

/** Where names cannot be resolved, the editor must not offer to go to a definition. Such files get a scheme without those commands. */
const LINKED = "repoclew", PLAIN = "repoclew-text";
function modelOf(m: M, repo: string, f: FileData) {
  const linked = f.complete !== false && !notAnalysed(f.note) && has(f.capabilities.definitions);
  const uri = m.Uri.from({ scheme: linked ? LINKED : PLAIN, authority: repo, path: `/${f.path}` }), had = m.editor.getModel(uri);
  if (had) { if (had.getValue() !== f.content.replace(/\r\n/g, "\n") && had.getValue() !== f.content) had.setValue(f.content); return had; }
  return m.editor.createModel(f.content, f.monaco, uri);
}

const definition = (client: QueryClient, repo: string, path: string, line: number, name: string, column: number) =>
  client.fetchQuery({ queryKey: ["repo", repo, "definition", path, line, name, column], queryFn: () => api.get<Definition>(`/repositories/${repo}/definition`, { path, line, name, column }), staleTime: Infinity });

/** Runs a few at a time, so that a name used everywhere does not hold up everything else. */
async function inTurn<T>(items: T[], run: (x: T) => Promise<unknown>, most = 3) {
  const queue = [...items];
  await Promise.all(Array.from({ length: most }, async () => { for (let x = queue.shift(); x !== undefined; x = queue.shift()) await run(x); }));
}
const MOST_FILES = 20;

/** Go to definition, references and hover cards, answered by the index instead of a language server. */
function provide(m: M, client: QueryClient): IDisposable[] {
  const at = (model: E.ITextModel, line: number, column: number) => {
    const word = model.getWordAtPosition({ lineNumber: line, column });
    return model.uri.scheme === LINKED && word && !useWork.getState().early ? { repo: model.uri.authority, path: model.uri.path.slice(1), word } : null;
  };
  const only = { scheme: LINKED };
  return [
    m.languages.registerDefinitionProvider(only, {
      async provideDefinition(model, pos) {
        const x = at(model, pos.lineNumber, pos.column);
        if (!x) return null;
        try {
          const { definition: d, candidates } = await definition(client, x.repo, x.path, pos.lineNumber, x.word.word, x.word.startColumn);
          const list = (d ? [d] : (candidates ?? [])).slice(0, 8), out: { uri: Uri; range: IRange }[] = []; // Several when the source does not settle which one is meant.
          await inTurn(list, async (s) => { out.push({ uri: modelOf(m, x.repo, await client.fetchQuery(fileQuery(x.repo, s.path))).uri, range: new m.Range(s.start, 1, s.start, 1) }); }); // A target needs a model before the editor can show or open it.
          return out;
        } catch { return null; }
      },
    }),
    m.languages.registerReferenceProvider(only, {
      async provideReferences(model, pos) {
        const x = at(model, pos.lineNumber, pos.column);
        if (!x) return null;
        try {
          const { definition: d } = await definition(client, x.repo, x.path, pos.lineNumber, x.word.word, x.word.startColumn), ask = { path: x.path, line: pos.lineNumber, name: x.word.word, column: x.word.startColumn };
          const found = await client.fetchQuery({ queryKey: ["repo", x.repo, "references", ask], queryFn: () => api.get<References>(`/repositories/${x.repo}/references`, ask), staleTime: Infinity }), name = x.word.word;
          const near = found.files.flatMap((f) => f.links.map((l) => ({ path: f.path, line: l.line })));
          const files = [...new Set([...(d ? [d.path] : []), ...near.map((v) => v.path)])].slice(0, MOST_FILES), models = new Map<string, E.ITextModel>();
          await inTurn(files, async (path) => { models.set(path, modelOf(m, x.repo, await client.fetchQuery(fileQuery(x.repo, path)))); });
          return [...(d ? [{ path: d.path, line: d.start }] : []), ...near].flatMap((v) => {
            const model = models.get(v.path);
            if (!model || v.line > model.getLineCount()) return [];
            const col = model.getLineContent(v.line).search(new RegExp(`(?<![\\w$])${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![\\w$])`)) + 1;
            return [{ uri: model.uri, range: new m.Range(v.line, Math.max(1, col), v.line, col ? col + name.length : model.getLineMaxColumn(v.line)) }];
          });
        } catch { return null; }
      },
    }),
    m.languages.registerHoverProvider(only, {
      async provideHover(model, pos) {
        const x = at(model, pos.lineNumber, pos.column);
        if (!x) return null;
        try {
          const r = await definition(client, x.repo, x.path, pos.lineNumber, x.word.word, x.word.startColumn), d = r.definition;
          if (!d) return null;
          const lang = (await client.fetchQuery(fileQuery(x.repo, d.path))).monaco;
          const escape = (t: string) => t.replace(/[\\`*_{}[\]()#+\-.!<>|&]/g, "\\$&");
          return {
            range: new m.Range(pos.lineNumber, x.word.startColumn, pos.lineNumber, x.word.endColumn),
            contents: [{ value: `~~~${lang}\n${(d.signature || `${d.kind} ${d.name}`).replace(/~~~/g, "")}\n~~~` }, ...(d.summary ? [{ value: escape(d.summary) }] : []), { value: `${escape(`${d.path}:${d.start}`)} · ${r.certainty === "verified" ? "verified" : say("editor.inferred-a-likely-match")}` }],
          };
        } catch { return null; }
      },
    }),
    m.editor.registerEditorOpener({
      openCodeEditor(_source, resource, where) {
        if (resource.scheme !== LINKED && resource.scheme !== PLAIN) return false;
        const line = where ? ("startLineNumber" in where ? where.startLineNumber : where.lineNumber) : 0;
        const path = resource.path.slice(1), f = client.getQueryData<FileData>(fileQuery(resource.authority, path).queryKey);
        const symbol = f?.symbols.find((s) => s.start === line);
        openCode(path, line, symbol?.end ?? line);
        return true;
      },
    }),
  ];
}

export function Editor({ repo, file, explained }: { repo: string; file: FileData; explained: { start: number; end: number } | null }) {
  const client = useQueryClient(), dark = useDark();
  const host = useRef<HTMLDivElement>(null), [ready, setReady] = useState<{ m: M; e: E.IStandaloneCodeEditor; marks: E.IEditorDecorationsCollection } | null>(null), [error, setError] = useState(""), [attempt, setAttempt] = useState(0);
  const views = useRef(new Map<string, E.ICodeEditorViewState | null>()), shown = useRef("");
  const pointed = useWork((s) => s.pointed), reveal = useWork((s) => s.reveal);
  const notes = useRepoData<Note[]>(repo, "notes");
  const latest = useRef(file);
  useEffect(() => { latest.current = file; });

  useEffect(() => {
    let gone = false;
    const trash: IDisposable[] = [];
    let timer: ReturnType<typeof setTimeout>;
    loadMonaco().then((m) => {
      if (gone || !host.current) return;
      applyMonacoTheme(m, document.documentElement.dataset.theme !== "light");
      const e = m.editor.create(host.current, {
        readOnly: true, domReadOnly: true, automaticLayout: true, model: null, fontFamily: '"JetBrains Mono Variable", Consolas, monospace', fontSize: 13, lineHeight: 21, fontLigatures: false, minimap: { enabled: false }, scrollBeyondLastLine: false, padding: { top: 10, bottom: 60 },
        lineNumbersMinChars: 4, lineDecorationsWidth: 22, folding: true, showFoldingControls: "mouseover", renderLineHighlight: "none", occurrencesHighlight: "singleFile", selectionHighlight: true, stickyScroll: { enabled: true, maxLineCount: 3 }, overviewRulerLanes: 0, overviewRulerBorder: false, hideCursorInOverviewRuler: true, guides: { indentation: true },
        smoothScrolling: !matchMedia("(prefers-reduced-motion: reduce)").matches, contextmenu: true, links: false, quickSuggestions: false, scrollbar: { verticalScrollbarSize: 10, horizontalScrollbarSize: 10, alwaysConsumeMouseWheel: false }, fixedOverflowWidgets: true, bracketPairColorization: { enabled: false }, accessibilitySupport: "auto", ariaLabel: say("editor.source-code-read-only"), unicodeHighlight: { ambiguousCharacters: false }, readOnlyMessage: { value: say("editor.repoclew-shows-a-copy-your-files") },
      });
      trash.push(e, ...provide(m, client));
      trash.push(e.onDidChangeCursorSelection((ev) => {
        const word = e.getModel()?.getWordAtPosition(ev.selection.getPosition())?.word ?? "";
        useWork.setState({ cursor: ev.selection.positionLineNumber, word });
        clearTimeout(timer);
        if (ev.source === "api" || ev.source === "model" || ev.selection.isEmpty()) return;
        const { start, end } = linesOf(ev.selection);
        timer = setTimeout(() => select(start, end), 280);
      }));
      const range = () => { const s = e.getSelection(); return s ? linesOf(s) : { start: 1, end: 1 }; };
      const wider = () => {
        const f = latest.current, sel = useWork.getState().selection, r = range();
        const s = widen(f.symbols, r.start, r.end) ?? (sel ? widen(f.symbols, sel.start, sel.end) : null);
        if (s) { select(s.start, s.end); e.setSelection(new m.Range(s.start, 1, s.end, e.getModel()!.getLineMaxColumn(s.end))); } else select(1, f.lines, true);
        useWork.setState({ explainView: "words" });
        showRight("explain");
      };
      const { KeyCode: K, KeyMod: Mod } = m;
      // What the menu offers depends on the place: analysed at all, inside a function or type, on a variable that can be followed.
      const analysed = e.createContextKey<boolean>("csAnalysed", true), inside = e.createContextKey<boolean>("csInside", false), value = e.createContextKey<boolean>("csValue", false), named = e.createContextKey<boolean>("csWord", false);
      const adapt = () => {
        const { cursor, word, values, early } = useWork.getState(), f = latest.current, on = !early && !notAnalysed(f.note);
        analysed.set(on);
        named.set(!!word && has(f.capabilities.references));
        inside.set(on && enclosing(f.symbols, cursor).some((s) => IS_FUNCTION.test(s.kind) || IS_TYPE.test(s.kind)));
        value.set(on && !!word && (values ? values.names.includes(word) : has(f.capabilities.calls))); // Not known yet: the answer says it.
      };
      trash.push({ dispose: useWork.subscribe(adapt) });
      adapt();
      const act = (id: string, label: string, order: number, run: () => void, keys?: number[], when = "csAnalysed") => trash.push(e.addAction({ id: `cs.${id}`, label, contextMenuGroupId: "0_repoclew", contextMenuOrder: order, keybindings: keys, precondition: when, run }));
      act("explain", say("editor.explain-this"), 1, () => { const r = range(); select(r.start, r.end); useWork.setState({ explainView: "words" }); showRight("explain"); }, [Mod.CtrlCmd | K.Enter]);
      act("widen", say("editor.explain-the-function-around-it"), 2, wider, [Mod.CtrlCmd | Mod.Shift | K.Enter], "csInside");
      act("behaviour", say("editor.show-what-it-does-and-needs"), 3, () => { const r = range(); select(r.start, r.end); useWork.setState({ explainView: "behaviour" }); showRight("explain"); }, undefined, "csInside");
      act("uses", say("editor.show-where-this-is-used"), 4, () => { const { path, cursor, word } = useWork.getState(), at = e.getModel()?.getWordAtPosition(e.getPosition()!); if (word && at) lookUp({ path, line: cursor, name: word, column: at.startColumn }); }, undefined, "csAnalysed && csWord");
      act("change", say("editor.show-what-a-change-would-reach"), 4.5, () => { const r = range(); select(r.start, r.end); showLinks("change"); }, undefined, "csInside");
      const follow = (direction: "forward" | "backward") => () => { const { cursor, word, path } = useWork.getState(); if (word) { select(cursor, cursor); followValue(path, cursor, word, direction); } };
      act("trace", say("editor.follow-this-value-to-where-it"), 5, follow("forward"), [Mod.Alt | K.KeyT], "csValue");
      act("origin", say("editor.find-where-this-value-comes-from"), 6, follow("backward"), [Mod.Alt | Mod.Shift | K.KeyT], "csValue");
      // The keys say why nothing happens, instead of doing nothing.
      trash.push(e.addAction({ id: "cs.noTrace", label: say("editor.why-this-cannot-be-followed"), precondition: "!csValue", keybindings: [Mod.Alt | K.KeyT, Mod.Alt | Mod.Shift | K.KeyT], run: () => { const { values, word } = useWork.getState(); toast(values?.reason || (word ? say("editor.is-not-a-variable-of-this", word) : say("editor.put-the-cursor-on-a-variable"))); } }));
      act("ask", say("editor.ask-about-this"), 7, () => { const r = range(); select(r.start, r.end); showRight("ask"); }, [Mod.CtrlCmd | K.KeyJ]);
      act("note", say("editor.write-a-note-here"), 8, () => { const r = range(); select(r.start, r.end); showRight("learn"); });
      setReady({ m, e, marks: e.createDecorationsCollection() });
    }).catch((e: unknown) => !gone && setError(message(e)));
    return () => { gone = true; clearTimeout(timer); trash.forEach((d) => d.dispose()); setReady(null); shown.current = ""; };
  }, [client, attempt]);

  useEffect(() => { if (ready) applyMonacoTheme(ready.m, dark); }, [ready, dark]);

  // Show the file, keeping the scroll position of the one before it.
  useEffect(() => {
    if (!ready) return;
    const { m, e } = ready, id = `${repo}/${file.path}`, model = modelOf(m, repo, file);
    if (shown.current !== id) {
      if (shown.current) views.current.set(shown.current, e.saveViewState());
      e.setModel(model);
      const view = views.current.get(id);
      if (view) e.restoreViewState(view);
      shown.current = id;
    }
  }, [ready, repo, file]);

  useEffect(() => {
    if (!ready || !reveal || reveal.path !== file.path) return;
    const { m, e } = ready, lines = e.getModel()?.getLineCount() ?? 1, start = Math.min(reveal.start, lines), end = Math.min(reveal.end, lines);
    e.setPosition({ lineNumber: start, column: 1 }, "api");
    if (end - start > 12) e.revealLineNearTop(start, m.editor.ScrollType.Smooth);
    else e.revealLinesInCenterIfOutsideViewport(start, end, m.editor.ScrollType.Smooth);
  }, [ready, reveal, file.path]);

  // The explained passage, the line a row points at, and notes.
  useEffect(() => {
    if (!ready) return;
    const { m, e, marks } = ready, all: E.IModelDeltaDecoration[] = [];
    if (explained) {
      all.push({ range: new m.Range(explained.start, 1, explained.end, 1), options: { isWholeLine: true, className: "rc-explained", linesDecorationsClassName: "rc-margin" } });
      all.push({ range: new m.Range(explained.start, 1, explained.start, 1), options: { linesDecorationsClassName: "rc-margin-top" } }, { range: new m.Range(explained.end, 1, explained.end, 1), options: { linesDecorationsClassName: "rc-margin-bottom" } });
    }
    if (pointed) all.push({ range: new m.Range(pointed.start, 1, pointed.end, 1), options: { isWholeLine: true, className: "rc-pointed" } });
    for (const n of notes.data ?? []) if (n.path === file.path) all.push({ range: new m.Range(n.start, 1, n.start, 1), options: { linesDecorationsClassName: "rc-note", hoverMessage: { value: say("editor.you-wrote-a-note-here") } } });
    marks.set(all);
    if (pointed) e.revealLinesInCenterIfOutsideViewport(pointed.start, pointed.start);
  }, [ready, explained, pointed, notes.data, file.path]);

  if (error) return (
    <div className="flex min-h-0 flex-1 flex-col">
      <ErrorState className="m-3" error={error} title={say("editor.the-editor-did-not-load-so")} onRetry={() => { setError(""); setAttempt((n) => n + 1); }} />
      <pre tabIndex={0} className="min-h-0 flex-1 overflow-auto px-4 pb-6 font-mono text-[0.8125rem] leading-relaxed">{file.content}</pre>
    </div>
  );
  return (
    <div className="relative min-h-0 flex-1">
      <div ref={host} data-testid="editor" data-ready={!!ready} className="absolute inset-0" />
      {!ready && <div role="status" aria-label={say("editor.loading-the-editor")} className="absolute inset-0 grid content-start gap-3 bg-bg p-6 pl-16">{[60, 40, 75, 55, 30, 66, 48].map((w) => <div key={w} style={{ width: `${w}%` }}><Skeleton className="h-3" /></div>)}</div>}
      {ready && file.content === "" && <div className="absolute inset-0 bg-bg p-6 text-muted">{file.note || (file.size ? say("editor.the-content-of-this-file-was") : say("editor.this-file-is-empty"))}</div>}
    </div>
  );
}
