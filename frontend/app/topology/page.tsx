"use client";

import { useQuery } from "@tanstack/react-query";
import { Background, Controls, ReactFlow, type Edge, type Node } from "@xyflow/react";
import { useMemo, useState } from "react";
import { apiFetch } from "@/lib/api";
import { PageHeader, StateBanner } from "@/components/ui";
import type { DependencyEdge, InvestigationSummary, RankedCandidate } from "@/types/api";

export default function TopologyPage() {
  const listQ = useQuery({
    queryKey: ["investigations-recent"],
    queryFn: () => apiFetch<{ items: InvestigationSummary[] }>("/api/v1/investigations?limit=25"),
  });
  const [selected, setSelected] = useState("");
  const activeId = selected || listQ.data?.items[0]?.investigation_id || "";

  const topoQ = useQuery({
    queryKey: ["topology", activeId],
    queryFn: () =>
      apiFetch<{ is_causal: boolean; edges: DependencyEdge[]; ranked_candidates: RankedCandidate[] }>(
        `/api/v1/investigations/${activeId}/topology`,
      ),
    enabled: Boolean(activeId),
  });

  const { nodes, edges } = useMemo(() => {
    const rawEdges = topoQ.data?.edges ?? [];
    const candScores = new Map(
      (topoQ.data?.ranked_candidates ?? []).map((c) => [c.service_id, c]),
    );
    const svcSet = new Set<string>();
    rawEdges.forEach((e) => {
      svcSet.add(e.caller_service_id);
      svcSet.add(e.callee_service_id);
    });
    const list = Array.from(svcSet).sort();
    const cols = Math.max(1, Math.ceil(Math.sqrt(list.length)));
    const nodes: Node[] = list.map((svc, idx) => {
      const c = candScores.get(svc);
      const isTop = c?.rank === 1;
      return {
        id: svc,
        position: { x: (idx % cols) * 265 + 30, y: Math.floor(idx / cols) * 135 + 30 },
        data: { label: `${svc.split(":").pop()}${c ? ` (#${c.rank} · ${c.score.toFixed(2)})` : ""}` },
        style: {
          background: isTop ? "#3b1d2e" : "#162032",
          color: "#e5ecf6",
          border: isTop ? "1.5px solid #f87171" : "1px solid #334155",
          borderRadius: 8,
          padding: 10,
          fontSize: 12,
          fontFamily: "monospace",
          width: 215,
          textAlign: "center",
        },
      };
    });
    const edges: Edge[] = rawEdges.map((e, i) => ({
      id: `e-${i}`,
      source: e.caller_service_id,
      target: e.callee_service_id,
      label: `${e.faulty_call_count} calls`,
      animated: false,
      style: { stroke: "#38bdf8" },
      labelStyle: { fill: "#cbd5e1", fontSize: 10, fontFamily: "monospace" },
      labelBgStyle: { fill: "#0f172a", fillOpacity: 0.92 },
      labelBgPadding: [6, 3] as [number, number],
      labelBgBorderRadius: 4,
    }));
    return { nodes, edges };
  }, [topoQ.data]);

  return (
    <div className="max-w-7xl mx-auto">
      <PageHeader
        title="Service Topology"
        subtitle="Observed call graph extracted from distributed traces (is_causal = false; not causal proof)."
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
                  {i.incident_id} ({i.investigation_id})
                </option>
              ))}
            </select>
          ) : undefined
        }
      />
      <StateBanner
        loading={listQ.isLoading || topoQ.isLoading}
        error={listQ.error || topoQ.error}
        empty={!listQ.isLoading && !activeId}
        emptyText="Run an investigation on an RE2-OB incident to view its observed call dependency graph."
      />
      {activeId && edges.length > 0 && (
        <div className="h-[520px] rounded-lg border border-ops-border bg-ops-panel overflow-hidden">
          <ReactFlow nodes={nodes} edges={edges} fitView fitViewOptions={{ padding: "9%" }} forceColorMode="light">
            <Background color="#233046" gap={20} />
            <Controls />
          </ReactFlow>
        </div>
      )}
      {activeId && !topoQ.isLoading && edges.length === 0 && (
        <StateBanner empty emptyText="No observed trace edges exist for this investigation (metric-only dataset or missing traces)." />
      )}
    </div>
  );
}