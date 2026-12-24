"use client";

import { motion } from "framer-motion";
import {
  Activity,
  BookOpen,
  FlaskConical,
  LayoutDashboard,
  ListChecks,
  Network,
  Radar,
  SearchCheck,
  Settings,
  ShieldAlert,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { isStaticSnapshotMode } from "@/lib/api";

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
  const [snapshotVersion, setSnapshotVersion] = useState<string>("v0.2.1");

  useEffect(() => {
    const isDemo = isStaticSnapshotMode();
    setStaticDemo(isDemo);
    if (!isDemo) return;
    fetch("/demo/status.json", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((d: { snapshot_generated_at_utc?: string; snapshot_version?: string } | null) => {
        if (d?.snapshot_version) setSnapshotVersion(d.snapshot_version);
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
      <header className="md:hidden sticky top-0 z-30 border-b border-ops-border/80 bg-[#050810]/90 backdrop-blur-xl">
        <div className="px-4 pt-3 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Radar className="h-4 w-4 text-sky-400" />
            <p className="font-display text-sm font-semibold tracking-tight">OpsWeave</p>
          </div>
          <span className="inline-flex items-center gap-1.5 text-[10px] font-mono text-emerald-300">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse" />
            READ-ONLY
          </span>
        </div>
        <nav aria-label="Primary" className="flex gap-1 overflow-x-auto px-2 py-2">
          {NAV_ITEMS.map((item) => {
            const active = isActive(pathname, item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`shrink-0 rounded-md px-3 py-1.5 text-xs transition-colors ${
                  active
                    ? "bg-sky-400/15 text-sky-300 border border-sky-400/35"
                    : "text-ops-muted hover:text-ops-text border border-transparent"
                }`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>
      </header>

      <aside className="w-64 shrink-0 border-r border-ops-border/80 bg-[#060a14]/90 backdrop-blur-xl hidden md:flex flex-col sticky top-0 h-screen">
        <div className="p-5 border-b border-ops-border/70">
          <Link href="/" className="flex items-center gap-3 group">
            <div className="h-9 w-9 rounded-lg border border-sky-400/35 bg-sky-400/10 flex items-center justify-center shadow-[0_0_20px_-6px_rgba(56,189,248,0.65)] transition-transform group-hover:scale-105">
              <Radar className="h-4 w-4 text-sky-300" />
            </div>
            <div>
              <p className="font-display text-sm font-semibold tracking-tight text-ops-text">
                OpsWeave
              </p>
              <p className="text-[11px] font-mono text-sky-300/80">Spatial RCA Observatory</p>
            </div>
          </Link>
        </div>

        <nav aria-label="Primary" className="p-3 space-y-1 flex-1 overflow-y-auto">
          {NAV_ITEMS.map((item) => {
            const active = isActive(pathname, item.href);
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`relative flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm transition-colors ${
                  active
                    ? "text-sky-200"
                    : "text-ops-muted hover:text-ops-text hover:bg-white/[0.03]"
                }`}
              >
                {active && (
                  <motion.span
                    layoutId="ops-nav-pill"
                    transition={{ type: "spring", stiffness: 380, damping: 32 }}
                    className="absolute inset-0 rounded-lg bg-sky-400/12 border border-sky-400/30 shadow-[inset_0_1px_0_rgba(56,189,248,0.2)]"
                  />
                )}
                <Icon className="relative z-10 h-4 w-4 shrink-0" />
                <span className="relative z-10">{item.label}</span>
              </Link>
            );
          })}
        </nav>

        <div className="p-4 border-t border-ops-border/70 text-[11px] text-ops-muted leading-relaxed space-y-2">
          <div className="flex items-center gap-2 font-mono text-[10px] text-emerald-300">
            <span className="h-2 w-2 rounded-full bg-emerald-400 shadow-[0_0_8px_rgba(16,185,129,0.8)] animate-pulse" />
            <span>READ-ONLY GUARD ACTIVE</span>
          </div>
          {staticDemo && (
            <div className="space-y-1">
              <p className="inline-block rounded border border-sky-400/30 bg-sky-500/10 px-2 py-0.5 font-mono text-[10px] text-sky-300">
                Static Snapshot {snapshotVersion}
                {snapshotDate ? ` · ${snapshotDate}` : ""}
              </p>
              {snapshotStale && (
                <p className="inline-block rounded border border-amber-400/40 bg-amber-500/10 px-2 py-0.5 font-mono text-[10px] text-amber-300">
                  Stale snapshot (&gt;7d old)
                </p>
              )}
            </div>
          )}
          <p className="text-[10.5px] leading-snug text-ops-muted">
            Read-only investigation assistant. Correlation is not causal certainty.
          </p>
        </div>
      </aside>

      <main className="flex-1 min-w-0 p-4 sm:p-6 lg:p-8">{children}</main>
    </div>
  );
}
