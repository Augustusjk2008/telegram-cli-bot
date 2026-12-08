import { expect, test } from "vitest";
import type { ChatTranslation } from "../services/types";
import { mergeTranslation } from "../utils/chatTranslation";

test("only a question waiting after a failed translation goes back to pending", () => {
  const failed: ChatTranslation = { status: "failed", error: "timeout", target_language: "en", source_digest: "d" };
  const pending: ChatTranslation = { status: "pending", target_language: "en", source_digest: "d" };

  expect(mergeTranslation(failed, pending)).toBe(failed);
  expect(mergeTranslation({ ...failed, awaiting_decision: true }, pending)).toBe(pending);
});
