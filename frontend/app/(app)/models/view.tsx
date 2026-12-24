"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Bars, MARK } from "@/components/charts";
import { PageHead, Plate, SearchField, StateBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { count, percent } from "@/lib/format";
import type { ExperimentIndexItem } from "@/types/api";

const REPO = "https://github.com/blazingarrows1525/opsweave/blob/main/";

type Overall = Record<string, { overall: { acc_at_1: number } } | undefined>;
interface Ablation {
  ablations?: { event_grouped?: Record<string, Overall | undefined> };
}

/** What became of the versions and settings that were tested for use in OpsWeave. */
const OUTCOME: Record<string, "In use" | "Replaced" | "Not in use"> = {
  exp_m5_prod_oof_serving_bundle_v4: "In use",
  exp_m5_prod_oof_serving_bundle_v3: "Replaced",
  exp_m5_prod_oof_serving_bundle_v2: "Replaced",
  exp_m5_prod_oof_serving_bundle_v1: "Replaced",
  exp_m22_silence_features_v1: "Not in use",
  exp_m23_upload_scorer_v1: "Not in use",
  exp_m25_hard_silence_v1: "Not in use",
  exp_m26_invariant_lambdarank_v1: "Not in use",
  exp_m27_lambdarank_factorial_v1: "Not in use",
  exp_m35_evidence_gate_calibration_v1: "In use",
};

const INPUTS = [
  { key: "E1_metrics_only", name: "Metrics" },
  { key: "E2_logs_only", name: "Logs" },
  { key: "E3_traces_only", name: "Traces" },
  { key: "E4_metrics_logs", name: "Metrics and logs" },
  { key: "E5_metrics_logs_traces", name: "Metrics, logs and traces" },
  { key: "E6_all_plus_topology", name: "All three and the calls" },
];

function Experiment({ item }: { item: ExperimentIndexItem }) {
  const [open, setOpen] = useState(false);
  const outcome = OUTCOME[item.model_id];
  const results = useQuery({
    queryKey: ["model-metrics", item.model_id],
    queryFn: () => apiFetch<unknown>(`/api/v1/models/${encodeURIComponent(item.model_id)}/metrics`),
    enabled: open,
    retry: false,
  });
  return (
    <li>
      <details className="drawer" onToggle={(e) => setOpen(e.currentTarget.open)}>
        <summary>
          <span className="min-w-0">
            <b className="block font-semibold text-ops-lamp [overflow-wrap:anywhere]">{item.model_id}</b>
            <span className="mt-0.5 block text-[0.92rem] text-ops-muted [overflow-wrap:anywhere]">
              {[item.dataset, item.incident_count && count(item.incident_count, "case")].filter(Boolean).join(", ")}
            </span>
          </span>
          <span className="flex shrink-0 items-center gap-4">
            {outcome && <span className={`chip ${outcome === "In use" ? "chip-ok" : ""}`}>{outcome}</span>}
            <span className="hidden font-mono text-[0.8rem] text-ops-muted sm:block">{item.sha256.slice(0, 12)}</span>
          </span>
        </summary>
        <div className="px-4 pb-4 sm:px-5">
          {results.isLoading && <p role="status">Loading the results</p>}
          {results.error && (
            <p className="text-ops-muted">
              The results of this experiment are not part of this demo.{" "}
              <a href={REPO + item.path} className="text-ops-text underline decoration-white/40 underline-offset-4 hover:decoration-ops-accent">
                Read them on GitHub
              </a>
            </p>
          )}
          {results.data !== undefined && (
            <pre tabIndex={0} aria-label={`Results of ${item.model_id}`} className="well max-h-80 overflow-auto p-4 font-mono text-[0.78rem] leading-relaxed">
              {JSON.stringify(results.data, null, 2)}
            </pre>
          )}
          <p className="mt-3 break-all font-mono text-[0.78rem] text-ops-muted">SHA-256 {item.sha256}</p>
        </div>
      </details>
    </li>
  );
}

export function View() {
  const [filter, setFilter] = useState("");
  const list = useQuery({ queryKey: ["models-index"], queryFn: () => apiFetch<{ items: ExperimentIndexItem[] }>("/api/v1/models") });
  const signals = useQuery({ queryKey: ["model-metrics", "exp_re2ob_full_multimodal_v1"], queryFn: () => apiFetch<Ablation>("/api/v1/models/exp_re2ob_full_multimodal_v1/metrics") });
  const grouped = signals.data?.ablations?.event_grouped;
  const term = filter.trim().toLowerCase();
  const all = list.data?.items ?? [];
  const shown = all.filter((m) => [m.model_id, m.dataset ?? "", m.path].some((text) => text.toLowerCase().includes(term)));

  return (
    <>
      <PageHead title="Model Laboratory">
        Every experiment behind OpsWeave, with the data it ran on and its raw results.
      </PageHead>
      <StateBanner loading={list.isLoading} error={list.error} />
      <div className="space-y-8">
        {grouped && (
          <Plate title="Which signals help most" note="How often the first guess was the service that really failed, in 90 incidents of the Online Boutique shop. Each input was tried with two kinds of model.">
            <Bars
              label="Share of right first guesses for each input"
              max={1}
              format={(v) => percent(v)}
              series={[
                { name: "Gradient-boosted trees", color: MARK.main },
                { name: "Logistic regression", color: MARK.rest },
              ]}
              rows={INPUTS.map(({ key, name }) => ({
                name,
                values: [grouped[key]?.M4b_lightgbm?.overall.acc_at_1 ?? null, grouped[key]?.M4c_logreg_platt?.overall.acc_at_1 ?? null],
              }))}
            />
          </Plate>
        )}
        {list.data && (
          <Plate title="All experiments" note="Open one to read its results file. The fingerprint next to it shows whether the file was changed.">
            <div className="mb-5 flex flex-wrap items-center gap-4">
              <SearchField label="Filter experiments" value={filter} onChange={setFilter} placeholder="Name or data set" />
              <span role="status" className="text-ops-muted">
                {shown.length === all.length ? count(all.length, "experiment") : `${shown.length} of ${count(all.length, "experiment")}`}
              </span>
            </div>
            <ul className="space-y-2.5">
              {shown.map((m) => (
                <Experiment key={m.path} item={m} />
              ))}
            </ul>
          </Plate>
        )}
      </div>
    </>
  );
}
