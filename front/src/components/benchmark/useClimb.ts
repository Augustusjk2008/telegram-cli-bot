import { useLayoutEffect, type RefObject } from "react";
import { shownScore } from "./ladder";

const CLIMB_MS = 1500;
const isStill = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? true;

/**
 * All models climb at the same pace, and each stops at its score. The best one goes on alone.
 * React has everything in place from the start. This only holds it back for a moment. Another `turn` repeats it.
 */
export function useClimb(page: RefObject<HTMLElement | null>, ready: boolean, turn: number) {
  useLayoutEffect(() => {
    const root = page.current;
    if (!ready || !root || isStill()) return;
    const climbs = [...root.querySelectorAll<HTMLElement>(".bench-climb")].map((item) => ({ item, score: item.querySelector<HTMLElement>("[data-score]")! }));
    const lane = climbs[0]?.item.parentElement;
    const light = root.querySelector<HTMLElement>(".bench-climb-light");
    if (!lane || !light) return;
    const best = Math.max(...climbs.map(({ score }) => Number(score.dataset.score)));
    const start = performance.now();
    let frame = 0;
    root.dataset.climbing = "";

    /** A change in the meantime moves the goal, so it is read each time. */
    function place(height: number) {
      for (const { item, score } of climbs) {
        const goal = Number(score.dataset.score);
        item.style.width = `${Math.min(Number(item.dataset.width), height)}%`;
        score.textContent = String(shownScore(Math.min(goal, height)));
      }
    }
    function finish() {
      window.cancelAnimationFrame(frame);
      delete root!.dataset.climbing;
      place(100);
    }
    function step(now: number) {
      const passed = Math.min(1, (now - start) / CLIMB_MS);
      const height = best * (1 - (1 - passed) ** 2.4);
      place(height);
      const [from, to] = [root!.getBoundingClientRect(), lane!.getBoundingClientRect()];
      light!.style.transform = `translateX(${to.left - from.left + (to.width * height) / 100}px)`;
      if (passed < 1) frame = window.requestAnimationFrame(step);
      else finish();
    }
    step(start);
    return finish;
  }, [ready, turn]);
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
