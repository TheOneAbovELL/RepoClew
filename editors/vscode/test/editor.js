"use strict";
const assert = require("node:assert/strict");
const vscode = require("vscode");

/** Called by VS Code. Throws when something is not as it should be. */
exports.run = async () => {
  const s = vscode.workspace.getConfiguration("repoclew");
  await s.update("command", JSON.parse(process.env.REPOCLEW_TEST_COMMAND), vscode.ConfigurationTarget.Global);
  await s.update("account", "editor@example.com", vscode.ConfigurationTarget.Global);
  await s.update("level", "beginner", vscode.ConfigurationTarget.Global);
  const root = vscode.workspace.workspaceFolders[0].uri, file = vscode.Uri.joinPath(root, "backend/app/services/checkout.py");
  const editor = await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(file));
  const line = editor.document.getText().split(/\r?\n/).findIndex((l) => /^def place_order\(/.test(l));
  assert.ok(line > 0);
  editor.selection = new vscode.Selection(line, 6, line, 6);

  const said = await vscode.commands.executeCommand("repoclew.explain");
  assert.match(said, /^place_order: /);
  const shown = vscode.window.visibleTextEditors.find((e) => e.document.uri.scheme === "repoclew");
  assert.ok(shown, "the answer is beside the code");
  assert.equal(shown.document.getText(), said);
  const links = await vscode.commands.executeCommand("vscode.executeLinkProvider", shown.document.uri);
  assert.ok(links.some((l) => l.target.path.endsWith("/backend/app/services/checkout.py")), "places are links into the project");

  await vscode.window.showTextDocument(editor.document, vscode.ViewColumn.One);
  assert.match(await vscode.commands.executeCommand("repoclew.impact"), /^risk: /);
  await vscode.window.showTextDocument(editor.document, vscode.ViewColumn.One);
  assert.match(await vscode.commands.executeCommand("repoclew.explainFile"), /checkout\.py/);
  assert.ok((await vscode.commands.executeCommand("repoclew.ask", "Where is an order placed?")).length > 40);
};
