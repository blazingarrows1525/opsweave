"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { EChartsBox } from "@/components/echarts-box";
import { AtmosphereBanner, SpotlightCard } from "@/components/motion-ui";
import { StateBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import type { InvestigationReport, InvestigationSummary } from "@/types/api";

function kindColor(kind: string): string {
  const k = kind.toLowerCase();
  if (k.includes("log")) return "border-amber-400 bg-amber-400";
  if (k.includes("trace") || k.includes("span")) return "border-emerald-400 bg-emerald-400";
  return "border-sky-400 bg-sky-400";
}

export default function TelemetryPage() {
  const listQ = useQuery({
    queryKey: ["investigations-recent"],
    queryFn: () => apiFetch<{ items: InvestigationSummary[] }>("/api/v1/investigations?limit=25"),
  });
  const [selected, setSelected] = useState("");
  const activeId = selected || listQ.data?.items[0]?.investigation_id || "";

  const repQ = useQuery({
    queryKey: ["investigation", activeId],
    queryFn: () => apiFetch<InvestigationReport>(`/api/v1/investigations/${activeId}`),
    enabled: Boolean(activeId),
  });

  const rep = repQ.data;
  const timings = rep?.node_timings ?? [];
  const totalMs = timings.reduce((acc, n) => acc + n.duration_ms, 0);
  const slowest = timings.reduce<{ node: string; duration_ms: number } | null>(
    (best, n) => (!best || n.duration_ms > best.duration_ms ? n : best),
    null,
  );

  const nodeOption = {
    backgroundColor: "transparent",
    tooltip: {
      trigger: "axis" as const,
      backgroundColor: "#050810",
      borderColor: "#1c2b45",
      textStyle: { color: "#eaf1fa", fontFamily: "monospace", fontSize: 11 },
    },
    grid: { left: 165, right: 32, top: 18, bottom: 32 },
    xAxis: {
      type: "value" as const,
      name: "ms",
      nameTextStyle: { color: "#95a8c4" },
      axisLabel: { color: "#95a8c4" },
      splitLine: { lineStyle: { color: "rgba(148,184,225,0.08)" } },
    },
    yAxis: {
      type: "category" as const,
      data: [...timings].reverse().map((n) => n.node),
      axisLabel: { color: "#dbeafe", fontSize: 11, fontFamily: "monospace" },
    },
    series: [
      {
        type: "bar" as const,
        data: [...timings].reverse().map((n) => n.duration_ms),
        itemStyle: {
          borderRadius: [0, 5, 5, 0],
          color: {
            type: "linear" as const,
            x: 0,
            y: 0,
            x2: 1,
            y2: 0,
            colorStops: [
              { offset: 0, color: "#0284c7" },
              { offset: 0.65, color: "#38bdf8" },
              { offset: 1, color: "#10b981" },
            ],
          },
        },
      },
    ],
  };

  return (
    <div className="max-w-7xl mx-auto">
      <AtmosphereBanner
        imageSrc="/images/fiber-optic.jpg"
        imageAlt="Illuminated optical fiber cable"
        kicker="MULTIMODAL SIGNAL ALIGNMENT · LANGGRAPH TRACE"
        title="Telemetry Explorer"
        subtitle="Aligned metric, log, and trace event timeline paired with per-node LangGraph execution latency."
        action={
          listQ.data && listQ.data.items.length > 0 ? (
            <select aria-label="Investigation" value={activeId} onChange={(e) => setSelected(e.target.value)} className="rounded-lg bg-[#050810]/90 border border-ops-border px-3 py-2 text-xs font-mono text-ops-text max-w-full">
              {listQ.data.items.map((i) => (
                <option key={i.investigation_id} value={i.investigation_id}>{i.incident_id}</option>
              ))}
            </select>
          ) : undefined
        }
      />
      <StateBanner loading={listQ.isLoading || repQ.isLoading} error={listQ.error || repQ.error} empty={!listQ.isLoading && !activeId} emptyText="Run an investigation to inspect aligned timeline events and workflow timings." />
      {rep && (
        <div className="space-y-6">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
            <SpotlightCard className="p-4">
              <p className="font-mono text-[10px] uppercase tracking-wider text-ops-muted">Total Graph Latency</p>
              <p className="font-display text-2xl font-semibold text-sky-300 mt-1 tabular-nums">{totalMs.toFixed(1)} ms</p>
            </SpotlightCard>
            <SpotlightCard className="p-4">
              <p className="font-mono text-[10px] uppercase tracking-wider text-ops-muted">Workflow Nodes Run</p>
              <p className="font-display text-2xl font-semibold text-emerald-300 mt-1 tabular-nums">{timings.length}</p>
            </SpotlightCard>
            <SpotlightCard className="p-4">
              <p className="font-mono text-[10px] uppercase tracking-wider text-ops-muted">Timeline Events</p>
              <p className="font-display text-2xl font-semibold text-amber-300 mt-1 tabular-nums">{rep.timeline_events.length}</p>
            </SpotlightCard>
            <SpotlightCard className="p-4">
              <p className="font-mono text-[10px] uppercase tracking-wider text-ops-muted">Slowest Node</p>
              <p className="font-mono text-sm font-semibold text-ops-text mt-2 truncate">
                {slowest ? `${slowest.node} (${slowest.duration_ms.toFixed(1)}ms)` : "—"}
              </p>
            </SpotlightCard>
          </div>
          <div className="ops-glass rounded-2xl p-5">
            <h2 className="font-display text-base font-semibold mb-4">Aligned Modality Events</h2>
            <div className="relative pl-5 border-l border-ops-border/80 space-y-3">
              {rep.timeline_events.map((ev, i) => (
                <div key={i} className="relative rounded-xl border border-ops-border/70 bg-[#050810]/60 px-4 py-2.5 flex flex-wrap items-center gap-3 text-xs hover:border-sky-400/35 transition-colors">
                  <span className={`absolute -left-[25px] top-3.5 h-2.5 w-2.5 rounded-full border ${kindColor(ev.kind)}`} />
                  <span className="font-mono text-ops-muted">{ev.ts_utc || "window"}</span>
                  <span className="font-mono text-sky-300 rounded border border-sky-400/30 bg-sky-500/10 px-1.5 py-0.5 text-[10.5px]">{ev.kind}</span>
                  <span className="text-ops-text">{ev.summary}</span>
                </div>
              ))}
            </div>
          </div>
          <div className="ops-glass rounded-2xl p-5">
            <h2 className="font-display text-base font-semibold mb-2">Workflow Node Duration (ms)</h2>
            <EChartsBox option={nodeOption} height={420} />
          </div>
        </div>
      )}
    </div>
  );
}
