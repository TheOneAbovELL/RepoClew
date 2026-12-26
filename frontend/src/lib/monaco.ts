import type * as Monaco from "monaco-editor";

export type M = typeof Monaco;
interface AmdRequire { (modules: string[], ok: () => void, fail: (e: unknown) => void): void; config: (o: object) => void }

let loading: Promise<M> | null = null;

/** Loads the self-hosted editor once. A failed download can be tried again. */
export function loadMonaco(): Promise<M> {
  loading ??= new Promise<M>((resolve, reject) => {
    const w = window as unknown as Window & { require: AmdRequire; monaco: M };
    const script = document.createElement("script");
    script.src = "/monaco/vs/loader.js";
    script.onerror = () => reject(new Error("The code editor could not be loaded."));
    script.onload = () => {
      w.require.config({ paths: { vs: "/monaco/vs" } });
      w.require(["vs/editor/editor.main"], () => { setup(w.monaco); resolve(w.monaco); }, reject);
    };
    document.head.append(script);
  });
  loading.catch(() => { loading = null; });
  return loading;
}

function setup(monaco: M) {
  // Colouring only: definitions and explanations come from the index, so no language workers are started.
  const off = { completionItems: false, hovers: false, documentSymbols: false, definitions: false, references: false, documentHighlights: false, rename: false, diagnostics: false, documentRangeFormattingEdits: false, signatureHelp: false, onTypeFormattingEdits: false, codeActions: false, inlayHints: false };
  monaco.languages.typescript.typescriptDefaults.setModeConfiguration(off);
  monaco.languages.typescript.javascriptDefaults.setModeConfiguration(off);
  monaco.languages.json.jsonDefaults.setModeConfiguration({ documentFormattingEdits: false, documentRangeFormattingEdits: false, completionItems: false, hovers: false, documentSymbols: false, tokens: true, colors: false, foldingRanges: false, diagnostics: false, selectionRanges: false });
  const css = { completionItems: false, hovers: false, documentSymbols: false, definitions: false, references: false, documentHighlights: false, rename: false, colors: false, foldingRanges: false, diagnostics: false, selectionRanges: false, documentFormattingEdits: false, documentRangeFormattingEdits: false };
  for (const d of [monaco.languages.css.cssDefaults, monaco.languages.css.scssDefaults, monaco.languages.css.lessDefaults]) d.setModeConfiguration(css);
  for (const d of [monaco.languages.html.htmlDefaults, monaco.languages.html.handlebarDefaults, monaco.languages.html.razorDefaults])
    d.setModeConfiguration({ completionItems: false, hovers: false, documentSymbols: false, links: false, documentHighlights: false, rename: false, colors: false, foldingRanges: false, selectionRanges: false, diagnostics: false, documentFormattingEdits: false, documentRangeFormattingEdits: false });
}

