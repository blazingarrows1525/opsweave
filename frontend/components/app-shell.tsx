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

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [staticDemo, setStaticDemo] = useState(false);
  useEffect(() => { setStaticDemo(isStaticSnapshotMode()); }, []);
  return (
    <div className="min-h-screen flex bg-ops-bg text-ops-text">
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
            const active =
              item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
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
            <p className="mb-2 inline-block rounded border border-sky-400/30 bg-sky-500/10 px-2 py-0.5 font-mono text-[10px] text-sky-300">
              Static Snapshot v0.1.0
            </p>
          )}
          <p>Read-only investigation assistant. Correlation is not causal certainty.</p>
        </div>
      </aside>
      <main className="flex-1 min-w-0 p-5 md:p-8">{children}</main>
    </div>
  );
}