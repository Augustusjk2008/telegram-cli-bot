import { useEffect, useState } from "react";
import { formatDuration } from "./format";

/** The time since `from`, running on until there is an end. */
export function Elapsed({ from, to }: { from: number; to: number | null }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (to) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [to]);
  const seconds = Math.max(0, Math.floor(((to ?? now) - from) / 1000));
  return <span>{seconds < 10 ? `${seconds} 秒` : formatDuration(seconds * 1000)}</span>;
}
