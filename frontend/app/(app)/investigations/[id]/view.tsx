"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Play, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Bars, MARK } from "@/components/charts";
import { Claim } from "@/components/claim";
import { IncidentRoom } from "@/components/room/incident-room";
import { Choice, PageHead, Plate, StateBanner, StatusChip } from "@/components/ui";
import { apiFetch, getSessionConfig, isStaticSnapshotMode } from "@/lib/api";
import { ms, shortName, when, words } from "@/lib/format";
import { dataNotes, duration, holdsBack, UPLOAD_ALARMS } from "@/lib/messages";
import { readingName } from "@/lib/readings";
import { aboutInvestigation, useDemo, useInvestigation } from "@/lib/queries";
import type { InvestigationReport, NodeTiming } from "@/types/api";

/** Something to keep in mind while reading the answer. */
function Caution({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="chip chip-warn mt-3 flex max-w-[82ch] items-start gap-2.5 whitespace-normal px-3.5 py-2.5 text-[0.95rem] leading-relaxed">
      <TriangleAlert className="mt-1 h-4 w-4 shrink-0" aria-hidden="true" />
      <div className="min-w-0 space-y-1">
        <p>{title}</p>
        <div className="space-y-1.5 font-normal text-ops-text">{children}</div>
      </div>
    </div>
  );
}

interface Attribution {
  conformal: { calibrated: boolean; target_90_set?: string[]; target_95_set?: string[] };
  treeshap: {
    available: boolean;
    service_id?: string;
    top_features?: Array<{ feature: string; modality: string; value: number; shap_logit: number }>;
  };
}

const and = (names: string[]) => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`);

function save(name: string, text: string, type: string) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
}

async function asMarkdown(report: InvestigationReport): Promise<string> {
  if (!isStaticSnapshotMode()) {
    const res = await fetch(`${getSessionConfig().baseUrl}/api/v1/investigations/${report.investigation_id}/export?format=markdown`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.text();
  }
  return [
    `# Postmortem of ${report.incident_id}`,
    "",
    `- **Investigation:** \`${report.investigation_id}\``,
    `- **Status:** \`${report.status}\``,
    `- **Summary:** ${report.summary}`,
    "- **Note:** Correlation is not causal certainty (`is_causal=False`). Read-only demo data.",
    "",
    "## Ranked services",
    ...report.ranked_candidates.slice(0, 10).map((c) => `${c.rank}. \`${c.service_id}\`, score ${c.score.toFixed(4)}`),
    "",
    "## Safe next checks",
    ...report.read_only_next_checks.map((check) => `- ${check}`),
    "",
  ].join("\n");
}

function Downloads({ report }: { report: InvestigationReport }) {
  const markdown = useMutation({ mutationFn: async () => save(`${report.investigation_id}-postmortem.md`, await asMarkdown(report), "text/markdown;charset=utf-8") });
  return (
    <div className="flex flex-wrap gap-3">
      <button type="button" className="key" onClick={() => markdown.mutate()}>
        <Download className="h-4 w-4" aria-hidden="true" /> Postmortem
      </button>
      <button type="button" className="key" onClick={() => save(`${report.investigation_id}.json`, JSON.stringify(report, null, 2), "application/json")}>
        <Download className="h-4 w-4" aria-hidden="true" /> JSON
      </button>
      {markdown.error && <p role="alert" className="w-full text-ops-bad">The download failed: {markdown.error.message}</p>}
    </div>
  );
}

/** Plays the stored steps back in order: streamed by the backend, or from the report in the demo. */
function Steps({ report }: { report: InvestigationReport }) {
  const [shown, setShown] = useState<NodeTiming[] | null>(null);
  const [playing, setPlaying] = useState(false);
  const steps = shown ?? report.node_timings;
  const slowest = Math.max(...report.node_timings.map((s) => s.duration_ms));

  function play() {
    setPlaying(true);
    setShown([]);
    const add = (step: NodeTiming) => setShown((before) => [...(before ?? []), step]);
    if (isStaticSnapshotMode()) {
      report.node_timings.forEach((step, i) => setTimeout(() => add(step), (i + 1) * 130));
      setTimeout(() => setPlaying(false), (report.node_timings.length + 1) * 130);
      return;
    }
    const events = new EventSource(`${getSessionConfig().baseUrl}/api/v1/investigations/${report.investigation_id}/events`);
    const stop = () => {
      events.close();
      setPlaying(false);
    };
    events.addEventListener("node", (e) => {
      const step = JSON.parse((e as MessageEvent<string>).data) as Partial<NodeTiming>;
      if (step.node) add({ node: step.node, duration_ms: Number(step.duration_ms ?? 0), status: step.status ?? "ok" });
    });
    events.addEventListener("complete", stop);
    events.onerror = () => {
      stop();
      setShown(null);
    };
  }

  return (
    <Plate
      title="How the answer was made"
      note="The steps in the order they ran. The slowest one is highlighted."
      action={
        <button type="button" className="key key-small" disabled={playing} onClick={play}>
          <Play className="h-4 w-4" aria-hidden="true" /> {playing ? "Playing" : "Play the steps"}
        </button>
      }
    >
      <div style={{ minHeight: report.node_timings.length * 32 }}>
        <Bars
          label="Duration of each step in milliseconds"
          max={slowest}
          format={ms}
          rows={steps.map((s) => ({ name: words(s.node), values: [s.duration_ms], color: s.duration_ms === slowest ? MARK.main : MARK.rest }))}
        />
      </div>
    </Plate>
  );
}

