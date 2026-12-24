import type { ClaimFinding, DiffReport, ServiceFacts, VerifyReport } from "@/types/workbench";

/*
 * The draft checker of the backend (`src/opsweave/verify/checker.py`) for the public demo, where a
 * draft has to be checked while it is typed and no backend is there to ask. With a connected
 * backend this file is not used. `tests/e2e/verify.spec.ts` compares it with what the backend's own
 * checker said about the same drafts, so change both together.
 */

const CAUSAL = /\b(caused by|directly caused|root cause (?:is|was)|definitively proves?|proves? that|proved that|was the culprit|definitely broke)\b/i;
const HEDGE = /\b(hypothesis|consistent with|correlat(?:ed|ion)|suspect(?:ed)?|may have|might have|appears? to|possible|not causal certainty)\b/i;
const HEALTHY = /\b(no errors?|healthy|unaffected|normal|fine|no issues?|quiet)\b/i;

type Unit = "mult" | "pct" | "ms";
const NUMBERS: ReadonlyArray<[Unit, RegExp]> = [
  ["mult", /(?<![\w.])(\d+(?:\.\d+)?)\s*(?:x|times)\b/gi],
  ["pct", /(?<![\w.])(\d+(?:\.\d+)?)\s*%/g],
  ["ms", /(?<![\w.])(\d+(?:\.\d+)?)\s*(ms|milliseconds?|s|sec|seconds?)\b/gi],
];

const LATENCY_WORDS = ["latency", "slow", "p95", "p50", "duration", "response time", "timeout"];
const ERROR_WORDS = ["error", "fail", "5xx", "exception", "fault"];

/** In this order, as in `common/redaction.py`: what a pattern leaves behind, the next one sees. */
const SECRETS: ReadonlyArray<[RegExp, string]> = [
  [/\bAKIA[0-9A-Z]{16}\b/g, "[REDACTED_AWS_KEY]"],
  [/bearer\s+[a-z0-9\-._~+/]+=*/gi, "[REDACTED_BEARER_TOKEN]"],
  [/(api[_-]?key|token|secret|password|passwd)\s*[:=]\s*\S+/gi, "$1=[REDACTED_API_KEY_KV]"],
  [/\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g, "[REDACTED_EMAIL]"],
  [/\b(?:\d{1,3}\.){3}\d{1,3}\b/g, "[REDACTED_IPV4]"],
  [/\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b/gi, "[REDACTED_UUID]"],
];

/** The line ends that Python's `splitlines` knows. */
const LINE_END = /\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/;

const round4 = (v: number) => Number(v.toFixed(4));
/** Six digits at most, like `:g` in Python. */
const short = (v: number) => String(Number(v.toPrecision(6)));
const escaped = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

function mentionedIn(line: string, services: ServiceFacts[]): ServiceFacts[] {
  const low = line.toLowerCase();
  return services.filter(({ service }) => {
    const name = service.toLowerCase();
    return [name, name.slice(name.indexOf(":") + 1)].some((alias) => new RegExp(`(?<![\\w-])${escaped(alias)}(?![\\w-])`).test(low));
  });
}

/** Every measured value that a number of this unit could be about. */
function observedFor(scope: ServiceFacts[], unit: Unit, line: string): number[] {
  const low = line.toLowerCase();
  const aboutLatency = LATENCY_WORDS.some((w) => low.includes(w));
  const aboutErrors = ERROR_WORDS.some((w) => low.includes(w));
  const values: Array<number | null> = [];
  for (const f of scope) {
    const ratios = f.metrics.map((m) => m.ratio).filter((r) => r !== null);
    if (unit === "mult") values.push(f.trace_p95_ratio, ...ratios);
    else if (unit === "pct") {
      if (aboutErrors || !aboutLatency) {
        for (const share of [f.log_err_after, f.log_err_before, Math.abs(f.log_err_delta), f.trace_err_after, f.trace_err_before, Math.abs(f.trace_err_delta)]) values.push(share * 100);
      }
      for (const share of [f.metric_exceedance_rate, f.log_peer_drop_frac, f.trace_peer_drop_frac]) values.push(share * 100);
      for (const r of ratios) values.push(Math.abs(r - 1) * 100);
    } else {
      values.push(f.trace_p50_before_ms, f.trace_p50_after_ms, f.trace_p95_before_ms, f.trace_p95_after_ms);
      for (const m of f.metrics) values.push(m.before_median, m.after_median);
    }
  }
  return [...new Set(values.filter((v) => v !== null).map(round4))].sort((a, b) => a - b);
}

