"use client";

import { useQuery } from "@tanstack/react-query";
import { EChartsBox } from "@/components/echarts-box";
import { PageHeader, StateBanner } from "@/components/ui";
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
      <PageHeader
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
            <div className="rounded-lg border border-ops-border bg-ops-panel p-5 mb-6 overflow-x-auto">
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
        <div className="rounded-lg border border-ops-border bg-ops-panel p-5 mb-6 overflow-x-auto">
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
        <div className="rounded-lg border border-ops-border bg-ops-panel p-5 mb-6 overflow-x-auto">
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
        <div className="rounded-lg border border-ops-border bg-ops-panel p-5 mb-6 overflow-x-auto">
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
        <div className="rounded-lg border border-ops-border bg-ops-panel p-5 mb-6 overflow-x-auto">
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

      {curve.length > 0 && (
        <div className="rounded-lg border border-ops-border bg-ops-panel p-5 mb-6">
          <h2 className="text-sm font-semibold mb-2">Selective Coverage vs Accuracy (RE2-OB CUSUM Margin)</h2>
          <EChartsBox option={curveOpt} height={320} />
        </div>
      )}
      {e10Q.data && (
        <div className="rounded-lg border border-ops-border bg-ops-panel p-5 overflow-x-auto">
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
