import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import type { ChatMessage, ChatTraceEvent } from "../services/types";
import type { ChatTranscript } from "./chatHost";

const NO_EVENTS: ChatTraceEvent[] = [];
const KEPT_TRACES = 8;
/** A running turn that was picked up after a reload is read as a whole again and again, a long one less often. */
const RUNNING_DELAY_MS = 2_500;
const RUNNING_DELAY_PER_EVENT_MS = 6;

type Loaded = { trace: ChatTraceEvent[]; count: number };

/** The execution details of a turn: the live ones while it runs, otherwise read once from the host. */
export function useTurnTrace(alias: string, transcript: ChatTranscript | null, answer: ChatMessage | undefined, allowed: boolean) {
  const cache = useRef(new Map<string, Loaded>());
  const [, refresh] = useReducer((value: number) => value + 1, 0);
  const [attempt, tryAgain] = useReducer((value: number) => value + 1, 0);
  const [failedKey, setFailedKey] = useState("");
  const live = answer?.meta?.trace;
  const count = answer?.meta?.traceCount ?? live?.length ?? 0;
  const latestCount = useRef(count);
  latestCount.current = count;
  const key = transcript && answer ? JSON.stringify([transcript.sessionId, transcript.agentId, answer.id]) : "";
  const loaded = cache.current.get(key);
  const loadedCount = loaded?.count ?? 0;
  const incomplete = count > Math.max(live?.length ?? 0, loadedCount);
  const failed = Boolean(key) && failedKey === key;
  const missing = allowed && Boolean(key) && incomplete && !failed;
  const running = answer?.state === "streaming";
  const client = transcript?.client;
  const agentId = transcript?.agentId;
  const messageId = answer?.id ?? "";

  // More events do not start the wait anew, or a busy turn would never be read.
  useEffect(() => {
    if (!missing || !client) return;
    let active = true;
    const timer = window.setTimeout(() => {
      const asked = latestCount.current;
      client.getMessageTrace(alias, messageId, agentId && agentId !== "main" ? { agentId } : undefined).then(
        ({ trace }) => {
          if (!active) return;
          cache.current.delete(key);
          cache.current.set(key, { trace: trace ?? NO_EVENTS, count: asked });
          for (const old of cache.current.keys()) {
            if (cache.current.size <= KEPT_TRACES) break;
            cache.current.delete(old);
          }
          refresh();
        },
        () => {
          if (!active) return;
          if (running) tryAgain();
          else setFailedKey(key);
        },
      );
    }, running ? Math.max(RUNNING_DELAY_MS, loadedCount * RUNNING_DELAY_PER_EVENT_MS) : 0);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [agentId, alias, attempt, client, key, loadedCount, messageId, missing, running]);

  return {
    trace: (live?.length ?? 0) >= (loaded?.trace.length ?? 0) ? live ?? NO_EVENTS : loaded!.trace,
    loading: missing && !running,
    failed: failed && incomplete,
    retry: useCallback(() => setFailedKey(""), []),
  };
}
