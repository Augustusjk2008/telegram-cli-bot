import { useLayoutEffect, type RefObject } from "react";
import { digitsPath } from "./Digits";

const CLIMB_MS = 1400;
const isStill = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? true;

/**
 * One light passes over the whole board, which is `top` points wide. It leaves the strokes behind it, and each bar
 * stops at its score. React has everything in place from the start. This only holds it back for a moment. Another
 * `turn` repeats it.
 */
export function useClimb(page: RefObject<HTMLElement | null>, ready: boolean, top: number, turn: number) {
  useLayoutEffect(() => {
    const root = page.current;
    const light = root?.querySelector<HTMLElement>(".bench-climb-light");
    if (!ready || !root || !light || isStill()) return;
    const rows = [...root.querySelectorAll<HTMLElement>("li > .bench-rung")].map((row) => ({
      fills: [...row.querySelectorAll<HTMLElement>(".bench-fill")],
      lane: row.querySelector<HTMLElement>(".bench-lanes")!,
      score: row.querySelector<SVGElement>("[data-score]")!,
    }));
    if (!rows.length) return;
    const start = performance.now();
    let frame = 0;
    root.dataset.climbing = "";

    /** A change in the meantime moves the goal, so it is read each time. */
    function place(at: number) {
      for (const { fills, score } of rows) {
        for (const fill of fills) {
          const [from, to] = [Number(fill.dataset.from), Number(fill.dataset.to)];
          fill.style.width = `${Math.max(0, Math.min(to, at) - from)}%`;
          fill.style.visibility = at > from ? "" : "hidden";
        }
        const points = Math.min(Number(score.dataset.score), Math.round((at / 100) * top));
        score.firstElementChild!.setAttribute("d", digitsPath(String(points), Number(score.dataset.places)));
      }
    }
    function finish() {
      window.cancelAnimationFrame(frame);
      delete root!.dataset.climbing;
      for (const { lane } of rows) lane.style.clipPath = "";
      place(100);
    }
    function step(now: number) {
      const passed = Math.min(1, (now - start) / CLIMB_MS);
      const at = 100 * (1 - (1 - passed) ** 2);
      const [board, row, lane] = [root!, rows[0].lane.parentElement!, rows[0].lane].map((item) => item.getBoundingClientRect());
      const x = row.left + (row.width * at) / 100;
      place(at);
      for (const item of rows) item.lane.style.clipPath = `inset(-4px ${Math.max(0, lane.right - x)}px -4px -8px)`;
      light!.style.transform = `translateX(${x - board.left}px)`;
      if (passed < 1) frame = window.requestAnimationFrame(step);
      else finish();
    }
    step(start);
    return finish;
  }, [ready, top, turn]);
}

/** Rows that change places slide there. */
export function useSliding(list: RefObject<HTMLElement | null>) {
  useLayoutEffect(() => {
    const items = [...(list.current?.children || [])] as HTMLElement[];
    const still = isStill();
    for (const item of items) {
      const [before, now] = [Number(item.dataset.top ?? item.offsetTop), item.offsetTop];
      item.dataset.top = String(now);
      if (before !== now && !still) {
        item.animate([{ transform: `translateY(${before - now}px)` }, { transform: "none" }], { duration: 280, easing: "ease-out" });
      }
    }
  });
}
