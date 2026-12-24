import { useQuery } from "@tanstack/react-query";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useSyncExternalStore } from "react";
import { apiFetch, isBuiltAsDemo, isStaticSnapshotMode } from "@/lib/api";
import type { InvestigationReport, InvestigationSummary, SystemStatus } from "@/types/api";

const neverChanges = () => () => undefined;

/**
 * Whether the page shows the bundled demo data. Use this wherever it decides what is drawn: asking
 * `isStaticSnapshotMode` there would give the server and the browser different pages.
 */
export function useDemo(): boolean {
  return useSyncExternalStore(neverChanges, isStaticSnapshotMode, isBuiltAsDemo);
}

export function useRecentInvestigations() {
  return useQuery({
    queryKey: ["investigations-recent"],
    queryFn: () => apiFetch<{ items: InvestigationSummary[]; total: number }>("/api/v1/investigations?limit=25"),
  });
}

export function useSystemStatus() {
  return useQuery({ queryKey: ["system-status"], queryFn: () => apiFetch<SystemStatus>("/api/v1/system/status") });
}

export function useInvestigation(id: string) {
  return useQuery({
    queryKey: ["investigation", id],
    queryFn: () => apiFetch<InvestigationReport>(`/api/v1/investigations/${id}`),
    enabled: Boolean(id),
  });
}

/** Address of a page that shows one investigation, such as the Evidence Explorer. */
export const aboutInvestigation = (page: string, id: string) => `${page}?investigation=${encodeURIComponent(id)}`;

/** The investigation a page shows: the one named in the address, or else the latest. Needs `<Suspense>`. */
export function usePickedInvestigation() {
  const list = useRecentInvestigations();
  const asked = useSearchParams().get("investigation");
  const page = usePathname();
  const router = useRouter();
  const items = list.data?.items ?? [];
  return {
    list,
    items,
    id: asked || items[0]?.investigation_id || "",
    pick: (id: string) => router.replace(aboutInvestigation(page, id), { scroll: false }),
  };
}
