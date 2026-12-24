import { expect, test, type Page } from "@playwright/test";

/*
 * CI has no graphics card, so everywhere else the pages show their stills. Here the browser draws
 * the 3D scenes on the processor instead: slowly, but with every shader and texture.
 */
test.use({
  viewport: { width: 480, height: 360 },
  deviceScaleFactor: 1,
  launchOptions: { args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] },
});

test.beforeEach(({ isMobile }) => {
  test.skip(isMobile, "the same scenes, so once is enough");
  test.setTimeout(120_000);
});

/**
 * Errors and shader warnings, but not the browser's remarks about how slow all this is. About one
 * run in ten also reports a "blit feedback loop". The scenes never copy between framebuffers (counted:
 * 0 calls in a run with the error), the browser does when it smooths the edges of the canvas.
 */
const NOT_OURS = /GPU stall|swiftshader|was preloaded|glBlitFramebuffer: Blit feedback loop/i;
function collectProblems(page: Page): string[] {
  const problems: string[] = [];
  page.on("console", (m) => ["error", "warning"].includes(m.type()) && !NOT_OURS.test(m.text()) && problems.push(m.text()));
  page.on("pageerror", (e) => problems.push(e.message));
  return problems;
}

test("the hall is drawn in 3D and follows the scrollbar", async ({ page }) => {
  const problems = collectProblems(page);
  await page.goto("/?3d=on");
  const hall = page.locator('[data-hall="live"]');
  await expect(hall).toBeVisible({ timeout: 60_000 });
  const start = await page.screenshot();
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight * 0.4));
  await page.waitForTimeout(6_000);
  expect((await page.screenshot()).equals(start), "the picture stays the same after scrolling").toBe(false);
  await expect(hall).toBeVisible();
  expect(problems).toEqual([]);
});

test("a chapter keeps its buttons while the next one scrolls in", async ({ page }) => {
  await page.goto("/?3d=on");
  await expect(page.locator('[data-hall="live"]')).toBeVisible({ timeout: 60_000 });
  // the next chapter is an empty box that by now reaches over the lower part of the window
  await page.evaluate(() => {
    const next = document.getElementById("rooms")!.getBoundingClientRect().top + window.scrollY;
    window.scrollTo(0, next - window.innerHeight * 0.65);
  });
  // a trial click only succeeds where a real one would reach the link
  await page.getByRole("link", { name: "See every score" }).click({ trial: true, timeout: 20_000 });
});

test("the machine room and the photo wall are drawn in 3D", async ({ page }) => {
  const problems = collectProblems(page);
  await page.goto("/topology?3d=on");
  await expect(page.locator("main canvas")).toHaveCount(2);
  await expect(page.locator("main [data-live] canvas")).toHaveCount(2, { timeout: 60_000 });
  await page.getByRole("button", { name: "payment, ranked 1st" }).click({ timeout: 60_000 });
  await expect(page.getByRole("region", { name: "Findings for payment" })).toBeVisible();
  expect(problems).toEqual([]);
});
