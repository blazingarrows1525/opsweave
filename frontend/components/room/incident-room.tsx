"use client";

import { Pause, Play, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Choice } from "@/components/ui";
import { count, ordinal, shortName } from "@/lib/format";
import { plainFinding, SIGNALS, type Signal } from "@/lib/signals";
import type { InvestigationReport } from "@/types/api";
import { buildRoom, type RoomModel, type Service } from "./model";
import { Room, type RoomView } from "./room";
import css from "./incident-room.module.css";

const LAST = 5;
const VIEWS = [
  { id: "front", name: "Front" },
  { id: "above", name: "From above" },
] as const;

/** The services that stand out in a signal, strongest first. */
const foundBy = (model: RoomModel, signal: Signal) =>
  model.services.filter((s) => (s.findings[signal]?.share ?? 0) > 0).sort((a, b) => b.findings[signal]!.share - a.findings[signal]!.share);

/** What each step of the analysis added, in words. */
function explain(model: RoomModel, step: number): string {
  if (step === 1) {
    return model.calls.length > 0
      ? `The traces show ${count(model.calls.length, "connection")} between ${count(model.services.length, "service")}. Each cable is a call that was seen, not proof of cause.`
      : "No calls were recorded for this incident, so there are no cables.";
  }
  if (step >= LAST) {
    const top = model.services.find((s) => s.candidate?.rank === 1);
    return top
      ? `${top.name} ranks first with a score of ${top.candidate!.score.toFixed(2)}. That is where to look first, not proof of cause.`
      : "OpsWeave did not rank any service for this incident.";
  }
  const { id } = SIGNALS[step - 2];
  const [first, ...rest] = foundBy(model, id);
  if (!first) return `Nothing unusual in the ${id}.${model.services.some((s) => s.findings[id]) ? " The changes they show are as small as in healthy systems." : ""}`;
  const what = plainFinding(id, first.findings[id]!.score, first.findings[id]!.summary);
  const who = rest.length > 0 ? `${first.name} stands out most in the ${id}, then ${rest.map((s) => s.name).join(" and ")}` : `Only ${first.name} stands out in the ${id}`;
  return `${who}. ${what}${rest.length > 0 ? ` in ${first.name}` : ""}.`;
}

function ServicePanel({ service, report, onOpen, onClose }: { service: Service; report?: string; onOpen: (id: string) => void; onClose: () => void }) {
  const { candidate } = service;
  const links = [
    { title: "Called by", ids: service.callers.map((e) => ({ id: e.caller_service_id, calls: e.faulty_call_count })), none: "None recorded" },
    { title: "Calls", ids: service.callees.map((e) => ({ id: e.callee_service_id, calls: e.faulty_call_count })), none: "None recorded" },
  ];
  return (
    <section className={css.panel} aria-label={`Findings for ${service.name}`}>
      <div className="flex items-start justify-between gap-3">
        <h3 className="text-[1.6rem] font-[720] leading-tight tracking-[-0.02em] text-ops-lamp [overflow-wrap:anywhere]">{service.name}</h3>
        <button type="button" onClick={onClose} aria-label="Close the cabinet" className="key key-small px-2">
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
      <p className="text-ops-muted">{candidate ? `Ranked ${ordinal(candidate.rank)} with a score of ${candidate.score.toFixed(3)}` : "Not ranked"}</p>
      <dl className="mt-3.5 space-y-2.5">
        {SIGNALS.map((signal) => {
          const finding = service.findings[signal.id];
          return (
            <div key={signal.id}>
              <dt className="flex items-center gap-2 font-semibold text-ops-lamp">
                <i className="h-3.5 w-1.5 rounded-sm" style={{ background: signal.color, opacity: finding?.share ? 1 : 0.25 }} aria-hidden="true" />
                {signal.name}
              </dt>
              <dd className="pl-3.5 text-[0.92rem] leading-snug text-ops-muted [overflow-wrap:anywhere]">
                {finding ? plainFinding(signal.id, finding.score, finding.summary) : "Nothing unusual found"}
                {finding?.share === 0 && ", which is normal"}
              </dd>
            </div>
          );
        })}
      </dl>
      <dl className="mt-3.5 grid grid-cols-2 gap-3 border-t border-white/10 pt-3 text-[0.92rem]">
        {links.map((group) => (
          <div key={group.title}>
            <dt className="font-semibold text-ops-lamp">{group.title}</dt>
            {group.ids.length === 0 && <dd className="text-ops-muted">{group.none}</dd>}
            {group.ids.map(({ id, calls }) => (
              <dd key={id}>
                <button type="button" onClick={() => onOpen(id)} className="text-left text-ops-text underline decoration-white/30 underline-offset-4 hover:decoration-ops-accent">
                  {shortName(id)}
                </button>{" "}
                <span className="text-ops-muted">{count(calls, "time")}</span>
              </dd>
            ))}
          </div>
        ))}
      </dl>
      {report && (
        <Link href={report} className="key mt-4 w-full">
          Read the full report
        </Link>
      )}
    </section>
  );
}

