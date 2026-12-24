import type { ChatEndlessEvent, ChatMessageMetaInfo, ChatTraceEvent } from "../services/types";
import {
  appendChatTraceEvent,
  isDuplicateFinalProcessTrace,
  mergeChatTraceEvents,
  summarizeIndexedTrace,
  type TraceSummaryCounts,
} from "./cliTranscript";

function pickTraceCount(incomingValue?: number, baseValue?: number, summaryValue?: number) {
  if (typeof incomingValue === "number" && Number.isFinite(incomingValue)) {
    return incomingValue;
  }
  if (typeof summaryValue === "number" && Number.isFinite(summaryValue)) {
    return summaryValue;
  }
  return typeof baseValue === "number" && Number.isFinite(baseValue) ? baseValue : undefined;
}

function pickLoadedTraceCount(incomingValue?: number, baseValue?: number) {
  const values = [incomingValue, baseValue]
    .filter((value): value is number => typeof value === "number" && Number.isFinite(value));
  return values.length > 0 ? Math.max(...values) : undefined;
}

function pickEndlessContinueCount(
  incomingValue: number | undefined,
  baseValue: number | undefined,
  events?: ChatEndlessEvent[],
) {
  const eventCount = (events || []).filter((event) => event.kind === "continue").length;
  return Math.max(
    typeof incomingValue === "number" && Number.isFinite(incomingValue) ? Math.max(0, Math.floor(incomingValue)) : 0,
    typeof baseValue === "number" && Number.isFinite(baseValue) ? Math.max(0, Math.floor(baseValue)) : 0,
    eventCount,
  );
}

function mergeEndlessEvents(
  sources: Array<ChatEndlessEvent[] | undefined>,
) {
  const merged: ChatEndlessEvent[] = [];
  const seen = new Map<string, number>();
  sources.forEach((source) => {
    (source || []).forEach((event, index) => {
      if (!event || (event.kind !== "error" && event.kind !== "continue")) {
        return;
      }
      const sequence = typeof event.sequence === "number" && Number.isFinite(event.sequence)
        ? Math.max(1, Math.floor(event.sequence))
        : merged.length + index + 1;
      const text = String(event.text || "").trim();
      if (!text) {
        return;
      }
      const normalized: ChatEndlessEvent = {
        kind: event.kind,
        sequence,
        attempt: typeof event.attempt === "number" && Number.isFinite(event.attempt)
          ? Math.max(0, Math.floor(event.attempt))
          : 0,
        text,
        ...(event.code ? { code: String(event.code) } : {}),
        ...((event.createdAt || event.created_at)
          ? { createdAt: String(event.createdAt || event.created_at) }
          : {}),
      };
      const key = `${normalized.kind}:${normalized.attempt}:${normalized.code || ""}:${normalized.text}`;
      const existingIndex = seen.get(key);
      if (typeof existingIndex === "number") {
        if (!merged[existingIndex].createdAt && normalized.createdAt) {
          merged[existingIndex] = { ...merged[existingIndex], createdAt: normalized.createdAt };
        }
        return;
      }
      seen.set(key, merged.length);
      merged.push(normalized);
    });
  });
  if (merged.some((event) => event.createdAt)) {
    merged.sort((left, right) => {
      const leftTime = Date.parse(String(left.createdAt || ""));
      const rightTime = Date.parse(String(right.createdAt || ""));
      const leftOrder = Number.isNaN(leftTime) ? left.sequence : leftTime;
      const rightOrder = Number.isNaN(rightTime) ? right.sequence : rightTime;
      return leftOrder - rightOrder || left.sequence - right.sequence;
    });
  } else {
    merged.sort((left, right) => left.sequence - right.sequence);
  }
  merged.forEach((event, index) => {
    event.sequence = index + 1;
  });
  if (merged.length === 0) {
    return undefined;
  }
  // A single list that was already normalized keeps its identity, so memoised views stay valid.
  const defined = sources.filter((source): source is ChatEndlessEvent[] => Boolean(source));
  return defined.length === 1 && sameEndlessEvents(defined[0], merged) ? defined[0] : merged;
}

function sameEndlessEvents(left: ChatEndlessEvent[], right: ChatEndlessEvent[]) {
  if (left.length !== right.length) {
    return false;
  }
  return left.every((event, index) => {
    const other = right[index] as Record<string, unknown>;
    const record = event as Record<string, unknown>;
    const keys = Object.keys(record).filter((key) => typeof record[key] !== "undefined");
    const otherKeys = Object.keys(other).filter((key) => typeof other[key] !== "undefined");
    return keys.length === otherKeys.length && keys.every((key) => record[key] === other[key]);
  });
}

/**
 * The merge for the common cases without re-merging the whole trace: one existing trace, or
 * one streamed event added to it. Returns `null` when the full merge is needed.
 */
function mergeTraceIncrementally(
  baseTrace: ChatTraceEvent[] | undefined,
  incomingTrace: ChatTraceEvent[] | undefined,
): { trace?: ChatTraceEvent[]; summary?: TraceSummaryCounts } | null {
  const single = !incomingTrace || incomingTrace.length === 0
    ? baseTrace
    : !baseTrace || baseTrace.length === 0 ? incomingTrace : undefined;
  if (single || (!baseTrace && !incomingTrace)) {
    if (!single || single.length === 0) {
      return {};
    }
    const summary = summarizeIndexedTrace(single);
    return summary ? { trace: single, summary } : null;
  }
  if (!baseTrace || !incomingTrace || incomingTrace.length !== 1) {
    return null;
  }
  const appended = appendChatTraceEvent(baseTrace, incomingTrace[0]);
  if (!appended) {
    return null;
  }
  const summary = summarizeIndexedTrace(appended.trace);
  return summary ? { trace: appended.trace, summary } : null;
}

