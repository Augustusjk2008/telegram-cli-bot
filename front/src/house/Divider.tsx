import { useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { LIST, paneWidth } from "./plan";

const STORAGE_KEY = "house:room-share";
const USUAL = 39;
const LEAST = 18;
const MOST = 62;

function readShare() {
  try {
    const value = Number(localStorage.getItem(STORAGE_KEY));
    return value >= LEAST && value <= MOST ? value : USUAL;
  } catch {
    return USUAL;
  }
}

/** The edge between the pane and the workbench. `share` is the part of the width beside the list that the pane has. */
export function useDivider(width: number) {
  const [share, setShare] = useState(readShare);
  const [dragged, setDragged] = useState(false);
  const last = useRef(share);
  const room = Math.max(1, width - LIST.w);
  const pane = paneWidth(width, share / 100);
  // In a narrow window the pane may be wider than it was wished to be; the wish is kept for a wider one.
  const seen = pane / room * 100;

  const show = (next: number) => {
    last.current = Math.min(MOST, Math.max(LEAST, next));
    setShare(last.current);
  };
  const keep = () => {
    setDragged(false);
    try {
      localStorage.setItem(STORAGE_KEY, String(Math.round(last.current * 10) / 10));
    } catch {
      // The width then lasts until the page is closed.
    }
  };
  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    if (event.currentTarget.hasPointerCapture(event.pointerId)) show((event.clientX - LIST.w) / room * 100);
  };
  const onKeyDown = (event: KeyboardEvent) => {
    const next = { ArrowLeft: seen - 2, ArrowRight: seen + 2, Home: LEAST, End: MOST }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    show(next);
    keep();
  };
  const divider = (
    <div
      className="house-divider"
      role="separator"
      tabIndex={0}
      style={{ transform: `translateX(${LIST.w + pane}px)` }}
      aria-orientation="vertical"
      aria-label="左侧宽度"
      aria-valuemin={Math.round(Math.max(LEAST, paneWidth(width, 0) / room * 100))}
      aria-valuemax={MOST}
      aria-valuenow={Math.round(seen)}
      title="拖动调整宽度，双击复原"
      onPointerDown={(event) => {
        if (event.button !== 0) return;
        event.currentTarget.setPointerCapture(event.pointerId);
        setDragged(true);
      }}
      onPointerMove={onPointerMove}
      onLostPointerCapture={keep}
      onDoubleClick={() => { show(USUAL); keep(); }}
      onKeyDown={onKeyDown}
    />
  );
  return { share: share / 100, dragged, divider };
}
