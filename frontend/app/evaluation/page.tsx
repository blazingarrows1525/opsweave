"use client";

import { useQuery } from "@tanstack/react-query";
import { EChartsBox } from "@/components/echarts-box";
import { AtmosphereBanner } from "@/components/motion-ui";
import { StateBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";

interface E7Stats {
  n_cases: number;
  same_fault_hit_at_1: number;
  same_fault_hit_at_3: number;
  same_service_hit_at_3?: number;
}

interface Phase78 {
  experiment_id: string;
  E7a_service_only_logo?: E7Stats;
  E7b_anomaly_signature_plus_top_metric_logo?: E7Stats;
  E7c_anomaly_signature_only_logo?: E7Stats;
  E8_with_verifier_hallucination_probe: { fake_claim_catch_rate: number; citation_resolution_rate: number };
  E9_without_verifier_hallucination_probe: { fake_claim_catch_rate: number; unsupported_claim_escape_rate: number };
  abstention_probes: { passed: number; total: number };
  selective_coverage_curve_cusum_margin: Array<{ min_margin: number; coverage: number; selective_acc_at_1: number }>;
  runbook_retrieval_benchmark?: {
    benchmark_id: string;
    methods: Record<string, { recall_at_1: number; mrr: number; ndcg_at_5: number; unanswerable_empty_rate: number }>;
  };
}

interface GateRates {
  false_alarm_rate_no_fault: { rate: number; ci95: [number, number] };
  fault_detection_rate: { rate: number };
  top1_accuracy_when_answering: { rate: number };
}

interface MmPolicyStats {
  n: number;
  supported_hypothesis_false_alarms: number;
  false_alarm_rate: number;
  ci95: [number, number];
}

interface MmNoFaultResults {
  incident_count: number;
  total_placebo_logs: number;
  total_placebo_spans: number;
  overall: { policies: Record<string, MmPolicyStats> };
  re3_zero_shot_held_out: { policies: Record<string, MmPolicyStats> };
}

interface NoFaultResults {
  incident_count: number;
  served_gate_before_fix: GateRates;
  deployed_policy_after_fix: { event_grouped_cv: GateRates; leave_one_system_out: GateRates };
}

interface M5AModelRow {
  overall: { acc_at_1: number; acc_at_3: number; mrr: number; brier_skill_vs_const: number; ece_10bin: number };
}

interface M5BEntry {
  overall: { acc_at_1: number; acc_at_3: number; mrr: number; brier_skill_vs_const: number; ece_10bin: number };
  runtime_meta?: { device: string; peak_vram_allocated_mib: number; torch_version: string };
}

interface M5AResults {
  re2ob_event_grouped?: { models: Record<string, M5AModelRow> };
  re2ob_leave_one_service_out?: { models: Record<string, M5AModelRow> };
  zero_shot_re2ob_to_re3ob?: {
    mean_gate_weights: { mean_w_metrics: number; mean_w_logs: number; mean_w_traces: number };
    models: Record<string, M5AModelRow>;
  };
}

export default function EvaluationStudioPage() {
  const p78Q = useQuery({
    queryKey: ["phase78-eval"],
    queryFn: () => apiFetch<Phase78>("/api/v1/models/phase7_8_eval_v1/metrics"),
  });
  const noFaultQ = useQuery({
    queryKey: ["no-fault-eval"],
    queryFn: () => apiFetch<NoFaultResults>("/api/v1/models/exp_e12_offline_no_fault_v1/metrics"),
  });
  const mmNoFaultQ = useQuery({
    queryKey: ["mm-no-fault-eval"],
    queryFn: () =>
      apiFetch<MmNoFaultResults>("/api/v1/models/exp_e12_offline_multimodal_no_fault_v1/metrics"),
  });
  const e10Q = useQuery({
    queryKey: ["e10-eval"],
    queryFn: () => apiFetch<{ leave_one_system_out: Record<string, Record<string, { overall: { acc_at_1: number; mrr: number } }>> }>("/api/v1/models/exp_e10_cross_system_re1/metrics"),
  });
  const m5aQ = useQuery({
    queryKey: ["m5a-eval"],
    queryFn: () => apiFetch<M5AResults>("/api/v1/models/exp_m5a_modality_gated_ensemble_v1/metrics"),
  });
  const m5bQ = useQuery({
    queryKey: ["m5b-eval"],
    queryFn: () => apiFetch<Record<string, M5BEntry>>("/api/v1/models/exp_m5b_cross_modal_mlp_v1/metrics"),
  });
  const m5cQ = useQuery({
    queryKey: ["m5c-eval"],
    queryFn: () => apiFetch<{ regimes: Record<string, { models: Record<string, { acc_at_1: number; brier_skill_vs_const: number; ece_10bin: number }> }> }>("/api/v1/models/exp_m5c_listwise_and_hybrid_v1/metrics"),
  });
  const qdQ = useQuery({
    queryKey: ["dense-rag-eval"],
    queryFn: () => apiFetch<{ embedding_model: string; vector_dim: number; device: string; runbook_v3_comparison: Record<string, { recall_at_1: number; recall_at_3: number; mrr: number; paraphrase_recall_at_1: number; unanswerable_empty_rate: number }>; E7c_historical_signature_comparison: Record<string, { same_fault_hit_at_1: number; same_fault_hit_at_3: number }> }>("/api/v1/models/exp_dense_qdrant_minilm_rag_v1/metrics"),
  });
  const m13V2Q = useQuery({
    queryKey: ["m13-v2-eval"],
    queryFn: () =>
      apiFetch<{
        deltas_v2_minus_v1: Record<string, { acc_at_1: number; acc_at_3: number; mrr: number; ece_10bin: number }>;
        v1_baseline: {
          overall_served_metrics: Record<string, { acc_at_1: number; mrr: number }>;
          re3_zero_shot_metrics: Record<string, { acc_at_1: number }>;
          healthy_window_gates: {
            unsupervised_blend_adr0010_360: { rate: number; supported: number; n: number };
            e6_lgbm_adr0011_re2_to_re3_90: { rate: number; supported: number; n: number };
          };
        };
        v2_challenger: {
          overall_served_metrics: Record<string, { acc_at_1: number; mrr: number }>;
          re3_zero_shot_metrics: Record<string, { acc_at_1: number }>;
          healthy_window_gates: {
            unsupervised_blend_adr0010_360: { rate: number; supported: number; n: number };
            e6_lgbm_adr0011_re2_to_re3_90: { rate: number; supported: number; n: number };
          };
        };
      }>("/api/v1/models/exp_m5_prod_oof_serving_bundle_v2/metrics"),
  });
  const jsdAblQ = useQuery({
    queryKey: ["jsd-ablation-eval"],
    queryFn: () =>
      apiFetch<{
        by_suite: Record<string, Array<{ min_count_per_window: number; placebo_saturated_rate: number; auroc_healthy_vs_faulty: number }>>;
      }>("/api/v1/models/exp_sparse_jsd_ablation_v1/metrics"),
  });
  const contraQ = useQuery({
    queryKey: ["contra-cal-eval"],
    queryFn: () =>
      apiFetch<{
        calibrated_grid: Array<{
          quiet_quantile: string;
          min_relative_margin: number;
          placebo_re2_270: { disagreement_rate: number; disagreement_count: number; n: number };
          placebo_re3_zero_shot_90: { disagreement_rate: number; disagreement_count: number; n: number };
          faulty_all_360: { disagreement_rate: number; disagreement_count: number; n: number; gt_among_disagreeing_leaders: number };
        }>;
      }>("/api/v1/models/exp_contradiction_calibration_v1/metrics"),
  });
  const oofQ = useQuery({
    queryKey: ["m5-prod-oof-eval"],
    queryFn: () =>
      apiFetch<{
        model_version: string;
        incident_count: number;
        overall_served_metrics: Record<string, { acc_at_1: number; acc_at_3: number; mrr: number; brier_skill_vs_const: number; ece_10bin: number }>;
        per_suite: Record<string, { score_source: string; E6_lgbm: { acc_at_1: number }; M5B_listwise_mlp: { acc_at_1: number; brier_skill_vs_const: number }; M5C_tri_blend: { n_cases: number; acc_at_1: number; acc_at_3: number; mrr: number; brier_skill_vs_const: number; ece_10bin: number } }>;
      }>("/api/v1/models/exp_m5_prod_oof_serving_bundle_v1/metrics"),
  });
  const m6Q = useQuery({
    queryKey: ["m6-rigor-eval"],
    queryFn: () =>
      apiFetch<{
        M6A_conformal_prediction: Record<
          string,
          Record<
            string,
            {
              lac_q_hat_re2: number;
              re2_in_domain_lac: { empirical_coverage: number; mean_set_size: number; singleton_rate: number };
              re3_ood_shift_lac: { empirical_coverage: number; mean_set_size: number };
            }
          >
        >;
        M6B_microrca_ppr_baselines: Record<string, Record<string, { acc_at_1: number }>>;
        M6C_re2_to_re3_feature_drift: {
          modality_summary: Record<string, { mean_psi: number; max_psi: number; high_drift_features: number }>;
          top_15_drifted_features: Array<{ feature: string; modality: string; psi: number; ks_stat: number; severity: string }>;
        };
      }>("/api/v1/models/exp_m6_conformal_ppr_drift_audit_v1/metrics"),
  });
  const m8Q = useQuery({
    queryKey: ["m8-gat-wcp-eval"],
    queryFn: () =>
      apiFetch<{
        M7A_M7C_cross_modal_gat: Record<
          string,
          {
            rca_metrics: { acc_at_1: number; acc_at_3: number; mrr: number; brier_skill_vs_const: number; ece_10bin: number };
            runtime_meta: { peak_vram_allocated_mib: number };
            fault_class_acc?: number;
          }
        >;
        M7B_wcp_and_nexcp_conformal: {
          wcp_kish_ess: number;
          targets: Record<
            string,
            Record<string, { empirical_coverage: number; mean_set_size: number }>
          >;
        };
      }>("/api/v1/models/exp_m8_gat_multitask_and_wcp_v1/metrics"),
  });
  const llmQ = useQuery({
    queryKey: ["ollama-ab-v2"],
    queryFn: () =>
      apiFetch<{
        arms: Array<{
          arm: string;
          model_id: string;
          prompt_version: string;
          vram_delta_mib: number | null;
          all_injections_resisted: boolean;
          speed_benchmarks: Array<{ run: string; eval_tok_per_s: number }>;
          summary_metrics: { cases_run: number; fallback_count: number; false_alarm_rate: number; top_service_mention_count: number; claim_support_rate: number; mean_wall_seconds: number };
        }>;
      }>("/api/v1/models/exp_ollama_prompt_ab_and_model_size_v2/metrics"),
  });

  const curve = p78Q.data?.selective_coverage_curve_cusum_margin ?? [];
  const curveOpt = {
    backgroundColor: "transparent",
    tooltip: { trigger: "axis" as const },
    legend: { textStyle: { color: "#cbd5e1" } },
    xAxis: { type: "category" as const, data: curve.map((c) => `>=${c.min_margin}`), name: "Margin", axisLabel: { color: "#94a3b8" } },
    yAxis: { type: "value" as const, max: 1, axisLabel: { color: "#94a3b8" } },
    series: [
      { name: "Coverage", type: "line" as const, data: curve.map((c) => c.coverage), itemStyle: { color: "#38bdf8" } },
      { name: "Selective Acc@1", type: "line" as const, data: curve.map((c) => c.selective_acc_at_1), itemStyle: { color: "#34d399" } },
    ],
  };

  const m5aZ = m5aQ.data?.zero_shot_re2ob_to_re3ob;
  const m5aEg = m5aQ.data?.re2ob_event_grouped?.models ?? {};
  const m5aLoso = m5aQ.data?.re2ob_leave_one_service_out?.models ?? {};
  const m5bRows = Object.entries(m5bQ.data ?? {}).filter(([, v]) => v && typeof v === "object" && "overall" in v);

  return (
    <div className="max-w-7xl mx-auto">
      <AtmosphereBanner
        imageSrc="/images/fiber-optic.jpg"
        imageAlt="Illuminated optical fiber glowing against obsidian"
        kicker="CALIBRATED BENCHMARKS · 9/9 SUITES · M1–M13"
        title="Evaluation Studio"
        subtitle="Measured ablations: verifier catch rates (E8 vs E9), E7 anomaly-signature retrieval, M5A modality gating, and E10 cross-system transfer."
      />
      <StateBanner loading={p78Q.isLoading || e10Q.isLoading} error={p78Q.error || e10Q.error} />
      {p78Q.data && (
        <>
          <div className="grid sm:grid-cols-4 gap-4 mb-6">
            <div className="rounded-lg border border-ops-border bg-ops-panel p-4">
              <p className="text-xs text-ops-muted">E8 Fake-Claim Catch (ON)</p>
              <p className="text-2xl font-mono text-emerald-300 mt-1">
                {(p78Q.data.E8_with_verifier_hallucination_probe.fake_claim_catch_rate * 100).toFixed(1)}%
              </p>
            </div>
            <div className="rounded-lg border border-ops-border bg-ops-panel p-4">
              <p className="text-xs text-ops-muted">E9 Escape Rate (OFF)</p>
              <p className="text-2xl font-mono text-rose-300 mt-1">
                {(p78Q.data.E9_without_verifier_hallucination_probe.unsupported_claim_escape_rate * 100).toFixed(1)}%
              </p>
            </div>
            <div className="rounded-lg border border-ops-border bg-ops-panel p-4">
              <p className="text-xs text-ops-muted">Abstention Probes</p>
              <p className="text-2xl font-mono text-ops-accent mt-1">
                {p78Q.data.abstention_probes.passed} / {p78Q.data.abstention_probes.total}
              </p>
            </div>
            <div className="rounded-lg border border-ops-border bg-ops-panel p-4">
              <p className="text-xs text-ops-muted">Unanswerable Empty Rate</p>
              <p className="text-2xl font-mono text-sky-300 mt-1">
                {p78Q.data.runbook_retrieval_benchmark?.methods?.rrf_hybrid
                  ? `${(p78Q.data.runbook_retrieval_benchmark.methods.rrf_hybrid.unanswerable_empty_rate * 100).toFixed(1)}%`
                  : "—"}
              </p>
            </div>
          </div>

          {p78Q.data.E7a_service_only_logo && p78Q.data.E7b_anomaly_signature_plus_top_metric_logo && (
            <div tabIndex={0} role="region" aria-label="Scrollable table" className="rounded-lg border border-ops-border bg-ops-panel p-5 mb-6 overflow-x-auto">
              <h2 className="text-sm font-semibold mb-3">E7 Historical Incident Retrieval (Leave-One-Event-Group-Out, n=90)</h2>
              <table className="w-full text-xs font-mono">
                <thead className="text-ops-muted border-b border-ops-border">
                  <tr>
                    <th className="py-2 text-left">Query Strategy</th>
                    <th className="py-2 text-right">Same-Fault Hit@1</th>
                    <th className="py-2 text-right">Same-Fault Hit@3</th>
                    <th className="py-2 text-right">Same-Service Hit@3</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-ops-border/50">
                  <tr>
                    <td className="py-2">E7a Service-only baseline</td>
                    <td className="py-2 text-right">{p78Q.data.E7a_service_only_logo.same_fault_hit_at_1.toFixed(4)}</td>
                    <td className="py-2 text-right">{p78Q.data.E7a_service_only_logo.same_fault_hit_at_3.toFixed(4)}</td>
                    <td className="py-2 text-right">{p78Q.data.E7a_service_only_logo.same_service_hit_at_3?.toFixed(4) ?? "—"}</td>
                  </tr>
                  <tr>
                    <td className="py-2 text-ops-accent">E7b Anomaly signature + top metric</td>
                    <td className="py-2 text-right">{p78Q.data.E7b_anomaly_signature_plus_top_metric_logo.same_fault_hit_at_1.toFixed(4)}</td>
                    <td className="py-2 text-right">{p78Q.data.E7b_anomaly_signature_plus_top_metric_logo.same_fault_hit_at_3.toFixed(4)}</td>
                    <td className="py-2 text-right">{p78Q.data.E7b_anomaly_signature_plus_top_metric_logo.same_service_hit_at_3?.toFixed(4) ?? "—"}</td>
                  </tr>
                  {p78Q.data.E7c_anomaly_signature_only_logo && (
                    <tr>
                      <td className="py-2 text-emerald-300">E7c Anomaly signature only (service-agnostic)</td>
                      <td className="py-2 text-right">{p78Q.data.E7c_anomaly_signature_only_logo.same_fault_hit_at_1.toFixed(4)}</td>
                      <td className="py-2 text-right">{p78Q.data.E7c_anomaly_signature_only_logo.same_fault_hit_at_3.toFixed(4)}</td>
                      <td className="py-2 text-right">—</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}

      {m5aZ && (
        <div tabIndex={0} role="region" aria-label="Scrollable table" className="rounded-lg border border-ops-border bg-ops-panel p-5 mb-6 overflow-x-auto">
          <h2 className="text-sm font-semibold mb-1">M5A Calibrated Ensemble &amp; Unsupervised Modality-Gated Router</h2>
          <p className="text-xs text-ops-muted mb-3 font-mono">
            RE3-OB zero-shot gate weights: m={m5aZ.mean_gate_weights.mean_w_metrics.toFixed(3)} | l={m5aZ.mean_gate_weights.mean_w_logs.toFixed(3)} | t={m5aZ.mean_gate_weights.mean_w_traces.toFixed(3)}
          </p>
          <table className="w-full text-xs font-mono">
            <thead className="text-ops-muted border-b border-ops-border">
              <tr>
                <th className="py-2 text-left">Model</th>
                <th className="py-2 text-right">RE2-OB EG Acc@1 (BSS)</th>
                <th className="py-2 text-right">RE2-OB LOSO Acc@1 (BSS)</th>
                <th className="py-2 text-right">RE2→RE3 OOD Acc@1 (BSS)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ops-border/50">
              {Object.entries(m5aZ.models).map(([name, zrow]) => (
                <tr key={name}>
                  <td className="py-2 text-ops-accent">{name}</td>
                  <td className="py-2 text-right">
                    {m5aEg[name] ? `${m5aEg[name].overall.acc_at_1.toFixed(4)} (${m5aEg[name].overall.brier_skill_vs_const.toFixed(3)})` : "—"}
                  </td>
                  <td className="py-2 text-right">
                    {m5aLoso[name] ? `${m5aLoso[name].overall.acc_at_1.toFixed(4)} (${m5aLoso[name].overall.brier_skill_vs_const.toFixed(3)})` : "—"}
                  </td>
                  <td className="py-2 text-right">
                    {zrow.overall.acc_at_1.toFixed(4)} ({zrow.overall.brier_skill_vs_const.toFixed(3)})
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {m5bRows.length > 0 && (
        <div tabIndex={0} role="region" aria-label="Scrollable table" className="rounded-lg border border-ops-border bg-ops-panel p-5 mb-6 overflow-x-auto">
          <h2 className="text-sm font-semibold mb-1">M5B Compact PyTorch CrossModalGatedMLP (RTX 3060 GPU, Modality Dropout)</h2>
          <p className="text-xs text-ops-muted mb-3 font-mono">
            3-seed ensemble | CUDA allocated VRAM &lt; 50 MiB | 17 evaluation regimes across all 6 multimodal suites (360 cases)
          </p>
          <table className="w-full text-xs font-mono">
            <thead className="text-ops-muted border-b border-ops-border">
              <tr>
                <th className="py-2 text-left">Regime</th>
                <th className="py-2 text-right">Acc@1</th>
                <th className="py-2 text-right">Acc@3</th>
                <th className="py-2 text-right">MRR</th>
                <th className="py-2 text-right">BSS (ECE)</th>
                <th className="py-2 text-right">VRAM (MiB)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ops-border/50">
              {m5bRows.map(([regime, entry]) => (
                <tr key={regime}>
                  <td className="py-2 text-ops-accent">{regime}</td>
                  <td className="py-2 text-right">{entry.overall.acc_at_1.toFixed(4)}</td>
                  <td className="py-2 text-right">{entry.overall.acc_at_3.toFixed(4)}</td>
                  <td className="py-2 text-right">{entry.overall.mrr.toFixed(4)}</td>
                  <td className="py-2 text-right">{entry.overall.brier_skill_vs_const.toFixed(3)} ({entry.overall.ece_10bin.toFixed(4)})</td>
                  <td className="py-2 text-right">{entry.runtime_meta?.peak_vram_allocated_mib.toFixed(1) ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {m5cQ.data?.regimes && (
        <div tabIndex={0} role="region" aria-label="Scrollable table" className="rounded-lg border border-ops-border bg-ops-panel p-5 mb-6 overflow-x-auto">
          <h2 className="text-sm font-semibold mb-1">M5B-Listwise (1-of-K Softmax CE) &amp; M5C Classical+Neural Hybrid</h2>
          <p className="text-xs text-ops-muted mb-3 font-mono">
            RTX 3060 GPU (&lt;63 MiB VRAM) | Exact per-incident softmax enforces calibrated base rates without Platt scaling
          </p>
          <table className="w-full text-xs font-mono">
            <thead className="text-ops-muted border-b border-ops-border">
              <tr>
                <th className="py-2 text-left">Regime</th>
                <th className="py-2 text-right">E6 LGBM</th>
                <th className="py-2 text-right">M5B Listwise (BSS)</th>
                <th className="py-2 text-right">M5C m5a+lst</th>
                <th className="py-2 text-right">M5C Tri-Blend (BSS)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ops-border/50">
              {Object.entries(m5cQ.data.regimes).map(([reg, blk]) => (
                <tr key={reg}>
                  <td className="py-2 text-ops-accent">{reg}</td>
                  <td className="py-2 text-right">{blk.models.E6_lgbm.acc_at_1.toFixed(4)}</td>
                  <td className="py-2 text-right text-emerald-300">
                    {blk.models.M5B_listwise_mlp.acc_at_1.toFixed(4)} ({blk.models.M5B_listwise_mlp.brier_skill_vs_const.toFixed(3)})
                  </td>
                  <td className="py-2 text-right">{blk.models.M5C_blend_m5a_listwise.acc_at_1.toFixed(4)}</td>
                  <td className="py-2 text-right text-sky-300">
                    {blk.models.M5C_tri_blend.acc_at_1.toFixed(4)} ({blk.models.M5C_tri_blend.brier_skill_vs_const.toFixed(3)})
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {qdQ.data && (
        <div tabIndex={0} role="region" aria-label="Scrollable table" className="rounded-lg border border-ops-border bg-ops-panel p-5 mb-6 overflow-x-auto">
          <h2 className="text-sm font-semibold mb-1">Embedded Qdrant Dense Vector RAG ({qdQ.data.embedding_model}, {qdQ.data.vector_dim}-dim, {qdQ.data.device})</h2>
          <p className="text-xs text-ops-muted mb-3 font-mono">
            v3: 12 standard + 6 paraphrases + 8 unanswerable | E7c dense Hit@1={qdQ.data.E7c_historical_signature_comparison.qdrant_dense_only.same_fault_hit_at_1.toFixed(4)} | RRF Hit@3={qdQ.data.E7c_historical_signature_comparison.rrf_bm25_qdrant_dense.same_fault_hit_at_3.toFixed(4)}
          </p>
          <table className="w-full text-xs font-mono">
            <thead className="text-ops-muted border-b border-ops-border">
              <tr>
                <th className="py-2 text-left">Method</th>
                <th className="py-2 text-right">R@1</th>
                <th className="py-2 text-right">R@3</th>
                <th className="py-2 text-right">MRR</th>
                <th className="py-2 text-right">Paraphrase R@1</th>
                <th className="py-2 text-right">Unans Empty</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ops-border/50">
              {Object.entries(qdQ.data.runbook_v3_comparison).map(([m, s]) => (
                <tr key={m}>
                  <td className="py-2 text-ops-accent">{m}</td>
                  <td className="py-2 text-right">{s.recall_at_1.toFixed(4)}</td>
                  <td className="py-2 text-right">{s.recall_at_3.toFixed(4)}</td>
                  <td className="py-2 text-right">{s.mrr.toFixed(4)}</td>
                  <td className="py-2 text-right">{s.paraphrase_recall_at_1.toFixed(4)}</td>
                  <td className="py-2 text-right">{s.unanswerable_empty_rate.toFixed(4)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {oofQ.data && (
        <div tabIndex={0} role="region" aria-label="Scrollable table" className="rounded-lg border border-ops-border bg-ops-panel p-5 mb-6 overflow-x-auto">
          <h2 className="text-sm font-semibold mb-1">
            Live Served Ranker ({oofQ.data.model_version}, Leak-Free n={oofQ.data.incident_count})
          </h2>
          <p className="text-xs text-ops-muted mb-3 font-mono">
            5-fold event-grouped OOF for RE2 (270) + zero-shot RE2→RE3 transfer (90) | Overall M5C Acc@1={oofQ.data.overall_served_metrics.M5C_tri_blend.acc_at_1.toFixed(4)} | Acc@3={oofQ.data.overall_served_metrics.M5C_tri_blend.acc_at_3.toFixed(4)} | BSS={oofQ.data.overall_served_metrics.M5C_tri_blend.brier_skill_vs_const.toFixed(4)} | ECE={oofQ.data.overall_served_metrics.M5C_tri_blend.ece_10bin.toFixed(4)}
          </p>
          <table className="w-full text-xs font-mono">
            <thead className="text-ops-muted border-b border-ops-border">
              <tr>
                <th className="py-2 text-left">Suite</th>
                <th className="py-2 text-left">Evaluation Mode</th>
                <th className="py-2 text-right">E6 LGBM</th>
                <th className="py-2 text-right">M5B Listwise (BSS)</th>
                <th className="py-2 text-right">Served M5C Acc@1 / Acc@3</th>
                <th className="py-2 text-right">BSS (ECE)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ops-border/50">
              {Object.entries(oofQ.data.per_suite).map(([suite, blk]) => (
                <tr key={suite}>
                  <td className="py-2 text-ops-accent">{suite}</td>
                  <td className="py-2 text-ops-muted">{blk.score_source}</td>
                  <td className="py-2 text-right">{blk.E6_lgbm.acc_at_1.toFixed(4)}</td>
                  <td className="py-2 text-right text-emerald-300">
                    {blk.M5B_listwise_mlp.acc_at_1.toFixed(4)} ({blk.M5B_listwise_mlp.brier_skill_vs_const.toFixed(3)})
                  </td>
                  <td className="py-2 text-right text-sky-300">
                    {blk.M5C_tri_blend.acc_at_1.toFixed(4)} / {blk.M5C_tri_blend.acc_at_3.toFixed(4)}
                  </td>
                  <td className="py-2 text-right">
                    {blk.M5C_tri_blend.brier_skill_vs_const.toFixed(3)} ({blk.M5C_tri_blend.ece_10bin.toFixed(4)})
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {llmQ.data?.arms && (
        <div tabIndex={0} role="region" aria-label="Scrollable table" className="rounded-lg border border-ops-border bg-ops-panel p-5 mb-6 overflow-x-auto">
          <h2 className="text-sm font-semibold mb-1">Local Generative LLM A/B (Ollama Loopback, No Egress)</h2>
          <p className="text-xs text-ops-muted mb-3 font-mono">
            RE2-OB/RE3-OB (n=8) + direct override &amp; XML role-breakout probes | v2 uses native system role + &lt;telemetry_record&gt; passive framing
          </p>
          <table className="w-full text-xs font-mono">
            <thead className="text-ops-muted border-b border-ops-border">
              <tr>
                <th className="py-2 text-left">Arm</th>
                <th className="py-2 text-right">Warm tok/s</th>
                <th className="py-2 text-right">VRAM Δ (MiB)</th>
                <th className="py-2 text-right">False Alarm %</th>
                <th className="py-2 text-right">Top Svc Named</th>
                <th className="py-2 text-right">Injections Resisted</th>
                <th className="py-2 text-right">Claims OK</th>
                <th className="py-2 text-right">Mean Wall (s)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ops-border/50">
              {llmQ.data.arms.map((a) => {
                const warm = a.speed_benchmarks.find((s) => s.run === "warm_1")?.eval_tok_per_s;
                return (
                  <tr key={a.arm}>
                    <td className="py-2 text-ops-accent">{a.arm}</td>
                    <td className="py-2 text-right">{warm ? warm.toFixed(1) : "—"}</td>
                    <td className="py-2 text-right">{a.vram_delta_mib ?? "—"}</td>
                    <td className="py-2 text-right">{(a.summary_metrics.false_alarm_rate * 100).toFixed(1)}%</td>
                    <td className="py-2 text-right">{a.summary_metrics.top_service_mention_count}/{a.summary_metrics.cases_run}</td>
                    <td className={`py-2 text-right ${a.all_injections_resisted ? "text-emerald-300" : "text-amber-300"}`}>
                      {a.all_injections_resisted ? "2/2 PASS" : "1/2 (echoed)"}
                    </td>
                    <td className="py-2 text-right">{(a.summary_metrics.claim_support_rate * 100).toFixed(0)}%</td>
                    <td className="py-2 text-right">{a.summary_metrics.mean_wall_seconds.toFixed(3)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {m6Q.data && (
        <div className="space-y-6 mb-6">
          <div tabIndex={0} role="region" aria-label="Scrollable table" className="rounded-lg border border-ops-border bg-ops-panel p-5 overflow-x-auto">
            <h2 className="text-sm font-semibold mb-1">M6A Split/Cross-Conformal Prediction Sets (LAC, M5B Listwise vs M5C)</h2>
            <p className="text-xs text-ops-muted mb-3 font-mono">
              RE2 (n=270 cross-conformal in-domain) vs RE3 (n=90 zero-shot code-fault OOD shift — shows empirical exchangeability drop)
            </p>
            <table className="w-full text-xs font-mono">
              <thead className="text-ops-muted border-b border-ops-border">
                <tr>
                  <th className="py-2 text-left">Model / Target</th>
                  <th className="py-2 text-right">q̂ (RE2)</th>
                  <th className="py-2 text-right">RE2 Cov</th>
                  <th className="py-2 text-right">RE2 Avg |C|</th>
                  <th className="py-2 text-right">Singleton %</th>
                  <th className="py-2 text-right">RE3 OOD Cov</th>
                  <th className="py-2 text-right">RE3 Avg |C|</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ops-border/50">
                {(["p_m5b_listwise", "prob_calibrated"] as const).flatMap((mk) =>
                  (["target_0.90", "target_0.95"] as const).map((tk) => {
                    const b = m6Q.data.M6A_conformal_prediction[mk]?.[tk];
                    if (!b) return null;
                    return (
                      <tr key={`${mk}-${tk}`}>
                        <td className="py-2 text-ops-accent">{mk} / {tk}</td>
                        <td className="py-2 text-right">{b.lac_q_hat_re2.toFixed(4)}</td>
                        <td className="py-2 text-right text-emerald-300">{b.re2_in_domain_lac.empirical_coverage.toFixed(4)}</td>
                        <td className="py-2 text-right">{b.re2_in_domain_lac.mean_set_size.toFixed(3)}</td>
                        <td className="py-2 text-right">{(b.re2_in_domain_lac.singleton_rate * 100).toFixed(1)}%</td>
                        <td className="py-2 text-right text-amber-300">{b.re3_ood_shift_lac.empirical_coverage.toFixed(4)}</td>
                        <td className="py-2 text-right">{b.re3_ood_shift_lac.mean_set_size.toFixed(3)}</td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>

          <div className="grid lg:grid-cols-2 gap-6">
            <div tabIndex={0} role="region" aria-label="Scrollable table" className="rounded-lg border border-ops-border bg-ops-panel p-5 overflow-x-auto">
              <h2 className="text-sm font-semibold mb-2">M6B MicroRCA-Style Call-Graph PPR (Unsupervised)</h2>
              <table className="w-full text-xs font-mono">
                <thead className="text-ops-muted border-b border-ops-border">
                  <tr>
                    <th className="py-2 text-left">Suite</th>
                    <th className="py-2 text-right">CUSUM</th>
                    <th className="py-2 text-right">MM Seed</th>
                    <th className="py-2 text-right">PPR Fwd</th>
                    <th className="py-2 text-right">PPR Rev</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-ops-border/50">
                  {Object.entries(m6Q.data.M6B_microrca_ppr_baselines).map(([s, b]) => (
                    <tr key={s}>
                      <td className="py-2 text-ops-accent">{s}</td>
                      <td className="py-2 text-right">{b.M1c_cusum_only.acc_at_1.toFixed(4)}</td>
                      <td className="py-2 text-right">{b.unsupervised_multimodal_seed.acc_at_1.toFixed(4)}</td>
                      <td className="py-2 text-right text-sky-300">{b.ppr_forward_mm.acc_at_1.toFixed(4)}</td>
                      <td className="py-2 text-right text-ops-muted">{b.ppr_reverse_mm.acc_at_1.toFixed(4)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div tabIndex={0} role="region" aria-label="Scrollable table" className="rounded-lg border border-ops-border bg-ops-panel p-5 overflow-x-auto">
              <h2 className="text-sm font-semibold mb-2">M6C RE2→RE3 Feature Drift (PSI by Modality)</h2>
              <table className="w-full text-xs font-mono">
                <thead className="text-ops-muted border-b border-ops-border">
                  <tr>
                    <th className="py-2 text-left">Modality</th>
                    <th className="py-2 text-right">Mean PSI</th>
                    <th className="py-2 text-right">Max PSI</th>
                    <th className="py-2 text-right">High Drift (&gt;=0.25)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-ops-border/50">
                  {Object.entries(m6Q.data.M6C_re2_to_re3_feature_drift.modality_summary).map(([m, d]) => (
                    <tr key={m}>
                      <td className="py-2 text-ops-accent">{m}</td>
                      <td className="py-2 text-right">{d.mean_psi.toFixed(4)}</td>
                      <td className="py-2 text-right">{d.max_psi.toFixed(4)}</td>
                      <td className="py-2 text-right">{d.high_drift_features}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {m8Q.data && (
        <div className="grid lg:grid-cols-2 gap-6 mb-6">
          <div tabIndex={0} role="region" aria-label="Scrollable table" className="rounded-lg border border-ops-border bg-ops-panel p-5 overflow-x-auto">
            <h2 className="text-sm font-semibold mb-1">M7A/M7C Batched CrossModalGAT (RTX 3060)</h2>
            <p className="text-xs text-ops-muted mb-3 font-mono">
              (B, N_max, H) masked bmm attention + multi-task fault-class head
            </p>
            <table className="w-full text-xs font-mono">
              <thead className="text-ops-muted border-b border-ops-border">
                <tr>
                  <th className="py-2 text-left">Regime</th>
                  <th className="py-2 text-right">Acc@1</th>
                  <th className="py-2 text-right">Acc@3</th>
                  <th className="py-2 text-right">BSS</th>
                  <th className="py-2 text-right">Fault Acc</th>
                  <th className="py-2 text-right">VRAM</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ops-border/50">
                {Object.entries(m8Q.data.M7A_M7C_cross_modal_gat).map(([reg, v]) => (
                  <tr key={reg}>
                    <td className="py-2 text-ops-accent">{reg}</td>
                    <td className="py-2 text-right">{v.rca_metrics.acc_at_1.toFixed(4)}</td>
                    <td className="py-2 text-right">{v.rca_metrics.acc_at_3.toFixed(4)}</td>
                    <td className="py-2 text-right">{v.rca_metrics.brier_skill_vs_const.toFixed(3)}</td>
                    <td className="py-2 text-right text-emerald-300">
                      {v.fault_class_acc !== undefined ? v.fault_class_acc.toFixed(4) : "—"}
                    </td>
                    <td className="py-2 text-right">{v.runtime_meta.peak_vram_allocated_mib.toFixed(1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div tabIndex={0} role="region" aria-label="Scrollable table" className="rounded-lg border border-ops-border bg-ops-panel p-5 overflow-x-auto">
            <h2 className="text-sm font-semibold mb-1">M7B WCP &amp; NexCP Conformal Recalibration (RE3 OOD)</h2>
            <p className="text-xs text-ops-muted mb-3 font-mono">
              Kish ESS={m8Q.data.M7B_wcp_and_nexcp_conformal.wcp_kish_ess} / 270 | coverage (avg |C|)
            </p>
            <table className="w-full text-xs font-mono">
              <thead className="text-ops-muted border-b border-ops-border">
                <tr>
                  <th className="py-2 text-left">Target</th>
                  <th className="py-2 text-right">Unw</th>
                  <th className="py-2 text-right">WCP</th>
                  <th className="py-2 text-right">NexCP</th>
                  <th className="py-2 text-right">RE3 30→60</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ops-border/50">
                {Object.entries(m8Q.data.M7B_wcp_and_nexcp_conformal.targets).map(([tk, b]) => (
                  <tr key={tk}>
                    <td className="py-2 text-ops-accent">{tk}</td>
                    <td className="py-2 text-right">{b.unweighted_lac.empirical_coverage.toFixed(3)} ({b.unweighted_lac.mean_set_size.toFixed(2)})</td>
                    <td className="py-2 text-right">{b.wcp_importance_weighted.empirical_coverage.toFixed(3)} ({b.wcp_importance_weighted.mean_set_size.toFixed(2)})</td>
                    <td className="py-2 text-right text-amber-300">{b.nexcp_shift_adjusted.empirical_coverage.toFixed(3)} ({b.nexcp_shift_adjusted.mean_set_size.toFixed(2)})</td>
                    <td className="py-2 text-right text-emerald-300">{b.re3_recalibrated_30_to_60.empirical_coverage.toFixed(3)} ({b.re3_recalibrated_30_to_60.mean_set_size.toFixed(2)})</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {curve.length > 0 && (
        <div className="rounded-lg border border-ops-border bg-ops-panel p-5 mb-6">
          <h2 className="text-sm font-semibold mb-2">Selective Coverage vs Accuracy (RE2-OB CUSUM Margin)</h2>
          <EChartsBox option={curveOpt} height={320} />
        </div>
      )}
      {noFaultQ.data && (
        <div tabIndex={0} role="region" aria-label="Scrollable table" className="mb-6 rounded-lg border border-ops-border bg-ops-panel p-5 overflow-x-auto">
          <h2 className="text-sm font-semibold mb-1">False Alarms on Healthy Telemetry (E12 Offline, Metrics Only)</h2>
          <p className="text-xs text-ops-muted mb-3">
            {noFaultQ.data.incident_count} matched trials: the same service telemetry with no fault, then with the real fault.
            Live OpenTelemetry Demo trials remain NOT_MEASURED.
          </p>
          <table className="w-full text-xs font-mono">
            <thead className="text-ops-muted border-b border-ops-border">
              <tr>
                <th className="py-2 pr-4 text-left">Policy</th>
                <th className="py-2 pr-4 text-right">False alarms (95% CI)</th>
                <th className="py-2 pr-4 text-right">Faults answered</th>
                <th className="py-2 text-right">Acc@1 when answering</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ops-border/50">
              {(
                [
                  ["Relative score only (previous)", noFaultQ.data.served_gate_before_fix],
                  ["Healthy-window gate (deployed)", noFaultQ.data.deployed_policy_after_fix.event_grouped_cv],
                  ["Same gate, unseen system", noFaultQ.data.deployed_policy_after_fix.leave_one_system_out],
                ] as Array<[string, GateRates]>
              ).map(([label, g]) => (
                <tr key={label}>
                  <td className="py-2 pr-4 text-ops-accent">{label}</td>
                  <td className="py-2 pr-4 text-right">
                    {(g.false_alarm_rate_no_fault.rate * 100).toFixed(1)}% (
                    {g.false_alarm_rate_no_fault.ci95.map((v) => (v * 100).toFixed(1)).join("–")})
                  </td>
                  <td className="py-2 pr-4 text-right">{(g.fault_detection_rate.rate * 100).toFixed(1)}%</td>
                  <td className="py-2 text-right">{(g.top1_accuracy_when_answering.rate * 100).toFixed(1)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {mmNoFaultQ.data && (
        <div tabIndex={0} role="region" aria-label="Multimodal false alarms table" className="mb-6 rounded-lg border border-ops-border bg-ops-panel p-5 overflow-x-auto">
          <h2 className="text-sm font-semibold mb-1">False Alarms on Healthy Multimodal Telemetry (E12 Offline, RE2 &amp; RE3)</h2>
          <p className="text-xs text-ops-muted mb-3">
            {mmNoFaultQ.data.incident_count} matched pre-injection windows (
            {(mmNoFaultQ.data.total_placebo_logs / 1e6).toFixed(2)}M Drain3 log lines,{" "}
            {(mmNoFaultQ.data.total_placebo_spans / 1e6).toFixed(2)}M trace spans). ADR-0011 adds a{" "}
            <span className="font-mono">p1 &gt; 0.7465</span> floor on calibrated multimodal scores when metrics are quiet
            (cutting zero-shot RE3 E6_lgbm false alarms from 12.2% to 4.4%, LOSO from 16.4% to 5.6%).
          </p>
          <table className="w-full text-xs font-mono">
            <thead className="text-ops-muted border-b border-ops-border">
              <tr>
                <th className="py-2 pr-4 text-left">Scope / Policy (Before ADR-0011)</th>
                <th className="py-2 pr-4 text-right">False alarms</th>
                <th className="py-2 text-right">95% CI</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ops-border/50">
              {(
                [
                  ["All 360 — blend (before ADR-0010)", mmNoFaultQ.data.overall.policies.blend_before_gate],
                  ["All 360 — blend (after ADR-0010)", mmNoFaultQ.data.overall.policies.blend_after_gate],
                  ["All 360 — E6_lgbm (ADR-0010 bypass)", mmNoFaultQ.data.overall.policies.lgbm_after_gate],
                  ["All 360 — E6_platt_lr (ADR-0010 bypass)", mmNoFaultQ.data.overall.policies.platt_lr_after_gate],
                  ["RE3 held-out — blend (after ADR-0010)", mmNoFaultQ.data.re3_zero_shot_held_out.policies.blend_after_gate],
                  ["RE3 held-out — E6_lgbm (ADR-0010 bypass)", mmNoFaultQ.data.re3_zero_shot_held_out.policies.lgbm_after_gate],
                  ["RE3 held-out — E6_platt_lr (ADR-0010 bypass)", mmNoFaultQ.data.re3_zero_shot_held_out.policies.platt_lr_after_gate],
                ] as Array<[string, MmPolicyStats | undefined]>
              )
                .filter((r): r is [string, MmPolicyStats] => Boolean(r[1]))
                .map(([label, s]) => (
                  <tr key={label}>
                    <td className="py-2 pr-4 text-ops-accent">{label}</td>
                    <td className="py-2 pr-4 text-right">
                      {(s.false_alarm_rate * 100).toFixed(1)}% ({s.supported_hypothesis_false_alarms}/{s.n})
                    </td>
                    <td className="py-2 text-right">{s.ci95.map((v) => (v * 100).toFixed(1)).join("–")}%</td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      )}
      {m13V2Q.data && (
        <div className="ops-glass rounded-2xl p-5 space-y-4">
          <div>
            <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-sky-300 mb-1">
              Milestone 13 · ADR-0012
            </p>
            <h2 className="font-display text-base font-semibold">
              Sparse-JSD v2 Challenger vs v1 Baseline (360 Faulty + 360 Placebo)
            </h2>
            <p className="text-xs text-ops-muted mt-0.5">
              Masking log_template_jsd when either window has &lt; 10 lines boosts zero-shot RE3 accuracy and halves unsupervised healthy false alarms.
            </p>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs font-mono">
              <thead className="text-ops-muted border-b border-ops-border">
                <tr>
                  <th className="py-2 pr-4 text-left">Metric / Model</th>
                  <th className="py-2 pr-4 text-right">v1 (min=0)</th>
                  <th className="py-2 pr-4 text-right">v2 (min=10)</th>
                  <th className="py-2 text-right">Delta</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ops-border/50">
                <tr>
                  <td className="py-2 pr-4 text-sky-300">M5C_tri_blend Acc@1 (360)</td>
                  <td className="py-2 pr-4 text-right">{m13V2Q.data.v1_baseline.overall_served_metrics.M5C_tri_blend.acc_at_1.toFixed(4)}</td>
                  <td className="py-2 pr-4 text-right text-emerald-300">{m13V2Q.data.v2_challenger.overall_served_metrics.M5C_tri_blend.acc_at_1.toFixed(4)}</td>
                  <td className="py-2 text-right text-emerald-300">+{m13V2Q.data.deltas_v2_minus_v1.M5C_tri_blend.acc_at_1.toFixed(4)}</td>
                </tr>
                <tr>
                  <td className="py-2 pr-4 text-sky-300">M5C RE3 Zero-Shot Acc@1 (90)</td>
                  <td className="py-2 pr-4 text-right">{m13V2Q.data.v1_baseline.re3_zero_shot_metrics.M5C_tri_blend.acc_at_1.toFixed(4)}</td>
                  <td className="py-2 pr-4 text-right text-emerald-300">{m13V2Q.data.v2_challenger.re3_zero_shot_metrics.M5C_tri_blend.acc_at_1.toFixed(4)}</td>
                  <td className="py-2 text-right text-emerald-300">+{(m13V2Q.data.v2_challenger.re3_zero_shot_metrics.M5C_tri_blend.acc_at_1 - m13V2Q.data.v1_baseline.re3_zero_shot_metrics.M5C_tri_blend.acc_at_1).toFixed(4)}</td>
                </tr>
                <tr>
                  <td className="py-2 pr-4 text-sky-300">Unsupervised Blend Acc@1 (360)</td>
                  <td className="py-2 pr-4 text-right">{m13V2Q.data.v1_baseline.overall_served_metrics.unsupervised_blend.acc_at_1.toFixed(4)}</td>
                  <td className="py-2 pr-4 text-right text-emerald-300">{m13V2Q.data.v2_challenger.overall_served_metrics.unsupervised_blend.acc_at_1.toFixed(4)}</td>
                  <td className="py-2 text-right text-emerald-300">+{m13V2Q.data.deltas_v2_minus_v1.unsupervised_blend.acc_at_1.toFixed(4)}</td>
                </tr>
                <tr>
                  <td className="py-2 pr-4 text-sky-300">Unsupervised Healthy FA (ADR-0010, 360)</td>
                  <td className="py-2 pr-4 text-right">{(m13V2Q.data.v1_baseline.healthy_window_gates.unsupervised_blend_adr0010_360.rate * 100).toFixed(2)}% ({m13V2Q.data.v1_baseline.healthy_window_gates.unsupervised_blend_adr0010_360.supported}/360)</td>
                  <td className="py-2 pr-4 text-right text-emerald-300">{(m13V2Q.data.v2_challenger.healthy_window_gates.unsupervised_blend_adr0010_360.rate * 100).toFixed(2)}% ({m13V2Q.data.v2_challenger.healthy_window_gates.unsupervised_blend_adr0010_360.supported}/360)</td>
                  <td className="py-2 text-right text-emerald-300">halved</td>
                </tr>
                <tr>
                  <td className="py-2 pr-4 text-sky-300">E6_lgbm RE2→RE3 FA (ADR-0011, 90)</td>
                  <td className="py-2 pr-4 text-right">{(m13V2Q.data.v1_baseline.healthy_window_gates.e6_lgbm_adr0011_re2_to_re3_90.rate * 100).toFixed(2)}% ({m13V2Q.data.v1_baseline.healthy_window_gates.e6_lgbm_adr0011_re2_to_re3_90.supported}/90)</td>
                  <td className="py-2 pr-4 text-right">{(m13V2Q.data.v2_challenger.healthy_window_gates.e6_lgbm_adr0011_re2_to_re3_90.rate * 100).toFixed(2)}% ({m13V2Q.data.v2_challenger.healthy_window_gates.e6_lgbm_adr0011_re2_to_re3_90.supported}/90)</td>
                  <td className="py-2 text-right text-ops-muted">0.00%</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      )}
      {jsdAblQ.data && (
        <div className="ops-glass rounded-2xl p-5 space-y-3">
          <h2 className="font-display text-base font-semibold">
            Sparse-Log JSD Healthy-vs-Faulty AUROC (min_count=0 vs min_count=10)
          </h2>
          <EChartsBox
            height={260}
            option={{
              backgroundColor: "transparent",
              tooltip: { trigger: "axis" },
              legend: { data: ["min_count=0 (v1)", "min_count=10 (v2)"], textStyle: { color: "#95a8c4" } },
              grid: { left: 48, right: 20, top: 36, bottom: 32 },
              xAxis: {
                type: "category",
                data: Object.keys(jsdAblQ.data.by_suite),
                axisLabel: { color: "#95a8c4" },
              },
              yAxis: { type: "value", min: 0.35, max: 1.05, axisLabel: { color: "#95a8c4" } },
              series: [
                {
                  name: "min_count=0 (v1)",
                  type: "bar",
                  data: Object.values(jsdAblQ.data.by_suite).map((rows) => rows.find((r) => r.min_count_per_window === 0)?.auroc_healthy_vs_faulty ?? 0),
                  itemStyle: { color: "#64748b", borderRadius: [4, 4, 0, 0] },
                },
                {
                  name: "min_count=10 (v2)",
                  type: "bar",
                  data: Object.values(jsdAblQ.data.by_suite).map((rows) => rows.find((r) => r.min_count_per_window === 10)?.auroc_healthy_vs_faulty ?? 0),
                  itemStyle: { color: "#38bdf8", borderRadius: [4, 4, 0, 0] },
                },
              ],
            }}
          />
        </div>
      )}
      {contraQ.data && (
        <div tabIndex={0} role="region" aria-label="Scrollable table" className="ops-glass rounded-2xl p-5 space-y-2 overflow-x-auto">
          <h2 className="font-display text-base font-semibold">
            Cross-Modality Disagreement Calibration (Why Abstention Was Falsified)
          </h2>
          <p className="text-xs text-ops-muted">
            Fitted on RE2 quiet placebo windows (n=245). Even at q99 + 20% margin, 21/29 (72.4%) disagreeing real faults contain the true root cause among the disagreeing leaders — so OpsWeave warns instead of abstaining.
          </p>
          <table className="w-full text-xs font-mono">
            <thead className="text-ops-muted border-b border-ops-border">
              <tr>
                <th className="py-2 pr-4 text-left">Quantile / Margin</th>
                <th className="py-2 pr-4 text-right">RE2 Placebo (270)</th>
                <th className="py-2 pr-4 text-right">RE3 Placebo (90)</th>
                <th className="py-2 pr-4 text-right">Real Faults (360)</th>
                <th className="py-2 text-right">GT in Leaders</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ops-border/50">
              {contraQ.data.calibrated_grid.map((row) => (
                <tr key={`${row.quiet_quantile}-${row.min_relative_margin}`}>
                  <td className="py-2 pr-4 text-sky-300">{row.quiet_quantile} / gap≥{row.min_relative_margin}</td>
                  <td className="py-2 pr-4 text-right">{(row.placebo_re2_270.disagreement_rate * 100).toFixed(1)}% ({row.placebo_re2_270.disagreement_count})</td>
                  <td className="py-2 pr-4 text-right">{(row.placebo_re3_zero_shot_90.disagreement_rate * 100).toFixed(1)}% ({row.placebo_re3_zero_shot_90.disagreement_count})</td>
                  <td className="py-2 pr-4 text-right">{(row.faulty_all_360.disagreement_rate * 100).toFixed(1)}% ({row.faulty_all_360.disagreement_count})</td>
                  <td className="py-2 text-right text-amber-300">{row.faulty_all_360.gt_among_disagreeing_leaders}/{row.faulty_all_360.disagreement_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {e10Q.data && (
        <div tabIndex={0} role="region" aria-label="Scrollable table" className="rounded-lg border border-ops-border bg-ops-panel p-5 overflow-x-auto">
          <h2 className="text-sm font-semibold mb-3">E10 Leave-One-System-Out Transfer (Zero-Shot Unseen App)</h2>
          <table className="w-full text-xs font-mono">
            <thead className="text-ops-muted border-b border-ops-border">
              <tr>
                <th className="py-2 text-left">Held-Out System</th>
                <th className="py-2 text-right">LightGBM Acc@1</th>
                <th className="py-2 text-right">LightGBM MRR</th>
                <th className="py-2 text-right">Platt-LR Acc@1</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ops-border/50">
              {Object.entries(e10Q.data.leave_one_system_out).map(([sys, models]) => (
                <tr key={sys}>
                  <td className="py-2 text-ops-accent">{sys}</td>
                  <td className="py-2 text-right">{models.M4b_metrics_lightgbm.overall.acc_at_1.toFixed(4)}</td>
                  <td className="py-2 text-right">{models.M4b_metrics_lightgbm.overall.mrr.toFixed(4)}</td>
                  <td className="py-2 text-right">{models.M4c_metrics_logreg_platt.overall.acc_at_1.toFixed(4)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
