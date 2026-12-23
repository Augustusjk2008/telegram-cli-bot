import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { ClusterTeamPanel } from "../components/ClusterTeamPanel";
import type { ClusterAgentTask } from "../services/types";

function task(
  taskId: string,
  agentId: string,
  status: ClusterAgentTask["status"],
  assignmentRevision: number,
  modelTier: ClusterAgentTask["modelTier"] = "medium",
): ClusterAgentTask {
  return {
    taskId,
    agentId,
    assignmentRevision,
    status,
    modelTier,
    allowWrite: false,
    createdAt: "2026-08-12T00:00:00Z",
    startedAt: "2026-08-12T00:00:01Z",
    completedAt: status === "completed" ? "2026-08-12T00:00:02Z" : "",
    error: "",
  };
}

const team = {
  version: 1 as const,
  assignments: [
    {
      agentId: "cluster-slot-1",
      name: "前端审查",
      responsibility: "检查界面状态与回归测试",
      assignmentRevision: 2,
    },
    {
      agentId: "cluster-slot-2",
      name: "后端验证",
      responsibility: "验证接口与任务状态",
      assignmentRevision: 1,
    },
  ],
};

beforeEach(() => window.localStorage.clear());

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

test("hides an empty team", () => {
  render(
    <ClusterTeamPanel
      team={{ version: 1, assignments: [] }}
      capacity={3}
      activeAgentId="main"
      onSelectAgent={() => undefined}
    />,
  );

  expect(screen.queryByTestId("cluster-team-panel")).not.toBeInTheDocument();
});

test("keeps assignments collapsed until the cluster toggle is opened", async () => {
  const user = userEvent.setup();
  const onSelectAgent = vi.fn();
  render(
    <ClusterTeamPanel
      capacity={4}
      team={team}
      activeAgentId="main"
      onSelectAgent={onSelectAgent}
      slots={[
        {
          agentId: "cluster-slot-1",
          assigned: true,
          roleName: "旧静态名称",
          responsibility: "旧职责",
          assignmentRevision: 2,
          status: "idle",
        },
      ]}
      tasks={[
        task("task-1", "cluster-slot-1", "completed", 2),
        task("task-2", "cluster-slot-1", "completed", 2),
        task("task-3", "cluster-slot-1", "completed", 2),
        task("task-running", "cluster-slot-1", "running", 2, "high"),
        task("task-old-revision", "cluster-slot-1", "completed", 1),
        task("task-backend", "cluster-slot-2", "completed", 1),
      ]}
    />,
  );

  const panel = screen.getByTestId("cluster-team-panel");
  const toggle = within(panel).getByRole("button", { name: "展开集群编组" });
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryAllByTestId("cluster-team-assignment")).toHaveLength(0);

  await user.click(toggle);

  const collapseToggle = within(panel).getByRole("button", { name: "收起集群编组" });
  expect(collapseToggle).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByTestId("cluster-orbit")).toBeInTheDocument();
  await user.click(within(panel).getByRole("button", { name: "切换为列表" }));
  expect(screen.queryByTestId("cluster-orbit")).not.toBeInTheDocument();
  const rows = screen.getAllByTestId("cluster-team-assignment");
  expect(rows).toHaveLength(2);
  expect(within(rows[0]).getByText("前端审查")).toBeInTheDocument();
  expect(within(rows[0]).getByText("模型档位：高档")).toBeInTheDocument();
  expect(within(rows[0]).getByText("已完成x3")).toBeInTheDocument();
  expect(within(rows[0]).getByText("处理中")).toBeInTheDocument();
  expect(within(rows[1]).getByText("已完成")).toBeInTheDocument();
  expect(within(rows[1]).getByText("待命")).toBeInTheDocument();
  expect(screen.queryByText("检查界面状态与回归测试")).not.toBeInTheDocument();
  expect(screen.queryByText("旧静态名称")).not.toBeInTheDocument();

  const viewButton = within(rows[0]).getByRole("button", { name: "查看前端审查对话" });
  await user.click(viewButton);
  expect(onSelectAgent).toHaveBeenCalledWith("cluster-slot-1");

  await user.click(within(panel).getByRole("button", { name: "收起集群编组" }));
  expect(screen.queryAllByTestId("cluster-team-assignment")).toHaveLength(0);
});

