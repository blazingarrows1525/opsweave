"use client";

import { useEffect, useRef, useState } from "react";
import { can3D } from "@/lib/can-3d";
import type { Wall } from "./wall";
import css from "./photo-wall.module.css";

interface PhotoWallProps {
  /** File name in public/photos, without the ending. */
  photo: string;
  /** Which height of the photograph to keep in view: 0 is the top, 1 the bottom. */
  focus?: number;
}

/**
 * The photograph at the top of a page, built from drives that react to the pointer. It lives in the
 * app shell, so going to another page turns the drives over to the next photograph. Decoration
 * only: without 3D it is a plain picture.
 */
export function PhotoWall({ photo, focus = 0.5 }: PhotoWallProps) {
  const box = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const wall = useRef<Wall | null>(null);
  const wanted = useRef({ photo, focus });
  const [live, setLive] = useState(false);

  useEffect(() => {
    wanted.current = { photo, focus };
    void wall.current?.show(`/photos/${photo}.webp`, focus).catch(() => undefined);
  }, [photo, focus]);

  useEffect(() => {
    const el = box.current;
    const view = canvas.current;
    if (!el || !view || !can3D()) return;
    let gone = false;
    let w: Wall | null = null;
    const fit = () => w?.resize(el.clientWidth, el.clientHeight);
    const onMove = (e: PointerEvent) => {
      const r = el.getBoundingClientRect();
      const x = e.clientX - r.left;
      const y = e.clientY - r.top;
      w?.point(x, y, x >= 0 && x <= r.width && y >= 0 && y <= r.height);
    };
    const onLeave = () => w?.point(0, 0, false);
    const size = new ResizeObserver(fit);
    const sight = new IntersectionObserver(([entry]) => w?.setSeen(entry.isIntersecting));

    void import("./wall")
      .then(async ({ Wall }) => {
        if (gone) return;
        w = new Wall(view, () => !gone && setLive(false));
        wall.current = w;
        fit();
        await w.show(`/photos/${wanted.current.photo}.webp`, wanted.current.focus);
        if (gone) return;
        setLive(true);
        size.observe(el);
        sight.observe(el);
        window.addEventListener("pointermove", onMove, { passive: true });
        window.addEventListener("pointerdown", onMove, { passive: true });
        window.addEventListener("pointercancel", onLeave);
        document.documentElement.addEventListener("pointerleave", onLeave);
      })
      .catch(() => undefined); // the picture underneath stays

    return () => {
      gone = true;
      wall.current = null;
      size.disconnect();
      sight.disconnect();
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerdown", onMove);
      window.removeEventListener("pointercancel", onLeave);
      document.documentElement.removeEventListener("pointerleave", onLeave);
      w?.dispose();
    };
  }, []);

  return (
    <div ref={box} className={css.wall} data-live={live || undefined} aria-hidden="true">
      <img src={`/photos/${photo}.webp`} alt="" style={{ objectPosition: `50% ${focus * 100}%` }} />
      <canvas ref={canvas} />
    </div>
  );
}
