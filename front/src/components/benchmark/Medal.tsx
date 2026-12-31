import { boardName } from "./bank";
import { digitsPath } from "./Digits";

const METALS = ["金", "银", "铜"];

/** 🥇🥈🥉 in the flat pen of the page, on a ribbon in the colour of the board. */
export function Medal({ place, board }: { place: number; board?: string }) {
  const name = `${board ? boardName(board) : ""}${METALS[place - 1]}牌`;
  return (
    <svg className="bench-medal" data-place={place} data-board={board} role="img" aria-label={name} viewBox="0 0 24 32">
      <title>{name}</title>
      <path className="bench-ribbon" d="M2 0H9L14 13H7ZM22 0H15L10 13H17Z" />
      <circle cx="12" cy="21" r="11" />
      <path className="bench-medal-digit" d={digitsPath(String(place), 1)} transform={`translate(${place === 1 ? 9 : 8.7} 16)`} />
    </svg>
  );
}
