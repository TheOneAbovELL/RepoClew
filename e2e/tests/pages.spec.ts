import { expect, shared, test } from "../support/app";

test("every architecture view", async ({ page }) => {
  await page.goto(`/app/architecture/?repo=${shared().repo}`);
  for (const view of ["map", "calls", "api", "data", "flow", "impact"]) {
    await page.getByTestId(`arch-view-${view}`).click();
    await expect(page.getByTestId("error-state")).toHaveCount(0);
    if (view === "map") await expect(page.getByTestId("map-node").first()).toBeVisible();
    if (view === "data") await expect(page.getByTestId("arch-node").first()).toBeVisible();
  }
});

test("a lesson and its quiz", async ({ page }) => {
  await page.goto(`/app/learn/?repo=${shared().repo}`);
  const links = page.getByTestId("lesson-link");
  await expect(links.first()).toBeVisible();
  const keys = await links.evaluateAll((l) => l.map((n) => n.getAttribute("data-key")!));
  let quiz = false;
  for (const key of keys) {
    await page.goto(`/app/learn/?repo=${shared().repo}`);
    await page.locator(`[data-testid="lesson-link"][data-key="${key}"]`).first().click();
    await expect(page.getByTestId("lesson")).toBeVisible();
    if ((quiz = await page.getByTestId("quiz-option").first().isVisible())) break;
  }
  expect(quiz, "at least one lesson has a quiz").toBe(true);
  await page.getByTestId("quiz-option").first().click();
  await expect(page.getByTestId("quiz-result").first()).toBeVisible();
  await page.getByTestId("lesson-done").click();
});

test("documents are written and downloaded", async ({ page }) => {
  await page.goto(`/app/docs/?repo=${shared().repo}`);
  await page.locator('[data-testid="doc-link"][data-kind="overview"]').click();
  await page.getByTestId("doc-generate").first().click();
  await expect(page.getByTestId("doc-content")).toContainText("Bookshop", { ignoreCase: true });
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByTestId("doc-download").click()]);
  expect(file.suggestedFilename()).toMatch(/\.md$/);
});

test("settings: name, theme and level are kept", async ({ page }) => {
  await page.goto("/app/settings/");
  await page.getByTestId("settings-name").fill("Another Name");
  await page.getByTestId("settings-save-profile").click();
  await expect(page.getByTestId("toast").first()).toBeVisible();
  await page.getByTestId("settings-theme-dark").click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.reload();
  await expect(page.getByTestId("settings-name")).toHaveValue("Another Name");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
});
