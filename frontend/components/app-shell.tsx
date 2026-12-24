"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { isStaticSnapshotMode } from "@/lib/api";
import {
  Activity,
  BookOpen,
  FlaskConical,
  GitBranch,
  LayoutDashboard,
  ListChecks,
  Network,
  SearchCheck,
  Settings,
  ShieldAlert,
} from "lucide-react";

const NAV_ITEMS = [
  { href: "/", label: "Command Centre", icon: LayoutDashboard },
  { href: "/incidents", label: "Incident Explorer", icon: ShieldAlert },
  { href: "/topology", label: "Service Topology", icon: Network },
  { href: "/telemetry", label: "Telemetry Explorer", icon: Activity },
  { href: "/evidence", label: "Evidence Explorer", icon: SearchCheck },
  { href: "/knowledge", label: "Knowledge Centre", icon: BookOpen },
  { href: "/models", label: "Model Laboratory", icon: FlaskConical },
  { href: "/evaluation", label: "Evaluation Studio", icon: ListChecks },
  { href: "/settings", label: "Settings / Admin", icon: Settings },
];

function isActive(pathname: string, href: string): boolean {
  return href === "/" ? pathname === "/" : pathname.startsWith(href);
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [staticDemo, setStaticDemo] = useState(false);
  const [snapshotDate, setSnapshotDate] = useState<string | null>(null);
  const [snapshotStale, setSnapshotStale] = useState(false);
  useEffect(() => {
    const isDemo = isStaticSnapshotMode();
    setStaticDemo(isDemo);
    if (!isDemo) return;
    fetch("/demo/status.json", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((d: { snapshot_generated_at_utc?: string } | null) => {
        const ts = d?.snapshot_generated_at_utc;
        if (!ts) return;
        const ms = Date.parse(ts);
        if (!Number.isFinite(ms)) return;
        setSnapshotDate(ts.slice(0, 10));
        setSnapshotStale(Date.now() - ms > 7 * 86_400_000);
      })
      .catch(() => undefined);
  }, []);
  return (
    <div className="min-h-screen flex flex-col md:flex-row bg-ops-bg text-ops-text">
      <header className="md:hidden sticky top-0 z-20 border-b border-ops-border bg-ops-panel">
        <p className="px-4 pt-3 text-sm font-semibold tracking-tight">OpsWeave</p>
        <nav aria-label="Primary" className="flex gap-1 overflow-x-auto px-2 py-2">
          {NAV_ITEMS.map((item) => {
            const active = isActive(pathname, item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`shrink-0 rounded-md px-3 py-2 text-sm ${
                  active ? "bg-ops-accent/15 text-ops-accent" : "text-ops-muted"
                }`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>
      </header>
      <aside className="w-60 shrink-0 border-r border-ops-border bg-ops-panel/90 hidden md:flex flex-col">
        <div className="p-5 border-b border-ops-border">
          <div className="flex items-center gap-2.5">
            <GitBranch className="h-5 w-5 text-ops-accent" />
            <div>
              <p className="text-sm font-semibold tracking-tight">OpsWeave</p>
              <p className="text-[11px] text-ops-muted">Evidence-Gated RCA</p>
            </div>
          </div>
        </div>
        <nav aria-label="Primary" className="p-3 space-y-1 flex-1">
          {NAV_ITEMS.map((item) => {
            const active = isActive(pathname, item.href);
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`flex items-center gap-2.5 px-3 py-2 rounded-md text-sm transition-colors ${
                  active
                    ? "bg-ops-accent/15 text-ops-accent border border-ops-accent/30"
                    : "text-ops-muted hover:text-ops-text hover:bg-ops-panelAlt border border-transparent"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>
        <div className="p-4 border-t border-ops-border text-[11px] text-ops-muted leading-relaxed">
          {staticDemo && (
            <div className="mb-2 space-y-1">
              <p className="inline-block rounded border border-sky-400/30 bg-sky-500/10 px-2 py-0.5 font-mono text-[10px] text-sky-300">
                Static Snapshot v0.2.0{snapshotDate ? ` · ${snapshotDate}` : ""}
              </p>
              {snapshotStale && (
                <p className="inline-block rounded border border-amber-400/40 bg-amber-500/10 px-2 py-0.5 font-mono text-[10px] text-amber-300">
                  Stale snapshot (&gt;7d old)
                </p>
              )}
            </div>
          )}
          <p>Read-only investigation assistant. Correlation is not causal certainty.</p>
        </div>
      </aside>
      <main className="flex-1 min-w-0 p-5 md:p-8">
        {children}
        <p className="md:hidden mt-8 text-[11px] text-ops-muted">
          Read-only investigation assistant. Correlation is not causal certainty.
        </p>
      </main>
    </div>
  );
}