function matches(claimed: number, observed: number[], unit: Unit): boolean {
  return observed.some((v) => Math.abs(claimed - v) <= (unit === "pct" ? 5 : Math.max(0.15 * Math.max(Math.abs(v), 1e-6), unit === "mult" ? 0.25 : 2)));
}

export function verifyDraft(draft: string, diff: DiffReport): VerifyReport {
  const clean = SECRETS.reduce((text, [pattern, mask]) => text.replace(pattern, mask), draft);
  const findings: ClaimFinding[] = [];
  const mentioned = new Set<ServiceFacts>();
  let claims = 0;
  const add = (kind: ClaimFinding["kind"], severity: ClaimFinding["severity"], at: Partial<ClaimFinding>, message: string) =>
    findings.push({ line: null, service: null, observed_values: [], excerpt: "", ...at, kind, severity, message });

  clean.split(LINE_END).forEach((raw, i) => {
    const line = raw.trim();
    if (!line || line.startsWith("```")) return;
    const here = mentionedIn(line, diff.services);
    here.forEach((s) => mentioned.add(s));
    const scope = here.length > 0 ? here : diff.services;
    const at = { line: i + 1, service: here[0]?.service ?? null, excerpt: line.slice(0, 180) };

    const cause = CAUSAL.exec(line);
    if (cause && !HEDGE.test(line)) {
      claims += 1;
      add("CAUSAL_OVERCLAIM", "MEDIUM", at, `Unhedged causal wording ('${cause[0]}'). Correlation is not causal certainty — frame as a hypothesis.`);
    }

    if (scope.length > 0) {
      for (const [unit, pattern] of NUMBERS) {
        for (const m of line.matchAll(pattern)) {
          const inSeconds = unit === "ms" && /^s/i.test(m[2]);
          const claimed = Number(m[1]) * (inSeconds ? 1000 : 1);
          claims += 1;
          const observed = observedFor(scope, unit, line);
          if (observed.length === 0) {
            add("UNSUPPORTED_NUMBER", "HIGH", at, `Claimed '${m[0]}' has no matching telemetry signal in the provided window.`);
          } else if (!matches(claimed, observed, unit)) {
            const some = observed.slice(0, 6).map(short).join(", ");
            add("NUMERIC_CONTRADICTION", "HIGH", { ...at, observed_values: observed.slice(0, 8) }, `Claimed '${m[0]}' does not match observed ${unit} values (${some}).`);
          }
        }
      }
    }

    if (HEALTHY.test(line)) {
      for (const s of here) {
        if (!s.hard_silent && s.trace_peer_drop_frac < 0.8 && s.log_peer_drop_frac < 0.8) continue;
        claims += 1;
        const lost = `spans ${s.trace_before_count}->${s.trace_after_count}, peer_drop=${(s.trace_peer_drop_frac * 100).toFixed(0)}%; logs ${s.log_before_count}->${s.log_after_count}`;
        add("SILENT_SERVICE_BLIND_SPOT", "HIGH", { ...at, service: s.service }, `Draft marks '${s.service}' healthy/quiet, but its telemetry dropped (${lost}).`);
      }
    }
  });

  const silent = diff.services.find((s) => s.service === diff.hard_silent_service);
  if (silent && !mentioned.has(silent)) {
    add(
      "SILENT_SERVICE_BLIND_SPOT",
      "HIGH",
      { service: silent.service, excerpt: "(omitted from draft)" },
      `Hard-silent service '${silent.service}' lost spans (${silent.trace_before_count}->${silent.trace_after_count}) while peers stayed alive, yet the draft never mentions it.`,
    );
  }
  if (diff.disagreements.length > 0 && !/disagree|conflict/i.test(clean)) {
    add("SIGNAL_DISAGREEMENT", "MEDIUM", { excerpt: diff.disagreements.join("; ") }, "Telemetry modalities disagree on the top service, but the draft does not mention conflicting signals.");
  }
  const baseline = diff.baseline_duration_s;
  if (baseline !== null && baseline < 600) {
    add(
      "SHORT_BASELINE_CONTEXT",
      "INFO",
      { excerpt: `baseline_duration_s=${baseline.toFixed(1)}` },
      `Pre-alert baseline is only ${baseline.toFixed(0)}s (<600s); elevated false-alarm risk applies to conclusions.`,
    );
  }

  const has = (severity: ClaimFinding["severity"]) => findings.some((f) => f.severity === severity);
  return {
    verdict: has("HIGH") ? "BLOCKED" : has("MEDIUM") ? "NEEDS_REVISION" : "PASS",
    services_checked: mentioned.size > 0 ? [...mentioned].map((s) => s.service).sort() : diff.services.map((s) => s.service),
    claims_checked: claims,
    findings,
    diff_verdict: diff.verdict,
    hard_silent_service: diff.hard_silent_service,
    is_causal: false,
  };
}

