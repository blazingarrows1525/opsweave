"use client";

import { Pause, Play } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Depth } from "@/components/depth";
import { Hall, HallSpace, Slab, useHall, useHallFrame } from "@/components/hall/hall";
import type { Placement, View } from "@/components/hall/scene";
import { mix, ramp } from "@/components/hall/track";
import { Mark } from "@/components/mark";
import { ROOMS } from "@/components/rooms";
import { CREDITS } from "./credits";
import { CpuChart, LogLines, SpanBars, type Evidence } from "./evidence-marks";
import css from "./landing.module.css";

const REPO = "https://github.com/blazingarrows1525/opsweave";

interface Score { service: string; score: number }
interface Run { status: string; answer: string | null; reasons: string[]; scores: Score[] }
export interface LandingFacts {
  gate: Record<string, Run>;
  policy: { min_top_score: number };
  evidence: Evidence;
  /** One row per benchmark case: suite, service, fault, 1 if the first guess was right, first guess. */
  cases: { suites: string[]; right: number; total: number; rows: [number, string, string, number, string][] };
  falseAlarms: { blamed: number; windows: number };
  /** First guesses on incidents recorded by other teams. */
  elsewhere: { right: number; total: number };
}

// ---------------------------------------------------------------- shared pieces

/** A tube lamp catching: two dips, then steady. Runs with the scroll, in both directions. */
function lamp(t: number): number {
  if (t <= 0) return 0;
  if (t >= 1) return 1;
  if (t < 0.25) return (t / 0.25) * 0.7;
  if (t < 0.4) return 0.7 - ((t - 0.25) / 0.15) * 0.45;
  if (t < 0.6) return 0.25 + ((t - 0.4) / 0.2) * 0.65;
  if (t < 0.72) return 0.9 - ((t - 0.6) / 0.12) * 0.3;
  return 0.6 + ((t - 0.72) / 0.28) * 0.4;
}

/** Copy that stays on screen while its chapter scrolls by, lit between two points of the story. */
function Pin({ from, to, className = "", children }: { from: number; to: number; className?: string; children: React.ReactNode }) {
  const { mode, goTo } = useHall();
  const el = useRef<HTMLDivElement>(null);
  useHallFrame((p) => {
    if (!el.current) return;
    const lit = lamp((p - from) / 0.13) * (1 - ramp(p, to - 0.1, to));
    el.current.style.opacity = lit.toFixed(3);
    el.current.style.pointerEvents = lit > 0.5 ? "auto" : "none";
  });
  return (
    <div
      className={css.pin}
      onFocus={(e) => {
        const lit = Number(el.current?.style.opacity || 1) > 0.5;
        if (mode === "live" && !lit && e.target.matches(":focus-visible")) goTo(Math.max(0, (from + to) / 2));
      }}
    >
      <div ref={el} className={`${css.copy} ${className}`}>
        {children}
      </div>
    </div>
  );
}

function Chapter({ id, length, still, children }: { id: string; length: number; still?: string; children: React.ReactNode }) {
  const { mode } = useHall();
  return (
    <section
      id={id}
      data-chapter
      className={css.chapter}
      style={{ "--len": length } as React.CSSProperties}
      aria-labelledby={`${id}-title`}
    >
      {mode === "still" && still && <img className={css.still} src={`/hall/${still}.webp`} alt="" loading="lazy" />}
      {children}
    </section>
  );
}

const facing = (o: number, x: number, y: number, s: number, yaw = 0): Placement => ({ x, y, s, yaw, opacity: o });

// ---------------------------------------------------------------- 0 arrival

const TITLE_AT = 0.95;
const titleWidth = (v: View) => (Math.min(0.83 * v.h, 0.88 * v.w) * (TITLE_AT + 1.3)) / v.f;
const titlePlace = (p: number) => (p < 0.62 ? facing(1 - ramp(p, 0.42, 0.56), 0, 1.5, TITLE_AT) : null);

