import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import type { ChatTraceEvent } from "../services/types";
import { isTraceBodyTruncated, traceDetailKey } from "../utils/cliTranscript";

/** Reads the full version of a trace event that arrived as a capped preview. */
export type TraceEventDetailLoader = (trace: ChatTraceEvent) => Promise<ChatTraceEvent | null>;

export const TraceEventDetailContext = createContext<TraceEventDetailLoader | undefined>(undefined);

/**
 * A large payload arrives as a preview. The full event is read once the entry is opened and
 * replaces the preview in place, so its box keeps its size and scroll position.
 */
export function useTraceEventDetail(trace: ChatTraceEvent | undefined, open: boolean) {
  const load = useContext(TraceEventDetailContext);
  const key = trace && isTraceBodyTruncated(trace) ? traceDetailKey(trace) : "";
  const traceRef = useRef(trace);
  traceRef.current = trace;
  const [loaded, setLoaded] = useState<{ key: string; trace: ChatTraceEvent } | null>(null);
  const [failedKey, setFailedKey] = useState("");
  const [attempt, setAttempt] = useState(0);
  const loadedKey = loaded?.key || "";

  useEffect(() => {
    const current = traceRef.current;
    if (!open || !key || !load || !current || loadedKey === key) {
      return;
    }
    let cancelled = false;
    setFailedKey("");
    load(current).then(
      (full) => {
        if (cancelled) {
          return;
        }
        if (full) {
          setLoaded({ key, trace: full });
        } else {
          setFailedKey(key);
        }
      },
      () => {
        if (!cancelled) {
          setFailedKey(key);
        }
      },
    );
    return () => {
      cancelled = true;
    };
  }, [attempt, key, load, loadedKey, open]);

  const full = key && loadedKey === key ? loaded?.trace : undefined;
  const cut = Boolean(key) && !full;
  const failed = cut && failedKey === key;
  return {
    trace: full ?? trace,
    /** `trace` is still the preview. */
    cut,
    failed,
    /** The full event is on its way. */
    pending: cut && !failed && Boolean(load),
    retry: useCallback(() => setAttempt((value) => value + 1), []),
  };
}

/** The text of a trace event as its CLI reported it. */
export function TraceEventBody({ body: rawBody }: { body?: string }) {
  const body = (rawBody || "").trim();
  if (!body) {
    return null;
  }
  return (
    <pre className="mt-1 max-h-56 overflow-auto whitespace-pre-wrap break-words rounded-md bg-[var(--workbench-panel-bg)] px-2 py-1.5 text-xs leading-5 text-[var(--text)]">
      {body}
    </pre>
  );
}

export function TraceEventDetailError({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="mt-1 flex items-center gap-2 text-xs text-[var(--feedback-error-text-deep)]">
      <span>完整内容加载失败</span>
      <button
        type="button"
        onClick={onRetry}
        className="inline-flex rounded-md border border-[var(--feedback-error-border-light)] px-2 py-0.5 text-xs text-[var(--feedback-error-text-deep)] hover:bg-[var(--feedback-error-background-subtle)]"
      >
        重试
      </button>
    </div>
  );
}
