import { expect, test } from "@playwright/test";

test("live FastAPI backend serves incidents, investigation, and evaluation cleanly", async ({
  page,
}) => {
  const errors: string[] = [];
  const badHttp: string[] = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("response", (r) => {
    if (r.status() >= 400 && !r.url().includes("favicon")) {
      badHttp.push(`${r.status()} ${r.url()}`);
    }
  });

  await page.goto("/command", { waitUntil: "networkidle" });
  await expect(page.locator("main")).toContainText("Command Centre");
  await expect(page.locator("main")).toContainText("DEMO:payment-cpu-001");
  // the sidebar must not claim to show demo data when a live backend answers
  await expect(page.locator("aside")).toContainText("Read only");
  await expect(page.locator("aside")).not.toContainText("Demo data");

  await page.goto("/incidents", { waitUntil: "networkidle" });
  await expect(page.locator("main")).toContainText("DEMO:payment-cpu-001");

  await page.goto("/investigations/demo-quickstart_csv", { waitUntil: "networkidle" });
  await expect(page.locator("main")).toContainText("shop:payment");

  await page.goto("/evaluation", { waitUntil: "networkidle" });
  await expect(page.locator("main")).toContainText("Does it stay silent when nothing is wrong?");
  await expect(page.locator("main")).toContainText("327 of 360 failures");

  expect(errors).toEqual([]);
  expect(badHttp).toEqual([]);
});

test("visitors may only read, an analyst's key also allows uploads", async ({ page }) => {
  const key = process.env.OPSWEAVE_API_KEY_ANALYST ?? "";
  test.skip(!key, "needs a read-only backend that was started with OPSWEAVE_API_KEY_ANALYST");
  const uploadExample = async () => {
    await page.getByRole("button", { name: "Upload your own telemetry" }).click();
    await page.locator("form").getByRole("button", { name: "Investigate" }).click();
  };

  await page.goto("/incidents", { waitUntil: "networkidle" });
  await uploadExample();
  await expect(page.locator("form").getByRole("alert")).toContainText("You can only read on this backend.");

  // the key is kept in memory only, so go on by link: a page load would forget it
  const menu = page.locator("aside");
  await menu.getByRole("link", { name: "Settings" }).click();
  await page.getByLabel("API key").fill(key);
  await page.getByRole("button", { name: "Connect" }).click();
  await expect(page.locator("main")).toContainText("Every page now asks this backend.");
  await menu.getByRole("link", { name: "Incident Explorer" }).click();
  await uploadExample();
  await page.waitForURL("**/investigations/**");
  // the backend must understand the example that the form offers
  await expect(page.locator("main")).toContainText("Look at payments first");
  await expect(page.locator("main")).toContainText("Only 1 minute 30 seconds of data before the alert");
});
