import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import type { ChatTranscript } from "../chat/chatHost";
import type { ChatMessage, ChatTraceEvent } from "../services/types";
import { parseUserMessageDisplay } from "../utils/chatUserMessage";

/** Hands something from the chat to the cloth without rendering the chat again. */
export class Feed<T> {
  private value: T;
  private readonly listeners = new Set<() => void>();

  constructor(first: T) {
    this.value = first;
  }

  publish = (next: T) => {
    if (Object.is(next, this.value)) return;
    this.value = next;
    for (const listener of this.listeners) listener();
  };

  read = () => this.value;

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => { this.listeners.delete(listener); };
  };
}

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

const NO_EVENTS: ChatTraceEvent[] = [];
const KEPT_TRACES = 8;
/** A turn that was picked up after a reload catches up in calm steps. */
const RUNNING_DELAY_MS = 2_500;

type Loaded = { trace: ChatTraceEvent[]; count: number };

/** The execution details of a turn: the live ones while it runs, otherwise read once from the host. */
export function useTurnTrace(alias: string, transcript: ChatTranscript | null, turn: Turn | undefined, allowed: boolean) {
  const cache = useRef(new Map<string, Loaded>());
  const [, refresh] = useReducer((value: number) => value + 1, 0);
  const [failedKey, setFailedKey] = useState("");
  const live = turn?.answer.meta?.trace;
  const count = turn?.answer.meta?.traceCount ?? live?.length ?? 0;
  const key = transcript && turn ? JSON.stringify([transcript.sessionId, transcript.agentId, turn.id]) : "";
  const loaded = cache.current.get(key);
  const known = Math.max(live?.length ?? 0, loaded?.count ?? 0);
  const failed = Boolean(key) && failedKey === key;
  const missing = allowed && Boolean(key) && count > known && !failed;
  const running = turn?.answer.state === "streaming";
  const client = transcript?.client;
  const agentId = transcript?.agentId;
  const messageId = turn?.id ?? "";

  useEffect(() => {
    if (!missing || !client) return;
    let active = true;
    const timer = window.setTimeout(() => {
      client.getMessageTrace(alias, messageId, agentId && agentId !== "main" ? { agentId } : undefined).then(
        ({ trace }) => {
          if (!active) return;
          cache.current.delete(key);
          cache.current.set(key, { trace: trace ?? NO_EVENTS, count });
          for (const old of cache.current.keys()) {
            if (cache.current.size <= KEPT_TRACES) break;
            cache.current.delete(old);
          }
          refresh();
        },
        () => { if (active) setFailedKey(key); },
      );
    }, running ? RUNNING_DELAY_MS : 0);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [agentId, alias, client, count, key, messageId, missing, running]);

  return {
    trace: (live?.length ?? 0) >= (loaded?.trace.length ?? 0) ? live ?? NO_EVENTS : loaded!.trace,
    loading: missing && !running,
    failed: failed && count > known,
    retry: useCallback(() => setFailedKey(""), []),
  };
}
