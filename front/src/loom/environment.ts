import { createContext, useCallback, useState, useSyncExternalStore } from "react";
import { flushSync } from "react-dom";
import type { LoomScheme } from "./dyes";

function subscribeResize(listener: () => void) {
  window.addEventListener("resize", listener);
  return () => window.removeEventListener("resize", listener);
}

/** Browser zoom changes this too; the threads are always whole device pixels. */
export function useDevicePixelRatio() {
  return useSyncExternalStore(subscribeResize, () => Math.min(3, window.devicePixelRatio || 1));
}

function useMedia(query: string) {
  return useSyncExternalStore(
    (listener) => {
      const media = window.matchMedia(query);
      media.addEventListener("change", listener);
      return () => media.removeEventListener("change", listener);
    },
    () => window.matchMedia(query).matches,
  );
}

/** Cloth above the conversation instead of beside it: phones and narrow windows. */
export function usePortrait() {
  return useMedia("(max-width: 860px)");
}

export function prefersReducedMotion() {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

const SCHEME_STORAGE_KEY = "loom:scheme";

/** The light every cloth on the page hangs in. */
export const SchemeContext = createContext<LoomScheme>("day");

function readScheme(): LoomScheme | null {
  try {
    const value = localStorage.getItem(SCHEME_STORAGE_KEY);
    return value === "day" || value === "night" ? value : null;
  } catch {
    return null;
  }
}

/** Day or night; follows the system until it is switched by hand. */
export function useLoomScheme(): [LoomScheme, () => void] {
  const dark = useMedia("(prefers-color-scheme: dark)");
  const [chosen, setChosen] = useState(readScheme);
  const scheme = chosen ?? (dark ? "night" : "day");
  const toggle = useCallback(() => {
    const next = scheme === "day" ? "night" : "day";
    setChosen(next);
    try {
      localStorage.setItem(SCHEME_STORAGE_KEY, next);
    } catch {
      // The choice then lasts until the page is closed.
    }
  }, [scheme]);
  return [scheme, toggle];
}

/** Lets the cloth move from the wall into the room. `update` changes the address of the page. */
export function moveCloth(update: () => void) {
  if (!document.startViewTransition || prefersReducedMotion() || document.visibilityState === "hidden") {
    update();
    return;
  }
  document.startViewTransition(() => new Promise<void>((resolve) => {
    // React has rendered the new address once the event's other listeners are done.
    window.addEventListener("hashchange", () => window.setTimeout(resolve, 0), { once: true });
    window.setTimeout(resolve, 400);
    update();
  }));
}

/** The same movement for a change that only React knows about. */
export function reshapeCloth(update: () => void) {
  if (!document.startViewTransition || prefersReducedMotion()) update();
  else document.startViewTransition(() => flushSync(update));
}

const RELATIVE = new Intl.RelativeTimeFormat("zh-CN", { numeric: "auto" });

/** "3 分钟前", "昨天", "12月3日" */
export function timeAgo(value: string, now = Date.now()) {
  const time = Date.parse(value);
  if (!Number.isFinite(time)) return "";
  const minutes = Math.max(0, (now - time) / 60_000);
  if (minutes < 1) return "刚刚";
  if (minutes < 60) return RELATIVE.format(-Math.floor(minutes), "minute");
  if (minutes < 24 * 60) return RELATIVE.format(-Math.floor(minutes / 60), "hour");
  const days = Math.round((new Date(now).setHours(0, 0, 0, 0) - new Date(time).setHours(0, 0, 0, 0)) / 86_400_000);
  if (days < 30) return RELATIVE.format(-days, "day");
  const date = new Date(time);
  const day = `${date.getMonth() + 1}月${date.getDate()}日`;
  return date.getFullYear() === new Date(now).getFullYear() ? day : `${date.getFullYear()}年${day}`;
}

/** Sun-bleached cloth: 0 within a day, close to 1 after half a year. */
export function fadeFor(value: string, now = Date.now()) {
  const time = Date.parse(value);
  if (!Number.isFinite(time)) return 0.5;
  const days = Math.max(0, (now - time) / 86_400_000);
  return days <= 1 ? 0 : Math.min(0.86, Math.log2(days) / 8.2);
}
