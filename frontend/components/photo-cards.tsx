import Link from "next/link";
import { Depth } from "@/components/depth";
import type { Room } from "@/components/rooms";

/** Links to other pages, each a deep window onto that page's photograph. */
export function PhotoCards({ rooms }: { rooms: Room[] }) {
  return (
    <ul className="grid gap-6 md:grid-cols-3">
      {rooms.map((room) => (
        <li key={room.href}>
          <Depth tilt={10}>
            <Link href={room.href} className="photo-card">
              <span className="photo-card-window">
                <img src={`/photos/${room.photo}-card.webp`} alt="" loading="lazy" width={640} height={420} />
              </span>
              <span className="z-3 photo-card-title">{room.title}</span>
              <span className="z-2 photo-card-line">{room.line}</span>
            </Link>
          </Depth>
        </li>
      ))}
    </ul>
  );
}
