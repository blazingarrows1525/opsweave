"use client";

import { useQuery } from "@tanstack/react-query";
import { EChartsBox } from "@/components/echarts-box";
import { PageHeader, StateBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";

interface Phase78 {
  E8_with_verifier_hallucination_probe: { fake_claim_catch_rate: number; citation_resolution_rate: number };
  E9_without_verifier_hallucination_probe: { fake_claim_catch_rate: number; unsupported_claim_escape_rate: number };
  abstention_probes: { passed: number; total: number };
  selective_coverage_curve_cusum_margin: Array<{ min_margin: number; coverage: number; selective_acc_at_1: number }>;
}

export default function EvaluationStudioPage() {
  const p78Q = useQuery({
    queryKey: ["phase78-eval"],
    queryFn: () => apiFetch<Phase78>("/api/v1/models/exp_phase7_phase8_rag_langgraph_verifier_v1/metrics"),
  });
  const e10Q = useQuery({
    queryKey: ["e10-eval"],
    queryFn: () => apiFetch<{ leave_one_system_out: Record<string, Record<string, { overall: { acc_at_1: number; mrr: number } }>> }>("/api/v1/models/exp_e10_cross_system_re1/metrics"),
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

  return (
    <div className="max-w-7xl mx-auto">
      <PageHeader
        title="Evaluation Studio"
        subtitle="Measured ablations: verifier catch rates (E8 vs E9), abstention probes, selective coverage curve, and E10 cross-system transfer."
      />
      <StateBanner loading={p78Q.isLoading || e10Q.isLoading} error={p78Q.error || e10Q.error} />
      {p78Q.data && (
        <div className="grid sm:grid-cols-3 gap-4 mb-6">
          <div className="rounded-lg border border-ops-border bg-ops-panel p-4">
            <p className="text-xs text-ops-muted">E8 Fake-Claim Catch Rate (Verifier ON)</p>
            <p className="text-2xl font-mono text-emerald-300 mt-1">
              {(p78Q.data.E8_with_verifier_hallucination_probe.fake_claim_catch_rate * 100).toFixed(1)}%
            </p>
          </div>
          <div className="rounded-lg border border-ops-border bg-ops-panel p-4">
            <p className="text-xs text-ops-muted">E9 Unsupported Escape Rate (Verifier OFF)</p>
            <p className="text-2xl font-mono text-rose-300 mt-1">
              {(p78Q.data.E9_without_verifier_hallucination_probe.unsupported_claim_escape_rate * 100).toFixed(1)}%
            </p>
          </div>
          <div className="rounded-lg border border-ops-border bg-ops-panel p-4">
            <p className="text-xs text-ops-muted">Abstention Probes Passed</p>
            <p className="text-2xl font-mono text-ops-accent mt-1">
              {p78Q.data.abstention_probes.passed} / {p78Q.data.abstention_probes.total}
            </p>
          </div>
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