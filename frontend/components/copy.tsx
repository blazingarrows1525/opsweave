"use client";

import { Check, Copy } from "lucide-react";
import { useEffect, useState } from "react";

/** Copies a text. `what` names it for screen readers, such as "the command". */
export function CopyButton({ text, what }: { text: string; what: string }) {
  const [state, setState] = useState<"copied" | "refused" | null>(null);
  useEffect(() => {
    if (!state) return;
    const timer = setTimeout(() => setState(null), 2500);
    return () => clearTimeout(timer);
  }, [state]);
  const Icon = state === "copied" ? Check : Copy;
  return (
    <button
      type="button"
      className="key key-small shrink-0"
      onClick={() => {
        // browsers only offer the clipboard on https and on this computer
        const copying = navigator.clipboard?.writeText(text) ?? Promise.reject(new Error("no clipboard"));
        copying.then(
          () => setState("copied"),
          () => setState("refused"),
        );
      }}
    >
      <Icon className="h-4 w-4" aria-hidden="true" />
      <span aria-live="polite">
        {state === "copied" ? "Copied" : state === "refused" ? "Copy it by hand" : "Copy"}
        <span className="sr-only"> {what}</span>
      </span>
    </button>
  );
}

/** Something to paste elsewhere, with a button that copies it. */
export function Snippet({ title, what, text, children }: { title: string; what: string; text: string; children?: React.ReactNode }) {
  return (
    <div>
      <div className="mb-2 flex items-end justify-between gap-4">
        <div className="min-w-0">
          <h3 className="font-semibold text-ops-lamp">{title}</h3>
          {children && <p className="mt-0.5 max-w-[70ch] text-[0.92rem] leading-relaxed text-ops-muted">{children}</p>}
        </div>
        <CopyButton text={text} what={what} />
      </div>
      <pre tabIndex={0} role="region" aria-label={title} className={`well overflow-x-auto px-4 py-3 font-mono text-[0.82rem] leading-relaxed ${text.includes("\n") ? "" : "whitespace-pre-wrap [overflow-wrap:anywhere]"}`}>
        {text}
      </pre>
    </div>
  );
}
