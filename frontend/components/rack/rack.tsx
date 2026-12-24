"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Fragment, useEffect, useRef } from "react";
import { Mark } from "@/components/mark";
import { ROOMS, type Room } from "@/components/rooms";
import { RackMotion } from "./motion";
import css from "./rack.module.css";

interface RackProps {
  /** The page that is open. The patch cable is plugged into its blade. */
  current: Room | undefined;
  collapsed?: boolean;
  /** Under the brand plate: search. */
  tools: React.ReactNode;
  /** The unit at the bottom: status and controls. */
  children: React.ReactNode;
  /** Another page's blade is pointed at or focused, or none is any more. Not called for touch. */
  onPeek?: (room: Room | null, blade?: DOMRect) => void;
  onGo?: () => void;
}

/**
 * The main menu as a server rack. Every page is a blade with its own photograph: it slides out on
 * its rails when you reach for it, its neighbours make room, and the yellow cable from the logo
 * plugs into the page you are on.
 */
export function Rack({ current, collapsed = false, tools, children, onPeek, onGo }: RackProps) {
  const router = useRouter();
  const rack = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const socket = useRef<HTMLElement>(null);
  const cable = useRef<SVGGElement>(null);
  const motion = useRef<RackMotion | null>(null);

  useEffect(() => {
    const el = rack.current;
    if (!el || !cable.current || !socket.current) return;
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const faces = () => [...(list.current?.querySelectorAll<HTMLElement>(`.${css.front}`) ?? [])];
    const m = new RackMotion({ rack: el, socket: socket.current, faces, cable: cable.current }, calm);
    motion.current = m;
    const observer = new ResizeObserver(() => m.refit());
    observer.observe(el);
    return () => {
      observer.disconnect();
      m.stop();
      motion.current = null;
    };
  }, []);

  const href = current?.href;
  useEffect(() => {
    motion.current?.plugInto(list.current?.querySelector<HTMLElement>(`[data-href="${href}"] .${css.port}`) ?? null);
  }, [href]);

  return (
    <div
      className={css.stage}
      data-collapsed={collapsed || undefined}
      onPointerMove={(e) => {
        const r = rack.current?.getBoundingClientRect();
        if (!r || e.pointerType === "touch") return;
        motion.current?.lookAt(((e.clientX - r.left) / r.width) * 2 - 1, ((e.clientY - r.top) / r.height) * 2 - 1);
        motion.current?.light(e.clientX, e.clientY);
      }}
      onPointerLeave={() => {
        motion.current?.lookAt(0, 0);
        onPeek?.(null);
      }}
    >
      <div ref={rack} className={css.rack}>
        <span className={css.back} aria-hidden="true" />
        <div className={css.plate}>
          <Link href="/" prefetch={false} className={css.brand} aria-label="OpsWeave home">
            <Mark size={26} />
            <span>OpsWeave</span>
          </Link>
          <i ref={socket} className={css.socket} aria-hidden="true" />
        </div>
        {tools}
        <nav aria-label="Primary" className={css.nav}>
          <ul ref={list} className={css.blades}>
            {ROOMS.map((room, i) => {
              const on = room.href === href;
              const peek = (e: React.SyntheticEvent<HTMLElement>) => onPeek?.(on ? null : room, e.currentTarget.getBoundingClientRect());
              return (
                <Fragment key={room.href}>
                  {room.tests && !ROOMS[i - 1].tests && <li className={css.part}>How it was tested</li>}
                  <li className={css.slot} data-href={room.href} data-on={on || undefined}>
                    <Link
                      href={room.href}
                      prefetch={false} // a page loads when you reach for its blade, not all of them at once
                      className={css.blade}
                      aria-current={on ? "page" : undefined}
                      onClick={() => {
                        onPeek?.(null);
                        onGo?.();
                      }}
                      onPointerEnter={(e) => {
                        router.prefetch(room.href);
                        if (e.pointerType !== "touch") peek(e);
                      }}
                      onFocus={(e) => {
                        router.prefetch(room.href);
                        if (e.currentTarget.matches(":focus-visible")) peek(e);
                      }}
                      onBlur={() => onPeek?.(null)}
                    >
                      <span className={css.body}>
                        <i className={css.top} />
                        <i className={css.bottom} />
                        <i className={css.left} />
                        <i className={css.right} />
                        <span className={css.front}>
                          <img src={`/photos/${room.photo}-card.webp`} alt="" loading="lazy" width={640} height={420} />
                          <span className={css.name}>{room.title}</span>
                          <i className={css.led} />
                          <i className={css.port} />
                        </span>
                      </span>
                    </Link>
                  </li>
                </Fragment>
              );
            })}
          </ul>
        </nav>
        <div className={css.foot}>{children}</div>
        <svg className={css.cable} aria-hidden="true">
          <g ref={cable}>
            <path className={css.cableShade} />
            <path className={css.cableBody} />
            <path className={css.cableShine} />
            <g>
              <rect x="-7" y="-6" width="28" height="12" rx="2.5" className={css.plug} />
              <rect x="-7" y="-6" width="28" height="4" rx="2" className={css.plugShine} />
            </g>
          </g>
        </svg>
      </div>
    </div>
  );
}
