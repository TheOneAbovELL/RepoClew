import { accessible, expect, openFile, shared, test } from "../support/app";

const FILE = "backend/app/services/checkout.py";
const LEVELS = ["beginner", "learner", "intermediate", "advanced", "deep"] as const;

test("selecting code explains it, at five levels without selecting again", async ({ page }) => {
  await openFile(page, shared().repo, FILE);
  const lines = page.getByTestId("editor").locator(".view-line");
  await lines.nth(8).locator("span span").first().click(); // the text, not the line: the line is wider than the editor, and Playwright would scroll it sideways
  await page.keyboard.press("Shift+ArrowDown");
  await page.keyboard.press("Shift+ArrowDown");
  const panel = page.getByTestId("explain-panel");
  await page.getByTestId("explain-view-words").click();
  await expect(page.getByTestId("explain-simple")).toBeVisible();
  await expect(panel).toHaveAttribute("data-whole", "false");
  const start = await panel.getAttribute("data-start"), texts = new Set<string>();
  for (const level of LEVELS) {
    await page.getByTestId(`level-${level}`).click();
    await expect(panel).toHaveAttribute("data-level", level);
    await expect(panel).toHaveAttribute("data-start", start!);
    texts.add(await panel.innerText());
  }
  expect(texts.size).toBe(5);
});

test("tree, tabs, outline, search and go to definition", async ({ page }) => {
  await openFile(page, shared().repo, FILE);
  await page.getByTestId("side-files").click();
  await page.getByTestId("tree-filter").fill("books");
  await page.getByTestId("tree-item").filter({ hasText: "books.py" }).first().click();
  await expect(page.getByTestId("workspace")).toHaveAttribute("data-path", /books\.py$/);
  await expect(page.getByTestId("editor-tab")).toHaveCount(2);
  await page.getByTestId("side-search").click();
  await page.getByTestId("search-input").fill("place_order");
  await page.getByTestId("search-result").first().click();
  await expect(page.getByTestId("workspace")).toHaveAttribute("data-path", /checkout|orders/);
  await page.goto(`/app/workspace/?repo=${shared().repo}&path=backend/app/routes/orders.py&line=38`);
  const call = page.getByTestId("editor").locator(".view-line").filter({ hasText: "= place_order(" });
  await expect(call).toBeVisible();
  await page.waitForTimeout(800); // the editor scrolls to the line smoothly and redraws its rows meanwhile
  const at = await call.evaluate((line) => {
    const walk = document.createTreeWalker(line, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      const i = n.textContent!.indexOf("place_order");
      if (i < 0) continue;
      const r = document.createRange();
      r.setStart(n, i + 2);
      r.setEnd(n, i + 3);
      const b = r.getBoundingClientRect();
      return { x: b.x + 1, y: b.y + b.height / 2 };
    }
    return null;
  });
  await page.mouse.click(at!.x, at!.y);
  await page.keyboard.press("F12");
  await expect(page.getByTestId("workspace")).toHaveAttribute("data-path", FILE);
});

test("context, flow, dependencies and notes", async ({ page }) => {
  await openFile(page, shared().repo, FILE, 1, 40);
  for (const [tab, panel] of [["context", "context-panel"], ["flow", "flow-panel"], ["dependencies", "dependencies-panel"]] as const) {
    await page.getByTestId(`tab-${tab}`).click();
    await expect(page.getByTestId(panel)).not.toBeEmpty();
  }
  await page.getByTestId("tab-learn").click();
  await page.getByTestId("note-input").first().fill("Check the stock rule");
  await page.getByTestId("note-save").first().click();
  await expect(page.getByTestId("note").filter({ hasText: "Check the stock rule" })).toBeVisible();
});

test("a question is answered with citations that open the code", async ({ page }) => {
  await openFile(page, shared().repo, "README.md");
  await page.getByTestId("tab-ask").click();
  await page.getByTestId("ask-input").fill("Where is an order placed?");
  await page.getByTestId("ask-send").click();
  const cite = page.getByTestId("ask-message").last().getByTestId("citation").first();
  await expect(cite).toBeVisible({ timeout: 30_000 });
  const path = await cite.getAttribute("data-path");
  await cite.click();
  await expect(page.getByTestId("workspace")).toHaveAttribute("data-path", path!);
});

