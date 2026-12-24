"use client";

import { useQuery } from "@tanstack/react-query";
import { Eye, Search, X } from "lucide-react";
import { useMemo, useState } from "react";
import { EChartsBox } from "@/components/echarts-box";
import { AtmosphereBanner, SpotlightCard } from "@/components/motion-ui";
import { StateBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import type { ExperimentIndexItem } from "@/types/api";

export default function ModelsPage() {
  const [filter, setFilter] = useState("");
  const [inspectId, setInspectId] = useState<string | null>(null);

  const listQ = useQuery({
    queryKey: ["models-index"],
    queryFn: () => apiFetch<{ items: ExperimentIndexItem[] }>("/api/v1/models"),
  });
  const re2Q = useQuery({
    queryKey: ["re2ob-metrics"],
    queryFn: () => apiFetch<Record<string, unknown>>("/api/v1/models/exp_re2ob_full_multimodal_v1/metrics"),
  });
  const inspectQ = useQuery({
    queryKey: ["model-inspect", inspectId],
    queryFn: () => apiFetch<Record<string, unknown>>(`/api/v1/models/${encodeURIComponent(inspectId!)}/metrics`),
    enabled: Boolean(inspectId),
  });

  const filtered = useMemo(() => {
    const items = listQ.data?.items ?? [];
    const term = filter.trim().toLowerCase();
    if (!term) return items;
    return items.filter(
      (m) => m.model_id.toLowerCase().includes(term) || (m.dataset ?? "").toLowerCase().includes(term) || m.path.toLowerCase().includes(term),
    );
  }, [listQ.data, filter]);

  const eg = (re2Q.data?.ablations as Record<string, Record<string, Record<string, { overall: { acc_at_1: number } }>>> | undefined)?.event_grouped;
  const keys = eg ? ["E1_metrics_only", "E2_logs_only", "E3_traces_only", "E4_metrics_logs", "E5_metrics_logs_traces", "E6_all_plus_topology"] : [];
  const option = {
    backgroundColor: "transparent",
    tooltip: { trigger: "axis" as const, backgroundColor: "#050810", borderColor: "#1c2b45", textStyle: { color: "#eaf1fa", fontFamily: "monospace", fontSize: 11 } },
    legend: { textStyle: { color: "#cbd5e1" } },
    grid: { left: 48, right: 20, top: 38, bottom: 52 },
    xAxis: { type: "category" as const, data: keys, axisLabel: { color: "#95a8c4", rotate: 14, fontSize: 10 } },
    yAxis: { type: "value" as const, max: 1, axisLabel: { color: "#95a8c4" }, splitLine: { lineStyle: { color: "rgba(148,184,225,0.08)" } } },
    series: [
      { name: "LightGBM Acc@1", type: "bar" as const, data: keys.map((k) => eg?.[k]?.M4b_lightgbm?.overall?.acc_at_1 ?? 0), itemStyle: { color: "#38bdf8", borderRadius: [4, 4, 0, 0] } },
      { name: "Platt-LR Acc@1", type: "bar" as const, data: keys.map((k) => eg?.[k]?.M4c_logreg_platt?.overall?.acc_at_1 ?? 0), itemStyle: { color: "#10b981", borderRadius: [4, 4, 0, 0] } },
    ],
  };

  return (
    <div className="max-w-7xl mx-auto">
      <AtmosphereBanner imageSrc="/images/fiber-optic.jpg" imageAlt="Illuminated optical fiber glowing against dark background" kicker="MODEL LABORATORY · SHA-256 TRACKED ARTEFACTS" title="Model Laboratory" subtitle="Versioned experiment JSONs backed directly by experiments/*/results.json. Inspect raw hashes, datasets, and metrics." />
      <StateBanner loading={listQ.isLoading} error={listQ.error} />
      {keys.length > 0 && (
        <div className="ops-glass rounded-2xl p-5 mb-6">
          <h2 className="font-display text-base font-semibold mb-2">RE2-OB Multimodal Ablation Comparison (event_grouped CV, n=90)</h2>
          <EChartsBox option={option} height={340} />
        </div>
      )}
      {inspectId && (
        <SpotlightCard className="p-5 mb-6 border-sky-400/35 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-mono text-sm font-semibold text-sky-200 truncate">Inspecting: {inspectId}</h2>
            <button type="button" aria-label="Close experiment inspector" onClick={() => setInspectId(null)} className="p-1 rounded hover:bg-white/[0.06] text-ops-muted"><X className="h-4 w-4" /></button>
          </div>
          {inspectQ.isLoading && <p className="text-xs font-mono text-ops-muted">Loading JSON metrics…</p>}
          {inspectQ.error && <p className="text-xs font-mono text-amber-200">Snapshot JSON not bundled for this experiment ({inspectQ.error.message}).</p>}
          {inspectQ.data && <pre className="max-h-72 overflow-auto rounded-lg bg-[#050810] border border-ops-border p-3 text-[11px] font-mono text-sky-100">{JSON.stringify(inspectQ.data, null, 2).slice(0, 6000)}</pre>}
        </SpotlightCard>
      )}
      {listQ.data && (
        <div className="space-y-3">
          <div className="ops-glass rounded-xl p-3 flex flex-wrap items-center gap-3">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="h-4 w-4 text-ops-muted absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input aria-label="Filter experiments" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Search experiment ID or dataset…" className="w-full rounded-lg bg-[#050810] border border-ops-border pl-9 pr-3 py-1.5 text-sm" />
            </div>
            <span className="font-mono text-xs text-ops-muted">{filtered.length} / {listQ.data.items.length} artefacts</span>
          </div>
          <div tabIndex={0} role="region" aria-label="Scrollable table" className="ops-glass rounded-2xl overflow-x-auto">
            <table className="w-full text-xs font-mono">
              <thead className="text-ops-muted border-b border-ops-border/70">
                <tr>
                  <th className="p-3.5 text-left">Experiment ID</th>
                  <th className="p-3.5 text-left">Dataset</th>
                  <th className="p-3.5 text-right">Cases</th>
                  <th className="p-3.5 text-left">SHA-256</th>
                  <th className="p-3.5 text-right">JSON</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ops-border/50">
                {filtered.map((m) => (
                  <tr key={m.path} className="hover:bg-sky-400/[0.04] transition-colors">
                    <td className="p-3.5 text-sky-300">{m.model_id}</td>
                    <td className="p-3.5 text-ops-muted">{m.dataset || "—"}</td>
                    <td className="p-3.5 text-right tabular-nums">{m.incident_count ?? "—"}</td>
                    <td className="p-3.5 text-ops-muted">{m.sha256.slice(0, 16)}…</td>
                    <td className="p-3.5 text-right">
                      <button type="button" onClick={() => setInspectId(m.model_id)} className="inline-flex items-center gap-1 rounded border border-ops-border bg-[#050810]/70 px-2 py-1 text-[10.5px] text-sky-200 hover:border-sky-400/40"><Eye className="h-3 w-3" /> Inspect</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
