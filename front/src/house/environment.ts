import { useLayoutEffect, useState, useSyncExternalStore, type RefObject } from "react";
import { here } from "./time";

function subscribeResize(listener: () => void) {
  window.addEventListener("resize", listener);
  return () => window.removeEventListener("resize", listener);
}

/** Pixels of the screen to one of the page, which the zoom changes too; a picture never needs more than two. */
export function useDevicePixelRatio() {
  return useSyncExternalStore(subscribeResize, () => Math.min(2, window.devicePixelRatio || 1));
}

export type PageSize = { w: number; h: number };

/**
 * The window in pixels of the page, with the fractions that a zoom leaves: a picture that is a part of
 * a pixel too wide would be blurred everywhere.
 */
export function usePageSize(element: RefObject<HTMLElement | null>): PageSize {
  const [size, setSize] = useState<PageSize>({ w: 0, h: 0 });
  useLayoutEffect(() => {
    const own = element.current;
    if (!own) return;
    const measure = () => {
      const { width, height } = own.getBoundingClientRect();
      const [w, h] = [width || own.clientWidth, height || own.clientHeight];
      if (w > 0 && h > 0) setSize((last) => last.w === w && last.h === h ? last : { w, h });
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(own);
    return () => observer.disconnect();
  }, [element]);
  return size;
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

/** The stage above the conversation instead of beside it: phones, also those that lie on their side, and narrow windows. */
export function usePortrait() {
  return useMedia("(max-width: 860px), (max-width: 1000px) and (max-height: 480px)");
}

export function useReducedMotion() {
  return useMedia("(prefers-reduced-motion: reduce)");
}

const RELATIVE = new Intl.RelativeTimeFormat("zh-CN", { numeric: "auto" });

/** The newest date that is told without its year; after that the day no longer matters. */
const MONTHS = 335;

/** How long ago a moment of the host was: "3 分钟前", "昨天", "12月3日"; `brief` for a mark, where a year takes the place of the day. */
export function timeAgo(value: string, now = Date.now(), brief = false) {
  const time = here(value);
  if (!Number.isFinite(time)) return "";
  const minutes = Math.max(0, (now - time) / 60_000);
  if (minutes < 1) return "刚刚";
  if (minutes < 60) return RELATIVE.format(-Math.floor(minutes), "minute");
  if (minutes < 24 * 60) return RELATIVE.format(-Math.floor(minutes / 60), "hour");
  const days = Math.round((new Date(now).setHours(0, 0, 0, 0) - new Date(time).setHours(0, 0, 0, 0)) / 86_400_000);
  if (days < 30) return RELATIVE.format(-days, "day");
  const date = new Date(time);
  const [year, month, day] = [`${date.getFullYear()}年`, `${date.getMonth() + 1}月`, `${date.getDate()}日`];
  if (brief) return days < MONTHS ? month + day : year + month;
  return date.getFullYear() === new Date(now).getFullYear() ? month + day : year + month + day;
}
