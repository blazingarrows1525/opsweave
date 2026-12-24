"use client";

import { AnimatePresence, motion } from "framer-motion";
import {
  Activity,
  BookOpen,
  CornerDownLeft,
  FlaskConical,
  LayoutDashboard,
  ListChecks,
  Network,
  Search,
  SearchCheck,
  Settings,
  ShieldAlert,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

const ITEMS = [
  { href: "/", group: "Observe", label: "Command Centre", desc: "Optical Signal Loom 3D & v0.5.0 KPIs", icon: LayoutDashboard },
  { href: "/topology", group: "Observe", label: "Service Topology", desc: "3D WebGL Observatory, 2D Flow & Replay Scrubber", icon: Network },
  { href: "/telemetry", group: "Observe", label: "Telemetry Explorer", desc: "Timeline, CUSUM & LangGraph Node Latency", icon: Activity },
  { href: "/incidents", group: "Investigate", label: "Incident Explorer", desc: "735 RCAEval Cases & BYO Bundle Upload", icon: ShieldAlert },
  { href: "/evidence", group: "Investigate", label: "Evidence Explorer", desc: "SHA-256 Provenance & Verified Claims", icon: SearchCheck },
  { href: "/investigations/demo-quickstart_csv", group: "Investigate", label: "Demo Investigation (CSV)", desc: "shop:payment · SUPPORTED_HYPOTHESIS · 6 docs", icon: SearchCheck },
  { href: "/knowledge", group: "Verify", label: "Knowledge Centre", desc: "31 Runbooks, 20 Postmortems & Quarantine", icon: BookOpen },
  { href: "/models", group: "Verify", label: "Model Laboratory", desc: "36 Tracked Experiments & M5E k-NN Shift Gate", icon: FlaskConical },
  { href: "/evaluation", group: "Verify", label: "Evaluation Studio", desc: "LOFO, RE3 Zero-Shot & ADR-0013 Dual Gate", icon: ListChecks },
  { href: "/settings", group: "System", label: "Settings / Admin", desc: "Auth, Diagnostics, HMAC & Retention Policy", icon: Settings },
];

export function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [cursor, setCursor] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return ITEMS;
    return ITEMS.filter(
      (it) =>
        it.label.toLowerCase().includes(q) ||
        it.desc.toLowerCase().includes(q) ||
        it.group.toLowerCase().includes(q),
    );
  }, [query]);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setCursor(0);
    const timer = setTimeout(() => inputRef.current?.focus(), 20);
    return () => clearTimeout(timer);
  }, [open]);

  function selectItem(href: string) {
    onClose();
    router.push(href);
  }

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          role="dialog"
          aria-modal="true"
          aria-label="Quick navigation command palette"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.14 }}
          onClick={onClose}
          className="fixed inset-0 z-50 flex items-start justify-center pt-[12vh] px-4 bg-[#02040a]/[0.78] backdrop-blur-md"
        >
          <motion.div
            initial={{ opacity: 0, scale: 0.96, y: -10 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.97, y: -6 }}
            transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-xl rounded-2xl border border-sky-400/30 bg-[#070b14]/[0.96] shadow-[0_32px_96px_-16px_rgba(0,0,0,0.94),inset_0_1px_0_rgba(255,255,255,0.08)] overflow-hidden"
          >
            <div className="flex items-center gap-3 px-4 py-3.5 border-b border-ops-border/80">
              <Search className="h-4 w-4 text-sky-300 shrink-0" />
              <input
                ref={inputRef}
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setCursor(0);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Escape") onClose();
                  else if (e.key === "ArrowDown") {
                    e.preventDefault();
                    setCursor((c) => (filtered.length ? (c + 1) % filtered.length : 0));
                  } else if (e.key === "ArrowUp") {
                    e.preventDefault();
                    setCursor((c) =>
                      filtered.length ? (c - 1 + filtered.length) % filtered.length : 0,
                    );
                  } else if (e.key === "Enter" && filtered[cursor]) {
                    e.preventDefault();
                    selectItem(filtered[cursor].href);
                  }
                }}
                placeholder="Jump to workspace, topology, experiment, or report…"
                aria-label="Search destinations"
                className="flex-1 bg-transparent text-sm text-ops-text placeholder:text-ops-muted focus:outline-none"
              />
              <kbd className="rounded border border-ops-border bg-[#03050a] px-1.5 py-0.5 font-mono text-[10px] text-ops-muted">
                ESC
              </kbd>
            </div>
            <ul className="max-h-80 overflow-y-auto p-2 space-y-1">
              {filtered.length === 0 ? (
                <li className="px-3 py-6 text-center text-xs font-mono text-ops-muted">
                  No matching destinations.
                </li>
              ) : (
                filtered.map((it, idx) => {
                  const Icon = it.icon;
                  const active = idx === cursor;
                  return (
                    <li key={it.href}>
                      <button
                        type="button"
                        onMouseEnter={() => setCursor(idx)}
                        onClick={() => selectItem(it.href)}
                        className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400/70 ${
                          active
                            ? "bg-sky-400/[0.14] border border-sky-400/35 text-sky-100"
                            : "border border-transparent text-ops-muted hover:text-ops-text"
                        }`}
                      >
                        <span className="h-8 w-8 rounded-lg bg-[#03050a] border border-ops-border flex items-center justify-center shrink-0">
                          <Icon className="h-4 w-4 text-sky-300" />
                        </span>
                        <span className="flex-1 min-w-0">
                          <span className="flex items-center gap-2">
                            <span className="text-sm font-medium text-ops-text truncate">{it.label}</span>
                            <span className="rounded border border-ops-border/80 bg-[#04070e] px-1.5 py-0.2 text-[9px] font-mono uppercase tracking-wider text-ops-muted shrink-0">
                              {it.group}
                            </span>
                          </span>
                          <span className="block text-[11px] font-mono text-ops-muted truncate mt-0.5">{it.desc}</span>
                        </span>
                        {active && <CornerDownLeft className="h-3.5 w-3.5 text-sky-300 shrink-0" />}
                      </button>
                    </li>
                  );
                })
              )}
            </ul>
            <div className="px-4 py-2 border-t border-ops-border/70 bg-[#04070e]/90 flex items-center justify-between text-[10px] font-mono text-ops-muted">
              <span>Navigate with ↑↓ · Enter to open</span>
              <span>OpsWeave v0.5.0 · Read-Only</span>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
