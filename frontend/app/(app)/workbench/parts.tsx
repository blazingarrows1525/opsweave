"use client";

import { FileUp, X } from "lucide-react";
import Link from "next/link";
import { useId, useState } from "react";
import { Drum, type Face } from "@/components/drum";
import { Choice, StateBanner } from "@/components/ui";
import { getSessionConfig } from "@/lib/api";
import { useDemo } from "@/lib/queries";
import type { Answer, Source } from "@/lib/workbench";
import css from "./workbench.module.css";

/** The verdict stays in view while the reasons scroll by below it. */
export function VerdictBar({ faces, at, title, children, old, action }: { faces: readonly [Face, Face, Face]; at: string; title: string; children: React.ReactNode; old?: boolean; action?: React.ReactNode }) {
  return (
    <div className={css.bar} data-old={old || undefined}>
      <Drum faces={faces} at={at} />
      <div className="min-w-0 flex-[1_1_130px]">
        <p className="font-semibold leading-snug text-ops-lamp">{title}</p>
        <p className={css.barNote}>{children}</p>
      </div>
      {action}
    </div>
  );
}

/** Who worked the results out. */
function Origin({ demo }: { demo: boolean }) {
  return demo ? (
    <>
      The recordings are made up. Their results were worked out in advance by the code that the backend runs. To check your own,{" "}
      <Link href="/settings" className={css.link}>
        connect a backend
      </Link>
      .
    </>
  ) : (
    <>
      Worked out by your backend at <span className="[overflow-wrap:anywhere]">{getSessionConfig().baseUrl}</span>. The example recordings are made up.
    </>
  );
}

/** Pick an example or, with a connected backend, a file of your own that holds the named parts. */
export function SourcePicker({ examples, source, onSource, needs }: { examples: ReadonlyArray<{ id: string; name: string; line: string }>; source: Source; onSource: (s: Source) => void; needs: readonly string[] }) {
  const demo = useDemo();
  const field = useId();
  const [problem, setProblem] = useState("");
  const read = async (file: File | undefined) => {
    if (!file) return;
    setProblem("");
    try {
      const content = JSON.parse(await file.text()) as Record<string, unknown> | null;
      const missing = needs.filter((part) => typeof content?.[part] !== "object");
      if (!content || missing.length > 0) setProblem(`This file has no ${missing.map((m) => `"${m}"`).join(" and no ")} part. Download the example to see how it is built.`);
      else onSource({ ...source, own: { name: file.name, read: Date.now(), content } });
    } catch {
      setProblem("This file is not valid JSON.");
    }
  };
  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        <Choice label="Recording" options={examples} value={source.own ? "" : source.example} onChange={(example) => onSource({ example, own: null })} />
        {!demo && (
          <>
            <label htmlFor={field} className="key key-small cursor-pointer focus-within:outline focus-within:outline-[3px] focus-within:outline-offset-2 focus-within:outline-[#ffd21f]">
              <FileUp className="h-4 w-4" aria-hidden="true" /> Open your own
              <input
                id={field}
                type="file"
                accept="application/json,.json"
                className="sr-only"
                onChange={(e) => {
                  void read(e.target.files?.[0]);
                  e.target.value = ""; // or the same file could not be opened again after a change
                }}
              />
            </label>
            <a href={`/demo/workbench/${source.example}.json`} download className={css.link}>
              Download the example
            </a>
          </>
        )}
      </div>
      <p className="mt-3 max-w-[80ch] leading-relaxed text-ops-text">
        {source.own ? (
          <span className="inline-flex flex-wrap items-center gap-2">
            Your file {source.own.name}
            <button type="button" className="key key-small" onClick={() => onSource({ ...source, own: null })}>
              <X className="h-4 w-4" aria-hidden="true" /> Back to the examples
            </button>
          </span>
        ) : (
          examples.find((e) => e.id === source.example)?.line
        )}
      </p>
      {problem && (
        <p role="alert" className="mt-2 text-ops-bad">
          {problem}
        </p>
      )}
      <p className="mt-1.5 max-w-[80ch] text-[0.9rem] leading-relaxed text-ops-muted">
        <Origin demo={demo} />
      </p>
    </div>
  );
}

/** The answer, or what stands in its way. */
export function Answered<T>({ answer, children }: { answer: Answer<T>; children: (data: T) => React.ReactNode }) {
  if (answer.data === undefined || answer.error) return <StateBanner loading={!answer.error} error={answer.error} />;
  return children(answer.data);
}