test("lists only the current child Agent and offers a return to main", async () => {
  // Chosen on an earlier visit.
  window.localStorage.setItem("web-cluster-team-view", "list");
  const user = userEvent.setup();
  const onSelectAgent = vi.fn();
  render(
    <ClusterTeamPanel
      capacity={4}
      team={team}
      activeAgentId="cluster-slot-2"
      onSelectAgent={onSelectAgent}
      tasks={[task("task-backend", "cluster-slot-2", "completed", 1)]}
    />,
  );

  const panel = screen.getByTestId("cluster-team-panel");
  expect(screen.queryByText("后端验证")).not.toBeInTheDocument();
  await user.click(within(panel).getByRole("button", { name: "展开集群编组" }));
  expect(screen.getByText("后端验证")).toBeInTheDocument();
  expect(screen.getByText("模型档位：中档")).toBeInTheDocument();
  expect(screen.queryByText("前端审查")).not.toBeInTheDocument();
  expect(screen.queryByText("验证接口与任务状态")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /查看.*对话/ })).not.toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "返回主 Agent" }));
  expect(onSelectAgent).toHaveBeenCalledWith("main");
});

test("orbit shows what every agent is doing and opens the clicked one", async () => {
  const user = userEvent.setup();
  const onSelectAgent = vi.fn();
  const names = ["实现", "测试", "审查", "构建", "调研", "文档"];
  render(
    <ClusterTeamPanel
      capacity={6}
      team={{
        version: 1,
        assignments: names.map((name, index) => ({
          agentId: `cluster-slot-${index + 1}`, name, responsibility: "", assignmentRevision: 1,
        })),
      }}
      activeAgentId="main"
      onSelectAgent={onSelectAgent}
      tasks={[
        task("task-1", "cluster-slot-1", "running", 1, "high"),
        task("task-2", "cluster-slot-1", "completed", 1, "high"),
        task("task-3", "cluster-slot-2", "completed", 1),
        task("task-4", "cluster-slot-2", "queued", 1),
        task("task-5", "cluster-slot-3", "failed", 1),
        task("task-6", "cluster-slot-3", "completed", 1),
        task("task-7", "cluster-slot-4", "failed", 1),
        task("task-8", "cluster-slot-5", "cancelled", 1),
        task("task-9", "cluster-slot-6", "failed", 0),
      ]}
    />,
  );
  await user.click(screen.getByRole("button", { name: "展开集群编组" }));

  expect(screen.getAllByTestId("cluster-orbit-agent").map((agent) => agent.dataset.state))
    .toEqual(["running", "queued", "completed", "failed", "cancelled", "idle"]);
  const running = screen.getByRole("button", { name: "查看实现对话" });
  expect(running).toHaveAccessibleDescription("高档 处理中 · 已完成");
  expect(screen.getByRole("img", { name: "主 Agent" })).toBeInTheDocument();

  await user.click(running);
  expect(onSelectAgent).toHaveBeenCalledExactlyOnceWith("cluster-slot-1");
});

test("orbit keeps the team and the main agent one click away in a child conversation", async () => {
  const user = userEvent.setup();
  const onSelectAgent = vi.fn();
  render(<ClusterTeamPanel capacity={4} team={team} activeAgentId="cluster-slot-2" onSelectAgent={onSelectAgent} />);
  await user.click(screen.getByRole("button", { name: "展开集群编组" }));

  const current = screen.getByRole("button", { name: "查看后端验证对话" });
  expect(current).toHaveAttribute("aria-current", "true");
  await user.click(current);
  expect(onSelectAgent).not.toHaveBeenCalled();

  await user.click(screen.getByRole("button", { name: "查看前端审查对话" }));
  await user.click(screen.getByRole("button", { name: "查看主 Agent 对话" }));
  expect(onSelectAgent.mock.calls).toEqual([["cluster-slot-1"], ["main"]]);
});