// ---------------------------------------------------------------- where a finding is in the draft

export interface DraftMark {
  start: number;
  end: number;
  severity: ClaimFinding["severity"];
  /** Position of the finding in the report. */
  finding: number;
}

/** The words a finding is about: the backend quotes them in its message. */
export const claimOf = (f: ClaimFinding): string | null => /'([^']+)'/.exec(f.message)?.[1] ?? null;

/** The measured value that comes closest to the number a finding is about, and the service it was measured in. */
export function nearest(f: ClaimFinding, diff: DiffReport): { claimed: string; value: number; unit: Unit; service: string | null } | null {
  const claimed = claimOf(f);
  const [, digits, name] = /^([\d.]+)\s*(.+)$/.exec(claimed ?? "") ?? [];
  if (!claimed || !name) return null;
  const unit = name === "%" ? "pct" : /^(x|times)$/i.test(name) ? "mult" : "ms";
  const number = Number(digits) * (unit === "ms" && /^s/i.test(name) ? 1000 : 1);
  const here = mentionedIn(f.excerpt, diff.services);
  const values = observedFor(here.length > 0 ? here : diff.services, unit, f.excerpt);
  if (values.length === 0) return null;
  const value = values.reduce((best, v) => (Math.abs(v - number) < Math.abs(best - number) ? v : best));
  return { claimed, value, unit, service: here.length === 1 ? here[0].service : null };
}

/** What to mark in each line of the draft. A line whose words cannot be found again is marked as a whole. */
export function marksIn(draft: string, findings: ClaimFinding[]): Array<{ text: string; marks: DraftMark[] }> {
  const lines = draft.split(LINE_END).map((text) => ({ text, marks: [] as DraftMark[] }));
  findings.forEach((f, finding) => {
    const target = f.line === null ? undefined : lines[f.line - 1];
    if (!target) return;
    const claim = claimOf(f);
    const found = claim ? [...target.text.matchAll(new RegExp(`(?<![\\w.])${escaped(claim)}`, "gi"))] : [];
    const places = found.length > 0 ? found.map((m) => [m.index, m.index + m[0].length]) : [[0, target.text.length]];
    for (const [start, end] of places) {
      if (!target.marks.some((m) => m.start < end && start < m.end)) target.marks.push({ start, end, severity: f.severity, finding });
    }
  });
  for (const line of lines) line.marks.sort((a, b) => a.start - b.start);
  return lines;
}
