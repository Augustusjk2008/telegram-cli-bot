import type { ChatMessage } from "../services/types";
import { parseUserMessageDisplay } from "../utils/chatUserMessage";

/** One question and the work it set off. */
export type Turn = { id: string; question: string; answer: ChatMessage };

export function listTurns(messages: readonly ChatMessage[]): Turn[] {
  const turns: Turn[] = [];
  let question = "";
  let answered = true;
  for (const message of messages) {
    if (message.role === "user") {
      // Messages sent into a running turn belong to the question that started it.
      if (!answered) continue;
      const { visibleText, attachments } = parseUserMessageDisplay(message.text);
      question = visibleText || attachments.map((attachment) => attachment.filename).join("、");
      answered = false;
    } else if (message.role === "assistant") {
      turns.push({ id: message.id, question, answer: message });
      answered = true;
    }
  }
  return turns;
}

/**
 * The turn someone is reading: the one in the middle of the conversation's view, or an empty string
 * at the end of the conversation, where the latest turn is.
 */
export function turnInView(container: HTMLElement, messages: readonly ChatMessage[]) {
  if (container.scrollHeight - container.scrollTop - container.clientHeight < 48) return "";
  const box = container.getBoundingClientRect();
  const middle = box.top + box.height / 2;
  const row = [...container.querySelectorAll<HTMLElement>("[data-message-id]")]
    .find((item) => item.getBoundingClientRect().bottom >= middle);
  const from = messages.findIndex((message) => message.id === row?.dataset.messageId);
  return from < 0 ? "" : messages.slice(from).find((message) => message.role === "assistant")?.id ?? "";
}

/** `now` is given while the turn runs; a finished one was last written when its answer was complete. */
export function turnSeconds({ answer }: Turn, now?: number) {
  if (now === undefined && answer.elapsedSeconds !== undefined) return answer.elapsedSeconds;
  const seconds = ((now ?? Date.parse(answer.updatedAt ?? "")) - Date.parse(answer.createdAt)) / 1000;
  return seconds > 0 ? seconds : 0;
}

export function formatSeconds(seconds: number) {
  const whole = Math.round(seconds);
  if (whole < 60) return `${whole} 秒`;
  const minutes = Math.floor(whole / 60);
  if (minutes < 60) return whole % 60 ? `${minutes} 分 ${whole % 60} 秒` : `${minutes} 分`;
  return minutes % 60 ? `${Math.floor(minutes / 60)} 小时 ${minutes % 60} 分` : `${minutes / 60} 小时`;
}