function Arrival() {
  const { goTo, mode } = useHall();
  return (
    <Chapter id="start" length={170}>
      <HallSpace>
        <Slab width={titleWidth} place={titlePlace} className={css.titleSlab}>
          <h1 id="start-title" className={css.title}>
            <span>Something</span> <span>in here just</span> <span className={css.titleWide}>broke.</span>
          </h1>
        </Slab>
      </HallSpace>
      <Pin from={-1} to={0.4} className={css.lede}>
        <p>
          OpsWeave reads your metrics, logs and traces, names the machine that failed, and shows its proof. When the proof
          is thin, it says so.
        </p>
        <div className={css.actions}>
          <Link href="/command" className={css.key}>
            Open the app
          </Link>
          <Link href="/workbench" className={css.quiet}>
            Try the Evidence Gate
          </Link>
          <a
            href="#symptom"
            className={css.quiet}
            onClick={(e) => {
              if (mode !== "live") return;
              e.preventDefault();
              goTo(1.3);
            }}
          >
            Watch it find the fault
          </a>
        </div>
      </Pin>
    </Chapter>
  );
}

// ---------------------------------------------------------------- 1 symptom

const slowTag = (p: number, _t: number, v: View) =>
  p > 0.9 && p < 1.95 ? facing(ramp(p, 1.05, 1.2) * (1 - ramp(p, 1.7, 1.85)), mix(0.8, 0.66, v.tall), mix(2.02, 1.96, v.tall), mix(7.35, 7.5, v.tall), mix(-48, -62, v.tall)) : null;

function Symptom({ evidence }: { evidence: Evidence }) {
  const [before, after] = evidence.p95_ms.checkout;
  return (
    <Chapter id="symptom" length={190} still="still-1">
      <HallSpace>
        <Slab width={0.52} place={slowTag} className={css.tag}>
          <p>
            <b>checkout</b>
            <span>
              {after} ms, was {before} ms
            </span>
          </p>
        </Slab>
      </HallSpace>
      <Pin from={1.02} to={1.78} className={css.low}>
        <h2 id="symptom-title">Checkout is slow. Checkout isn&rsquo;t the problem.</h2>
        <p>
          The alert fires on the service customers touch. Its slowest requests went from {before} ms to {after} ms, so that
          is where everyone looks first.
        </p>
        <p className={css.fine}>This is the sample incident that ships with OpsWeave. The shop is made up; the analysis is real.</p>
      </Pin>
    </Chapter>
  );
}

// ---------------------------------------------------------------- 2 cause

const suspectTag = (p: number, _t: number, v: View) =>
  p > 2.1 && p < 3.1 ? facing(ramp(p, 2.42, 2.55) * (1 - ramp(p, 2.92, 3.0)), -0.86, mix(1.66, 1.6, v.tall), 15.02, 90) : null;

function ScoreList({ scores, threshold }: { scores: Score[]; threshold?: number }) {
  return (
    <div className={css.board} style={threshold ? ({ "--bar": threshold } as React.CSSProperties) : undefined}>
      <dl className={css.scores}>
        {scores.map((s, i) => (
          <div key={s.service} data-first={i === 0 || undefined}>
            <dt>{s.service}</dt>
            <dd>
              <i style={{ transform: `scaleX(${Math.max(s.score, 0.004)})` }} />
              <span>{s.score.toFixed(2)}</span>
            </dd>
          </div>
        ))}
      </dl>
      {threshold !== undefined && <p className={css.bar}>needs {threshold.toFixed(2)}</p>}
    </div>
  );
}

function Cause({ run, cpu }: { run: Run; cpu: Evidence["cpu"] }) {
  return (
    <Chapter id="cause" length={250} still="still-2">
      <HallSpace>
        <Slab width={0.37} place={suspectTag} className={`${css.tag} ${css.tagRed}`}>
          <p>
            <b>payment</b>
            <span>
              CPU {Math.round(cpu.payment[0])}% to {Math.round(cpu.payment[cpu.payment.length - 1])}%
            </span>
          </p>
        </Slab>
      </HallSpace>
      <Pin from={2.28} to={3.0} className={css.right}>
        <h2 id="cause-title">The strongest suspect is one call deeper.</h2>
        <p>
          Checkout calls payment. OpsWeave weighs the metrics, logs and traces of every service it saw, and payment stands
          out in all three.
        </p>
        <ScoreList scores={run.scores} />
        <p className={css.fine}>These are ranking scores, not probabilities. A high score is a strong lead, not proof of cause.</p>
      </Pin>
    </Chapter>
  );
}

