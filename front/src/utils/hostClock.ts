/** A jump back this large means that one of the two clocks was set, not that an answer was slow. */
const SET_ANEW_MS = 3_000;

/** How far the clock of the host is ahead of this computer's, in milliseconds. Null until it has answered. */
let ahead: number | null = null;

/** Takes the `Date` header of an answer that has just arrived. */
export function readHostClock(date: string | null | undefined) {
  const seen = Date.parse(date || "") - Date.now();
  if (Number.isNaN(seen)) return;
  // The header leaves out the fraction of the second, and the way here takes time: the largest value is the closest.
  if (ahead === null || seen > ahead || ahead - seen > SET_ANEW_MS) ahead = seen;
}

/** The present moment for times that the host has written. The clock of this computer can differ from the host's. */
export const hostNow = () => Date.now() + (ahead ?? 0);
