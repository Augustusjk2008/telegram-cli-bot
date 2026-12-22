import type { ClusterAgentTask, ClusterSlotStatus, ClusterTeam } from "../services/types";

/** What a team member is doing now, or how its latest task ended. */
export type ClusterMemberState = "idle" | "queued" | "running" | "completed" | "failed" | "cancelled";

export type ClusterMember = {
  agentId: string;
  assignmentRevision: number;
  name: string;
  state: ClusterMemberState;
  completedCount: number;
  modelTier: string;
  /** Empty until a task has reported the CLI it runs on. */
  cliLabel: string;
};

/** Labels in the order a summary lists them. */
export const CLUSTER_MEMBER_STATE_LABELS: Record<ClusterMemberState, string> = {
  running: "处理中",
  queued: "排队中",
  failed: "失败",
  cancelled: "已取消",
  completed: "已完成",
  idle: "待命",
};

const CLI_LABELS: Record<string, string> = {
  codex: "Codex",
  codex_server: "Codex Server",
  claude: "Claude",
  antigravity: "Antigravity",
  deepseek: "DeepSeek",
  opencode: "OpenCode",
};

export function isClusterMemberBusy(member: ClusterMember) {
  return member.state === "queued" || member.state === "running";
}

function stateFromTasks(tasks: ClusterAgentTask[]): ClusterMemberState {
  if (tasks.some((task) => task.status === "running")) return "running";
  if (tasks.some((task) => task.status === "queued")) return "queued";
  const latest = tasks.at(-1)?.status;
  return latest === "completed" || latest === "failed" || latest === "cancelled" ? latest : "idle";
}

/** Combines a team with its tasks (or, on a host that reports none, with its slot states). */
export function resolveClusterMembers(
  team: ClusterTeam | null | undefined,
  tasks: ClusterAgentTask[] | undefined,
  slots: ClusterSlotStatus[] = [],
): ClusterMember[] {
  return (team?.assignments || []).map((assignment) => {
    const own = (tasks || []).filter((task) => (
      task.agentId === assignment.agentId
      && (typeof task.assignmentRevision !== "number" || task.assignmentRevision === assignment.assignmentRevision)
    ));
    const newestFirst = [...own].reverse();
    const slotStatus = slots.find((slot) => slot.agentId === assignment.agentId)?.status;
    const cliType = String(newestFirst.find((task) => String(task.cliType || "").trim())?.cliType || "");
    return {
      agentId: assignment.agentId,
      assignmentRevision: assignment.assignmentRevision,
      name: assignment.name || assignment.agentId,
      state: tasks !== undefined
        ? stateFromTasks(own)
        : slotStatus === "queued" || slotStatus === "running" ? slotStatus : "idle",
      completedCount: own.filter((task) => task.status === "completed").length,
      modelTier: String(newestFirst.find((task) => String(task.modelTier || "").trim())?.modelTier || "medium"),
      cliLabel: CLI_LABELS[cliType] || cliType,
    };
  });
}

export function clusterCompletedText(count: number) {
  return count === 1 ? "已完成" : `已完成x${count}`;
}

/** One line with everything the list shows about a member, except its name. */
export function describeClusterMember(member: ClusterMember) {
  return [
    member.state === "completed" ? "" : CLUSTER_MEMBER_STATE_LABELS[member.state],
    member.completedCount > 0 ? clusterCompletedText(member.completedCount) : "",
    `模型档位：${member.modelTier}`,
    member.cliLabel ? `执行 CLI：${member.cliLabel}` : "",
  ].filter(Boolean).join(" · ");
}
