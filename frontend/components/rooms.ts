import type { Metadata } from "next";

/** The ten pages of the app, in the order of the sidebar: daily work first, then the record of how it was tested. */
export interface Room {
  href: string;
  title: string;
  /** What you can do there, in one plain sentence. */
  line: string;
  /** File name in public/photos, without the ending. */
  photo: string;
  /** Shows how OpsWeave was tested, which nobody needs for daily work. */
  tests?: boolean;
}

export const ROOMS: Room[] = [
  { href: "/command", title: "Command Centre", line: "See what is going on and what to look at first.", photo: "discover" },
  { href: "/workbench", title: "Evidence Gate", line: "Check a draft report, compare a release, and find the gaps in your telemetry.", photo: "fermilab" },
  { href: "/topology", title: "Service Topology", line: "Walk around the services of an incident and open the ones that failed.", photo: "fibre-spin" },
  { href: "/telemetry", title: "Telemetry Explorer", line: "Compare what the metrics, logs and traces of one incident show.", photo: "noirlab-blue" },
  { href: "/incidents", title: "Incident Explorer", line: "Browse recorded incidents from the RCAEval benchmark.", photo: "noirlab-drives" },
  { href: "/evidence", title: "Evidence Explorer", line: "Read the exact records each answer rests on.", photo: "noirlab-mixed" },
  { href: "/knowledge", title: "Knowledge Centre", line: "Search runbooks, postmortems and past incidents.", photo: "wikimedia-bays" },
  { href: "/settings", title: "Settings", line: "Connect your own backend and check its health.", photo: "noirlab-rack" },
  { href: "/evaluation", title: "Evaluation Studio", line: "Check how often it is right, and how often it stays silent.", photo: "tryton", tests: true },
  { href: "/models", title: "Model Laboratory", line: "Read the data and the raw results behind every score.", photo: "suiren2", tests: true },
];

/** The page a path belongs to. Single investigations are part of the Incident Explorer. */
export function roomFor(pathname: string): Room | undefined {
  const path = pathname.startsWith("/investigations") ? "/incidents" : pathname;
  return ROOMS.find((room) => path === room.href || path.startsWith(`${room.href}/`));
}

/** Browser title and description of a page. */
export function roomMetadata(href: string): Metadata {
  const room = ROOMS.find((r) => r.href === href);
  return { title: room?.title, description: room?.line };
}
