import { expect, openFile, shared, test } from "../support/app";

test("no page scrolls sideways on a phone", async ({ page }) => {
  const { repo, project } = shared();
  for (const url of ["/", "/app/", `/app/import/?project=${project}`, `/app/repo/?repo=${repo}`, `/app/architecture/?repo=${repo}`, `/app/learn/?repo=${repo}`, `/app/learn/?repo=${repo}&view=technologies`, `/app/learn/?repo=${repo}&view=story`, `/app/architecture/?repo=${repo}&view=map&learn=5`, `/app/architecture/?repo=${repo}&view=history`, `/app/architecture/?repo=${repo}&view=access`, `/app/architecture/?repo=${repo}&view=infrastructure`, `/app/project/?project=${project}`, `/app/docs/?repo=${repo}`, "/app/settings/"]) {
    await page.goto(url);
    await page.waitForLoadState("networkidle");
    const extra = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(extra, `${url} is wider than the screen`).toBeLessThanOrEqual(0);
  }
});

test("files, code and explanation are one tap apart", async ({ page }) => {
  await openFile(page, shared().repo, "backend/app/services/checkout.py", 1, 20);
  await page.getByTestId("pane-switch-explain").click();
  await page.getByTestId("explain-view-words").click();
  await expect(page.getByTestId("explain-simple")).toBeVisible();
  await page.getByTestId("pane-switch-files").click();
  await expect(page.getByTestId("tree-item").first()).toBeVisible();
  await page.getByTestId("pane-switch-code").click();
  await expect(page.getByTestId("editor")).toBeVisible();
});