/**
 * An incident as a machine room, with the analysis replayed step by step: which services call each
 * other, what the metrics, logs and traces show, and which service OpsWeave ranks first. `linked`
 * adds the way to the full report, for pages that are not that report.
 */
export function IncidentRoom({ report, linked = true }: { report: InvestigationReport; linked?: boolean }) {
  const [narrow] = useState(() => typeof window !== "undefined" && window.innerWidth < 700);
  const model = useMemo(() => buildRoom(report, narrow ? 1.55 : undefined), [report, narrow]);
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [view, setView] = useState<RoomView>("front");
  const [moving, setMoving] = useState(true);
  const [selected, setSelected] = useState<string | null>(null);

  useEffect(() => {
    setSelected(null);
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    setStep(still ? LAST : 0);
    setPlaying(!still);
    setMoving(!still);
  }, [model]);

  useEffect(() => {
    if (!playing) return;
    if (step >= LAST) return setPlaying(false);
    const timer = setTimeout(() => setStep(step + 1), step === 0 ? 900 : 2300);
    return () => clearTimeout(timer);
  }, [playing, step]);

  const service = model.services.find((s) => s.id === selected);
  const steps = [
    { name: "Calls", note: String(model.calls.length), color: "#d6d8dd" },
    ...SIGNALS.map((s) => ({ name: s.name, note: count(foundBy(model, s.id).length, "service"), color: s.color as string })),
    { name: "Ranking", note: count(report.ranked_candidates.length, "service"), color: "#ff3b2f" },
  ];

  return (
    <div className={css.stage}>
      <div className={css.scene}>
        <Room model={model} stage={step} selected={selected} onSelect={setSelected} view={view} moving={moving} className={css.room} />
        <div className={css.controls}>
          <Choice
            label="Viewpoint"
            options={VIEWS}
            value={view}
            onChange={(v) => {
              setSelected(null);
              setView(v);
            }}
          />
          <button type="button" onClick={() => setMoving((m) => !m)} aria-label={moving ? "Pause motion" : "Play motion"} className="key key-small px-2.5">
            {moving ? <Pause className="h-4 w-4" aria-hidden="true" /> : <Play className="h-4 w-4" aria-hidden="true" />}
          </button>
        </div>
        {service && <ServicePanel service={service} report={linked ? `/investigations/${report.investigation_id}` : undefined} onOpen={setSelected} onClose={() => setSelected(null)} />}
      </div>

      <div className={css.console}>
        <button
          type="button"
          className="key key-go"
          onClick={() => {
            if (playing) return setPlaying(false);
            setSelected(null);
            if (step >= LAST) setStep(0);
            setPlaying(true);
          }}
        >
          {playing ? <Pause className="h-4 w-4" aria-hidden="true" /> : <Play className="h-4 w-4" aria-hidden="true" />}
          {playing ? "Pause replay" : "Replay the analysis"}
        </button>
        <ol className={css.steps} aria-label="Steps of the analysis">
          {steps.map((s, i) => (
            <li key={s.name}>
              <button
                type="button"
                className={css.step}
                data-done={step > i || undefined}
                aria-current={step === i + 1 ? "step" : undefined}
                style={{ "--lamp": s.color } as React.CSSProperties}
                onClick={() => {
                  setPlaying(false);
                  setStep(i + 1);
                }}
              >
                <b>{s.name}</b>
                <span>{s.note}</span>
              </button>
            </li>
          ))}
        </ol>
        <p className={css.caption} aria-live={playing ? "off" : "polite"}>
          {step > 0 ? explain(model, step) : "Reading the incident"}
        </p>
      </div>
    </div>
  );
}
