"use client";

import { useMemo, useState } from "react";
import { Choice, PageHead, Plate } from "@/components/ui";

type Mode = "verify" | "diff" | "cli";
type Preset = "silent" | "regression" | "healthy";

interface Finding {
  severity: "HIGH" | "MEDIUM" | "INFO";
  kind: string;
  detail: string;
}

const PRESETS: Record<
  Preset,
  {
    label: string;
    verdict: "PASS" | "REGRESS" | "WAIT";
    summary: string;
    silent?: string;
    ratio?: number;
    errPct?: number;
    rows: Array<{ service: string; status: string; exc: string; errDelta: string; p95: string; drop: string }>;
  }
> = {
  silent: {
    label: "Silent crash",
    verdict: "REGRESS",
    summary: "payment lost all trace spans (60 to 0) while checkout and cart stayed active. Error logs stayed quiet.",
    silent: "payment",
    ratio: 1.6,
    errPct: 4,
    rows: [
      { service: "payment", status: "REGRESS", exc: "0.08", errDelta: "+0.00", p95: "n/a", drop: "100%" },
      { service: "checkout", status: "ok", exc: "0.04", errDelta: "+0.00", p95: "1.02x", drop: "0%" },
      { service: "cart", status: "ok", exc: "0.03", errDelta: "+0.00", p95: "1.00x", drop: "0%" },
    ],
  },
  regression: {
    label: "Latency regression",
    verdict: "REGRESS",
    summary: "payment p95 rose 1.60x (50 ms to 80 ms) and error logs rose from 0% to 50%.",
    ratio: 1.6,
    errPct: 50,
    rows: [
      { service: "payment", status: "REGRESS", exc: "0.92", errDelta: "+0.50", p95: "1.60x", drop: "0%" },
      { service: "checkout", status: "ok", exc: "0.03", errDelta: "+0.00", p95: "1.01x", drop: "0%" },
    ],
  },
  healthy: {
    label: "Healthy rollout",
    verdict: "PASS",
    summary: "No service crossed metric, log, trace, or silence thresholds.",
    ratio: 1.0,
    errPct: 0,
    rows: [
      { service: "payment", status: "ok", exc: "0.02", errDelta: "+0.00", p95: "1.00x", drop: "0%" },
      { service: "checkout", status: "ok", exc: "0.01", errDelta: "+0.00", p95: "1.01x", drop: "0%" },
    ],
  },
};

const SAMPLE_DRAFT = `The outage was caused by payment after latency jumped 4x and p95 hit 450ms.
Error rate was 50% on payment.`;

const CAUSAL_RE = /\b(caused by|directly caused|root cause (?:is|was)|definitively proves?|proves? that)\b/i;
const HEDGE_RE = /\b(hypothesis|consistent with|correlat(?:ed|ion)|suspect(?:ed)?|may have|might have|not causal certainty)\b/i;
const HEALTHY_RE = /\b(no errors?|healthy|unaffected|normal|fine|no issues?|quiet)\b/i;
const MULT_RE = /(?<![\w.])(\d+(?:\.\d+)?)\s*(?:x|times)\b/gi;
const PCT_RE = /(?<![\w.])(\d+(?:\.\d+)?)\s*%/g;

