import type { BenchmarkTarget } from "../../services/benchmarks";
import { cliName } from "./bank";

export function formatDuration(ms: number | null) {
  if (ms === null) return "—";
  const seconds = ms / 1000;
  if (seconds < 60) return `${seconds < 10 ? seconds.toFixed(1) : Math.round(seconds)} 秒`;
  const whole = Math.round(seconds);
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  return hours ? `${hours} 小时 ${minutes} 分` : `${minutes} 分 ${whole % 60} 秒`;
}

export function formatTokens(value: number | null) {
  if (value === null) return "—";
  return value < 10_000 ? value.toLocaleString("en-US") : `${(value / 1000).toFixed(value < 100_000 ? 1 : 0)}k`;
}

export const formatPoints = (points: number) => Math.round(points).toLocaleString("en-US");

const twoDigits = (value: number) => String(value).padStart(2, "0");

export function formatMoment(ms: number, now = new Date()) {
  const date = new Date(ms);
  const day = `${twoDigits(date.getMonth() + 1)}-${twoDigits(date.getDate())}`;
  const year = date.getFullYear() === now.getFullYear() ? "" : `${date.getFullYear()}-`;
  return `${year}${day} ${twoDigits(date.getHours())}:${twoDigits(date.getMinutes())}`;
}

/** For the name of a file. */
export function fileStamp(date: Date) {
  return `${date.getFullYear()}${twoDigits(date.getMonth() + 1)}${twoDigits(date.getDate())}-${twoDigits(date.getHours())}${twoDigits(date.getMinutes())}`;
}

/** The vendor's own service goes without saying. */
export function targetDetails(target: Pick<BenchmarkTarget, "provider" | "effort">) {
  return [target.provider !== "official" && target.provider !== "default" ? target.provider : "", target.effort || ""]
    .filter(Boolean).join(" · ");
}

export function targetName(target: BenchmarkTarget) {
  return [cliName(target.cliType), target.model || "默认模型", targetDetails(target)].filter(Boolean).join(" · ");
}
