import { expect, test } from "@playwright/test";

test.skip(process.env.LOC01_E2E !== "true", "Requires the isolated FastAPI location preview");

test("an administrator can pause a zone and see the new PIN decision and audit entry", async ({ page }) => {
  await page.goto("/admin");
  await page.getByRole("button", { name: /Administrator Publication/i }).click();
  await expect(page.getByRole("heading", { name: "Delivery operations" })).toBeVisible();
  await page.getByText("DEMO-001 Gurugram · open", { exact: true }).click();
  const form = page.locator("details").filter({ has: page.getByText("DEMO-001 Gurugram · open", { exact: true }) });
  await form.getByLabel("Operational status").selectOption("paused");
  await form.getByLabel("Reason for change").fill("Synthetic verification pause");
  await form.getByRole("button", { name: "Save change" }).click();
  await expect(page.getByText("Delivery configuration saved.", { exact: true })).toBeVisible();
  await page.getByLabel("Inspect PIN").fill("122002");
  await page.getByRole("button", { name: "Inspect delivery PIN" }).click();
  await expect(page.getByText(/122002 · Delivery is temporarily paused/)).toBeVisible();
  await page.getByText(/system-admin · zone saved/).click();
  await expect(page.getByText(/Synthetic verification pause/)).toBeVisible();
});

test("a guest opts in for an uncovered PIN and withdraws using the saved code", async ({ page }) => {
  await page.goto("/");
  await page.locator("#editorial-location").click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Delivery PIN").fill("400001");
  await dialog.getByRole("button", { name: "Check delivery", exact: true }).click();
  await dialog.getByText("Notify Me", { exact: true }).click();
  await dialog.getByLabel("Notification email").fill("fictional-browser@example.test");
  await dialog.getByRole("checkbox").check();
  await dialog.getByRole("button", { name: "Save notification request" }).click();
  await expect(dialog.getByText(/Coverage interest request received/)).toBeVisible();
  const code = await dialog.getByLabel("Withdrawal code").inputValue();
  expect(code).toMatch(/^[0-9a-f]{64}$/);
  await page.goto("/policies");
  await page.getByLabel("Withdrawal code").fill(code);
  await page.getByRole("button", { name: "Withdraw coverage consent" }).click();
  await expect(page.getByText("Withdrawal request received.", { exact: true })).toBeVisible();
});
