import type { ChatTraceEvent } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";

const RETRIES = 2;
const RETRY_DELAY_MS = 700;

/** The full text of a trace event that arrived shortened; `null` when the host does not offer it. */
export async function readTraceEvent(
  client: WebBotClient,
  alias: string,
  messageId: string,
  event: ChatTraceEvent,
  agentId?: string,
): Promise<ChatTraceEvent | null> {
  if (typeof client.getMessageTraceEvent !== "function") return null;
  const ref = { id: event.id, kind: event.kind, callId: event.callId };
  const options = agentId && agentId !== "main" ? { agentId } : undefined;
  for (let attempt = 0; ; attempt += 1) {
    try {
      return await client.getMessageTraceEvent(alias, messageId, ref, options);
    } catch (error) {
      // An event that was just streamed reaches the history store a moment later.
      const notStoredYet = (error as { code?: string } | null)?.code === "trace_event_not_found";
      if (!notStoredYet || attempt >= RETRIES) throw error;
      await new Promise<void>((resolve) => {
        window.setTimeout(resolve, RETRY_DELAY_MS);
      });
    }
  }
}
