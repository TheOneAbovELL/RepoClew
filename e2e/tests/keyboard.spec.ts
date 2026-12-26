import type { Locator, Page } from "@playwright/test";
import { expect, indexed, openFile, shared, test } from "../support/app";

/** Presses Tab until the control has the focus. Fails when Tab never gets there. */
async function tabTo(page: Page, target: Locator, most = 80) {
  await expect(target).toBeAttached(); // the text field of the editor has no size of its own in Firefox
  for (let i = 0; i < most; i++) {
    if (await target.evaluate((n) => n === document.activeElement)) return;
    await page.keyboard.press("Tab");
  }
  throw new Error(`Tab did not reach ${target}`);
}

test("create a project, import the sample and delete it without a mouse", async ({ page }) => {
  test.setTimeout(150_000);
  await page.goto("/app/");
  await tabTo(page, page.getByTestId("new-project").first());
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("project-name")).toBeFocused();
  await page.keyboard.type("By keyboard");
  await page.keyboard.press("Enter");
  const project = page.getByTestId("project").filter({ hasText: "By keyboard" });
  await expect(project).toBeVisible();
  await page.goto(`/app/import/?project=${await project.getAttribute("data-project-id")}`);
  await tabTo(page, page.locator('[role="tab"][aria-selected="true"]'));
  const sample = page.getByTestId("import-tab-sample");
  for (let i = 0; i < 6 && (await sample.getAttribute("aria-selected")) !== "true"; i++) {
    await page.keyboard.press("ArrowRight"); // arrows, as the tab pattern asks
    if (await sample.evaluate((n) => n === document.activeElement)) await page.keyboard.press("Enter");
  }
  expect.soft(await sample.getAttribute("aria-selected"), "arrow keys move between the sources").toBe("true");
  if ((await sample.getAttribute("aria-selected")) !== "true") {
    await tabTo(page, sample);
    await page.keyboard.press("Enter");
  }
  await tabTo(page, page.getByTestId("import-submit"));
  await page.keyboard.press("Enter");
  const repo = await indexed(page);
  await tabTo(page, page.getByTestId("repo-menu"));
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("repo-delete")).toBeVisible();
  await page.keyboard.press("End");
  await expect(page.getByTestId("repo-delete")).toBeFocused();
  await page.keyboard.press("Enter");
  const dialog = page.getByTestId("confirm-dialog");
  await expect(dialog).toBeVisible();
  expect(await dialog.evaluate((n) => n.contains(document.activeElement)), "the dialog takes the focus").toBe(true);
  for (let i = 0; i < 12; i++) await page.keyboard.press("Tab");
  expect(await dialog.evaluate((n) => n.contains(document.activeElement)), "Tab stays inside the dialog").toBe(true);
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(page.getByTestId("repo-menu"), "the focus returns to the button that opened it").toBeFocused();
  expect((await page.request.get(`/api/repositories/${repo}`)).status(), "Escape deletes nothing").toBe(200);
});

test("select code, explain it and leave the editor without a mouse", async ({ page, browserName }) => {
  await openFile(page, shared().repo, "backend/app/services/checkout.py");
  await tabTo(page, page.getByTestId("editor").locator("textarea, [role=textbox]").first());
  for (let i = 0; i < 23; i++) await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Shift+ArrowDown");
  await page.keyboard.press(browserName === "webkit" ? "Meta+Enter" : "Control+Enter"); // WebKit says that it is a Mac
  const panel = page.getByTestId("explain-panel");
  await expect(panel).toHaveAttribute("data-start", "24");
  for (let i = 0; i < 12 && (await page.getByTestId("editor").evaluate((n) => n.contains(document.activeElement))); i++) await page.keyboard.press("Tab");
  expect(await page.getByTestId("editor").evaluate((n) => n.contains(document.activeElement)), "Tab leaves the editor").toBe(false);
  await tabTo(page, page.getByTestId("explain-line").first());
});