// ---------------------------------------------------------------- 3 evidence

/** Three plates leave the open cabinet and line up. On tall screens they pass one after the other. */
const plate = (i: number) => (p: number, time: number, v: View): Placement | null => {
  if (p < 2.95 || p > 4.1) return null;
  if (v.tall > 0.5) {
    const start = 3.1 + i * 0.27;
    const k = (p - start) / 0.27;
    if (k < -0.5 || k > 1.4) return null;
    const off = k < 0.2 ? (0.2 - k) * 1.5 : i < 2 && k > 0.8 ? (0.8 - k) * 1.5 : 0;
    const gone = i === 2 ? 1 - ramp(p, 3.9, 4.0) : 1;
    return { x: -0.3 - Math.abs(off) * 0.4, y: 1.17, s: 15.0 + off, yaw: 90 + off * 55, opacity: (1 - ramp(Math.abs(off), 0.25, 0.6)) * gone };
  }
  const out = ramp(p, 2.98 + i * 0.05, 3.24 + i * 0.05);
  const back = ramp(p, 3.84, 4.02);
  const side = i - 1;
  const k = out * (1 - back);
  return {
    x: mix(-1.0, side === 0 ? -0.42 : -0.34, k),
    y: mix(1.23, 1.235 + 0.006 * Math.sin(time * 0.8 + i * 2), k),
    s: mix(15.01, 15.01 + side * 1.1 * plateWide(v), k),
    yaw: 90 - side * 12 * k,
    opacity: ramp(k, 0.05, 0.5),
  };
};
const PLATES = [plate(0), plate(1), plate(2)];
/** The plates share the width the camera can see at their distance, and leave the edges free. */
const plateWide = (v: View) => Math.min(0.56, (0.27 * 1.2 * v.w) / v.f);
const plateWidth = (v: View) => mix(plateWide(v), 0.62, v.tall);

function Receipts({ evidence }: { evidence: Evidence }) {
  const failing = Object.keys(evidence.errors);
  const errors = Object.values(evidence.errors).reduce((a, b) => a + b, 0);
  const plates = [
    { photo: "noirlab-blue", title: "Metrics", say: "Payment CPU jumps the moment the alert fires. Checkout barely moves.", body: <CpuChart cpu={evidence.cpu} alertIndex={evidence.alert_index} /> },
    { photo: "noirlab-mixed", title: "Logs", say: `${errors} errors after the alert${failing.length === 1 ? `, every one from ${failing[0]}` : ""}.`, body: <LogLines logs={evidence.logs} /> },
    { photo: "fibre-spin", title: "Traces", say: "Payment slows down the most, and checkout calls payment.", body: <SpanBars p95={evidence.p95_ms} /> },
  ];
  return (
    <Chapter id="evidence" length={240} still="still-3">
      <Pin from={3.1} to={3.9} className={css.over}>
        <h2 id="evidence-title">Every answer comes with its receipts.</h2>
      </Pin>
      <HallSpace className={css.plates}>
        {plates.map((it, i) => (
          <Slab key={it.title} width={plateWidth} place={PLATES[i]} focusAt={3.5} className={css.plateSlab}>
            <Depth className={css.plate} tilt={7}>
              <div className={css.plateBody} data-signal={it.title.toLowerCase()}>
                <img src={`/photos/${it.photo}-card.webp`} alt="" loading="lazy" className={css.platePhoto} />
                <div className={css.plateText}>
                  <h3>{it.title}</h3>
                  <p>{it.say}</p>
                  {it.body}
                </div>
              </div>
            </Depth>
          </Slab>
        ))}
      </HallSpace>
    </Chapter>
  );
}

// ---------------------------------------------------------------- 4 the gate

const SIGNALS = ["metrics", "logs", "traces"] as const;

