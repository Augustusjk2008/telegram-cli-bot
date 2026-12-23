import { useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";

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

/** The edge between the room and the workbench. Dragging it only moves a CSS property until it is let go. */
export function Divider() {
  const handle = useRef<HTMLDivElement>(null);
  const [share, setShare] = useState(readShare);
  const dragged = useRef(share);

  const show = (next: number) => {
    dragged.current = Math.min(MOST, Math.max(LEAST, next));
    handle.current?.parentElement?.style.setProperty("--house-share", String(dragged.current / 100));
  };
  const keep = () => {
    setShare(dragged.current);
    try {
      localStorage.setItem(STORAGE_KEY, String(Math.round(dragged.current * 10) / 10));
    } catch {
      // The width then lasts until the page is closed.
    }
  };
  useLayoutEffect(() => show(dragged.current), []);

  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    if (!event.currentTarget.hasPointerCapture(event.pointerId)) return;
    const inside = event.currentTarget.parentElement!.getBoundingClientRect();
    const rail = parseFloat(getComputedStyle(event.currentTarget).getPropertyValue("--house-rail")) || 0;
    show((event.clientX - inside.left - rail) / (inside.width - rail) * 100);
  };
  const onKeyDown = (event: KeyboardEvent) => {
    const step = { ArrowLeft: -2, ArrowRight: 2 }[event.key];
    if (!step) return;
    event.preventDefault();
    show(dragged.current + step);
    keep();
  };
  return (
    <div
      ref={handle}
      className="house-divider"
      role="separator"
      tabIndex={0}
      aria-orientation="vertical"
      aria-label="房间宽度"
      aria-valuemin={LEAST}
      aria-valuemax={MOST}
      aria-valuenow={Math.round(share)}
      title="拖动调整房间宽度，双击复原"
      onPointerDown={(event) => event.currentTarget.setPointerCapture(event.pointerId)}
      onPointerMove={onPointerMove}
      onLostPointerCapture={keep}
      onDoubleClick={() => { show(USUAL); keep(); }}
      onKeyDown={onKeyDown}
    />
  );
}
