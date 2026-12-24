"use client";

import { Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { ROOMS } from "@/components/rooms";
import { Modal } from "@/components/ui";
import { when } from "@/lib/format";
import { useRecentInvestigations } from "@/lib/queries";
import css from "./command-palette.module.css";

interface Place {
  href: string;
  title: string;
  line: string;
  /** File name in public/photos, without the ending. */
  photo: string;
}

const START: Place = { href: "/", title: "Start page", line: "Walk through the machine hall again.", photo: "fermilab" };

/** Every page and the latest reports, one keystroke away. The photograph shows where Enter leads. */
function Finder({ onGo }: { onGo: () => void }) {
  const router = useRouter();
  const reports = useRecentInvestigations();
  const list = useRef<HTMLUListElement>(null);
  const [query, setQuery] = useState("");
  const [at, setAt] = useState(0);

  const places: Place[] = [
    ...ROOMS,
    ...(reports.data?.items ?? []).map((r) => ({
      href: `/investigations/${r.investigation_id}`,
      title: r.incident_id,
      line: `Report from ${when(r.created_at_utc)}`,
      photo: "discover",
    })),
    START,
  ];
  const wanted = query.toLowerCase().split(/\s+/).filter(Boolean);
  const found = places.filter((p) => wanted.every((word) => `${p.title} ${p.line}`.toLowerCase().includes(word)));
  const chosen = found[Math.min(at, found.length - 1)];

  const go = (place: Place) => {
    onGo();
    router.push(place.href);
  };
  const step = (by: number) => {
    const next = (found.indexOf(chosen) + by + found.length) % found.length;
    setAt(next);
    list.current?.children[next]?.scrollIntoView({ block: "nearest" });
  };

  return (
    <div className={css.panel}>
      <label className={css.entry}>
        <Search size={19} aria-hidden="true" />
        <input
          type="text"
          role="combobox"
          aria-label="Search pages and reports"
          aria-expanded="true"
          aria-controls="places"
          aria-activedescendant={chosen && `place-${found.indexOf(chosen)}`}
          autoComplete="off"
          spellCheck={false}
          placeholder="Page or incident"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setAt(0);
          }}
          onKeyDown={(e) => {
            if (!chosen) return;
            if (e.key === "ArrowDown") step(1);
            else if (e.key === "ArrowUp") step(-1);
            else if (e.key === "Enter") go(chosen);
            else return;
            e.preventDefault();
          }}
        />
      </label>
      <ul ref={list} id="places" role="listbox" aria-label="Pages and reports" className={css.list}>
        {found.map((place, i) => (
          <li
            key={place.href}
            id={`place-${i}`}
            role="option"
            aria-selected={place === chosen}
            className={css.place}
            onPointerMove={() => setAt(i)}
            onClick={() => go(place)}
          >
            <img src={`/photos/${place.photo}-card.webp`} alt="" width={640} height={420} />
            <span>
              <b>{place.title}</b>
              <span>{place.line}</span>
            </span>
          </li>
        ))}
      </ul>
      {!chosen && <p className={css.none}>Nothing matches. Try the name of a page or of an incident.</p>}
      <div className={css.photo} aria-hidden="true">
        {places.map((place) => (
          <img key={place.href} src={`/photos/${place.photo}-card.webp`} alt="" data-on={place === chosen || undefined} />
        ))}
      </div>
    </div>
  );
}

export function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Modal open={open} onClose={onClose} label="Search" className={css.dialog}>
      <Finder onGo={onClose} />
    </Modal>
  );
}
