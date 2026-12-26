import { randomBytes } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { test as base, expect, type Page } from "@playwright/test";
import { strToU8, zipSync } from "fflate";

export const dir = path.resolve(import.meta.dirname, "..", ".run");
export const shared = (): { repo: string; project: string } => JSON.parse(readFileSync(path.join(dir, "shared.json"), "utf8"));
export const share = (v: object) => writeFileSync(path.join(dir, "shared.json"), JSON.stringify(v));
/** A throwaway account for this run's own server. */
export const person = () => ({ name: "Test Person", email: `e2e-${randomBytes(4).toString("hex")}@example.com`, password: randomBytes(12).toString("base64url") });

export const archive = (files: Record<string, string>) => ({ name: "project.zip", mimeType: "application/zip", buffer: Buffer.from(zipSync(Object.fromEntries(Object.entries(files).map(([k, v]) => [`project/${k}`, strToU8(v)])))) });

/** Fails a test when the page logs an error or throws, unless the test expects it. */
export const test = base.extend<{ problems: string[]; allowProblems: RegExp[] }>({
  allowProblems: [[], { option: true }],
  problems: [async ({ page, allowProblems }, use) => {
    const problems: string[] = [];
    page.on("console", (m) => { if (m.type() === "error") problems.push(`${m.text()} (${m.location().url})`); });
    page.on("pageerror", (e) => problems.push(String(e)));
    await use(problems);
    // Firefox reports the editor's worker twice when the next page is opened while it loads: the cancelled load, and an event without a text.
    const cancelled = /NS_BINDING_ABORTED.*blob:http:\/\/127\.0\.0\.1:\d+\//s;
    while (problems.some((p) => cancelled.test(p))) {
      problems.splice(problems.findIndex((p) => cancelled.test(p)), 1);
      const event = problems.findIndex((p) => /^(Error: )?uncaught exception: \[object ErrorEvent\]/.test(p));
      if (event >= 0) problems.splice(event, 1);
    }
    // Firefox reports a font whose download ends because the next page is opened (NS_BINDING_ABORTED).
    // WebKit reports requests of our own page in the same way when the next page is opened before their answer.
    expect(problems.filter((p) => !/downloadable font: download failed.*status=2152398850|Fetch API cannot load http: ?\/+127\.0\.0\.1:\d+\/(?:(?:api|app)\/\S*|\S*[?&]_rsc=\S*) due to access control checks/.test(p) && !allowProblems.some((a) => a.test(p))), "errors in the browser console").toEqual([]);
  }, { auto: true }],
});
export { expect };

export async function register(page: Page, who: ReturnType<typeof person>) {
  await page.goto("/register/");
  await page.getByTestId("auth-name").fill(who.name);
  await page.getByTestId("auth-email").fill(who.email);
  await page.getByTestId("auth-password").fill(who.password);
  await page.getByTestId("auth-submit").click();
  await expect(page).toHaveURL(/\/app\/$/);
}

/** Waits until the import that is on screen has finished, and returns the repository id. */
export async function indexed(page: Page): Promise<string> {
  await expect(page).toHaveURL(/\/app\/repo\/\?repo=/);
  await expect(page.getByTestId("repo-structure")).toBeVisible({ timeout: 90_000 });
  return new URL(page.url()).searchParams.get("repo")!;
}

export async function importZip(page: Page, project: string, files: Record<string, string>) {
  await page.goto(`/app/import/?project=${project}`);
  await page.getByTestId("import-tab-zip").click();
  await page.getByTestId("import-zip-input").setInputFiles(archive(files));
  await page.getByTestId("import-submit").click();
  return indexed(page);
}

export async function openFile(page: Page, repo: string, file: string, line?: number, end?: number) {
  await page.goto(`/app/workspace/?${new URLSearchParams({ repo, path: file, ...(line ? { line: String(line) } : {}), ...(end ? { end: String(end) } : {}) })}`);
  await expect(page.getByTestId("workspace")).toHaveAttribute("data-path", file);
  await expect(page.getByTestId("editor")).toHaveAttribute("data-ready", "true", { timeout: 30_000 });
}

/** WCAG 2.1 A and AA. The code editor's own markup is Monaco's and is left out. */
export async function accessible(page: Page, where: string) {
  const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).exclude('[data-testid="editor"]').analyze();
  expect.soft(r.violations.map((v) => `${v.id} (${v.impact}): ${v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join(" | ")}`), where).toEqual([]);
}
