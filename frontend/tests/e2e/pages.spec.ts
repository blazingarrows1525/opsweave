import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const ROUTES = [
  "/",
  "/command",
  "/workbench",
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

async function seriousAxeIssues(page: Page): Promise<string[]> {
  const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  return axe.violations
    .filter((v) => v.impact === "serious" || v.impact === "critical")
    .map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).slice(0, 5).join(" | ")}`);
}

/**
 * How far something reaches past the right edge. The app's pages cut off what is too wide, which
 * makes it unreachable without making the page scroll, so the elements are measured as well.
 */
const sidewaysOverflow = (page: Page) =>
  page.evaluate(() => {
    const width = document.documentElement.clientWidth;
    let past = document.documentElement.scrollWidth - width;
    for (const el of document.querySelectorAll("#content *:not([aria-hidden=true], [aria-hidden=true] *)")) {
      const box = el.getBoundingClientRect();
      if (box.width === 0 || box.right <= width + past) continue;
      let up = el.parentElement;
      while (up && up.id !== "content" && getComputedStyle(up).overflowX === "visible") up = up.parentElement;
      if (up?.id === "content") past = box.right - width;
    }
    return past;
  });

for (const route of ROUTES) {
  test(`${route} loads cleanly, fits the screen and is accessible`, async ({ page }) => {
    const problems: string[] = [];
    page.on("console", (m) => m.type() === "error" && problems.push(m.text()));
    page.on("pageerror", (e) => problems.push(e.message));

    const res = await page.goto(route, { waitUntil: "networkidle" });
    expect(res?.status()).toBe(200);
    await expect(page.locator("main")).toBeVisible();
    await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
    expect(problems).toEqual([]);
    expect(await sidewaysOverflow(page), "the page is wider than the screen").toBeLessThanOrEqual(1);
    expect(await seriousAxeIssues(page)).toEqual([]);
  });
}

test("the smallest phones do not scroll sideways", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  const tools = ["draft", "compare", "health", "past", "setup"].map((tool) => `/workbench?tool=${tool}`);
  for (const route of [...ROUTES, ...tools]) {
    await page.goto(route, { waitUntil: "networkidle" });
    expect(await sidewaysOverflow(page), `${route} is wider than the screen`).toBeLessThanOrEqual(1);
  }
});

test("the start page opens the app", async ({ page }) => {
  await page.goto("/", { waitUntil: "networkidle" });
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Something in here just broke.");
  await page.locator("main").getByRole("link", { name: "Open the app" }).first().click();
  await expect(page).toHaveURL(/\/command$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Command Centre");
});

test("without 3D the top bar of the start page stays readable on the bright chapter", async ({ page }) => {
  await page.goto("/?3d=off", { waitUntil: "networkidle" });
  const bar = page.getByRole("banner");
  await expect(bar).toHaveAttribute("data-tone", "night");
  await page.evaluate(() => document.getElementById("rooms")?.scrollIntoView());
  await expect(bar).toHaveAttribute("data-tone", "day");
  await page.evaluate(() => window.scrollTo(0, 0));
  await expect(bar).toHaveAttribute("data-tone", "night");
});

test("on the start page OpsWeave names nobody once the evidence is too thin", async ({ page }) => {
  await page.goto("/", { waitUntil: "networkidle" });
  const signals = page.getByRole("group", { name: "Signals given to OpsWeave" });
  const verdict = page.getByText(/^It names /);
  await expect(verdict).toHaveText("It names payment.");
  await signals.getByRole("button", { name: "Metrics" }).click();
  await expect(verdict).toHaveText("It names payment.");
  await signals.getByRole("button", { name: "Traces" }).click();
  await expect(verdict).toHaveText("It names nobody.");
  await signals.getByRole("button", { name: "Before the fault" }).click();
  await expect(page.locator("main")).toContainText("so it blames nobody");
});

test("the menu leads to every page on this screen size", async ({ page, isMobile }) => {
  await page.goto("/command", { waitUntil: "networkidle" });
  if (isMobile) await page.getByRole("button", { name: "Open the menu" }).click();
  const nav = page.getByRole("navigation", { name: "Primary" });
  await expect(nav).toBeVisible();
  await expect(nav.getByRole("link")).toHaveCount(10);
  expect(await seriousAxeIssues(page)).toEqual([]);
  await nav.getByRole("link", { name: "Settings" }).click();
  await expect(page).toHaveURL(/\/settings$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Settings");
});

test("the whole face of every blade in the menu reacts at rest", async ({ page, isMobile }) => {
  await page.goto("/command", { waitUntil: "networkidle" });
  if (isMobile) await page.getByRole("button", { name: "Open the menu" }).click();
  const nav = page.getByRole("navigation", { name: "Primary" });
  await expect(nav).toBeVisible();
  // a tap comes without hovering first, so nothing has moved towards the finger yet
  const deadSpots = () =>
    nav.evaluate((menu) =>
      [...menu.querySelectorAll("a")].flatMap((link) => {
        const box = link.getBoundingClientRect();
        return [10, 20, 30, 40, 50, 60, 70, 80, 90]
          .filter((x) => !link.contains(document.elementFromPoint(box.left + (box.width * x) / 100, box.top + box.height / 2)))
          .map((x) => `${link.textContent} at ${x}%`);
      }),
    );
  await expect.poll(deadSpots).toEqual([]); // on a phone the menu slides in first
});

test("Ctrl+K finds pages and reports", async ({ page }) => {
  await page.goto("/command", { waitUntil: "networkidle" });
  const dialog = page.getByRole("dialog", { name: "Search" });
  await page.keyboard.press("Control+k");
  await expect(dialog).toBeVisible();
  expect(await seriousAxeIssues(page)).toEqual([]);
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();

  // closed and opened again at once
  await page.keyboard.press("Control+k");
  await Promise.all([page.keyboard.press("Escape"), page.keyboard.press("Control+k")]);
  await page.keyboard.type("orders");
  await expect(dialog.getByRole("option")).toHaveCount(1);
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/investigations\/demo-quickstart_otlp$/);
});

test("the machine room explains every step and opens the services", async ({ page }) => {
  await page.goto("/topology", { waitUntil: "networkidle" });
  const main = page.locator("main");
  const steps = page.getByRole("list", { name: "Steps of the analysis" });
  await steps.getByRole("button", { name: /^Logs/ }).click();
  await expect(main).toContainText("Only payment stands out in the logs");
  await steps.getByRole("button", { name: /^Ranking/ }).click();
  await expect(main).toContainText("payment ranks first with a score of 1.00. That is where to look first, not proof of cause.");

  await page.getByRole("button", { name: "payment, ranked 1st" }).click();
  const payment = page.getByRole("region", { name: "Findings for payment" });
  await expect(payment).toContainText("Slow requests take 6.8 times as long as before");
  expect(await seriousAxeIssues(page)).toEqual([]);
  await payment.getByRole("button", { name: "checkout" }).click();
  await expect(page.getByRole("region", { name: "Findings for checkout" })).toBeVisible();
  await page.getByRole("button", { name: "Close the cabinet" }).click();
  await expect(page.getByRole("region", { name: /^Findings for/ })).toHaveCount(0);
});

test("with reduced motion the finished analysis is there at once", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/topology", { waitUntil: "networkidle" });
  await expect(page.locator("main")).toContainText("payment ranks first", { timeout: 2_000 });
  await expect(page.getByRole("button", { name: "Replay the analysis" })).toBeVisible();
});

test("the flat map draws the services inside its panel", async ({ page }) => {
  await page.goto("/topology", { waitUntil: "networkidle" });
  const map = page.getByTestId("call-map");
  await map.scrollIntoViewIfNeeded();
  const panel = await map.boundingBox();
  const nodes = map.locator(".react-flow__node");
  await expect(nodes).toHaveCount(4);
  for (const node of await nodes.all()) {
    const box = await node.boundingBox();
    expect(box!.x).toBeGreaterThan(panel!.x);
    expect(box!.x + box!.width).toBeLessThan(panel!.x + panel!.width);
  }
});

test("an investigation shows its evidence and never claims causation", async ({ page }) => {
  await page.goto("/investigations/demo-quickstart_csv", { waitUntil: "networkidle" });
  await expect(page.locator("main")).toContainText("shop:payment");
  await expect(page.locator("main")).toContainText("Correlation is not causal certainty", { useInnerText: true });
});

test("a report on little data before the alert says so, and the upload page explains why", async ({ page }) => {
  await page.goto("/investigations/demo-quickstart_csv", { waitUntil: "networkidle" });
  const main = page.locator("main");
  await expect(main).toContainText("Only 3 minutes 50 seconds of data before the alert");
  await expect(main).not.toContainText("short_baseline_warning");
  await page.goto("/incidents", { waitUntil: "networkidle" });
  await page.getByRole("button", { name: "Upload your own telemetry" }).click();
  await expect(main).toContainText("Include more than 10 quiet minutes from before the alert.");
});

test("reasons and data warnings are told in plain words", async ({ page }) => {
  await page.route("**/demo/investigations/demo-quickstart_csv.json", async (route) => {
    const bundle = await (await route.fetch()).json();
    Object.assign(bundle.report, {
      status: "LOW_CONFIDENCE",
      abstention_reason: "decoupled_confidence_gate:top_score_below_threshold:0.3912<0.4595",
      warnings: ["high_missing_ratio:0.31", "something_new:0.5"],
      data_quality_warnings: ["high_missing_ratio:0.31", "something_new:0.5"],
    });
    await route.fulfill({ json: bundle });
  });
  await page.goto("/investigations/demo-quickstart_csv", { waitUntil: "networkidle" });
  const main = page.locator("main");
  await expect(main).toContainText("A second model, which only judges how sure the answer is, was not convinced. The first service scores 0.39 and needs 0.46.");
  await expect(main).toContainText("31% of the metric readings are missing.");
  await expect(main).toContainText("Something new:0.5"); // a code this version does not know still shows
  await expect(main).not.toContainText("decoupled_confidence_gate");
  expect(await seriousAxeIssues(page)).toEqual([]);
});

test("a report leads to its own records, and the address keeps the choice", async ({ page }) => {
  await page.goto("/investigations/demo-quickstart_otlp", { waitUntil: "networkidle" });
  await page.getByRole("link", { name: "Open the records" }).click();
  await expect(page).toHaveURL(/\/evidence\?investigation=demo-quickstart_otlp$/);
  const incident = page.getByRole("combobox", { name: "Incident" });
  await expect(incident).toHaveValue("demo-quickstart_otlp");
  await expect(page.locator("main")).toContainText("otel:orders");
  await incident.selectOption("demo-quickstart_csv");
  await expect(page).toHaveURL(/\/evidence\?investigation=demo-quickstart_csv$/);
  await expect(page.locator("main")).toContainText("shop:payment");
  await page.getByRole("button", { name: "Show its 3 records" }).click();
  await expect(page.locator("main li[data-lit]")).toHaveCount(3);
});

test("the library can be narrowed to postmortems", async ({ page }) => {
  await page.goto("/knowledge", { waitUntil: "networkidle" });
  await page.getByRole("group", { name: "Source" }).getByRole("button", { name: "Postmortems" }).click();
  await expect(page.locator("main")).toContainText(/PM-/);
});

test("every experiment in the Evaluation Studio opens to its numbers", async ({ page }) => {
  await page.goto("/evaluation", { waitUntil: "networkidle" });
  const drawers = page.locator("main details");
  await expect(drawers).toHaveCount(36);
  await drawers.evaluateAll((all) => all.forEach((d) => d.setAttribute("open", "")));
  for (const drawer of await drawers.all()) {
    await expect(drawer.locator("table, svg, ul").last()).toBeVisible();
    await expect(drawer).not.toContainText(/undefined|NaN|Infinity|could not be loaded/);
  }
  expect(await sidewaysOverflow(page), "an open table makes the page scroll sideways").toBeLessThanOrEqual(1);
  expect(await seriousAxeIssues(page)).toEqual([]);
});

test("a draft is checked while it is written", async ({ page }) => {
  await page.goto("/workbench", { waitUntil: "networkidle" });
  const main = page.locator("main");
  const verdict = main.getByRole("status").filter({ hasText: /^(Blocked|Needs revision|Pass)$/ });
  await expect(verdict).toHaveText("Blocked");
  await expect(main.locator("mark")).toHaveText(["caused by", "12x", "900 ms", "85%"]);
  await expect(main).toContainText("The closest value measured for payment is 3.3x.");

  await main.getByRole("button", { name: "Numbers corrected" }).click();
  await expect(verdict).toHaveText("Needs revision");
  await expect(main.locator("mark")).toHaveText(["caused by"]);
  await main.getByRole("button", { name: "Worded with care" }).click();
  await expect(verdict).toHaveText("Pass");

  const draft = main.getByLabel("Draft", { exact: true });
  await draft.fill("All good.\npayment got 20x slower.");
  await expect(verdict).toHaveText("Blocked");
  await main.getByRole("button", { name: "Line 2" }).click();
  await expect(draft).toBeFocused();
  expect(await draft.evaluate((el: HTMLTextAreaElement) => el.value.slice(el.selectionStart, el.selectionEnd))).toBe("20x");
  // the marks lie behind the text, so both layers have to break their lines at the same places
  const [paper, field] = await main.locator("textarea").evaluate((el) => [el.previousElementSibling!.clientHeight, el.scrollHeight]);
  expect(field).toBeLessThanOrEqual(paper);
  await draft.fill("");
  await expect(main).toContainText("Write or paste a draft");

  await main.getByRole("button", { name: "Silent crash" }).click();
  await expect(main).toContainText("payment sent 72 calls before and 0 after");
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(1);
  expect(await seriousAxeIssues(page)).toEqual([]);
});

test("a release is compared, strictly or not, and the table can be worked with", async ({ page, isMobile }) => {
  await page.goto("/workbench?tool=compare", { waitUntil: "networkidle" });
  const main = page.locator("main");
  const verdict = main.getByRole("status").filter({ hasText: /^(Regressed|Wait|Pass)$/ });
  const table = main.getByRole("table");
  const names = table.getByRole("button", { name: /^(storefront|checkout|payment|inventory)$/ });
  await expect(verdict).toHaveText("Regressed");
  await expect(names).toHaveText(["payment", "checkout", "storefront", "inventory"]);
  await expect(main).toContainText("12 minutes before the release against 6 minutes after it.");

  if (isMobile) await main.getByLabel("Sort by").selectOption({ label: "Service, from the bottom" });
  else await table.getByRole("button", { name: "Service" }).click();
  await expect(names).toHaveText(["checkout", "inventory", "payment", "storefront"]);
  await main.getByRole("button", { name: "Only regressed" }).click();
  await expect(names).toHaveText(["payment"]);
  await expect(main).toContainText("1 of 4 services");

  await names.click();
  await expect(table).toContainText("Its slowest calls take 3.31x as long.");
  await table.getByText("3 records with fingerprints").click();
  await expect(table.getByText(/^SHA-256 [0-9A-F]{64}$/i)).toHaveCount(3);
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(1);
  expect(await seriousAxeIssues(page)).toEqual([]);

  // one sign alone is enough for the balanced setting only
  await main.getByRole("button", { name: "One odd signal" }).click();
  await expect(verdict).toHaveText("Regressed");
  await expect(main).toContainText("3.0% (8 of 270)");
  await main.getByRole("button", { name: "Strict", exact: true }).click();
  await expect(verdict).toHaveText("Pass");
  await expect(main).toContainText("0.4% (1 of 270)");
  await expect(main).toContainText("--mode strict");
  await main.getByRole("button", { name: "Too little data" }).click();
  await expect(verdict).toHaveText("Wait");

  await main.getByRole("button", { name: "Slow release" }).click();
  await main.getByRole("button", { name: "Metrics" }).click();
  await main.getByLabel("Filter by service and metric").fill("latency");
  await expect(main).toContainText("4 of 16 metrics");
});

test("the other tools of the Evidence Gate say what they found and what they are worth", async ({ page }) => {
  await page.goto("/workbench?tool=health", { waitUntil: "networkidle" });
  const main = page.locator("main");
  await expect(main).toContainText("7 gaps that can hide an incident");
  await expect(main).toContainText("The clocks do not agree");
  expect(await seriousAxeIssues(page)).toEqual([]);
  await main.getByRole("button", { name: "Well covered" }).click();
  await expect(main).toContainText("100 of 100");

  await main.getByRole("button", { name: "Past incidents" }).click();
  await expect(page).toHaveURL(/tool=past$/);
  await expect(main.getByRole("listitem").filter({ hasText: "Database connections ran out in checkout" })).toBeVisible();
  await expect(main).toContainText("So far this is no better than chance.");
  expect(await seriousAxeIssues(page)).toEqual([]);
  await main.getByRole("button", { name: "adverts has gone quiet" }).click();
  await expect(main.locator("ol h3").first()).toContainText("Killed for using too much memory in search");

  await main.getByRole("button", { name: "Use it yourself" }).click();
  await expect(main).toContainText("opsweave_verify_report");
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(1);
  expect(await seriousAxeIssues(page)).toEqual([]);
});

test("a command is copied with one press", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/workbench?tool=setup", { waitUntil: "networkidle" });
  await page.getByRole("button", { name: "Copy the settings for an MCP client" }).click();
  await expect(page.getByRole("button", { name: "Copied the settings for an MCP client" })).toBeVisible();
  const copied = JSON.parse(await page.evaluate(() => navigator.clipboard.readText()));
  expect(copied.mcpServers.opsweave).toEqual({ command: "opsweave", args: ["mcp"] });
});
