import type { ReactNode } from "react";
import { Face } from "./Face";
import type { Palette } from "./stage/palette";
import { lineText, roomLine, type Resident } from "./words";

/** Everybody, one press away: the way from one agent to another without going back to the wall. */
export function Rail({ residents, current, palette, back, onOpen }: {
  residents: readonly Resident[];
  current: string;
  palette: Palette;
  back: ReactNode;
  onOpen: (alias: string) => void;
}) {
  return (
    <nav className="house-rail" aria-label="智能体">
      {back}
      <ul>
        {residents.map((resident) => {
          const { bot, name, place, busy, unread, life } = resident;
          const line = roomLine(resident);
          return (
            <li key={bot.alias}>
              <button
                type="button"
                className="house-neighbour"
                aria-label={`${name}，${lineText(line)}`}
                aria-current={bot.alias === current || undefined}
                title={lineText(line)}
                data-state={line.tone === "plea" ? "plea" : busy ? "busy" : unread ? "new" : undefined}
                onClick={() => onOpen(bot.alias)}
              >
                <Face girl={life.chats[0]?.girl ?? life.state.girl} place={place} awake={busy || unread || life.state.rest === "rest"} size={30} palette={palette} />
                <span>{name}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
