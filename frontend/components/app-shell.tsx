"use client";

import { motion } from "framer-motion";
import {
  Activity,
  BookOpen,
  Command,
  FlaskConical,
  LayoutDashboard,
  ListChecks,
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  Radar,
  SearchCheck,
  Settings,
  ShieldAlert,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { CommandPalette } from "@/components/command-palette";
import { isStaticSnapshotMode } from "@/lib/api";

interface NavItem {
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}

const NAV_GROUPS: Array<{ title: string; items: NavItem[] }> = [
  {
    title: "Observe",
    items: [
      { href: "/", label: "Command Centre", icon: LayoutDashboard },
      { href: "/topology", label: "Service Topology", icon: Network },
      { href: "/telemetry", label: "Telemetry Explorer", icon: Activity },
    ],
  },
  {
    title: "Investigate",
    items: [
      { href: "/incidents", label: "Incident Explorer", icon: ShieldAlert },
      { href: "/evidence", label: "Evidence Explorer", icon: SearchCheck },
    ],
  },
  {
    title: "Verify",
    items: [
      { href: "/knowledge", label: "Knowledge Centre", icon: BookOpen },
      { href: "/models", label: "Model Laboratory", icon: FlaskConical },
      { href: "/evaluation", label: "Evaluation Studio", icon: ListChecks },
    ],
  },
  {
    title: "System",
    items: [{ href: "/settings", label: "Settings / Admin", icon: Settings }],
  },
];

const FLAT_NAV = NAV_GROUPS.flatMap((g) => g.items);

function isActive(pathname: string, href: string): boolean {
  return href === "/" ? pathname === "/" : pathname.startsWith(href);
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [staticDemo, setStaticDemo] = useState(false);
  const [snapshotDate, setSnapshotDate] = useState<string | null>(null);
  const [snapshotStale, setSnapshotStale] = useState(false);
  const [snapshotVersion, setSnapshotVersion] = useState<string>("v0.5.0");
  const [collapsed, setCollapsed] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);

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

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div className="min-h-screen flex flex-col md:flex-row bg-ops-bg text-ops-text">
      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} />

      <header className="md:hidden sticky top-0 z-30 border-b border-ops-border/80 bg-[#03050a]/[0.92] backdrop-blur-xl">
        <div className="px-4 pt-3 pb-1 flex flex-wrap items-center justify-between gap-2">
          <Link href="/" className="flex items-center gap-2 min-w-0">
            <span className="h-7 w-7 rounded-lg border border-sky-400/35 bg-sky-500/10 flex items-center justify-center shrink-0">
              <Radar className="h-3.5 w-3.5 text-sky-300" />
            </span>
            <p className="font-display text-sm font-semibold tracking-tight truncate">OpsWeave</p>
            <span className="rounded border border-sky-400/30 bg-sky-500/10 px-1.5 py-0.5 font-mono text-[9.5px] text-sky-200 shrink-0">
              {snapshotVersion}
            </span>
          </Link>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setPaletteOpen(true)}
              aria-label="Open quick command palette"
              className="inline-flex items-center gap-1 rounded-md border border-ops-border bg-[#080c14] px-2 py-1 text-[10px] font-mono text-ops-muted hover:text-ops-text"
            >
              <Command className="h-3 w-3" />
              <span>K</span>
            </button>
            <span className="inline-flex items-center gap-1.5 text-[10px] font-mono text-emerald-300">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse" />
              READ-ONLY
            </span>
          </div>
        </div>
        <nav aria-label="Primary" className="flex gap-1 overflow-x-auto px-3 py-2">
          {FLAT_NAV.map((item) => {
            const active = isActive(pathname, item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`shrink-0 rounded-md px-2.5 py-1.5 text-xs transition-colors ${
                  active
                    ? "bg-sky-400/[0.16] text-sky-200 border border-sky-400/35"
                    : "text-ops-muted hover:text-ops-text border border-transparent"
                }`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>
      </header>

      <aside
        className={`hidden md:flex flex-col sticky top-0 h-screen shrink-0 border-r border-white/[0.07] bg-[#050810]/[0.94] backdrop-blur-2xl transition-[width] duration-200 ease-out ${
          collapsed ? "w-[74px]" : "w-64"
        }`}
      >
        <div
          aria-hidden="true"
          className="absolute inset-y-0 right-0 w-px bg-gradient-to-b from-transparent via-sky-400/20 to-transparent pointer-events-none"
        />

        <div className="p-4 border-b border-white/[0.06] flex items-center justify-between gap-2">
          <Link
            href="/"
            className={`flex items-center gap-3 group min-w-0 ${collapsed ? "mx-auto" : ""}`}
            aria-label="OpsWeave Command Centre"
          >
            <div className="h-9 w-9 shrink-0 rounded-xl border border-sky-400/40 bg-gradient-to-br from-sky-400/[0.18] to-blue-600/10 flex items-center justify-center shadow-[0_0_24px_-8px_rgba(56,189,248,0.8),inset_0_1px_0_rgba(255,255,255,0.18)] transition-transform group-hover:scale-105">
              <Radar className="h-4 w-4 text-sky-200" />
            </div>
            {!collapsed && (
              <div className="min-w-0">
                <div className="flex items-center gap-1.5">
                  <p className="font-display text-sm font-semibold tracking-tight text-ops-text truncate">
                    OpsWeave
                  </p>
                  <span className="rounded border border-sky-400/25 bg-sky-500/10 px-1.5 py-0.2 font-mono text-[9px] text-sky-200">
                    {snapshotVersion}
                  </span>
                </div>
                <p className="text-[10.5px] font-mono text-ops-muted truncate">
                  Optical RCA Observatory
                </p>
              </div>
            )}
          </Link>
        </div>

        <div className="px-3 pt-3 pb-1">
          <button
            type="button"
            onClick={() => setPaletteOpen(true)}
            aria-label="Quick command palette (Ctrl+K)"
            className={`w-full flex items-center rounded-lg border border-white/[0.08] bg-[#080d18]/90 hover:border-sky-400/35 text-xs text-ops-muted hover:text-ops-text transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 ${
              collapsed ? "justify-center p-2" : "justify-between px-3 py-2"
            }`}
          >
            <span className="inline-flex items-center gap-2">
              <Command className="h-3.5 w-3.5 text-sky-300 shrink-0" />
              {!collapsed && <span className="font-mono text-[11px]">Jump to…</span>}
            </span>
            {!collapsed && (
              <kbd className="rounded border border-ops-border bg-[#03050a] px-1.5 py-0.5 font-mono text-[9.5px] text-ops-muted">
                Ctrl K
              </kbd>
            )}
          </button>
        </div>

        <nav aria-label="Primary" className="p-3 space-y-4 flex-1 overflow-y-auto">
          {NAV_GROUPS.map((group) => (
            <div key={group.title} className="space-y-1">
              {!collapsed && (
                <p className="px-3 pb-1 font-mono text-[9.5px] uppercase tracking-[0.2em] text-ops-muted">
                  {group.title}
                </p>
              )}
              {group.items.map((item) => {
                const active = isActive(pathname, item.href);
                const Icon = item.icon;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    aria-current={active ? "page" : undefined}
                    title={collapsed ? item.label : undefined}
                    className={`group relative flex items-center gap-2.5 rounded-lg text-[13px] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 ${
                      collapsed ? "justify-center px-2 py-2.5" : "px-3 py-2"
                    } ${
                      active
                        ? "text-sky-100"
                        : "text-ops-muted hover:text-ops-text hover:bg-white/[0.035]"
                    }`}
                  >
                    {active && (
                      <motion.span
                        layoutId="ops-nav-pill"
                        transition={{ type: "spring", stiffness: 420, damping: 34 }}
                        className="absolute inset-0 rounded-lg bg-gradient-to-r from-sky-400/[0.18] via-sky-500/10 to-transparent border border-sky-400/[0.32] shadow-[inset_0_1px_0_rgba(186,230,253,0.18)]"
                      />
                    )}
                    {active && (
                      <motion.span
                        layoutId="ops-nav-bar"
                        transition={{ type: "spring", stiffness: 420, damping: 34 }}
                        className="absolute left-0 top-2 bottom-2 w-[2px] rounded-full bg-sky-300 shadow-[0_0_10px_rgba(56,189,248,0.95)]"
                      />
                    )}
                    <Icon
                      className={`relative z-10 h-4 w-4 shrink-0 transition-transform duration-150 group-hover:scale-105 ${
                        active ? "text-sky-300" : "text-ops-muted group-hover:text-sky-200"
                      }`}
                    />
                    {!collapsed && <span className="relative z-10 truncate">{item.label}</span>}
                    {collapsed && <span className="sr-only">{item.label}</span>}
                  </Link>
                );
              })}
            </div>
          ))}
        </nav>

        <div className="p-3 border-t border-white/[0.06] space-y-2.5 text-[11px] text-ops-muted">
          {!collapsed && (
            <div className="space-y-2 px-1">
              <div className="flex items-center gap-2 font-mono text-[10px] text-emerald-300">
                <span className="h-2 w-2 rounded-full bg-emerald-400 shadow-[0_0_10px_rgba(16,185,129,0.9)] animate-pulse" />
                <span>READ-ONLY GUARD</span>
              </div>
              {staticDemo && (
                <div className="space-y-1">
                  <p className="inline-block rounded border border-sky-400/30 bg-sky-500/10 px-2 py-0.5 font-mono text-[10px] text-sky-200">
                    Snapshot {snapshotVersion}
                    {snapshotDate ? ` · ${snapshotDate}` : ""}
                  </p>
                  {snapshotStale && (
                    <p className="inline-block rounded border border-amber-400/40 bg-amber-500/10 px-2 py-0.5 font-mono text-[10px] text-amber-200">
                      Stale snapshot (&gt;7d)
                    </p>
                  )}
                </div>
              )}
              <p className="text-[10.5px] leading-snug text-ops-muted">
                Correlation is not causal certainty.
              </p>
            </div>
          )}

          <button
            type="button"
            onClick={() => setCollapsed((v) => !v)}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="w-full flex items-center justify-center gap-2 rounded-lg border border-white/[0.07] bg-[#080d18]/75 py-1.5 text-[10.5px] font-mono text-ops-muted hover:text-ops-text hover:border-sky-400/30 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
          >
            {collapsed ? (
              <PanelLeftOpen className="h-3.5 w-3.5" />
            ) : (
              <>
                <PanelLeftClose className="h-3.5 w-3.5" />
                <span>Collapse rail</span>
              </>
            )}
          </button>
        </div>
      </aside>

      <main className="flex-1 min-w-0 p-4 sm:p-6 lg:p-8">{children}</main>
    </div>
  );
}
