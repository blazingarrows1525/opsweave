"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  ArrowRight,
  Check,
  Copy,
  FileSearch,
  GitBranch,
  Network,
  Radar,
  ShieldCheck,
  Sparkles,
  Terminal,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import {
  AnimatedCounter,
  ParallaxAtlasCard,
  RevealBlock,
  SignalLink,
  SpotlightCard,
  TactileGlassButton,
} from "@/components/motion-ui";
import type { LoomModality, LoomTier } from "@/components/optical-loom-3d";
import { OpticalLoomLoader } from "@/components/optical-loom-loader";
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
  { rank: 1, service_id: "shop:payment", score: 1.0, score_is_probability: false, model_id: "preview" },
  { rank: 2, service_id: "shop:checkout", score: 0.2033, score_is_probability: false, model_id: "preview" },
  { rank: 3, service_id: "shop:frontend", score: 0.008, score_is_probability: false, model_id: "preview" },
];

const TIER_FILTERS: Array<{ id: LoomTier; label: string }> = [
  { id: "all", label: "All Tiers" },
  { id: "callers", label: "Callers" },
  { id: "core", label: "Core" },
  { id: "data", label: "Data" },
];

const MODALITIES: Array<{
  id: Exclude<LoomModality, "all">;
  label: string;
  tag: string;
  stat: string;
  accent: string;
  borderActive: string;
  detail: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  {
    id: "metrics",
    label: "Metrics · CUSUM & EWMA",
    tag: "UNSUPERVISED DRIFT",
    stat: "0.9333 RE2 Acc@1",
    accent: "text-sky-300",
    borderActive: "border-sky-400/55 bg-sky-500/10",
    detail:
      "Sequential CUSUM and EWMA baseline shifts paired with 7-feature baseline/schema k-NN shift detection (0.9721 OOF AUROC) to guard cross-system generalization.",
    icon: Activity,
  },
  {
    id: "logs",
    label: "Logs · Drain3 + Sparse JSD",
    tag: "PROMPT-SAFE PARSING",
    stat: "49.65M Templates",
    accent: "text-violet-300",
    borderActive: "border-violet-400/55 bg-violet-500/10",
    detail:
      "Jensen-Shannon template divergence gated at min10 volume prevents sparse-log saturation, while redact-on-ingest quarantine blocks adversarial log payloads.",
    icon: FileSearch,
  },
  {
    id: "traces",
    label: "Traces · Self-Time Separation",
    tag: "CALL GRAPH GEOMETRY",
    stat: "110.71M Spans",
    accent: "text-emerald-300",
    borderActive: "border-emerald-400/55 bg-emerald-500/10",
    detail:
      "Separates caller duration from downstream stalls across observed microservice edges, exposing cascading bottlenecks without claiming causal proof.",
    icon: GitBranch,
  },
];

