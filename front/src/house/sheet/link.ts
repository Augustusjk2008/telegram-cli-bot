import { NO_CARD } from "./governor";
import type { Orders } from "./orders";
import type { Events, Stage, Stats } from "./stage";
import StageWorker from "./worker?worker";

/*
 * Between the page and the stage. Where a worker can draw, the stage lives in one; otherwise the same
 * stage works on the page itself. Orders are plain data in both cases.
 */

export type ToStage =
  | { kind: "open"; canvas: OffscreenCanvas; measured: boolean }
  | { kind: "orders"; orders: Orders }
  | { kind: "began"; since: number; at: number }
  | { kind: "show"; visible: boolean }
  | { kind: "stats" };
export type FromStage = { kind: "ready" } | { kind: "failed"; reason: string } | { kind: "stats"; stats: Stats };

export type Link = {
  take: (orders: Orders) => void;
  /** What has been ordered since then has set off on the page at this moment, both on the clock that the page and its workers share. */
  began: (since: number, at: number) => void;
  show: (visible: boolean) => void;
  close: () => void;
  stats: () => Promise<Stats>;
};

/** Milliseconds for the worker to begin. After that nobody waits for it any more. */
const PATIENCE = 12_000;

/** How this browser can draw the stage best. Without a real graphics card every movement would keep all of the processor busy. */
export function bestWay(): Way {
  try {
    const gl = document.createElement("canvas").getContext("webgl2");
    if (!gl) return "plain";
    const names = gl.getExtension("WEBGL_debug_renderer_info");
    const card = String(gl.getParameter(names ? names.UNMASKED_RENDERER_WEBGL : gl.RENDERER));
    gl.getExtension("WEBGL_lose_context")?.loseContext();
    return NO_CARD.test(card) ? "plain" : "worker";
  } catch {
    return "plain";
  }
}

function toWorker(canvas: HTMLCanvasElement, events: Events, measured: boolean): Link | null {
  if (typeof Worker === "undefined" || typeof OffscreenCanvas === "undefined" || !canvas.transferControlToOffscreen) return null;
  let worker: Worker;
  try {
    worker = new StageWorker();
  } catch {
    return null;
  }
  const post = (message: ToStage, transfer: Transferable[] = []) => worker.postMessage(message, transfer);
  let answer: ((stats: Stats) => void) | null = null;
  const waits = window.setTimeout(() => events.failed("the worker does not answer"), PATIENCE);
  worker.onmessage = ({ data }: MessageEvent<FromStage>) => {
    window.clearTimeout(waits);
    if (data.kind === "ready") events.ready();
    else if (data.kind === "failed") events.failed(data.reason);
    else answer?.(data.stats);
  };
  worker.onerror = (event) => events.failed(event.message || "worker");
  const offscreen = canvas.transferControlToOffscreen();
  post({ kind: "open", canvas: offscreen, measured }, [offscreen]);
  // Nobody needs the numbers now, only a sign of life.
  post({ kind: "stats" });
  return {
    take: (orders) => post({ kind: "orders", orders }),
    began: (since, at) => post({ kind: "began", since, at }),
    show: (visible) => post({ kind: "show", visible }),
    close: () => { window.clearTimeout(waits); worker.terminate(); },
    stats: () => new Promise((resolve) => { answer = resolve; post({ kind: "stats" }); }),
  };
}

/** The stage on the page, with the card or without one; its code is only fetched where it is needed. */
function onPage(canvas: HTMLCanvasElement, events: Events, measured: boolean, plain: boolean): Link {
  let stage: Stage | null = null;
  let closed = false;
  let orders: Orders | null = null;
  let visible = true;
  void Promise.all([import("./stage"), plain ? import("./flat") : null]).then(([{ Stage: Own }, flat]) => {
    if (closed) return;
    stage = new Own(canvas, events, measured, flat && ((own) => new flat.Flat(own)));
    stage.show(visible);
    if (orders) stage.take(orders);
  }).catch((error) => { if (!closed) events.failed(String(error)); });
  return {
    take: (next) => { orders = next; stage?.take(next); },
    began: (since, at) => stage?.began(since, at),
    show: (next) => { visible = next; stage?.show(next); },
    close: () => { closed = true; stage?.close(); },
    stats: () => Promise.resolve(stage!.stats),
  };
}

export type Way = "worker" | "page" | "plain";
/** A canvas that has once been given to a worker cannot be used again: after a failure there has to be a new one. */
export function openStage(canvas: HTMLCanvasElement, events: Events, way: Way, measured: boolean): Link {
  return (way === "worker" ? toWorker(canvas, events, measured) : null) ?? onPage(canvas, events, measured, way === "plain");
}