export type MergeMessageMetaOptions = {
  reconcileTraceSnapshots?: boolean;
  traceMode?: "merge" | "replace";
};

export function summarizeTrace(trace?: ChatTraceEvent[], finalText?: string) {
  const visibleTrace = (trace || []).filter((item) => !finalText || !isDuplicateFinalProcessTrace(item, finalText));
  return {
    traceCount: trace?.length || 0,
    toolCallCount: visibleTrace.filter((item) => item.kind === "tool_call").length,
    processCount: visibleTrace.filter((item) => item.kind !== "tool_call" && item.kind !== "tool_result").length,
  };
}

export function compactCompletedMessageMeta(meta?: ChatMessageMetaInfo, finalText?: string): ChatMessageMetaInfo | undefined {
  if (!meta) {
    return undefined;
  }
  const traceSummary = meta.trace ? summarizeTrace(meta.trace, finalText) : undefined;
  const retainedTrace = meta.trace?.filter((event) => ["permission", "error", "cancelled"].includes(event.kind));
  const {
    trace: _trace,
    traceLoadedCount: _traceLoadedCount,
    ...persistentMeta
  } = meta;
  const compactMeta: ChatMessageMetaInfo = {
    ...persistentMeta,
    traceCount: traceSummary ? traceSummary.traceCount : pickTraceCount(meta.traceCount),
    toolCallCount: traceSummary ? traceSummary.toolCallCount : pickTraceCount(meta.toolCallCount),
    processCount: traceSummary ? traceSummary.processCount : pickTraceCount(meta.processCount),
    trace: retainedTrace && retainedTrace.length > 0 ? retainedTrace : undefined,
    endlessEvents: meta.endlessEvents,
    endlessContinueCount: meta.endlessContinueCount,
    endlessGroupId: meta.endlessGroupId,
  };
  return Object.values(compactMeta).some((value) => typeof value !== "undefined") ? compactMeta : undefined;
}

export function mergeMessageMeta(
  base?: ChatMessageMetaInfo,
  incoming?: ChatMessageMetaInfo,
  streamedTrace?: ChatTraceEvent[],
  options: MergeMessageMetaOptions = {},
): ChatMessageMetaInfo | undefined {
  const tracePresentation = incoming?.tracePresentation || base?.tracePresentation;
  const incremental = options.traceMode !== "replace" && !options.reconcileTraceSnapshots && !streamedTrace
    ? mergeTraceIncrementally(base?.trace, incoming?.trace)
    : null;
  const trace = incremental
    ? incremental.trace
    : options.traceMode === "replace"
      ? incoming?.trace || base?.trace || streamedTrace
      : mergeChatTraceEvents(
          [base?.trace, incoming?.trace, streamedTrace],
          {
            reconcileTraceSnapshots: options.reconcileTraceSnapshots,
          },
        );
  const hasIncomingTraceSummary = options.traceMode === "replace"
    && Boolean(incoming?.trace)
    && [incoming?.traceCount, incoming?.toolCallCount, incoming?.processCount]
      .every((value) => typeof value === "number" && Number.isFinite(value));
  const traceSummary = incremental
    ? incremental.summary
    : trace && !hasIncomingTraceSummary ? summarizeTrace(trace) : undefined;
  const endlessEvents = mergeEndlessEvents([base?.endlessEvents, incoming?.endlessEvents]);
  const endlessContinueCount = pickEndlessContinueCount(
    incoming?.endlessContinueCount,
    base?.endlessContinueCount,
    endlessEvents,
  );
  const hasEndlessMeta = Boolean(endlessEvents)
    || typeof incoming?.endlessContinueCount === "number"
    || typeof base?.endlessContinueCount === "number";
  const meta: ChatMessageMetaInfo = {
    completionState: incoming?.completionState || base?.completionState,
    // Belongs to the state it came with, so another attempt of the same turn starts without it.
    failure: incoming?.failure || (incoming?.completionState ? undefined : base?.failure),
    summaryKind: incoming?.summaryKind || base?.summaryKind,
    renderKey: incoming?.renderKey || base?.renderKey,
    traceVersion: incoming?.traceVersion ?? base?.traceVersion ?? (trace ? 1 : undefined),
    traceCount: pickTraceCount(incoming?.traceCount, base?.traceCount, traceSummary?.traceCount),
    traceLoadedCount: pickLoadedTraceCount(incoming?.traceLoadedCount, base?.traceLoadedCount),
    toolCallCount: pickTraceCount(incoming?.toolCallCount, base?.toolCallCount, traceSummary?.toolCallCount),
    processCount: pickTraceCount(incoming?.processCount, base?.processCount, traceSummary?.processCount),
    nativeSource: incoming?.nativeSource || base?.nativeSource,
    contextUsage: incoming?.contextUsage || base?.contextUsage,
    endlessEvents,
    endlessContinueCount: hasEndlessMeta ? endlessContinueCount : undefined,
    endlessGroupId: incoming?.endlessGroupId || base?.endlessGroupId,
    tracePresentation,
    trace,
  };

  return Object.values(meta).some((value) => typeof value !== "undefined") ? meta : undefined;
}
