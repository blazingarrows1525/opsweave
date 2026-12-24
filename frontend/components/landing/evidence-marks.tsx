"use client";

import { useState } from "react";
import css from "./landing.module.css";

export interface Evidence {
  alert_index: number;
  cpu: { payment: number[]; checkout: number[] };
  logs: { service: string; level: string; message: string }[];
  /** Error lines after the alert, per service. */
  errors: Record<string, number>;
  p95_ms: Record<string, number[]>;
}

const W = 380;
const H = 128;
const PAD = { left: 2, right: 92, top: 10, bottom: 20 };

/** CPU of the suspect against the service that raised the alert. One axis, 0 to 100 percent. */
export function CpuChart({ cpu, alertIndex }: { cpu: Evidence["cpu"]; alertIndex: number }) {
  const [at, setAt] = useState<number | null>(null);
  const n = cpu.payment.length;
  const x = (i: number) => PAD.left + (i / (n - 1)) * (W - PAD.left - PAD.right);
  const y = (v: number) => H - PAD.bottom - (v / 100) * (H - PAD.top - PAD.bottom);
  const line = (v: number[]) => v.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(d).toFixed(1)}`).join("");
  const last = n - 1;
  const seen = at ?? last;
  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      className={css.chart}
      role="img"
      aria-label={`CPU over the incident. Payment goes from ${cpu.payment[0]}% to ${cpu.payment[last]}% when the alert fires. Checkout goes from ${cpu.checkout[0]}% to ${cpu.checkout[last]}%.`}
      onPointerMove={(e) => {
        const r = e.currentTarget.getBoundingClientRect();
        const px = ((e.clientX - r.left) / r.width) * W;
        setAt(Math.max(0, Math.min(last, Math.round(((px - PAD.left) / (W - PAD.left - PAD.right)) * last))));
      }}
      onPointerLeave={() => setAt(null)}
    >
      <line x1={PAD.left} x2={W - PAD.right} y1={y(0)} y2={y(0)} className={css.axis} />
      <line x1={x(alertIndex)} x2={x(alertIndex)} y1={PAD.top - 4} y2={y(0)} className={css.reference} />
      <text x={x(alertIndex) - 5} y={PAD.top + 4} textAnchor="end" className={css.tick}>
        alert
      </text>
      <path d={line(cpu.checkout)} className={css.context} />
      <path d={line(cpu.payment)} className={css.metricsLine} />
      {at !== null && <line x1={x(at)} x2={x(at)} y1={PAD.top} y2={y(0)} className={css.axis} />}
      <circle cx={x(seen)} cy={y(cpu.checkout[seen])} r="4" className={css.contextDot} />
      <circle cx={x(seen)} cy={y(cpu.payment[seen])} r="4.5" className={css.metricsDot} />
      <text x={W - PAD.right + 10} y={y(cpu.payment[last]) + 4} className={css.value}>
        payment {Math.round(cpu.payment[seen])}%
      </text>
      <text x={W - PAD.right + 10} y={y(cpu.checkout[last]) + 4} className={css.tick}>
        checkout {Math.round(cpu.checkout[seen])}%
      </text>
    </svg>
  );
}

/** Slowest requests (95th percentile) before and after the alert. */
export function SpanBars({ p95 }: { p95: Evidence["p95_ms"] }) {
  const rows = Object.entries(p95).sort((a, b) => b[1][1] - a[1][1]);
  const max = Math.max(...rows.flatMap(([, v]) => v));
  return (
    <div className={css.spans}>
      <p className={css.legend}>
        <span className={css.keyBefore} /> before the alert
        <span className={css.keyAfter} /> after
      </p>
      {rows.map(([service, [before, after]]) => (
        <div key={service} className={css.spanRow} title={`${service}: ${before} ms before, ${after} ms after`}>
          <span className={css.spanName}>{service}</span>
          <span className={css.spanTrack}>
            <i className={css.barBefore} style={{ width: `${(before / max) * 100}%` }} />
            <i className={css.barAfter} style={{ width: `${(after / max) * 100}%` }} />
          </span>
          <span className={css.spanValue}>{after} ms</span>
        </div>
      ))}
    </div>
  );
}

export function LogLines({ logs }: { logs: Evidence["logs"] }) {
  return (
    <ul className={css.logs}>
      {logs.map((l, i) => (
        <li key={i} className={l.level === "ERROR" ? css.logError : undefined}>
          <span>{l.level}</span> {l.service}: {l.message}
        </li>
      ))}
    </ul>
  );
}
