/** The movements of the ladder that CSS cannot do alone. */
import { useEffect, useRef, useState } from "react";

/** Leaves at once and settles slowly. The same as `--ease` in ladder.css. */
export const EASE = "cubic-bezier(.32,.72,0,1)";
const TWEEN_MS = 620;

export const isStill = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? true;

/** The same curve for numbers. */
function ease(passed: number) {
  let [low, high] = [0, 1];
  for (let round = 0; round < 22; round += 1) {
    const middle = (low + high) / 2;
    if (3 * 0.32 * middle * (1 - middle) ** 2 + middle ** 3 < passed) low = middle;
    else high = middle;
  }
  return 3 * 0.72 * low * (1 - low) ** 2 + 3 * low * low * (1 - low) + low ** 3;
}

/** Numbers on their way to `goal`, from `start` at first and then from wherever they are. */
export function useTween(goal: number[], start: number[]) {
  const [shown, setShown] = useState(() => (isStill() ? goal : start));
  const current = useRef(shown);
  const wanted = goal.join();
  useEffect(() => {
    const [from, to] = [current.current, wanted.split(",").map(Number)];
    const began = performance.now();
    let frame = 0;
    function step(now: number) {
      const passed = isStill() ? 1 : Math.min(1, Math.max(0, (now - began) / TWEEN_MS));
      const share = passed < 1 ? ease(passed) : 1;
      current.current = to.map((value, index) => from[index] + (value - from[index]) * share);
      setShown(current.current);
      if (passed < 1) frame = window.requestAnimationFrame(step);
    }
    step(began);
    return () => window.cancelAnimationFrame(frame);
  }, [wanted]);
  return shown;
}
