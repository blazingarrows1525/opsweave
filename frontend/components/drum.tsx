import css from "./drum.module.css";

export interface Face {
  id: string;
  name: string;
  tone: "ok" | "warn" | "bad";
}

/** An indicator drum with three painted sides. It rolls to the side that is true now, and says it to screen readers. */
export function Drum({ faces, at }: { faces: readonly [Face, Face, Face]; at: string }) {
  const i = Math.max(0, faces.findIndex((f) => f.id === at));
  return (
    <span className={css.drum} data-tone={faces[i].tone}>
      <span className={css.body} style={{ "--at": i } as React.CSSProperties} aria-hidden="true">
        {faces.map((f, n) => (
          <span key={f.id} className={css.face} data-tone={f.tone} style={{ "--n": n } as React.CSSProperties}>
            {f.name}
          </span>
        ))}
      </span>
      <span role="status" className="sr-only">
        {faces[i].name}
      </span>
    </span>
  );
}
