import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const ROUTES = [
  "/",
  "/incidents",
  "/investigations/demo-quickstart_csv",
  "/topology",
  "/telemetry",
  "/evidence",
  "/knowledge",
  "/models",
  "/evaluation",
  "/settings",
];

for (const route of ROUTES) {
  test(`${route} loads cleanly, fits the screen and is accessible`, async ({ page }) => {
    const problems: string[] = [];
    page.on("console", (m) => m.type() === "error" && problems.push(m.text()));
    page.on("pageerror", (e) => problems.push(e.message));

    const res = await page.goto(route, { waitUntil: "networkidle" });
    expect(res?.status()).toBe(200);
    await expect(page.locator("main")).toBeVisible();
    expect(problems).toEqual([]);

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth
    );
    expect(overflow, "page scrolls sideways").toBeLessThanOrEqual(1);

    const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    const serious = axe.violations
      .filter((v) => v.impact === "serious" || v.impact === "critical")
      .map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).slice(0, 5).join(" | ")}`);
    expect(serious).toEqual([]);
  });
}

test("topology draws the service graph inside its panel", async ({ page }) => {
  await page.goto("/topology", { waitUntil: "networkidle" });
  const panel = await page.locator(".react-flow").boundingBox();
  const nodes = page.locator(".react-flow__node");
  expect(await nodes.count()).toBeGreaterThan(0);
  for (const node of await nodes.all()) {
    const box = await node.boundingBox();
    expect(box!.x).toBeGreaterThan(panel!.x);
    expect(box!.x + box!.width).toBeLessThan(panel!.x + panel!.width);
  }
});

test("an investigation shows its evidence and never claims causation", async ({ page }) => {
  await page.goto("/investigations/demo-quickstart_csv", { waitUntil: "networkidle" });
  await expect(page.locator("main")).toContainText("shop:payment");
  await expect(page.locator("body")).toContainText(/not causal|causal certainty/i, { useInnerText: true });
});

test("the primary navigation is reachable on this screen size", async ({ page }) => {
  await page.goto("/", { waitUntil: "networkidle" });
  const nav = page.getByRole("navigation", { name: "Primary" });
  await expect(nav).toBeVisible();
  await nav.getByRole("link", { name: "Settings / Admin" }).click();
  await expect(page).toHaveURL(/\/settings$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Settings / Admin");
});

test("3D topology mode toggle and Knowledge postmortem filter work cleanly", async ({ page }) => {
  await page.goto("/topology", { waitUntil: "networkidle" });
  await page.getByRole("button", { name: "3D Observatory" }).click();
  await expect(page.getByRole("img", { name: /3D microservice/i })).toBeVisible();

  await page.goto("/knowledge", { waitUntil: "networkidle" });
  await page.getByRole("button", { name: "Postmortems" }).click();
  await expect(page.locator("main")).toContainText(/PM-/);
});

test("Optical Loom tier switcher, Ctrl+K palette, and topology replay scrubber work", async ({ page }) => {
  await page.goto("/", { waitUntil: "networkidle" });
  const tierGroup = page.getByRole("group", { name: "Optical tier focus" });
  await expect(tierGroup).toBeVisible();
  await tierGroup.getByRole("button", { name: "Callers" }).click();
  await tierGroup.getByRole("button", { name: "All Tiers" }).click();

  await page.keyboard.press("Control+k");
  const dialog = page.getByRole("dialog", { name: "Quick navigation command palette" });
  await expect(dialog).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();

  await page.goto("/topology", { waitUntil: "networkidle" });
  const scrubber = page.getByRole("slider", { name: "Incident replay progress" });
  await expect(scrubber).toBeVisible();
  await scrubber.fill("35");
  await expect(page.locator("main")).toContainText("35%");
});

test("mobile 390px viewport fits without horizontal overflow on / and /topology", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  for (const route of ["/", "/topology"]) {
    await page.goto(route, { waitUntil: "networkidle" });
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth
    );
    expect(overflow, `${route} overflows at 390px`).toBeLessThanOrEqual(1);
  }
});
