import { readFileSync } from "node:fs";
import { accessible, expect, shared, test } from "../support/app";

const at = (view: string, more = "") => `/app/architecture/?repo=${shared().repo}&view=${view}${more}`;

test("sizes are shown without a history, and how to add one", async ({ page }) => {
  await page.goto(at("history"));
  await expect(page.getByTestId("history-tile").first()).toBeVisible();
  await expect(page.getByTestId("history-none")).toBeVisible();
  await expect(page.getByTestId("history-command")).toContainText("--numstat");
  await page.locator('[data-testid="history-tile"][data-path$=".py"]').first().click();
  await expect(page.getByTestId("history-file")).toBeVisible();
});

test("the first tour goes over the map from stop to stop", async ({ page }) => {
  await page.goto(`/app/learn/?repo=${shared().repo}`);
  await page.getByTestId("tour-link").first().click();
  const title = page.getByTestId("tour-title");
  await expect(title).toBeVisible();
  let before = await title.textContent();
  for (let i = 0; i < 3; i++) {
    await page.getByTestId("tour-next").click();
    await expect(title).not.toHaveText(before!);
    before = await title.textContent();
    // The box that is marked is the file itself: the folders around it were opened.
    await expect(page.locator('[data-testid="map-node"][data-chosen="true"]:is([data-kind="file"], [data-kind="symbol"])')).toHaveCount(1);
  }
  await page.goBack();
  await expect(title).not.toHaveText(before!);
});

test("the map is saved as a drawing and as a picture", async ({ page }) => {
  await page.goto(at("map"));
  await expect(page.getByTestId("map-node").first()).toBeVisible();
  for (const [kind, start] of [["svg", "<svg"], ["png", "\u0089PNG"]] as const) {
    await page.getByTestId("map-save").click();
    const [file] = await Promise.all([page.waitForEvent("download"), page.getByTestId(`map-save-${kind}`).click()]);
    expect(file.suggestedFilename()).toMatch(new RegExp(`\\.${kind}$`));
    const body = readFileSync(await file.path(), "latin1");
    expect(body.startsWith(start)).toBe(true);
    expect(body.length).toBeGreaterThan(2000);
  }
});

test("a new name is previewed and saved as a patch", async ({ page }) => {
  await page.goto(`/app/workspace/?repo=${shared().repo}&path=backend/app/services/checkout.py&line=1`);
  const { symbols } = await (await page.request.get(`/api/repositories/${shared().repo}/file?path=backend/app/services/checkout.py`)).json(), s = symbols.find((x: { name: string }) => x.name === "place_order");
  await page.goto(`/app/workspace/?repo=${shared().repo}&path=backend/app/services/checkout.py&line=${s.start}&end=${s.end}`);
  await page.getByTestId("tab-dependencies").click();
  await page.getByTestId("rename-open").click();
  await page.getByTestId("rename-name").fill("class");
  await page.getByTestId("rename-run").click();
  await expect(page.getByTestId("rename")).toContainText("already has a meaning");
  await page.getByTestId("rename-name").fill("submit_order");
  await page.getByTestId("rename-run").click();
  await expect(page.getByTestId("rename-result")).toContainText("proven");
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByTestId("rename-save").click()]);
  expect(readFileSync(await file.path(), "utf8")).toContain("+def submit_order(");
});

test("the new screens are accessible in light and dark", async ({ page }) => {
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    for (const [url, there] of [[at("history"), "history-tile"], [at("map", "&tour=start&stop=2"), "tour-title"]] as const) {
      await page.goto(url);
      await expect(page.getByTestId(there).first()).toBeVisible();
      await page.waitForLoadState("networkidle");
      await accessible(page, `${colorScheme} ${there}`);
    }
  }
});
