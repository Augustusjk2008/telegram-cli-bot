import { useCallback, useEffect, useRef, useState, type RefObject, type UIEvent } from "react";
import type { ChatTranscript } from "../chat/chatHost";
import type { ChatMessage } from "../services/types";
import { parseUserMessageDisplay } from "../utils/chatUserMessage";
import { Feed } from "../utils/feed";
import type { Ended } from "./sheet/orders";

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

/** Whether a conversation that is scrolled like this shows its end. */
const atEnd = ({ scrollHeight, scrollTop, clientHeight }: Pick<HTMLElement, "scrollHeight" | "scrollTop" | "clientHeight">) =>
  scrollHeight - scrollTop - clientHeight < 48;

/**
 * The turn someone is reading: the one in the middle of the conversation's view, or an empty string
 * at the end of the conversation, where the latest turn is.
 */
export function turnInView(container: HTMLElement, messages: readonly ChatMessage[]) {
  if (atEnd(container)) return "";
  const box = container.getBoundingClientRect();
  const middle = box.top + box.height / 2;
  const row = [...container.querySelectorAll<HTMLElement>("[data-message-id]")]
    .find((item) => item.getBoundingClientRect().bottom >= middle);
  const from = messages.findIndex((message) => message.id === row?.dataset.messageId);
  return from < 0 ? "" : messages.slice(from).find((message) => message.role === "assistant")?.id ?? "";
}

const CONVERSATION = "chat-scroll-container";

/** Tells the steps which turn is being read once the conversation has come to rest. */
export function useReading(feed: Feed<ChatTranscript | null>, room: RefObject<HTMLElement | null>) {
  const [reading] = useState(() => new Feed(""));
  const timer = useRef(0);
  /** How the conversation stood when it was last looked at. */
  const seen = useRef({ top: 0, high: 0, wide: 0 });

  // Steps that unfold, a keyboard and a lower window all take from its height, and nobody has scrolled:
  // whoever was at the end is still there. After a change of the width the conversation sees to that itself.
  const settle = useCallback((container: HTMLElement) => {
    const { top, high, wide } = seen.current;
    const { clientHeight, clientWidth, scrollHeight, scrollTop } = container;
    // Behind another tool it has no size, and comes back as it was.
    if (clientHeight === 0) return;
    if (clientHeight !== high && clientWidth === wide && atEnd({ scrollHeight, scrollTop: Math.max(top, scrollTop), clientHeight: high })) {
      container.scrollTop = scrollHeight;
    }
    seen.current = { top: container.scrollTop, high: clientHeight, wide: clientWidth };
  }, []);

  useEffect(() => {
    let container: HTMLElement | null = null;
    const sizes = new ResizeObserver(() => { if (container) settle(container); });
    const look = () => {
      const next = room.current?.querySelector<HTMLElement>(`[data-testid="${CONVERSATION}"]`) ?? null;
      if (next === container) return;
      sizes.disconnect();
      seen.current = { top: 0, high: 0, wide: 0 };
      container = next;
      if (next) sizes.observe(next);
    };
    const end = feed.subscribe(look);
    look();
    return () => {
      end();
      sizes.disconnect();
      window.clearTimeout(timer.current);
    };
  }, [feed, room, settle]);

  const onScroll = useCallback((event: UIEvent<HTMLElement>) => {
    const container = event.target as HTMLElement;
    if (container.dataset.testid !== CONVERSATION) return;
    // Where the change of its size has put it, nobody has gone.
    if (container.clientHeight !== seen.current.high || container.clientWidth !== seen.current.wide) settle(container);
    if (container.scrollTop === seen.current.top) return;
    seen.current.top = container.scrollTop;
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => reading.publish(turnInView(container, feed.read()?.messages ?? [])), 180);
  }, [feed, reading, settle]);
  return { reading, onScroll };
}

/** How long a finished turn took: it was last written when its answer was complete. */
export function turnSeconds({ answer }: Turn) {
  return answer.elapsedSeconds ?? Math.max(0, (Date.parse(answer.updatedAt ?? "") - Date.parse(answer.createdAt)) / 1000 || 0);
}

/** How a turn that no longer runs has come to its end. Whoever has stopped one knows that it has not failed. */
export function endOf({ answer: { state, meta } }: Turn): Ended | "stopped" {
  const how = meta?.completionState ?? "";
  if (/^cancell?ed$/i.test(how)) return "stopped";
  if (state === "error" || /^(?:error|failed|incomplete)$/i.test(how)) return "bad";
  return state === "streaming" ? "" : "ok";
}
