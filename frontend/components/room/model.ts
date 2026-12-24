import { shortName } from "@/lib/format";
import { signalOf, standsOut, type Signal } from "@/lib/signals";
import type { DependencyEdge, InvestigationReport, RankedCandidate } from "@/types/api";

export interface Finding {
  score: number;
  /** Compared with the strongest finding of the same signal in this incident, 0 to 1. Always 0 if it does not stand out. */
  share: number;
  summary: string;
}

export interface Service {
  id: string;
  /** Without the system prefix: `payment` for `shop:payment`. */
  name: string;
  candidate: RankedCandidate | null;
  findings: Partial<Record<Signal, Finding>>;
  callers: DependencyEdge[];
  callees: DependencyEdge[];
  /** Place in the machine room, in metres. Calls run from left to right. */
  x: number;
  z: number;
}

export interface RoomModel {
  services: Service[];
  /** Observed calls as pairs of indexes into `services`. */
  calls: Array<{ from: number; to: number; count: number }>;
}

/** `gap` is the way between columns in metres for a few services. Many always stand close together. */
export function buildRoom(report: Pick<InvestigationReport, "dependency_edges" | "ranked_candidates" | "timeline_events">, gap = 2.5): RoomModel {
  const edges = report.dependency_edges.filter((e) => e.caller_service_id !== e.callee_service_id);
  const ids = new Set<string>();
  for (const c of report.ranked_candidates) ids.add(c.service_id);
  for (const e of edges) ids.add(e.caller_service_id).add(e.callee_service_id);
  for (const ev of report.timeline_events) if (ev.service_id) ids.add(ev.service_id);

  const services: Service[] = [...ids].map((id) => ({
    id,
    name: shortName(id),
    candidate: report.ranked_candidates.find((c) => c.service_id === id) ?? null,
    findings: {},
    callers: edges.filter((e) => e.callee_service_id === id),
    callees: edges.filter((e) => e.caller_service_id === id),
    x: 0,
    z: 0,
  }));
  services.sort((a, b) => (a.candidate?.rank ?? 1e9) - (b.candidate?.rank ?? 1e9) || a.id.localeCompare(b.id));
  const at = new Map(services.map((s, i) => [s.id, i]));

  const strongest: Partial<Record<Signal, number>> = {};
  for (const ev of report.timeline_events) {
    const signal = signalOf(ev.kind);
    if (signal && ev.score) strongest[signal] = Math.max(strongest[signal] ?? 0, Math.abs(ev.score));
  }
  for (const ev of report.timeline_events) {
    const signal = signalOf(ev.kind);
    const service = ev.service_id ? services[at.get(ev.service_id)!] : undefined;
    if (!signal || !service || ev.score === undefined) continue;
    const share = standsOut(signal, ev.score) ? Math.abs(ev.score) / strongest[signal]! : 0;
    if (share >= (service.findings[signal]?.share ?? 0)) service.findings[signal] = { score: ev.score, share, summary: ev.summary };
  }

  const calls = edges.map((e) => ({ from: at.get(e.caller_service_id)!, to: at.get(e.callee_service_id)!, count: e.faulty_call_count }));
  place(services, calls, services.length <= 8 ? gap : 1.75);
  return { services, calls };
}

/** Callers stand to the left of the services they call; services at the same depth stand behind each other. */
function place(services: Service[], calls: RoomModel["calls"], gap: number) {
  const n = services.length;
  const next: number[][] = Array.from({ length: n }, () => []);
  for (const c of calls) next[c.from].push(c.to);

  // longest distance from an entry service, leaving out the calls that would close a loop
  const depth = new Array<number>(n).fill(0);
  const state = new Array<0 | 1 | 2>(n).fill(0);
  const order: number[] = [];
  const forward: number[][] = Array.from({ length: n }, () => []);
  const visit = (i: number) => {
    state[i] = 1;
    for (const to of next[i]) {
      if (state[to] === 1) continue;
      forward[i].push(to);
      if (state[to] === 0) visit(to);
    }
    state[i] = 2;
    order.push(i);
  };
  const entries = services.map((_, i) => i).sort((a, b) => services[a].callers.length - services[b].callers.length || next[b].length - next[a].length);
  for (const i of entries) if (state[i] === 0) visit(i);
  for (const i of order.reverse()) for (const to of forward[i]) depth[to] = Math.max(depth[to], depth[i] + 1);

  const perRow = Math.max(2, Math.min(6, Math.round(Math.sqrt(n * 1.2))));
  let x = 0;
  for (let d = 0; d <= Math.max(0, ...depth); d++) {
    // the most suspicious service of a group stands in front
    const group = services.map((_, i) => i).filter((i) => depth[i] === d).reverse();
    for (let from = 0; from < group.length; from += perRow) {
      const row = group.slice(from, from + perRow);
      row.forEach((i, k) => {
        services[i].x = x;
        services[i].z = (k - (row.length - 1) / 2) * 1.45;
      });
      x += from + perRow < group.length ? 1.1 : gap;
    }
  }
  const middle = (Math.min(...services.map((s) => s.x)) + Math.max(...services.map((s) => s.x))) / 2;
  for (const s of services) s.x -= middle;
}
