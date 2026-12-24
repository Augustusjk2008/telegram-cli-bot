import type { AgentProviderHealthState } from "../services/agentProviders";
import type { ChatTurnFailure } from "../services/types";

const WEEKDAYS = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];

function startOfDay(value: Date) {
  return new Date(value.getFullYear(), value.getMonth(), value.getDate()).getTime();
}

/** A moment ahead the way people say it: "18:00", "明天 09:00", "周四 09:00", "1月3日 09:00". */
export function formatMomentAhead(iso: string | undefined, now = new Date()): string {
  const at = new Date(iso || "");
  if (Number.isNaN(at.getTime())) return "";
  const time = `${String(at.getHours()).padStart(2, "0")}:${String(at.getMinutes()).padStart(2, "0")}`;
  const days = Math.round((startOfDay(at) - startOfDay(now)) / 86_400_000);
  if (days <= 0) return time;
  if (days === 1) return `明天 ${time}`;
  if (days < 7) return `${WEEKDAYS[at.getDay()]} ${time}`;
  return `${at.getMonth() + 1}月${at.getDate()}日 ${time}`;
}

type FailureKind = Exclude<AgentProviderHealthState, "ok"> | ChatTurnFailure["kind"];

/** Whether the limit that stopped a turn has been lifted since. */
export function hasRecovered({ kind, resetsAt }: { kind: FailureKind; resetsAt?: string }, now = new Date()): boolean {
  return kind === "usage_limit" && Boolean(resetsAt) && new Date(resetsAt || "").getTime() <= now.getTime();
}

/** Why a service or an account does not answer, in a few words. */
export function describeAgentFailure(
  kind: FailureKind,
  { official = false, resetsAt }: { official?: boolean; resetsAt?: string } = {},
  now = new Date(),
): string {
  switch (kind) {
    case "usage_limit": {
      if (hasRecovered({ kind, resetsAt }, now)) return "额度已恢复";
      const until = formatMomentAhead(resetsAt, now);
      return until ? `额度用尽 · ${until} 恢复` : "额度用尽";
    }
    case "balance":
      return "余额不足";
    case "auth":
      return official ? "登录已失效" : "Key 不可用";
    case "model":
      return "模型不可用";
    case "busy":
      return "服务繁忙";
    default:
      return "测试失败";
  }
}
