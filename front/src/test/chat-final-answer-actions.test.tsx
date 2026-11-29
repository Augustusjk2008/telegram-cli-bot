import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { ChatFinalAnswerActions } from "../components/ChatFinalAnswerActions";

afterEach(() => {
  vi.unstubAllGlobals();
});

function quietRow() {
  return screen.getByRole("button", { name: "复制最终回答" }).closest(".chat-answer-actions");
}

test("较早回答的操作行保持收起，可用「更多」展开", () => {
  render(<ChatFinalAnswerActions quiet fullAnswerText="回答" onCopyFinalAnswer={() => true} onToggleFavorite={() => undefined} />);

  expect(quietRow()).toHaveAttribute("data-quiet", "true");
  fireEvent.click(screen.getByRole("button", { name: "更多回答操作" }));
  expect(quietRow()).not.toHaveAttribute("data-quiet");
  expect(screen.getByRole("button", { name: "收起回答操作" })).toHaveAttribute("aria-expanded", "true");
});

test("最新回答的操作行始终可见，已收藏的标记在收起时也保留", () => {
  const { rerender } = render(<ChatFinalAnswerActions fullAnswerText="回答" onCopyFinalAnswer={() => true} />);
  expect(quietRow()).not.toHaveAttribute("data-quiet");
  expect(screen.queryByRole("button", { name: "更多回答操作" })).not.toBeInTheDocument();

  rerender(<ChatFinalAnswerActions quiet favorite fullAnswerText="回答" onCopyFinalAnswer={() => true} onToggleFavorite={() => undefined} />);
  expect(screen.getByRole("button", { name: "取消收藏回答" })).toHaveAttribute("data-keep", "true");
  expect(screen.getByRole("button", { name: "复制最终回答" })).not.toHaveAttribute("data-keep");
});

test("复制按钮直接复制最终回答，其余复制项收在菜单里", async () => {
  const writeText = vi.fn(async () => undefined);
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
  const onCopyFinalAnswer = vi.fn(() => true);
  render(<ChatFinalAnswerActions fullAnswerText="过程与回答" onCopyFinalAnswer={onCopyFinalAnswer} />);

  expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "复制最终回答" }));
  expect(onCopyFinalAnswer).toHaveBeenCalledTimes(1);
  expect(await screen.findByRole("button", { name: "已复制最终回答" })).toBeDisabled();

  fireEvent.click(screen.getByRole("button", { name: "更多复制选项" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "复制完整回答" }));
  expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  expect(await screen.findByRole("button", { name: "已复制完整回答" })).toBeDisabled();
  expect(writeText).toHaveBeenCalledWith("过程与回答");
});
