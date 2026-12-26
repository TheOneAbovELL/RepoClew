import { accessible, expect, importZip, openFile, shared, test } from "../support/app";

const repoOf = () => shared().repo;

test("someone who knows nothing gets from the overview to the first step, and can go on later", async ({ page }) => {
  await page.goto(`/app/repo/?repo=${repoOf()}`);
  await page.getByRole("link", { name: /Understand it from zero/ }).click();
  await expect(page.getByTestId("learn-home").filter({ visible: true })).toBeVisible();
  await page.getByTestId("reader-beginner").click();
  expect(await page.getByTestId("path-step").count()).toBeGreaterThan(3);
  const first = page.getByTestId("path-steps").getByRole("checkbox").first();
  await first.click();
  await expect(first).toHaveAttribute("aria-checked", "true");
  await page.reload();
  await expect(first).toHaveAttribute("aria-checked", "true");
});

test("technologies are explained and lead to the code", async ({ page }) => {
  await page.goto(`/app/learn/?repo=${repoOf()}&view=technologies`);
  await page.locator('[data-testid="technology"][data-id="fastapi"]').click();
  await expect(page.getByRole("heading", { name: "What it does here" })).toBeVisible();
  await expect(page.getByTestId("technologies")).toContainText("backend/app");
});

test("the architecture lesson moves the map, answers a choice and keeps its place between levels", async ({ page }) => {
  await page.goto(`/app/architecture/?repo=${repoOf()}&view=map&learn=1`);
  const title = page.getByTestId("chapter-title");
  await expect(title).toBeVisible();
  const seen = new Set<string>();
  for (let i = 0; i < 12; i++) {
    seen.add((await title.textContent())!);
    const next = page.getByTestId("chapter-next");
    if (!(await next.isVisible())) break;
    await next.click();
    await expect(title).not.toHaveText([...seen].at(-1)!);
  }
  expect(seen.size).toBeGreaterThan(5);
  const here = await title.textContent();
  await page.getByTestId("reader-deep").click();
  await expect(title).toHaveText(here!);
  await page.goto(`/app/architecture/?repo=${repoOf()}&view=map&learn=4`);
  await page.getByTestId("lesson-link").first().click();
  await expect(page.getByTestId("lesson-link").first()).toHaveAttribute("aria-pressed", "true");
});

test("the story of a function differs between readers and answers the five questions", async ({ page }) => {
  await openFile(page, repoOf(), "backend/app/services/checkout.py", 24, 33);
  const story = page.getByTestId("story"), texts = new Set<string>();
  for (const level of ["beginner", "learner", "intermediate", "advanced", "deep"]) {
    await page.getByTestId(`level-${level}`).click();
    await expect(story).toHaveAttribute("data-level", level);
    await expect(story).toHaveAttribute("aria-busy", "false");
    texts.add(await story.innerText());
  }
  expect(texts.size).toBe(5);
  for (const part of ["what", "how", "where", "whatif"]) await expect(page.getByTestId(`story-${part}`)).toBeVisible();
});

test("two repositories of one project are connected, searched and followed for a change", async ({ page }) => {
  test.setTimeout(150_000);
  const made = await page.request.post("/api/projects", { data: { name: "Shop system" }, headers: { "X-RepoClew": "1" } }), project = (await made.json()).id;
  const service = await importZip(page, project, { "requirements.txt": "fastapi\n", "app/main.py": 'from fastapi import FastAPI\n\nfrom app.stock import find_stock\n\napp = FastAPI()\n\n\n@app.get("/api/stock/{book_id}")\ndef read_stock(book_id: int):\n    """How many copies of a book are left."""\n    return find_stock(book_id)\n', "app/stock.py": "def find_stock(book_id):\n    return {\"left\": 3}\n", "app/__init__.py": "" });
  await importZip(page, project, { "package.json": '{"name": "shop-web", "dependencies": {"react": "19"}}', "src/api.ts": "export async function loadStock(id: number) {\n  const r = await fetch(`/api/stock/${id}`);\n  return r.json();\n}\n", "src/Book.tsx": "import { loadStock } from './api';\nexport function Book() {\n  loadStock(1);\n  return <p>Book</p>;\n}\n" });
  await page.goto(`/app/project/?project=${project}`);
  await expect(page.getByTestId("project-node")).toHaveCount(2);
  await expect(page.getByTestId("project-link").first()).toContainText("/api/stock");
  await accessible(page, "project");
  await page.getByTestId("project-search").fill("stock");
  await expect(page.getByTestId("project-result").first()).toBeVisible();
  const { symbols } = await (await page.request.get(`/api/repositories/${service}/file?path=app/stock.py`)).json();
  await page.goto(`/app/architecture/?repo=${service}&view=impact&symbol=${symbols[0].id}`);
  await expect(page.getByTestId("impact-across")).toContainText("loadStock");
});

