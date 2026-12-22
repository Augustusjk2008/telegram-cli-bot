import { useMemo } from "react";

const HOLE = 1.6;
const STEP = 5;
const ROWS = 4;
/** Bytes on the head of a sent card, and on the strip that runs along while one is written. */
const CARD_BYTES = 18;
const TAPE_BYTES = 110;

/** Bytes as punched holes: two columns per byte, high bits first. */
function punch(bytes: Iterable<number>) {
  const columns = [...bytes].flatMap((byte) => [byte >> 4, byte & 15]);
  const path = columns.map((bits, column) => Array.from({ length: ROWS }, (_, row) => {
    if (!(bits & (8 >> row))) return "";
    const x = column * STEP + STEP / 2 - HOLE;
    const y = row * STEP + STEP / 2;
    return `M${x} ${y}a${HOLE} ${HOLE} 0 1 0 ${HOLE * 2} 0a${HOLE} ${HOLE} 0 1 0 ${-HOLE * 2} 0`;
  }).join("")).join("");
  return { path, width: columns.length * STEP, height: ROWS * STEP };
}

function Holes({ bytes }: { bytes: Uint8Array }) {
  const { path, width, height } = punch(bytes);
  return <svg width={width} height={height} aria-hidden="true"><path d={path} /></svg>;
}

/** A loom reads its pattern from punched cards, and here the card is the message itself. */
export function PunchedRow({ text }: { text: string }) {
  const bytes = useMemo(() => new TextEncoder().encode(text.slice(0, CARD_BYTES)).slice(0, CARD_BYTES), [text]);
  return bytes.length > 0 ? <span className="loom-punches"><Holes bytes={bytes} /></span> : null;
}

/** The card being written: every letter is punched as it is typed, the newest next to the send button. */
export function PunchedTape({ text }: { text: string }) {
  const bytes = useMemo(() => new TextEncoder().encode(text.slice(-TAPE_BYTES)).slice(-TAPE_BYTES), [text]);
  return <span className="loom-punches loom-tape">{bytes.length > 0 ? <Holes bytes={bytes} /> : null}</span>;
}
