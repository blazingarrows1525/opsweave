/**
 * The rack's physics: it turns towards the pointer, light runs over the metal, and the yellow patch
 * cable swings over to the blade of the page you are on. The loop only runs while something moves.
 */
export interface RackParts {
  rack: HTMLElement;
  /** Where the cable comes out of the brand plate. */
  socket: HTMLElement;
  faces: () => HTMLElement[];
  cable: SVGGElement;
}

/** Centre of an element in the rack's own coordinates, before any 3D turn. */
function centreIn(rack: HTMLElement, el: HTMLElement): { x: number; y: number } {
  let x = el.offsetWidth / 2;
  let y = el.offsetHeight / 2;
  for (let at: HTMLElement | null = el; at && at !== rack; at = at.offsetParent as HTMLElement | null) {
    x += at.offsetLeft;
    y += at.offsetTop;
  }
  return { x, y };
}

export class RackMotion {
  private raf = 0;
  private last = 0;
  private turn = { x: 0, y: 0, toX: 0, toY: 0 };
  /** Height of the plug, with its speed and target. `null` until the first page is known. */
  private plug: { y: number; v: number; to: number } | null = null;
  /** The port the cable is plugged into. */
  private port: HTMLElement | null = null;

  constructor(private readonly parts: RackParts, private readonly calm: boolean) {}

  /** Turn to a pointer position, given as -1..1 across the rack, or back to rest. */
  lookAt(x: number, y: number) {
    if (this.calm) return;
    this.turn.toY = x * 5;
    this.turn.toX = -y * 3;
    this.wake();
  }

  light(clientX: number, clientY: number) {
    for (const el of this.parts.faces()) {
      const r = el.getBoundingClientRect();
      el.style.setProperty("--mx", `${(clientX - r.left).toFixed(0)}px`);
      el.style.setProperty("--my", `${(clientY - r.top).toFixed(0)}px`);
    }
  }

  plugInto(port: HTMLElement | null) {
    this.port = port;
    if (!port) {
      this.plug = null;
      this.parts.cable.style.opacity = "0";
      return;
    }
    this.parts.cable.style.opacity = "1";
    const to = centreIn(this.parts.rack, port).y;
    if (!this.plug || this.calm) {
      this.plug = { y: to, v: 0, to };
      this.draw();
    } else {
      this.plug.to = to;
      this.wake();
    }
  }

  /** The rack changed size: the plug stays in its blade. */
  refit() {
    if (!this.port || !this.plug) return;
    this.plug.to = centreIn(this.parts.rack, this.port).y;
    this.plug.y = this.plug.to;
    this.plug.v = 0;
    this.draw();
  }

  stop() {
    cancelAnimationFrame(this.raf);
    this.raf = 0;
  }

  private wake() {
    if (this.raf) return;
    this.last = performance.now();
    this.raf = requestAnimationFrame(this.tick);
  }

  private readonly tick = (now: number) => {
    const dt = Math.min(0.034, Math.max(0.001, (now - this.last) / 1000));
    this.last = now;
    const t = this.turn;
    const ease = 1 - Math.exp(-8 * dt);
    t.x += (t.toX - t.x) * ease;
    t.y += (t.toY - t.y) * ease;
    let busy = Math.abs(t.toX - t.x) + Math.abs(t.toY - t.y) > 0.02;
    const p = this.plug;
    if (p) {
      p.v += ((p.to - p.y) * 130 - p.v * 15) * dt;
      p.y += p.v * dt;
      busy ||= Math.abs(p.to - p.y) > 0.3 || Math.abs(p.v) > 4;
      if (!busy) {
        p.y = p.to;
        p.v = 0;
      }
    }
    this.draw();
    this.raf = busy ? requestAnimationFrame(this.tick) : 0;
  };

  private draw() {
    const { rack, cable } = this.parts;
    rack.style.setProperty("--turn-x", `${this.turn.x.toFixed(2)}deg`);
    rack.style.setProperty("--turn-y", `${this.turn.y.toFixed(2)}deg`);
    const p = this.plug;
    if (!p || !this.port) return;
    const from = centreIn(rack, this.parts.socket);
    const to = { x: centreIn(rack, this.port).x, y: p.y };
    // the faster it travels, the further it swings out; the plug lifts off its port on the way
    const swing = Math.min(46, Math.abs(p.v) * 0.035) + Math.abs(this.turn.y) * 1.2;
    const lift = Math.min(12, Math.abs(p.v) * 0.012);
    const slack = 30 + swing + Math.min(16, Math.abs(to.y - from.y) * 0.03);
    const end = to.x + 20 + lift;
    const d = `M${from.x} ${from.y}C${from.x + slack * 1.3} ${from.y + 14} ${end + slack * 1.15} ${(to.y - Math.min(40, (to.y - from.y) * 0.3)).toFixed(1)} ${end} ${to.y.toFixed(1)}`;
    for (const path of cable.querySelectorAll("path")) path.setAttribute("d", d);
    cable.querySelector("g")?.setAttribute("transform", `translate(${(to.x + lift).toFixed(1)} ${to.y.toFixed(1)})`);
  }
}
