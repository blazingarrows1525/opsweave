/** Without the system prefix: `payment` for `shop:payment`. */
export const shortName = (id: string) => id.split(":").pop() || id;

export const count = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString("en-GB")} ${n === 1 ? one : many}`;

export const percent = (share: number, digits = 1) => `${(share * 100).toFixed(digits)}%`;

/** `metric_analysis` as `Metric analysis`. */
export const words = (key: string) => {
  const text = key.replaceAll("_", " ").trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
};

/** The backend sends UTC, with or without the Z at the end. */
export function when(iso: string): string {
  const date = new Date(/(z|[+-]\d\d:?\d\d)$/i.test(iso) ? iso : `${iso}Z`);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
}

/** 1st, 2nd, 3rd, 4th … */
export function ordinal(n: number): string {
  const ending: Partial<Record<Intl.LDMLPluralRule, string>> = { one: "st", two: "nd", few: "rd" };
  return `${n}${ending[new Intl.PluralRules("en", { type: "ordinal" }).select(n)] ?? "th"}`;
}

export const ms = (v: number) => (v < 0.01 ? "under 0.01 ms" : `${v.toFixed(v < 1 ? 2 : 1)} ms`);

/** The backend sends the first 400 characters of a passage. */
const PASSAGE = 400;

/** A library passage without its Markdown signs, split into heading and text. */
export function passage(raw: string): { title: string; text: string } {
  const plain = raw.replace(/[`*]/g, "") + (raw.length >= PASSAGE ? "…" : "");
  const [head, ...lines] = plain.split("\n");
  if (lines.length > 0) {
    return { title: head.replace(/^(Runbook|Postmortem): /, "").replace(" | ", ": "), text: lines.filter((l) => !l.startsWith("#")).join("\n").trim() };
  }
  // past incidents are one line of `name=value` pairs
  const [title, ...facts] = plain.split(" | ");
  return { title, text: facts.map((f) => words(f.replace(/^([\w ]+)=/, "$1: "))).join("\n") };
}
