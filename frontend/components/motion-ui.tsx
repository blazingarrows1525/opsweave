"use client";

import { motion, useReducedMotion, useScroll, useTransform } from "framer-motion";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

interface RippleState {
  id: number;
  x: number;
  y: number;
  size: number;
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
      className={`ops-glass-v2 ops-spotlight-card rounded-xl ${className}`}
    >
      {children}
    </div>
  );
}

function usePressRipple() {
  const reduce = useReducedMotion();
  const [ripple, setRipple] = useState<RippleState | null>(null);
  const contactRef = useRef<{ x: number; y: number; size: number } | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const seqRef = useRef(0);

  useEffect(() => {
    return () => {
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, []);

  const onPointerDown = useCallback((e: React.PointerEvent<HTMLElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;
    const size = Math.max(rect.width, rect.height) * 1.15;
    contactRef.current = { x, y, size };
    e.currentTarget.style.setProperty("--ops-px", `${x}px`);
    e.currentTarget.style.setProperty("--ops-py", `${y}px`);
  }, []);

  const triggerRelease = useCallback(() => {
    if (reduce) return;
    const c = contactRef.current;
    if (!c) return;
    contactRef.current = null;
    const id = ++seqRef.current;
    setRipple({ id, x: c.x, y: c.y, size: c.size });
    if (timerRef.current) clearTimeout(timerRef.current);
    timerRef.current = setTimeout(() => setRipple(null), 820);
  }, [reduce]);

  const onPointerCancel = useCallback(() => {
    contactRef.current = null;
  }, []);

  return { ripple, onPointerDown, triggerRelease, onPointerCancel };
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
  const { ripple, onPointerDown, triggerRelease, onPointerCancel } = usePressRipple();
  const base =
    variant === "primary"
      ? "bg-sky-400 text-[#03050a] border border-sky-200/70 font-semibold shadow-[0_0_28px_-10px_rgba(56,189,248,0.85)]"
      : "bg-[#09101e]/85 text-ops-text border border-ops-border/90 hover:border-sky-400/50 backdrop-blur-md";
  return (
    <Link
      href={href}
      onPointerDown={onPointerDown}
      onPointerUp={triggerRelease}
      onPointerCancel={onPointerCancel}
      onPointerLeave={onPointerCancel}
      className={`ops-tactile-btn inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-[13px] whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-2 focus-visible:ring-offset-[#03050a] ${base} ${className}`}
    >
      {ripple && (
        <span
          key={ripple.id}
          aria-hidden="true"
          className="ops-ripple-wave"
          style={{ left: ripple.x, top: ripple.y, width: ripple.size, height: ripple.size }}
        />
      )}
      <span className="relative z-10 inline-flex items-center gap-2">{children}</span>
    </Link>
  );
}

export function TactileGlassButton({
  children,
  active = false,
  className = "",
  ...rest
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { active?: boolean }) {
  const { ripple, onPointerDown, triggerRelease, onPointerCancel } = usePressRipple();
  return (
    <button
      {...rest}
      onPointerDown={(e) => {
        onPointerDown(e);
        rest.onPointerDown?.(e);
      }}
      onPointerUp={(e) => {
        triggerRelease();
        rest.onPointerUp?.(e);
      }}
      onPointerCancel={(e) => {
        onPointerCancel();
        rest.onPointerCancel?.(e);
      }}
      className={`ops-tactile-btn inline-flex items-center justify-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-mono focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 ${
        active
          ? "border-sky-400/50 bg-sky-400/[0.18] text-sky-100 shadow-[inset_0_1px_0_rgba(186,230,253,0.22)]"
          : "border-ops-border/80 bg-[#080d18]/80 text-ops-muted hover:text-ops-text hover:border-sky-400/35"
      } ${className}`}
    >
      {ripple && (
        <span
          key={ripple.id}
          aria-hidden="true"
          className="ops-ripple-wave"
          style={{ left: ripple.x, top: ripple.y, width: ripple.size, height: ripple.size }}
        />
      )}
      <span className="relative z-10 inline-flex items-center gap-1.5">{children}</span>
    </button>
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
  const reduce = useReducedMotion();
  if (reduce) return <div className={className}>{children}</div>;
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

export function ParallaxAtlasCard({
  href,
  imageSrc,
  imageAlt,
  indexLabel,
  kicker,
  title,
  stat,
  body,
  credit,
  accentClass = "text-sky-300",
}: {
  href: string;
  imageSrc: string;
  imageAlt: string;
  indexLabel: string;
  kicker: string;
  title: string;
  stat: string;
  body: string;
  credit: string;
  accentClass?: string;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const reduce = useReducedMotion();
  const { scrollYProgress } = useScroll({
    target: containerRef,
    offset: ["start end", "end start"],
  });
  const imgY = useTransform(scrollYProgress, [0, 1], reduce ? ["0%", "0%"] : ["-7%", "7%"]);

  return (
    <div ref={containerRef} className="h-full">
      <Link href={href} className="group block h-full focus-visible:outline-none">
        <SpotlightCard className="ops-reticle h-full flex flex-col overflow-hidden rounded-2xl">
          <div className="relative aspect-[16/10] w-full overflow-hidden border-b border-ops-border/70 bg-[#04070e]">
            <motion.img
              src={imageSrc}
              alt={imageAlt}
              loading="lazy"
              style={{ y: imgY, scale: reduce ? 1 : 1.14 }}
              className="h-full w-full object-cover brightness-[0.68] contrast-115 saturate-110 transition-transform duration-700 ease-out group-hover:scale-[1.18]"
            />
            <div className="absolute inset-0 bg-gradient-to-t from-[#050811] via-[#050811]/30 to-[#03050a]/60 pointer-events-none" />
            <div className="absolute top-3.5 left-3.5 right-3.5 flex items-center justify-between gap-2 font-mono text-[10px]">
              <span className="rounded-md border border-white/15 bg-[#03050a]/80 px-2 py-0.5 text-ops-text backdrop-blur">
                {indexLabel}
              </span>
              <span className={`rounded-md border border-sky-400/30 bg-[#03050a]/80 px-2 py-0.5 backdrop-blur ${accentClass}`}>
                {stat}
              </span>
            </div>
            <p className="absolute bottom-2.5 right-3.5 font-mono text-[9.5px] text-slate-300/85 bg-[#03050a]/80 px-1.5 py-0.5 rounded backdrop-blur">
              {credit}
            </p>
          </div>
          <div className="p-5 flex-1 flex flex-col justify-between gap-3">
            <div>
              <p className={`font-mono text-[10px] uppercase tracking-[0.18em] mb-1.5 ${accentClass}`}>
                {kicker}
              </p>
              <h3 className="font-display text-lg font-semibold tracking-tight text-ops-text group-hover:text-sky-200 transition-colors">
                {title}
              </h3>
              <p className="text-xs text-ops-muted mt-1.5 leading-relaxed">{body}</p>
            </div>
            <span className="inline-flex items-center gap-1.5 font-mono text-[11px] text-sky-300 group-hover:translate-x-1 transition-transform">
              Inspect workspace →
            </span>
          </div>
        </SpotlightCard>
      </Link>
    </div>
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
    <header className="relative overflow-hidden rounded-2xl border border-ops-border/90 mb-6 ops-glass-v2">
      <img
        src={imageSrc}
        alt={imageAlt}
        className="absolute inset-0 h-full w-full object-cover opacity-[0.17] brightness-75 saturate-120 pointer-events-none select-none"
      />
      <div className="absolute inset-0 bg-gradient-to-r from-[#03050a] via-[#040812]/[0.88] to-[#03050a]/55 pointer-events-none" />
      <div
        aria-hidden="true"
        className="absolute top-0 left-8 right-8 h-px bg-gradient-to-r from-transparent via-sky-300/45 to-transparent pointer-events-none"
      />
      <div className="relative z-10 p-5 sm:p-7 flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4">
        <div className="max-w-2xl">
          <p className="font-mono text-[10.5px] uppercase tracking-[0.22em] text-sky-300/95 mb-1.5">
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
