"use client";

import { motion } from "framer-motion";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

export function SpotlightCard({
  children,
  className = "",
  onClick,
}: {
  children: React.ReactNode;
  className?: string;
  onClick?: () => void;
}) {
  const ref = useRef<HTMLDivElement>(null);

  function handleMove(e: React.MouseEvent<HTMLDivElement>) {
    const el = ref.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    el.style.setProperty("--ops-mx", `${e.clientX - rect.left}px`);
    el.style.setProperty("--ops-my", `${e.clientY - rect.top}px`);
  }

  return (
    <div
      ref={ref}
      onMouseMove={handleMove}
      onClick={onClick}
      className={`ops-glass ops-spotlight-card rounded-xl ${className}`}
    >
      {children}
    </div>
  );
}

export function SignalLink({
  href,
  children,
  variant = "primary",
  className = "",
}: {
  href: string;
  children: React.ReactNode;
  variant?: "primary" | "ghost";
  className?: string;
}) {
  const base =
    variant === "primary"
      ? "bg-sky-400 text-slate-950 border border-sky-300/60 font-semibold"
      : "bg-slate-900/70 text-ops-text border border-ops-border hover:border-sky-400/50 backdrop-blur";
  return (
    <Link
      href={href}
      className={`ops-signal-btn inline-flex items-center gap-2 px-4 py-2.5 rounded-lg text-sm ${base} ${className}`}
    >
      {children}
    </Link>
  );
}

export function AnimatedCounter({
  value,
  durationMs = 700,
}: {
  value: number | null | undefined;
  durationMs?: number;
}) {
  const [display, setDisplay] = useState<number>(value ?? 0);

  useEffect(() => {
    if (value === null || value === undefined || !Number.isFinite(value)) return;
    const reduce =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduce) {
      setDisplay(value);
      return;
    }
    let raf = 0;
    const start = performance.now();
    const from = 0;
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / durationMs);
      const eased = 1 - Math.pow(1 - t, 3);
      setDisplay(Math.round(from + (value - from) * eased));
      if (t < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value, durationMs]);

  if (value === null || value === undefined) return <span>—</span>;
  return <span className="tabular-nums">{display.toLocaleString()}</span>;
}

export function RevealBlock({
  children,
  delay = 0,
  className = "",
}: {
  children: React.ReactNode;
  delay?: number;
  className?: string;
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.42, delay, ease: [0.22, 1, 0.36, 1] }}
      className={className}
    >
      {children}
    </motion.div>
  );
}

export function AtmosphereBanner({
  imageSrc,
  imageAlt,
  kicker,
  title,
  subtitle,
  action,
}: {
  imageSrc: string;
  imageAlt: string;
  kicker: string;
  title: string;
  subtitle: string;
  action?: React.ReactNode;
}) {
  return (
    <header className="relative overflow-hidden rounded-2xl border border-ops-border mb-6 ops-glass">
      <img
        src={imageSrc}
        alt={imageAlt}
        className="absolute inset-0 h-full w-full object-cover opacity-20 brightness-75 saturate-125 pointer-events-none select-none"
      />
      <div className="absolute inset-0 bg-gradient-to-r from-[#050810] via-[#050810]/85 to-[#050810]/45 pointer-events-none" />
      <div className="relative z-10 p-5 sm:p-7 flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4">
        <div className="max-w-2xl">
          <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-sky-300/90 mb-1.5">
            {kicker}
          </p>
          <h1 className="font-display text-2xl sm:text-3xl font-semibold tracking-tight text-ops-text">
            {title}
          </h1>
          <p className="text-sm text-ops-muted mt-1.5 leading-relaxed">{subtitle}</p>
        </div>
        {action && <div className="shrink-0">{action}</div>}
      </div>
    </header>
  );
}
