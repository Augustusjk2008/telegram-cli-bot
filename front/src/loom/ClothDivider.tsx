import { useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";

const STORAGE_KEY = "loom:cloth-share";
const USUAL = 39;
const LEAST = 16;
const MOST = 62;

function readShare() {
  try {
    const value = Number(localStorage.getItem(STORAGE_KEY));
    return value >= LEAST && value <= MOST ? value : USUAL;
  } catch {
    return USUAL;
  }
}

/** The edge between the cloth and the workbench. Dragging it only moves a CSS property until it is let go. */
export function ClothDivider() {
  const handle = useRef<HTMLDivElement>(null);
  const [share, setShare] = useState(readShare);
  const dragged = useRef(share);

  const show = (next: number) => {
    dragged.current = Math.min(MOST, Math.max(LEAST, next));
    handle.current?.parentElement?.style.setProperty("--loom-share", String(dragged.current / 100));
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
    const house = event.currentTarget.parentElement!.getBoundingClientRect();
    const shelf = parseFloat(getComputedStyle(event.currentTarget).getPropertyValue("--loom-shelf")) || 0;
    show((event.clientX - house.left - shelf) / (house.width - shelf) * 100);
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
      className="loom-divider"
      role="separator"
      tabIndex={0}
      aria-orientation="vertical"
      aria-label="布面宽度"
      aria-valuemin={LEAST}
      aria-valuemax={MOST}
      aria-valuenow={Math.round(share)}
      title="拖动调整布面宽度，双击复原"
      onPointerDown={(event) => event.currentTarget.setPointerCapture(event.pointerId)}
      onPointerMove={onPointerMove}
      onLostPointerCapture={keep}
      onDoubleClick={() => { show(USUAL); keep(); }}
      onKeyDown={onKeyDown}
    />
  );
}
