import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { ChatContextUsageBadge } from "../components/ChatContextUsageBadge";

test("shows the context that is left as a ring and keeps other usage as text", () => {
  const { rerender } = render(<ChatContextUsageBadge compact contextUsage={{ contextUsedPercent: 25, compactionCount: 2 }} />);
  const badge = screen.getByRole("button", { name: "View context details: ctx 75%" });
  const arc = badge.querySelector("circle:last-of-type")!;
  const hidden = Number(arc.getAttribute("stroke-dashoffset")) / Number(arc.getAttribute("stroke-dasharray"));
  expect(hidden).toBeCloseTo(0.25);
  expect(badge).toHaveTextContent(/^×2$/);

  // Without a context window there is no share to draw.
  rerender(<ChatContextUsageBadge compact contextUsage={{ statusText: "本轮用量", inputTokens: 1200 }} />);
  expect(screen.getByRole("button")).toHaveTextContent("本轮用量");
  expect(screen.getByRole("button").querySelector("svg")).toBeNull();
});
