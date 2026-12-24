"use client";

import { motion, useMotionValue, useSpring, useTransform } from "framer-motion";
import {
  Activity,
  BookOpen,
  FlaskConical,
  LayoutDashboard,
  ListChecks,
  Network,
  Radar,
  Search,
  SearchCheck,
  Settings,
  ShieldAlert,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { CommandPalette } from "@/components/command-palette";
import { SpatialShaderLoader } from "@/components/spatial-shader-loader";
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
  const [snapshotVersion, setSnapshotVersion] = useState<string>("v0.3.0");
  const [cmdOpen, setCmdOpen] = useState(false);

  // Subtle 3D perspective rail tilt responding to pointer hover
  const railRef = useRef<HTMLDivElement>(null);
  const mx = useMotionValue(0.5);
  const my = useMotionValue(0.5);
  const smx = useSpring(mx, { stiffness: 220, damping: 24 });
  const smy = useSpring(my, { stiffness: 220, damping: 24 });
  const railRotateY = useTransform(smx, [0, 1], [-4.5, 4.5]);
  const railRotateX = useTransform(smy, [0, 1], [3, -3]);

  function onRailMove(e: React.PointerEvent<HTMLDivElement>) {
    const el = railRef.current;
    if (!el || e.pointerType === "touch") return;
    const r = el.getBoundingClientRect();
    mx.set(Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)));
    my.set(Math.max(0, Math.min(1, (e.clientY - r.top) / r.height)));
  }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCmdOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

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
    <div className="relative min-h-screen flex flex-col md:flex-row text-ops-text">
      {/* Global Full-Viewport GLSL Holographic Grid + Blue-Laser Horizon Backdrop */}
      <SpatialShaderLoader />
      <CommandPalette open={cmdOpen} onClose={() => setCmdOpen(false)} />

      {/* Mobile Glass Header */}
      <header className="md:hidden sticky top-0 z-30 border-b border-sky-400/20 bg-[#040812]/88 backdrop-blur-xl">
        <div className="px-4 pt-3 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="h-7 w-7 rounded-lg border border-sky-400/40 bg-sky-400/15 flex items-center justify-center shadow-[0_0_16px_-4px_rgba(56,189,248,0.75)]">
              <Radar className="h-4 w-4 text-sky-300" />
            </span>
            <p className="font-display text-sm font-semibold tracking-tight">OpsWeave</p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setCmdOpen(true)}
              aria-label="Open command palette"
              className="rounded-lg border border-ops-border bg-[#070d1b] px-2 py-1 text-[10px] font-mono text-sky-200 inline-flex items-center gap-1"
            >
              <Search className="h-3 w-3" /> ⌘K
            </button>
            <span className="inline-flex items-center gap-1.5 text-[10px] font-mono text-emerald-300">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse" />
              READ-ONLY
            </span>
          </div>
        </div>
        <nav aria-label="Primary" className="flex gap-1 overflow-x-auto px-2 py-2">
          {NAV_ITEMS.map((item) => {
            const active = isActive(pathname, item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`shrink-0 rounded-lg px-3 py-1.5 text-xs transition-colors ${
                  active
                    ? "bg-sky-400/18 text-sky-200 border border-sky-400/40"
                    : "text-ops-muted hover:text-ops-text border border-transparent"
                }`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>
      </header>

      {/* Detached 3D Spatial Floating Sidebar Command Rail */}
      <aside
        className="relative z-20 hidden md:flex w-[276px] shrink-0 p-3 sticky top-0 h-screen"
        style={{ perspective: 1200 }}
      >
        <motion.div
          ref={railRef}
          onPointerMove={onRailMove}
          onPointerLeave={() => {
            mx.set(0.5);
            my.set(0.5);
          }}
          style={{
            rotateX: railRotateX,
            rotateY: railRotateY,
            transformStyle: "preserve-3d",
          }}
          className="ops-rail-3d rounded-2xl w-full flex flex-col overflow-hidden"
        >
          {/* Floating 3D Brand Emblem */}
          <div className="p-4 border-b border-sky-400/15" style={{ transform: "translateZ(18px)" }}>
            <Link href="/" className="flex items-center gap-3 group">
              <div className="ops-orb-float h-10 w-10 rounded-xl border border-sky-300/50 bg-gradient-to-br from-sky-400/25 via-indigo-500/20 to-emerald-400/15 flex items-center justify-center shadow-[0_0_24px_-4px_rgba(56,189,248,0.8),inset_0_1px_1px_rgba(255,255,255,0.3)]">
                <Radar className="h-5 w-5 text-sky-200" />
              </div>
              <div>
                <p className="font-display text-[15px] font-semibold tracking-tight text-ops-text group-hover:text-sky-200 transition-colors">
                  OpsWeave
                </p>
                <p className="text-[10.5px] font-mono text-sky-300/90">3D Spatial RCA</p>
              </div>
            </Link>

            <button
              type="button"
              onClick={() => setCmdOpen(true)}
              className="mt-3.5 w-full ops-signal-btn flex items-center justify-between gap-2 rounded-xl border border-sky-400/25 bg-[#040814]/85 px-3 py-2 text-xs text-ops-muted hover:text-ops-text hover:border-sky-300/50"
            >
              <span className="inline-flex items-center gap-2">
                <Search className="h-3.5 w-3.5 text-sky-300" />
                <span>Quick jump…</span>
              </span>
              <kbd className="rounded border border-ops-border bg-[#070d1b] px-1.5 py-0.5 font-mono text-[10px] text-sky-200">
                ⌘K
              </kbd>
            </button>
          </div>

          {/* 3D Depth-Elevated Tactile Navigation Capsules */}
          <nav
            aria-label="Primary"
            className="p-2.5 space-y-1 flex-1 overflow-y-auto"
            style={{ transformStyle: "preserve-3d" }}
          >
            {NAV_ITEMS.map((item) => {
              const active = isActive(pathname, item.href);
              const Icon = item.icon;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className={`ops-nav-3d relative flex items-center gap-3 px-2.5 py-2 rounded-xl text-[13px] border ${
                    active
                      ? "text-sky-100 border-sky-400/40"
                      : "text-ops-muted hover:text-ops-text border-transparent"
                  }`}
                >
                  {active && (
                    <>
                      <motion.span
                        layoutId="ops-nav-pill"
                        transition={{ type: "spring", stiffness: 360, damping: 30 }}
                        className="absolute inset-0 rounded-xl bg-gradient-to-r from-sky-400/20 via-indigo-500/10 to-transparent shadow-[inset_0_1px_0_rgba(186,230,253,0.28)]"
                      />
                      <span
                        aria-hidden="true"
                        className="absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded-full bg-gradient-to-b from-cyan-300 via-sky-400 to-indigo-400 shadow-[0_0_12px_rgba(56,189,248,0.95)]"
                      />
                    </>
                  )}
                  <span
                    style={{ transform: "translateZ(12px)" }}
                    className={`relative z-10 h-7 w-7 rounded-lg flex items-center justify-center shrink-0 transition-all ${
                      active
                        ? "bg-sky-400/20 border border-sky-300/45 text-sky-200 shadow-[0_0_14px_-3px_rgba(56,189,248,0.85)]"
                        : "bg-white/[0.03] border border-white/[0.06] text-ops-muted"
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5" />
                  </span>
                  <span className="relative z-10 truncate font-medium">{item.label}</span>
                </Link>
              );
            })}
          </nav>

          {/* Status & Snapshot Footer Deck */}
          <div
            className="p-3.5 border-t border-sky-400/15 bg-[#03060d]/55 text-[11px] text-ops-muted leading-relaxed space-y-2"
            style={{ transform: "translateZ(14px)" }}
          >
            <div className="flex items-center gap-2 font-mono text-[10px] text-emerald-300">
              <span className="h-2 w-2 rounded-full bg-emerald-400 shadow-[0_0_10px_rgba(16,185,129,0.95)] animate-pulse" />
              <span>READ-ONLY GUARD ACTIVE</span>
            </div>
            {staticDemo && (
              <div className="space-y-1">
                <p className="inline-block rounded-md border border-sky-400/35 bg-sky-500/12 px-2 py-0.5 font-mono text-[10px] text-sky-200">
                  Static Snapshot {snapshotVersion}
                  {snapshotDate ? ` · ${snapshotDate}` : ""}
                </p>
                {snapshotStale && (
                  <p className="inline-block rounded-md border border-amber-400/40 bg-amber-500/10 px-2 py-0.5 font-mono text-[10px] text-amber-200">
                    Stale snapshot (&gt;7d old)
                  </p>
                )}
              </div>
            )}
            <p className="text-[10.5px] leading-snug text-ops-muted">
              Read-only investigation assistant. Correlation is not causal certainty.
            </p>
          </div>
        </motion.div>
      </aside>

      <main className="relative z-10 flex-1 min-w-0 p-4 sm:p-6 lg:p-8">{children}</main>
    </div>
  );
}
