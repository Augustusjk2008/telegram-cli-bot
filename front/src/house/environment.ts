import { useCallback, useState, useSyncExternalStore } from "react";
import { flushSync } from "react-dom";
import type { HouseScheme } from "./art/schemes";

function subscribeResize(listener: () => void) {
  window.addEventListener("resize", listener);
  return () => window.removeEventListener("resize", listener);
}

/** Browser zoom changes this too; pictures are always made for the pixels of the screen. */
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

/** The room above the conversation instead of beside it: phones and narrow windows. */
export function usePortrait() {
  return useMedia("(max-width: 860px)");
}

export function useReducedMotion() {
  return useMedia("(prefers-reduced-motion: reduce)");
}

function prefersReducedMotion() {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

const SCHEME_STORAGE_KEY = "house:scheme";

function readScheme(): HouseScheme | null {
  try {
    const value = localStorage.getItem(SCHEME_STORAGE_KEY);
    return value === "day" || value === "night" ? value : null;
  } catch {
    return null;
  }
}

/** Night or day; night is when a shadow play is best seen, so it is the first choice. */
export function useHouseScheme(): [HouseScheme, () => void] {
  const [scheme, setScheme] = useState<HouseScheme>(() => readScheme() ?? "night");
  const toggle = useCallback(() => {
    const next = scheme === "day" ? "night" : "day";
    setScheme(next);
    try {
      localStorage.setItem(SCHEME_STORAGE_KEY, next);
    } catch {
      // The choice then lasts until the page is closed.
    }
  }, [scheme]);
  return [scheme, toggle];
}

/**
 * Walks into a room, or out of the house again: the picture of the room grows into its place while the
 * house around it comes nearer. `update` changes the address of the page, `room` is what is entered.
 */
export function changeRooms(update: () => void, room?: Element | null) {
  if (!document.startViewTransition || prefersReducedMotion() || document.visibilityState === "hidden") {
    update();
    return;
  }
  const box = room?.getBoundingClientRect();
  const root = document.documentElement;
  if (box) {
    root.style.setProperty("--house-from-x", `${Math.round(box.left + box.width / 2)}px`);
    root.style.setProperty("--house-from-y", `${Math.round(box.top + box.height / 2)}px`);
  }
  root.dataset.houseMove = box ? "in" : "out";
  const transition = document.startViewTransition(() => new Promise<void>((resolve) => {
    // React has rendered the new address once the event's other listeners are done.
    window.addEventListener("hashchange", () => window.setTimeout(resolve, 0), { once: true });
    window.setTimeout(resolve, 400);
    update();
  }));
  void transition.finished.finally(() => { delete root.dataset.houseMove; });
}

/** The same movement for a change that only React knows about. */
export function reshape(update: () => void) {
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