function checkDraft(draft: string, preset: Preset): { verdict: "PASS" | "NEEDS_REVISION" | "BLOCKED"; findings: Finding[] } {
  const data = PRESETS[preset];
  const findings: Finding[] = [];
  const low = draft.toLowerCase();

  for (const raw of draft.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    const cm = CAUSAL_RE.exec(line);
    if (cm && !HEDGE_RE.test(line)) {
      findings.push({
        severity: "MEDIUM",
        kind: "CAUSAL_OVERCLAIM",
        detail: `Unhedged causal wording ("${cm[0]}"). Correlation is not causal certainty — frame as a hypothesis.`,
      });
    }
    for (const m of line.matchAll(MULT_RE)) {
      const claimed = Number(m[1]);
      const obs = data.ratio ?? 1;
      if (Math.abs(claimed - obs) > Math.max(0.15 * obs, 0.25)) {
        findings.push({
          severity: "HIGH",
          kind: "NUMERIC_CONTRADICTION",
          detail: `Claimed "${m[0]}" does not match observed ${obs.toFixed(2)}x.`,
        });
      }
    }
    for (const m of line.matchAll(PCT_RE)) {
      const claimed = Number(m[1]);
      const obs = data.errPct ?? 0;
      if (Math.abs(claimed - obs) > 5) {
        findings.push({
          severity: "HIGH",
          kind: "NUMERIC_CONTRADICTION",
          detail: `Claimed "${m[0]}" does not match observed ${obs}% error rate.`,
        });
      }
    }
    if (data.silent && line.toLowerCase().includes(data.silent) && HEALTHY_RE.test(line)) {
      findings.push({
        severity: "HIGH",
        kind: "SILENT_SERVICE_BLIND_SPOT",
        detail: `${data.silent} lost 100% of trace spans while peers stayed alive, yet this line marks it healthy.`,
      });
    }
  }
  if (data.silent && !low.includes(data.silent)) {
    findings.push({
      severity: "HIGH",
      kind: "SILENT_SERVICE_BLIND_SPOT",
      detail: `Hard-silent service "${data.silent}" lost all spans (60 to 0) and is omitted from the draft.`,
    });
  }
  const verdict = findings.some((f) => f.severity === "HIGH")
    ? "BLOCKED"
    : findings.some((f) => f.severity === "MEDIUM")
      ? "NEEDS_REVISION"
      : "PASS";
  return { verdict, findings };
}

const CHIP = {
  PASS: "chip chip-ok",
  REGRESS: "chip chip-bad",
  WAIT: "chip chip-warn",
  BLOCKED: "chip chip-bad",
  NEEDS_REVISION: "chip chip-warn",
} as const;

