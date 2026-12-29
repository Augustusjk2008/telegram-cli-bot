import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";

/** The size of an element, followed while it changes. */
export function useSize(element: RefObject<HTMLElement | null>) {
  const [size, setSize] = useState({ width: 0, height: 0 });
  useLayoutEffect(() => {
    const item = element.current;
    if (!item) return;
    const read = () => setSize((known) => {
      const [width, height] = [item.clientWidth, item.clientHeight];
      return known.width === width && known.height === height ? known : { width, height };
    });
    read();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(read);
    observer.observe(item);
    return () => observer.disconnect();
  }, [element]);
  return size;
}

/** Whether an element is in sight or almost. */
function useNear(element: RefObject<HTMLElement | null>) {
  const [near, setNear] = useState(typeof IntersectionObserver === "undefined");
  useEffect(() => {
    if (!element.current || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver((entries) => setNear(entries.at(-1)!.isIntersecting), { rootMargin: "240px" });
    observer.observe(element.current);
    return () => observer.disconnect();
  }, [element]);
  return near;
}

export type Screen = { width: number; height: number };
/** What the questions promise. */
export const DESKTOP: Screen = { width: 1440, height: 900 };
export const PHONE: Screen = { width: 390, height: 844 };

/** The page of a model on a screen of its own, drawn smaller or larger. It has no way out of its frame. */
export function WorkFrame({ src, title, screen, scale, live }: {
  src: string;
  title: string;
  screen: Screen;
  scale: number;
  /** It can be used, and not only looked at. */
  live?: boolean;
}) {
  // Whole pixels, or the white of the frame shines through at its edges.
  return (
    <div className="bench-frame" style={{ width: Math.floor(screen.width * scale), height: Math.floor(screen.height * scale) }}>
      <iframe src={src} title={title} sandbox="allow-scripts" referrerPolicy="no-referrer" tabIndex={live ? undefined : -1}
        style={{ width: screen.width, height: screen.height, transform: `scale(${scale})` }} />
    </div>
  );
}

/** A picture of the page, a little larger than its place, which cuts off the soft edges. Pages out of sight do not run. */
export function WorkPicture({ src, title, paused }: { src: string; title: string; paused?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  const { width } = useSize(ref);
  const near = useNear(ref);
  return (
    <div ref={ref} className="bench-picture">
      {near && !paused ? <WorkFrame src={src} title={title} screen={DESKTOP} scale={(width + 4) / DESKTOP.width} /> : null}
    </div>
  );
}
