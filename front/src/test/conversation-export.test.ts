import { expect, test } from "vitest";
import type { ChatMessage } from "../services/types";
import { buildConversationMarkdown, conversationExportFilename } from "../utils/conversationExport";

const translation = (text: string, status: "completed" | "pending" | "failed" = "completed") => ({
  status, text, target_language: "x", source_digest: "d",
});

function message(overrides: Partial<ChatMessage> & Pick<ChatMessage, "id" | "role" | "text">): ChatMessage {
  return { createdAt: "2026-12-20T01:02:00Z", state: "done", ...overrides };
}

test("keeps the asker's original question, the translated answer and nothing of the process", () => {
  const markdown = buildConversationMarkdown({
    title: "部署问题",
    botName: "Orbit",
    assistantName: "Codex",
    exportedAt: new Date(2026, 11, 21, 9, 5),
    items: [
      message({
        id: "u1", role: "user", author: { username: "alice" },
        text: "怎么部署？\nAttachment path: C:\\uploads\\log.txt",
        translation: translation("How do I deploy?"),
      }),
      message({
        id: "a1", role: "assistant", text: "<proposed_plan>Run the script.</proposed_plan>",
        translation: translation("运行脚本。"),
        meta: { trace: [{ kind: "tool_call", summary: "ls -la" }] },
      }),
      message({ id: "u2", role: "user", text: "还有呢？" }),
      message({ id: "u3", role: "user", text: "补充一句" }),
      message({ id: "a2", role: "assistant", text: "Untranslated answer", translation: translation("", "failed") }),
      message({ id: "u4", role: "user", text: "停一下" }),
      message({ id: "a3", role: "assistant", text: "Partial", state: "error", meta: { completionState: "cancelled" } }),
      message({ id: "u5", role: "user", text: "最后一个" }),
      message({ id: "a4", role: "assistant", text: "", state: "streaming" }),
    ],
  });

  expect(markdown).toContain("# 部署问题");
  expect(markdown).toContain("- Bot：Orbit");
  expect(markdown).toContain("- 导出时间：2026-12-21 09:05");
  // A steering message continues its turn instead of starting a new one.
  expect(markdown).toContain("- 共 4 轮问答");
  expect(markdown).toMatch(/## alice · \d{4}-\d{2}-\d{2} \d{2}:\d{2}\n\n怎么部署？\n\n附件：log\.txt/);
  expect(markdown).toContain("## Codex");
  expect(markdown).toContain("运行脚本。");
  expect(markdown).not.toMatch(/How do I deploy|Run the script|proposed_plan|ls -la|uploads/);
  expect(markdown).toContain("Untranslated answer");
  expect(markdown).toContain("_（已手动停止）_\n\nPartial");
  expect(markdown).toContain("_（回答生成中，导出时尚未完成）_");
  expect(markdown.split("\n---\n")).toHaveLength(4);
  expect(markdown.indexOf("还有呢？")).toBeLessThan(markdown.indexOf("补充一句"));
});

test("names the file after the title without characters a file system rejects", () => {
  const at = new Date(2026, 11, 21, 9, 5);
  expect(conversationExportFilename("a/b: c?*", at)).toBe("a b c-20261221-0905.md");
  expect(conversationExportFilename("  ", at)).toBe("对话-20261221-0905.md");
  expect(conversationExportFilename(`${"长".repeat(59)}😀😀`, at)).toBe(`${"长".repeat(59)}😀-20261221-0905.md`);
});
