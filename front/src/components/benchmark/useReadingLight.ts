import { useLayoutEffect, type RefObject } from "react";
import { formatPoints } from "./format";

const SWEEP_MS = 1100;

/**
 * Once the results are complete, a light passes over them from left to right. What it has passed is
 * inked, and each score goes up with the solved questions behind it. Everything is there from the start:
 * this only hides it for a moment, and not at all where motion is unwelcome.
 */
export function useReadingLight(page: RefObject<HTMLElement | null>, light: RefObject<HTMLElement | null>, ready: boolean) {
  useLayoutEffect(() => {
    const root = page.current;
    const beam = light.current;
    if (!ready || !root || !beam?.animate || (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? true)) return;
    const { left, width } = root.getBoundingClientRect();
    const place = (item: Element) => {
      const box = item.getBoundingClientRect();
      return Math.min(1, Math.max(0, (box.left + box.width / 2 - left) / width));
    };
    const marks = [...root.querySelectorAll<HTMLElement | SVGElement>(".bench-sheet .bench-bubble, .bench-bar")].map((item) => ({ item, at: place(item) }));
    for (const { item, at } of marks) item.style.setProperty("--at", `${Math.round(at * SWEEP_MS)}ms`);
    const scores = [...root.querySelectorAll<HTMLElement>("[data-score]")].map((item) => ({
      item,
      value: Number(item.dataset.score),
      solved: [...(item.closest("tr")?.querySelectorAll('.bench-bar[data-kind="passed"]') || [])].map(place).sort((one, other) => one - other),
    }));
    root.dataset.reading = "";
    beam.animate([{ transform: "translateX(0)" }, { transform: `translateX(${width}px)` }], { duration: SWEEP_MS });
    const start = performance.now();
    let frame = 0;

    function finish() {
      window.cancelAnimationFrame(frame);
      window.clearTimeout(timer);
      delete root!.dataset.reading;
      for (const { item } of marks) item.style.removeProperty("--at");
      for (const { item } of scores) item.textContent = formatPoints(Number(item.dataset.score));
    }
    function count(now: number) {
      const passed = (now - start) / SWEEP_MS;
      for (const { item, value, solved } of scores) {
        const behind = solved.filter((at) => at <= passed).length;
        item.textContent = formatPoints(solved.length ? (value * behind) / solved.length : value * Math.min(1, passed));
      }
      frame = window.requestAnimationFrame(count);
    }
    // The ink of the last mark needs a moment more than the light.
    const timer = window.setTimeout(finish, SWEEP_MS + 450);
    count(start);
    return finish;
  }, [ready]);
}
