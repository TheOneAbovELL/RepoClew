import { accessible, expect, person, register, test } from "../support/app";

test.use({ storageState: { cookies: [], origins: [] }, allowProblems: [/40[149]|422|ERR_FAILED/] });

test("register, sign out, sign in, wrong password", async ({ page }) => {
  const who = person();
  await register(page, who);
  await page.getByTestId("account-menu").click();
  await page.getByTestId("sign-out").click();
  await expect(page).not.toHaveURL(/\/app\//);
  await page.goto("/app/");
  await expect(page).toHaveURL(/\/login\//);
  await page.getByTestId("auth-email").fill(who.email);
  await page.getByTestId("auth-password").fill("not the password");
  await page.getByTestId("auth-submit").click();
  await expect(page.getByTestId("auth-error")).toBeVisible();
  await page.getByTestId("auth-password").fill(who.password);
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/app\/$/);
});

test("signing in never leads to another site", async ({ page }) => {
  const left: string[] = [];
  // Nothing outside this machine is contacted: the attempt itself is what is being tested.
  await page.route((u) => u.hostname !== "127.0.0.1", (r) => { left.push(r.request().url()); return r.abort(); });
  await register(page, person());
  for (const next of ["https://example.com", "//example.com", "/\\example.com", "javascript:alert(1)", "/app/../..//example.com"]) {
    await page.goto(`/login/?next=${encodeURIComponent(next)}`);
    await page.waitForTimeout(1500);
    expect.soft(left.splice(0), `next=${next}`).toEqual([]);
  }
});

test("public pages are accessible in light and dark", async ({ page }) => {
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    for (const url of ["/", "/login/", "/register/"]) {
      await page.goto(url);
      await expect(page.locator("h1").first()).toBeVisible();
      await accessible(page, `${colorScheme} ${url}`);
    }
  }
});
