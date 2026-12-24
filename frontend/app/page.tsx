"use client";

import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Cpu,
  Layers,
  Network,
  Radar,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { HeroScene3DLoader } from "@/components/hero-scene-3d-loader";
import {
  AnimatedCounter,
  PhotoStage3D,
  RevealBlock,
  SignalLink,
  Tilt3DCard,
} from "@/components/motion-ui";
import { StateBanner, StatusBadge } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import type { InvestigationSummary, SystemStatus } from "@/types/api";

const PIPELINE_STAGES = [
  {
    step: "01",
    name: "Multimodal Ingest",
    metric: "49.65M logs · 110.71M spans",
    summary:
      "Drain3 in-memory template mining (min_count=10 sparse-JSD masking, logs_v1.2.0), CUSUM/EWMA metric drift, and trace self-execution time subtraction isolating callees from stalled callers.",
    href: "/telemetry",
    accent: "text-sky-300 border-sky-400/35",
  },
  {
    step: "02",
    name: "M5C v2 Fusion",
    metric: "Acc@1 89.72% · RE3-TT 96.67%",
    summary:
      "Strictly leak-free 5-fold event-grouped RE2 OOF + zero-shot RE2→RE3 tri-blend combining LightGBM, Platt-calibrated Logistic Regression, and PyTorch CrossModalGatedMLP.",
    href: "/models",
    accent: "text-emerald-300 border-emerald-400/35",
  },
  {
    step: "03",
    name: "Claim Verifier & RAG",
    metric: "15/15 fake caught · 3/3 quarantined",
    summary:
      "Every generated observation must resolve to exact incident evidence hashes and numerical summaries. Postmortems redact secrets before persistence and quarantine prompt-injection documents whole.",
    href: "/evidence",
    accent: "text-amber-300 border-amber-400/35",
  },
  {
    step: "04",
    name: "Healthy-Window Gate",
    metric: "0.56% unsup FA · 4.4% RE2→RE3",
    summary:
      "ADR-0010/0011 absolute exceedance & quiet-calibrated probability gates stop OpsWeave from fabricating root causes on healthy telemetry, while ADR-0012 warns (never abstains) on cross-modality disagreement.",
    href: "/evaluation",
    accent: "text-violet-300 border-violet-400/35",
  },
];

