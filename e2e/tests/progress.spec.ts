import { archive, expect, importZip, openFile, shared, test } from "../support/app";

const slow = (n: number) => Array.from({ length: n }, (_, i) => `function f${i}(){}\n`).join("");

test("an import can be stopped and started again", async ({ page }) => {
  test.setTimeout(150_000);
  await page.goto(`/app/import/?project=${shared().project}`);
  await page.getByTestId("import-tab-zip").click();
  await page.getByTestId("import-zip-input").setInputFiles(archive(Object.fromEntries(Array.from({ length: 10 }, (_, i) => [`part${i}.js`, `// ${i}\n${slow(3000)}`]))));
  await page.getByTestId("import-submit").click();
  await page.getByTestId("index-cancel").click();
  await page.getByTestId("confirm-ok").click();
  await expect(page.getByTestId("index-cancelled")).toBeVisible();
  const repo = new URL(page.url()).searchParams.get("repo")!;
  await page.waitForTimeout(4000); // a worker that was busy with it must not finish it behind the person's back
  expect((await (await page.request.get(`/api/repositories/${repo}`)).json()).version).toBeNull();
  await page.reload();
  await expect(page.getByTestId("index-cancelled")).toBeVisible();
  await page.getByTestId("index-retry").click();
  await expect(page.getByTestId("repo-structure")).toBeVisible({ timeout: 90_000 });
});

test("a file that takes too long to analyse can still be read, and says so", async ({ page }) => {
  test.setTimeout(150_000);
  const repo = await importZip(page, shared().project, { "ok.js": "function fine(a) {\n  return a + 1;\n}\n", "slow.js": slow(55_000) });
  await openFile(page, repo, "slow.js", 1, 2);
  await expect(page.getByTestId("file-not-analysed")).toBeVisible();
  await expect(page.getByTestId("editor").locator(".view-line").first()).toContainText("function f0");
  // Within the page: loading a new one would cancel the editor's worker, which is still busy with the long file.
  await page.getByTestId("side-files").click();
  await page.getByTestId("tree-item").filter({ hasText: "ok.js" }).first().click();
  await expect(page.getByTestId("workspace")).toHaveAttribute("data-path", "ok.js");
  await expect(page.getByTestId("file-not-analysed")).toHaveCount(0);
  await page.getByTestId("explain-view-words").click();
  await expect(page.getByTestId("explain-simple")).toContainText("fine");
});