function Review({ report }: { report: InvestigationReport }) {
  const client = useQueryClient();
  const [notes, setNotes] = useState("");
  const review = useMutation({
    mutationFn: (decision: "approve" | "reject") =>
      apiFetch<InvestigationReport>(`/api/v1/investigations/${report.investigation_id}/review`, { method: "POST", body: JSON.stringify({ decision, notes }) }),
    onSuccess: (updated) => client.setQueryData(["investigation", report.investigation_id], updated),
  });
  return (
    <Plate title="This answer waits for you" note="If you approve it, the report is published with its own evidence status. If you reject it, the answer is withdrawn.">
      <label className="block space-y-1.5">
        <span className="font-semibold">Reason for your decision</span>
        <input maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} className="field" />
      </label>
      <div className="mt-4 flex flex-wrap items-center gap-3 pb-1">
        <button type="button" className="key key-go" disabled={review.isPending} onClick={() => review.mutate("approve")}>
          Approve
        </button>
        <button type="button" className="key" disabled={review.isPending} onClick={() => review.mutate("reject")}>
          Reject
        </button>
        {review.error && <p role="alert" className="text-ops-bad">{review.error.message}</p>}
      </div>
    </Plate>
  );
}

const VERDICTS = [
  { id: "confirmed", name: "It was right" },
  { id: "rejected", name: "It was wrong" },
  { id: "inconclusive", name: "Not clear" },
] as const;

function Feedback({ id }: { id: string }) {
  const demo = useDemo();
  const [verdict, setVerdict] = useState<(typeof VERDICTS)[number]["id"]>("confirmed");
  const [notes, setNotes] = useState("");
  const send = useMutation({
    mutationFn: () => apiFetch("/api/v1/feedback", { method: "POST", body: JSON.stringify({ investigation_id: id, verdict, notes }) }),
    onSuccess: () => setNotes(""),
  });
  if (demo) {
    return (
      <Plate title="Was the answer right?">
        <p>
          This demo stores nothing.{" "}
          <Link href="/settings" className="underline decoration-white/40 underline-offset-4 hover:decoration-ops-accent">
            Connect your own backend
          </Link>{" "}
          to record what the cause turned out to be.
        </p>
      </Plate>
    );
  }
  return (
    <Plate title="Was the answer right?" note="Tell OpsWeave what the cause turned out to be. Your verdict is stored next to the report.">
      <form
        className="flex flex-wrap items-center gap-3 pb-1"
        onSubmit={(e) => {
          e.preventDefault();
          send.mutate();
        }}
      >
        <Choice label="Verdict" options={VERDICTS} value={verdict} onChange={setVerdict} />
        <input aria-label="What was the cause?" maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="What was the cause?" className="field min-w-[min(100%,240px)] flex-1" />
        <button type="submit" className="key" disabled={send.isPending}>
          Save
        </button>
        <p role="status" className="w-full text-ops-muted">{send.isSuccess && "Saved."}</p>
        {send.error && <p role="alert" className="w-full text-ops-bad">{send.error.message}</p>}
      </form>
    </Plate>
  );
}