function explain(run: Run, on: number, healthy: boolean, threshold: number): string {
  if (healthy) return "These are the minutes before the fault. The metrics stay inside their normal range, so it blames nobody.";
  if (on === 0) return "With nothing plugged in there is nothing to weigh, so it stops.";
  const [first, second] = run.scores;
  if (!run.answer) return `The best score is ${first.score.toFixed(2)} and it needs ${threshold.toFixed(2)}. It won't guess.`;
  return `${first.service} scores ${first.score.toFixed(2)}, well ahead of ${second.service} at ${second.score.toFixed(2)}.`;
}

function Gate({ gate, threshold }: { gate: Record<string, Run>; threshold: number }) {
  const { scene } = useHall();
  const [on, setOn] = useState({ metrics: true, logs: true, traces: true });
  const [healthy, setHealthy] = useState(false);
  const plugged = SIGNALS.filter((s) => on[s]);
  const run = gate[healthy ? "healthy" : plugged.join("+") || "none"];

  useEffect(() => {
    scene?.setSignals(healthy ? { metrics: true, logs: true, traces: true } : on);
    scene?.setHealthy(healthy);
  }, [scene, on, healthy]);
  // the switches only change this chapter: everywhere else the incident plays in full
  useHallFrame((p) => {
    if (!scene) return;
    const here = p > 3.95 && p < 5;
    scene.setSignals(here && !healthy ? on : { metrics: true, logs: true, traces: true });
    scene.setHealthy(here && healthy);
  });

  return (
    <Chapter id="gate" length={220} still="still-4">
      <Pin from={4.12} to={4.86} className={css.right}>
        <h2 id="gate-title">Unplug a signal. See if it still answers.</h2>
        <p>These are real runs of the pipeline on this incident. Take away enough evidence and it refuses to name anyone.</p>
        <div className={css.switches} role="group" aria-label="Signals given to OpsWeave">
          {SIGNALS.map((s) => (
            <button
              key={s}
              type="button"
              data-signal={s}
              aria-pressed={on[s] && !healthy}
              onClick={() => {
                setHealthy(false);
                setOn((v) => (healthy ? { metrics: true, logs: true, traces: true } : { ...v, [s]: !v[s] }));
              }}
            >
              <i aria-hidden="true" />
              {s[0].toUpperCase() + s.slice(1)}
            </button>
          ))}
          <button type="button" data-signal="healthy" aria-pressed={healthy} onClick={() => setHealthy((v) => !v)}>
            <i aria-hidden="true" />
            Before the fault
          </button>
        </div>
        <div className={css.verdict} data-answer={run.answer ? "yes" : "no"} aria-live="polite">
          <p className={css.verdictWord}>{run.answer ? `It names ${run.answer}.` : "It names nobody."}</p>
          <p>{explain(run, plugged.length, healthy, threshold)}</p>
          {!healthy && run.scores.length > 0 && <ScoreList scores={run.scores.slice(0, 3)} threshold={threshold} />}
        </div>
      </Pin>
    </Chapter>
  );
}

// ---------------------------------------------------------------- 5 results

const resultsPlace = (p: number, _t: number, v: View) =>
  p > 5.1 && p < 6.1 ? facing(ramp(p, 5.36, 5.46) * (1 - ramp(p, 5.84, 5.92)), mix(-0.92, 0, v.tall), mix(1.36, 0.7, v.tall), 31.25) : null;
const resultsWidth = (v: View) => mix(1.74, 1.36, v.tall);

