import type { ClusterAgentTask, ClusterModelTier, ClusterSlotStatus, ClusterTeam } from "../services/types";

/** What a team member is doing now, or how its latest task ended. */
export type ClusterMemberState = "idle" | "queued" | "running" | "completed" | "failed" | "cancelled";

export type ClusterMember = {
  agentId: string;
  assignmentRevision: number;
  name: string;
  state: ClusterMemberState;
  completedCount: number;
  /** The tier of its latest task, and that tier's name. Empty while no task is known. */
  modelTier: string;
  tierLabel: string;
  /** Empty until a task has reported the CLI it runs on. */
  cliLabel: string;
  /** The task its state comes from. */
  task?: { id: string; startedAt: string; completedAt: string };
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

export const CLUSTER_TIER_LABELS: Record<ClusterModelTier, string> = {
  low: "低档",
  medium: "中档",
  high: "高档",
  professional: "专业档",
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

/** The task that tells what a member is doing: a running one before one that waits, or else the latest. */
function currentTask(tasks: ClusterAgentTask[]) {
  return tasks.find((task) => task.status === "running") || tasks.find((task) => task.status === "queued") || tasks.at(-1);
}

function stateOf(task: ClusterAgentTask | undefined): ClusterMemberState {
  const status = task?.status || "idle";
  return status in CLUSTER_MEMBER_STATE_LABELS ? status as ClusterMemberState : "idle";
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
    const current = currentTask(own);
    const slotStatus = slots.find((slot) => slot.agentId === assignment.agentId)?.status;
    // The host forgets tasks when it restarts, but not what the latest one ran on.
    const modelTier = newestFirst.find((task) => task.modelTier)?.modelTier || assignment.lastModelTier || "";
    const cliType = newestFirst.find((task) => task.cliType)?.cliType || assignment.lastCliType || "";
    return {
      agentId: assignment.agentId,
      assignmentRevision: assignment.assignmentRevision,
      name: assignment.name || assignment.agentId,
      state: tasks !== undefined
        ? stateOf(current)
        : slotStatus === "queued" || slotStatus === "running" ? slotStatus : "idle",
      completedCount: own.filter((task) => task.status === "completed").length,
      modelTier,
      tierLabel: CLUSTER_TIER_LABELS[modelTier as ClusterModelTier] || modelTier,
      cliLabel: CLI_LABELS[cliType] || cliType,
      ...(current ? { task: { id: current.taskId, startedAt: current.startedAt, completedAt: current.completedAt } } : {}),
    };
  });
}

export function clusterCompletedText(count: number) {
  return count === 1 ? "已完成" : `已完成x${count}`;
}

/** What the list shows about a member besides its name and tier, in one line. */
export function describeClusterMember(member: ClusterMember) {
  return [
    member.state === "completed" ? "" : CLUSTER_MEMBER_STATE_LABELS[member.state],
    member.completedCount > 0 ? clusterCompletedText(member.completedCount) : "",
    member.cliLabel,
  ].filter(Boolean).join(" · ");
}
