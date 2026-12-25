import { useCallback, useEffect, useReducer, useRef } from "react";
import type { TraceEventDetailLoader } from "../components/TraceEventDetail";
import { countLines, type LineCount, type WorkStep } from "../chat/workSteps";

/** Long edits read at the same time. */
const AT_ONCE = 4;
/** Long edits counted in one turn; an even longer turn leaves the rest without a number. */
const MOST_COUNTED = 120;
/** An edit that could not be read is asked for again so often, and each time so much later. */
const [ATTEMPTS, AGAIN_MS] = [3, 4_000];

/**
 * Lines changed by each step. The host sends long calls shortened, so the full text of a turn's long
 * edits is read in the background and only its line count is kept. `null` until a number is known.
 */
export function useLineCounts(turnId: string, steps: readonly WorkStep[], load: TraceEventDetailLoader, wanted: boolean) {
  const known = useRef(new Map<string, LineCount | null>());
  const failures = useRef(new Map<string, number>());
  const queue = useRef({ waiting: [] as (() => Promise<void>)[], busy: 0 });
  const [counted, refresh] = useReducer((value: number) => value + 1, 0);
  const [attempt, askAgain] = useReducer((value: number) => value + 1, 0);

  // A running turn hands over new steps all the time: that only renews the queue, never what is under way.
  useEffect(() => {
    const line = queue.current;
    const next = () => {
      while (line.busy < AT_ONCE && line.waiting.length > 0) {
        line.busy += 1;
        void line.waiting.shift()!().finally(() => {
          line.busy -= 1;
          next();
        });
      }
    };
    line.waiting = !wanted ? [] : steps
      .filter((step) => !step.lines)
      .slice(0, MOST_COUNTED)
      .map((step) => ({ step, key: `${turnId} ${step.id}` }))
      .filter(({ key }) => !known.current.has(key))
      .map(({ step, key }) => async () => {
        known.current.set(key, null);
        const full = await load(step.call).catch(() => null);
        if (!full) {
          const times = (failures.current.get(key) ?? 0) + 1;
          failures.current.set(key, times);
          if (times < ATTEMPTS) window.setTimeout(() => { known.current.delete(key); askAgain(); }, AGAIN_MS * times);
          return;
        }
        known.current.set(key, countLines(full));
        refresh();
      });
    next();
    return () => { line.waiting = []; };
  }, [attempt, load, steps, turnId, wanted]);

  return useCallback(
    (step: WorkStep) => step.lines ?? known.current.get(`${turnId} ${step.id}`) ?? null,
    // A new count is a new function, so that whatever shows the numbers renders again.
    [counted, turnId],
  );
}
