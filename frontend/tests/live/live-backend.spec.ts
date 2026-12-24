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

  await page.goto("/", { waitUntil: "networkidle" });
  await expect(page.locator("main")).toContainText(/Command Centre/i);
  // Must NOT display the static snapshot badge when backed by live FastAPI
  await expect(page.locator("aside")).not.toContainText("Static Snapshot");

  await page.goto("/incidents", { waitUntil: "networkidle" });
  await expect(page.locator("main")).toContainText("DEMO:payment-cpu-001");

  await page.goto("/investigations/demo-quickstart_csv", { waitUntil: "networkidle" });
  await expect(page.locator("main")).toContainText("shop:payment");

  await page.goto("/evaluation", { waitUntil: "networkidle" });
  await expect(page.locator("main")).toContainText("False Alarms on Healthy Multimodal Telemetry");

  expect(errors).toEqual([]);
  expect(badHttp).toEqual([]);
});