test("a role shows the tier of its latest task, and none before the host knows one", async () => {
  const user = userEvent.setup();
  const [first, second] = team.assignments;
  const panel = (tasks?: ClusterAgentTask[]) => (
    <ClusterTeamPanel
      capacity={2}
      // Stored by the host, which has lost the tasks themselves since it was restarted.
      team={{ version: 1, assignments: [{ ...first, lastModelTier: "high", lastCliType: "claude" }, second] }}
      activeAgentId="main"
      onSelectAgent={() => undefined}
      tasks={tasks}
    />
  );
  const { rerender } = render(panel([]));
  await user.click(screen.getByRole("button", { name: "展开集群编组" }));
  const [used, unused] = screen.getAllByTestId("cluster-orbit-agent");
  expect(within(used).getByText("高档")).toBeVisible();
  expect(used).toHaveAccessibleDescription("高档 待命 · Claude");
  expect(unused).toHaveAccessibleDescription("待命");

  rerender(panel([task("task-1", first.agentId, "running", first.assignmentRevision, "professional")]));
  expect(within(used).getByText("专业档")).toBeVisible();

  await user.click(screen.getByRole("button", { name: "切换为列表" }));
  expect(screen.getAllByText(/^模型档位/).map((tier) => tier.textContent)).toEqual(["模型档位：专业档"]);
});

test("orbit draws frames only while an agent is under way in sight", () => {
  vi.useFakeTimers();
  vi.spyOn(Element.prototype, "clientWidth", "get").mockReturnValue(360);
  const requestFrame = vi.spyOn(window, "requestAnimationFrame");
  const panel = (status?: ClusterAgentTask["status"], visible = true) => (
    <ClusterTeamPanel
      capacity={4}
      team={team}
      activeAgentId="main"
      visible={visible}
      onSelectAgent={() => undefined}
      tasks={status ? [task("task-1", "cluster-slot-1", status, 2)] : []}
    />
  );
  const framesAndMovement = () => {
    // Long enough for every change of place to finish.
    act(() => { vi.advanceTimersByTime(5000); });
    requestFrame.mockClear();
    const agent = screen.getByRole("button", { name: "查看前端审查对话" });
    const position = () => agent.querySelector<HTMLElement>(".cluster-orbit-runner")?.style.transform;
    const before = position();
    act(() => { vi.advanceTimersByTime(1000); });
    return { drawing: requestFrame.mock.calls.length > 0, moved: position() !== before };
  };
  const { rerender } = render(panel());
  fireEvent.click(screen.getByRole("button", { name: "展开集群编组" }));
  expect(framesAndMovement()).toEqual({ drawing: false, moved: false });

  rerender(panel("running"));
  expect(framesAndMovement()).toEqual({ drawing: true, moved: true });
  rerender(panel("running", false));
  expect(framesAndMovement()).toEqual({ drawing: false, moved: false });
  rerender(panel("running"));
  expect(framesAndMovement()).toEqual({ drawing: true, moved: true });

  rerender(panel("completed"));
  expect(framesAndMovement()).toEqual({ drawing: false, moved: false });

  rerender(panel("running"));
  expect(framesAndMovement()).toEqual({ drawing: true, moved: true });
  rerender(
    <ClusterTeamPanel
      capacity={4}
      team={{ version: 1, assignments: team.assignments.slice(1) }}
      activeAgentId="main"
      onSelectAgent={() => undefined}
      tasks={[]}
    />,
  );
  requestFrame.mockClear();
  act(() => { vi.advanceTimersByTime(1000); });
  expect(requestFrame).not.toHaveBeenCalled();
});
