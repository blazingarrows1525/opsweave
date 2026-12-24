"use client";

import { motion, useMotionValue, useSpring, useTransform } from "framer-motion";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

export function Tilt3DCard({
  children,
  className = "",
  maxTilt = 8,
  onClick,
}: {
  children: React.ReactNode;
  className?: string;
  maxTilt?: number;
  onClick?: () => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const mx = useMotionValue(0.5);
  const my = useMotionValue(0.5);
  const smx = useSpring(mx, { stiffness: 280, damping: 24 });
  const smy = useSpring(my, { stiffness: 280, damping: 24 });
  const rotateY = useTransform(smx, [0, 1], [-maxTilt, maxTilt]);
  const rotateX = useTransform(smy, [0, 1], [maxTilt, -maxTilt]);

  function onMove(e: React.PointerEvent<HTMLDivElement>) {
    const el = ref.current;
    if (!el || e.pointerType === "touch") return;
    const rect = el.getBoundingClientRect();
    const nx = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const ny = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
    mx.set(nx);
    my.set(ny);
    el.style.setProperty("--ops-mx", `${e.clientX - rect.left}px`);
    el.style.setProperty("--ops-my", `${e.clientY - rect.top}px`);
  }

  function onLeave() {
    mx.set(0.5);
    my.set(0.5);
  }

  return (
    <div style={{ perspective: 1100 }} className="h-full">
      <motion.div
        ref={ref}
        onPointerMove={onMove}
        onPointerLeave={onLeave}
        onClick={onClick}
        style={{
          rotateX,
          rotateY,
          transformStyle: "preserve-3d",
        }}
        className={`ops-glass ops-spotlight-card rounded-2xl will-change-transform ${className}`}
      >
        {children}
      </motion.div>
    </div>
  );
}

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
      className={`ops-glass ops-spotlight-card rounded-2xl ${className}`}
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
  const [ripple, setRipple] = useState<{ x: number; y: number; id: number } | null>(null);
  const base =
    variant === "primary"
      ? "bg-gradient-to-r from-sky-400 via-cyan-300 to-sky-400 text-slate-950 border border-sky-200/80 font-semibold shadow-[0_0_28px_-6px_rgba(56,189,248,0.65)]"
      : "bg-[#070d1c]/80 text-ops-text border border-sky-400/25 hover:border-sky-300/60 backdrop-blur-xl shadow-[inset_0_1px_0_rgba(255,255,255,0.08)]";

  function onDown(e: React.PointerEvent<HTMLAnchorElement>) {
    const rect = e.currentTarget.getBoundingClientRect();
    setRipple({ x: e.clientX - rect.left, y: e.clientY - rect.top, id: Date.now() });
    setTimeout(() => setRipple((cur) => (cur && Date.now() - cur.id >= 650 ? null : cur)), 700);
  }

  return (
    <Link
      href={href}
      onPointerDown={onDown}
      className={`ops-signal-btn inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm ${base} ${className}`}
    >
      {ripple && (
        <span
          key={ripple.id}
          aria-hidden="true"
          className="ops-press-ripple"
          style={{ left: ripple.x, top: ripple.y }}
        />
      )}
      <span className="relative z-10 inline-flex items-center gap-2">{children}</span>
    </Link>
  );
}

export function PhotoStage3D({
  href,
  imageSrc,
  imageAlt,
  kicker,
  metricBadge,
  title,
  body,
  ctaLabel = "Enter workspace",
}: {
  href: string;
  imageSrc: string;
  imageAlt: string;
  kicker: string;
  metricBadge: string;
  title: string;
  body: string;
  ctaLabel?: string;
}) {
  return (
    <Link href={href} className="group block h-full focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 rounded-2xl">
      <Tilt3DCard maxTilt={9} className="h-full flex flex-col overflow-hidden border-sky-400/20">
        {/* 3D Floating Real Photo Plate with animated laser scan sweep */}
        <div className="relative h-48 overflow-hidden border-b border-sky-400/20">
          <img
            src={imageSrc}
            alt={imageAlt}
            className="h-full w-full object-cover brightness-90 contrast-115 saturate-120 transition-transform duration-700 ease-out group-hover:scale-110"
          />
          <div className="absolute inset-0 bg-gradient-to-t from-[#060b16] via-[#060b16]/30 to-sky-950/20" />
          {/* Animated vertical laser scan line */}
          <span aria-hidden="true" className="ops-scan-beam" />
          {/* HUD corner ticks */}
          <span aria-hidden="true" className="absolute top-2.5 left-2.5 h-3 w-3 border-t-2 border-l-2 border-sky-300/80" />
          <span aria-hidden="true" className="absolute top-2.5 right-2.5 h-3 w-3 border-t-2 border-r-2 border-sky-300/80" />
          <span aria-hidden="true" className="absolute bottom-2.5 left-2.5 h-3 w-3 border-b-2 border-l-2 border-sky-300/80" />
          <span aria-hidden="true" className="absolute bottom-2.5 right-2.5 h-3 w-3 border-b-2 border-r-2 border-sky-300/80" />
          {/* Depth-elevated floating pill */}
          <span
            style={{ transform: "translateZ(26px)" }}
            className="absolute top-3.5 right-3.5 rounded-full border border-sky-300/45 bg-[#03060d]/85 backdrop-blur-md px-2.5 py-1 font-mono text-[10px] font-semibold text-sky-200 shadow-[0_6px_20px_rgba(0,0,0,0.6)]"
          >
            {metricBadge}
          </span>
        </div>

        <div className="p-5 flex-1 flex flex-col justify-between gap-4" style={{ transform: "translateZ(18px)" }}>
          <div>
            <p className="font-mono text-[10px] tracking-[0.18em] text-sky-300 mb-1.5">{kicker}</p>
            <h2 className="font-display text-lg font-semibold text-ops-text group-hover:text-sky-200 transition-colors">
              {title}
            </h2>
            <p className="text-xs sm:text-[13px] text-ops-muted mt-1.5 leading-relaxed">{body}</p>
          </div>
          <span className="inline-flex items-center gap-1.5 text-xs font-mono text-sky-300 group-hover:translate-x-1 transition-transform">
            {ctaLabel} →
          </span>
        </div>
      </Tilt3DCard>
    </Link>
  );
}

export function AnimatedCounter({
  value,
  durationMs = 750,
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
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / durationMs);
      const eased = 1 - Math.pow(1 - t, 3);
      setDisplay(Math.round(value * eased));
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
      initial={{ opacity: 0, y: 18 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.48, delay, ease: [0.22, 1, 0.36, 1] }}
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
    <header className="relative overflow-hidden rounded-2xl border border-sky-400/25 mb-6 ops-glass group">
      <img
        src={imageSrc}
        alt={imageAlt}
        className="absolute inset-0 h-full w-full object-cover opacity-30 brightness-85 contrast-115 saturate-125 pointer-events-none select-none transition-transform duration-1000 group-hover:scale-105"
      />
      <div className="absolute inset-0 bg-gradient-to-r from-[#03060d] via-[#03060d]/84 to-[#03060d]/40 pointer-events-none" />
      <span aria-hidden="true" className="ops-scan-beam opacity-50" />
      <div className="relative z-10 p-5 sm:p-7 flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4">
        <div className="max-w-2xl">
          <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-sky-300 mb-1.5">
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