const ATLAS_CARDS = [
  {
    href: "/topology",
    indexLabel: "01 / SPATIAL GRAPH",
    kicker: "OBSERVED CALLS · IS_CAUSAL = FALSE",
    title: "3D Observatory & Replay Scrubber",
    stat: "Split 3D + 2D",
    body: "Beveled dark-glass nodes, curved fiber conduits, selective bloom, ego-network isolation, and 0-100% fault propagation replay.",
    imageSrc: "/images/cern-server-aisle.jpg",
    imageAlt: "Rows of server racks inside a large CERN research datacenter hall",
    credit: "Photo: F. Hirzinger / CERN (CC BY-SA 3.0)",
    accentClass: "text-sky-300",
  },
  {
    href: "/evaluation",
    indexLabel: "02 / CALIBRATION",
    kicker: "ADR-0013 · RULE A DUAL GATE",
    title: "Schema k-NN Shift Gating (v0.4.0)",
    stat: "90.56% Acc@1",
    body: "Zero-shot RE3 jumped to 82.22% Acc@1 (+3.33 pts) and 66.67% answered rate at 91.67% precision while holding RE2 placebo alarms at 1.48%.",
    imageSrc: "/images/ornl-summit.jpg",
    imageAlt: "Oak Ridge Summit supercomputer cabinets with dark blue and emerald indicators",
    credit: "Photo: C. Jones / ORNL (CC BY 2.0)",
    accentClass: "text-emerald-300",
  },
  {
    href: "/knowledge",
    indexLabel: "03 / VERIFIED RAG",
    kicker: "DENSE QDRANT + BM25 RRF",
    title: "Zero-Poison Knowledge Retrieval",
    stat: "17/17 Rejected",
    body: "31 runbooks, 20 postmortems, and 360 historical signatures with cosine floor 0.35 rejecting 100% of out-of-scope queries and quarantining 4/4 poison chunks.",
    imageSrc: "/images/fiber-optic.jpg",
    imageAlt: "Coiled translucent optical fiber strand glowing crimson against dark obsidian",
    credit: "Photo: Hustvedt (CC BY-SA 3.0)",
    accentClass: "text-rose-300",
  },
  {
    href: "/models",
    indexLabel: "04 / BENCHMARKS",
    kicker: "36 TRACKED EXPERIMENTS",
    title: "Strict LOFO & Cross-System Audit",
    stat: "94.44% LOFO",
    body: "Full leave-one-fault-out validation across 9/9 RCAEval suites (735 cases) with Wilson CIs, Brier skill 0.8336, and reproducible SHA-256 artifact manifests.",
    imageSrc: "/images/ibm-bluegene.jpg",
    imageAlt: "IBM Blue Gene P supercomputer cabinets with blue edge strips and open blade racks",
    credit: "Photo: Argonne Nat. Lab (CC BY-SA 2.0)",
    accentClass: "text-violet-300",
  },
];

const PIPELINE_STEPS = [
  {
    id: "ingest",
    label: "01 Ingest",
    node: "load_telemetry",
    ms: "0.004 ms",
    status: "OK",
    lines: [
      "$ opsweave investigate DEMO:payment-cpu-001 --readonly",
      "modalities : logs, metrics, traces (untrusted_telemetry -> redacted=true)",
      "metrics.csv#shop:payment  CUSUM=3678.54  EWMA=228.07  sha256:D4CFAF4461B1",
      "logs.jsonl#shop:payment   err_delta=+1.000  injection_hits=0  sha256:4C01BE7B0B03",
      "traces.csv#shop:payment   p95_log_ratio=+1.921  sha256:15F0FB43C6EA",
    ],
  },
  {
    id: "gate",
    label: "02 Shift Gate",
    node: "quality_check",
    ms: "0.006 ms",
    status: "CALIBRATED",
    lines: [
      "gate.model : SchemaKnnShiftGate(k=5, 7 schema features)",
      "gate.ref   : RE2 OOF 270 graphs (threshold_q95=0.655919)",
      "gate.auroc : 0.9721 (RE2 vs RE3, zero fault-label leakage)",
      "gate.flag  : RE2=4.44% | RE3=100.0% (routed away from LR bias)",
    ],
  },
  {
    id: "rank",
    label: "03 M5E Rank",
    node: "root_cause_ranker",
    ms: "0.187 ms",
    status: "RANKED",
    lines: [
      "bundle : M5E_knn_gated_oof_v3_jsd_min10 (OPSWEAVE_MODEL_BUNDLE=auto)",
      "#1 shop:payment   score=1.0000  margin_over_2nd=0.796706",
      "#2 shop:checkout  score=0.2033  (downstream cascade check)",
      "#3 shop:frontend  score=0.0080  (entry caller)",
      "note   : ranking score, is_causal=false (correlation != causation)",
    ],
  },
  {
    id: "retrieve",
    label: "04 Hybrid RAG",
    node: "historical_retrieval",
    ms: "4.910 ms",
    status: "GROUNDED",
    lines: [
      "query   : payment cpu saturation + error spike (required_tag=none)",
      "hit #1  : RE2-SS:re2ss_payment_cpu_2:summary:L1-L1 (rrf=0.0325)",
      "runbook : RB-CPU-001:Symptoms:L7-L9 (approved_runbook)",
      "guard   : poison_doc_retrieved=false | unanswerable_rej=17/17",
    ],
  },
  {
    id: "verify",
    label: "05 Dual Gate",
    node: "evidence_verifier + sufficiency_gate",
    ms: "0.233 ms",
    status: "SUPPORTED_HYPOTHESIS",
    lines: [
      "claims  : 5/5 supported | unresolved=0 | contradicting=0",
      "rule_A  : min_top=0.590887  quiet_thr=0.746517 (ADR-0013)",
      "verdict : SUPPORTED_HYPOTHESIS (read-only next checks emitted)",
      "audit   : remote_llm_enabled=false | deterministic_grounded_v1",
    ],
  },
];

