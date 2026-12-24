"use client";

import { ArrowDown, ArrowUp, ChevronDown } from "lucide-react";
import { Fragment, useId, useLayoutEffect, useRef, useState } from "react";
import { SearchField } from "@/components/ui";
import { count } from "@/lib/format";
import css from "./ledger.module.css";

export interface Column<T> {
  id: string;
  name: string;
  /** What the rows are sorted by. Rows without a value always come last. */
  value: (row: T) => number | string | null;
  show: (row: T) => React.ReactNode;
}

interface LedgerProps<T> {
  label: string;
  /** What one row is, for the counter: "service". */
  unit: string;
  /** The first column names the row. */
  columns: ReadonlyArray<Column<T>>;
  rows: readonly T[];
  rowKey: (row: T) => string;
  /** Rows that deserve a look. They are tinted, and one switch leaves only them. */
  flagged: (row: T) => boolean;
  flaggedName: string;
  /** Opens under the row. */
  detail?: (row: T) => React.ReactNode;
  /** Changes with the data, so that new rows come in and old ones stay put. */
  seed: string;
}

const compare = (a: number | string, b: number | string) => (typeof a === "number" && typeof b === "number" ? a - b : String(a).localeCompare(String(b), "en"));

/**
 * A table to work with: every column sorts, a field filters, rows open. Rows glide to their new
 * place. Where the table would not fit, every row becomes a card with its column names inside.
 */
