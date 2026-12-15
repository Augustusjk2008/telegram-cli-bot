import { render, screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import { getBusyActivity } from "../app/botActivity";
import { BotActivitySummary } from "../components/BotActivitySummary";
import type { BotSummary } from "../services/types";

function bot(overrides: Partial<BotSummary> = {}): BotSummary {
  return {
    alias: "main",
    cliType: "codex",
    status: "running",
    workingDir: "/workspace",
    lastActiveText: "",
    canOperate: true,
    activityStatus: "busy",
    busyChatSessions: [
      { id: "main", title: "主 Agent", effectiveCliType: "codex" },
      { id: "ses_00000001", title: "Review", effectiveCliType: "claude" },
      { id: "ses_00000002", title: "Review", effectiveCliType: "codex" },
    ],
    busyAgentIds: ["main", "tester", "reviewer"],
    busyAgentNames: ["主 agent", "验证员", ""],
    busyAgentCount: 3,
    ...overrides,
  };
}

test("splits running chats from cluster child agents, also for hosts without chat sessions", () => {
  expect(getBusyActivity(bot())).toEqual({
    chats: [
      { id: "main", name: "主 Agent", cliType: "codex", tool: "codex" },
      { id: "ses_00000001", name: "Review · 00000001", cliType: "claude", tool: "claude" },
      { id: "ses_00000002", name: "Review · 00000002", cliType: "codex", tool: "codex" },
    ],
    subAgents: [{ id: "tester", name: "验证员" }, { id: "reviewer", name: "reviewer" }],
  });
  expect(getBusyActivity(bot({ busyChatSessions: undefined }))).toEqual({
    chats: [{ id: "main", name: "主 Agent", cliType: "", tool: "" }],
    subAgents: [{ id: "tester", name: "验证员" }, { id: "reviewer", name: "reviewer" }],
  });
  expect(getBusyActivity(bot({ canOperate: false }))).toEqual({ chats: [], subAgents: [] });
});

test("the inline row beside a busy pill names the first chat and counts the rest without repeating the status", () => {
  const { container } = render(<BotActivitySummary bot={bot()} busyLabel={false} />);
  const visible = container.querySelector(".bot-activity__capsule") as HTMLElement;
  expect(visible).toHaveAttribute("aria-hidden", "true");
  expect(visible).toHaveTextContent(/^主 Agent\+2子 Agent2$/);
  expect(screen.getByText(/^处理中：/)).toHaveTextContent(
    "处理中：主 Agent（codex）、Agent「Review · 00000001」（claude）、Agent「Review · 00000002」（codex）、子 Agent「验证员」、子 Agent「reviewer」",
  );
});

test("the inline row names a chat's own CLI only when it differs from the Bot's", () => {
  const { container } = render(<BotActivitySummary bot={bot({ busyChatSessions: [{ id: "ses_1", title: "Review", effectiveCliType: "claude" }], busyAgentIds: [] })} />);
  expect(container.querySelector(".bot-activity__capsule")).toHaveTextContent(/^处理中Reviewclaude$/);
});

test("without visible details the inline row defers to the busy pill", () => {
  const { container } = render(<BotActivitySummary bot={bot({ canOperate: false })} busyLabel={false} />);
  expect(container).toBeEmptyDOMElement();
});

test("the detail variant lists each running chat with its CLI and the child agents by name", () => {
  render(<BotActivitySummary bot={bot()} variant="detail" busyLabel={false} />);
  const list = screen.getByRole("list", { name: "运行中的 Agent" });
  const rows = within(list).getAllByRole("listitem");
  expect(rows.map((row) => row.textContent)).toEqual([
    "主 Agentcodex",
    "Review · 00000001claude",
    "Review · 00000002codex",
    "子 Agent2验证员reviewer",
  ]);
  expect(screen.queryByText("处理中")).not.toBeInTheDocument();
});
