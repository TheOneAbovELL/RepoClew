import { archive, expect, importZip, indexed, openFile, shared, test } from "../support/app";

const XSS = '<img src=x onerror="window.__xss=1">';

test("ZIP upload shows progress and ends in an overview", async ({ page }) => {
  await page.goto(`/app/import/?project=${shared().project}`);
  const repo = await importZip(page, shared().project, { "README.md": "# Counter\n\nCounts things for people who like counting.\n", "main.py": "def count(x):\n    return len(x)\n" });
  await expect(page.getByTestId("repo-about")).toContainText("Counts things");
  await openFile(page, repo, "main.py");
});

test("GitHub import through a local stand-in", async ({ page }) => {
  await page.goto(`/app/import/?project=${shared().project}`);
  await page.getByTestId("import-tab-github").click();
  await page.getByTestId("import-github-input").fill("acme/tool");
  await page.getByTestId("import-submit").click();
  const repo = await indexed(page);
  await expect(page.getByTestId("repo-about")).toContainText("Counts the words");
  await page.goto(`/app/architecture/?repo=${repo}&view=impact&show=pasted`);
  await page.getByTestId("pull-list").getByRole("button").first().click();
  await expect(page.getByTestId("pull-about")).toContainText("Count characters instead");
  await expect(page.getByTestId("pasted")).toContainText("count_words");
});

test.describe("refused", () => {
  test.use({ allowProblems: [/400|404|415|422/] });
  test("a file that is no archive is refused with a reason", async ({ page }) => {
    await page.goto(`/app/import/?project=${shared().project}`);
    await page.getByTestId("import-tab-zip").click();
    await page.getByTestId("import-zip-input").setInputFiles({ name: "broken.zip", mimeType: "application/zip", buffer: Buffer.from("this is not a zip") });
    await page.getByTestId("import-submit").click();
    await expect(page.getByTestId("index-error").or(page.getByTestId("import-error"))).toContainText(/zip/i);
  });

  test("a GitHub repository that does not exist", async ({ page }) => {
    await page.goto(`/app/import/?project=${shared().project}`);
    await page.getByTestId("import-tab-github").click();
    await page.getByTestId("import-github-input").fill("acme/missing");
    await page.getByTestId("import-submit").click();
    await expect(page.getByTestId("import-error").or(page.getByTestId("index-error"))).toContainText(/acme\/missing/);
  });
});

test("repository text never becomes markup", async ({ page }) => {
  test.setTimeout(120_000);
  const repo = await importZip(page, shared().project, {
    "README.md": `# ${XSS}\n\n${XSS} [press](javascript:window.__xss=2) a paragraph long enough for the overview to show it.\n\n<script>window.__xss=3</script>\n`,
    [`${XSS.replaceAll("/", "")}.py`]: `"""${XSS}"""\n\n\ndef run():\n    """${XSS}"""\n    return "${XSS}"\n`,
    "main.py": `def main():\n    """[x](javascript:window.__xss=4) ${XSS}"""\n    return 1\n`,
  });
  await openFile(page, repo, "main.py", 1, 3);
  await page.getByTestId("explain-view-words").click();
  await expect(page.getByTestId("explain-simple")).toBeVisible();
  await openFile(page, repo, `${XSS}.py`, 4, 6);
  await page.getByTestId("explain-view-words").click();
  await expect(page.getByTestId("explain-simple")).toBeVisible();
  for (const p of ["architecture", "learn", "docs"]) {
    await page.goto(`/app/${p}/?repo=${repo}`);
    await page.waitForLoadState("networkidle");
  }
  await page.getByTestId("doc-generate").first().click();
  await expect(page.getByTestId("doc-content")).toBeVisible();
  expect(await page.locator('img[src="x"]').count()).toBe(0);
  expect(await page.locator('a[href^="javascript:"]').count()).toBe(0);
  expect(await page.evaluate(() => (window as unknown as { __xss?: number }).__xss)).toBeUndefined();
});

test("renaming and deleting a repository and a project", async ({ page }) => {
  await page.goto("/app/");
  await page.getByTestId("new-project").first().click();
  await page.getByTestId("project-name").fill("Short lived");
  await page.getByTestId("project-save").click();
  const project = page.getByTestId("project").filter({ hasText: "Short lived" });
  const id = (await project.getAttribute("data-project-id"))!;
  const repo = await importZip(page, id, { "a.py": "x = 1\n" });
  await page.getByTestId("repo-update-input").setInputFiles(archive({ "a.py": "x = 1\n", "added.py": "y = 2\n" }));
  await expect.poll(async () => (await (await page.request.get(`/api/repositories/${repo}`)).json()).version.number, { timeout: 30_000 }).toBe(2);
  await page.getByTestId("repo-menu").click();
  await page.getByTestId("repo-delete").click();
  const input = page.getByTestId("confirm-input");
  if (await input.isVisible()) await input.fill((await input.getAttribute("placeholder")) || "project");
  await page.getByTestId("confirm-ok").click();
  await expect(page).toHaveURL(/\/app\/$/);
  expect((await page.request.get(`/api/repositories/${repo}`)).status()).toBe(404);
  const card = page.locator(`[data-testid="project"][data-project-id="${id}"]`);
  await card.getByTestId("project-menu").click();
  await page.getByTestId("project-delete").click();
  if (await input.isVisible()) await input.fill("Short lived");
  await page.getByTestId("confirm-ok").click();
  await expect(card).toHaveCount(0);
});
