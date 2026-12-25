import { createContext, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { bestWay, openStage, type Link, type Way } from "./sheet/link";
import type { Orders, Part, Setting } from "./sheet/orders";

/*
 * The one picture behind the words of the page. Every part of the page says what it wants to be drawn,
 * and all wishes of one moment go to the stage together, so that everything begins to move at once.
 */

const EMPTY: Required<Part> = { bands: [], dates: [], stems: [], leads: [], gauges: [], grounds: [], bodies: [], dragged: false, asOf: 0 };

export class Sheet {
  private readonly parts = new Map<string, Part>();
  private link: Link | null = null;
  private setting: Setting | null = null;
  private waiting = false;
  /** Since when something has been asked for that the browser has not shown yet, and the last glide of the words. */
  private since = 0;
  private glide: Animation | undefined;

  /** What one part of the page wants to be drawn; nothing takes it away again. */
  put(name: string, part: Part | null) {
    if (part ? this.parts.get(name) === part : !this.parts.has(name)) return;
    if (part) this.parts.set(name, part);
    else this.parts.delete(name);
    this.ask();
  }
  set(setting: Setting) {
    this.setting = setting;
    this.ask();
  }
  join(link: Link | null) {
    this.link = link;
    this.ask();
  }

  private ask() {
    if (this.waiting) return;
    this.waiting = true;
    if (!this.since) {
      this.since = performance.now();
      requestAnimationFrame(() => setTimeout(this.date));
    }
    // All parts of the page that change with the same rendering have spoken by then.
    queueMicrotask(() => {
      this.waiting = false;
      if (this.link && this.setting) this.link.take(this.orders(this.setting));
    });
  }
  /**
   * The browser lets the words glide as soon as it is ready for that, often some frames after they were told to.
   * Only their glide knows when that was, and the stage has to begin at the same moment. Nobody may ask for it
   * before the frame is done, or the browser begins at once and leaves out what it has no time to show.
   */
  private readonly date = () => {
    const { since } = this;
    this.since = 0;
    const glide = document.getAnimations?.().filter((one) => (one as CSSTransition).transitionProperty === "transform").at(-1);
    if (!glide || glide === this.glide) return;
    this.glide = glide;
    const { timeOrigin } = performance;
    // One that has been sent elsewhere before it began has another one after it.
    glide.ready.then(() => this.link?.began(timeOrigin + since, timeOrigin + Number(glide.startTime)), () => undefined);
  };
  private orders(setting: Setting): Orders {
    const orders: Orders = { ...EMPTY, ...setting };
    const all = orders as unknown as Record<string, readonly unknown[]>;
    for (const { dragged, asOf, ...part } of this.parts.values()) {
      if (dragged) orders.dragged = true;
      if (asOf) orders.asOf = asOf;
      for (const [key, list] of Object.entries(part)) all[key] = [...all[key], ...(list ?? [])];
    }
    return orders;
  }
}

const SheetContext = createContext<Sheet | null>(null);

/** Says what a part of the page wants to be drawn, for as long as it is there. */
export function useSheet(name: string, part: Part | null) {
  const sheet = useContext(SheetContext);
  useLayoutEffect(() => sheet?.put(name, part), [name, part, sheet]);
  useLayoutEffect(() => () => sheet?.put(name, null), [name, sheet]);
}

let best: Way | undefined;
/** Where one way fails, the next one is tried. */
const NEXT: Record<Way, Way> = { worker: "page", page: "plain", plain: "plain" };
/** A canvas can be given away only once, so a stage outlives a part of the page that is mounted anew at once. */
const stages = new WeakMap<HTMLCanvasElement, { link: Link; ends: number }>();

export function SheetProvider({ setting, children }: { setting: Setting; children: ReactNode }) {
  const [sheet] = useState(() => new Sheet());
  const canvas = useRef<HTMLCanvasElement>(null);
  // Where the worker cannot draw, the page tries it itself, and after that without the graphics card.
  const [way, setWay] = useState<Way>(() => best ??= bestWay());
  const [ready, setReady] = useState(false);

  useLayoutEffect(() => sheet.set(setting), [setting, sheet]);

  useLayoutEffect(() => {
    if (!canvas.current) return;
    let held = stages.get(canvas.current);
    if (held) window.clearTimeout(held.ends);
    else {
      const measured = import.meta.env.MODE === "bench";
      const link = openStage(canvas.current, {
        ready: () => setReady(true),
        failed: (reason) => {
          console.warn("house:", reason);
          // It has nothing more to say, and whatever it said last must not end the one after it.
          link.close();
          setWay((last) => last === way ? NEXT[way] : last);
        },
      }, way, measured);
      if (measured) (window as { STAGE?: Link }).STAGE = link;
      stages.set(canvas.current, held = { link, ends: 0 });
    }
    const own = held;
    const { link } = own;
    sheet.join(link);
    const onVisibility = () => link.show(document.visibilityState !== "hidden");
    onVisibility();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      sheet.join(null);
      own.ends = window.setTimeout(link.close, 0);
    };
  }, [sheet, way]);

  // The picture brings its own height, so nothing is stretched if it comes a little later than the page.
  // Its width is whole pixels of the screen, or at a zoom of 150 % everything in it would be a little soft.
  const { w, dpr } = setting;
  const style = useMemo(() => ({ width: Math.round(w * dpr) / dpr, height: "auto" }), [dpr, w]);
  // Where the stage draws only still pictures, the words do not glide either.
  useLayoutEffect(() => { document.documentElement.toggleAttribute("data-still", way === "plain"); }, [way]);
  useEffect(() => { document.documentElement.dataset.stage = ready ? "ready" : "opens"; }, [ready]);
  return (
    <SheetContext.Provider value={sheet}>
      <canvas key={way} ref={canvas} className="house-sheet" style={style} aria-hidden="true" />
      {children}
    </SheetContext.Provider>
  );
}
