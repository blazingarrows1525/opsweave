"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { apiFetch, getSessionConfig, isStaticSnapshotMode } from "@/lib/api";
import { EChartsBox } from "@/components/echarts-box";
import { ClaimKindBadge, PageHeader, StateBanner, StatusBadge } from "@/components/ui";
import type { InvestigationReport } from "@/types/api";

export default function InvestigationWorkspacePage() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const [verdict, setVerdict] = useState<"confirmed" | "rejected" | "inconclusive">("confirmed");
  const [notes, setNotes] = useState("");
  const [savedMsg, setSavedMsg] = useState("");
  const [sseNodes, setSseNodes] = useState<Array<{ node: string; duration_ms: number }>>([]);
  const [replaying, setReplaying] = useState(false);

  async function replaySseTrace() {
    if (!id || replaying) return;
    setReplaying(true);
    setSseNodes([]);
    if (isStaticSnapshotMode()) {
      const timings = (rep?.node_timings ?? []) as Array<{ node: string; duration_ms: number }>;
      timings.forEach((t, idx) => {
        setTimeout(() => {
          setSseNodes((prev) => [...prev, { node: String(t.node), duration_ms: Number(t.duration_ms ?? 0) }]);
          if (idx === timings.length - 1) setReplaying(false);
        }, (idx + 1) * 45);
      });
      if (timings.length === 0) setReplaying(false);
      return;
    }
    const base = getSessionConfig().baseUrl;
    try {
      const es = new EventSource(`${base}/api/v1/investigations/${id}/events`);
      es.addEventListener("node", (ev) => {
        try {
          const obj = JSON.parse((ev as MessageEvent).data) as { node?: string; duration_ms?: number };
          if (obj.node) {
            setSseNodes((prev) => [...prev, { node: String(obj.node), duration_ms: Number(obj.duration_ms ?? 0) }]);
          }
        } catch {
          // ignore malformed event frames
        }
      });
      es.addEventListener("complete", () => {
        es.close();
        setReplaying(false);
      });
      es.onerror = () => {
        es.close();
        setReplaying(false);
      };
    } catch {
      setReplaying(false);
    }
  }

  const q = useQuery({
    queryKey: ["investigation", id],
    queryFn: () => apiFetch<InvestigationReport>(`/api/v1/investigations/${id}`),
    enabled: Boolean(id),
  });

  const attrQ = useQuery({
    queryKey: ["investigation-attr", id],
    queryFn: () =>
      apiFetch<{
        conformal: {
          calibrated: boolean;
          target_90_set?: string[];
          target_90_size?: number;
          target_95_set?: string[];
          target_95_size?: number;
          warning?: string;
        };
        treeshap: {
          available: boolean;
          service_id?: string;
          model_explained?: string;
          modality_contributions?: Record<string, number>;
          top_features?: Array<{ feature: string; modality: string; value: number; shap_logit: number }>;
        };
      }>(`/api/v1/investigations/${id}/attribution`),
    enabled: Boolean(id),
  });

  const fbMut = useMutation({
    mutationFn: () =>
      apiFetch("/api/v1/feedback", {
        method: "POST",
        body: JSON.stringify({ investigation_id: id, verdict, notes }),
      }),
    onSuccess: () => {
      setSavedMsg("Feedback persisted to backend audit store.");
      setNotes("");
    },
  });

  const qc = useQueryClient();
  const [reviewNotes, setReviewNotes] = useState("");
  const reviewMut = useMutation({
    mutationFn: (decision: "approve" | "reject") =>
      apiFetch<InvestigationReport>(`/api/v1/investigations/${id}/review`, {
        method: "POST",
        body: JSON.stringify({ decision, notes: reviewNotes }),
      }),
    onSuccess: (updated) => qc.setQueryData(["investigation", id], updated),
  });

  const rep = q.data;

  function exportJson() {
    if (!rep) return;
    const blob = new Blob([JSON.stringify(rep, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${rep.investigation_id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function exportMarkdown() {
    if (!rep) return;
    let md = "";
    if (isStaticSnapshotMode()) {
      md = [
        `# OpsWeave Incident Post-Mortem — \`${rep.investigation_id}\``,
        "",
        `- **Incident:** \`${rep.incident_id}\` | **Status:** \`${rep.status}\``,
        `- **Summary:** ${rep.summary}`,
        "- **Notice:** Static read-only snapshot (`is_causal=False`).",
        "",
        "## Ranked Candidates",
        ...rep.ranked_candidates.slice(0, 10).map((c) => `- #${c.rank} \`${c.service_id}\`: \`${c.score.toFixed(4)}\``),
        "",
        "## Safe Read-Only Next Checks",
        ...rep.read_only_next_checks.map((c) => `- ${c}`),
      ].join("\n");
    } else {
      const base = getSessionConfig().baseUrl;
      const resp = await fetch(`${base}/api/v1/investigations/${rep.investigation_id}/export?format=markdown`);
      if (!resp.ok) return;
      md = await resp.text();
    }
    const blob = new Blob([md], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${rep.investigation_id}-postmortem.md`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="max-w-7xl mx-auto">
      <PageHeader
        title={`Investigation ${id}`}
        subtitle={rep ? `${rep.incident_id} | modalities: ${rep.data_availability.join(", ") || "none"}` : "Loading persisted report"}
        action={
          rep ? (
            <div className="flex flex-wrap gap-2">
              <Link href="/topology" className="px-3 py-1.5 rounded border border-sky-400/40 bg-sky-500/10 hover:bg-sky-500/20 text-sky-200 text-xs font-mono">Inspect 3D Topology</Link>
              <button
                type="button"
                onClick={exportMarkdown}
                className="px-3 py-1.5 rounded border border-ops-accent/50 bg-ops-accent/10 hover:bg-ops-accent/20 text-ops-accent text-xs font-mono"
              >
                Export Post-Mortem (.md)
              </button>
              <button
                type="button"
                onClick={exportJson}
                className="px-3 py-1.5 rounded border border-ops-border bg-ops-panel hover:bg-ops-panelAlt text-xs font-mono"
              >
                Export JSON
              </button>
            </div>
          ) : undefined
        }
      />
      <StateBanner loading={q.isLoading} error={q.error} />
      {rep && (
        <div className="space-y-6">
          <div className="rounded-lg border border-ops-border bg-ops-panel p-5 space-y-3">
            <div className="flex flex-wrap items-center gap-3">
              <StatusBadge status={rep.status} />
              <span className="text-xs font-mono text-ops-muted">
                graph={rep.graph_version} | provider={rep.provider_name} | model={rep.model_id}
              </span>
            </div>
            <p className="text-sm text-ops-text">{rep.summary}</p>
            {rep.warnings?.some((w) => w.includes("ADR-0012")) && (
              <div className="text-xs font-mono text-amber-200 bg-amber-500/10 border border-amber-400/35 rounded-lg p-3 space-y-1">
                <p className="font-semibold">Cross-Modality Leader Disagreement (Advisory · ADR-0012)</p>
                {rep.warnings
                  .filter((w) => w.includes("ADR-0012"))
                  .map((w, i) => (
                    <p key={i}>{w}</p>
                  ))}
                <p className="text-[10.5px] text-amber-200/80">
                  Non-abstaining warning: across 360 real faults, 21/29 disagreements contained the true root cause among the differing modality leaders.
                </p>
              </div>
            )}
            {rep.abstention_reason && (
              <p className="text-xs font-mono text-amber-300 bg-amber-500/10 border border-amber-500/30 rounded p-2.5">
                Abstention / Gate Reason: {rep.abstention_reason}
              </p>
            )}
          </div>

          <div className="grid lg:grid-cols-2 gap-6">
            <section className="rounded-lg border border-ops-border bg-ops-panel p-5">
              <h2 className="text-sm font-semibold mb-3">Ranked Candidates (Score != Proven Cause)</h2>
              {rep.ranked_candidates.length === 0 ? (
                <p className="text-xs text-ops-muted">No candidates ranked.</p>
              ) : (
                <table className="w-full text-xs font-mono">
                  <thead className="text-ops-muted border-b border-ops-border">
                    <tr>
                      <th className="py-1.5 text-left">#</th>
                      <th className="py-1.5 text-left">Service</th>
                      <th className="py-1.5 text-right">Score</th>
                      <th className="py-1.5 text-right">Type</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-ops-border/50">
                    {rep.ranked_candidates.slice(0, 10).map((c) => (
                      <tr key={c.service_id}>
                        <td className="py-1.5">{c.rank}</td>
                        <td className="py-1.5">{c.service_id}</td>
                        <td className="py-1.5 text-right">{c.score.toFixed(4)}</td>
                        <td className="py-1.5 text-right text-ops-muted">
                          {c.score_is_probability ? "calibrated_prob" : "ranking_score"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>

            <section className="rounded-lg border border-ops-border bg-ops-panel p-5">
              <h2 className="text-sm font-semibold mb-3">Verified Claims & Provenance</h2>
              <div className="space-y-3">
                {rep.verified_claims.map((vc) => (
                  <div key={vc.claim_id} className="rounded border border-ops-border bg-ops-panelAlt/40 p-3 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <ClaimKindBadge kind={vc.claim_kind} />
                      <span className={`text-[10px] font-mono ${vc.supported ? "text-emerald-300" : "text-rose-300"}`}>
                        {vc.supported ? "VERIFIED" : "UNSUPPORTED"}
                      </span>
                    </div>
                    <p className="text-xs text-ops-text">{vc.claim_text}</p>
                    <p className="text-[11px] font-mono text-ops-muted break-all">
                      refs: {vc.resolved_evidence_ids.join(", ") || "none"}
                      {vc.unresolved_evidence_ids.length > 0 && ` | UNRESOLVED: ${vc.unresolved_evidence_ids.join(", ")}`}
                    </p>
                  </div>
                ))}
              </div>
            </section>
          </div>

          {attrQ.data && (attrQ.data.conformal.calibrated || attrQ.data.treeshap.available) && (
            <div className="grid lg:grid-cols-2 gap-6">
              {attrQ.data.conformal.calibrated && (
                <section className="rounded-lg border border-ops-border bg-ops-panel p-5 space-y-2">
                  <h2 className="text-sm font-semibold">Split-Conformal Prediction Sets (RE2-Calibrated LAC)</h2>
                  <p className="text-xs text-ops-muted">{attrQ.data.conformal.warning}</p>
                  <div className="text-xs font-mono space-y-1.5 pt-1">
                    <p>
                      <span className="text-ops-muted">90% target (size={attrQ.data.conformal.target_90_size}):</span>{" "}
                      <span className="text-emerald-300">
                        {attrQ.data.conformal.target_90_set?.join(", ") || "empty (abstain)"}
                      </span>
                    </p>
                    <p>
                      <span className="text-ops-muted">95% target (size={attrQ.data.conformal.target_95_size}):</span>{" "}
                      <span className="text-sky-300">
                        {attrQ.data.conformal.target_95_set?.join(", ") || "empty (abstain)"}
                      </span>
                    </p>
                  </div>
                </section>
              )}
              {attrQ.data.treeshap.available && attrQ.data.treeshap.top_features && (
                <section className="rounded-lg border border-ops-border bg-ops-panel p-5">
                  <h2 className="text-sm font-semibold mb-1">
                    Native TreeSHAP Attribution ({attrQ.data.treeshap.service_id})
                  </h2>
                  <p className="text-[11px] font-mono text-ops-muted mb-2">
                    {attrQ.data.treeshap.model_explained} |{" "}
                    {Object.entries(attrQ.data.treeshap.modality_contributions ?? {})
                      .map(([k, v]) => `${k}=${v >= 0 ? "+" : ""}${v.toFixed(2)}`)
                      .join(" · ")}
                  </p>
                  <EChartsBox
                    height={230}
                    option={{
                      backgroundColor: "transparent",
                      tooltip: { trigger: "axis" },
                      grid: { left: 150, right: 20, top: 12, bottom: 26 },
                      xAxis: { type: "value", axisLabel: { color: "#94a3b8" } },
                      yAxis: {
                        type: "category",
                        data: [...attrQ.data.treeshap.top_features].slice(0, 8).reverse().map((f) => f.feature),
                        axisLabel: { color: "#cbd5e1", fontSize: 10 },
                      },
                      series: [
                        {
                          type: "bar",
                          data: [...attrQ.data.treeshap.top_features]
                            .slice(0, 8)
                            .reverse()
                            .map((f) => ({
                              value: f.shap_logit,
                              itemStyle: { color: f.shap_logit >= 0 ? "#34d399" : "#fb7185" },
                            })),
                        },
                      ],
                    }}
                  />
                </section>
              )}
            </div>
          )}

          <section className="rounded-lg border border-ops-border bg-ops-panel p-5">
            <h2 className="text-sm font-semibold mb-2">Safe Read-Only Next Checks</h2>
            <ul className="list-disc list-inside text-xs text-ops-muted space-y-1">
              {rep.read_only_next_checks.map((chk) => <li key={chk}>{chk}</li>)}
            </ul>
          </section>

          <section className="rounded-lg border border-ops-border bg-ops-panel p-5 space-y-3">
            <div className="flex items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold">Live SSE Node Execution Replay</h2>
                <p className="text-xs text-ops-muted">Streams persisted LangGraph node timings from /api/v1/investigations/{id}/events.</p>
              </div>
              <button
                type="button"
                onClick={replaySseTrace}
                disabled={replaying}
                className="px-3 py-1.5 rounded border border-sky-400/40 bg-sky-500/10 hover:bg-sky-500/20 text-sky-300 text-xs font-mono disabled:opacity-50"
              >
                {replaying ? "Streaming..." : "Replay Node Trace"}
              </button>
            </div>
            {sseNodes.length > 0 && (
              <div className="space-y-1.5 font-mono text-[11px]">
                {sseNodes.map((n, idx) => {
                  const maxMs = Math.max(...sseNodes.map((x) => x.duration_ms), 1);
                  const pct = Math.max(4, Math.round((n.duration_ms / maxMs) * 100));
                  return (
                    <div key={`${n.node}-${idx}`} className="flex items-center gap-3">
                      <span className="w-44 truncate text-ops-muted">{idx + 1}. {n.node}</span>
                      <div className="flex-1 h-2 bg-ops-panelAlt rounded overflow-hidden">
                        <div className="h-full bg-ops-accent" style={{ width: `${pct}%` }} />
                      </div>
                      <span className="w-16 text-right text-ops-text">{n.duration_ms.toFixed(1)}ms</span>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {rep.status === "REQUIRES_HUMAN_REVIEW" && (
            <section className="rounded-lg border border-purple-500/40 bg-ops-panel p-5">
              <h2 className="text-sm font-semibold mb-1">Analyst Review Required</h2>
              <p className="text-xs text-ops-muted mb-3">
                This investigation is paused. Approving publishes the report with its original evidence status;
                rejecting withdraws the hypothesis.
              </p>
              <div className="flex flex-wrap gap-3">
                <input
                  type="text"
                  aria-label="Review notes"
                  value={reviewNotes}
                  onChange={(e) => setReviewNotes(e.target.value)}
                  placeholder="Reason for your decision..."
                  className="flex-1 min-w-[200px] rounded bg-ops-panelAlt border border-ops-border px-3 py-1.5 text-xs"
                />
                <button
                  type="button"
                  onClick={() => reviewMut.mutate("approve")}
                  disabled={reviewMut.isPending}
                  className="px-4 py-1.5 rounded bg-ops-accent text-slate-950 font-medium text-xs"
                >
                  Approve
                </button>
                <button
                  type="button"
                  onClick={() => reviewMut.mutate("reject")}
                  disabled={reviewMut.isPending}
                  className="px-4 py-1.5 rounded border border-rose-500/50 text-rose-200 font-medium text-xs"
                >
                  Reject
                </button>
              </div>
              {reviewMut.error && <p className="text-xs text-rose-300 mt-2">{reviewMut.error.message}</p>}
            </section>
          )}

          {["approved", "rejected"].includes(rep.human_review_status) && (
            <section className="rounded-lg border border-ops-border bg-ops-panel p-5">
              <h2 className="text-sm font-semibold mb-1">Analyst Review</h2>
              <p className="text-xs text-ops-muted">
                <span className="text-ops-text">{rep.human_review_status}</span>
                {rep.human_review_notes ? ` — ${rep.human_review_notes}` : ""}
              </p>
            </section>
          )}

          <section className="rounded-lg border border-ops-border bg-ops-panel p-5">
            <h2 className="text-sm font-semibold mb-3">Submit Analyst Feedback</h2>
            <div className="flex flex-wrap gap-3 items-start">
              <select
                aria-label="Verdict"
                value={verdict}
                onChange={(e) => setVerdict(e.target.value as "confirmed" | "rejected" | "inconclusive")}
                className="rounded bg-ops-panelAlt border border-ops-border px-3 py-1.5 text-xs"
              >
                <option value="confirmed">confirmed</option>
                <option value="rejected">rejected</option>
                <option value="inconclusive">inconclusive</option>
              </select>
              <input
                type="text"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                aria-label="Analyst rationale"
                placeholder="Optional analyst rationale..."
                className="flex-1 min-w-[200px] rounded bg-ops-panelAlt border border-ops-border px-3 py-1.5 text-xs"
              />
              <button
                type="button"
                onClick={() => fbMut.mutate()}
                disabled={fbMut.isPending}
                className="px-4 py-1.5 rounded bg-ops-accent text-slate-950 font-medium text-xs"
              >
                Save Feedback
              </button>
            </div>
            {savedMsg && <p className="text-xs text-emerald-300 mt-2">{savedMsg}</p>}
            {fbMut.error && <p className="text-xs text-rose-300 mt-2">{fbMut.error.message}</p>}
          </section>
        </div>
      )}
    </div>
  );
}