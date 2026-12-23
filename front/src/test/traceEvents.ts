import type { ChatTraceEvent } from "../services/types";

let serial = 0;

/** A tool call the way Claude reports it, with its answer when there is one. */
export function toolCall(toolName: string, input: Record<string, unknown>, answer?: { text: string; exitCode?: number }): ChatTraceEvent[] {
  serial += 1;
  const callId = `call-${serial}`;
  const event: ChatTraceEvent = { id: `${callId}-a`, kind: "tool_call", rawType: "tool_use", toolName, callId, summary: "", payload: input };
  return answer ? [event, {
    id: `${callId}-b`, kind: "tool_result", rawType: "tool_result", callId, summary: answer.text,
    payload: { type: "tool_result", content: answer.text, is_error: Boolean(answer.exitCode), exit_code: answer.exitCode ?? 0 },
  }] : [event];
}
