"use strict";
const { execFileSync } = require("node:child_process");
const { mkdtempSync, rmSync } = require("node:fs");
const { tmpdir } = require("node:os");
const path = require("node:path");

const backend = path.resolve(__dirname, "../../../backend");
const command = ["uv", "run", "--no-sync", "--project", backend, "python", "-m", "repoclew"];

/** A throwaway installation. The programs that are started from here find it through the environment. */
function prepare() {
  const data = mkdtempSync(path.join(tmpdir(), "repoclew-editor-"));
  Object.assign(process.env, { REPOCLEW_DATA_DIR: data, REPOCLEW_ENV: "test", REPOCLEW_SECRET_KEY: "only-for-this-test-only-for-this-test" });
  execFileSync("uv", ["run", "--no-sync", "python", path.join(__dirname, "prepare.py"), data], { cwd: backend, stdio: ["ignore", "ignore", "inherit"] });
  return { command, account: "editor@example.com", remove: () => rmSync(data, { recursive: true, force: true, maxRetries: 5, retryDelay: 300 }) };
}

module.exports = { prepare };
