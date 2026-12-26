import path from "node:path";
import { dir, expect, indexed, person, register, share, test } from "../support/app";

// A visitor who is not signed in is recognised by a 401 answer, which the browser itself reports.
test.use({ allowProblems: [/401.*\/api\/me/] });

test("register, create a project and import the sample", async ({ page }) => {
  test.setTimeout(150_000);
  await register(page, person());
  await page.getByTestId("new-project").first().click();
  await page.getByTestId("project-name").fill("Shared");
  await page.getByTestId("project-save").click();
  const project = page.getByTestId("project").filter({ hasText: "Shared" });
  await expect(project).toBeVisible();
  const id = (await project.getAttribute("data-project-id"))!;
  await page.goto(`/app/import/?project=${id}`);
  await page.getByTestId("import-tab-sample").click();
  await page.getByTestId("import-submit").click();
  const repo = await indexed(page);
  share({ repo, project: id });
  await page.context().storageState({ path: path.join(dir, "state.json") });
});
