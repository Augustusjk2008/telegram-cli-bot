import type { ReactNode } from "react";
import type { HouseScheme } from "./art/schemes";
import { Bust } from "./Bust";
import { lineText, roomLine, type Resident } from "./words";

/** Everybody in the house, one press away: the way from room to room without going outside. */
export function Rail({ residents, current, scheme, doorButton, children, onOpen }: {
  residents: readonly Resident[];
  current: string;
  scheme: HouseScheme;
  doorButton: ReactNode;
  children: ReactNode;
  onOpen: (alias: string) => void;
}) {
  return (
    <nav className="house-rail" aria-label="智能体">
      {doorButton}
      <ul>
        {residents.map((resident) => {
          const { bot, name, home, busy, unread } = resident;
          const line = roomLine(resident);
          return (
            <li key={bot.alias}>
              <button
                type="button"
                className="house-neighbour"
                aria-label={`${name}，${lineText(line)}`}
                aria-current={bot.alias === current || undefined}
                title={lineText(line)}
                data-lit={busy || undefined}
                onClick={() => onOpen(bot.alias)}
              >
                <Bust look={home.look} lit={busy} height={28} scheme={scheme} />
                <span>{name}</span>
                {line.tone === "plea" ? <i className="house-seal">问</i> : unread ? <i className="house-seal">新</i> : null}
              </button>
            </li>
          );
        })}
      </ul>
      {children}
    </nav>
  );
}
