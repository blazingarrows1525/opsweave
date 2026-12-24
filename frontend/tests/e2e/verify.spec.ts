import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { marksIn, verifyDraft } from "../../lib/verify";
import type { ClaimFinding, VerifyReport, Workbench } from "../../types/workbench";

/*
 * No browser here: the checker of the public demo against the backend's own checker, on drafts that
 * `scripts/export_workbench_demo.py` put to the real one.
 */
const read = <T,>(path: string) => JSON.parse(readFileSync(path, "utf-8")) as T;
const { examples } = read<Workbench>("public/demo/workbench.json");
const cases = read<Array<{ example: string; draft: string; report: VerifyReport }>>("tests/fixtures/verify_cases.json");

test.beforeEach(({ isMobile }) => test.skip(isMobile, "needs no screen, so once is enough"));

test("the checker in the browser finds what the backend's checker finds", () => {
  expect(cases.length).toBeGreaterThan(100);
  const essence = (r: VerifyReport) => ({
    verdict: r.verdict,
    claims: r.claims_checked,
    services: r.services_checked,
    findings: r.findings.map(({ kind, severity, line, service, excerpt, message, observed_values }) => ({ kind, severity, line, service, excerpt, message, observed_values })),
  });
  for (const { example, draft, report } of cases) {
    const diff = examples.find((e) => e.id === example)!.reports.balanced;
    expect(essence(verifyDraft(draft, diff)), `${example}: ${JSON.stringify(draft)}`).toEqual(essence(report));
  }
});

test("a finding marks the words it is about", () => {
  const finding = (message: string, line: number | null = 1) => ({ kind: "NUMERIC_CONTRADICTION", severity: "HIGH", line, message }) as ClaimFinding;
  const marked = (draft: string, ...findings: ClaimFinding[]) => marksIn(draft, findings).map(({ text, marks }) => marks.map((m) => text.slice(m.start, m.end)));
  expect(marked("85% and 5% of calls", finding("Claimed '5%' does not match"))).toEqual([["5%"]]);
  expect(marked("one\ntwo 4x three 4x", finding("Claimed '4x' does not match", 2))).toEqual([[], ["4x", "4x"]]);
  // the backend saw this line with its secret taken out, so its words are not in the draft
  expect(marked("token=abc 40%", finding("Claimed 'REDACTED' does not match"))).toEqual([["token=abc 40%"]]);
  expect(marked("nothing", finding("about the whole draft", null))).toEqual([[]]);
});
