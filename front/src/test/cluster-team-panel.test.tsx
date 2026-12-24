import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ComponentProps } from "react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { readSteps } from "../chat/workSteps";
import { ClusterTeamPanel } from "../components/ClusterTeamPanel";
import { wordStep } from "../components/cluster-orbit/useAgentSteps";
import type { ChatTraceEvent, ClusterAgentTask } from "../services/types";
import { toolCall } from "./traceEvents";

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

/** Where the orbit view has drawn an agent; jsdom itself draws nothing. */
const discs: number[][] = [];

function Orbit({ taskId = "task-1", status, members = team.assignments, ...props }: Partial<ComponentProps<typeof ClusterTeamPanel>> & {
  taskId?: string;
  status?: ClusterAgentTask["status"];
  members?: typeof team.assignments;
}) {
  return (
    <ClusterTeamPanel
      capacity={4}
      team={{ version: 1, assignments: members }}
      activeAgentId="main"
      onSelectAgent={() => undefined}
      tasks={status ? [task(taskId, "cluster-slot-1", status, 2)] : []}
      {...props}
    />
  );
}

beforeEach(() => {
  window.localStorage.clear();
  discs.length = 0;
  vi.spyOn(Element.prototype, "clientWidth", "get").mockReturnValue(360);
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(new Proxy({}, {
    get: (_context, name) => (x: number, y: number) => { if (name === "arc") discs.push([x, y]); },
    set: () => true,
  }) as never);
});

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
  const requestFrame = vi.spyOn(window, "requestAnimationFrame");
  const watch = () => {
    // Long enough for everything to come to rest.
    act(() => { vi.advanceTimersByTime(6000); });
    requestFrame.mockClear();
    discs.length = 0;
    act(() => { vi.advanceTimersByTime(1000); });
    return { drawing: requestFrame.mock.calls.length > 0, moving: new Set(discs.map(String)).size > 2 };
  };
  const still = { drawing: false, moving: false };
  const lively = { drawing: true, moving: true };
  const { rerender } = render(<Orbit />);
  fireEvent.click(screen.getByRole("button", { name: "展开集群编组" }));
  expect(watch()).toEqual(still);

  rerender(<Orbit status="running" />);
  expect(watch()).toEqual(lively);
  rerender(<Orbit status="running" visible={false} />);
  expect(watch()).toEqual(still);
  rerender(<Orbit status="running" />);
  expect(watch()).toEqual(lively);
  rerender(<Orbit status="completed" />);
  expect(watch()).toEqual(still);

  // The team is changed while it is on its way, and its orbit is gone.
  const [first, second] = team.assignments;
  rerender(<Orbit taskId="task-2" status="running" members={[second, first]} />);
  expect(watch()).toEqual(lively);
  rerender(<Orbit taskId="task-2" status="running" members={[second]} />);
  expect(watch()).toEqual(still);
});

test("a result is ticked off when it reaches the main agent, or at once if nobody can see it on its way", () => {
  vi.useFakeTimers();
  const flight = () => screen.getByRole("button", { name: "查看前端审查对话" }).dataset.flight;
  const { rerender } = render(<Orbit status="running" />);
  fireEvent.click(screen.getByRole("button", { name: "展开集群编组" }));
  rerender(<Orbit status="completed" />);
  expect(flight()).toBe("away");
  act(() => { vi.advanceTimersByTime(4000); });
  expect(flight()).toBe("landed");

  rerender(<Orbit taskId="task-2" status="running" />);
  expect(flight()).toBeUndefined();
  rerender(<Orbit taskId="task-2" status="completed" />);
  expect(flight()).toBe("away");
  rerender(<Orbit taskId="task-2" status="completed" visible={false} />);
  expect(flight()).toBeUndefined();
});

