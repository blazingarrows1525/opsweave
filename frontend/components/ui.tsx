"use client";

import { ChevronDown, CircleCheck, CircleHelp, CircleSlash, GitCompareArrows, Search, TriangleAlert, UserRoundCheck } from "lucide-react";
import { useEffect, useRef } from "react";
import { Depth } from "@/components/depth";

/** Lets a long name such as `RE2-OB:re2ob_checkoutservice_cpu_1` break after its signs instead of inside a word. */
const breakable = (name: string) => name.split(/(?<=[:_])/).flatMap((part, i) => (i === 0 ? [part] : [<wbr key={i} />, part]));

/** Title of a page, standing on its photo wall. */
export function PageHead({ title, children, action }: { title: string; children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <header className="flex min-h-[calc(var(--wall)-78px)] flex-wrap items-end justify-between gap-x-8 gap-y-5 pb-9">
      <div className="min-w-0 flex-[1_1_430px]">
        <h1
          className={`${title.length > 22 ? "text-[clamp(1.7rem,1.1rem+1.8vw,2.5rem)]" : "text-[clamp(2.1rem,1.2rem+2.6vw,3.5rem)]"} font-[760] leading-[0.98] tracking-[-0.03em] text-ops-lamp [font-stretch:110%] [overflow-wrap:anywhere] [text-shadow:0_2px_24px_rgb(0_0_0/0.8)]`}
        >
          {breakable(title)}
        </h1>
        <p className="mt-3 max-w-[62ch] text-pretty text-[1.05rem] leading-relaxed text-[#dcdde1] [text-shadow:0_1px_12px_#000]">{children}</p>
      </div>
      {action && <div className="shrink-0 pb-1">{action}</div>}
    </header>
  );
}

/** A native dialog that follows `open`. Escape and a click beside it ask for closing through `onClose`. */
export function Modal({ open, onClose, label, className, children }: { open: boolean; onClose: () => void; label: string; className: string; children: React.ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (open) dialog.current?.showModal();
    else dialog.current?.close();
  }, [open]);
  return (
    <dialog
      ref={dialog}
      className={className}
      aria-label={label}
      onClick={(e) => e.target === e.currentTarget && onClose()}
      onCancel={(e) => {
        e.preventDefault(); // or the dialog would be shut before `open` knows, and opening it again at once would fail
        onClose();
      }}
      onClose={() => !dialog.current?.open && onClose()}
    >
      {open && children}
    </dialog>
  );
}

