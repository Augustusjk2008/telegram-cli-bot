import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { MarkdownContent } from "../components/MarkdownPreview";

// A re-render with fresh callbacks must keep the rendered DOM nodes, otherwise the browser drops
// any text selection inside the message (chat parents re-render every second while a turn runs).
test("chat markdown keeps its DOM nodes and calls the latest link handler across re-renders", () => {
  const firstHandler = vi.fn();
  const content = "第一段文字 [文件](src/main.py)\n\n- 列表项\n\n`inline code`";
  const { rerender } = render(<MarkdownContent content={content} variant="chat" onFileLinkClick={firstHandler} />);
  const paragraph = screen.getByText(/第一段文字/);
  const listItem = screen.getByText("列表项");
  const code = screen.getByText("inline code");
  const textNode = paragraph.firstChild;

  const latestHandler = vi.fn();
  rerender(<MarkdownContent content={content} variant="chat" onFileLinkClick={latestHandler} />);

  expect(screen.getByText(/第一段文字/)).toBe(paragraph);
  expect(paragraph.firstChild).toBe(textNode);
  expect(screen.getByText("列表项")).toBe(listItem);
  expect(screen.getByText("inline code")).toBe(code);

  fireEvent.click(screen.getByRole("link", { name: "文件" }));
  expect(firstHandler).not.toHaveBeenCalled();
  expect(latestHandler).toHaveBeenCalledWith("src/main.py");
});
