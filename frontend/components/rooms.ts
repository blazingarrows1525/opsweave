import type { Metadata } from "next";

/** The ten pages of the app, in the order of the sidebar. Shared by the landing page and the app shell. */
export interface Room {
  href: string;
  title: string;
  /** What you can do there, in one plain sentence. */
  line: string;
  /** File name in public/photos, without the ending. */
  photo: string;
}

export const ROOMS: Room[] = [
  { href: "/command", title: "Command Centre", line: "See what is going on and what to look at first.", photo: "discover" },
  { href: "/workbench", title: "Evidence Gate", line: "Check a draft report against telemetry, diff a rollout, or copy CLI and MCP commands.", photo: "noirlab-mixed" },
  { href: "/topology", title: "Service Topology", line: "Walk around the services of an incident and open the ones that failed.", photo: "fibre-spin" },
  { href: "/telemetry", title: "Telemetry Explorer", line: "Compare what the metrics, logs and traces of one incident show.", photo: "noirlab-blue" },
  { href: "/incidents", title: "Incident Explorer", line: "Browse recorded incidents from the RCAEval benchmark.", photo: "noirlab-drives" },
  { href: "/evidence", title: "Evidence Explorer", line: "Read the exact records each answer rests on.", photo: "noirlab-mixed" },
  { href: "/knowledge", title: "Knowledge Centre", line: "Search runbooks, postmortems and past incidents.", photo: "wikimedia-bays" },
  { href: "/models", title: "Model Laboratory", line: "Compare every experiment with its data and its scores.", photo: "suiren2" },
  { href: "/evaluation", title: "Evaluation Studio", line: "Check how often it is right, and how often it stays silent.", photo: "tryton" },
  { href: "/settings", title: "Settings", line: "Connect your own backend and check its health.", photo: "noirlab-rack" },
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
