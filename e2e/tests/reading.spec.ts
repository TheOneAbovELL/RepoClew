import { expect, shared, test } from "../support/app";

test("execution flow: the list fits a laptop, is filtered, put away and stays away", async ({ page }) => {
  await page.goto(`/app/architecture/?repo=${shared().repo}&view=flow`);
  const list = page.getByTestId("side-list"), items = page.getByTestId("flow-item");
  await expect(items.first()).toBeVisible();
  await expect(page.getByTestId("flow-step").first()).toBeVisible();
  await expect(page.getByTestId("legend")).toContainText("Inferred");
  // Neither the window nor the list beside the chain scrolls at the height of a laptop.
  await expect.poll(() => page.evaluate(() => { const l = document.querySelector("[data-testid=side-list]")!; return [document.documentElement.scrollHeight <= window.innerHeight, l.scrollHeight <= l.clientHeight]; })).toEqual([true, true]);

  await page.getByTestId("flow-filter").click();
  await page.getByRole("menuitemradio", { name: /Web addresses/ }).click();
  await expect(page.locator('[data-testid="flow-item"]:not([data-kind="endpoint"])')).toHaveCount(0);
  await expect(items.first()).toBeVisible();

  await page.getByRole("button", { name: "Hide the list" }).click();
  await expect(list).toBeHidden();
  await page.reload();
  await expect(page.getByTestId("flow-step").first()).toBeVisible();
  await expect(list).toBeHidden();
  await page.getByRole("button", { name: "Show the list" }).click();
  await expect(list).toBeVisible();
});

test("projects: the actions of a row show when it is pointed at or reached by keyboard", async ({ page }) => {
  await page.goto("/app/");
  const row = page.locator(`[data-testid="repo-row"][data-repo-id="${shared().repo}"]`), code = row.getByRole("link", { name: /^Code: / });
  await expect(code).toHaveCSS("opacity", "0");
  await row.getByRole("link").first().focus();
  await expect(code).toHaveCSS("opacity", "1");
  await row.getByRole("link").first().blur();
  await expect(code).toHaveCSS("opacity", "0");
  await row.hover();
  await expect(code).toHaveCSS("opacity", "1");
});