function Results({ cases, falseAlarms, elsewhere }: Pick<LandingFacts, "cases" | "falseAlarms" | "elsewhere">) {
  const { scene } = useHall();
  const label = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (!scene) return;
    scene.onHoverCase = (i, x, y) => {
      const el = label.current;
      if (!el) return;
      el.dataset.on = i >= 0 ? "yes" : "no";
      if (i < 0) return;
      const [suite, service, fault, right, guess] = cases.rows[i];
      el.textContent = `${cases.suites[suite]}, ${fault} fault in ${service}. ${right ? "First guess right." : `First guess was ${guess}.`}`;
      el.style.left = `${(x + 1) * 50}%`;
      el.style.top = `${(1 - y) * 50}%`;
      el.dataset.side = x > 0.35 ? "left" : "right";
    };
    return () => {
      scene.onHoverCase = undefined;
    };
  }, [scene, cases]);
  return (
    <Chapter id="results" length={240} still="still-5">
      <HallSpace>
        <Slab width={resultsWidth} place={resultsPlace} focusAt={5.6} className={css.resultsSlab}>
          <h2 id="results-title">
            {cases.total} recorded incidents. Right first time on {cases.right}.
          </h2>
          <p>
            Each drive in this wall is one incident from the public RCAEval benchmark, scored by a model that had never seen
            it. The {cases.total - cases.right} red ones are the ones it got wrong.
          </p>
          <p>
            On {elsewhere.total} incidents recorded by other teams it was right first time on only {elsewhere.right}. Expect
            that on a system it doesn&rsquo;t know.
          </p>
          <p>
            On {falseAlarms.windows} healthy windows it blamed a service {falseAlarms.blamed} times.
          </p>
          <Link href="/evaluation" className={css.quiet}>
            See every score
          </Link>
        </Slab>
      </HallSpace>
      <p ref={label} className={css.caseLabel} data-on="no" aria-hidden="true" />
    </Chapter>
  );
}

// ---------------------------------------------------------------- 6 the white hall

const ROOM_START = 39.2;
const ROOM_GAP = 1.92;
const roomPlace = (i: number) => (p: number, _t: number, v: View): Placement | null => {
  if (p < 6.0) return null;
  const s = ROOM_START + i * ROOM_GAP;
  const near = ramp(s - v.s, 0.7, 1.25);
  const far = 1 - ramp(s - v.s, 9, 13);
  const side = i % 2 ? 1 : -1;
  return facing(near * far * ramp(p, 6.08, 6.2), side * mix(0.6, 0.2, v.tall), mix(1.42, 1.5, v.tall), s, side * mix(-24, -9, v.tall));
};
const ROOM_PLACES = ROOMS.map((_, i) => roomPlace(i));
const roomWidth = (v: View) => mix(0.8, 0.62, v.tall);

function Rooms() {
  return (
    <Chapter id="rooms" length={560} still="still-6">
      <Pin from={6.06} to={6.36} className={css.white}>
        <h2 id="rooms-title">The lights are back on. Look around.</h2>
        <p>Each card ahead opens a part of the app. There is nothing to install and no account to make.</p>
      </Pin>
      <HallSpace className={css.rooms}>
        {ROOMS.map((room, i) => (
          <Slab key={room.href} width={roomWidth} place={ROOM_PLACES[i]} focusAt={(scene) => scene.progressAt(ROOM_START + i * ROOM_GAP - 1.9)} className={css.roomSlab}>
            <Depth tilt={9} className={css.roomDepth}>
              <Link href={room.href} className={css.room}>
                <img src={`/photos/${room.photo}-card.webp`} alt="" loading="lazy" width={640} height={420} />
                <span className={css.roomTitle}>{room.title}</span>
                <span className={css.roomLine}>{room.line}</span>
              </Link>
            </Depth>
          </Slab>
        ))}
      </HallSpace>
    </Chapter>
  );
}

// ---------------------------------------------------------------- page furniture

const STOPS = [
  { id: "start", at: 0, label: "Start" },
  { id: "symptom", at: 1.35, label: "The symptom" },
  { id: "cause", at: 2.62, label: "The suspect" },
  { id: "evidence", at: 3.5, label: "The evidence" },
  { id: "gate", at: 4.5, label: "Try it" },
  { id: "results", at: 5.6, label: "The results" },
  { id: "rooms", at: 6.2, label: "The app" },
];

