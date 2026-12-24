"use client";

import { useRef } from "react";

interface DepthProps extends React.HTMLAttributes<HTMLDivElement> {
  /** Largest tilt in degrees. */
  tilt?: number;
}

/**
 * Turns towards the pointer in real perspective. Anything inside with the class `z-1`, `z-2` or
 * `z-3` floats at its own height, so layers slide against each other as the card turns. `--x` and
 * `--y` run from -1 to 1 with the pointer, for anything that should move by itself.
 * Styles live in globals.css (`.depth`); touch and reduced motion leave it flat.
 */
export function Depth({ tilt = 8, className = "", children, ...rest }: DepthProps) {
  const el = useRef<HTMLDivElement>(null);
  return (
    <div
      ref={el}
      className={`depth ${className}`}
      onPointerMove={(e) => {
        const box = el.current;
        if (!box || e.pointerType === "touch") return;
        const r = box.getBoundingClientRect();
        const x = ((e.clientX - r.left) / r.width) * 2 - 1;
        const y = ((e.clientY - r.top) / r.height) * 2 - 1;
        box.style.setProperty("--x", x.toFixed(3));
        box.style.setProperty("--y", y.toFixed(3));
        box.style.setProperty("--turn-y", `${(x * tilt).toFixed(2)}deg`);
        box.style.setProperty("--turn-x", `${(-y * tilt).toFixed(2)}deg`);
        box.style.setProperty("--glare-x", `${((x + 1) * 50).toFixed(1)}%`);
        box.style.setProperty("--glare-y", `${((y + 1) * 50).toFixed(1)}%`);
      }}
      onPointerLeave={() => {
        for (const name of ["--x", "--y"]) el.current?.style.setProperty(name, "0");
        for (const name of ["--turn-x", "--turn-y"]) el.current?.style.setProperty(name, "0deg");
      }}
      {...rest}
    >
      <div className="depth-body">{children}</div>
    </div>
  );
}
