"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { can3D } from "@/lib/can-3d";
import type { Anchor, HallScene, Placement, Space, View } from "./scene";
import css from "./hall.module.css";

/** `poster` until the scene has drawn, `live` with WebGL, `still` when 3D is off or unavailable. */
export type HallMode = "poster" | "live" | "still";

interface HallApi {
  mode: HallMode;
  scene: HallScene | null;
  /** Scrolls the page to a point of the story, given in chapters (2.5 is halfway through chapter 2). */
  goTo: (progress: number, smooth?: boolean) => void;
}

const HallContext = createContext<HallApi | null>(null);

export function useHall(): HallApi {
  const api = useContext(HallContext);
  if (!api) throw new Error("useHall must be used inside <Hall>");
  return api;
}

function isLight(): boolean {
  const memory = (navigator as Navigator & { deviceMemory?: number }).deviceMemory ?? 8;
  return window.matchMedia("(pointer: coarse)").matches || memory <= 4 || (navigator.hardwareConcurrency || 8) <= 4;
}

/**
 * The page shell for the walk-through: one fixed canvas behind normal, semantic HTML. The page's
 * sections marked `data-chapter` are the timeline, so the native scrollbar drives the camera.
 */
export function Hall({ results, className = "", children }: { results: boolean[]; className?: string; children: React.ReactNode }) {
  const root = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const stops = useRef<{ top: number; height: number }[]>([]);
  const [mode, setMode] = useState<HallMode>("poster");
  const [scene, setScene] = useState<HallScene | null>(null);

  const measure = useCallback(() => {
    const list = root.current?.querySelectorAll<HTMLElement>("[data-chapter]") ?? [];
    stops.current = [...list].map((el) => ({ top: el.getBoundingClientRect().top + window.scrollY, height: el.offsetHeight }));
  }, []);

  const progress = useCallback(() => {
    const list = stops.current;
    const y = window.scrollY;
    for (let i = list.length - 1; i >= 0; i--) {
      if (y < list[i].top && i > 0) continue;
      const length = i === list.length - 1 ? Math.max(1, list[i].height - window.innerHeight) : list[i].height;
      return i + Math.min(1, Math.max(0, (y - list[i].top) / length));
    }
    return 0;
  }, []);

  const goTo = useCallback((p: number, smooth = true) => {
    const list = stops.current;
    const i = Math.min(list.length - 1, Math.floor(p));
    if (i < 0) return;
    const length = i === list.length - 1 ? list[i].height - window.innerHeight : list[i].height;
    window.scrollTo({ top: list[i].top + (p - i) * length, behavior: smooth ? "smooth" : "auto" });
  }, []);

  useEffect(() => {
    const el = canvas.current;
    const page = root.current;
    if (!el || !page) return;
    if (!can3D()) {
      setMode("still");
      return;
    }
    let live: HallScene | null = null;
    let gone = false;
    const fit = () => {
      measure();
      live?.resize(el.clientWidth, el.clientHeight);
      live?.setProgress(progress());
    };
    const onScroll = () => live?.setProgress(progress());
    const onMove = (e: PointerEvent) => live?.setPointer(e.clientX, e.clientY, true);
    const onLeave = () => live?.setPointer(window.innerWidth / 2, window.innerHeight / 2, false);
    const onVisibility = () => (document.hidden ? live?.stop() : live?.start());

    import("./scene")
      .then(({ HallScene }) => {
        if (gone) return;
        live = new HallScene(el, {
          quality: isLight() ? "lite" : "high",
          results,
          onReady: () => {
            if (gone || !live) return;
            fit();
            live.jump(progress());
            setScene(live);
            setMode("live");
            if (!document.hidden) live.start();
          },
          onLost: () => {
            setScene(null);
            setMode("still");
          },
        });
        live.resize(el.clientWidth, el.clientHeight);
      })
      .catch(() => !gone && setMode("still"));

    const observer = new ResizeObserver(fit);
    observer.observe(el);
    observer.observe(page);
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("pointermove", onMove, { passive: true });
    window.addEventListener("pointerdown", onMove, { passive: true });
    document.documentElement.addEventListener("pointerleave", onLeave);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      gone = true;
      observer.disconnect();
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerdown", onMove);
      document.documentElement.removeEventListener("pointerleave", onLeave);
      document.removeEventListener("visibilitychange", onVisibility);
      live?.dispose();
    };
  }, [measure, progress, results]);

  const api = useMemo(() => ({ mode, scene, goTo }), [mode, scene, goTo]);
  return (
    <HallContext.Provider value={api}>
      <div ref={root} className={`${css.hall} ${className}`} data-hall={mode}>
        <div className={css.stage} aria-hidden="true">
          <picture>
            <source media="(max-aspect-ratio: 3/5)" srcSet="/hall/still-0-tall.webp" />
            <source media="(max-aspect-ratio: 9/10)" srcSet="/hall/still-0-tablet.webp" />
            {/* The first frame of the scene itself, so nothing jumps when the live view takes over. */}
            <img className={css.poster} src="/hall/still-0.webp" alt="" fetchPriority="high" />
          </picture>
          <canvas ref={canvas} className={css.canvas} />
        </div>
        {children}
      </div>
    </HallContext.Provider>
  );
}