const QUICKSTART_SNIPPET = `git clone https://github.com/blazingarrows1525/opsweave.git
cd opsweave && uv sync --dev
uv run opsweave api --port 8000`;

export default function CommandCentrePage() {
  const [activeTier, setActiveTier] = useState<LoomTier>("all");
  const [activeModality, setActiveModality] = useState<LoomModality>("all");
  const [activeStepIdx, setActiveStepIdx] = useState<number>(0);
  const [copied, setCopied] = useState<boolean>(false);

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
  const currentStep = PIPELINE_STEPS[activeStepIdx] ?? PIPELINE_STEPS[0];

  function copyQuickstart() {
    navigator.clipboard?.writeText(QUICKSTART_SNIPPET).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    }).catch(() => undefined);
  }

  return (
    <div className="max-w-7xl mx-auto space-y-10 pb-10">
      {/* 1. SPLIT CINEMATIC HERO WITH OPTICAL SIGNAL LOOM 3D */}
      <RevealBlock>
        <section className="ops-laser-horizon ops-glass-v2 relative overflow-hidden rounded-3xl border border-white/[0.09] min-h-[500px] grid lg:grid-cols-12 items-stretch">
          <div aria-hidden="true" className="ops-laser-horizon-line top-[52%]" />
          <div
            aria-hidden="true"
            className="absolute -top-24 left-1/4 h-72 w-96 rounded-full bg-blue-600/[0.18] blur-[100px] pointer-events-none"
          />

          <div className="relative z-10 lg:col-span-6 p-6 sm:p-9 lg:p-11 flex flex-col justify-between gap-7">
            <div className="space-y-5">
              <div className="inline-flex flex-wrap items-center gap-2 rounded-full border border-sky-400/30 bg-[#050a14]/85 px-3 py-1 font-mono text-[10.5px] text-sky-200 backdrop-blur">
                <Radar className="h-3.5 w-3.5 text-sky-300" />
                <span>COMMAND CENTRE · v0.5.0 · 9/9 RCAEVAL SUITES · 735 CASES</span>
              </div>

              <h1 className="font-display text-4xl sm:text-5xl lg:text-[52px] font-semibold tracking-[-0.03em] leading-[1.03] text-ops-text">
                Evidence-gated{" "}
                <span className="bg-gradient-to-r from-sky-200 via-sky-400 to-blue-400 bg-clip-text text-transparent">
                  optical root-cause
                </span>{" "}
                intelligence.
              </h1>

              <p className="text-sm sm:text-[15px] text-ops-muted leading-relaxed max-w-lg">
                An open-source, read-only incident observatory uniting a 3D dark-glass microservice
                loom, schema k-NN shift gating, zero-poison hybrid RAG, and claim-level verification
                — refusing to fabricate certainty when telemetry is healthy or ambiguous.
              </p>
            </div>

            <div className="space-y-5">
              <div className="flex flex-wrap gap-2.5">
                <SignalLink href="/topology" variant="primary">
                  <Network className="h-4 w-4" />
                  Launch 3D Observatory
                  <ArrowRight className="h-3.5 w-3.5" />
                </SignalLink>
                <SignalLink href="/investigations/demo-quickstart_csv" variant="ghost">
                  Demo Report
                </SignalLink>
                <SignalLink href="/evaluation" variant="ghost">
                  Benchmarks
                </SignalLink>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 font-mono text-[10.5px]">
                <div className="rounded-lg border border-emerald-400/25 bg-emerald-500/[0.08] px-2.5 py-1.5">
                  <p className="text-emerald-200 font-semibold tabular-nums">90.56%</p>
                  <p className="text-ops-muted text-[9.5px]">Overall Acc@1</p>
                </div>
                <div className="rounded-lg border border-sky-400/25 bg-sky-500/[0.08] px-2.5 py-1.5">
                  <p className="text-sky-200 font-semibold tabular-nums">0.9721</p>
                  <p className="text-ops-muted text-[9.5px]">Shift AUROC</p>
                </div>
                <div className="rounded-lg border border-violet-400/25 bg-violet-500/[0.08] px-2.5 py-1.5">
                  <p className="text-violet-200 font-semibold tabular-nums">17 / 17</p>
                  <p className="text-ops-muted text-[9.5px]">RAG Rejected</p>
                </div>
                <div className="rounded-lg border border-amber-400/25 bg-amber-500/[0.08] px-2.5 py-1.5">
                  <p className="text-amber-200 font-semibold tabular-nums">1.48%</p>
                  <p className="text-ops-muted text-[9.5px]">RE2 Placebo FA</p>
                </div>
              </div>
            </div>
          </div>

          <div className="relative z-10 lg:col-span-6 p-4 sm:p-6 flex flex-col justify-center gap-3">
            <div className="rounded-2xl border border-white/[0.09] bg-[#03050a]/[0.92] overflow-hidden shadow-[0_32px_72px_-24px_rgba(0,0,0,0.95),inset_0_1px_0_rgba(255,255,255,0.07)]">
              <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 border-b border-white/[0.06] font-mono text-[10px]">
                <span className="inline-flex items-center gap-1.5 text-sky-200">
                  <Sparkles className="h-3 w-3 text-sky-300" />
                  {hasLiveTopo ? `OPTICAL LOOM · ${leadInvId}` : "OPTICAL LOOM · PREVIEW"}
                </span>
                <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Optical tier focus">
                  {TIER_FILTERS.map((tf) => (
                    <button
                      key={tf.id}
                      type="button"
                      onClick={() => setActiveTier(tf.id)}
                      className={`px-2 py-0.5 rounded text-[9.5px] font-mono transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 ${
                        activeTier === tf.id
                          ? "bg-sky-400/20 text-sky-100 border border-sky-400/45"
                          : "text-ops-muted border border-transparent hover:text-ops-text hover:bg-white/[0.04]"
                      }`}
                    >
                      {tf.label}
                    </button>
                  ))}
                </div>
              </div>
              <OpticalLoomLoader
                edges={heroEdges}
                candidates={heroCands}
                height={380}
                activeTier={activeTier}
                activeModality={activeModality}
              />
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 px-1 font-mono text-[10px] text-ops-muted">
              <span>Drag to orbit · Hover blades to inspect</span>
              <span className="inline-flex items-center gap-1 text-amber-200/90">
                <ShieldCheck className="h-3 w-3" /> is_causal = false (observed calls)
              </span>
            </div>
          </div>
        </section>
      </RevealBlock>

      {/* 2. LIVE KPI STRIP & ACTIVE RANKER BEACON */}
      <StateBanner loading={statusQ.isLoading} error={statusQ.error} />
      {st && (
        <RevealBlock delay={0.05}>
          <div className="space-y-3">
            <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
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
                  <p className="text-[10px] font-mono text-ops-muted uppercase tracking-wider truncate">
                    {k.label}
                  </p>
                  <p className={`text-2xl font-display font-semibold mt-1.5 ${k.accent}`}>
                    {"num" in k && typeof k.num === "number" ? <AnimatedCounter value={k.num} /> : k.text}
                  </p>
                </SpotlightCard>
              ))}
            </div>

            <div className="ops-glass-v2 rounded-xl px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono">
              <div className="flex flex-wrap items-center gap-2">
                <span className="h-2 w-2 rounded-full bg-emerald-400 shadow-[0_0_10px_#10b981]" />
                <span className="text-ops-muted">Active ranker:</span>
                <span className="text-sky-200 font-medium">
                  {st.prod_ranker_version ?? "M5E_knn_gated_oof_v3_jsd_min10"}
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-[10px]">
                <span className="rounded border border-ops-border bg-[#04070e] px-2 py-0.5 text-ops-muted">
                  historical={st.historical_chunks}
                </span>
                <span className="rounded border border-ops-border bg-[#04070e] px-2 py-0.5 text-ops-muted">
                  auth={st.auth_mode}
                </span>
                <span className="rounded border border-ops-border bg-[#04070e] px-2 py-0.5 text-ops-muted">
                  role={st.role}
                </span>
              </div>
            </div>
          </div>
        </RevealBlock>
      )}

      {/* 3. INTERACTIVE MODALITY LOOM (SYNCED TO 3D CONDUIT ACCENT) */}
      <RevealBlock delay={0.08}>
        <section className="space-y-4">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-sky-300">
                Multimodal Signal Fusion
              </p>
              <h2 className="font-display text-2xl font-semibold tracking-tight mt-1">
                Three telemetry planes, one calibrated verdict.
              </h2>
            </div>
            <TactileGlassButton
              type="button"
              active={activeModality === "all"}
              onClick={() => setActiveModality("all")}
            >
              Reset loom tint
            </TactileGlassButton>
          </div>
          <div className="grid md:grid-cols-3 gap-4">
            {MODALITIES.map((m) => {
              const Icon = m.icon;
              const selected = activeModality === m.id;
              return (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setActiveModality(selected ? "all" : m.id)}
                  className="text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 rounded-2xl"
                >
                  <SpotlightCard
                    className={`h-full p-5 rounded-2xl space-y-3 border ${
                      selected ? m.borderActive : "border-white/[0.09]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="h-9 w-9 rounded-lg border border-white/[0.1] bg-[#04070e] flex items-center justify-center">
                        <Icon className={`h-4 w-4 ${m.accent}`} />
                      </span>
                      <span className={`font-mono text-[10.5px] font-semibold ${m.accent}`}>
                        {m.stat}
                      </span>
                    </div>
                    <div>
                      <p className="font-mono text-[9.5px] uppercase tracking-[0.18em] text-ops-muted">
                        {m.tag}
                      </p>
                      <h3 className="font-display text-base font-semibold text-ops-text mt-1">
                        {m.label}
                      </h3>
                      <p className="text-xs text-ops-muted mt-1.5 leading-relaxed">{m.detail}</p>
                    </div>
                    <p className="font-mono text-[10px] text-ops-muted">
                      {selected ? "Active on 3D Optical Loom above" : "Click to tint 3D fiber conduits"}
                    </p>
                  </SpotlightCard>
                </button>
              );
            })}
          </div>
        </section>
      </RevealBlock>

      {/* 4. CINEMATIC INFRASTRUCTURE PHOTO ATLAS (4 REAL CC PHOTOS + SCROLL PARALLAX) */}
      <RevealBlock delay={0.11}>
        <section className="space-y-4">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-sky-300">
                Engineering Atlas
              </p>
              <h2 className="font-display text-2xl font-semibold tracking-tight mt-1">
                Built on real datacenter telemetry and open benchmarks.
              </h2>
            </div>
            <p className="font-mono text-[10.5px] text-ops-muted">
              Scroll to shift depth · All photos CC-licensed locally
            </p>
          </div>
          <div className="grid md:grid-cols-2 gap-5">
            {ATLAS_CARDS.map((card) => (
              <ParallaxAtlasCard key={card.href} {...card} />
            ))}
          </div>
        </section>
      </RevealBlock>

      {/* 5. INTERACTIVE EVIDENCE-GATED PIPELINE TERMINAL (REAL demo-quickstart_csv TRACE) */}
      <RevealBlock delay={0.14}>
        <section className="ops-glass-v2 rounded-2xl border border-white/[0.09] overflow-hidden">
          <div className="px-5 py-4 border-b border-white/[0.07] flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <Terminal className="h-4 w-4 text-sky-300" />
              <div>
                <h2 className="font-display text-base font-semibold">
                  Evidence-Gated Pipeline Trace
                </h2>
                <p className="text-[11px] font-mono text-ops-muted">
                  Real execution snapshot · demo-quickstart_csv (DEMO:payment-cpu-001)
                </p>
              </div>
            </div>
            <span className="rounded-full border border-emerald-400/30 bg-emerald-500/10 px-2.5 py-0.5 font-mono text-[10px] text-emerald-200">
              {currentStep.status} · {currentStep.ms}
            </span>
          </div>

          <div className="p-5 grid lg:grid-cols-12 gap-5 items-start">
            <div className="lg:col-span-4 flex flex-col gap-1.5" role="tablist" aria-label="Pipeline stages">
              {PIPELINE_STEPS.map((step, idx) => (
                <button
                  key={step.id}
                  role="tab"
                  aria-selected={idx === activeStepIdx}
                  type="button"
                  onClick={() => setActiveStepIdx(idx)}
                  className={`flex items-center justify-between gap-2 rounded-lg px-3.5 py-2.5 text-left font-mono text-xs border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 ${
                    idx === activeStepIdx
                      ? "bg-sky-400/[0.14] border-sky-400/40 text-sky-100"
                      : "bg-[#050912]/70 border-white/[0.06] text-ops-muted hover:text-ops-text hover:border-white/[0.15]"
                  }`}
                >
                  <span>{step.label}</span>
                  <span className="text-[10px] tabular-nums opacity-80">{step.ms}</span>
                </button>
              ))}
            </div>

            <div tabIndex={0} role="region" aria-label="Pipeline stage output" className="lg:col-span-8 rounded-xl border border-white/[0.08] bg-[#03050a] p-4 sm:p-5 font-mono text-xs space-y-2 overflow-x-auto focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400">
              <div className="flex items-center justify-between gap-2 pb-2 mb-2 border-b border-white/[0.06] text-[10px] text-ops-muted">
                <span>node: {currentStep.node}</span>
                <span>read_only=true</span>
              </div>
              {currentStep.lines.map((ln, i) => (
                <p key={i} className="text-slate-200 whitespace-pre-wrap break-words leading-relaxed">
                  <span className="text-sky-300 select-none mr-2">&gt;</span>
                  {ln}
                </p>
              ))}
            </div>
          </div>
        </section>
      </RevealBlock>

      {/* 6. RECENT INVESTIGATIONS TABLE */}
      <RevealBlock delay={0.17}>
        <section className="ops-glass-v2 rounded-2xl overflow-hidden border border-white/[0.09]">
          <div className="px-5 py-4 border-b border-white/[0.07] flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-display text-base font-semibold">Recent Investigations</h2>
              <p className="text-xs text-ops-muted">
                Persisted LangGraph reports with verified SHA-256 evidence provenance.
              </p>
            </div>
            <span className="text-xs text-ops-muted font-mono rounded-full border border-ops-border bg-[#04070e] px-2.5 py-0.5">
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
                  <tbody className="divide-y divide-ops-border/45">
                    {invQ.data.items.map((inv) => {
                      const pct =
                        inv.top_candidate_score !== null
                          ? Math.max(4, Math.min(100, Math.round(inv.top_candidate_score * 100)))
                          : 0;
                      return (
                        <tr key={inv.investigation_id} className="hover:bg-sky-400/[0.04] transition-colors">
                          <td className="py-3 pr-4 font-mono text-xs">
                            <Link
                              href={`/investigations/${inv.investigation_id}`}
                              className="text-sky-300 hover:text-sky-200 hover:underline"
                            >
                              {inv.investigation_id}
                            </Link>
                          </td>
                          <td className="py-3 pr-4 font-mono text-xs text-ops-text">{inv.incident_id}</td>
                          <td className="py-3 pr-4">
                            <StatusBadge status={inv.status} />
                          </td>
                          <td className="py-3 pr-4 font-mono text-xs">{inv.top_candidate_service_id || "—"}</td>
                          <td className="py-3 font-mono text-xs text-right">
                            {inv.top_candidate_score !== null ? (
                              <div className="inline-flex items-center gap-2">
                                <span className="w-16 h-1.5 rounded-full bg-ops-panelAlt overflow-hidden hidden sm:inline-block">
                                  <span
                                    className="block h-full bg-gradient-to-r from-sky-400 to-emerald-400"
                                    style={{ width: `${pct}%` }}
                                  />
                                </span>
                                <span className="tabular-nums">{inv.top_candidate_score.toFixed(4)}</span>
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

      {/* 7. OPEN-SOURCE QUICKSTART & FINAL FOOTER */}
      <RevealBlock delay={0.2}>
        <section className="ops-glass-v2 rounded-2xl border border-white/[0.09] p-6 sm:p-8 grid lg:grid-cols-12 gap-6 items-center">
          <div className="lg:col-span-6 space-y-3">
            <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-emerald-300">
              Open Source · MIT License
            </p>
            <h2 className="font-display text-2xl font-semibold tracking-tight">
              Run the full observatory locally in seconds.
            </h2>
            <p className="text-sm text-ops-muted leading-relaxed">
              CPU-light FastAPI + LangGraph core with zero mandatory cloud keys, optional GPU
              CrossModalGAT training, optional Qdrant dense vector retrieval, and Alertmanager HMAC
              webhook verification.
            </p>
            <div className="flex flex-wrap gap-3 pt-1">
              <SignalLink href="/incidents" variant="primary">
                Try Incident Explorer
                <ArrowRight className="h-3.5 w-3.5" />
              </SignalLink>
              <a
                href="https://github.com/blazingarrows1525/opsweave"
                target="_blank"
                rel="noreferrer"
                className="ops-tactile-btn inline-flex items-center gap-2 rounded-lg border border-ops-border/90 bg-[#080d18] px-4 py-2.5 text-sm text-ops-text hover:border-sky-400/50"
              >
                View on GitHub
              </a>
            </div>
          </div>

          <div className="lg:col-span-6 rounded-xl border border-white/[0.08] bg-[#03050a] overflow-hidden">
            <div className="flex items-center justify-between px-4 py-2 border-b border-white/[0.06] font-mono text-[10px] text-ops-muted">
              <span>Quickstart (uv / Python 3.12+)</span>
              <button
                type="button"
                onClick={copyQuickstart}
                className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-sky-300 hover:bg-sky-400/10 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
              >
                {copied ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
                {copied ? "Copied" : "Copy"}
              </button>
            </div>
            <pre tabIndex={0} aria-label="Quickstart commands" className="p-4 font-mono text-xs text-slate-200 overflow-x-auto leading-relaxed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-sky-400">
              <code>{QUICKSTART_SNIPPET}</code>
            </pre>
          </div>
        </section>
      </RevealBlock>

      <footer className="border-t border-white/[0.06] pt-6 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 text-[11px] font-mono text-ops-muted">
        <p>OpsWeave v0.5.0 · MIT License · Read-only assistant (is_causal = false)</p>
        <p>
          Imagery: ORNL (CC BY 2.0), CERN/F. Hirzinger &amp; Hustvedt (CC BY-SA 3.0), Argonne Lab
          (CC BY-SA 2.0). Full notes in public/images/ATTRIBUTION.md.
        </p>
      </footer>
    </div>
  );
}
