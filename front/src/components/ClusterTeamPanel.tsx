import { useId, useState } from "react";
import { List, Orbit } from "lucide-react";
import type { ClusterAgentTask, ClusterSlotStatus, ClusterTeam } from "../services/types";
import {
  CLUSTER_MEMBER_STATE_LABELS,
  clusterCompletedText,
  isClusterMemberBusy,
  resolveClusterMembers,
} from "../utils/clusterTeam";
import type { ActivitySource } from "../utils/pollActivity";
import { ClusterOrbitView } from "./cluster-orbit/ClusterOrbitView";
import { toolbarButtonClass } from "./ToolbarButton";

type Props = {
  client?: ActivitySource;
  team?: ClusterTeam | null;
  capacity: number;
  tasks?: ClusterAgentTask[];
  slots?: ClusterSlotStatus[];
  activeAgentId: string;
  mainWorking?: boolean;
  navigationDisabled?: boolean;
  visible?: boolean;
  onSelectAgent: (agentId: string) => void;
  mobileLayout?: boolean;
};

type TeamView = "orbit" | "list";

const TEAM_VIEW_STORAGE_KEY = "web-cluster-team-view";

function readTeamView(): TeamView {
  try {
    return window.localStorage.getItem(TEAM_VIEW_STORAGE_KEY) === "list" ? "list" : "orbit";
  } catch {
    return "orbit";
  }
}

export function ClusterTeamPanel({
  client,
  team,
  capacity,
  tasks,
  slots = [],
  activeAgentId,
  mainWorking = false,
  navigationDisabled = false,
  visible = true,
  onSelectAgent,
  mobileLayout = false,
}: Props) {
  const [expanded, setExpanded] = useState(false);
  const [view, setView] = useState<TeamView>(readTeamView);
  const assignmentsId = useId();
  const members = resolveClusterMembers(team, tasks, slots);
  if (members.length === 0) {
    return null;
  }

  const viewingChild = activeAgentId !== "main";
  const listedMembers = viewingChild
    ? members.filter((member) => member.agentId === activeAgentId)
    : members;
  const safeCapacity = Math.max(capacity, members.length);
  const runningCount = members.filter(isClusterMemberBusy).length;
  const activeAgentName = viewingChild
    ? members.find((member) => member.agentId === activeAgentId)?.name || activeAgentId
    : "主 Agent";
  const nextView: TeamView = view === "orbit" ? "list" : "orbit";
  const nextViewLabel = nextView === "list" ? "切换为列表" : "切换为轨道视图";

  const switchView = () => {
    setView(nextView);
    try {
      window.localStorage.setItem(TEAM_VIEW_STORAGE_KEY, nextView);
    } catch {
      // The choice then lasts until the page is reloaded.
    }
  };

  return (
    <section
      data-testid="cluster-team-panel"
      className={`bg-[var(--workbench-panel-elevated-bg)] text-sm text-[var(--text)] ${mobileLayout ? "px-2 py-1" : "px-3 py-2"}`}
    >
      <div className={mobileLayout ? "flex min-h-7 min-w-0 items-center justify-between gap-1" : "flex flex-wrap items-center justify-between gap-2"}>
        <span className={mobileLayout ? "min-w-0 truncate text-xs font-medium" : "font-medium"}>
          {mobileLayout ? `集群 ${members.length}/${safeCapacity} · ${runningCount ? `${runningCount} 个运行中` : "待命"} · ${activeAgentName}` : "集群编组"}
        </span>
        <div className="flex shrink-0 items-center gap-1">
          {viewingChild ? (
            <button
              type="button"
              aria-label="返回主 Agent"
              disabled={navigationDisabled}
              onClick={() => onSelectAgent("main")}
              className={toolbarButtonClass("ghost", "sm", "h-7 rounded-md px-2")}
            >
              {mobileLayout ? "主 Agent" : "返回主 Agent"}
            </button>
          ) : !mobileLayout ? (
            <span className="text-xs text-[var(--muted)]">已分配 {members.length} / 集群规模 {safeCapacity}</span>
          ) : null}
          {expanded ? (
            <button
              type="button"
              aria-label={nextViewLabel}
              title={nextViewLabel}
              onClick={switchView}
              className={toolbarButtonClass("ghost", "icon", "h-7 w-7 rounded-md")}
            >
              {nextView === "list"
                ? <List className="h-4 w-4" aria-hidden="true" />
                : <Orbit className="h-4 w-4" aria-hidden="true" />}
            </button>
          ) : null}
          <button
            type="button"
            aria-label={expanded ? "收起集群编组" : "展开集群编组"}
            aria-controls={assignmentsId}
            aria-expanded={expanded}
            onClick={() => setExpanded((current) => !current)}
            className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded text-xs text-[var(--muted)] transition-colors hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--workbench-focus-ring)]"
          >
            <span aria-hidden="true">{expanded ? "▼" : "▲"}</span>
          </button>
        </div>
      </div>
      {expanded && view === "orbit" ? (
        <div id={assignmentsId}>
          <ClusterOrbitView
            client={client}
            members={members}
            tasks={tasks}
            activeAgentId={activeAgentId}
            mainWorking={mainWorking}
            navigationDisabled={navigationDisabled}
            visible={visible}
            compact={mobileLayout}
            onSelectAgent={onSelectAgent}
          />
        </div>
      ) : null}
      {expanded && view === "list" ? <div id={assignmentsId} className={`mt-1 ${mobileLayout ? "max-h-40 overflow-y-auto" : ""}`}>
        {listedMembers.map((member) => (
          <div
            key={`${member.agentId}:${member.assignmentRevision}`}
            data-testid="cluster-team-assignment"
            className={`flex items-start gap-3 border-t border-[var(--workbench-hairline)] ${mobileLayout ? "py-1" : "py-2"}`}
          >
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <span className="font-medium">{member.name}</span>
                {member.completedCount > 0 ? (
                  <span className="text-xs text-[var(--muted)]">{clusterCompletedText(member.completedCount)}</span>
                ) : null}
                <span className={isClusterMemberBusy(member) ? "text-xs font-medium text-[var(--accent)]" : "text-xs text-[var(--muted)]"}>
                  {CLUSTER_MEMBER_STATE_LABELS[member.state === "completed" ? "idle" : member.state]}
                </span>
                {member.tierLabel ? <span className="text-xs text-[var(--muted)]">模型档位：{member.tierLabel}</span> : null}
                {member.cliLabel ? <span className="text-xs text-[var(--muted)]">执行 CLI：{member.cliLabel}</span> : null}
              </div>
            </div>
            {!viewingChild ? (
              <button
                type="button"
                aria-label={`查看${member.name}对话`}
                disabled={navigationDisabled}
                onClick={() => onSelectAgent(member.agentId)}
                className="inline-flex h-4 shrink-0 items-center justify-center rounded px-1.5 text-xs font-medium leading-4 text-[var(--muted)] transition-colors hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--workbench-focus-ring)] disabled:pointer-events-none disabled:opacity-55"
              >
                查看
              </button>
            ) : null}
          </div>
        ))}
      </div> : null}
    </section>
  );
}