export default function CommandCentrePage() {
  const [activeStage, setActiveStage] = useState(0);
  const statusQ = useQuery({
    queryKey: ["system-status"],
    queryFn: () => apiFetch<SystemStatus>("/api/v1/system/status"),
  });
  const invQ = useQuery({
    queryKey: ["investigations-recent"],
    queryFn: () =>
      apiFetch<{ items: InvestigationSummary[]; total: number }>(
        "/api/v1/investigations?limit=10",
      ),
  });
  const st = statusQ.data;
  const stage = PIPELINE_STAGES[activeStage];

  return (
    <div className="max-w-7xl mx-auto space-y-8">
      {/* FULL-BLEED 3D GEODESIC NEURAL OBSERVATORY HERO */}
      <RevealBlock>
        <section className="relative overflow-hidden rounded-3xl border border-sky-400/25 ops-glass min-h-[540px] lg:min-h-[580px] flex items-center">
          {/* Deep architectural photo wash + radial obsidian vignette */}
          <img
            src="/images/ornl-summit.jpg"
            alt="Oak Ridge Summit supercomputer rack aisle"
            className="absolute inset-0 h-full w-full object-cover opacity-[0.14] brightness-75 contrast-125 saturate-150 pointer-events-none select-none"
          />
          <div className="absolute inset-0 bg-gradient-to-r from-[#03060d] via-[#03060d]/82 to-[#03060d]/25 pointer-events-none" />
          <div className="absolute inset-0 bg-gradient-to-t from-[#03060d] via-transparent to-[#03060d]/45 pointer-events-none" />

          {/* FULL-VIEWPORT LIVE 3D THREE.JS GEODESIC CORE & ORBITAL CONSTELLATION */}
          <HeroScene3DLoader />

          {/* HUD Corner Markers */}
          <span aria-hidden="true" className="absolute top-4 left-4 h-5 w-5 border-t-2 border-l-2 border-sky-400/55 pointer-events-none" />
          <span aria-hidden="true" className="absolute top-4 right-4 h-5 w-5 border-t-2 border-r-2 border-sky-400/55 pointer-events-none" />
          <span aria-hidden="true" className="absolute bottom-4 left-4 h-5 w-5 border-b-2 border-l-2 border-sky-400/55 pointer-events-none" />
          <span aria-hidden="true" className="absolute bottom-4 right-4 h-5 w-5 border-b-2 border-r-2 border-sky-400/55 pointer-events-none" />

          {/* Foreground Confident Typography & Fingertip-Ripple Actions */}
          <div className="relative z-10 max-w-2xl p-7 sm:p-10 lg:p-14 space-y-6">
            <div className="inline-flex items-center gap-2 rounded-full border border-sky-300/40 bg-sky-500/12 backdrop-blur-md px-3.5 py-1 font-mono text-[11px] text-sky-200 shadow-[0_0_24px_-6px_rgba(56,189,248,0.55)]">
              <Radar className="h-3.5 w-3.5 text-sky-300 animate-pulse" />
              <span>SPATIAL COMMAND CENTRE · 9/9 RCAEVAL SUITES · 735 CASES</span>
            </div>

            <h1 className="font-display text-4xl sm:text-5xl lg:text-[56px] font-semibold tracking-tight leading-[1.03] text-ops-text">
              See failures in{" "}
              <span className="bg-gradient-to-r from-cyan-200 via-sky-400 to-indigo-300 bg-clip-text text-transparent">
                three dimensions.
              </span>
            </h1>

            <p className="text-sm sm:text-base text-slate-300/90 leading-relaxed max-w-xl">
              An evidence-gated 3D root-cause observatory fusing real distributed traces, Drain3 log
              templates, calibrated multimodal ML, and strict abstention — refusing to hallucinate
              when systems are healthy.
            </p>

            <div className="flex flex-wrap gap-3 pt-1">
              <SignalLink href="/topology" variant="primary">
                <Network className="h-4 w-4" />
                Enter 3D Topology
                <ArrowRight className="h-4 w-4" />
              </SignalLink>
              <SignalLink href="/incidents" variant="ghost">
                <Layers className="h-4 w-4 text-sky-300" />
                Explore 735 Incidents
              </SignalLink>
              <SignalLink href="/evaluation" variant="ghost">
                Benchmarks
              </SignalLink>
            </div>

            <div className="flex flex-wrap items-center gap-2 pt-2 font-mono text-[10.5px]">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-400/35 bg-emerald-500/12 px-3 py-1 text-emerald-200 backdrop-blur">
                <ShieldCheck className="h-3.5 w-3.5" /> M5C v2 Acc@1: 89.72%
              </span>
              <span className="rounded-full border border-sky-400/35 bg-sky-500/12 px-3 py-1 text-sky-200 backdrop-blur">
                RE2→RE3 FA: 4.4%
              </span>
              <span className="rounded-full border border-amber-400/35 bg-amber-500/12 px-3 py-1 text-amber-200 backdrop-blur">
                is_causal = false
              </span>
            </div>
          </div>

          {/* Floating Bottom-Right Live Telemetry HUD Pill */}
          <div className="hidden lg:flex absolute bottom-6 right-7 z-10 items-center gap-3 rounded-xl border border-sky-300/30 bg-[#03060d]/78 backdrop-blur-xl px-4 py-2.5 font-mono text-[11px] shadow-[0_12px_36px_rgba(0,0,0,0.75)]">
            <Sparkles className="h-3.5 w-3.5 text-sky-300" />
            <span className="text-ops-muted">RANKER:</span>
            <span className="text-sky-200">
              {st?.prod_ranker_version ?? "M5C_tri_blend_oof_v2_jsd_min10"}
            </span>
          </div>
        </section>
      </RevealBlock>

      <StateBanner loading={statusQ.isLoading} error={statusQ.error} />

      {/* 3D TILT ANIMATED KPI DECK */}
      {st && (
        <RevealBlock delay={0.08}>
          <div className="grid grid-cols-2 lg:grid-cols-6 gap-3.5">
            {[
              { label: "Indexed Incidents", num: st.incidents_indexed, accent: "text-sky-300" },
              { label: "Investigations", num: st.investigations_stored, accent: "text-ops-text" },
              { label: "Runbook Chunks", num: st.runbook_chunks, accent: "text-emerald-300" },
              { label: "Postmortems", num: st.postmortem_chunks ?? 0, accent: "text-amber-300" },
              { label: "Experiments", num: st.experiments_available, accent: "text-violet-300" },
              {
                label: "Remote LLM",
                text: st.remote_llm_enabled ? "ENABLED" : "BLOCKED",
                accent: st.remote_llm_enabled ? "text-amber-300" : "text-emerald-300",
              },
            ].map((k) => (
              <Tilt3DCard key={k.label} maxTilt={10} className="p-4">
                <p className="text-[10px] font-mono text-ops-muted uppercase tracking-wider truncate">
                  {k.label}
                </p>
                <p
                  style={{ transform: "translateZ(18px)" }}
                  className={`text-2xl font-display font-semibold mt-1.5 ${k.accent}`}
                >
                  {"num" in k && typeof k.num === "number" ? (
                    <AnimatedCounter value={k.num} />
                  ) : (
                    k.text
                  )}
                </p>
              </Tilt3DCard>
            ))}
          </div>
        </RevealBlock>
      )}

      {/* REAL PHOTOGRAPHY 3D FLOATING GLASS PLATES (4 vivid Wikimedia CC photos w/ scan beams) */}
      <RevealBlock delay={0.14}>
        <div className="space-y-4">
          <div className="flex flex-wrap items-end justify-between gap-2">
            <div>
              <p className="font-mono text-[10.5px] uppercase tracking-[0.22em] text-sky-300">
                Interactive Spatial Modules
              </p>
              <h2 className="font-display text-2xl font-semibold tracking-tight mt-0.5">
                Engineered for real distributed systems
              </h2>
            </div>
            <span className="font-mono text-[11px] text-ops-muted">
              Hover any card for 3D tilt &amp; depth parallax
            </span>
          </div>
          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <PhotoStage3D
              href="/topology"
              imageSrc="/images/ibm-bluegene.jpg"
              imageAlt="IBM Blue Gene/P supercomputer racks with electric blue vertical accents"
              kicker="3D TRACE OBSERVATORY"
              metricBadge="IS_CAUSAL = FALSE"
              title="Spatial Call Graph"
              body="Orbit stratified WebGL services, scrub incident propagation timelines, and isolate ego-networks."
              ctaLabel="Open 3D graph"
            />
            <PhotoStage3D
              href="/incidents"
              imageSrc="/images/cern-server-aisle.jpg"
              imageAlt="CERN research datacenter server rack corridor"
              kicker="9/9 BENCHMARK SUITES"
              metricBadge="735 CASES"
              title="Incident & BYO Upload"
              body="Replay Online Boutique, Sock Shop, and Train Ticket faults or upload your own CSV/OTLP telemetry."
              ctaLabel="Explore cases"
            />
            <PhotoStage3D
              href="/telemetry"
              imageSrc="/images/fiber-optic.jpg"
              imageAlt="Illuminated optical fiber glowing against dark obsidian"
              kicker="SPARSE-JSD GATE v2"
              metricBadge="0.56% UNSUP FA"
              title="Multimodal Alignment"
              body="Align metric CUSUM, Drain3 template divergence, and trace self-time with LangGraph latency."
              ctaLabel="View telemetry"
            />
            <PhotoStage3D
              href="/knowledge"
              imageSrc="/images/ornl-summit.jpg"
              imageAlt="Oak Ridge Summit supercomputer cabinets"
              kicker="HYBRID RAG + SECURITY"
              metricBadge="51 CHUNKS"
              title="Postmortem Vault"
              body="Redact-on-ingest postmortems with whole-document prompt-injection quarantine and line provenance."
              ctaLabel="Search vault"
            />
          </div>
        </div>
      </RevealBlock>

      {/* INTERACTIVE 3D INVESTIGATION PIPELINE EXPLORER */}
      <RevealBlock delay={0.18}>
        <section className="space-y-4">
          <div>
            <p className="font-mono text-[10.5px] uppercase tracking-[0.22em] text-sky-300">
              How OpsWeave Decides
            </p>
            <h2 className="font-display text-2xl font-semibold tracking-tight mt-0.5">
              Four evidence-gated stages
            </h2>
          </div>
          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
            {PIPELINE_STAGES.map((s, idx) => {
              const selected = idx === activeStage;
              return (
                <button
                  key={s.step}
                  type="button"
                  onClick={() => setActiveStage(idx)}
                  className="text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 rounded-2xl"
                >
                  <Tilt3DCard
                    maxTilt={7}
                    className={`p-4 h-full transition-colors ${
                      selected ? "border-sky-300/60 bg-sky-500/10" : ""
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 mb-2">
                      <span className={`font-mono text-xs font-semibold rounded-md border px-2 py-0.5 ${s.accent}`}>
                        STAGE {s.step}
                      </span>
                      <Cpu className={`h-3.5 w-3.5 ${selected ? "text-sky-300" : "text-ops-muted"}`} />
                    </div>
                    <h3 className="font-display text-base font-semibold text-ops-text">{s.name}</h3>
                    <p className="font-mono text-[10.5px] text-sky-200/90 mt-1">{s.metric}</p>
                  </Tilt3DCard>
                </button>
              );
            })}
          </div>

          <div className="ops-glass rounded-2xl p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-sky-400/25">
            <div className="space-y-1 max-w-3xl">
              <p className="font-mono text-[11px] text-sky-300">
                ACTIVE STAGE {stage.step} · {stage.name.toUpperCase()}
              </p>
              <p className="text-sm text-ops-text leading-relaxed">{stage.summary}</p>
            </div>
            <SignalLink href={stage.href} variant="ghost" className="shrink-0">
              Inspect stage <ArrowRight className="h-3.5 w-3.5" />
            </SignalLink>
          </div>
        </section>
      </RevealBlock>

      {/* RECENT INVESTIGATIONS CONSOLE */}
      <RevealBlock delay={0.22}>
        <section className="ops-glass rounded-2xl overflow-hidden">
          <div className="px-5 py-4 border-b border-ops-border/70 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-display text-lg font-semibold">Recent Investigations</h2>
              <p className="text-xs text-ops-muted">
                Persisted LangGraph reports with verified evidence provenance.
              </p>
            </div>
            <span className="text-xs text-sky-200 font-mono rounded-full border border-sky-400/35 bg-sky-500/10 px-3 py-0.5">
              {invQ.data ? `${invQ.data.total} total` : "—"}
            </span>
          </div>
          <div className="p-4">
            <StateBanner
              loading={invQ.isLoading}
              error={invQ.error}
              empty={!invQ.isLoading && !invQ.error && (invQ.data?.items.length ?? 0) === 0}
              emptyText="No investigations executed yet. Open Incident Explorer and trigger one on real benchmark telemetry."
            />
            {invQ.data && invQ.data.items.length > 0 && (
              <div tabIndex={0} role="region" aria-label="Scrollable table" className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="text-left text-[11px] font-mono uppercase tracking-wider text-ops-muted border-b border-ops-border/70">
                    <tr>
                      <th className="py-2.5 pr-4">Investigation</th>
                      <th className="py-2.5 pr-4">Incident</th>
                      <th className="py-2.5 pr-4">Status</th>
                      <th className="py-2.5 pr-4">Top Candidate</th>
                      <th className="py-2.5 text-right">Score</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-ops-border/50">
                    {invQ.data.items.map((inv) => {
                      const pct =
                        inv.top_candidate_score !== null
                          ? Math.max(4, Math.min(100, Math.round(inv.top_candidate_score * 100)))
                          : 0;
                      return (
                        <tr
                          key={inv.investigation_id}
                          className="hover:bg-sky-400/[0.06] transition-colors"
                        >
                          <td className="py-3 pr-4 font-mono text-xs">
                            <Link
                              href={`/investigations/${inv.investigation_id}`}
                              className="text-sky-300 hover:text-sky-200 hover:underline"
                            >
                              {inv.investigation_id}
                            </Link>
                          </td>
                          <td className="py-3 pr-4 font-mono text-xs text-ops-text">
                            {inv.incident_id}
                          </td>
                          <td className="py-3 pr-4">
                            <StatusBadge status={inv.status} />
                          </td>
                          <td className="py-3 pr-4 font-mono text-xs">
                            {inv.top_candidate_service_id || "—"}
                          </td>
                          <td className="py-3 font-mono text-xs text-right">
                            {inv.top_candidate_score !== null ? (
                              <div className="inline-flex items-center gap-2">
                                <span className="w-16 h-1.5 rounded-full bg-ops-panelAlt overflow-hidden hidden sm:inline-block">
                                  <span
                                    className="block h-full bg-gradient-to-r from-sky-400 to-emerald-400"
                                    style={{ width: `${pct}%` }}
                                  />
                                </span>
                                <span className="tabular-nums">
                                  {inv.top_candidate_score.toFixed(4)}
                                </span>
                              </div>
                            ) : (
                              "—"
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </section>
      </RevealBlock>
    </div>
  );
}
