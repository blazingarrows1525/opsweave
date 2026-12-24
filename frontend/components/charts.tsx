"use client";

import { useId, useState } from "react";

/** Marks for charts that are not about metrics, logs or traces, which have their own colours. */
export const MARK = { main: "#4d9bff", rest: "#777c88", against: "#c9791a" } as const;

export interface BarRow {
  name: string;
  /** One value per series; null where nothing was measured. */
  values: Array<number | null>;
  /** More about this row, shown under its name. */
  note?: string;
  /** Overrides the colour of the series, to single out one row. */
  color?: string;
}

/**
 * Horizontal bars. Every bar has its name and number written next to it, so the chart is also its
 * own table and nothing depends on colour or on a pointer.
 */
export function Bars({
  label,
  rows,
  series = [{ name: "", color: MARK.main }],
  max,
  format = (v) => v.toLocaleString("en-GB"),
  mark,
}: {
  label: string;
  rows: BarRow[];
  series?: ReadonlyArray<{ name: string; color: string }>;
  max?: number;
  format?: (value: number) => string;
  /** A named reference value, drawn as a dashed line. */
  mark?: { name: string; value: number };
}) {
  const all = rows.flatMap((r) => r.values).filter((v): v is number => v !== null);
  const low = Math.min(0, ...all);
  const high = max ?? Math.max(0, ...all);
  const at = (v: number) => ((Math.min(v, high) - low) / (high - low || 1)) * 100;

  return (
    <div className="bars-box">
      {(series.length > 1 || mark) && (
        <ul className="mb-4 flex flex-wrap gap-x-6 gap-y-1.5 text-[0.92rem] text-ops-muted">
          {series.length > 1 &&
            series.map((s) => (
              <li key={s.name} className="flex items-center gap-2">
                <i className="h-3 w-3 rounded-sm" style={{ background: s.color }} aria-hidden="true" /> {s.name}
              </li>
            ))}
          {mark && (
            <li className="flex items-center gap-2">
              <i className="h-3.5 border-l-[1.5px] border-dashed border-ops-lamp" aria-hidden="true" /> {mark.name}: {format(mark.value)}
            </li>
          )}
        </ul>
      )}
      <ul className="bars" aria-label={label}>
        {rows.map((row) => (
          <li key={row.name} className="bar-row">
            <span className="bar-name">
              {row.name}
              {row.note && <small>{row.note}</small>}
            </span>
            <span className="bar-set">
              {row.values.map((v, i) => (
                <span key={series[i].name} className="bar-line">
                  <span className="bar-track" aria-hidden="true">
                    {v !== null && (
                      <i
                        data-minus={v < 0 || undefined}
                        style={{ left: `${at(Math.min(0, v))}%`, width: `${Math.max(0.4, at(Math.max(0, v)) - at(Math.min(0, v)))}%`, background: row.color ?? series[i].color }}
                      />
                    )}
                    {low < 0 && <em style={{ left: `${at(0)}%` }} />}
                    {mark && <b style={{ left: `${at(mark.value)}%` }} />}
                  </span>
                  <span className="bar-value">
                    {series.length > 1 && <span className="sr-only">{series[i].name}: </span>}
                    {v === null ? "not measured" : format(v)}
                  </span>
                </span>
              ))}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export interface CurvePoint {
  x: number;
  y: number;
  /** What the tooltip says about this point. */
  text: string;
}

/** One line over two shares from 0 to 1. The nearest point follows the pointer and the arrow keys. */
export function Curve({ label, points, xName, yName }: { label: string; points: CurvePoint[]; xName: string; yName: string }) {
  const [at, setAt] = useState<number | null>(null);
  const id = useId();
  const w = 720, h = 300, left = 52, bottom = 46, top = 14, right = 18;
  const low = Math.floor(Math.min(...points.map((p) => p.y)) * 10) / 10;
  const px = (x: number) => left + x * (w - left - right);
  const py = (y: number) => top + (1 - (y - low) / (1 - low || 1)) * (h - top - bottom);
  const pct = (v: number) => `${Math.round(v * 100)}%`;
  const ys = Array.from({ length: 5 }, (_, i) => low + ((1 - low) * i) / 4);
  const p = at === null ? null : points[at];

  const nearest = (clientX: number, box: DOMRect) => {
    const x = ((clientX - box.left) / box.width) * w;
    return points.reduce((best, q, i) => (Math.abs(px(q.x) - x) < Math.abs(px(points[best].x) - x) ? i : best), 0);
  };

  return (
    <div className="relative">
      <svg
        viewBox={`0 0 ${w} ${h}`}
        className="block w-full touch-pan-y rounded"
        role="slider"
        tabIndex={0}
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={points.length - 1}
        aria-valuenow={at ?? 0}
        aria-valuetext={points[at ?? 0].text}
        onPointerMove={(e) => setAt(nearest(e.clientX, e.currentTarget.getBoundingClientRect()))}
        onPointerLeave={() => setAt(null)}
        onFocus={() => setAt((i) => i ?? 0)}
        onBlur={() => setAt(null)}
        onKeyDown={(e) => {
          const step = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[e.key];
          if (!step) return;
          e.preventDefault();
          setAt((i) => Math.min(points.length - 1, Math.max(0, (i ?? 0) + step)));
        }}
      >
        <g fontSize="13" fill="#a9adb6" stroke="none">
          {ys.map((y) => (
            <g key={y}>
              <line x1={left} x2={w - right} y1={py(y)} y2={py(y)} stroke="#fff" strokeOpacity="0.08" />
              <text x={left - 9} y={py(y) + 4} textAnchor="end">{pct(y)}</text>
            </g>
          ))}
          {[0, 0.25, 0.5, 0.75, 1].map((x) => (
            <text key={x} x={px(x)} y={h - bottom + 19} textAnchor={x === 1 ? "end" : "middle"}>{pct(x)}</text>
          ))}
          <text x={(left + w - right) / 2} y={h - 6} textAnchor="middle">{xName}</text>
          <text x={left + 6} y={top + 12}>{yName}</text>
        </g>
        <polyline points={points.map((q) => `${px(q.x)},${py(q.y)}`).join(" ")} fill="none" stroke={MARK.main} strokeWidth="2" strokeLinejoin="round" />
        {points.map((q, i) => (
          <circle key={i} cx={px(q.x)} cy={py(q.y)} r={i === at ? 6 : 4} fill={i === at ? "#fff6e6" : MARK.main} stroke="#15171c" strokeWidth="2" />
        ))}
        {p && <line x1={px(p.x)} x2={px(p.x)} y1={top} y2={h - bottom} stroke="#fff6e6" strokeOpacity="0.4" />}
      </svg>
      <p id={id} className="mt-2 min-h-[1.5em] text-[0.95rem] text-ops-text">
        {p?.text ?? <span className="text-ops-muted">Point at the line, or use the arrow keys, to read a step.</span>}
      </p>
    </div>
  );
}
