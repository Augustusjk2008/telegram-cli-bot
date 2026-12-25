/*
 * Watches how the pictures of quick movements come. A computer that cannot keep up gets fewer of them,
 * then smaller ones: never less to read.
 */

/** Names of drivers that let the processor do the work of a graphics card. */
export const NO_CARD = /swiftshader|llvmpipe|softpipe|basic render/i;

/** Milliseconds between two pictures of quick movement, and of typing hands, and the size of a picture. */
const LEVELS = [
  { quick: 1000 / 60, busy: 1000 / 30, resolution: 1 },
  { quick: 1000 / 30, busy: 1000 / 15, resolution: 1 },
  { quick: 1000 / 30, busy: 1000 / 15, resolution: 0.75 },
  { quick: 1000 / 20, busy: 1000 / 15, resolution: 0.6 },
] as const;
/** Milliseconds from the moment a picture is wanted to the next frame of an ordinary screen, and a little more. */
const LATE = 18.5;
/** Of so many pictures more than half have to be too slow. A single one may take as long as it likes. */
const PATIENCE = 24;
/** Milliseconds after which a better level is tried again; twice as long after every time that it was too much. */
const AGAIN = 90_000;
const SELDOM = 30 * 60_000;

export class Governor {
  level = 0;
  private slow = 0;
  private seen = 0;
  private since = performance.now();
  private wait = AGAIN / 2;

  /** Where the processor has to draw, it starts at the bottom, and stays there. */
  begin() { this.level = LEVELS.length - 1; this.wait = Infinity; }

  get quick() { return LEVELS[this.level].quick; }
  get busy() { return LEVELS[this.level].busy; }
  get resolution() { return LEVELS[this.level].resolution; }

  /**
   * A picture of a quick movement: how many milliseconds after the moment it was wanted it came, and
   * how long it took to make. Tells whether the size of the pictures has changed.
   */
  watch(late: number, work: number) {
    this.seen += 1;
    if (late > LATE || work > this.quick * 0.8) this.slow += 1;
    if (this.seen < PATIENCE) return false;
    const slow = this.slow > PATIENCE / 2;
    this.seen = this.slow = 0;
    const now = performance.now();
    if (slow && this.level < LEVELS.length - 1) {
      this.wait = Math.min(SELDOM, this.wait * 2);
      return this.change(this.level + 1, now);
    }
    return !slow && this.level > 0 && now - this.since > this.wait && this.change(this.level - 1, now);
  }

  private change(level: number, now: number) {
    const before = this.resolution;
    this.level = level;
    this.since = now;
    return this.resolution !== before;
  }
}
