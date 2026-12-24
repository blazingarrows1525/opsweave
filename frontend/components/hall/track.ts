/** Small keyframe helpers. Everything on the page is a pure function of scroll progress. */

export type Key<T extends string> = { p: number } & Record<T, number>;

export const clamp01 = (x: number) => Math.min(1, Math.max(0, x));

/** 0 before `a`, 1 after `b`, eased in between. Also works backwards (a > b). */
export function ramp(p: number, a: number, b: number): number {
  const t = clamp01((p - a) / (b - a));
  return t * t * (3 - 2 * t);
}

export const mix = (a: number, b: number, t: number) => a + (b - a) * t;

/** Frame-rate independent smoothing. */
export const damp = (from: number, to: number, lambda: number, dt: number) => mix(to, from, Math.exp(-lambda * dt));

/**
 * Smooth curve through keyframes that never overshoots them (monotone cubic), so the camera
 * cannot swing through a wall between two hand-placed positions.
 */
export function track<T extends string>(keys: ReadonlyArray<Key<T>>, channel: T): (p: number) => number {
  const n = keys.length;
  const x = keys.map((k) => k.p);
  const y = keys.map((k) => k[channel] as number);
  const slope: number[] = [];
  for (let i = 0; i < n - 1; i++) slope.push((y[i + 1] - y[i]) / (x[i + 1] - x[i]));
  const m = y.map((_, i) => {
    if (i === 0 || i === n - 1) return 0;
    if (slope[i - 1] * slope[i] <= 0) return 0;
    const h0 = x[i] - x[i - 1];
    const h1 = x[i + 1] - x[i];
    const w0 = 2 * h1 + h0;
    const w1 = h1 + 2 * h0;
    return (w0 + w1) / (w0 / slope[i - 1] + w1 / slope[i]);
  });
  return (p: number) => {
    if (p <= x[0]) return y[0];
    if (p >= x[n - 1]) return y[n - 1];
    let i = 0;
    while (p > x[i + 1]) i++;
    const h = x[i + 1] - x[i];
    const t = (p - x[i]) / h;
    const t2 = t * t;
    const t3 = t2 * t;
    return (2 * t3 - 3 * t2 + 1) * y[i] + (t3 - 2 * t2 + t) * h * m[i] + (-2 * t3 + 3 * t2) * y[i + 1] + (t3 - t2) * h * m[i + 1];
  };
}