/** A slab with an optional title row. */
export function Plate({
  title,
  note,
  action,
  children,
  className = "",
}: {
  title?: string;
  note?: React.ReactNode;
  action?: React.ReactNode;
  children?: React.ReactNode;
  className?: string;
}) {
  return (
    <section className={`plate ${className}`}>
      {(title || action) && (
        <div className="mb-4 flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
          <div className="min-w-0">
            {title && <h2 className="plate-title">{title}</h2>}
            {note && <p className="mt-1.5 max-w-[78ch] text-[0.94rem] leading-relaxed text-ops-muted">{note}</p>}
          </div>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export interface Readout {
  label: string;
  value: React.ReactNode;
  note?: React.ReactNode;
}

/** Numbers on blocks that turn towards the pointer. */
export function Readouts({ items }: { items: Readout[] }) {
  return (
    <ul className="grid gap-4 [grid-template-columns:repeat(auto-fit,minmax(min(100%,168px),1fr))]">
      {items.map((it) => (
        <li key={it.label}>
          <Depth tilt={11} className="h-full">
            <div className="tile">
              <p className="z-1 text-[0.92rem] text-ops-muted">{it.label}</p>
              <p className="z-2 mt-1 text-[1.85rem] font-[720] leading-tight tracking-[-0.02em] text-ops-lamp [font-stretch:104%] [overflow-wrap:anywhere]">{it.value}</p>
              {it.note && <p className="z-1 mt-1 text-[0.88rem] leading-snug text-ops-muted">{it.note}</p>}
            </div>
          </Depth>
        </li>
      ))}
    </ul>
  );
}

export interface Row {
  key: string;
  cells: React.ReactNode[];
  strong?: boolean;
}

/** The first column is a name, the others are numbers unless `text` lists their index. */
export function DataTable({ label, head, rows, text = [], tight }: { label: string; head: string[]; rows: Row[]; text?: number[]; tight?: boolean }) {
  const align = (i: number) => (i === 0 || text.includes(i) ? undefined : "num");
  return (
    <div tabIndex={0} role="region" aria-label={label} className="-mx-3 overflow-x-auto rounded">
      <table className={`sheet ${tight ? "sm:[&_td]:whitespace-nowrap [&_td]:!px-2.5 [&_th]:!px-2.5" : ""}`}>
        <thead>
          <tr>
            {head.map((h, i) => (
              <th key={h} scope="col" className={align(i)}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key} data-strong={row.strong || undefined}>
              {row.cells.map((cell, i) => (
                <td key={i} className={align(i)}>
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** A row that pulls out like a drawer. The closed drawer already says what is in it. */
export function Drawer({ title, finding, open, children }: { title: string; finding: React.ReactNode; open?: boolean; children: React.ReactNode }) {
  return (
    <details className="drawer" open={open}>
      <summary>
        <span className="min-w-0">
          <span className="block font-semibold text-ops-lamp">{title}</span>
          <span className="mt-0.5 block text-[0.94rem] leading-snug text-ops-muted">{finding}</span>
        </span>
        <ChevronDown className="h-5 w-5 shrink-0" aria-hidden="true" />
      </summary>
      <div className="p-4 pt-1 sm:px-5">{children}</div>
    </details>
  );
}

export function SearchField({ label, value, onChange, placeholder }: { label: string; value: string; onChange: (value: string) => void; placeholder?: string }) {
  return (
    <span className="relative block min-w-[min(100%,240px)] flex-1">
      <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ops-muted" aria-hidden="true" />
      <input type="search" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} className="field pl-10" />
    </span>
  );
}

/** One of a few options, as a row of switches. */
export function Choice<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: ReadonlyArray<{ id: T; name: string }>;
  value: T;
  onChange: (id: T) => void;
}) {
  return (
    <div role="group" aria-label={label} className="choice">
      {options.map((o) => (
        <button key={o.id} type="button" aria-pressed={o.id === value} onClick={() => onChange(o.id)}>
          {o.name}
        </button>
      ))}
    </div>
  );
}

const STATUS: Record<string, { name: string; tone: string; icon: typeof CircleCheck }> = {
  SUPPORTED_HYPOTHESIS: { name: "Supported by evidence", tone: "chip-ok", icon: CircleCheck },
  LOW_CONFIDENCE: { name: "Low confidence", tone: "chip-warn", icon: CircleHelp },
  CONFLICTING_EVIDENCE: { name: "Conflicting evidence", tone: "chip-warn", icon: GitCompareArrows },
  INSUFFICIENT_EVIDENCE: { name: "Not enough evidence", tone: "chip-warn", icon: CircleSlash },
  DATA_QUALITY_FAILURE: { name: "Data quality failure", tone: "chip-bad", icon: TriangleAlert },
  REQUIRES_HUMAN_REVIEW: { name: "Waiting for a human", tone: "chip-warn", icon: UserRoundCheck },
};

export function StatusChip({ status }: { status: string }) {
  const { name, tone, icon: Icon } = STATUS[status] ?? { name: status, tone: "", icon: CircleHelp };
  return (
    <span className={`chip ${tone}`}>
      <Icon className="h-4 w-4" aria-hidden="true" /> {name}
    </span>
  );
}

const CLAIM_KINDS: Record<string, string> = {
  observation: "Observed fact",
  model_prediction: "Model prediction",
  derived_calculation: "Calculation",
  interpretation: "Interpretation",
};

export const claimKind = (kind: string) => CLAIM_KINDS[kind] ?? kind;

export function StateBanner({ loading, error, empty, emptyText = "Nothing here yet." }: { loading?: boolean; error?: unknown; empty?: boolean; emptyText?: string }) {
  if (loading) {
    return (
      <p role="status" className="plate flex items-center gap-3 text-ops-muted">
        <span className="h-4 w-1.5 animate-pulse rounded-sm bg-[#1683ff]" /> Loading
      </p>
    );
  }
  if (error) {
    return (
      <p role="alert" className="plate flex items-start gap-3 text-ops-bad">
        <TriangleAlert className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
        <span>Could not load this: {error instanceof Error ? error.message : String(error)}</span>
      </p>
    );
  }
  if (empty) return <p className="plate text-ops-muted">{emptyText}</p>;
  return null;
}
