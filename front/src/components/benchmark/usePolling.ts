import { useEffect, useRef } from "react";

/** Reads now and then again and again, one read at a time, for as long as `active` and the page is looked at. */
export function usePolling(read: () => Promise<void>, ms: number, active: boolean) {
  const readRef = useRef(read);
  readRef.current = read;
  useEffect(() => {
    if (!active) return;
    let stopped = false;
    let reading = false;
    let timer = 0;
    const next = async () => {
      window.clearTimeout(timer);
      if (stopped || reading || document.visibilityState === "hidden") return;
      reading = true;
      await readRef.current();
      reading = false;
      if (!stopped) timer = window.setTimeout(next, ms);
    };
    void next();
    document.addEventListener("visibilitychange", next);
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", next);
    };
  }, [active, ms]);
}
