"use client";

import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  BookOpen,
  Cpu,
  Network,
  Radar,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import Link from "next/link";
import {
  AnimatedCounter,
  RevealBlock,
  SignalLink,
  SpotlightCard,
} from "@/components/motion-ui";
import { Topology3DLoader } from "@/components/topology-3d-loader";
import { StateBanner, StatusBadge } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import type {
  DependencyEdge,
  InvestigationSummary,
  RankedCandidate,
  SystemStatus,
} from "@/types/api";

const PREVIEW_EDGES: DependencyEdge[] = [
  { caller_service_id: "shop:frontend", callee_service_id: "shop:checkout", edge_semantics: "observed_call", normal_call_count: 180, faulty_call_count: 192, source_ref: "preview" },
  { caller_service_id: "shop:frontend", callee_service_id: "shop:catalog", edge_semantics: "observed_call", normal_call_count: 420, faulty_call_count: 410, source_ref: "preview" },
  { caller_service_id: "shop:checkout", callee_service_id: "shop:payment", edge_semantics: "observed_call", normal_call_count: 140, faulty_call_count: 158, source_ref: "preview" },
  { caller_service_id: "shop:checkout", callee_service_id: "shop:cart", edge_semantics: "observed_call", normal_call_count: 165, faulty_call_count: 170, source_ref: "preview" },
  { caller_service_id: "shop:cart", callee_service_id: "shop:redis", edge_semantics: "observed_call", normal_call_count: 310, faulty_call_count: 298, source_ref: "preview" },
  { caller_service_id: "shop:payment", callee_service_id: "shop:postgres", edge_semantics: "observed_call", normal_call_count: 138, faulty_call_count: 151, source_ref: "preview" },
];
const PREVIEW_CANDIDATES: RankedCandidate[] = [
  { rank: 1, service_id: "shop:payment", score: 0.96, score_is_probability: true, model_id: "preview" },
  { rank: 2, service_id: "shop:checkout", score: 0.61, score_is_probability: true, model_id: "preview" },
  { rank: 3, service_id: "shop:frontend", score: 0.28, score_is_probability: true, model_id: "preview" },
];

const PILLARS = [
  {
    href: "/topology",
    title: "Spatial 3D Trace Graph",
    kicker: "OBSERVED CALLS · IS_CAUSAL = FALSE",
    body: "Stratified 3D WebGL call graph with ego-network isolation, animated request pulses, and self-time latency separation.",
    image: "/images/cern-server-aisle.jpg",
    alt: "Rows of server racks inside a large research datacenter hall",
    icon: Network,
  },
  {
    href: "/telemetry",
    title: "Multimodal & Sparse-JSD Gate",
    kicker: "ADR-0010 · ADR-0011 · ADR-0012",
    body: "49.65M Drain3 logs, 110.71M spans, and calibrated abstention that cuts healthy false alarms to 0.56%–4.4%.",
    image: "/images/fiber-optic.jpg",
    alt: "Illuminated fiber optic strand glowing crimson against dark obsidian",
    icon: Cpu,
  },
  {
    href: "/knowledge",
    title: "Evidence-Gated RAG & Postmortems",
    kicker: "HYBRID BM25 + TF-IDF + RRF",
    body: "Redact-on-ingest postmortems with whole-document prompt-injection quarantine and strict line-level citations.",
    image: "/images/ornl-summit.jpg",
    alt: "Summit supercomputer cabinets with dark blue and emerald indicator lights",
    icon: BookOpen,
  },
];

