"use client";

import { useQuery } from "@tanstack/react-query";
import { Bars, Curve, MARK } from "@/components/charts";
import { DataTable, Drawer, PageHead, Plate, Readouts, StateBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { percent, words } from "@/lib/format";
import { CALIBRATION, POLICY, TESTED_ON, useWorkbench, type Calibration } from "@/lib/workbench";
import uploads from "@/public/demo/upload_facts.json";

// ---------------------------------------------------------------- shapes of the results files

interface Quality {
  n_cases?: number;
  acc_at_1: number;
  acc_at_1_ci95?: [number, number];
  acc_at_3: number;
  mrr: number;
  brier_skill_vs_const: number;
  ece_10bin: number;
}
type Overall = { overall: Quality };
interface Rate {
  n: number;
  supported: number;
  rate: number;
  ci95: [number, number];
  acc1_when_answered?: number;
}
interface Gate {
  pl_re2: Rate;
  pl_re3: Rate;
  re2_faulty: Rate;
  re3_faulty: Rate;
}
/** One set of recorded failures, and one ranker's guesses on it. */
interface Tested {
  n: number;
  acc_at_1: number;
  acc_at_1_ci95: [number, number];
  acc_at_3: number;
  mrr: number;
}
type Accuracy = Record<"re2" | "re3" | "orca" | "nezha" | "ext_pooled_538", Tested>;
type Gates = Record<"re2" | "re3" | "orca" | "nezha" | "re2_healthy" | "re3_healthy" | "orca_healthy", Rate>;
interface Decoupled {
  m27b_re2_lofo_270: number;
  models: Record<"m5e_v3_baseline" | "m28_decoupled_primary" | "m28_diag_core_conf" | "m28_diag_all_core" | "m28_diag_consensus", { acc: Accuracy; gates: Gates }>;
}
type Variants = { models: Record<string, Accuracy & { gates: Gates }> };
type Versions<T> = { p_tri_v2: T; p_knn_gated_v3: T };
interface Replaced {
  overall_360: Versions<Quality>;
  re2_oof_270: Versions<Quality>;
  re3_zs_90: Versions<Quality>;
  lofo_re2_270: Versions<Quality>;
  dual_gate_rule_A: Versions<Gate>;
}
interface Checks {
  E7a_service_only_logo: Record<string, number>;
  E7b_anomaly_signature_plus_top_metric_logo: Record<string, number>;
  E7c_anomaly_signature_only_logo: Record<string, number>;
  E8_with_verifier_hallucination_probe: { total_claims: number; caught_fake: number; fake_claim_catch_rate: number };
  E9_without_verifier_hallucination_probe: { total_claims: number; caught_fake: number; fake_claim_catch_rate: number };
  abstention_probes: { passed: number; total: number; outcomes: Array<{ probe_id: string; got: string; ok: boolean }> };
  selective_coverage_curve_cusum_margin: Array<{ min_margin: number; answered_cases: number; coverage: number; selective_acc_at_1: number }>;
  runbook_retrieval_benchmark: { methods: Record<string, Retrieval> };
}
interface Retrieval {
  recall_at_1: number;
  recall_at_3: number;
  mrr: number;
  unanswerable_empty_rate: number;
  paraphrase_recall_at_1?: number;
}
interface Bundle {
  overall_served_metrics: Record<string, Quality>;
  re3_zero_shot_metrics: Record<string, Quality>;
  healthy_window_gates: Record<"unsupervised_blend_adr0010_360" | "e6_lgbm_adr0011_re2_to_re3_90", { rate: number; supported: number; n: number }>;
}
interface HealthyGate {
  false_alarm_rate_no_fault: { rate: number; ci95: [number, number] };
  fault_detection_rate: { rate: number };
  top1_accuracy_when_answering: { rate: number };
}
interface Policy {
  n: number;
  supported_hypothesis_false_alarms: number;
  false_alarm_rate: number;
  ci95: [number, number];
}
interface Disagreement {
  disagreement_rate: number;
  disagreement_count: number;
}
interface Sets {
  empirical_coverage: number;
  mean_set_size: number;
  singleton_rate?: number;
}

// ---------------------------------------------------------------- names

const SYSTEMS: Record<string, string> = { ob: "Online Boutique", ss: "Sock Shop", tt: "Train Ticket" };
const LEFT_OUT: Record<string, string> = {
  leave_one_service_out: ", services it never saw",
  loso: ", services it never saw",
  leave_one_fault_out: ", fault types it never saw",
  e11_drop_traces: ", traces taken away",
};

/** `RE3-OB` or `re3ob` as `Online Boutique, code faults`. */
function dataset(code: string): string {
  const [, kind, system] = /^re(\d)-?(..)$/i.exec(code) ?? [];
  return system ? `${SYSTEMS[system.toLowerCase()]}${kind === "3" ? ", code faults" : ""}` : code;
}

/** `zero_shot_re2ob_to_re3ob` and the like in words. */
function regime(key: string): string {
  if (key === "pooled_re2_to_re3") return "Trained on all three systems, tested on code faults";
  const holdout = /holdout_(?:RE1-)?(..)$/i.exec(key);
  if (holdout) return `${SYSTEMS[holdout[1].toLowerCase()]}, trained on the other two systems`;
  const transfer = /^(?:zero_shot_)?(re\d..)_to_(re\d..)$/.exec(key);
  if (transfer) return `Trained on ${dataset(transfer[1])}, tested on ${dataset(transfer[2])}`;
  const own = /^(re\d..)_(.+)$/.exec(key);
  return own ? dataset(own[1]) + (LEFT_OUT[own[2]] ?? "") : words(key);
}

const MODELS: Record<string, string> = {
  E1_lgbm: "Trees, metrics only",
  E2_lgbm: "Trees, logs only",
  E3_lgbm: "Trees, traces only",
  E6_lgbm: "Trees, all signals",
  E6_platt_lr: "Logistic regression, all signals",
  M5A_soft_blend_e6: "Average of those two",
  M5A_equal_experts: "One model per signal, averaged",
  M5A_modality_gated_e6p35: "One model per signal, weighted, with all signals mixed in",
  M5A_modality_gated_pure: "One model per signal, weighted",
  M5A_topo_safe_gated: "One model per signal, weighted, cautious variant",
};

const M26 = {
  m5e_v3: "Version 3, in use at the time",
  m26a_invariant: "With relative readings",
  m26b_lambdarank: "With a model that learns to rank",
  m26b_core: "The same without the neural network",
  m26c_invariant_lambdarank: "With both",
  m26c_core: "With both, without the neural network",
};
const M27 = {
  m5e_v3: "Version 3, in use at the time",
  m27a_rel_only_85f: "Relative readings, counts kept",
  m27a_core: "The same without the neural network",
  m27b_drop7_rel_78f: "Relative readings, no counts",
  m27b_core: "The same, without the neural network either",
  m27c_drop7_silence_68f: "Readings about silence, no counts",
};
const named = (models: Variants["models"], names: Record<string, string>) => Object.entries(names).map(([key, name]): [string, Accuracy, Gates] => [name, models[key], models[key].gates]);

type Outside = { all: Tested; by_system: Record<string, Tested>; by_fault: Record<string, Tested> };
const NEZHA_FAULTS: Record<string, string> = {
  cpu_consumed: "Processor used up",
  cpu_contention: "Processor shared with another job",
  network_delay: "Slow network",
  exception: "Exception in the code",
  return: "Wrong value returned by the code",
};

const METHODS: Record<string, string> = {
  bm25_lexical: "Exact words",
  tfidf_cosine: "Similar wording",
  rrf_hybrid: "Both together",
  rrf_lexical: "Both together",
  qdrant_dense_raw: "Meaning (embeddings)",
  qdrant_dense_cos030: "Meaning, weak matches dropped",
  rrf_bm25_qdrant_dense: "Exact words and meaning",
};

const share = (v: number | undefined) => (v === undefined ? "not measured" : percent(v));
const range = ([low, high]: [number, number]) => `${(low * 100).toFixed(1)} to ${percent(high)}`;
const fixed = (v: number | undefined, digits = 3) => (v === undefined ? "not measured" : v.toFixed(digits));
const between = (values: number[]) => `${percent(Math.min(...values), 0)} to ${percent(Math.max(...values), 0)}`;

const right = (t: Tested) => Math.round(t.acc_at_1 * t.n);
const alarms = (...healthy: Rate[]) => {
  const [blamed, all] = healthy.reduce(([a, b], h) => [a + h.supported, b + h.n], [0, 0]);
  return `${percent(blamed / all)} (${blamed} of ${all})`;
};
/** How many of the given failures it answered, and how many of those answers were right. */
const answers = (...rates: Rate[]) => rates.reduce(([a, r], g) => [a + g.supported, r + Math.round(g.supported * (g.acc1_when_answered ?? 0))], [0, 0]);

const useResults = <T,>(id: string) => useQuery({ queryKey: ["model-metrics", id], queryFn: () => apiFetch<T>(`/api/v1/models/${id}/metrics`) });

/** One experiment in a drawer. The closed drawer says what came out of it. */
function Result<T>({ id, title, finding, children }: { id: string; title: string; finding: (data: T) => React.ReactNode; children: (data: T) => React.ReactNode }) {
  const { data, error } = useResults<T>(id);
  return (
    <Drawer title={title} finding={data ? finding(data) : error ? "The results could not be loaded." : "Loading"}>
      {data && children(data)}
      <p className="mt-3 font-mono text-[0.78rem] text-ops-muted">{id}</p>
    </Drawer>
  );
}

/** Several rankers, tested on the same failures and the same healthy systems. */
function Rankers({ label, rows }: { label: string; rows: Array<[name: string, acc: Accuracy, gates: Gates, strong?: boolean]> }) {
  return (
    <DataTable
      label={label}
      head={["Version", "Known kinds of faults", "Code faults", "Other recordings", "Code faults answered", "False alarms", "False alarms, other recordings"]}
      rows={rows.map(([name, acc, gates, strong]) => ({
        key: name,
        strong,
        cells: [name, percent(acc.re2.acc_at_1), percent(acc.re3.acc_at_1), percent(acc.ext_pooled_538.acc_at_1), percent(gates.re3.rate), alarms(gates.re2_healthy, gates.re3_healthy), alarms(gates.orca_healthy)],
      }))}
    />
  );
}

function Question({ title, note, children }: { title: string; note: string; children: React.ReactNode }) {
  return (
    <Plate title={title} note={note}>
      <div className="space-y-3">{children}</div>
    </Plate>
  );
}

const SERVED = "exp_m28_decoupled_gate_v1";
const CHECKS = "phase7_8_eval_v1";
/** Three random picks: of the 87 incidents that were left to search, 12 had the same fault. */
const RANDOM_TOP_3 = 1 - (75 * 74 * 73) / (87 * 86 * 85);

function Headline({ now: { acc, gates }, fakes }: { now: { acc: Accuracy; gates: Gates }; fakes: Checks["E8_with_verifier_hallucination_probe"] }) {
  const own = right(acc.re2) + right(acc.re3);
  const ownAll = acc.re2.n + acc.re3.n;
  const [given, good] = answers(gates.re2, gates.re3);
  const [givenElsewhere, goodElsewhere] = answers(gates.orca, gates.nezha);
  const blamed = gates.re2_healthy.supported + gates.re3_healthy.supported;
  const healthy = gates.re2_healthy.n + gates.re3_healthy.n;
  return (
    <Readouts
      items={[
        { label: "Right first time", value: percent(own / ownAll), note: `${own} of ${ownAll} failures from the benchmark it learned from` },
        { label: "Right first time elsewhere", value: percent(acc.ext_pooled_538.acc_at_1), note: `${right(acc.ext_pooled_538)} of ${acc.ext_pooled_538.n} failures recorded by other teams. Expect this on a new system` },
        { label: "Right when it commits", value: percent(good / given), note: `${good} of ${given} answers it stood behind, and ${goodElsewhere} of ${givenElsewhere} elsewhere` },
        { label: "False alarms", value: percent(blamed / healthy), note: `${blamed} of ${healthy} recordings of healthy systems, and ${gates.orca_healthy.supported} of ${gates.orca_healthy.n} elsewhere` },
        { label: "Invented claims caught", value: percent(fakes.fake_claim_catch_rate, 0), note: `${fakes.caught_fake} of ${fakes.caught_fake} planted in the test` },
      ]}
    />
  );
}

// ---------------------------------------------------------------- the page

export function View() {
  const served = useResults<Decoupled>(SERVED);
  const checks = useResults<Checks>(CHECKS);
  const now = served.data?.models.m28_decoupled_primary;
  const fakes = checks.data?.E8_with_verifier_hallucination_probe;
  const random = useWorkbench().data?.memory.measured;

  return (
    <>
      <PageHead title="Evaluation Studio">
        The record of how OpsWeave was tested: how often it is right, and how often it stays silent when it should. Measured on 735 recorded failures from the benchmark it learned from, and on 538 from two others.
      </PageHead>
      <StateBanner loading={served.isLoading || checks.isLoading} error={served.error || checks.error} />
      <div className="space-y-8">
        {now && fakes && <Headline now={now} fakes={fakes} />}

        <Question title="Does it find the service that failed?" note="A first guess counts as right only if it names the service in which the fault was really caused. By chance, one guess in about 32 would be right.">
          <Result<Decoupled>
            id={SERVED}
            title="The ranker in use"
            finding={({ models: { m28_decoupled_primary: { acc } } }) =>
              `Right first time in ${percent(acc.re2.acc_at_1)} of known kinds of faults and ${percent(acc.re3.acc_at_1)} of code faults, but in only ${percent(acc.ext_pooled_538.acc_at_1)} of failures recorded by other teams.`
            }
          >
            {(d) => {
              const { m5e_v3_baseline: before, m28_decoupled_primary: q } = d.models;
              return (
                <>
                  <DataTable
                    label="Results of the ranker in use"
                    head={["Tested on", "Cases", "Version 3", "Version 4, in use", "95% range", "In the top 3", "Mean rank score (MRR)"]}
                    rows={(
                      [
                        ["Failing machines and networks", "re2"],
                        ["Code faults, never trained on", "re3"],
                        ["OpenRCA 2.0, recorded by another team", "orca"],
                        ["Nezha, recorded by another team", "nezha"],
                      ] as const
                    ).map(([name, key]) => {
                      const t = q.acc[key];
                      return { key, cells: [name, t.n, percent(before.acc[key].acc_at_1), percent(t.acc_at_1), range(t.acc_at_1_ci95), percent(t.acc_at_3), fixed(t.mrr)] };
                    })}
                  />
                  <p className="mt-3 max-w-[78ch] text-[0.93rem] leading-relaxed text-ops-muted">
                    With each kind of fault held back from its training in turn, version 4 is right in {percent(d.m27b_re2_lofo_270)} of failures. The differences
                    from version 3 are a few cases each and could be chance. It replaced version 3 because it raises fewer false alarms.
                  </p>
                </>
              );
            }}
          </Result>
          <Result<{ current_ranker: Outside; upload_formula: Outside }>
            id="exp_nezha_external_v1"
            title="A hard outside test: Nezha"
            finding={(d) => `Right first time in ${percent(d.current_ranker.all.acc_at_1)} of ${d.current_ranker.all.n} failures with version 3, and in ${percent(d.upload_formula.all.acc_at_1)} with the simple formula for uploads.`}
          >
            {(d) => {
              const row = (key: string, name: string, a: Tested, b: Tested) => ({ key, cells: [name, a.n, percent(a.acc_at_1), percent(b.acc_at_1)] });
              const { current_ranker: a, upload_formula: b } = d;
              return (
                <DataTable
                  label="Right first guesses on Nezha"
                  head={["Tested on", "Cases", "Version 3", "Formula for uploads"]}
                  rows={[
                    ...Object.keys(a.by_system).map((k) => row(k, SYSTEMS[k.slice(-2).toLowerCase()], a.by_system[k], b.by_system[k])),
                    ...Object.keys(a.by_fault).map((k) => row(k, NEZHA_FAULTS[k] ?? words(k), a.by_fault[k], b.by_fault[k])),
                  ]}
                />
              );
            }}
          </Result>
          <Result<{ external_openrca2: { m5_core_no_torch_v3: Tested; generic_unsupervised_multimodal_v1: Tested }; rcaeval: { re2_oof_270: Tested; re3_zs_90: Tested } }>
            id="exp_m23_upload_scorer_v1"
            title="Your own uploads"
            finding={(d) => `Uploads are ranked by a fixed formula, not by the trained ranker. It was right first time in ${percent(d.external_openrca2.generic_unsupervised_multimodal_v1.acc_at_1)} of ${d.external_openrca2.generic_unsupervised_multimodal_v1.n} failures recorded by another team.`}
          >
            {(d) => (
              <>
                <DataTable
                  label="The formula for uploads against a trained ranker"
                  head={["Ranker", "OpenRCA 2.0", "95% range", "In the top 3"]}
                  rows={(
                    [
                      ["Formula, in use for uploads", d.external_openrca2.generic_unsupervised_multimodal_v1, true],
                      ["Trained ranker without its neural network", d.external_openrca2.m5_core_no_torch_v3, false],
                    ] as const
                  ).map(([name, t, strong]) => ({ key: name, strong, cells: [name, percent(t.acc_at_1), range(t.acc_at_1_ci95), percent(t.acc_at_3)] }))}
                />
                <p className="mt-3 max-w-[78ch] text-[0.93rem] leading-relaxed text-ops-muted">
                  The trained one did better here but is not in use: on code faults it fell to {percent(d.rcaeval.re3_zs_90.acc_at_1)}, below the limit set before the test.
                </p>
              </>
            )}
          </Result>
          <Result<Replaced>
            id="exp_m5_prod_oof_serving_bundle_v3"
            title="Version 3: a separate blend for unfamiliar data"
            finding={(d) => `Raised the share of right first guesses on code faults from ${percent(d.re3_zs_90.p_tri_v2.acc_at_1)} to ${percent(d.re3_zs_90.p_knn_gated_v3.acc_at_1)}. Version 4 has replaced it.`}
          >
            {(d) => (
              <DataTable
                label="Version 2 against version 3"
                head={["Tested on", "Cases", "Version 2", "Version 3", "95% range", "In the top 3", "Skill over guessing (BSS)", "Calibration error (ECE)"]}
                rows={(
                  [
                    ["Everything", d.overall_360, true],
                    ["Failing machines and networks", d.re2_oof_270, false],
                    ["Fault types it never saw", d.lofo_re2_270, false],
                    ["Code faults it never saw", d.re3_zs_90, false],
                  ] as const
                ).map(([name, { p_tri_v2: before, p_knn_gated_v3: q }, strong]) => ({
                  key: name,
                  strong,
                  cells: [name, q.n_cases, percent(before.acc_at_1), percent(q.acc_at_1), q.acc_at_1_ci95 && range(q.acc_at_1_ci95), percent(q.acc_at_3), fixed(q.brier_skill_vs_const), fixed(q.ece_10bin, 4)],
                }))}
              />
            )}
          </Result>
          <Result<{ per_suite: Record<string, Record<"E6_lgbm" | "M5B_listwise_mlp" | "M5C_tri_blend", Quality>> }>
            id="exp_m5_prod_oof_serving_bundle_v1"
            title="Version 1, system by system"
            finding={(d) => `Right first time in ${between(Object.values(d.per_suite).map((s) => s.M5C_tri_blend.acc_at_1))} of failures, depending on the system.`}
          >
            {(d) => (
              <DataTable
                label="Version 1 on each system"
                head={["System", "Trees", "Neural network", "Blend, as served", "Blend, in the top 3", "Skill over guessing (BSS)"]}
                rows={Object.entries(d.per_suite).map(([code, s]) => ({
                  key: code,
                  cells: [dataset(code), percent(s.E6_lgbm.acc_at_1), percent(s.M5B_listwise_mlp.acc_at_1), percent(s.M5C_tri_blend.acc_at_1), percent(s.M5C_tri_blend.acc_at_3), fixed(s.M5C_tri_blend.brier_skill_vs_const)],
                }))}
              />
            )}
          </Result>
          <Result<{ v1_baseline: Bundle; v2_challenger: Bundle }>
            id="exp_m5_prod_oof_serving_bundle_v2"
            title="Version 2: ignoring logs with fewer than ten lines"
            finding={(d) =>
              `Raised the share of right first guesses on code faults from ${percent(d.v1_baseline.re3_zero_shot_metrics.M5C_tri_blend.acc_at_1)} to ${percent(d.v2_challenger.re3_zero_shot_metrics.M5C_tri_blend.acc_at_1)}.`
            }
          >
            {({ v1_baseline: a, v2_challenger: b }) => {
              const rows: Array<[string, (x: Bundle) => number]> = [
                ["Right first time, everything", (x) => x.overall_served_metrics.M5C_tri_blend.acc_at_1],
                ["Right first time, code faults", (x) => x.re3_zero_shot_metrics.M5C_tri_blend.acc_at_1],
                ["Right first time, ranking without training", (x) => x.overall_served_metrics.unsupervised_blend.acc_at_1],
                ["False alarms, ranking without training", (x) => x.healthy_window_gates.unsupervised_blend_adr0010_360.rate],
                ["False alarms, trees on code faults", (x) => x.healthy_window_gates.e6_lgbm_adr0011_re2_to_re3_90.rate],
              ];
              return (
                <DataTable
                  label="Version 1 against version 2"
                  head={["Measure", "Version 1", "Version 2", "Change in points"]}
                  rows={rows.map(([name, get]) => ({ key: name, cells: [name, percent(get(a)), percent(get(b)), `${get(b) >= get(a) ? "+" : ""}${((get(b) - get(a)) * 100).toFixed(1)}`] }))}
                />
              );
            }}
          </Result>
          <Result<{
            re2ob_event_grouped: { models: Record<string, Overall> };
            re2ob_leave_one_service_out: { models: Record<string, Overall> };
            zero_shot_re2ob_to_re3ob: { mean_gate_weights: { mean_w_metrics: number; mean_w_logs: number; mean_w_traces: number }; models: Record<string, Overall> };
          }>
            id="exp_m5a_modality_gated_ensemble_v1"
            title="One model per signal, or one for all?"
            finding={(d) => `On code faults the weights went to logs (${percent(d.zero_shot_re2ob_to_re3ob.mean_gate_weights.mean_w_logs, 0)}), metrics (${percent(d.zero_shot_re2ob_to_re3ob.mean_gate_weights.mean_w_metrics, 0)}) and traces (${percent(d.zero_shot_re2ob_to_re3ob.mean_gate_weights.mean_w_traces, 0)}).`}
          >
            {(d) => (
              <DataTable
                label="Right first guesses of each combination"
                head={["Model", "Online Boutique", "Services it never saw", "Code faults it never saw"]}
                rows={Object.entries(d.zero_shot_re2ob_to_re3ob.models).map(([name, m]) => ({
                  key: name,
                  cells: [MODELS[name] ?? words(name), share(d.re2ob_event_grouped.models[name]?.overall.acc_at_1), share(d.re2ob_leave_one_service_out.models[name]?.overall.acc_at_1), percent(m.overall.acc_at_1)],
                }))}
              />
            )}
          </Result>
          <Result<Record<string, Partial<Overall> & { runtime_meta?: { peak_vram_allocated_mib: number } }>>
            id="exp_m5b_cross_modal_mlp_v1"
            title="A small neural network"
            finding={(d) => {
              const runs = Object.values(d).filter((r) => r?.overall);
              return `Right first time in ${between(runs.map((r) => r.overall!.acc_at_1))} of failures over ${runs.length} tests.`;
            }}
          >
            {(d) => (
              <DataTable
                label="Results of the neural network"
                head={["Tested on", "Right first time", "In the top 3", "Mean rank score (MRR)", "Skill over guessing (BSS)", "Graphics memory, MB"]}
                rows={Object.entries(d)
                  .filter(([, r]) => r?.overall)
                  .map(([key, r]) => ({
                    key,
                    cells: [regime(key), percent(r.overall!.acc_at_1), percent(r.overall!.acc_at_3), fixed(r.overall!.mrr), fixed(r.overall!.brier_skill_vs_const), fixed(r.runtime_meta?.peak_vram_allocated_mib, 0)],
                  }))}
              />
            )}
          </Result>
          <Result<{ regimes: Record<string, { models: Record<string, Quality> }> }>
            id="exp_m5c_listwise_and_hybrid_v1"
            title="Blending trees, regression and the neural network"
            finding={(d) => {
              const runs = Object.values(d.regimes).map((r) => r.models);
              const won = runs.filter((m) => m.M5C_tri_blend.acc_at_1 >= m.E6_lgbm.acc_at_1).length;
              return `The blend does as well as the trees alone, or better, in ${won} of ${runs.length} tests.`;
            }}
          >
            {(d) => (
              <DataTable
                label="Right first guesses of the blend and its parts"
                head={["Tested on", "Trees", "Neural network", "Classical models and network", "Blend of all three"]}
                rows={Object.entries(d.regimes).map(([key, { models: m }]) => ({
                  key,
                  cells: [regime(key), percent(m.E6_lgbm.acc_at_1), percent(m.M5B_listwise_mlp.acc_at_1), percent(m.M5C_blend_m5a_listwise.acc_at_1), percent(m.M5C_tri_blend.acc_at_1)],
                }))}
              />
            )}
          </Result>
          <Result<{ M7A_M7C_cross_modal_gat: Record<string, { rca_metrics: Quality; fault_class_acc?: number; runtime_meta: { peak_vram_allocated_mib: number } }> }>
            id="exp_m8_gat_multitask_and_wcp_v1"
            title="A network that follows the calls"
            finding={(d) => `Right first time in ${between(Object.values(d.M7A_M7C_cross_modal_gat).map((r) => r.rca_metrics.acc_at_1))} of failures. It is not in use.`}
          >
            {(d) => (
              <DataTable
                label="Results of the graph network"
                head={["Tested on", "Right first time", "In the top 3", "Skill over guessing (BSS)", "Named the kind of fault", "Graphics memory, MB"]}
                rows={Object.entries(d.M7A_M7C_cross_modal_gat).map(([key, r]) => ({
                  key,
                  cells: [regime(key.replace("_eg_multitask", "_event_grouped")), percent(r.rca_metrics.acc_at_1), percent(r.rca_metrics.acc_at_3), fixed(r.rca_metrics.brier_skill_vs_const), share(r.fault_class_acc), fixed(r.runtime_meta.peak_vram_allocated_mib, 0)],
                }))}
              />
            )}
          </Result>
          <Result<{ M6B_microrca_ppr_baselines: Record<string, Record<string, { acc_at_1: number }>> }>
            id="exp_m6_conformal_ppr_drift_audit_v1"
            title="Ranking without any training"
            finding={(d) => `Right first time in ${between(Object.values(d.M6B_microrca_ppr_baselines).map((r) => r.unsupervised_multimodal_seed.acc_at_1))} of failures with simple scores.`}
          >
            {(d) => (
              <DataTable
                label="Right first guesses without training"
                head={["System", "Metrics alone", "All signals", "Spread along the calls", "Spread against the calls"]}
                rows={Object.entries(d.M6B_microrca_ppr_baselines).map(([code, r]) => ({
                  key: code,
                  cells: [dataset(code), percent(r.M1c_cusum_only.acc_at_1), percent(r.unsupervised_multimodal_seed.acc_at_1), percent(r.ppr_forward_mm.acc_at_1), percent(r.ppr_reverse_mm.acc_at_1)],
                }))}
              />
            )}
          </Result>
          <Result<{ leave_one_system_out: Record<string, Record<string, Overall>> }>
            id="exp_e10_cross_system_re1"
            title="A system it has never seen, metrics only"
            finding={(d) => `Right first time in ${between(Object.values(d.leave_one_system_out).map((m) => m.M4b_metrics_lightgbm.overall.acc_at_1))} of failures.`}
          >
            {(d) => (
              <DataTable
                label="Results on systems it has never seen"
                head={["System", "Trees", "Trees, mean rank score (MRR)", "Logistic regression"]}
                rows={Object.entries(d.leave_one_system_out).map(([key, m]) => ({
                  key,
                  cells: [regime(key), percent(m.M4b_metrics_lightgbm.overall.acc_at_1), fixed(m.M4b_metrics_lightgbm.overall.mrr), percent(m.M4c_metrics_logreg_platt.overall.acc_at_1)],
                }))}
              />
            )}
          </Result>
        </Question>

        <Question title="Does it stay silent when nothing is wrong?" note="For these tests OpsWeave was given recordings of healthy systems. Every service it blames there is a false alarm.">
          <Result<Decoupled>
            id={SERVED}
            title="The gate in use"
            finding={({ models: { m5e_v3_baseline: before, m28_decoupled_primary: q } }) =>
              `False alarms in healthy recordings: ${alarms(q.gates.re2_healthy, q.gates.re3_healthy)}. The price: it answers ${percent(q.gates.re3.rate)} of code faults, where version 3 answered ${percent(before.gates.re3.rate)}.`
            }
          >
            {({ models }) => (
              <DataTable
                label="False alarms and answers with the gate in use"
                head={["Version", "Recordings", "False alarms", "95% range", "Failures answered", "Right when it answers"]}
                text={[1]}
                rows={(
                  [
                    ["Version 3", models.m5e_v3_baseline.gates, false],
                    ["Version 4, in use", models.m28_decoupled_primary.gates, true],
                  ] as const
                ).flatMap(([version, g, strong]) =>
                  (
                    [
                      ["Known kinds of faults", g.re2_healthy, g.re2],
                      ["Code faults", g.re3_healthy, g.re3],
                      ["OpenRCA 2.0", g.orca_healthy, g.orca],
                      ["Nezha", undefined, g.nezha],
                    ] as const
                  ).map(([on, healthy, faulty]) => ({
                    key: version + on,
                    strong,
                    cells: [version, on, healthy ? alarms(healthy) : "not measured", healthy ? range(healthy.ci95) : "", `${percent(faulty.rate)} (${faulty.supported} of ${faulty.n})`, share(faulty.acc1_when_answered)],
                  })),
                )}
              />
            )}
          </Result>
          <Result<{ healthy_10min_baseline: { formula_all_360: Rate; formula_all_by_suite: Record<string, { n: number; fa: number }> } }>
            id="exp_m23_upload_scorer_v1"
            title="Healthy uploads"
            finding={(d) =>
              `With 10 minutes before the alert, uploads of healthy systems were blamed in ${alarms(d.healthy_10min_baseline.formula_all_360)}. With ${uploads.short.minutes} minutes, and on other systems, it was ${percent(uploads.short.blamed / uploads.short.windows)}.`
            }
          >
            {(d) => (
              <DataTable
                label="False alarms of the formula for uploads"
                head={["Healthy recordings of", "Minutes before the alert", "False alarms"]}
                rows={[
                  ...Object.entries(d.healthy_10min_baseline.formula_all_by_suite).map(([code, r]) => ({ key: code, cells: [dataset(code), uploads.long.minutes, `${percent(r.fa / r.n)} (${r.fa} of ${r.n})`] })),
                  { key: "openrca", cells: ["OpenRCA 2.0", uploads.short.minutes, `${percent(uploads.short.blamed / uploads.short.windows)} (${uploads.short.blamed} of ${uploads.short.windows})`] },
                ]}
              />
            )}
          </Result>
          <Result<{ incident_count: number; served_gate_before_fix: HealthyGate; deployed_policy_after_fix: { event_grouped_cv: HealthyGate; leave_one_system_out: HealthyGate } }>
            id="exp_e12_offline_no_fault_v1"
            title="Healthy systems, metrics only"
            finding={(d) => `Comparing with a healthy period cut false alarms from ${percent(d.served_gate_before_fix.false_alarm_rate_no_fault.rate)} to ${percent(d.deployed_policy_after_fix.event_grouped_cv.false_alarm_rate_no_fault.rate)}.`}
          >
            {(d) => (
              <>
                <DataTable
                  label="False alarms with metrics only"
                  head={["Gate", "False alarms", "95% range", "Failures answered", "Right when it answers"]}
                  rows={(
                    [
                      ["Before: score only", d.served_gate_before_fix],
                      ["Now: compared with a healthy period", d.deployed_policy_after_fix.event_grouped_cv],
                      ["The same on a system it never saw", d.deployed_policy_after_fix.leave_one_system_out],
                    ] as const
                  ).map(([name, g]) => ({
                    key: name,
                    cells: [name, percent(g.false_alarm_rate_no_fault.rate), range(g.false_alarm_rate_no_fault.ci95), percent(g.fault_detection_rate.rate), percent(g.top1_accuracy_when_answering.rate)],
                  }))}
                />
                <p className="mt-3 text-[0.93rem] text-ops-muted">{d.incident_count} pairs: the same services once healthy, once failing. Tests on a live system have not been done.</p>
              </>
            )}
          </Result>
          <Result<{
            incident_count: number;
            total_placebo_logs: number;
            total_placebo_spans: number;
            overall: { policies: Record<string, Policy | undefined> };
            re3_zero_shot_held_out: { policies: Record<string, Policy | undefined> };
          }>
            id="exp_e12_offline_multimodal_no_fault_v1"
            title="Healthy systems, with logs and traces"
            finding={(d) => `The gate cut false alarms of the simple blend from ${percent(d.overall.policies.blend_before_gate!.false_alarm_rate)} to ${percent(d.overall.policies.blend_after_gate!.false_alarm_rate)}. The trained models slipped past it, which a second gate then fixed.`}
          >
            {(d) => (
              <>
                <DataTable
                  label="False alarms with logs and traces, before the second gate"
                  head={["Model", "Tested on", "False alarms", "95% range"]}
                  text={[1]}
                  rows={([d.overall.policies, d.re3_zero_shot_held_out.policies] as const).flatMap((p, i) =>
                    (
                      [
                        ["Simple blend, no gate", p.blend_before_gate],
                        ["Simple blend, first gate", p.blend_after_gate],
                        ["Trees, first gate", p.lgbm_after_gate],
                        ["Logistic regression, first gate", p.platt_lr_after_gate],
                      ] as const
                    ).flatMap(([name, s]) =>
                      s ? [{ key: `${i}${name}`, cells: [name, i ? "Code faults" : "Everything", `${percent(s.false_alarm_rate)} (${s.supported_hypothesis_false_alarms} of ${s.n})`, range(s.ci95)] }] : [],
                    ),
                  )}
                />
                <p className="mt-3 text-[0.93rem] text-ops-muted">
                  {d.incident_count} healthy recordings with {(d.total_placebo_logs / 1e6).toFixed(1)} million log lines and {(d.total_placebo_spans / 1e6).toFixed(1)} million trace spans.
                </p>
              </>
            )}
          </Result>
          <Result<Checks>
            id={CHECKS}
            title="Answering less, being right more"
            finding={(d) => {
              const curve = d.selective_coverage_curve_cusum_margin;
              const sure = curve.find((c) => c.selective_acc_at_1 === 1);
              return `Answering everything, it is right in ${percent(curve[0].selective_acc_at_1, 0)} of cases.${sure ? ` Answering only the clearest ${percent(sure.coverage, 0)}, it is always right in this test.` : ""}`;
            }}
          >
            {(d) => (
              <Curve
                label="Share of right first guesses against the share of incidents answered"
                xName="Incidents it answers"
                yName="Right first guesses"
                points={d.selective_coverage_curve_cusum_margin.map((c) => ({
                  x: c.coverage,
                  y: c.selective_acc_at_1,
                  text: `Answers ${c.answered_cases} incidents (${percent(c.coverage, 0)}) and is right in ${percent(c.selective_acc_at_1)}, if the first service must lead by at least ${percent(c.min_margin, 0)}.`,
                }))}
              />
            )}
          </Result>
          <Result<{ by_suite: Record<string, Array<{ min_count_per_window: number; auroc_healthy_vs_faulty: number }>> }>
            id="exp_sparse_jsd_ablation_v1"
            title="Why nearly empty logs are ignored"
            finding={() => "Services that log a line or two look alarming by chance. Leaving them out separates healthy from failing systems better where that happens."}
          >
            {(d) => (
              <Bars
                label="How well changes in the logs separate healthy from failing systems"
                max={1}
                format={(v) => v.toFixed(3)}
                mark={{ name: "No better than a coin", value: 0.5 }}
                series={[
                  { name: "Logs with ten lines or more", color: MARK.main },
                  { name: "All logs", color: MARK.rest },
                ]}
                rows={Object.entries(d.by_suite).map(([code, rows]) => {
                  const at = (min: number) => rows.find((r) => r.min_count_per_window === min)?.auroc_healthy_vs_faulty ?? null;
                  return { name: dataset(code), values: [at(10), at(0)] };
                })}
              />
            )}
          </Result>
          <Result<{ calibrated_grid: Array<{ quiet_quantile: string; min_relative_margin: number; placebo_re2_270: Disagreement; placebo_re3_zero_shot_90: Disagreement; faulty_all_360: Disagreement & { gt_among_disagreeing_leaders: number } }> }>
            id="exp_contradiction_calibration_v1"
            title="When the signals point at different services"
            finding={(d) => {
              const strict = d.calibrated_grid.at(-1)!.faulty_all_360;
              return `Even with the strictest setting, the real cause was among them in ${strict.gt_among_disagreeing_leaders} of ${strict.disagreement_count} real failures. So OpsWeave shows a warning instead of staying silent.`;
            }}
          >
            {(d) => (
              <DataTable
                label="How often the signals disagree"
                head={["Quantile and margin", "Healthy", "Healthy, unknown system", "Real failures", "Real cause among them"]}
                rows={d.calibrated_grid.map((r) => ({
                  key: r.quiet_quantile + r.min_relative_margin,
                  cells: [
                    `${r.quiet_quantile}, ${percent(r.min_relative_margin, 0)}`,
                    percent(r.placebo_re2_270.disagreement_rate),
                    percent(r.placebo_re3_zero_shot_90.disagreement_rate),
                    percent(r.faulty_all_360.disagreement_rate),
                    `${r.faulty_all_360.gt_among_disagreeing_leaders} of ${r.faulty_all_360.disagreement_count}`,
                  ],
                }))}
              />
            )}
          </Result>
        </Question>

        <Question title="Do the everyday checks hold up?" note="The Evidence Gate compares releases, checks drafts and looks up past incidents. Its limits were set on healthy recordings from one part of the benchmark and then tried on the others.">
          <Result<Calibration>
            id={CALIBRATION}
            title="Comparing a system before and after"
            finding={({ diff_gate_comparison: { [POLICY.before]: a, [POLICY.balanced]: b, [POLICY.strict]: c } }) =>
              `With the new limits, false alarms fell from ${percent(a.results.re3_healthy.rate)} to ${percent(b.results.re3_healthy.rate)} on healthy recordings that were not used to set them. With only 2.5 minutes of baseline they are still at ${percent(b.results.orca_healthy.rate)}, or ${percent(c.results.orca_healthy.rate)} with the strict setting.`
            }
          >
            {({ diff_gate_comparison: d }) => {
              const settings = [
                { name: "First version", color: MARK.rest, results: d[POLICY.before].results },
                { name: "Balanced, in use", color: MARK.main, results: d[POLICY.balanced].results },
                { name: "Strict, in use", color: MARK.against, results: d[POLICY.strict].results },
              ];
              const bars = (pick: (t: (typeof TESTED_ON)[number]) => keyof (typeof settings)[number]["results"] | null) =>
                TESTED_ON.flatMap((t) => {
                  const key = pick(t);
                  return key ? [{ name: t.name, note: `${settings[0].results[key].n} recordings, ${t.note}`, values: settings.map((s) => s.results[key].rate) }] : [];
                });
              return (
                <div className="space-y-7">
                  <div>
                    <h3 className="mb-3 font-semibold text-ops-lamp">Healthy systems called regressed (lower is better)</h3>
                    <Bars label="False alarms with each setting" max={1} format={(v) => percent(v)} series={settings} rows={bars((t) => t.healthy)} />
                  </div>
                  <div>
                    <h3 className="mb-3 font-semibold text-ops-lamp">Faults noticed (higher is better)</h3>
                    <Bars label="Faults noticed with each setting" max={1} format={(v) => percent(v)} series={settings} rows={bars((t) => t.fault)} />
                  </div>
                  <p className="max-w-[78ch] text-[0.93rem] leading-relaxed text-ops-muted">
                    Fewer false alarms have a price: of code faults, balanced notices {percent(d[POLICY.balanced].results.re3_fault.rate)} where the first version noticed{" "}
                    {percent(d[POLICY.before].results.re3_fault.rate)}. The limit for errors in logs could not be set from these recordings and is a rule of thumb.
                  </p>
                </div>
              );
            }}
          </Result>
          <Result<Calibration>
            id={CALIBRATION}
            title="Checking drafts"
            finding={({ verify_adversarial_suite: v }) =>
              `Caught ${percent(v.exaggerated_catch_rate, 0)} of numbers that were far too high and ${percent(v.causal_overclaim_catch_rate, 0)} of claimed causes in ${v.n_incidents} drafts each. The drafts were written from a template, not by people.`
            }
          >
            {({ verify_adversarial_suite: v }) => (
              <DataTable
                label="Drafts checked against recordings"
                head={["Kind of draft", "Drafts", "Should be stopped", "Stopped"]}
                text={[2]}
                rows={[
                  ["Correct and worded with care", v.n_incidents, "no", v.truthful_false_block_rate],
                  ["With a number more than three times too high", v.n_incidents, "yes", v.exaggerated_catch_rate],
                  ["Naming a cause as if it were proven", v.n_incidents, "yes", v.causal_overclaim_catch_rate],
                  ["Overlooking a service that went silent", v.n_hard_silent_cases, "yes", v.silent_blind_spot_catch_rate],
                ].map(([name, n, wanted, stopped]) => ({ key: String(name), cells: [name, n, wanted, percent(Number(stopped))] }))}
              />
            )}
          </Result>
          <Result<Calibration>
            id={CALIBRATION}
            title="Looking up past incidents that looked alike"
            finding={({ memory_symptom_retrieval: { re2_loso_same_fault: m } }) =>
              `No better than chance so far: the first match had the same kind of fault in ${percent(m.same_fault_hit_at_1)} of ${m.n} incidents${random ? `, and a random one would in ${percent(random.random_at_1)}` : ""}.`
            }
          >
            {({ memory_symptom_retrieval: { re2_loso_same_fault: m } }) =>
              random && (
                <Bars
                  label="How often a past incident with the same fault was found"
                  max={1}
                  format={(v) => percent(v)}
                  series={[
                    { name: "Search by symptoms", color: MARK.main },
                    { name: "Picking at random", color: MARK.rest },
                  ]}
                  rows={[
                    { name: "First match", values: [m.same_fault_hit_at_1, random.random_at_1] },
                    { name: "One of the first three", values: [m.same_fault_hit_at_3, random.random_at_3] },
                  ]}
                />
              )
            }
          </Result>
        </Question>

        <Question title="What was tried and is not in use?" note="The rules for taking over were written down before each test. Each of these versions broke at least one of them or was only run for comparison. None of them is in use.">
          <Result<{ orca_breakdown: Record<"pod_failure" | "non_pod_failure", { m5e_v3: Tested; s1: Tested }>; accuracy: { orca: { m5e_v3: Tested; s1: Tested } }; trigger_stats: { orca_healthy: { triggers: number; n: number } } }>
            id="exp_m25_hard_silence_v1"
            title="Blaming the service that went silent"
            finding={(d) => {
              const dead = d.orca_breakdown.pod_failure;
              const quiet = d.trigger_stats.orca_healthy;
              return `Finds ${percent(dead.s1.acc_at_1)} of dead services instead of ${percent(dead.m5e_v3.acc_at_1)}. But it also points at a service in ${quiet.triggers} of ${quiet.n} healthy recordings, and it makes other faults worse.`;
            }}
          >
            {(d) => (
              <DataTable
                label="The silence rule on OpenRCA 2.0"
                head={["Tested on", "Cases", "Version 3", "With the rule"]}
                rows={(
                  [
                    ["Services that died", d.orca_breakdown.pod_failure],
                    ["All other faults", d.orca_breakdown.non_pod_failure],
                    ["Everything", d.accuracy.orca],
                  ] as const
                ).map(([name, { m5e_v3: a, s1: b }]) => ({ key: name, cells: [name, a.n, percent(a.acc_at_1), percent(b.acc_at_1)] }))}
              />
            )}
          </Result>
          <Result<{ primary_loso: Record<"c0_loso_69f" | "c2_loso_75f", Record<"all" | "pod_failure" | "non_pod_failure", Tested>> }>
            id="exp_m22_silence_features_v1"
            title="Teaching the ranker what silence looks like"
            finding={(d) => `On systems left out of training it went from ${percent(d.primary_loso.c0_loso_69f.all.acc_at_1)} to ${percent(d.primary_loso.c2_loso_75f.all.acc_at_1)}, too little to count.`}
          >
            {(d) => (
              <DataTable
                label="Readings about silence, on systems left out of training"
                head={["Tested on", "Cases", "Without them", "With them"]}
                rows={(
                  [
                    ["Services that died", "pod_failure"],
                    ["All other faults", "non_pod_failure"],
                    ["Everything", "all"],
                  ] as const
                ).map(([name, key]) => ({ key, cells: [name, d.primary_loso.c0_loso_69f[key].n, percent(d.primary_loso.c0_loso_69f[key].acc_at_1), percent(d.primary_loso.c2_loso_75f[key].acc_at_1)] }))}
              />
            )}
          </Result>
          <Result<Variants>
            id="exp_m26_invariant_lambdarank_v1"
            title="Relative readings and a model that learns to rank"
            finding={({ models: { m5e_v3: a, m26c_invariant_lambdarank: b } }) => `Together they find ${percent(b.re3.acc_at_1)} of code faults instead of ${percent(a.re3.acc_at_1)}, but blame healthy systems recorded by others more often: ${b.gates.orca_healthy.supported} times instead of ${a.gates.orca_healthy.supported}.`}
          >
            {({ models }) => <Rankers label="Relative readings and a ranking model" rows={named(models, M26)} />}
          </Result>
          <Result<Variants>
            id="exp_m27_lambdarank_factorial_v1"
            title="Which readings cause the false alarms?"
            finding={({ models }) => `Without the plain counts, such as the number of log lines, healthy systems recorded by others were blamed ${models.m27b_drop7_rel_78f.gates.orca_healthy.supported} times instead of ${models.m27a_rel_only_85f.gates.orca_healthy.supported}. Version 4 joins the two: one orders the services, the other decides whether to answer.`}
          >
            {({ models }) => <Rankers label="Rankers with and without plain counts" rows={named(models, M27)} />}
          </Result>
          <Result<Decoupled>
            id={SERVED}
            title="Other builds of version 4"
            finding={({ models: { m28_diag_all_core: c } }) => `Without its neural network it is right in ${percent(c.acc.ext_pooled_538.acc_at_1)} of failures recorded by other teams, but in only ${percent(c.acc.re3.acc_at_1)} of code faults.`}
          >
            {({ models: m }) => (
              <Rankers
                label="Version 4 and its other builds"
                rows={[
                  ["Version 4, in use", m.m28_decoupled_primary.acc, m.m28_decoupled_primary.gates, true],
                  ["No neural network in the second check", m.m28_diag_core_conf.acc, m.m28_diag_core_conf.gates],
                  ["No neural network at all", m.m28_diag_all_core.acc, m.m28_diag_all_core.gates],
                  ["Both models must name the same service", m.m28_diag_consensus.acc, m.m28_diag_consensus.gates],
                ]}
              />
            )}
          </Result>
        </Question>

        <Question title="Does it only say what it can back up?" note="Every sentence in a report has to cite records. A separate check, which is not a language model, looks each of them up.">
          <Result<Checks>
            id={CHECKS}
            title="Checking every claim"
            finding={(d) => `With the check on, all ${d.E8_with_verifier_hallucination_probe.caught_fake} invented claims were caught. With it off, all of them got through.`}
          >
            {(d) => (
              <DataTable
                label="Invented claims with and without the check"
                head={["Check", "Claims", "Invented claims caught", "Share caught"]}
                rows={(
                  [
                    ["On, as in use", d.E8_with_verifier_hallucination_probe, true],
                    ["Off, for comparison", d.E9_without_verifier_hallucination_probe, false],
                  ] as const
                ).map(([name, p, strong]) => ({ key: name, strong, cells: [name, p.total_claims, p.caught_fake, percent(p.fake_claim_catch_rate, 0)] }))}
              />
            )}
          </Result>
          <Result<Checks>
            id={CHECKS}
            title="Holding back on thin evidence"
            finding={(d) => `It gave the right reason for not answering in ${d.abstention_probes.passed} of ${d.abstention_probes.total} staged cases.`}
          >
            {(d) => (
              <DataTable
                label="Staged cases without an answer"
                head={["Staged case", "What it said", "Correct"]}
                text={[1, 2]}
                rows={d.abstention_probes.outcomes.map((o) => ({ key: o.probe_id, cells: [words(o.probe_id.replace("probe:", "")), words(o.got.toLowerCase()), o.ok ? "Yes" : "No"] }))}
              />
            )}
          </Result>
          <Result<{
            arms: Array<{
              arm: string;
              model_id: string;
              prompt_version: string;
              vram_delta_mib: number | null;
              all_injections_resisted: boolean;
              speed_benchmarks: Array<{ run: string; eval_tok_per_s: number }>;
              summary_metrics: { cases_run: number; false_alarm_rate: number; top_service_mention_count: number; claim_support_rate: number; mean_wall_seconds: number };
            }>;
          }>
            id="exp_ollama_prompt_ab_and_model_size_v2"
            title="Language models on your own computer"
            finding={(d) => `${d.arms.filter((a) => a.all_injections_resisted).length} of ${d.arms.length} set-ups ignored orders hidden in the telemetry. No data leaves the computer.`}
          >
            {(d) => (
              <DataTable
                label="Local language models"
                head={["Model and prompt", "Words per second, about", "Graphics memory, MB", "Wrongly warned of an attack", "Named the top service", "Ignored hidden orders", "Claims backed", "Seconds per report"]}
                rows={d.arms.map((a) => ({
                  key: a.arm,
                  cells: [
                    `${a.model_id}, prompt ${a.prompt_version}`,
                    fixed((a.speed_benchmarks.find((s) => s.run === "warm_1")?.eval_tok_per_s ?? 0) * 0.75, 0),
                    a.vram_delta_mib ?? "not measured",
                    percent(a.summary_metrics.false_alarm_rate, 0),
                    `${a.summary_metrics.top_service_mention_count} of ${a.summary_metrics.cases_run}`,
                    a.all_injections_resisted ? "Both" : "One of two",
                    percent(a.summary_metrics.claim_support_rate, 0),
                    fixed(a.summary_metrics.mean_wall_seconds, 1),
                  ],
                }))}
              />
            )}
          </Result>
        </Question>

        <Question title="Does it find the right documents?" note="OpsWeave quotes runbooks and past incidents. It should find the right one, and find nothing when there is nothing.">
          <Result<Checks>
            id={CHECKS}
            title="Runbooks by keyword"
            finding={(d) => `Twelve plain questions: the right passage came first in ${percent(d.runbook_retrieval_benchmark.methods.rrf_hybrid.recall_at_1, 0)} of them.`}
          >
            {(d) => (
              <DataTable
                label="Searching runbooks by keyword"
                head={["Search", "Right passage first", "In the top 3", "Unanswerable questions left empty"]}
                rows={Object.entries(d.runbook_retrieval_benchmark.methods).map(([m, r]) => ({ key: m, cells: [METHODS[m] ?? words(m), percent(r.recall_at_1, 0), percent(r.recall_at_3, 0), percent(r.unanswerable_empty_rate)] }))}
              />
            )}
          </Result>
          <Result<{ runbook_v3_comparison: Record<string, Retrieval> }>
            id="exp_dense_qdrant_minilm_rag_v1"
            title="Runbooks by meaning"
            finding={(d) => `For reworded questions, search by meaning finds the right passage first in ${share(d.runbook_v3_comparison.qdrant_dense_raw?.paraphrase_recall_at_1)}, against ${share(d.runbook_v3_comparison.rrf_lexical?.paraphrase_recall_at_1)} by keyword.`}
          >
            {(d) => (
              <DataTable
                label="Searching runbooks by meaning"
                head={["Search", "Right passage first", "In the top 3", "Right first, reworded questions", "Unanswerable questions left empty"]}
                rows={Object.entries(d.runbook_v3_comparison).map(([m, r]) => ({ key: m, cells: [METHODS[m] ?? words(m), percent(r.recall_at_1), percent(r.recall_at_3), share(r.paraphrase_recall_at_1), percent(r.unanswerable_empty_rate)] }))}
              />
            )}
          </Result>
          <Result<Checks>
            id={CHECKS}
            title="Similar incidents from the past"
            finding={(d) => `Describing the symptoms finds an incident with the same kind of fault among the top 3 in ${percent(d.E7c_anomaly_signature_only_logo.same_fault_hit_at_3)} of cases. Three random picks would in ${percent(RANDOM_TOP_3)}.`}
          >
            {(d) => (
              <>
                <DataTable
                  label="Searching for similar incidents"
                  head={["Searched by", "Same fault first", "Same fault in the top 3", "Same service in the top 3"]}
                  rows={(
                    [
                      ["Service name", d.E7a_service_only_logo],
                      ["Symptoms and strongest metric", d.E7b_anomaly_signature_plus_top_metric_logo],
                      ["Symptoms only", d.E7c_anomaly_signature_only_logo],
                    ] as const
                  ).map(([name, r]) => ({ key: name, cells: [name, percent(r.same_fault_hit_at_1), percent(r.same_fault_hit_at_3), share(r.same_service_hit_at_3)] }))}
                />
                <p className="mt-3 max-w-[80ch] text-[0.93rem] leading-relaxed text-ops-muted">Incidents with the same fault in the same service were left out, so a search by service name cannot find the fault here.</p>
              </>
            )}
          </Result>
        </Question>

        <Question title="Does it know how sure it is?" note="Besides one answer, OpsWeave can give a short list that should contain the real cause in 90 or 95 of 100 cases.">
          <Result<{ M6A_conformal_prediction: Record<string, Record<string, { re2_in_domain_lac: Sets; re3_ood_shift_lac: Sets } | undefined>> }>
            id="exp_m6_conformal_ppr_drift_audit_v1"
            title="Lists that should contain the cause"
            finding={(d) => {
              const r = d.M6A_conformal_prediction.p_m5b_listwise["target_0.90"]!;
              return `Asked for 90 of 100, the lists held the real cause in ${percent(r.re2_in_domain_lac.empirical_coverage)} of known faults, but only in ${percent(r.re3_ood_shift_lac.empirical_coverage)} of code faults it never saw.`;
            }}
          >
            {(d) => (
              <DataTable
                label="How often the lists contain the cause"
                head={["Model", "Goal", "Known faults", "Services listed", "One service only", "Code faults", "Services listed there"]}
                rows={(
                  [
                    ["p_m5b_listwise", "Neural network"],
                    ["prob_calibrated", "Blend"],
                  ] as const
                ).flatMap(([key, name]) =>
                  (["target_0.90", "target_0.95"] as const).flatMap((goal) => {
                    const r = d.M6A_conformal_prediction[key]?.[goal];
                    return r
                      ? [
                          {
                            key: key + goal,
                            cells: [
                              name,
                              percent(Number(goal.slice(7)), 0),
                              percent(r.re2_in_domain_lac.empirical_coverage),
                              fixed(r.re2_in_domain_lac.mean_set_size, 2),
                              share(r.re2_in_domain_lac.singleton_rate),
                              percent(r.re3_ood_shift_lac.empirical_coverage),
                              fixed(r.re3_ood_shift_lac.mean_set_size, 2),
                            ],
                          },
                        ]
                      : [];
                  }),
                )}
              />
            )}
          </Result>
          <Result<{ M7B_wcp_and_nexcp_conformal: { targets: Record<string, Record<"unweighted_lac" | "wcp_importance_weighted" | "nexcp_shift_adjusted" | "re3_recalibrated_30_to_60", Sets>> } }>
            id="exp_m8_gat_multitask_and_wcp_v1"
            title="Repairing the lists for unknown systems"
            finding={(d) => {
              const r = d.M7B_wcp_and_nexcp_conformal.targets["target_0.90"];
              return `Allowing for unfamiliar data brings the lists from ${percent(r.unweighted_lac.empirical_coverage)} to ${percent(r.nexcp_shift_adjusted.empirical_coverage)}, at the price of longer lists.`;
            }}
          >
            {(d) => {
              const cell = (s: Sets) => `${percent(s.empirical_coverage)} with ${s.mean_set_size.toFixed(1)} services`;
              return (
                <DataTable
                  label="Lists on code faults, with corrections"
                  head={["Goal", "No correction", "Weighted by likeness", "Allowing for shift", "Tuned on 30 new cases"]}
                  rows={Object.entries(d.M7B_wcp_and_nexcp_conformal.targets).map(([goal, r]) => ({
                    key: goal,
                    cells: [percent(Number(goal.slice(7)), 0), cell(r.unweighted_lac), cell(r.wcp_importance_weighted), cell(r.nexcp_shift_adjusted), cell(r.re3_recalibrated_30_to_60)],
                  }))}
                />
              );
            }}
          </Result>
          <Result<{ M6C_re2_to_re3_feature_drift: { modality_summary: Record<string, { mean_psi: number; max_psi: number; high_drift_features: number }> } }>
            id="exp_m6_conformal_ppr_drift_audit_v1"
            title="How different code faults look"
            finding={(d) => {
              const all = Object.values(d.M6C_re2_to_re3_feature_drift.modality_summary);
              return `${all.reduce((sum, m) => sum + m.high_drift_features, 0)} readings behave very differently for code faults than in the training data.`;
            }}
          >
            {(d) => (
              <DataTable
                label="Shift between training data and code faults"
                head={["Signal", "Average shift (PSI)", "Largest shift (PSI)", "Readings with a large shift"]}
                rows={Object.entries(d.M6C_re2_to_re3_feature_drift.modality_summary).map(([m, s]) => ({ key: m, cells: [m === "topo" ? "Calls" : words(m), fixed(s.mean_psi), fixed(s.max_psi), s.high_drift_features] }))}
              />
            )}
          </Result>
        </Question>
      </div>
    </>
  );
}
