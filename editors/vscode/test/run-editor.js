"use strict";
// Starts a real VS Code with an empty profile and runs test/editor.js inside it. On Linux without a screen: xvfb-run npm run test:editor
const path = require("node:path");
const { runTests } = require("@vscode/test-electron");
const { prepare } = require("./setup");

const made = prepare();
process.env.REPOCLEW_TEST_COMMAND = JSON.stringify(made.command);
const root = path.resolve(__dirname, "..");
runTests({ extensionDevelopmentPath: root, extensionTestsPath: path.join(__dirname, "editor.js"), launchArgs: [path.resolve(root, "../../samples/bookshop"), "--disable-extensions", "--skip-welcome", "--disable-workspace-trust"] })
  .then(() => made.remove(), (e) => { console.error(e); made.remove(); process.exit(1); });
