import path from "node:path";
import { accessible, dir, expect, openFile, shared, test } from "../support/app";

const stub = `http://127.0.0.1:${Number(process.env.E2E_PORT ?? 8111) + 1}/ai/v1`;

test("a provider of one's own: added, chosen, allowed, refused and removed", async ({ page }) => {
  const { repo } = shared();
  await page.goto("/app/settings/#ai");
  const receivers = page.getByTestId("ai-receivers"), row = page.getByTestId("ai-provider");
  await expect(receivers).toContainText("No code leaves this server");
  await page.getByTestId("ai-vendor").selectOption("groq");
  await expect(page.getByTestId("ai-add-form")).toContainText("console.groq.com");
  await accessible(page, "adding a provider");
  await page.getByTestId("ai-add-form").screenshot({ path: path.join(dir, "ai-add.png") });

  await page.getByTestId("ai-vendor").selectOption("custom");
  await page.getByTestId("ai-address").fill(stub);
  await page.getByTestId("ai-key").fill("stand-in-key-0001");
  await page.getByTestId("ai-save").click();
  await page.getByTestId("ai-model").selectOption("stand-in-large");
  await expect(receivers).toContainText("receives nothing yet");
  await expect(row).toContainText("ending in 0001");
  expect(await page.content()).not.toContain("stand-in-key-0001");
  await accessible(page, "a stored provider");

  await page.goto(`/app/repo/?repo=${repo}`);
  await page.getByTestId("ai-switch").click();
  await page.getByTestId("ai-accept").click();
  await expect(page.getByTestId("ai-switch")).toBeChecked();
  const ask = async (question: string) => {
    await openFile(page, repo, "backend/app/routes/orders.py");
    await page.getByTestId("tab-ask").click();
    await page.getByTestId("ask-input").fill(question);
    await page.getByTestId("ask-send").click();
    return page.getByTestId("ask-message").last();
  };
  const said = await ask("What happens when an order is placed?");
  await expect(said).toContainText("The stand-in worded this from the evidence");
  await expect(said.getByTestId("citation").first()).toBeVisible();

  await page.request.get(`${stub}/refuse`);
  await expect(await ask("What does create_order do?")).toContainText("rejected the configured key");
  await expect(page.getByTestId("ask-message").last()).toContainText("create_order");
  await page.request.get(`${stub}/refuse`);

  await page.goto("/app/settings/#ai");
  await expect(page.getByTestId("ai-status")).toContainText("Key refused");
  await expect(receivers).toContainText("Code from 1 repository goes to");
  await row.screenshot({ path: path.join(dir, "ai-row.png") });
  await page.getByTestId("ai-check").click();
  await expect(page.getByTestId("ai-status")).toContainText("Working");
  await page.getByTestId("ai-remove").click();
  await page.getByTestId("confirm-ok").click();
  await expect(receivers).toContainText("No code leaves this server");
  await page.request.patch(`/api/repositories/${repo}`, { data: { ai_enabled: false }, headers: { "X-RepoWeave": "1" } });
});
