"use client";

import { useEffect, useRef, useState } from "react";
import { can3D } from "@/lib/can-3d";
import { ordinal } from "@/lib/format";
import { SIGNALS } from "@/lib/signals";
import type { RoomModel } from "./model";
import type { RoomScene, RoomView } from "./scene";
import css from "./room.module.css";

export type { RoomView };

interface RoomProps {
  model: RoomModel;
  /** How far the analysis has come: 0 nothing, 1 calls, 2 metrics, 3 logs, 4 traces, 5 ranking. */
  stage?: number;
  /** Id of the service that is open, or null. */
  selected: string | null;
  onSelect: (id: string | null) => void;
  view?: RoomView;
  /** Off stops the swaying camera and the running calls. */
  moving?: boolean;
  className?: string;
}

/**
 * The services of an incident as real server cabinets. Light leaking through a door shows how strong
 * the metrics, logs and traces findings are; the door opens on hover, focus or selection. Every
 * cabinet is a button, so the room works by keyboard, and without 3D it is a row of flat cabinets.
 */
export function Room({ model, stage = 5, selected, onSelect, view = "front", moving = true, className }: RoomProps) {
  const { services } = model;
  const box = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const labels = useRef<Array<HTMLLIElement | null>>([]);
  const scene = useRef<RoomScene | null>(null);
  const [live, setLive] = useState(false);
  /** Set once it is clear that there will be no 3D, so that nothing changes its height while 3D is loading. */
  const [flat, setFlat] = useState(false);
  const [pointed, setPointed] = useState<number | null>(null);
  const found = services.findIndex((s) => s.id === selected);
  const picked = found < 0 ? null : found;

  const pick = useRef<(i: number | null) => void>(() => undefined);
  pick.current = (i) => onSelect(i === null || i === picked ? null : services[i].id);

  const state = useRef({ stage, pointed, picked, view, moving });
  state.current = { stage, pointed, picked, view, moving };
  useEffect(() => {
    scene.current?.set(state.current);
  }, [stage, pointed, picked, view, moving]);

  useEffect(() => {
    const el = box.current;
    const view3d = canvas.current;
    if (!el || !view3d) return;
    if (!can3D()) return setFlat(true);
    let gone = false;
    let made: RoomScene | null = null;
    const size = new ResizeObserver(() => made?.resize(el.clientWidth, el.clientHeight, parseFloat(getComputedStyle(el).getPropertyValue("--covered")) || 0));
    const sight = new IntersectionObserver(([entry]) => made?.setSeen(entry.isIntersecting));
    void import("./scene")
      .then(({ RoomScene }) => {
        if (gone) return;
        made = new RoomScene(view3d, model, {
          onReady: () => !gone && setLive(true),
          onLost: () => {
            if (gone) return;
            setLive(false);
            setFlat(true);
          },
          onPoint: setPointed,
          onPick: (i) => pick.current(i),
          onLabel: (i, x, y, near) => {
            const label = labels.current[i];
            if (!label) return;
            label.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
            label.style.zIndex = String(Math.round(near * 50));
          },
        });
        scene.current = made;
        made.set(state.current);
        size.observe(el);
        sight.observe(el);
      })
      .catch(() => !gone && setFlat(true));
    return () => {
      gone = true;
      setLive(false);
      size.disconnect();
      sight.disconnect();
      scene.current = null;
      made?.dispose();
    };
  }, [model]);

  const crowded = services.length > 8;
  const size = services.length <= 8 ? "large" : services.length <= 30 ? "middle" : "small";
  const ranked = stage >= 4.5;
  // the reading order is the order of the calls
  const order = services.map((_, i) => i).sort((a, b) => services[a].x - services[b].x || services[a].z - services[b].z);

  return (
    <div
      ref={box}
      className={`${css.room} ${className ?? ""}`}
      data-live={live || undefined}
      data-flat={flat || undefined}
      data-size={size}
      onKeyDown={(e) => e.key === "Escape" && selected && onSelect(null)}
    >
      <canvas ref={canvas} className={css.canvas} aria-hidden="true" />
      <ul className={css.services} aria-label="Services in this incident">
        {order.map((i) => {
          const s = services[i];
          const rank = ranked ? s.candidate?.rank : undefined;
          return (
            <li
              key={s.id}
              ref={(el) => {
                labels.current[i] = el;
              }}
              className={css.service}
              data-open={i === picked || i === pointed || undefined}
              data-aside={(picked !== null || pointed !== null) && i !== picked && i !== pointed ? true : undefined}
              data-first={rank === 1 || undefined}
              data-quiet={(crowded && !(rank && rank <= 3)) || undefined}
            >
              <button
                type="button"
                aria-pressed={i === picked}
                aria-label={rank ? `${s.name}, ranked ${ordinal(rank)}` : s.name}
                onClick={() => pick.current(i)}
                onPointerEnter={(e) => e.pointerType !== "touch" && setPointed(i)}
                onPointerLeave={() => setPointed(null)}
                onFocus={(e) => e.currentTarget.matches(":focus-visible") && setPointed(i)}
                onBlur={() => setPointed(null)}
              >
                {!live && (
                  <span className={css.cabinet}>
                    <span className={css.shelves}>
                      {SIGNALS.map((signal, k) => (
                        <i key={signal.id} style={{ background: signal.color, width: `${(s.findings[signal.id]?.share ?? 0) * 100 * Math.min(1, Math.max(0, stage - k - 1))}%` }} />
                      ))}
                    </span>
                    <img src={`/hall/door-${i % 2 ? "r" : "l"}.webp`} alt="" width={640} height={2336} />
                  </span>
                )}
                <span className={css.tag}>
                  {s.name}
                  {rank && <b>{ordinal(rank)}</b>}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
