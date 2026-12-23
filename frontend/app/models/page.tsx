"use client";

import { useQuery } from "@tanstack/react-query";
import { EChartsBox } from "@/components/echarts-box";
import { PageHeader, StateBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import type { ExperimentIndexItem } from "@/types/api";

export default function ModelsPage() {
  const listQ = useQuery({
    queryKey: ["models-index"],
    queryFn: () => apiFetch<{ items: ExperimentIndexItem[] }>("/api/v1/models"),
  });
  const re2Q = useQuery({
    queryKey: ["re2ob-metrics"],
    queryFn: () => apiFetch<Record<string, unknown>>("/api/v1/models/exp_re2ob_full_multimodal_v1/metrics"),
  });

  const eg = (re2Q.data?.ablations as Record<string, Record<string, Record<string, { overall: { acc_at_1: number } }>>> | undefined)?.event_grouped;
  const keys = eg ? ["E1_metrics_only", "E2_logs_only", "E3_traces_only", "E4_metrics_logs", "E5_metrics_logs_traces", "E6_all_plus_topology"] : [];
  const option = {
    backgroundColor: "transparent",
    tooltip: { trigger: "axis" as const },
    legend: { textStyle: { color: "#cbd5e1" } },
    xAxis: { type: "category" as const, data: keys, axisLabel: { color: "#94a3b8", rotate: 15 } },
    yAxis: { type: "value" as const, max: 1, axisLabel: { color: "#94a3b8" } },
    series: [
      {
        name: "LightGBM Acc@1",
        type: "bar" as const,
        data: keys.map((k) => eg?.[k]?.M4b_lightgbm?.overall?.acc_at_1 ?? 0),
        itemStyle: { color: "#38bdf8" },
      },
      {
        name: "Platt-LR Acc@1",
        type: "bar" as const,
        data: keys.map((k) => eg?.[k]?.M4c_logreg_platt?.overall?.acc_at_1 ?? 0),
        itemStyle: { color: "#34d399" },
      },
    ],
  };

  return (
    <div className="max-w-7xl mx-auto">
      <PageHeader
        title="Model Laboratory"
        subtitle="Versioned experiment artefacts backed directly by experiments/*/results.json."
      />
      <StateBanner loading={listQ.isLoading} error={listQ.error} />
      {keys.length > 0 && (
        <div className="rounded-lg border border-ops-border bg-ops-panel p-5 mb-6">
          <h2 className="text-sm font-semibold mb-2">RE2-OB Multimodal Ablation Comparison (event_grouped CV, n=90)</h2>
          <EChartsBox option={option} height={340} />
        </div>
      )}
      {listQ.data && (
        <div tabIndex={0} role="region" aria-label="Scrollable table" className="rounded-lg border border-ops-border bg-ops-panel overflow-x-auto">
          <table className="w-full text-xs font-mono">
            <thead className="text-ops-muted border-b border-ops-border">
              <tr>
                <th className="p-3 text-left">Experiment ID</th>
                <th className="p-3 text-left">Dataset</th>
                <th className="p-3 text-right">Cases</th>
                <th className="p-3 text-left">SHA-256</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ops-border/50">
              {listQ.data.items.map((m) => (
                <tr key={m.path}>
                  <td className="p-3 text-ops-accent">{m.model_id}</td>
                  <td className="p-3">{m.dataset || "—"}</td>
                  <td className="p-3 text-right">{m.incident_count ?? "—"}</td>
                  <td className="p-3 text-ops-muted">{m.sha256.slice(0, 16)}...</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}