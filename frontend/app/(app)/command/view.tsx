"use client";

import Link from "next/link";
import { PhotoCards } from "@/components/photo-cards";
import { IncidentRoom } from "@/components/room/incident-room";
import { ROOMS } from "@/components/rooms";
import { PageHead, Plate, Readouts, StateBanner, StatusChip } from "@/components/ui";
import { shortName, when } from "@/lib/format";
import { useInvestigation, useRecentInvestigations, useSystemStatus } from "@/lib/queries";
import type { InvestigationSummary } from "@/types/api";

const NEXT = ["/incidents", "/evidence", "/evaluation"];

function Investigation({ item }: { item: InvestigationSummary }) {
  return (
    <li className="sled">
      <Link href={`/investigations/${item.investigation_id}`} className="flex flex-wrap items-center gap-x-6 gap-y-1.5 rounded-[7px] px-4 py-3.5">
        <b className="min-w-[min(100%,250px)] font-semibold text-ops-lamp [overflow-wrap:anywhere]">{item.incident_id}</b>
        <span className="min-w-[200px] flex-1 text-[0.95rem]">
          {item.top_candidate_service_id ? `${shortName(item.top_candidate_service_id)} ranks first, score ${item.top_candidate_score?.toFixed(2)}` : "No service was ranked first"}
        </span>
        <StatusChip status={item.status} />
        <span className="text-[0.92rem] text-ops-muted">{when(item.created_at_utc)}</span>
      </Link>
    </li>
  );
}

export function View() {
  const recent = useRecentInvestigations();
  const latest = recent.data?.items[0];
  const report = useInvestigation(latest?.investigation_id ?? "");
  const status = useSystemStatus();
  const s = status.data;
  // the rest follows once the room stands, or it would jump down when the room arrives
  const loading = recent.isLoading || report.isLoading;

  return (
    <>
      <PageHead
        title="Command Centre"
        action={
          <Link href="/incidents" className="key key-go">
            Investigate an incident
          </Link>
        }
      >
        The latest incident in 3D, what OpsWeave found in it, and what it knows so far.
      </PageHead>
      <StateBanner
        loading={loading}
        error={recent.error || report.error}
        empty={recent.data?.items.length === 0}
        emptyText="Nothing has been investigated yet. Pick an incident to start, and its services will stand here."
      />

      {!loading && (
        <div className="space-y-10">
          {report.data && latest && (
            <section aria-labelledby="latest">
              <div className="mb-1 flex flex-wrap items-center gap-x-5 gap-y-2">
                <h2 id="latest" className="text-[1.5rem] font-[700] tracking-[-0.015em] text-ops-lamp [overflow-wrap:anywhere]">
                  {latest.incident_id}
                </h2>
                <StatusChip status={latest.status} />
                <Link href={`/investigations/${latest.investigation_id}`} className="key key-small ml-auto">
                  Read the full report
                </Link>
              </div>
              <IncidentRoom report={report.data} />
            </section>
          )}

          {s && (
            <Readouts
              items={[
                { label: "Incidents on file", value: s.incidents_indexed.toLocaleString("en-GB") },
                { label: "Investigated", value: s.investigations_stored.toLocaleString("en-GB") },
                {
                  label: "Pages in the library",
                  value: (s.runbook_chunks + s.historical_chunks + (s.postmortem_chunks ?? 0)).toLocaleString("en-GB"),
                  note: `${s.runbook_chunks} from runbooks, ${s.historical_chunks} past incidents, ${s.postmortem_chunks ?? 0} from postmortems`,
                },
                { label: "Experiments", value: s.experiments_available.toLocaleString("en-GB"), note: "each with its data and results" },
              ]}
            />
          )}

          {recent.data && recent.data.items.length > 0 && (
            <Plate title="Recent investigations">
              <ul className="space-y-2.5">
                {recent.data.items.slice(0, 10).map((item) => (
                  <Investigation key={item.investigation_id} item={item} />
                ))}
              </ul>
            </Plate>
          )}

          <section aria-labelledby="next">
            <h2 id="next" className="mb-4 text-[1.5rem] font-[700] tracking-[-0.015em] text-ops-lamp">
              Look further
            </h2>
            <PhotoCards rooms={ROOMS.filter((room) => NEXT.includes(room.href))} />
          </section>
        </div>
      )}
    </>
  );
}
