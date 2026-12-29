import { useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { Strokes } from "./Strokes";

const STEPS: Record<string, number> = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1, PageUp: 10, PageDown: -10, Home: -100, End: 100 };
/** Where the keys start as long as there is no score. */
const MIDDLE = 50;

type Props = {
  label: string;
  /** From 0 to 100, null without one. */
  score: number | null;
  /** Follows the hand before anything is saved. Null once it lets go without a change. */
  onMove: (score: number | null) => void;
  onScore: (score: number) => void;
};

/** A hundred points, drawn along the strokes. */
export function ScoreScale({ label, score, onMove, onScore }: Props) {
  const [held, setHeld] = useState<number | null>(null);
  /** The hand can let go before its last step is drawn. */
  const latest = useRef<number | null>(null);
  const shown = held ?? score;

  function move(next: number | null) {
    latest.current = next;
    setHeld(next);
    onMove(next);
  }
  function done() {
    const next = latest.current;
    if (next === null) return;
    move(null);
    if (next !== score) onScore(next);
  }
  function follow(event: PointerEvent) {
    const { left, width } = event.currentTarget.getBoundingClientRect();
    move(Math.round(Math.min(1, Math.max(0, (event.clientX - left) / width)) * 100));
  }
  function step(event: KeyboardEvent) {
    const by = STEPS[event.key];
    if (!by) return;
    event.preventDefault();
    event.stopPropagation();
    const from = latest.current ?? score;
    move(from === null && Math.abs(by) < 100 ? MIDDLE : Math.min(100, Math.max(0, (from ?? MIDDLE) + by)));
  }
  return (
    <div
      className="bench-scale"
      role="slider"
      tabIndex={0}
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={shown ?? 0}
      aria-valuetext={shown === null ? "待评分" : `${shown} 分`}
      onPointerDown={(event) => {
        if (event.button) return;
        event.currentTarget.setPointerCapture(event.pointerId);
        follow(event);
      }}
      onPointerMove={(event) => { if (event.currentTarget.hasPointerCapture(event.pointerId)) follow(event); }}
      onPointerUp={done}
      onPointerCancel={() => move(null)}
      onKeyDown={step}
      onKeyUp={(event) => { if (STEPS[event.key]) done(); }}
      onBlur={done}
    >
      <Strokes groups={[{ share: (shown ?? 0) / 100, count: 50 }]} />
    </div>
  );
}
