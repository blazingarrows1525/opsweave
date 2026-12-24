"use client";

import { Fragment, Suspense } from "react";
import { StateBanner } from "@/components/ui";
import { usePickedInvestigation } from "@/lib/queries";

function Picker() {
  const { items, id, pick } = usePickedInvestigation();
  if (!id) return null;
  // a link may lead to an investigation that is no longer among the latest
  const options = items.some((i) => i.investigation_id === id) ? items : [{ investigation_id: id, incident_id: id }, ...items];
  return (
    <label className="flex items-center gap-3 text-[0.95rem] text-ops-text [text-shadow:0_1px_10px_#000]">
      Incident
      <select value={id} onChange={(e) => pick(e.target.value)} className="field w-auto max-w-[min(70vw,340px)]">
        {options.map((i) => (
          <option key={i.investigation_id} value={i.investigation_id}>
            {i.incident_id}
          </option>
        ))}
      </select>
    </label>
  );
}

function Picked({ emptyText, children }: { emptyText: string; children: (id: string) => React.ReactNode }) {
  const { list, id } = usePickedInvestigation();
  if (id) return <Fragment key={id}>{children(id)}</Fragment>;
  return <StateBanner loading={list.isLoading} error={list.error} empty={!list.isLoading && !list.error} emptyText={emptyText} />;
}

/** Chooses the investigation a page shows. The choice is part of the address, so it can be linked to. */
export function InvestigationPicker() {
  return (
    <Suspense>
      <Picker />
    </Suspense>
  );
}

/** The part of a page that is about the chosen investigation. It starts afresh for every choice. */
export function ForPicked(props: { emptyText: string; children: (id: string) => React.ReactNode }) {
  return (
    <Suspense fallback={<StateBanner loading />}>
      <Picked {...props} />
    </Suspense>
  );
}
