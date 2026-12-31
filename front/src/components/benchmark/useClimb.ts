import { useLayoutEffect, type RefObject } from "react";
import { digitsPath } from "./Digits";

const CLIMB_MS = 1000;
/** One row starts after the other. */
const DELAY_MS = 80;
const isStill = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? true;

/**
 * The bars of a board, which is worth `top` points, shoot out one after the other, and the numbers count along.
 * React has everything in place from the start. This only holds it back for a moment. Another `turn` repeats it.
 */
export function useClimb(page: RefObject<HTMLElement | null>, ready: boolean, top: number, turn: string) {
  useLayoutEffect(() => {
    const root = page.current;
    if (!ready || !root || isStill()) return;
    const rows = [...root.querySelectorAll<HTMLElement>(".bench-place")].map((row) => ({
      pieces: [...row.querySelectorAll<HTMLElement>(".bench-piece")],
      score: row.querySelector<SVGElement>("[data-score]")!,
    }));
    const start = performance.now();
    let frame = 0;
    root.dataset.climbing = "";

    /** A change in the meantime moves the goal, so it is read each time. */
    function place({ pieces, score }: (typeof rows)[number], share: number) {
      const at = (share * 100 * Number(score.dataset.score)) / top;
      for (const piece of pieces) {
        const [from, to] = [Number(piece.dataset.from), Number(piece.dataset.to)];
        piece.style.width = `${share < 1 ? Math.max(0, Math.min(to, at) - from) : to - from}%`;
        piece.style.visibility = share === 1 || at > from ? "" : "hidden";
      }
      score.firstElementChild!.setAttribute("d", digitsPath(`${Math.round(share * Number(score.dataset.score))}${score.dataset.unit}`, Number(score.dataset.places)));
    }
    function finish() {
      window.cancelAnimationFrame(frame);
      delete root!.dataset.climbing;
      for (const row of rows) place(row, 1);
    }
    function step(now: number) {
      let done = true;
      rows.forEach((row, index) => {
        const passed = Math.min(1, Math.max(0, (now - start - index * DELAY_MS) / CLIMB_MS));
        place(row, 1 - (1 - passed) ** 3);
        done &&= passed === 1;
      });
      if (done) finish();
      else frame = window.requestAnimationFrame(step);
    }
    step(start);
    return finish;
  }, [page, ready, top, turn]);
}