function Furniture() {
  const { goTo, mode, scene } = useHall();
  const top = useRef<HTMLElement>(null);
  const rail = useRef<HTMLElement>(null);
  const [still, setStill] = useState(false);
  useHallFrame((p) => {
    const tone = p > 6.02 ? "day" : "night";
    if (top.current && top.current.dataset.tone !== tone) top.current.dataset.tone = tone;
    if (rail.current) {
      rail.current.dataset.tone = tone;
      const now = Math.min(STOPS.length - 1, Math.floor(p + 0.02));
      [...rail.current.querySelectorAll("a")].forEach((a, i) => {
        if (i === now) a.setAttribute("aria-current", "step");
        else a.removeAttribute("aria-current");
      });
    }
  });
  // without the scene, the bar turns dark once the bright chapter has reached it
  useEffect(() => {
    const bright = document.getElementById("rooms");
    if (mode !== "still" || !bright) return;
    const watch = new IntersectionObserver(
      ([entry]) => {
        if (top.current) top.current.dataset.tone = entry.boundingClientRect.top < window.innerHeight * 0.05 ? "day" : "night";
      },
      { rootMargin: "0px 0px -95% 0px" },
    );
    watch.observe(bright);
    return () => watch.disconnect();
  }, [mode]);
  const jump = (at: number) => (e: React.MouseEvent) => {
    if (mode !== "live") return;
    e.preventDefault();
    goTo(at);
  };
  return (
    <>
      <header ref={top} className={css.top} data-tone="night">
        <Link href="/" className={css.brand}>
          <Mark /> OpsWeave
        </Link>
        <nav aria-label="Site">
          {mode === "live" && (
            <button
              type="button"
              className={css.pause}
              aria-label={still ? "Play motion" : "Pause motion"}
              title={still ? "Play motion" : "Pause motion"}
              onClick={() => {
                scene?.setPaused(!still);
                setStill(!still);
              }}
            >
              {still ? <Play size={17} aria-hidden="true" /> : <Pause size={17} aria-hidden="true" />}
            </button>
          )}
          <a href="#results" onClick={jump(5.6)}>
            Results
          </a>
          <a href={REPO}>Code</a>
          <Link href="/command" className={css.topOpen}>
            Open the app
          </Link>
        </nav>
      </header>
      {mode === "live" && (
        <nav ref={rail} className={css.rail} aria-label="Chapters" data-tone="night">
          {STOPS.map((s) => (
            <a key={s.id} href={`#${s.id}`} onClick={jump(s.at)}>
              <span>{s.label}</span>
            </a>
          ))}
        </nav>
      )}
    </>
  );
}

export function Landing({ facts }: { facts: LandingFacts }) {
  const [results] = useState(() => facts.cases.rows.map((r) => r[3] === 1));
  return (
    <Hall results={results} className={css.page}>
      <a href="#rooms" className={css.skip}>
        Skip the story, go to the app pages
      </a>
      <Furniture />
      <main>
        <Arrival />
        <Symptom evidence={facts.evidence} />
        <Cause run={facts.gate["metrics+logs+traces"]} cpu={facts.evidence.cpu} />
        <Receipts evidence={facts.evidence} />
        <Gate gate={facts.gate} threshold={facts.policy.min_top_score} />
        <Results cases={facts.cases} falseAlarms={facts.falseAlarms} elsewhere={facts.elsewhere} />
        <Rooms />
      </main>
      <footer className={css.end}>
        <div>
          <h2>It watches. You decide.</h2>
          <p>OpsWeave only reads. It cannot restart, scale or change anything in your systems.</p>
          <div className={css.actions}>
            <Link href="/command" className={css.key}>
              Open the app
            </Link>
            <a href={REPO} className={css.quiet}>
              Read the code
            </a>
          </div>
        </div>
        <nav className={css.pages} aria-label="Pages of the app">
          <ul>
            {ROOMS.map((room) => (
              <li key={room.href}>
                <Link href={room.href}>{room.title}</Link>
              </li>
            ))}
          </ul>
        </nav>
        <details className={css.credits}>
          <summary>Photo credits</summary>
          <p>Every room, cabinet and cable on this page is a real photograph, cropped, flattened and colour graded.</p>
          <ul>
            {CREDITS.map((c) => (
              <li key={c.url}>
                <a href={c.url}>{c.title}</a>, {c.by}, {c.licence}
              </li>
            ))}
          </ul>
        </details>
      </footer>
    </Hall>
  );
}