export function Ledger<T>({ label, unit, columns, rows, rowKey, flagged, flaggedName, detail, seed }: LedgerProps<T>) {
  const id = useId();
  const [sort, setSort] = useState<{ id: string; down: boolean } | null>(null);
  const [term, setTerm] = useState("");
  const [only, setOnly] = useState(false);
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set());

  const name = columns[0];
  const by = columns.find((c) => c.id === sort?.id);
  const wanted = term.trim().toLowerCase();
  const shown = rows.filter((r) => (!only || flagged(r)) && String(name.value(r)).toLowerCase().includes(wanted));
  if (by && sort) {
    shown.sort((a, b) => {
      const [x, y] = [by.value(a), by.value(b)];
      if (x === null || y === null) return Number(x === null) - Number(y === null);
      return sort.down ? compare(y, x) : compare(x, y);
    });
  }

  // names start at A, numbers at the largest; a third press brings back the order the rows came in
  const press = (column: Column<T>) => {
    const downFirst = rows.some((r) => typeof column.value(r) === "number");
    setSort((s) => (s?.id !== column.id ? { id: column.id, down: downFirst } : s.down === downFirst ? { id: column.id, down: !downFirst } : null));
  };

  const groups = useRef(new Map<string, HTMLElement>());
  const last = useRef({ order: "", tops: new Map<string, number>() });
  const order = shown.map(rowKey).join("\n");
  useLayoutEffect(() => {
    const tops = new Map([...groups.current].map(([key, el]) => [key, el.offsetTop]));
    if (last.current.order !== order && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      for (const [key, top] of tops) {
        const was = last.current.tops.get(key);
        if (was === undefined || was === top) continue;
        groups.current.get(key)?.animate([{ transform: `translateY(${was - top}px)` }, { transform: "none" }], { duration: 460, easing: "cubic-bezier(0.2, 0.9, 0.3, 1)" });
      }
    }
    last.current = { order, tops };
  });

  const Arrow = sort?.down ? ArrowDown : ArrowUp;
  return (
    <div className={css.box}>
      <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-3">
        <SearchField label={`Filter by ${name.name.toLowerCase()}`} value={term} onChange={setTerm} placeholder={name.name} />
        <label className={css.sortBy}>
          <span className="sr-only">Sort by</span>
          <select
            className="field"
            value={sort ? `${sort.id} ${sort.down ? "down" : "up"}` : ""}
            onChange={(e) => {
              const [column, way] = e.target.value.split(" ");
              setSort(column ? { id: column, down: way === "down" } : null);
            }}
          >
            <option value="">Not sorted</option>
            {columns.map((c) => (
              <Fragment key={c.id}>
                <option value={`${c.id} down`}>{c.name}, from the top</option>
                <option value={`${c.id} up`}>{c.name}, from the bottom</option>
              </Fragment>
            ))}
          </select>
        </label>
        <button type="button" className="key key-small" aria-pressed={only} onClick={() => setOnly((v) => !v)}>
          {flaggedName}
        </button>
        <span role="status" className="text-[0.92rem] text-ops-muted">
          {shown.length === rows.length ? count(rows.length, unit) : `${shown.length} of ${count(rows.length, unit)}`}
        </span>
      </div>

      {/* the roles are spelled out because as cards the parts are no longer laid out as a table */}
      <div tabIndex={0} role="region" aria-label={label} className={css.scroll}>
        <table role="table" className={`sheet ${css.table}`}>
          <thead role="rowgroup">
            <tr role="row">
              {columns.map((c, i) => (
                <th key={c.id} role="columnheader" scope="col" className={i === 0 ? undefined : "num"} aria-sort={sort?.id === c.id ? (sort.down ? "descending" : "ascending") : undefined}>
                  <button type="button" className={css.sort} onClick={() => press(c)}>
                    {c.name}
                    <Arrow className="h-3.5 w-3.5 shrink-0" data-on={sort?.id === c.id || undefined} aria-hidden="true" />
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          {shown.map((row, n) => {
            const key = rowKey(row);
            const isOpen = open.has(key);
            const more = `${id}-${n}`;
            return (
              <tbody
                key={`${seed} ${key}`}
                role="rowgroup"
                ref={(el) => {
                  if (el) groups.current.set(key, el);
                  return () => void groups.current.delete(key);
                }}
                className={css.group}
                data-flagged={flagged(row) || undefined}
                style={{ "--i": Math.min(n, 12) } as React.CSSProperties}
              >
                <tr role="row">
                  {columns.map((c, i) => (
                    <td key={c.id} role="cell" data-name={i === 0 ? undefined : c.name} className={i === 0 ? css.name : "num"}>
                      {i === 0 && detail ? (
                        <button
                          type="button"
                          className={css.open}
                          aria-expanded={isOpen}
                          aria-controls={isOpen ? more : undefined}
                          onClick={() =>
                            setOpen((was) => {
                              const next = new Set(was);
                              if (!next.delete(key)) next.add(key);
                              return next;
                            })
                          }
                        >
                          <ChevronDown className="h-4 w-4 shrink-0" aria-hidden="true" />
                          {c.show(row)}
                        </button>
                      ) : (
                        c.show(row)
                      )}
                    </td>
                  ))}
                </tr>
                {detail && isOpen && (
                  <tr role="row" id={more}>
                    <td role="cell" colSpan={columns.length} className={css.detail}>
                      <div>{detail(row)}</div>
                    </td>
                  </tr>
                )}
              </tbody>
            );
          })}
        </table>
      </div>
      {shown.length === 0 && <p className="py-6 text-center text-ops-muted">{only && !wanted ? "Nothing stands out here." : "No row has this name."}</p>}
    </div>
  );
}

/** A number over a small bar, with the limit it is held against. Without a value it says why. */
export function Meter({ value, text, max, limit, none = "no data" }: { value: number | null; text: string; max: number; limit?: number; none?: string }) {
  if (value === null) return <span className="text-ops-muted">{none}</span>;
  const at = (v: number) => `${Math.min(100, Math.max(0, (v / max) * 100))}%`;
  const over = limit !== undefined && value >= limit;
  return (
    <span className={css.meter} data-over={over || undefined}>
      <span>
        {text}
        {over && <span className="sr-only">, over the limit</span>}
      </span>
      <span className={css.track} aria-hidden="true">
        <i style={{ width: at(value) }} />
        {limit !== undefined && <b style={{ left: at(limit) }} />}
      </span>
    </span>
  );
}
