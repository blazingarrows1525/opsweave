"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { EChartsBox } from "@/components/echarts-box";
import { PageHeader, StateBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import type { InvestigationReport, InvestigationSummary } from "@/types/api";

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
  const nodeOption = {
    backgroundColor: "transparent",
    tooltip: { trigger: "axis" as const },
    grid: { left: 160, right: 48, top: 20, bottom: 30 },
    xAxis: { type: "value" as const, name: "ms", axisLabel: { color: "#8ea0ba" } },
    yAxis: {
      type: "category" as const,
      data: (rep?.node_timings ?? []).map((n) => n.node),
      axisLabel: { color: "#cbd5e1", fontSize: 11 },
    },
    series: [
      {
        type: "bar" as const,
        data: (rep?.node_timings ?? []).map((n) => n.duration_ms),
        itemStyle: { color: "#38bdf8" },
      },
    ],
  };

  return (
    <div className="max-w-7xl mx-auto">
      <PageHeader
        title="Telemetry Explorer"
        subtitle="Aligned incident signal timeline and LangGraph node execution timings."
        action={
          listQ.data && listQ.data.items.length > 0 ? (
            <select
              aria-label="Investigation"
              value={activeId}
              onChange={(e) => setSelected(e.target.value)}
              className="rounded bg-ops-panel border border-ops-border px-3 py-1.5 text-xs font-mono"
            >
              {listQ.data.items.map((i) => (
                <option key={i.investigation_id} value={i.investigation_id}>
                  {i.incident_id}
                </option>
              ))}
            </select>
          ) : undefined
        }
      />
      <StateBanner
        loading={listQ.isLoading || repQ.isLoading}
        error={listQ.error || repQ.error}
        empty={!listQ.isLoading && !activeId}
        emptyText="Run an investigation to inspect aligned timeline events and workflow timings."
      />
      {rep && (
        <div className="space-y-6">
          <div className="rounded-lg border border-ops-border bg-ops-panel p-5">
            <h2 className="text-sm font-semibold mb-3">Aligned Modality Events</h2>
            <div className="space-y-2">
              {rep.timeline_events.map((ev, i) => (
                <div key={i} className="flex flex-wrap gap-3 text-xs border-l-2 border-ops-accent pl-3 py-1">
                  <span className="font-mono text-ops-muted">{ev.ts_utc || "window"}</span>
                  <span className="font-mono text-ops-accent">{ev.kind}</span>
                  <span>{ev.summary}</span>
                </div>
              ))}
            </div>
          </div>
          <div className="rounded-lg border border-ops-border bg-ops-panel p-5">
            <h2 className="text-sm font-semibold mb-2">Workflow Node Duration (ms)</h2>
            <EChartsBox option={nodeOption} height={420} />
          </div>
        </div>
      )}
    </div>
  );
}