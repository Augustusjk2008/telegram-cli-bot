/*
 * One clock for everything that moves on the page. A frame costs more than what is drawn in it, so
 * nothing asks for the browser's sixty a second: a quick movement gets thirty, any other one fifteen,
 * whoever sits still is looked at half as often, and whoever sleeps four times a second.
 */

export const LIVELY = 1000 / 30;
export const CALM = 1000 / 15;
export const RESTING = 1000 / 7.5;
export const ASLEEP = 250;

/** Lets `dt` seconds pass, draws if anything has changed, and tells when to be asked again, in ms. */
export type Moving = (dt: number) => number;

type Clock = { last: number; due: number };

/** Half a frame of an ordinary screen: one of its frames always comes this close to a beat. */
const TOLERANCE = 8.4;

/** The next beat of the clock after `ms`. Everybody moves on the same beats, so that they share their frames. */
function beat(now: number, ms: number) {
  const step = ms < CALM ? LIVELY : CALM;
  return Math.round((now + ms) / step) * step;
}

export class Theatre {
  private readonly parts = new Map<Moving, Clock>();
  private timer = 0;
  private frame = 0;

  constructor(private readonly page: Document = document) {
    page.addEventListener("visibilitychange", this.onVisibility);
  }

  close() {
    this.page.removeEventListener("visibilitychange", this.onVisibility);
    this.parts.clear();
    this.cancel();
  }

  /** Starts something; the function that comes back ends it. */
  add(part: Moving) {
    this.parts.set(part, { last: performance.now(), due: 0 });
    this.schedule();
    return () => {
      this.parts.delete(part);
      if (this.parts.size === 0) this.cancel();
    };
  }

  /** Something new has happened there: no waiting until it is due. */
  wake(part: Moving) {
    const clock = this.parts.get(part);
    if (!clock) return;
    clock.due = 0;
    this.schedule();
  }

  private readonly onVisibility = () => {
    this.cancel();
    if (this.page.visibilityState === "hidden") return;
    const now = performance.now();
    for (const clock of this.parts.values()) clock.last = now;
    this.schedule();
  };

  private cancel() {
    window.clearTimeout(this.timer);
    window.cancelAnimationFrame(this.frame);
    this.timer = 0;
    this.frame = 0;
  }

  private schedule() {
    this.cancel();
    if (this.parts.size === 0 || this.page.visibilityState === "hidden") return;
    const due = Math.min(...[...this.parts.values()].map((clock) => clock.due));
    const wait = due - performance.now();
    const draw = () => { this.frame = window.requestAnimationFrame(this.run); };
    if (wait <= TOLERANCE) draw();
    // Movements are drawn in step with the screen; what only waits does not even ask it for a frame.
    else if (wait <= CALM) this.timer = window.setTimeout(draw, Math.ceil(wait - TOLERANCE) + 1);
    else this.timer = window.setTimeout(this.run, wait);
  }

  private readonly run = () => {
    // Not the time a frame comes with: that may lie before the moment it was asked for.
    const now = performance.now();
    for (const [part, clock] of this.parts) {
      if (clock.due > now + TOLERANCE) continue;
      const dt = Math.max(0, Math.min(ASLEEP * 1.2, now - clock.last)) / 1000;
      clock.last = now;
      clock.due = beat(now, part(dt));
    }
    this.schedule();
  };
}
