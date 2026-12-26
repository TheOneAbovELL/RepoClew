import { randomBytes } from "node:crypto";
import { existsSync, rmSync } from "node:fs";
import path from "node:path";
import { defineConfig, devices } from "@playwright/test";

// One browser for each run: chromium (default), firefox or webkit.
const desktop = devices[{ chromium: "Desktop Chrome", firefox: "Desktop Firefox", webkit: "Desktop Safari" }[process.env.E2E_BROWSER ?? "chromium"] ?? ""];
if (!desktop) throw new Error("E2E_BROWSER is chromium, firefox or webkit");
const phone = process.env.E2E_BROWSER === "firefox" ? { ...desktop, viewport: { width: 393, height: 851 } } : devices[process.env.E2E_BROWSER === "webkit" ? "iPhone 15" : "Pixel 7"]; // Firefox has no phone mode, only the width

const root = path.resolve(import.meta.dirname, ".."), data = path.join(import.meta.dirname, ".run");
const port = Number(process.env.E2E_PORT ?? 8111), stub = port + 1, mail = port + 2;
export const base = `http://127.0.0.1:${port}`;

if (!existsSync(path.join(root, "frontend", "out", "index.html"))) throw new Error("Build the interface first: cd frontend && npm run build");
// The configuration is read again by each worker; only the first reader starts from an empty data folder.
if (!process.env.TEST_WORKER_INDEX && !process.env.E2E_STARTED) {
  rmSync(data, { recursive: true, force: true });
  process.env.E2E_STARTED = "1";
}

export default defineConfig({
  testDir: "tests",
  workers: 1, // one account and one worker process are shared
  fullyParallel: false,
  retries: process.env.CI && process.env.E2E_BROWSER === "firefox" ? 1 : 0, // its page has crashed there; a second pass is reported as flaky, never hidden
  timeout: 60_000,
  expect: { timeout: 15_000 },
  reporter: [["list"], ["html", { open: "never" }]],
  use: { baseURL: base, trace: "retain-on-failure", screenshot: "only-on-failure" },
  projects: [
    { name: "account", use: { ...desktop }, testMatch: /account\.setup\.ts/ },
    { name: "laptop", use: { ...desktop, viewport: { width: 1366, height: 768 }, storageState: path.join(data, "state.json") }, dependencies: ["account"], testIgnore: /phone|account\.setup/ },
    { name: "phone", use: { ...phone, storageState: path.join(data, "state.json") }, dependencies: ["account"], testMatch: /phone\.spec\.ts/ },
  ],
  webServer: [
    { command: `node support/mail-stub.mjs ${mail} "${path.join(data, "mail")}"`, port: mail, reuseExistingServer: false },
    { command: `node support/github-stub.mjs ${stub}`, url: `http://127.0.0.1:${stub}/ready`, reuseExistingServer: false },
    {
      command: `uv run python -m repoclew serve --port ${port}`,
      cwd: path.join(root, "backend"),
      url: `${base}/readyz`,
      timeout: 120_000,
      reuseExistingServer: false,
      env: {
        ...Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(CODESCOPE|REPOWEAVE|REPOCLEW)_/.test(k) && !/API_KEY|TOKEN|SECRET/.test(k)) as [string, string][]),
        REPOCLEW_DATA_DIR: data,
        REPOCLEW_SECRET_KEY: randomBytes(32).toString("hex"),
        REPOCLEW_GITHUB_API: `http://127.0.0.1:${stub}`,
        REPOCLEW_PUBLIC_URL: base,
        REPOCLEW_AI_PROVIDER: "none",
        REPOCLEW_SMTP_HOST: "127.0.0.1",
        REPOCLEW_SMTP_PORT: String(mail),
        REPOCLEW_SMTP_SECURITY: "none",
        REPOCLEW_SMTP_FROM: "RepoClew <no-reply@example.com>",
        REPOCLEW_PARSE_SECONDS: "1", // so that one file can be made too slow to analyse
      },
    },
  ],
});
