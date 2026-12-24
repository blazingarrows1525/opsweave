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

test("the Evidence Gate is answered by the backend, for its examples and for a file of your own", async ({ page }) => {
  const asked: { path: string; body: Record<string, unknown>; status: number }[] = [];
  page.on("response", (r) => {
    if (r.request().method() === "POST") asked.push({ path: new URL(r.url()).pathname, body: r.request().postDataJSON(), status: r.status() });
  });
  const main = page.locator("main");
  const verdict = main.getByRole("status").filter({ hasText: /^(Blocked|Needs revision|Pass|Regressed|Wait|Critical|Healthy|Warning)$/ });

  await page.goto("/workbench", { waitUntil: "networkidle" });
  await expect(main).toContainText("Worked out by your backend at http://127.0.0.1:8000");
  await expect(verdict).toHaveText("Blocked");
  await expect(main.locator("mark")).toHaveText(["caused by", "12x", "900 ms", "85%"]);
  await main.getByRole("button", { name: "Worded with care" }).click();
  await expect(verdict).toHaveText("Pass");

  await main.getByRole("button", { name: "Compare a release" }).click();
  await main.getByRole("button", { name: "One odd signal" }).click();
  await expect(verdict).toHaveText("Regressed");
  await main.getByRole("button", { name: "Strict", exact: true }).click();
  await expect(verdict).toHaveText("Pass");
  expect(asked.filter((a) => a.path === "/api/v1/diff").at(-1)?.body.mode).toBe("strict");

  // the backend must say the same as the results that the demo ships
  const shipped = await (await page.request.get("/demo/workbench.json")).json();
  for (const example of shipped.examples) {
    const recording = await (await page.request.get(`/demo/workbench/${example.id}.json`)).json();
    for (const mode of ["balanced", "strict"]) {
      const live = await (await page.request.post("http://127.0.0.1:8000/api/v1/diff", { data: { ...recording, mode } })).json();
      expect(live, `${example.id}, ${mode}`).toMatchObject({ verdict: example.reports[mode].verdict, services: example.reports[mode].services });
    }
  }

  const file = page.getByLabel("Open your own");
  await file.setInputFiles({ name: "notes.json", mimeType: "application/json", buffer: Buffer.from('{"before": {}}') });
  await expect(main.getByRole("alert").filter({ hasText: "This file" })).toContainText('This file has no "after" part.');
  await file.setInputFiles("public/demo/workbench/silent.json");
  await expect(main).toContainText("Your file silent.json");
  await expect(verdict).toHaveText("Regressed");
  await expect(main).toContainText("payment");

  await main.getByRole("button", { name: "Health check" }).click();
  await expect(main).toContainText("7 gaps that can hide an incident");
  expect(asked.map((a) => a.path)).toContain("/api/v1/doctor");
  expect(asked.filter((a) => a.status >= 400)).toEqual([]);
});