/** The build shortens `#ffffff` to `#fff`, and the editor accepts only the long form. */
export const longHex = (colour: string) => (/^#[\da-f]{3,4}$/i.test(colour) ? `#${[...colour.slice(1)].map((c) => c + c).join("")}` : colour);

/** Editor colours are read from the same CSS variables as everything else. */
export function applyMonacoTheme(monaco: M, dark: boolean) {
  const css = getComputedStyle(document.documentElement);
  const v = (name: string) => longHex(css.getPropertyValue(`--${name}`).trim());
  const bare = (name: string) => v(name).slice(1);
  const rule = (token: string, name: string, fontStyle?: string) => ({ token, foreground: bare(name), ...(fontStyle ? { fontStyle } : {}) });
  monaco.editor.defineTheme("codescope", {
    base: dark ? "vs-dark" : "vs", inherit: true,
    rules: [
      { token: "", foreground: bare("text"), background: bare("bg") }, rule("comment", "code-comment", "italic"), rule("keyword", "code-keyword"), rule("string", "code-string"), rule("string.escape", "code-number"),
      rule("number", "code-number"), rule("regexp", "code-number"), rule("type", "code-type"), rule("type.identifier", "code-type"), rule("identifier", "text"), rule("delimiter", "muted"), rule("operator", "muted"), rule("tag", "code-keyword"),
      rule("attribute.name", "code-type"), rule("attribute.value", "code-string"), rule("metatag", "code-comment"), rule("annotation", "code-type"), rule("predefined", "code-type"), rule("variable", "text"), rule("constant", "code-number"),
      rule("string.key.json", "code-keyword"), rule("string.value.json", "code-string"), rule("key", "code-keyword"), rule("string.sql", "code-string"), rule("predefined.sql", "code-type"), rule("string.yaml", "code-string"),
    ],
    colors: {
      "editor.background": v("bg"), "editor.foreground": v("text"), "editorLineNumber.foreground": v("faint"), "editorLineNumber.activeForeground": v("text"), "editor.selectionBackground": v("marker-wash"), "editor.inactiveSelectionBackground": v("marker-soft"),
      "editor.lineHighlightBackground": "#00000000", "editor.lineHighlightBorder": v("border"), "editorCursor.foreground": v("marker-text"), "editorIndentGuide.background1": v("border"), "editorIndentGuide.activeBackground1": v("border-strong"),
      "editorWidget.background": v("raised"), "editorWidget.border": v("border"), "editorHoverWidget.background": v("raised"), "editorHoverWidget.border": v("border"), "editorHoverWidget.foreground": v("text"), "input.background": v("bg"), "input.border": v("border"), "focusBorder": v("marker-text"),
      "editor.findMatchBackground": v("marker-wash"), "editor.findMatchHighlightBackground": v("marker-soft"), "editor.findMatchBorder": v("marker-text"), "editor.wordHighlightBackground": v("hover"), "editor.selectionHighlightBackground": v("hover"), "editorGutter.background": v("bg"),
      "editorBracketMatch.background": v("hover"), "editorBracketMatch.border": v("border-strong"), ...Object.fromEntries([1, 2, 3, 4, 5, 6].map((n) => [`editorBracketHighlight.foreground${n}`, v("muted")])), "editorBracketHighlight.unexpectedBracket.foreground": v("muted"), "editorLink.activeForeground": v("marker-text"), "scrollbarSlider.background": `${v("border-strong")}55`, "scrollbarSlider.hoverBackground": `${v("border-strong")}88`, "scrollbarSlider.activeBackground": `${v("border-strong")}aa`,
      "menu.background": v("raised"), "menu.foreground": v("text"), "menu.selectionBackground": v("hover"), "menu.selectionForeground": v("text"), "menu.border": v("border"), "menu.separatorBackground": v("border"), "peekViewResult.background": v("panel"), "peekViewEditor.background": v("panel"), "peekView.border": v("border-strong"),
      "peekViewTitle.background": v("panel"), "peekViewTitleLabel.foreground": v("text"), "peekViewTitleDescription.foreground": v("muted"), "peekViewEditorGutter.background": v("panel"), "peekViewEditor.matchHighlightBackground": v("marker-wash"), "peekViewResult.matchHighlightBackground": v("marker-wash"), "peekViewResult.lineForeground": v("text"), "peekViewResult.fileForeground": v("text"), "badge.background": v("hover"), "badge.foreground": v("text"), "list.focusOutline": v("marker-text"), "list.activeSelectionBackground": v("hover"), "list.activeSelectionForeground": v("text"), "list.inactiveSelectionBackground": v("hover"), "peekViewResult.selectionBackground": v("hover"), "peekViewResult.selectionForeground": v("text"), "list.hoverBackground": v("hover"), "list.focusBackground": v("hover"), "quickInput.background": v("raised"), "editorOverviewRuler.border": "#00000000", "editorStickyScroll.background": v("bg"), "editorStickyScrollHover.background": v("hover"), "editorStickyScroll.border": v("border"), "widget.shadow": "#00000040",
    },
  });
  monaco.editor.setTheme("codescope");
}
