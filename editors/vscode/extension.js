"use strict";
const path = require("node:path");
const vscode = require("vscode");
const { Client } = require("./client");

const SCHEME = "repoclew";
const NAMED = new Set([vscode.SymbolKind.Function, vscode.SymbolKind.Method, vscode.SymbolKind.Constructor, vscode.SymbolKind.Class, vscode.SymbolKind.Interface, vscode.SymbolKind.Struct, vscode.SymbolKind.Enum, vscode.SymbolKind.Variable, vscode.SymbolKind.Constant]);
/** @type {Map<string, Client>} */
const clients = new Map();
const texts = new Map();
const changed = new vscode.EventEmitter();

const settings = (uri) => vscode.workspace.getConfiguration("repoclew", uri);

async function clientFor(folder) {
  const s = settings(folder.uri);
  let account = s.get("account");
  if (!account) {
    account = await vscode.window.showInputBox({ title: "RepoClew", prompt: "The e-mail address of your account in RepoClew on this computer", ignoreFocusOut: true });
    if (!account) return null;
    await s.update("account", account, vscode.ConfigurationTarget.Global);
  }
  const repository = s.get("repository") || folder.name, key = JSON.stringify([s.get("command"), account, repository]);
  if (!clients.has(key)) clients.set(key, new Client(s.get("command"), account, repository));
  return clients.get(key);
}

/** The innermost function or type around the cursor, by the outline that the editor has already. */
async function around(document, position) {
  const all = (await vscode.commands.executeCommand("vscode.executeDocumentSymbolProvider", document.uri)) ?? [];
  let found = null, list = all;
  for (let next = true; next;) {
    next = false;
    for (const s of list) {
      if (!(s.range ?? s.location.range).contains(position)) continue;
      if (NAMED.has(s.kind) && s.kind !== vscode.SymbolKind.Variable && s.kind !== vscode.SymbolKind.Constant) found = s;
      list = s.children ?? []; next = true; break;
    }
  }
  const range = document.getWordRangeAtPosition(position);
  return found ? found.name.replace(/\(.*$/, "").split(".").pop() : range ? document.getText(range) : "";
}

/** Text of an answer as a document that nobody can change. Places in it are links. */
async function show(title, text) {
  const uri = vscode.Uri.from({ scheme: SCHEME, path: `/${title.replace(/[\\/:*?"<>|#]+/g, " ").trim() || "Answer"}.txt` });
  texts.set(uri.toString(), text);
  changed.fire(uri);
  await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(uri), { viewColumn: vscode.ViewColumn.Beside, preview: true, preserveFocus: true });
}

function here() {
  const editor = vscode.window.activeTextEditor, folder = editor && vscode.workspace.getWorkspaceFolder(editor.document.uri);
  if (!editor || !folder) { void vscode.window.showInformationMessage("Open a file of your project first."); return null; }
  return { editor, folder, file: path.relative(folder.uri.fsPath, editor.document.uri.fsPath).split(path.sep).join("/") };
}

async function run(title, folder, tool, given) {
  try {
    const client = await clientFor(folder);
    if (!client) return undefined;
    const text = await vscode.window.withProgress({ location: vscode.ProgressLocation.Window, title: "RepoClew is reading" }, () => client.call(tool, given));
    await show(title, text);
    return text;
  } catch (e) {
    void vscode.window.showErrorMessage(`RepoClew: ${e.message}`);
    return undefined;
  }
}

function activate(context) {
  const command = (name, f) => context.subscriptions.push(vscode.commands.registerCommand(`repoclew.${name}`, f));
  const one = async (tool, words, more = () => ({})) => {
    const at = here();
    if (!at) return undefined;
    const name = await around(at.editor.document, at.editor.selection.active);
    if (!name) { void vscode.window.showInformationMessage("Put the cursor into a function or a type."); return undefined; }
    return run(`${words} ${name}`, at.folder, tool, { name, path: at.file, ...more(at) });
  };
  command("explain", () => one("explain", "About", (at) => ({ level: settings(at.folder.uri).get("level") })));
  command("impact", () => one("impact", "If you change"));
  command("explainFile", () => { const at = here(); return at && run(`About ${path.basename(at.file)}`, at.folder, "explain", { path: at.file, level: settings(at.folder.uri).get("level") }); });
  command("ask", async (given) => {
    const folder = here()?.folder ?? vscode.workspace.workspaceFolders?.[0], question = given ?? (await vscode.window.showInputBox({ title: "Ask RepoClew", prompt: "For example: where is an order saved?" }));
    return folder && question ? run(question.slice(0, 60), folder, "ask", { question }) : undefined;
  });
  command("open", () => {
    const at = here();
    if (!at) return undefined;
    const s = settings(at.folder.uri), q = new URLSearchParams({ name: s.get("repository") || at.folder.name, path: at.file, line: String(at.editor.selection.active.line + 1) });
    return vscode.env.openExternal(vscode.Uri.parse(`${String(s.get("address")).replace(/\/$/, "")}/app/?${q}`));
  });
  context.subscriptions.push(
    changed,
    vscode.workspace.registerTextDocumentContentProvider(SCHEME, { onDidChange: changed.event, provideTextDocumentContent: (uri) => texts.get(uri.toString()) ?? "Ask again: this answer is no longer kept." }),
    vscode.languages.registerDocumentLinkProvider({ scheme: SCHEME }, {
      provideDocumentLinks(document) {
        const root = vscode.workspace.workspaceFolders?.[0], out = [];
        if (!root) return out;
        for (const m of document.getText().matchAll(/(?<![\w/])([\w@.-][\w@.()[\]-]*(?:\/[\w@.()[\]-]+)*\.\w+):(\d+)/g)) {
          if (m[1].split("/").includes("..")) continue;
          out.push(new vscode.DocumentLink(new vscode.Range(document.positionAt(m.index), document.positionAt(m.index + m[0].length)), vscode.Uri.joinPath(root.uri, m[1]).with({ fragment: `L${m[2]}` })));
        }
        return out;
      },
    }),
    vscode.workspace.onDidChangeConfiguration((e) => { if (e.affectsConfiguration("repoclew")) stop(); }),
    { dispose: stop },
  );
}

function stop() { for (const c of clients.values()) c.stop(); clients.clear(); }

module.exports = { activate, deactivate: stop };
