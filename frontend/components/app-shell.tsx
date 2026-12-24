"use client";

import { ChevronsLeft, ChevronsRight, Menu, Search, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { CommandPalette } from "@/components/command-palette";
import { Mark } from "@/components/mark";
import { PhotoWall } from "@/components/photo-wall/photo-wall";
import { Rack } from "@/components/rack/rack";
import { ROOMS, roomFor, type Room } from "@/components/rooms";
import { Modal } from "@/components/ui";
import { isStaticSnapshotMode } from "@/lib/api";
import css from "./app-shell.module.css";

const DAY = 86_400_000;

/** When the bundled demo data was made. `null` with a live backend, or until the file has loaded. */
function useSnapshotDate(): { date: string; old: boolean } | null {
  const [made, setMade] = useState<{ date: string; old: boolean } | null>(null);
  useEffect(() => {
    if (!isStaticSnapshotMode()) return;
    fetch("/demo/status.json", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((d: { snapshot_generated_at_utc?: string } | null) => {
        const at = Date.parse(d?.snapshot_generated_at_utc ?? "");
        if (Number.isFinite(at)) setMade({ date: new Date(at).toISOString().slice(0, 10), old: Date.now() - at > 7 * DAY });
      })
      .catch(() => undefined);
  }, []);
  return made;
}

/** The photograph of a page, swinging out from the rack next to its blade. Pointer and keyboard only. */
function Peek({ at }: { at: { room: Room; x: number; y: number } | null }) {
  const last = useRef(at);
  if (at) last.current = at;
  const shown = last.current;
  return (
    <div
      className={css.peek}
      data-open={at !== null || undefined}
      style={shown ? { left: shown.x, top: `clamp(12px, ${shown.y - 130}px, calc(100vh - 300px))` } : undefined}
      aria-hidden="true"
    >
      <div className={css.peekCard}>
        <span className={css.peekPhoto}>
          {ROOMS.map((room) => (
            <img key={room.href} src={`/photos/${room.photo}-card.webp`} alt="" loading="lazy" data-on={room === shown?.room || undefined} />
          ))}
        </span>
        <b>{shown?.room.title}</b>
        <span>{shown?.room.line}</span>
      </div>
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const room = roomFor(usePathname());
  const made = useSnapshotDate();
  const aside = useRef<HTMLElement>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [peek, setPeek] = useState<{ room: Room; x: number; y: number } | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.metaKey || e.ctrlKey) || e.key.toLowerCase() !== "k") return;
      e.preventDefault();
      setPaletteOpen((v) => !v);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const search = (
    <button
      type="button"
      className={css.search}
      onClick={() => {
        setMenuOpen(false);
        setPaletteOpen(true);
      }}
      aria-label="Search (Ctrl+K)"
    >
      <Search size={16} aria-hidden="true" />
      <span>Search</span>
      <kbd>Ctrl K</kbd>
    </button>
  );
  const status = (
    <div className={css.status}>
      <p>
        <i aria-hidden="true" /> Read only
      </p>
      <p>Correlation is not causal certainty.</p>
      {made && (
        <p data-old={made.old || undefined}>
          Demo data from {made.date}
          {made.old && ", more than a week old"}
        </p>
      )}
    </div>
  );

  return (
    <div className={css.shell} data-collapsed={collapsed || undefined}>
      <a href="#content" className={css.skip}>
        Skip to the page
      </a>
      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} />

      <header className={css.bar}>
        <Link href="/" prefetch={false} className={css.barBrand} aria-label="OpsWeave home">
          <Mark /> OpsWeave
        </Link>
        <button type="button" onClick={() => setPaletteOpen(true)} aria-label="Search">
          <Search size={20} aria-hidden="true" />
        </button>
        <button type="button" onClick={() => setMenuOpen(true)} aria-label="Open the menu" aria-haspopup="dialog">
          <Menu size={22} aria-hidden="true" />
        </button>
      </header>
      <Modal open={menuOpen} onClose={() => setMenuOpen(false)} label="Menu" className={css.menu}>
        <div className={css.menuRack}>
          <Rack current={room} tools={search} onGo={() => setMenuOpen(false)}>
            {status}
            <button type="button" className={css.fold} onClick={() => setMenuOpen(false)}>
              <X size={16} aria-hidden="true" /> Close
            </button>
          </Rack>
        </div>
      </Modal>

      <aside ref={aside} className={css.side}>
        <Rack
          current={room}
          collapsed={collapsed}
          tools={search}
          onPeek={(next, blade) => {
            const edge = aside.current?.getBoundingClientRect().right ?? 0;
            setPeek(next && blade ? { room: next, x: edge + 6, y: blade.top + blade.height / 2 } : null);
          }}
        >
          {!collapsed && status}
          <button
            type="button"
            className={css.fold}
            onClick={() => setCollapsed((v) => !v)}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? <ChevronsRight size={17} aria-hidden="true" /> : <ChevronsLeft size={17} aria-hidden="true" />}
            {!collapsed && "Make narrow"}
          </button>
        </Rack>
      </aside>
      <Peek at={peek} />

      <main id="content" className={css.main}>
        {room && <PhotoWall photo={room.photo} />}
        <div className={css.content}>{children}</div>
      </main>
    </div>
  );
}