test("a technology filters the map, and two parts are put side by side", async ({ page }) => {
  await page.goto(`/app/architecture/?repo=${repoOf()}&view=map&open=backend/app`);
  await page.getByTestId("map-technology").click();
  await page.getByTestId("map-tech-fastapi").click();
  await expect(page.getByTestId("map-overlay")).toContainText(/FastAPI is in \d+ files/);
  await page.getByTestId("map-form-list").click();
  await page.getByRole("button", { name: /^routes/ }).first().click();
  await page.getByTestId("map-compare").click();
  await page.getByRole("button", { name: /^services/ }).first().click();
  await expect(page.getByTestId("map-beside")).toContainText("routes uses services");
  await accessible(page, "side by side");
});

test("a rule about dependencies is written, checked and shown with its lines", async ({ page }) => {
  await page.goto(`/app/architecture/?repo=${repoOf()}&view=rules`);
  await page.getByTestId("rule-add").click();
  await page.getByTestId("rule-from").fill("backend/app/routes");
  await page.getByTestId("rule-to").fill("backend/app/models.py");
  await accessible(page, "a new rule");
  await page.getByTestId("rule-save").click();
  await expect(page.getByTestId("rule")).toHaveAttribute("data-state", "broken");
  await page.getByTestId("rule").getByRole("link").first().click();
  await expect(page.getByTestId("workspace")).toHaveAttribute("data-path", /^backend\/app\/routes\//);
});

test("the learning screens are accessible in light and dark", async ({ page }) => {
  test.setTimeout(120_000);
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    for (const [url, there] of [[`/app/learn/?repo=${repoOf()}`, "learn-home"], [`/app/learn/?repo=${repoOf()}&view=technologies`, "technologies"], [`/app/learn/?repo=${repoOf()}&view=story`, "story"], [`/app/architecture/?repo=${repoOf()}&view=access`, "access"], [`/app/architecture/?repo=${repoOf()}&view=map&learn=2`, "chapter-title"]] as const) {
      await page.goto(url);
      await expect(page.getByTestId(there).first()).toBeVisible();
      await page.waitForLoadState("networkidle");
      await accessible(page, `${colorScheme} ${there}`);
    }
  }
});

test("a lesson about several repositories points into each of them", async ({ page }) => {
  const all = await (await page.request.get("/api/projects")).json(), system = all.find((p: { name: string }) => p.name === "Shop system"); // made two tests before
  await page.goto(`/app/project/?project=${system.id}`);
  await page.getByTestId("project-learn").click();
  await expect(page.getByTestId("chapter-title")).toHaveText("What this system is made of");
  await page.getByTestId("chapter-next").click();
  await expect(page.getByTestId("chapter-title")).toHaveText("Who needs whom");
  await accessible(page, "project lesson");
  await page.getByTestId("lesson-link").first().click();
  await page.getByTestId("architecture-lesson").getByRole("link", { name: /line \d+/ }).first().click();
  await expect(page).toHaveURL(/\/app\/workspace\/\?.*repo=/);
});