export default function CommandCentrePage() {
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
  const leadInvId = invQ.data?.items[0]?.investigation_id ?? "";
  const heroTopoQ = useQuery({
    queryKey: ["hero-topology", leadInvId],
    queryFn: () =>
      apiFetch<{ is_causal: boolean; edges: DependencyEdge[]; ranked_candidates: RankedCandidate[] }>(
        `/api/v1/investigations/${leadInvId}/topology`,
      ),
    enabled: Boolean(leadInvId),
  });

  const st = statusQ.data;
  const hasLiveTopo = (heroTopoQ.data?.edges?.length ?? 0) > 0;
  const heroEdges = hasLiveTopo ? heroTopoQ.data!.edges : PREVIEW_EDGES;
  const heroCands = hasLiveTopo ? heroTopoQ.data!.ranked_candidates : PREVIEW_CANDIDATES;

  return (
    <div className="max-w-7xl mx-auto space-y-6">
      <RevealBlock>
        <section className="relative overflow-hidden rounded-2xl border border-sky-400/20 ops-glass min-h-[430px] grid lg:grid-cols-12">
          <img
            src="/images/ornl-summit.jpg"
            alt="Oak Ridge Summit supercomputer rack aisle dark backdrop"
            className="absolute inset-0 h-full w-full object-cover opacity-[0.14] brightness-75 contrast-125 saturate-150 pointer-events-none select-none"
          />
          <div className="absolute inset-0 bg-gradient-to-br from-[#050810] via-[#060d1c]/88 to-[#050810]/55 pointer-events-none" />
          <div className="absolute inset-0 ops-grid-backdrop opacity-50 pointer-events-none" />

          <div className="relative z-10 lg:col-span-6 p-6 sm:p-8 lg:p-10 flex flex-col justify-between gap-6">
            <div className="space-y-4">
              <div className="inline-flex items-center gap-2 rounded-full border border-sky-400/35 bg-sky-500/10 px-3 py-1 font-mono text-[11px] text-sky-200">
                <Radar className="h-3.5 w-3.5 text-sky-300" />
                <span>COMMAND CENTRE · 9/9 RCAEVAL SUITES · 735 CASES</span>
              </div>
              <h1 className="font-display text-3xl sm:text-4xl lg:text-[42px] font-semibold tracking-tight leading-[1.08] text-ops-text">
                Evidence-gated <span className="text-sky-300">spatial root-cause</span> intelligence.
              </h1>
              <p className="text-sm sm:text-[15px] text-ops-muted leading-relaxed max-w-xl">
                Interactive 3D microservice call topology fused with calibrated multimodal ML,
                hybrid runbook &amp; postmortem RAG, and claim-level verification — refusing to
                hallucinate when telemetry is healthy or ambiguous.
              </p>
            </div>

            <div className="space-y-4">
              <div className="flex flex-wrap gap-3">
                <SignalLink href="/topology" variant="primary">
                  <Network className="h-4 w-4" />
                  Launch 3D Topology
                  <ArrowRight className="h-3.5 w-3.5" />
                </SignalLink>
                <SignalLink href="/incidents" variant="ghost">
                  Explore Incidents
                </SignalLink>
                <SignalLink href="/evaluation" variant="ghost">
                  Benchmarks
                </SignalLink>
              </div>
              <div className="flex flex-wrap items-center gap-2 font-mono text-[10px] text-ops-muted">
                <span className="inline-flex items-center gap-1 rounded border border-emerald-400/30 bg-emerald-500/10 px-2 py-0.5 text-emerald-200">
                  <ShieldCheck className="h-3 w-3" /> M5C Acc@1: 89.72% (v2)
                </span>
                <span className="rounded border border-sky-400/30 bg-sky-500/10 px-2 py-0.5 text-sky-200">
                  RE2→RE3 FA: 4.4%
                </span>
                <span className="rounded border border-amber-400/30 bg-amber-500/10 px-2 py-0.5 text-amber-200">
                  is_causal = false
                </span>
              </div>
            </div>
          </div>

          <div className="relative z-10 lg:col-span-6 p-3 sm:p-5 flex flex-col justify-center">
            <div className="rounded-xl border border-sky-400/20 bg-[#050810]/70 overflow-hidden shadow-[inset_0_0_48px_rgba(56,189,248,0.08)]">
              <div className="flex items-center justify-between px-3.5 py-2 border-b border-ops-border/70 font-mono text-[10px]">
                <span className="inline-flex items-center gap-1.5 text-sky-200">
                  <Sparkles className="h-3 w-3 text-sky-300" />
                  {hasLiveTopo ? `LIVE TRACE · ${leadInvId}` : "PREVIEW CONSTELLATION (NON-CAUSAL)"}
                </span>
                <Link href="/topology" className="text-sky-300 hover:text-sky-200 hover:underline">
                  Full interactive →
                </Link>
              </div>
              <Topology3DLoader
                edges={heroEdges}
                candidates={heroCands}
                height={330}
                autoRotate
                showLabels={false}
                ariaLabel="Live 3D microservice constellation preview (non-causal)"
              />
            </div>
            <p className="mt-2 px-1 text-[10.5px] font-mono text-ops-muted text-right">
              Drag to orbit · Scroll to zoom · Correlation is not causal certainty
            </p>
          </div>
        </section>
      </RevealBlock>

      <StateBanner loading={statusQ.isLoading} error={statusQ.error} />

      {st && (
        <RevealBlock delay={0.08}>
          <div className="grid grid-cols-2 lg:grid-cols-6 gap-3.5">
            {[
              { label: "Indexed Incidents", num: st.incidents_indexed, accent: "text-sky-300" },
              { label: "Investigations", num: st.investigations_stored, accent: "text-ops-text" },
              { label: "Runbook Chunks", num: st.runbook_chunks, accent: "text-emerald-300" },
              { label: "Postmortem Chunks", num: st.postmortem_chunks ?? 0, accent: "text-amber-300" },
              { label: "Experiments", num: st.experiments_available, accent: "text-violet-300" },
              {
                label: "Remote LLM",
                text: st.remote_llm_enabled ? "ENABLED" : "BLOCKED",
                accent: st.remote_llm_enabled ? "text-amber-300" : "text-emerald-300",
              },
            ].map((k) => (
              <SpotlightCard key={k.label} className="p-4">
                <p className="text-[10.5px] font-mono text-ops-muted uppercase tracking-wider truncate">
                  {k.label}
                </p>
                <p className={`text-2xl font-display font-semibold mt-1.5 ${k.accent}`}>
                  {"num" in k && typeof k.num === "number" ? (
                    <AnimatedCounter value={k.num} />
                  ) : (
                    k.text
                  )}
                </p>
              </SpotlightCard>
            ))}
          </div>
        </RevealBlock>
      )}

      {st && (
        <RevealBlock delay={0.12}>
          <div className="ops-glass rounded-xl px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-xs font-mono">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="h-2 w-2 rounded-full bg-emerald-400 shadow-[0_0_8px_#10b981]" />
              <span className="text-ops-muted">Active ranker:</span>
              <span className="text-sky-200">{st.prod_ranker_version ?? "unsupervised_multimodal_blend_v2_jsd_min10"}</span>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-[10.5px]">
              <span className="rounded border border-ops-border bg-ops-panelAlt px-2 py-0.5 text-ops-muted">
                historical={st.historical_chunks}
              </span>
              <span className="rounded border border-ops-border bg-ops-panelAlt px-2 py-0.5 text-ops-muted">
                auth={st.auth_mode}
              </span>
              <span className="rounded border border-ops-border bg-ops-panelAlt px-2 py-0.5 text-ops-muted">
                role={st.role}
              </span>
            </div>
          </div>
        </RevealBlock>
      )}

      <RevealBlock delay={0.16}>
        <div className="grid md:grid-cols-3 gap-4">
          {PILLARS.map((p) => {
            const Icon = p.icon;
            return (
              <Link key={p.href} href={p.href} className="group block focus:outline-none">
                <SpotlightCard className="h-full overflow-hidden flex flex-col">
                  <div className="relative h-36 overflow-hidden border-b border-ops-border/70">
                    <img
                      src={p.image}
                      alt={p.alt}
                      className="h-full w-full object-cover brightness-75 contrast-110 transition-transform duration-500 ease-out group-hover:scale-105"
                    />
                    <div className="absolute inset-0 bg-gradient-to-t from-[#0b1120] via-[#0b1120]/40 to-transparent" />
                    <div className="absolute top-3 left-3 h-8 w-8 rounded-lg border border-sky-400/35 bg-[#050810]/80 backdrop-blur flex items-center justify-center">
                      <Icon className="h-4 w-4 text-sky-300" />
                    </div>
                  </div>
                  <div className="p-4 flex-1 flex flex-col justify-between gap-3">
                    <div>
                      <p className="font-mono text-[10px] tracking-[0.16em] text-sky-300/90 mb-1">
                        {p.kicker}
                      </p>
                      <h2 className="font-display text-base font-semibold text-ops-text group-hover:text-sky-200 transition-colors">
                        {p.title}
                      </h2>
                      <p className="text-xs text-ops-muted mt-1.5 leading-relaxed">{p.body}</p>
                    </div>
                    <span className="inline-flex items-center gap-1.5 text-xs font-mono text-sky-300 group-hover:translate-x-0.5 transition-transform">
                      Open workspace <ArrowRight className="h-3.5 w-3.5" />
                    </span>
                  </div>
                </SpotlightCard>
              </Link>
            );
          })}
        </div>
      </RevealBlock>

      <RevealBlock delay={0.2}>
        <section className="ops-glass rounded-2xl overflow-hidden">
          <div className="px-5 py-4 border-b border-ops-border/70 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-display text-base font-semibold">Recent Investigations</h2>
              <p className="text-xs text-ops-muted">
                Persisted LangGraph reports with verified evidence provenance.
              </p>
            </div>
            <span className="text-xs text-ops-muted font-mono rounded-full border border-ops-border bg-ops-panel px-2.5 py-0.5">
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
                          className="hover:bg-sky-400/[0.04] transition-colors"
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
