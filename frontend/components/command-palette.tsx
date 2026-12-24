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
  { href: "/", label: "Command Centre", desc: "3D Spatial Observatory & KPIs", icon: LayoutDashboard },
  { href: "/topology", label: "Service Topology", desc: "3D WebGL Graph & Replay Scrubber", icon: Network },
  { href: "/incidents", label: "Incident Explorer", desc: "735 RCAEval Cases & BYO Upload", icon: ShieldAlert },
  { href: "/telemetry", label: "Telemetry Explorer", desc: "Timeline & LangGraph Latency", icon: Activity },
  { href: "/evidence", label: "Evidence Explorer", desc: "SHA-256 Provenance & Claims", icon: SearchCheck },
  { href: "/knowledge", label: "Knowledge Centre", desc: "Runbooks, Postmortems & Ingest", icon: BookOpen },
  { href: "/models", label: "Model Laboratory", desc: "30 Tracked Experiments & JSON", icon: FlaskConical },
  { href: "/evaluation", label: "Evaluation Studio", desc: "M1–M13 Benchmarks & ADR-0012", icon: ListChecks },
  { href: "/settings", label: "Settings / Admin", desc: "API Key, Diagnostics & Retention", icon: Settings },
  {
    href: "/investigations/demo-quickstart_csv",
    label: "Demo Investigation (CSV)",
    desc: "shop:payment TreeSHAP & Conformal",
    icon: SearchCheck,
  },
];

export function CommandPalette({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [cursor, setCursor] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return ITEMS;
    return ITEMS.filter(
      (it) => it.label.toLowerCase().includes(q) || it.desc.toLowerCase().includes(q),
    );
  }, [query]);

  useEffect(() => {
    if (open) {
      setQuery("");
      setCursor(0);
      setTimeout(() => inputRef.current?.focus(), 20);
    }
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
          transition={{ duration: 0.16 }}
          onClick={onClose}
          className="fixed inset-0 z-50 flex items-start justify-center pt-[12vh] px-4 bg-[#02050b]/75 backdrop-blur-md"
        >
          <motion.div
            initial={{ opacity: 0, scale: 0.94, y: -12, rotateX: 8 }}
            animate={{ opacity: 1, scale: 1, y: 0, rotateX: 0 }}
            exit={{ opacity: 0, scale: 0.96, y: -8 }}
            transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
            style={{ transformPerspective: 1000 }}
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-xl rounded-2xl border border-sky-400/35 bg-[#070d1b]/95 shadow-[0_32px_90px_-16px_rgba(0,0,0,0.9),0_0_40px_-12px_rgba(56,189,248,0.35)] overflow-hidden"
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
                placeholder="Jump to workspace, topology, or investigation…"
                className="flex-1 bg-transparent text-sm text-ops-text placeholder:text-ops-muted focus:outline-none"
              />
              <kbd className="rounded border border-ops-border bg-[#03060d] px-1.5 py-0.5 font-mono text-[10px] text-ops-muted">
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
                        className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-left transition-colors ${
                          active
                            ? "bg-sky-400/15 border border-sky-400/35 text-sky-100"
                            : "border border-transparent text-ops-muted hover:text-ops-text"
                        }`}
                      >
                        <span className="h-8 w-8 rounded-lg bg-[#03060d] border border-ops-border flex items-center justify-center shrink-0">
                          <Icon className="h-4 w-4 text-sky-300" />
                        </span>
                        <span className="flex-1 min-w-0">
                          <span className="block text-sm font-medium text-ops-text truncate">
                            {it.label}
                          </span>
                          <span className="block text-[11px] font-mono text-ops-muted truncate">
                            {it.desc}
                          </span>
                        </span>
                        {active && <CornerDownLeft className="h-3.5 w-3.5 text-sky-300 shrink-0" />}
                      </button>
                    </li>
                  );
                })
              )}
            </ul>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