export function View() {
  const [mode, setMode] = useState<Mode>("verify");
  const [preset, setPreset] = useState<Preset>("regression");
  const [draft, setDraft] = useState(SAMPLE_DRAFT);
  const checked = useMemo(() => checkDraft(draft, preset), [draft, preset]);
  const diff = PRESETS[preset];

  return (
    <>
      <PageHead title="Evidence Gate">
        Check a postmortem draft or AI answer against telemetry, compare a rollout before and after, or copy the CLI and MCP setup. Correlation is not causal certainty.
      </PageHead>

      <div className="space-y-8">
        <div className="flex flex-wrap items-center gap-4">
          <Choice<Mode>
            label="Mode"
            value={mode}
            onChange={setMode}
            options={[
              { id: "verify", name: "Verify a draft" },
              { id: "diff", name: "Diff a rollout" },
              { id: "cli", name: "CLI and MCP" },
            ]}
          />
          {mode !== "cli" && (
            <Choice<Preset>
              label="Scenario"
              value={preset}
              onChange={setPreset}
              options={[
                { id: "regression", name: "Latency regression" },
                { id: "silent", name: "Silent crash" },
                { id: "healthy", name: "Healthy rollout" },
              ]}
            />
          )}
        </div>

        {mode === "verify" && (
          <div className="grid gap-8 xl:grid-cols-2">
            <Plate title="Draft incident report or AI answer" note="Interactive preview using the exact same rules as `opsweave verify` and `POST /api/v1/verify`.">
              <label className="block space-y-2">
                <span className="text-ops-muted">Edit the text below to see how the gate responds</span>
                <textarea
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  rows={8}
                  className="field w-full font-mono text-[0.9rem] leading-relaxed"
                />
              </label>
              <p className="mt-3 text-[0.9rem] text-ops-muted">Observed snapshot: {diff.summary}</p>
            </Plate>

            <Plate title="Verification verdict" action={<span className={CHIP[checked.verdict]}>{checked.verdict}</span>}>
              {checked.findings.length === 0 ? (
                <p className="text-ops-ok">All checked numbers, causal hedges, and silence checks passed.</p>
              ) : (
                <ul className="space-y-3">
                  {checked.findings.map((f, i) => (
                    <li key={`${f.kind}-${i}`} className="well px-4 py-3">
                      <p className="flex flex-wrap items-center gap-2 font-medium">
                        <span className={f.severity === "HIGH" ? "chip chip-bad" : "chip chip-warn"}>{f.severity}</span>
                        <span>{f.kind}</span>
                      </p>
                      <p className="mt-1.5 text-[0.95rem] text-ops-text">{f.detail}</p>
                    </li>
                  ))}
                </ul>
              )}
            </Plate>
          </div>
        )}

        {mode === "diff" && (
          <Plate title={`Before vs after: ${diff.label}`} note="Runs read-only via `opsweave diff`, GitHub Action `.github/actions/opsweave-diff`, or `POST /api/v1/diff`." action={<span className={CHIP[diff.verdict]}>{diff.verdict}</span>}>
            <p className="mb-4 max-w-[78ch] text-ops-muted">{diff.summary}</p>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[540px] border-collapse text-left text-[0.95rem]">
                <thead>
                  <tr className="border-b border-white/10 text-ops-muted">
                    <th className="py-2 pr-4">Service</th>
                    <th className="py-2 pr-4">Status</th>
                    <th className="py-2 pr-4 text-right">Metric exc.</th>
                    <th className="py-2 pr-4 text-right">Log err delta</th>
                    <th className="py-2 pr-4 text-right">Trace p95 ratio</th>
                    <th className="py-2 text-right">Span drop</th>
                  </tr>
                </thead>
                <tbody>
                  {diff.rows.map((r) => (
                    <tr key={r.service} className="border-b border-white/5">
                      <td className="py-2.5 pr-4 font-mono">{r.service}</td>
                      <td className="py-2.5 pr-4">
                        <span className={r.status === "REGRESS" ? "chip chip-bad" : "chip chip-ok"}>{r.status}</span>
                      </td>
                      <td className="py-2.5 pr-4 text-right font-mono">{r.exc}</td>
                      <td className="py-2.5 pr-4 text-right font-mono">{r.errDelta}</td>
                      <td className="py-2.5 pr-4 text-right font-mono">{r.p95}</td>
                      <td className="py-2.5 text-right font-mono">{r.drop}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Plate>
        )}

        {mode === "cli" && (
          <div className="grid gap-8 xl:grid-cols-2">
            <Plate title="Daily CLI commands (zero torch, read-only)" note="Works with local files or live Prometheus, Loki, Tempo, and Jaeger URLs.">
              <pre tabIndex={0} className="well overflow-x-auto px-4 py-3 font-mono text-[0.85rem] leading-relaxed">{`# 1. Canary / deploy / load-test gate (PASS=0, REGRESS=1, WAIT=2)
opsweave diff --prom-url https://prom.internal --before-start 1730000000 --before-end 1730000600 --after-end 1730001200

# 2. Verify a postmortem or AI summary against telemetry
opsweave verify --draft postmortem.md --metrics m.csv --logs l.jsonl --traces t.csv --split-time 1730000240

# 3. Audit observability blind spots (skew, silence, short baselines)
opsweave doctor --prom-url https://prom.internal --loki-url https://loki.internal --start 1730000000 --end 1730001200

# 4. Git-native symptom memory (no vector DB)
opsweave remember --incident-id INC-412 --summary "Pool exhausted" --fix-ref "PR #412" --metrics m.csv
opsweave similar --metrics new_incident.csv

# 5. Calibrate false-alarm thresholds on your own healthy windows
opsweave calibrate --healthy-metrics day1.csv day2.csv --out .opsweave/calibration.json`}</pre>
            </Plate>

            <Plate title="Read-only MCP server config" note="Pure-stdlib JSON-RPC 2.0 over stdio. Add to Claude Code, Cursor, or any MCP client.">
              <pre tabIndex={0} className="well overflow-x-auto px-4 py-3 font-mono text-[0.85rem] leading-relaxed">{`{
  "mcpServers": {
    "opsweave": {
      "command": "opsweave",
      "args": ["mcp"]
    }
  }
}

Tools exposed (all read-only, is_causal=false):
- opsweave_diff_window
- opsweave_check_silence
- opsweave_investigate_snapshot
- opsweave_verify_report
- opsweave_doctor
- opsweave_find_similar`}</pre>
            </Plate>
          </div>
        )}
      </div>
    </>
  );
}