/** Runs after every drawn frame with the smoothed story progress. Does nothing without the 3D scene. */
export function useHallFrame(onFrame: (progress: number) => void): void {
  const { scene } = useHall();
  const latest = useRef(onFrame);
  useEffect(() => {
    latest.current = onFrame;
  });
  useEffect(() => scene?.onFrame((p) => latest.current(p)), [scene]);
}

const SpaceContext = createContext<React.RefObject<Space | null> | null>(null);

/** A layer whose children stand inside the 3D hall. Without 3D it is an ordinary block in the page. */
export function HallSpace({ className = "", children }: { className?: string; children: React.ReactNode }) {
  const { scene } = useHall();
  const root = useRef<HTMLDivElement>(null);
  const cam = useRef<HTMLDivElement>(null);
  const space = useRef<Space | null>(null);
  useEffect(() => {
    if (!scene || !root.current || !cam.current || !space.current) return;
    space.current.root = root.current;
    space.current.cam = cam.current;
    return scene.addSpace(space.current);
  }, [scene]);
  // children register themselves before this effect runs, so the set has to exist from the first render
  if (space.current === null) space.current = { root: null as never, cam: null as never, anchors: new Set() };
  return (
    <SpaceContext.Provider value={space}>
      <div ref={root} className={css.space}>
        <div ref={cam} className={`${css.cam} ${className}`}>{children}</div>
      </div>
    </SpaceContext.Provider>
  );
}

export interface SlabProps extends React.HTMLAttributes<HTMLDivElement> {
  /** Width in metres, or a function of the view. Must be a stable reference, like `place`. */
  width: number | ((v: View) => number);
  place: (p: number, time: number, v: View) => Placement | null;
  /** Where to scroll when something inside gets keyboard focus. */
  focusAt?: number | ((scene: HallScene) => number);
}

/** Real HTML that stands at a place in the hall. */
export function Slab({ width, place, focusAt, className = "", children, ...rest }: SlabProps) {
  const { scene, goTo } = useHall();
  const space = useContext(SpaceContext);
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const anchors = space?.current?.anchors;
    if (!scene || !anchors || !el.current) return;
    const anchor: Anchor = { el: el.current, width, place };
    anchors.add(anchor);
    return () => {
      anchors.delete(anchor);
    };
  }, [scene, space, width, place]);
  return (
    <div
      ref={el}
      className={`${css.slab} ${className}`}
      onFocus={(e) => {
        if (!scene || focusAt === undefined || !e.target.matches(":focus-visible")) return;
        goTo(typeof focusAt === "number" ? focusAt : focusAt(scene));
      }}
      {...rest}
    >
      {children}
    </div>
  );
}