test("every result comes in once, whatever an old list or another conversation says", () => {
  vi.useFakeTimers();
  const flight = () => screen.getByRole("button", { name: "查看前端审查对话" }).dataset.flight;
  const { rerender } = render(<Orbit tasks={[]} />);
  fireEvent.click(screen.getByRole("button", { name: "展开集群编组" }));
  const show = (tasks: Record<string, ClusterAgentTask["status"]>, ms: number) => {
    rerender(<Orbit tasks={Object.entries(tasks).map(([id, status]) => task(id, "cluster-slot-1", status, 2))} />);
    act(() => { vi.advanceTimersByTime(ms); });
    return flight();
  };
  show({ a: "running" }, 3000);
  expect(show({ a: "completed" }, 4000)).toBe("landed");
  // The list is old for a moment after a message has been sent.
  show({ a: "running" }, 500);
  expect(show({ a: "completed" }, 500)).toBeUndefined();

  // The first result arrives while the second one is on its way.
  show({ a: "completed", b: "running" }, 3000);
  expect(show({ a: "completed", b: "completed" }, 1000)).toBe("away");
  show({ a: "completed", b: "completed", c: "running" }, 300);
  expect(show({ a: "completed", b: "completed", c: "completed" }, 1500)).toBe("away");
  expect(show({ a: "completed", b: "completed", c: "completed" }, 4000)).toBe("landed");

  show({ d: "running" }, 3000);
  expect(show({ d: "completed" }, 500)).toBe("away");
  expect(show({ elsewhere: "completed" }, 0)).toBeUndefined();
  expect(show({ elsewhere: "completed" }, 4000)).toBeUndefined();
});

test("orbit tells the latest step of an agent at work, and asks the host only then", async () => {
  vi.useFakeTimers();
  const activity = (...trace: ChatTraceEvent[]) => ({
    now: "2026-08-12T00:01:00Z",
    items: [{ alias: "main", chats: [], tasks: [{
      taskId: "task-1", name: "前端审查", chatId: "main", status: "running", modelTier: "high", cliType: "claude", startedAt: "", trace,
    }] }],
  });
  const getActivity = vi.fn(async () => activity(...toolCall("Bash", { command: "cd front && npx vitest run src/a.test.ts 2>&1 | tail" })));
  const client = { getActivity };
  const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
  const { rerender } = render(<Orbit client={client} status="queued" />);
  fireEvent.click(screen.getByRole("button", { name: "展开集群编组" }));
  await pass(5000);
  expect(getActivity).not.toHaveBeenCalled();

  rerender(<Orbit client={client} status="running" />);
  await pass(100);
  const step = screen.getByText("运行 vitest run src/a.test.ts");
  // The host could not read the steps this time.
  getActivity.mockResolvedValueOnce(activity());
  await pass(2000);
  expect(step).toBeInTheDocument();
  getActivity.mockResolvedValue(activity(...toolCall("Edit", { file_path: "/srv/src/App.tsx", old_string: "a", new_string: "b" })));
  await pass(2000);
  expect(screen.getByText("修改 App.tsx")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "查看前端审查对话" })).toHaveAccessibleDescription(/修改 App\.tsx/);

  getActivity.mockClear();
  rerender(<Orbit client={client} status="running" visible={false} />);
  await pass(5000);
  expect(getActivity).not.toHaveBeenCalled();
  rerender(<Orbit client={client} status="completed" />);
  await pass(5000);
  expect(getActivity).not.toHaveBeenCalled();
  expect(screen.queryByText("修改 App.tsx")).not.toBeInTheDocument();
});

test.each([
  ["Bash", { command: "env -u HTTP_PROXY git status --short 2>/dev/null; ls" }, "查看 git status --short"],
  ["Bash", { command: "cd src && grep -rn \"open\\|close\" . | head" }, "查看 grep -rn open\\|close ."],
  ["Bash", { command: "echo \"== npm ==\"; CI=1 npm test -- -t \"a b\" 2>&1 | tail" }, "运行 npm test -- -t a b"],
  ["Bash", { command: "python3 scripts/build.py --version 3" }, "运行 build.py --version 3"],
  ["Bash", { command: "rg -n useStore src/app/App.tsx -C 2 | head" }, "查看 App.tsx"],
  ["Glob", { pattern: "**/*.css" }, "查看 **/*.css"],
  ["Read", { file_path: "." }, "查看 ."],
])("a step is told by what says most about it: %s %j", (tool, input, words) => {
  expect(wordStep(readSteps(toolCall(tool, input))[0])).toBe(words);
});
