"use client";

import { useQuery } from "@tanstack/react-query";
import { Background, Controls, ReactFlow, type Edge, type Node } from "@xyflow/react";
import { Box, Layers, Pause, Play, RotateCcw, Target, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { AtmosphereBanner, SpotlightCard } from "@/components/motion-ui";
import type { CameraPreset } from "@/components/topology-3d";
import { Topology3DLoader } from "@/components/topology-3d-loader";
import { StateBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import type { DependencyEdge, InvestigationSummary, RankedCandidate } from "@/types/api";

type ViewMode = "split" | "3d" | "2d";

export default function TopologyPage() {
  const listQ = useQuery({
    queryKey: ["investigations-recent"],
    queryFn: () =>
      apiFetch<{ items: InvestigationSummary[] }>("/api/v1/investigations?limit=25"),
  });
  const [selectedInv, setSelectedInv] = useState("");
  const [viewMode, setViewMode] = useState<ViewMode>("split");
  const [autoRotate, setAutoRotate] = useState(true);
  const [preset, setPreset] = useState<CameraPreset>("iso");
  const [presetSeq, setPresetSeq] = useState(0);
  const [selectedSvc, setSelectedSvc] = useState<string | null>(null);
  const [replayPct, setReplayPct] = useState<number>(85);
  const [replayPlaying, setReplayPlaying] = useState<boolean>(false);

  const activeId = selectedInv || listQ.data?.items[0]?.investigation_id || "";

  useEffect(() => {
    if (!replayPlaying) return;
    const id = setInterval(() => {
      setReplayPct((p) => (p >= 100 ? 0 : p + 2));
    }, 90);
    return () => clearInterval(id);
  }, [replayPlaying]);

  const replayLabel =
    replayPct < 20
      ? "Baseline (Healthy)"
      : replayPct < 45
        ? "Pre-Injection Drift"
        : replayPct < 75
          ? "Fault Injection Spike"
          : "Propagation & Ranking";

  const topoQ = useQuery({
    queryKey: ["topology", activeId],
    queryFn: () =>
      apiFetch<{
        is_causal: boolean;
        edges: DependencyEdge[];
        ranked_candidates: RankedCandidate[];
      }>(`/api/v1/investigations/${activeId}/topology`),
    enabled: Boolean(activeId),
  });

  function triggerPreset(next: CameraPreset) {
    setPreset(next);
    setPresetSeq((s) => s + 1);
  }

  const rawEdges = topoQ.data?.edges ?? [];
  const rawCands = topoQ.data?.ranked_candidates ?? [];

  const { nodes, edges } = useMemo(() => {
    const candScores = new Map(rawCands.map((c) => [c.service_id, c]));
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
      const isSel = selectedSvc === svc;
      return {
        id: svc,
        position: { x: (idx % cols) * 265 + 30, y: Math.floor(idx / cols) * 135 + 30 },
        data: {
          label: `${svc.split(":").pop()}${c ? ` (#${c.rank} · ${c.score.toFixed(2)})` : ""}`,
        },
        style: {
          background: isTop
            ? "linear-gradient(135deg, #3b1322 0%, #1c1024 100%)"
            : isSel
              ? "#0f2744"
              : "#0b1120",
          color: "#eaf1fa",
          border: isTop
            ? "1.5px solid #fb7185"
            : isSel
              ? "1.5px solid #38bdf8"
              : "1px solid #243654",
          borderRadius: 10,
          padding: 10,
          fontSize: 12,
          fontFamily: "var(--font-mono), monospace",
          width: 215,
          textAlign: "center",
          boxShadow: isTop
            ? "0 0 24px -6px rgba(251, 113, 133, 0.7)"
            : "0 4px 16px -6px rgba(0, 0, 0, 0.7)",
        },
      };
    });
    const edges: Edge[] = rawEdges.map((e, i) => ({
      id: `e-${i}`,
      source: e.caller_service_id,
      target: e.callee_service_id,
      label: `${e.faulty_call_count} calls`,
      animated: rawCands.some(
        (c) =>
          c.rank === 1 &&
          (c.service_id === e.caller_service_id || c.service_id === e.callee_service_id),
      ),
      style: { stroke: "#38bdf8", strokeWidth: 1.6 },
      labelStyle: { fill: "#cbd5e1", fontSize: 10, fontFamily: "var(--font-mono), monospace" },
      labelBgStyle: { fill: "#050810", fillOpacity: 0.92 },
      labelBgPadding: [6, 3] as [number, number],
      labelBgBorderRadius: 4,
    }));
    return { nodes, edges };
  }, [rawEdges, rawCands, selectedSvc]);

  const inspector = useMemo(() => {
    if (!selectedSvc) return null;
    const cand = rawCands.find((c) => c.service_id === selectedSvc);
    const callers = rawEdges.filter((e) => e.callee_service_id === selectedSvc);
    const callees = rawEdges.filter((e) => e.caller_service_id === selectedSvc);
    return { serviceId: selectedSvc, cand, callers, callees };
  }, [selectedSvc, rawCands, rawEdges]);

  return (
    <div className="max-w-7xl mx-auto">
      <AtmosphereBanner
        imageSrc="/images/ibm-bluegene.jpg"
        imageAlt="Research datacenter server hall"
        kicker="SPATIAL OBSERVABILITY · IS_CAUSAL = FALSE"
        title="Service Topology"
        subtitle="Explore observed distributed trace calls in interactive 3D WebGL and dark 2D schematic views. Edges denote observed calls, never causal proof."
        action={
          listQ.data && listQ.data.items.length > 0 ? (
            <select
              aria-label="Investigation"
              value={activeId}
              onChange={(e) => {
                setSelectedInv(e.target.value);
                setSelectedSvc(null);
              }}
              className="rounded-lg bg-[#050810]/90 border border-ops-border px-3 py-2 text-xs font-mono text-ops-text max-w-full"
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

      {activeId && rawEdges.length > 0 && (
        <div className="space-y-4">
          <div className="ops-glass rounded-xl p-2.5 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="View mode">
              {(
                [
                  { id: "split", label: "Split (3D + 2D)", icon: Layers },
                  { id: "3d", label: "3D Observatory", icon: Box },
                  { id: "2d", label: "2D Schematic", icon: Target },
                ] as const
              ).map((m) => {
                const Icon = m.icon;
                return (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => setViewMode(m.id)}
                    className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-mono transition-colors ${
                      viewMode === m.id
                        ? "bg-sky-400/20 text-sky-200 border border-sky-400/40"
                        : "text-ops-muted hover:text-ops-text border border-transparent hover:bg-white/[0.04]"
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5" />
                    {m.label}
                  </button>
                );
              })}
            </div>

            {viewMode !== "2d" && (
              <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="3D camera controls">
                <button
                  type="button"
                  onClick={() => triggerPreset("iso")}
                  className="px-2.5 py-1.5 rounded-md border border-ops-border bg-ops-panel hover:border-sky-400/40 text-[11px] font-mono text-ops-text"
                >
                  Isometric
                </button>
                <button
                  type="button"
                  onClick={() => triggerPreset("top")}
                  className="px-2.5 py-1.5 rounded-md border border-ops-border bg-ops-panel hover:border-sky-400/40 text-[11px] font-mono text-ops-text"
                >
                  Top-Down
                </button>
                <button
                  type="button"
                  onClick={() => triggerPreset("focusTop")}
                  className="px-2.5 py-1.5 rounded-md border border-rose-400/40 bg-rose-500/10 hover:bg-rose-500/20 text-[11px] font-mono text-rose-200"
                >
                  Focus #1
                </button>
                <button
                  type="button"
                  onClick={() => setAutoRotate((a) => !a)}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-ops-border bg-ops-panel hover:border-sky-400/40 text-[11px] font-mono text-ops-text"
                >
                  {autoRotate ? <Pause className="h-3 w-3" /> : <Play className="h-3 w-3" />}
                  {autoRotate ? "Pause" : "Orbit"}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setSelectedSvc(null);
                    triggerPreset("reset");
                  }}
                  aria-label="Reset camera and selection"
                  className="p-1.5 rounded-md border border-ops-border bg-ops-panel hover:border-sky-400/40 text-ops-muted hover:text-ops-text"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                </button>
              </div>
            )}
          </div>

          {/* Interactive 3D Incident Replay Scrubber */}
          <div className="ops-glass rounded-xl px-4 py-3 flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => setReplayPlaying((v) => !v)}
              className="ops-signal-btn inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-sky-400/40 bg-sky-500/12 text-sky-200 text-xs font-mono"
            >
              {replayPlaying ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
              {replayPlaying ? "Pause Replay" : "Replay Fault"}
            </button>
            <input
              type="range"
              aria-label="Incident replay progress"
              min={0}
              max={100}
              value={replayPct}
              onChange={(e) => {
                setReplayPlaying(false);
                setReplayPct(Number(e.target.value));
              }}
              className="flex-1 min-w-[160px] accent-sky-400 cursor-pointer"
            />
            <span className="font-mono text-[11px] text-sky-200 tabular-nums w-44">
              {replayPct}% · {replayLabel}
            </span>
            <span className="font-mono text-[10px] text-ops-muted">
              Visual replay from stored rank scores (is_causal = false)
            </span>
          </div>

          <div className="grid lg:grid-cols-12 gap-4 items-start">
            <div className={inspector ? "lg:col-span-8 space-y-4" : "lg:col-span-12 space-y-4"}>
              {(viewMode === "split" || viewMode === "3d") && (
                <div className="ops-glass rounded-2xl overflow-hidden border border-sky-400/20">
                  <div className="px-4 py-2.5 border-b border-ops-border/70 flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono">
                    <span className="text-sky-200">
                      3D WebGL Tiered Call Graph · Top=Callers · Mid=Core · Bottom=Data
                    </span>
                    <div className="flex flex-wrap gap-3 text-[10px] text-ops-muted">
                      <span className="inline-flex items-center gap-1">
                        <span className="h-2 w-2 rounded-full bg-rose-400" /> Rank #1
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <span className="h-2 w-2 rounded-full bg-amber-400" /> Rank #2–3
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <span className="h-2 w-2 rounded-full bg-sky-400" /> Active
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <span className="h-2 w-2 rounded-full bg-emerald-400" /> Data/Leaf
                      </span>
                    </div>
                  </div>
                  <Topology3DLoader
                    edges={rawEdges}
                    candidates={rawCands}
                    height={viewMode === "3d" ? 560 : 400}
                    autoRotate={autoRotate}
                    preset={preset}
                    presetSeq={presetSeq}
                    selectedService={selectedSvc}
                    replayProgress={replayPct / 100}
                    onSelectService={setSelectedSvc}
                  />
                </div>
              )}

              {(viewMode === "split" || viewMode === "2d") && (
                <div className="h-[460px] rounded-2xl border border-ops-border bg-[#070d18] overflow-hidden">
                  <ReactFlow
                    nodes={nodes}
                    edges={edges}
                    fitView
                    fitViewOptions={{ padding: "9%" }}
                    forceColorMode="dark"
                    onNodeClick={(_ev, node) => setSelectedSvc(node.id)}
                  >
                    <Background color="#1c2b45" gap={22} />
                    <Controls />
                  </ReactFlow>
                </div>
              )}
            </div>

            {inspector && (
              <SpotlightCard className="lg:col-span-4 p-5 space-y-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="font-mono text-[10px] uppercase tracking-wider text-sky-300">
                      Node Inspector
                    </p>
                    <h2 className="font-mono text-sm font-semibold text-ops-text break-all mt-0.5">
                      {inspector.serviceId}
                    </h2>
                  </div>
                  <button
                    type="button"
                    aria-label="Close inspector"
                    onClick={() => setSelectedSvc(null)}
                    className="p-1 rounded hover:bg-white/[0.06] text-ops-muted"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>

                {inspector.cand && (
                  <div className="grid grid-cols-2 gap-2 font-mono text-xs">
                    <div className="rounded-lg border border-ops-border bg-[#050810]/60 p-2.5">
                      <p className="text-[10px] text-ops-muted">RANK</p>
                      <p className="text-lg font-semibold text-rose-300">#{inspector.cand.rank}</p>
                    </div>
                    <div className="rounded-lg border border-ops-border bg-[#050810]/60 p-2.5">
                      <p className="text-[10px] text-ops-muted">SCORE</p>
                      <p className="text-lg font-semibold text-sky-200">
                        {inspector.cand.score.toFixed(4)}
                      </p>
                    </div>
                  </div>
                )}

                <div className="space-y-2 text-xs font-mono">
                  <p className="text-ops-muted text-[10px] uppercase tracking-wider">
                    Inbound Callers ({inspector.callers.length})
                  </p>
                  {inspector.callers.length === 0 ? (
                    <p className="text-ops-muted">Entry tier (no observed callers).</p>
                  ) : (
                    inspector.callers.map((e, i) => (
                      <div
                        key={i}
                        className="flex justify-between gap-2 rounded bg-[#050810]/50 px-2.5 py-1.5 border border-ops-border/60"
                      >
                        <button
                          type="button"
                          onClick={() => setSelectedSvc(e.caller_service_id)}
                          className="text-sky-300 hover:underline truncate"
                        >
                          {e.caller_service_id}
                        </button>
                        <span className="text-ops-muted shrink-0">{e.faulty_call_count}</span>
                      </div>
                    ))
                  )}
                </div>

                <div className="space-y-2 text-xs font-mono">
                  <p className="text-ops-muted text-[10px] uppercase tracking-wider">
                    Outbound Callees ({inspector.callees.length})
                  </p>
                  {inspector.callees.length === 0 ? (
                    <p className="text-ops-muted">Leaf / backing tier.</p>
                  ) : (
                    inspector.callees.map((e, i) => (
                      <div
                        key={i}
                        className="flex justify-between gap-2 rounded bg-[#050810]/50 px-2.5 py-1.5 border border-ops-border/60"
                      >
                        <button
                          type="button"
                          onClick={() => setSelectedSvc(e.callee_service_id)}
                          className="text-emerald-300 hover:underline truncate"
                        >
                          {e.callee_service_id}
                        </button>
                        <span className="text-ops-muted shrink-0">{e.faulty_call_count}</span>
                      </div>
                    ))
                  )}
                </div>

                <Link
                  href={`/investigations/${activeId}`}
                  className="block text-center px-3 py-2 rounded-lg border border-sky-400/40 bg-sky-500/10 hover:bg-sky-500/20 text-xs font-mono text-sky-200"
                >
                  Open Investigation Report →
                </Link>
              </SpotlightCard>
            )}
          </div>
        </div>
      )}

      {activeId && !topoQ.isLoading && rawEdges.length === 0 && (
        <StateBanner
          empty
          emptyText="No observed trace edges exist for this investigation (metric-only dataset or missing traces)."
        />
      )}
    </div>
  );
}
