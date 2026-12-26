import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { accessible, dir, expect, importZip, person, register, test } from "../support/app";

// A visitor who is not signed in is recognised by a 401 answer, which the browser itself reports.
test.use({ allowProblems: [/401/, /403/] });
const CODE = { "shop.py": 'def total(prices):\n    """Adds up prices."""\n    return sum(prices)\n' };

test("a project is shared with a reader, who sees a reason that its owner wrote", async ({ page, browser, baseURL }) => {
  test.setTimeout(150_000);
  const name = `Shared shop ${Date.now()}`, made = await page.request.post("/api/projects", { data: { name }, headers: { "X-RepoClew": "1" } }), project = (await made.json()).id;
  const repo = await importZip(page, project, CODE);
  await page.goto(`/app/learn/?repo=${repo}&view=story&path=shop.py`);
  await page.getByTestId("reason-write").click();
  await page.getByTestId("reason-text").fill("Tax is left out on purpose, because it differs by country.");
  await page.getByTestId("reason-save").click();
  const owner = (await (await page.request.get("/api/me")).json()).name as string; // another test changes it
  await expect(page.getByTestId("by-person")).toContainText(`Written by ${owner}`);
  await page.goto(`/app/project/?project=${project}`);
  await page.getByTestId("project-people").click();
  await page.getByLabel("Who is it for?").fill("Ada");
  await page.getByTestId("invite-make").click();
  const link = await page.getByTestId("invite-link").locator("code").innerText();
  await accessible(page, "people");

  const other = await (await browser.newContext({ baseURL, storageState: { cookies: [], origins: [] } })).newPage(), ada = { ...person(), name: "Ada" };
  await other.goto(link);
  await expect(other).toHaveURL(/\/login\/\?next=/); // she has no account yet; the invitation waits
  await other.getByRole("link", { name: "Create an account" }).click();
  await other.getByTestId("auth-name").fill(ada.name);
  await other.getByTestId("auth-email").fill(ada.email);
  await other.getByTestId("auth-password").fill(ada.password);
  await other.getByTestId("auth-submit").click();
  await expect(other.getByTestId("invitation")).toContainText(`${owner} invites you to ${name}`);
  expect(other.url(), "the code does not stay in the address").not.toContain("#");
  await other.getByTestId("invitation-accept").click();
  await expect(other).toHaveURL(new RegExp(`/app/project/\\?project=${project}`));
  await expect(other.getByText("You are a reader.")).toBeVisible();
  await expect(other.getByRole("link", { name: "Add a repository" })).toHaveCount(0);
  await other.goto(`/app/learn/?repo=${repo}&view=story&path=shop.py`);
  await expect(other.getByText("Tax is left out on purpose")).toBeVisible();
  await expect(other.getByTestId("reason-write")).toHaveCount(0);

  await page.reload();
  await page.getByTestId("project-people").click();
  await page.getByRole("button", { name: "Remove Ada" }).click();
  await expect(page.getByTestId("member-list").getByRole("listitem")).toHaveCount(1);
  await other.reload();
  await expect(other.getByText("Tax is left out on purpose")).toHaveCount(0);
  await other.context().close();
});

test("a forgotten password is replaced with a link from a message", async ({ browser, baseURL }) => {
  const page = await (await browser.newContext({ baseURL, storageState: { cookies: [], origins: [] } })).newPage(), who = person(), fresh = `${who.password}-new`;
  await register(page, who);
  await page.context().clearCookies();
  await page.goto("/login/");
  await page.getByTestId("auth-forgot").click();
  await page.getByTestId("forgot-email").fill(who.email);
  await page.getByTestId("forgot-submit").click();
  await expect(page.getByTestId("forgot-sent")).toBeVisible();
  const file = path.join(dir, "mail", "mail.jsonl"), link = () => existsSync(file) ? readFileSync(file, "utf8").trim().split("\n").map((l) => JSON.parse(l) as string).filter((m) => m.includes(who.email)).map((m) => /http\S+\/reset\/#\S+/.exec(m)?.[0]).find(Boolean) : undefined;
  await expect.poll(link).toBeTruthy();
  await page.goto(link()!);
  await page.getByTestId("reset-password").fill(fresh);
  await accessible(page, "reset");
  await page.getByTestId("reset-submit").click();
  await page.getByTestId("reset-done").click();
  await page.getByTestId("auth-email").fill(who.email);
  await page.getByTestId("auth-password").fill(fresh);
  await page.getByTestId("auth-submit").click();
  await expect(page).toHaveURL(/\/app\/$/);
  await page.context().close();
});