test.describe("when explaining fails", () => {
  test.use({ allowProblems: [/500/] });
  test("the editor still works and the explanation can be tried again", async ({ page }) => {
    await page.route("**/explain", (r) => r.fulfill({ status: 500, json: { detail: "Something went wrong on the server." } }));
    await openFile(page, shared().repo, FILE, 5, 9);
    await page.getByTestId("explain-view-words").click();
    const failed = page.getByTestId("explain-panel").getByTestId("error-state");
    await expect(failed).toBeVisible();
    await page.getByTestId("side-files").click();
    await page.getByTestId("tree-filter").fill("README");
    // The error of the first file stays on screen until then, so seeing it does not show that the second request was made.
    const second = page.waitForResponse((r) => r.url().endsWith("/explain") && !!r.request().postData()?.includes("README.md"));
    await page.getByTestId("tree-item").filter({ hasText: "README.md" }).first().click();
    await expect(page.getByTestId("editor").locator(".view-line").first()).toBeVisible();
    expect((await second).status()).toBe(500);
    await expect(failed).toBeVisible();
    await page.unroute("**/explain");
    await failed.getByTestId("error-retry").click();
    await expect(page.getByTestId("explain-simple")).toBeVisible();
  });
});

test("keyboard only: palette, file, explanation and level", async ({ page }) => {
  await openFile(page, shared().repo, "README.md");
  await page.locator("body").press("Control+k");
  await expect(page.getByTestId("palette")).toBeVisible();
  await page.keyboard.type("services/checkout");
  await expect(page.getByTestId("palette-item").first()).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("workspace")).toHaveAttribute("data-path", FILE);
  const level = page.getByTestId("level-deep");
  for (let i = 0; i < 80 && !(await level.evaluate((n) => n === document.activeElement || !!n.parentElement?.contains(document.activeElement))); i++) await page.keyboard.press("Tab");
  expect(await level.evaluate((n) => !!n.parentElement?.contains(document.activeElement)), "Tab reaches the level control").toBe(true);
});

test("every signed-in page is accessible in light and dark", async ({ page }) => {
  test.setTimeout(180_000);
  const { repo, project } = shared();
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    for (const url of ["/app/", `/app/import/?project=${project}`, `/app/repo/?repo=${repo}`, `/app/workspace/?repo=${repo}&path=${FILE}&line=1&end=20`, `/app/architecture/?repo=${repo}`, `/app/learn/?repo=${repo}`, `/app/docs/?repo=${repo}`, "/app/settings/"]) {
      await page.goto(url);
      await page.waitForLoadState("networkidle");
      await accessible(page, `${colorScheme} ${url.replace(/[0-9a-f]{32}/, "ID")}`);
    }
  }
});

test("the folders of the breadcrumbs explain themselves", async ({ page }) => {
  await openFile(page, shared().repo, "backend/app/routes/orders.py");
  await page.getByTestId("breadcrumbs").getByRole("button", { name: "routes", exact: true }).click();
  await expect(page.locator("#right-body")).toContainText("routes");
  await expect(page.locator("#right-body")).toContainText("orders.py");
});

test.describe("a part that cannot be loaded", () => {
  test.use({ allowProblems: [/503/] });
  test("says so and can be tried again", async ({ page }) => {
    let broken = true;
    await page.route(/\/catalogue\?.*symbol_id=/, (route) => (broken ? route.fulfill({ status: 503, json: { detail: "The server is busy." } }) : route.continue()));
    await openFile(page, shared().repo, "backend/app/services/pricing.py", 7, 12);
    await page.getByTestId("tab-flow").click();
    const said = page.getByText("The flows that pass through here could not be loaded.");
    await expect(said).toBeVisible({ timeout: 30_000 });
    broken = false;
    await said.getByRole("button", { name: "Try again" }).click();
    await expect(page.getByTestId("part-of")).toBeVisible();
  });
});
