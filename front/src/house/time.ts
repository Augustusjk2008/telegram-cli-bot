import { useSyncExternalStore } from "react";
import { clock, two } from "./clock";

/*
 * The clocks of the page. Everything that counts seconds is written again in the same moment, and so is
 * everything that counts minutes. They stand still while nobody looks at them, and those of the work
 * also while the host is silent.
 */

class Beat {
  private readonly listeners = new Set<() => void>();
  private timer = 0;
  private at = 0;

  constructor(private readonly every: number) {}

  /** The moment of the last beat. */
  readonly read = () => {
    // As long as nobody listens nothing beats.
    if (!this.listeners.size && Math.abs(Date.now() - this.at) >= this.every) this.at = Date.now();
    return this.at;
  };

  readonly subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    if (this.listeners.size === 1) {
      document.addEventListener("visibilitychange", this.beat);
      this.wait();
    }
    return () => {
      this.listeners.delete(listener);
      if (this.listeners.size) return;
      document.removeEventListener("visibilitychange", this.beat);
      window.clearTimeout(this.timer);
    };
  };

  private readonly beat = () => {
    window.clearTimeout(this.timer);
    if (document.visibilityState === "hidden") return;
    this.at = Date.now();
    for (const tell of this.listeners) tell();
    this.wait();
  };
  /** Before its time, because what is told by it has changed. */
  strike() { if (this.listeners.size) this.beat(); }
  /** Until the next full second, or the next full minute. */
  private wait() {
    this.timer = window.setTimeout(this.beat, this.every - Date.now() % this.every);
  }
}

const seconds = new Beat(1_000);
const minutes = new Beat(60_000);

/** Now, once a minute: for everything that says how long ago something was. */
export const useMinute = () => useSyncExternalStore(minutes.subscribe, minutes.read);

// ------------------------------------------------------------------ the host

/** From the clock of the host to the one of this computer, in milliseconds, as its last report has shown it. */
let offset = 0;
/** The last word before the host fell silent, or before it no longer let this session in; 0 while there is news. */
let silent = 0;
/** It still answers, but only that somebody has to sign in. */
let expired = false;
/** When the page has found that out, a while later: there its clocks stand still, because none runs backwards. */
let stopped = 0;
const watchers = new Set<() => void>();
const watch = (listener: () => void) => {
  watchers.add(listener);
  return () => { watchers.delete(listener); };
};

export function setHostClock(value: number) {
  const moved = Math.abs(value - offset) >= 1_000;
  offset = value;
  // Whatever says how long ago something was is written again.
  if (moved) minutes.strike();
}
export function setSilence(since: number, refused = false) {
  if (silent === since && expired === refused) return;
  if (!silent || !since) stopped = since && Date.now();
  silent = since;
  expired = refused;
  for (const tell of watchers) tell();
}
/** Since when there has been no news of the host, although it is asked; 0 while there is. */
export const useSilence = () => useSyncExternalStore(watch, () => silent);
/** Whether that is because the session has run out. */
export const useExpired = () => useSyncExternalStore(watch, () => expired);
/** The moment at which the clocks of the work stand still meanwhile; 0 while they run. */
export const useStop = () => useSyncExternalStore(watch, () => stopped);

/** A moment of the host, on the clock of this computer. */
export const fromHost = (moment: number) => moment + offset;
/** The same for a time in words; NaN if there is none. */
export const here = (time: string) => fromHost(Date.parse(time));

// ------------------------------------------------------------------ work

/** Writes a component again every second, and says up to which moment its work is told: a full second, as in the windows of the stage, or two clocks beside each other would differ. */
export function useSecond(running: boolean) {
  useSyncExternalStore(seconds.subscribe, () => running ? seconds.read() : 0);
  const now = useStop() || Date.now();
  return now - now % 1_000;
}
/** The same moment for times that stay those of the host. */
export const onHost = (moment: number) => moment - offset;

/** "1:35" since a moment on the clock of this browser; empty if nobody knows it. */
export function useElapsed(since: number) {
  const now = useSecond(since > 0);
  return since > 0 ? clock((now - since) / 1000) : "";
}

export function Elapsed({ since }: { since: number }) { return useElapsed(since); }

// ------------------------------------------------------------------ clock times

/** "14:05:09", by the clock of this computer. */
export function clockTime(moment: number) {
  const time = new Date(moment);
  return `${two(time.getHours())}:${two(time.getMinutes())}:${two(time.getSeconds())}`;
}
