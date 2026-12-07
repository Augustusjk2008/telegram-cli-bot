import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ChatTranslationControl } from "../components/ChatTranslationControl";
import type { ChatMessage } from "../services/types";

const pendingQuestion: ChatMessage = {
  id: "msg_user",
  role: "user",
  text: "你好",
  createdAt: "2026-12-07T00:00:00Z",
  state: "done",
  translation: { status: "pending", target_language: "en", source_digest: "digest" },
};

describe("ChatTranslationControl", () => {
  it("lets a question waiting for its translation be sent as the original text", async () => {
    const onSkip = vi.fn().mockResolvedValue(undefined);
    const { rerender } = render(<ChatTranslationControl item={pendingQuestion} onChange={vi.fn()} onSkip={onSkip} />);

    fireEvent.click(screen.getByRole("button", { name: "跳过翻译，按原文发送" }));
    expect(onSkip).toHaveBeenCalledTimes(1);

    rerender(<ChatTranslationControl
      item={{ ...pendingQuestion, translation: { ...pendingQuestion.translation!, status: "failed", error: "user_skipped" } }}
      onChange={vi.fn()}
      onSkip={onSkip}
    />);
    expect(screen.queryByRole("button", { name: "跳过翻译，按原文发送" })).toBeNull();
    expect(screen.getByRole("button", { name: "翻译未完成，显示原文：已跳过翻译，按原文发送" })).toBeDisabled();
  });
});