export function View({ id }: { id: string }) {
  const query = useInvestigation(id);
  const attribution = useQuery({ queryKey: ["investigation-attribution", id], queryFn: () => apiFetch<Attribution>(`/api/v1/investigations/${id}/attribution`) });
  const report = query.data;
  const top = report?.ranked_candidates[0];
  const about = report && dataNotes(report);
  const sets = attribution.data?.conformal;
  const reasons = attribution.data?.treeshap;

  return (
    <>
      <PageHead title={report?.incident_id ?? "Investigation"} action={report && <Downloads report={report} />}>
        {report && top
          ? report.status === "SUPPORTED_HYPOTHESIS"
            ? `Look at ${shortName(top.service_id)} first: it ranks highest, and the evidence backs that. Correlation is not causal certainty.`
            : `${shortName(top.service_id)} ranks highest, but OpsWeave does not stand behind that answer. Correlation is not causal certainty.`
          : "What OpsWeave found in this incident, and the evidence for it."}
      </PageHead>
      <StateBanner loading={query.isLoading} error={query.error} />
      {report && (
        <div className="space-y-8">
          <div>
            <p className="flex flex-wrap items-center gap-x-5 gap-y-2">
              <StatusChip status={report.status} />
              <span className="text-ops-muted">
                {when(report.created_at_utc)}, read from {and(report.data_availability) || "no telemetry"}
              </span>
            </p>
            {report.abstention_reason && (
              <Caution title="Why it holds back">
                {holdsBack(report.abstention_reason).map((sentence) => (
                  <p key={sentence}>{sentence}</p>
                ))}
              </Caution>
            )}
            {about?.baseline !== undefined && (
              <Caution title={`Only ${duration(about.baseline)} of data before the alert`}>
                <p>OpsWeave learns what is normal from that time. With less than 10 minutes of it, a false alarm is more likely, so check the evidence below with extra care.</p>
                <p>{UPLOAD_ALARMS}</p>
              </Caution>
            )}
            {about && about.notes.length > 0 && (
              <Caution title="About the data">
                {about.notes.map((note) => (
                  <p key={note}>{note}</p>
                ))}
              </Caution>
            )}
            <IncidentRoom report={report} linked={false} />
          </div>

          {about && about.disagreements.length > 0 && (
            <Plate title="The signals point at different services" note="Take this as a hint to look at each of them. In tests on real faults, one of the services named here was usually the cause.">
              <ul className="list-disc space-y-1 pl-5">
                {about.disagreements.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            </Plate>
          )}

          <div className="grid items-start gap-8 xl:grid-cols-2">
            <Plate title="Ranking" note={top?.score_is_probability ? "Scores from 0 to 1, set so that they match how often the ranker was right in tests. They are no proof of cause." : "Scores for comparing the services with each other. They are not probabilities."}>
              {report.ranked_candidates.length === 0 ? (
                <p className="text-ops-muted">No service was ranked.</p>
              ) : (
                <Bars
                  label="Score of each service"
                  max={Math.max(1, top!.score)}
                  format={(v) => v.toFixed(3)}
                  rows={report.ranked_candidates.slice(0, 10).map((c) => ({ name: c.service_id, values: [c.score], color: c.rank === 1 ? MARK.main : MARK.rest }))}
                />
              )}
            </Plate>
            <div className="space-y-8">
              <Plate title="What to check next" note="Every check only reads. OpsWeave never changes your systems.">
                <ol className="list-decimal space-y-2 pl-5 leading-relaxed">
                  {report.read_only_next_checks.map((check) => (
                    <li key={check}>{check}</li>
                  ))}
                </ol>
              </Plate>
              {sets?.calibrated && (
                <Plate title="How sure it is" note="For incidents like the ones it learned from, the real cause is in the list that often. For new kinds of faults it is less often.">
                  <dl className="grid gap-3 sm:grid-cols-2">
                    {([["In 90 of 100 incidents", sets.target_90_set], ["In 95 of 100 incidents", sets.target_95_set]] as const).map(([label, names]) => (
                      <div key={label} className="well px-4 py-3">
                        <dt className="text-ops-muted">{label}</dt>
                        <dd className="text-[1.15rem] font-semibold text-ops-lamp [overflow-wrap:anywhere]">{and((names ?? []).map(shortName)) || "No service, so it stays silent"}</dd>
                      </div>
                    ))}
                  </dl>
                </Plate>
              )}
            </div>
          </div>

          <Plate
            title="What it claims, and what backs it"
            action={
              <Link href={aboutInvestigation("/evidence", id)} className="key key-small">
                Open the records
              </Link>
            }
          >
            <ul className="space-y-2.5">
              {report.verified_claims.map((claim) => (
                <Claim key={claim.claim_id} claim={claim} records={report.evidence_items} />
              ))}
            </ul>
          </Plate>

          {reasons?.available && reasons.top_features && (
            <Plate title={`What moved ${shortName(reasons.service_id ?? "the top service")} up or down`} note="The readings that changed its score most. Right of the line speaks for this service, left of it against.">
              <Bars
                label="Effect of each reading on the score"
                format={(v) => `${v >= 0 ? "+" : ""}${v.toFixed(2)}`}
                rows={reasons.top_features.slice(0, 8).map((f) => ({ name: readingName(f.feature), note: f.feature, values: [f.shap_logit], color: f.shap_logit >= 0 ? MARK.main : MARK.against }))}
              />
            </Plate>
          )}

          {report.node_timings.length > 0 && <Steps report={report} />}
          {report.status === "REQUIRES_HUMAN_REVIEW" && <Review report={report} />}
          {["approved", "rejected"].includes(report.human_review_status) && (
            <Plate title={report.human_review_status === "approved" ? "A person approved this answer" : "A person rejected this answer"}>
              {report.human_review_notes && <p>{report.human_review_notes}</p>}
            </Plate>
          )}
          <Feedback id={id} />
        </div>
      )}
    </>
  );
}
