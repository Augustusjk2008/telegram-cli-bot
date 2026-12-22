import type { ChatEndlessEvent, ChatTraceEvent } from "../services/types";
import { toolCallView } from "./toolCallView";

export type CliTranscriptEntry = {
  id: string;
  seq: number;
  kind: "process" | "tool" | "event" | "error" | "cancelled" | "endless_error" | "endless_continue";
  label: string;
  summary: string;
  body?: string;
  collapsedByDefault: boolean;
  trace?: ChatTraceEvent;
  attempt?: number;
  createdAt?: string;
  /** The answer to this call, once `foldToolResults` has moved it into the call's row. */
  result?: CliTranscriptEntry;
};

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function asString(value: unknown) {
  return typeof value === "string" ? value : "";
}

function identifierText(value: unknown) {
  if (typeof value === "string" || typeof value === "number" || typeof value === "bigint") {
    return String(value).trim();
  }
  return "";
}

function stringifyValue(value: unknown) {
  if (typeof value === "string") return value;
  if (typeof value === "undefined" || value === null) return "";
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

/** True when the server sent a capped preview of this event's summary or payload. */
export function isTraceContentTruncated(trace: ChatTraceEvent) {
  return typeof trace.payloadChars === "number" || typeof trace.summaryChars === "number";
}

function payloadText(trace: ChatTraceEvent) {
  const payload = asRecord(trace.payload);
  const wrappedPayloadText = (
    stringifyValue(payload.arguments).trim()
    || stringifyValue(payload.raw_arguments).trim()
    || stringifyValue(payload.output).trim()
    || stringifyValue(payload.content).trim()
  );
  const hasWrappedPayload = ["arguments", "raw_arguments", "output", "content"]
    .some((key) => Object.prototype.hasOwnProperty.call(payload, key));
  return wrappedPayloadText || (hasWrappedPayload ? "" : stringifyValue(trace.payload).trim());
}

function pickString(...values: Array<unknown>) {
  for (const value of values) {
    const text = asString(value).trim();
    if (text) {
      return text;
    }
  }
  return undefined;
}

function traceStableKey(trace: ChatTraceEvent) {
  const id = identifierText(trace.id);
  if (id) {
    return `id:${id}`;
  }
  if (typeof trace.ordinal === "number") {
    return `ordinal:${trace.ordinal}`;
  }
  if (typeof trace.sequence === "number") {
    return `sequence:${trace.sequence}`;
  }
  return "";
}

function stableSerialize(value: unknown, seen = new WeakSet<object>()): string {
  if (typeof value === "undefined") return "undefined";
  if (value === null) return "null";
  if (typeof value === "string") return JSON.stringify(value);
  if (typeof value === "number" || typeof value === "boolean" || typeof value === "bigint") {
    return String(value);
  }
  if (typeof value === "function" || typeof value === "symbol") {
    return String(value);
  }
  if (Array.isArray(value)) {
    return `[${value.map((item) => stableSerialize(item, seen)).join(",")}]`;
  }
  if (typeof value === "object") {
    if (seen.has(value)) return "[Circular]";
    seen.add(value);
    const record = value as Record<string, unknown>;
    const serialized = `{${Object.keys(record)
      .filter((key) => typeof record[key] !== "undefined")
      .sort()
      .map((key) => `${JSON.stringify(key)}:${stableSerialize(record[key], seen)}`)
      .join(",")}}`;
    seen.delete(value);
    return serialized;
  }
  return String(value);
}

export function traceEventFingerprint(trace: ChatTraceEvent) {
  return stableSerialize(trace);
}

export function traceEventsEquivalent(left: ChatTraceEvent, right: ChatTraceEvent) {
  return left === right || traceEventFingerprint(left) === traceEventFingerprint(right);
}

function traceCallKey(trace: ChatTraceEvent) {
  const callId = asString(trace.callId).trim();
  return callId ? `${trace.kind}:${callId}` : "";
}

function traceFallbackKey(trace: ChatTraceEvent) {
  const rawType = asString(trace.rawType).trim();
  const callId = asString(trace.callId).trim();
  const summary = asString(trace.summary).trim();
  if (!rawType && !callId && !summary) {
    return "";
  }
  return `${trace.kind}:${rawType}:${callId}:${summary}`;
}

function traceReconciliationKey(trace: ChatTraceEvent) {
  const kind = asString(trace.kind).trim();
  const rawType = asString(trace.rawType).trim();
  const callId = asString(trace.callId).trim();
  const summary = asString(trace.summary).trim().replace(/\s+/g, " ");
  if (!kind || (!rawType && !callId && !summary)) {
    return "";
  }
  return `${kind}:${rawType}:${callId}:${summary}`;
}

function traceRichness(trace: ChatTraceEvent) {
  // A capped preview still competes with its original size, so merging a preview
  // against another version of the event keeps choosing the richer one.
  const payloadLength = typeof trace.payloadChars === "number" ? trace.payloadChars : payloadText(trace).length;
  const summaryLength = typeof trace.summaryChars === "number" ? trace.summaryChars : trace.summary.trim().length;
  return (
    payloadLength * 10
    + summaryLength * 5
    + (pickString(trace.toolName, trace.title) ? 2 : 0)
    + (typeof trace.payload !== "undefined" ? 1 : 0)
  );
}

function shouldReplaceTraceEvent(current: ChatTraceEvent, incoming: ChatTraceEvent) {
  if (current.kind === incoming.kind && current.kind === "tool_result" && current.callId && current.callId === incoming.callId) {
    return true;
  }
  return traceRichness(incoming) >= traceRichness(current);
}

function mergeTraceEvent(current: ChatTraceEvent, incoming: ChatTraceEvent): ChatTraceEvent {
  const primary = shouldReplaceTraceEvent(current, incoming) ? incoming : current;
  const secondary = primary === incoming ? current : incoming;
  const merged: ChatTraceEvent = {
    kind: primary.kind || secondary.kind || "event",
    summary: primary.summary || secondary.summary || "",
  };
  const id = identifierText(current.id) || identifierText(incoming.id);
  const source = pickString(primary.source, secondary.source);
  const rawType = pickString(primary.rawType, secondary.rawType);
  const title = pickString(primary.title, secondary.title);
  const toolName = pickString(primary.toolName, secondary.toolName);
  const callId = pickString(primary.callId, secondary.callId);
  const createdAt = pickString(current.createdAt, incoming.createdAt);
  const payloadSource = typeof primary.payload !== "undefined" ? primary : secondary;
  const summarySource = primary.summary ? primary : secondary;
  const payload = payloadSource.payload;

  if (id) {
    merged.id = id;
  }
  if (typeof current.ordinal === "number" || typeof incoming.ordinal === "number") {
    merged.ordinal = typeof current.ordinal === "number" ? current.ordinal : incoming.ordinal;
  }
  if (typeof current.sequence === "number" || typeof incoming.sequence === "number") {
    merged.sequence = typeof current.sequence === "number" ? current.sequence : incoming.sequence;
  }
  if (createdAt) {
    merged.createdAt = createdAt;
  }
  if (source) {
    merged.source = source;
  }
  if (rawType) {
    merged.rawType = rawType;
  }
  if (title) {
    merged.title = title;
  }
  if (toolName) {
    merged.toolName = toolName;
  }
  if (callId) {
    merged.callId = callId;
  }
  if (typeof payload !== "undefined") {
    merged.payload = payload;
    if (typeof payloadSource.payloadChars === "number") {
      merged.payloadChars = payloadSource.payloadChars;
    }
  }
  if (merged.summary && typeof summarySource.summaryChars === "number") {
    merged.summaryChars = summarySource.summaryChars;
  }
  return merged;
}

function entryKind(trace: ChatTraceEvent): CliTranscriptEntry["kind"] {
  if (trace.kind === "commentary" || trace.kind === "reasoning" || trace.kind === "status") return "process";
  if (trace.kind === "tool_call") return "tool";
  if (trace.kind === "error") return "error";
  if (trace.kind === "cancelled") return "cancelled";
  return "event";
}

function entryLabel(kind: CliTranscriptEntry["kind"], trace: ChatTraceEvent) {
  if (kind === "process") return trace.kind === "reasoning" ? "思考" : "过程";
  if (kind === "tool") return trace.toolName || trace.title || "工具";
  if (kind === "error") return "错误";
  if (kind === "cancelled") return "已取消";
  return trace.kind === "tool_result" ? "工具结果" : "事件";
}

function traceOrder(trace: ChatTraceEvent, index: number) {
  if (typeof trace.ordinal === "number") return trace.ordinal;
  if (typeof trace.sequence === "number") return trace.sequence;
  return index + 1;
}

function normalizeTranscriptText(value: string) {
  return value
    .replace(/<thinking\b[^>]*>[\s\S]*?<\/thinking>/gi, "")
    .replace(/<thinking\b[^>]*>[\s\S]*$/gi, "")
    .replace(/<\/thinking>/gi, "")
    .replace(/\r\n/g, "\n")
    .replace(/[ \t]+\n/g, "\n")
    .trim();
}

export function isDuplicateFinalProcessTrace(trace: ChatTraceEvent, finalText: string) {
  const kind = String(trace.kind || "").trim();
  const normalizedFinalText = normalizeTranscriptText(finalText);
  if (!normalizedFinalText || (kind && kind !== "commentary" && kind !== "reasoning")) {
    return false;
  }
  return normalizeTranscriptText(trace.summary || "") === normalizedFinalText;
}

export function mergeChatTraceEvents(
  sources: Array<ChatTraceEvent[] | undefined>,
  options: {
    reconcileTraceSnapshots?: boolean;
  } = {},
): ChatTraceEvent[] | undefined {
  const merged: ChatTraceEvent[] = [];
  const stableIndexMap = new Map<string, number>();
  const callIndexMap = new Map<string, number>();
  const fallbackIndexMap = new Map<string, number>();
  for (const source of sources) {
    const reconciliationCandidates = new Map<string, number[]>();
    const semanticallyMatchedIndexes = new Set<number>();
    if (options.reconcileTraceSnapshots) {
      merged.forEach((event, index) => {
        const key = traceReconciliationKey(event);
        if (!key) {
          return;
        }
        const candidates = reconciliationCandidates.get(key) || [];
        candidates.push(index);
        reconciliationCandidates.set(key, candidates);
      });
    }
    for (const event of source || []) {
      const stableKey = traceStableKey(event);
      const callKey = traceCallKey(event);
      const fallbackKey = traceFallbackKey(event);
      let existingIndex = (
        (callKey ? callIndexMap.get(callKey) : undefined)
        ?? (stableKey ? stableIndexMap.get(stableKey) : undefined)
        ?? (fallbackKey ? fallbackIndexMap.get(fallbackKey) : undefined)
      );
      if (typeof existingIndex !== "number" && options.reconcileTraceSnapshots) {
        const reconciliationKey = traceReconciliationKey(event);
        const candidates = reconciliationKey ? reconciliationCandidates.get(reconciliationKey) || [] : [];
        existingIndex = candidates.find((index) => !semanticallyMatchedIndexes.has(index));
      }
      if (typeof existingIndex === "number") {
        semanticallyMatchedIndexes.add(existingIndex);
        merged[existingIndex] = mergeTraceEvent(merged[existingIndex], event);
        const nextStableKey = traceStableKey(merged[existingIndex]);
        const nextCallKey = traceCallKey(merged[existingIndex]);
        const nextFallbackKey = traceFallbackKey(merged[existingIndex]);
        if (nextStableKey) {
          stableIndexMap.set(nextStableKey, existingIndex);
        }
        if (nextCallKey) {
          callIndexMap.set(nextCallKey, existingIndex);
        }
        if (nextFallbackKey) {
          fallbackIndexMap.set(nextFallbackKey, existingIndex);
        }
        continue;
      }
      const nextIndex = merged.length;
      merged.push(event);
      if (stableKey) {
        stableIndexMap.set(stableKey, nextIndex);
      }
      if (callKey) {
        callIndexMap.set(callKey, nextIndex);
      }
      if (fallbackKey) {
        fallbackIndexMap.set(fallbackKey, nextIndex);
      }
    }
  }

  return merged.length > 0 ? merged : undefined;
}

type TraceKeyIndex = {
  stable: Map<string, number>;
  call: Map<string, number>;
  fallback: Map<string, number>;
  toolCallCount: number;
  processCount: number;
};

export type TraceSummaryCounts = {
  traceCount: number;
  toolCallCount: number;
  processCount: number;
};

/**
 * Lookup maps for a trace array whose events have no key in common, which is the form
 * `mergeChatTraceEvents` produces. `null` marks a trace with shared keys: callers fall back
 * to the full merge for it. An index moves to the array that `appendChatTraceEvent` returns.
 */
const traceKeyIndexes = new WeakMap<readonly ChatTraceEvent[], TraceKeyIndex | null>();

function traceEventKeys(event: ChatTraceEvent) {
  return {
    stable: traceStableKey(event),
    call: traceCallKey(event),
    fallback: traceFallbackKey(event),
  };
}

function countsAsToolCall(event: ChatTraceEvent) {
  return event.kind === "tool_call" ? 1 : 0;
}

function countsAsProcess(event: ChatTraceEvent) {
  return event.kind !== "tool_call" && event.kind !== "tool_result" ? 1 : 0;
}

/** Adds the keys of one event; false when another event already holds one of them. */
function addTraceKeys(index: TraceKeyIndex, event: ChatTraceEvent, position: number) {
  const keys = traceEventKeys(event);
  for (const [map, key] of [[index.stable, keys.stable], [index.call, keys.call], [index.fallback, keys.fallback]] as const) {
    if (!key) {
      continue;
    }
    const existing = map.get(key);
    if (typeof existing === "number" && existing !== position) {
      return false;
    }
    map.set(key, position);
  }
  return true;
}

function removeTraceKeys(index: TraceKeyIndex, event: ChatTraceEvent, position: number) {
  const keys = traceEventKeys(event);
  for (const [map, key] of [[index.stable, keys.stable], [index.call, keys.call], [index.fallback, keys.fallback]] as const) {
    if (key && map.get(key) === position) {
      map.delete(key);
    }
  }
}

function buildTraceKeyIndex(trace: readonly ChatTraceEvent[]): TraceKeyIndex | null {
  const index: TraceKeyIndex = {
    stable: new Map(),
    call: new Map(),
    fallback: new Map(),
    toolCallCount: 0,
    processCount: 0,
  };
  for (let position = 0; position < trace.length; position += 1) {
    const event = trace[position];
    if (!addTraceKeys(index, event, position)) {
      return null;
    }
    index.toolCallCount += countsAsToolCall(event);
    index.processCount += countsAsProcess(event);
  }
  return index;
}

function traceKeyIndexFor(trace: readonly ChatTraceEvent[]) {
  let index = traceKeyIndexes.get(trace);
  if (index === undefined) {
    index = buildTraceKeyIndex(trace);
    traceKeyIndexes.set(trace, index);
  }
  return index;
}

/** Counts of a trace already in merged form, read from its index; `null` when it still needs a merge. */
export function summarizeIndexedTrace(trace: readonly ChatTraceEvent[]): TraceSummaryCounts | null {
  const index = traceKeyIndexFor(trace);
  return index
    ? { traceCount: trace.length, toolCallCount: index.toolCallCount, processCount: index.processCount }
    : null;
}

export type AppendedTraceEvent = {
  trace: ChatTraceEvent[];
  /** Position of the added or merged event. */
  index: number;
  event: ChatTraceEvent;
  /** False when the event repeated what the trace already held; `trace` is then the input array. */
  changed: boolean;
};

/**
 * Adds one event the way `mergeChatTraceEvents([trace, [event]])` does, without merging the
 * whole trace again: the key maps of the input array are reused, so the cost does not grow with
 * the length of the trace. Unchanged events keep their identity. Returns `null` when the trace
 * holds events with a shared key; the caller then uses the full merge.
 */
export function appendChatTraceEvent(
  trace: readonly ChatTraceEvent[] | undefined,
  event: ChatTraceEvent,
): AppendedTraceEvent | null {
  const base = trace || [];
  const index = traceKeyIndexFor(base);
  if (!index) {
    return null;
  }
  const keys = traceEventKeys(event);
  const existing = (keys.call ? index.call.get(keys.call) : undefined)
    ?? (keys.stable ? index.stable.get(keys.stable) : undefined)
    ?? (keys.fallback ? index.fallback.get(keys.fallback) : undefined);
  if (typeof existing !== "number") {
    const next = base.slice();
    next.push(event);
    traceKeyIndexes.delete(base);
    addTraceKeys(index, event, next.length - 1);
    index.toolCallCount += countsAsToolCall(event);
    index.processCount += countsAsProcess(event);
    traceKeyIndexes.set(next, index);
    return { trace: next, index: next.length - 1, event, changed: true };
  }
  const current = base[existing];
  const merged = mergeTraceEvent(current, event);
  if (traceEventsEquivalent(current, merged)) {
    return { trace: base as ChatTraceEvent[], index: existing, event: current, changed: false };
  }
  const next = base.slice();
  next[existing] = merged;
  traceKeyIndexes.delete(base);
  removeTraceKeys(index, current, existing);
  index.toolCallCount += countsAsToolCall(merged) - countsAsToolCall(current);
  index.processCount += countsAsProcess(merged) - countsAsProcess(current);
  // A merged event whose new key belongs to another event leaves the trace for the full merge.
  traceKeyIndexes.set(next, addTraceKeys(index, merged, existing) ? index : null);
  return { trace: next, index: existing, event: merged, changed: true };
}

/** Body text shown when a collapsible entry (tool call, tool result, or reasoning) is expanded. */
export function traceEntryBody(trace: ChatTraceEvent) {
  if (trace.kind === "reasoning") {
    return trace.summary.trim() || asString(asRecord(trace.payload).text).trim() || undefined;
  }
  return entryKind(trace) === "tool" || trace.kind === "tool_result" ? payloadText(trace) : undefined;
}

/**
 * True when the text of an opened entry is a cut preview. A cut summary alone does not count:
 * the summary line is clipped to one line either way.
 */
export function isTraceBodyTruncated(trace: ChatTraceEvent) {
  if (trace.kind === "reasoning") {
    return typeof trace.summaryChars === "number" || (!trace.summary.trim() && typeof trace.payloadChars === "number");
  }
  return typeof trace.payloadChars === "number" && (trace.kind === "tool_call" || trace.kind === "tool_result");
}

function traceEntrySummary(trace: ChatTraceEvent) {
  return trace.summary || trace.title || trace.toolName || "";
}

/** Identifies the content of a capped event, so a loaded full version is reused only while it still applies. */
export function traceDetailKey(trace: ChatTraceEvent) {
  return [
    identifierText(trace.id),
    trace.kind,
    asString(trace.callId).trim(),
    typeof trace.payloadChars === "number" ? trace.payloadChars : "",
    typeof trace.summaryChars === "number" ? trace.summaryChars : "",
  ].join("|");
}

/**
 * Rebuilds entries that hold capped previews from the full trace, for output that
 * must be complete (copying a transcript). Entries without a match stay as they are.
 */
export function restoreTranscriptEntryDetails(
  entries: CliTranscriptEntry[],
  fullTrace: ChatTraceEvent[],
): CliTranscriptEntry[] {
  const byId = new Map<string, ChatTraceEvent>();
  const byCall = new Map<string, ChatTraceEvent>();
  for (const event of fullTrace) {
    const id = identifierText(event.id);
    const callKey = traceCallKey(event);
    if (id) byId.set(id, event);
    if (callKey) byCall.set(callKey, event);
  }
  return entries.map((entry) => {
    const trace = entry.trace;
    if (!trace || !isTraceContentTruncated(trace)) {
      return entry;
    }
    const full = byId.get(identifierText(trace.id)) || byCall.get(traceCallKey(trace));
    if (!full || isTraceContentTruncated(full)) {
      return entry;
    }
    return {
      ...entry,
      summary: traceEntrySummary(full) || entry.summary,
      body: traceEntryBody(full),
      trace: full,
    };
  });
}

function traceToEntry(trace: ChatTraceEvent, index: number, seq = traceOrder(trace, index)): CliTranscriptEntry {
  const kind = entryKind(trace);
  const body = traceEntryBody(trace);
  const summary = traceEntrySummary(trace);
  const collapsedByDefault = trace.kind === "reasoning" || !["process", "error", "cancelled"].includes(kind);
  return {
    id: trace.id || `${trace.kind || "trace"}-${seq}-${index}`,
    seq,
    kind,
    label: entryLabel(kind, trace),
    summary,
    body,
    collapsedByDefault,
    trace,
    ...(trace.createdAt ? { createdAt: trace.createdAt } : {}),
  };
}

function endlessEventToEntry(event: ChatEndlessEvent): CliTranscriptEntry {
  const kind = event.kind === "error" ? "endless_error" : "endless_continue";
  return {
    id: `endless-${event.sequence}-${kind}`,
    seq: event.sequence,
    kind,
    label: event.kind === "error" ? "错误" : "Continue",
    summary: event.text,
    collapsedByDefault: true,
    attempt: event.attempt,
    ...((event.createdAt || event.created_at) ? { createdAt: event.createdAt || event.created_at } : {}),
  };
}

const entryTimeCache = new WeakMap<CliTranscriptEntry, number | undefined>();

function transcriptEntryTime(entry: CliTranscriptEntry) {
  if (entryTimeCache.has(entry)) {
    return entryTimeCache.get(entry);
  }
  const value = Date.parse(String(entry.createdAt || ""));
  const time = Number.isNaN(value) ? undefined : value;
  entryTimeCache.set(entry, time);
  return time;
}

function sortTranscriptEntries(entries: CliTranscriptEntry[]) {
  const indexed = entries.map((entry, index) => ({
    entry,
    index,
    time: transcriptEntryTime(entry),
  }));
  if (!indexed.some((item) => typeof item.time === "number")) {
    return entries;
  }
  // Streamed events arrive in time order; skip the sort when nothing would move.
  let sorted = true;
  for (let index = 1; index < indexed.length; index += 1) {
    const previous = indexed[index - 1];
    const current = indexed[index];
    if ((previous.time ?? previous.entry.seq) > (current.time ?? current.entry.seq)) {
      sorted = false;
      break;
    }
  }
  if (sorted) {
    return entries;
  }
  return indexed
    .sort((left, right) => {
      const leftOrder = left.time ?? left.entry.seq;
      const rightOrder = right.time ?? right.entry.seq;
      return leftOrder - rightOrder || left.index - right.index;
    })
    .map((item) => item.entry);
}

// Entries are cached per event object, so an unchanged event keeps the same entry and the
// memoised transcript rows that receive it do not render again while a turn streams.
const traceEntryCache = new WeakMap<ChatTraceEvent, { index: number; entry: CliTranscriptEntry }>();
const endlessEntryCache = new WeakMap<ChatEndlessEvent, CliTranscriptEntry>();

function cachedTraceEntry(event: ChatTraceEvent, index: number) {
  const cached = traceEntryCache.get(event);
  if (cached && cached.index === index) {
    return cached.entry;
  }
  const entry = traceToEntry(event, index, index + 1);
  traceEntryCache.set(event, { index, entry });
  return entry;
}

function cachedEndlessEntry(event: ChatEndlessEvent) {
  let entry = endlessEntryCache.get(event);
  if (!entry) {
    entry = endlessEventToEntry(event);
    endlessEntryCache.set(event, entry);
  }
  return entry;
}

export function buildCliTranscriptEntries(input: {
  trace?: ChatTraceEvent[];
  endlessEvents?: ChatEndlessEvent[];
}): CliTranscriptEntry[] {
  // A trace without duplicate keys is already in merged form; merging it again would only copy it.
  const trace = input.trace && traceKeyIndexFor(input.trace)
    ? input.trace
    : mergeChatTraceEvents([input.trace]) || [];
  const entries: CliTranscriptEntry[] = [];
  for (let index = 0; index < trace.length; index += 1) {
    entries.push(cachedTraceEntry(trace[index], index));
  }
  for (const event of input.endlessEvents || []) {
    entries.push(cachedEndlessEntry(event));
  }
  return sortTranscriptEntries(entries);
}

const foldedEntries = new WeakMap<CliTranscriptEntry, CliTranscriptEntry>();

/**
 * Moves the answer to a command or a file change into the row of its call; other tools keep two
 * rows. This is for display only: copied text is built from the entries as they came.
 */
export function foldToolResults(entries: CliTranscriptEntry[]): CliTranscriptEntry[] {
  const answers = new Map<string, CliTranscriptEntry>();
  for (const entry of entries) {
    if (entry.trace?.kind === "tool_result" && entry.trace.callId) {
      answers.set(entry.trace.callId, entry);
    }
  }
  const moved = new Set<CliTranscriptEntry>();
  const rows = answers.size === 0 ? entries : entries.map((entry) => {
    const result = entry.trace?.callId && toolCallView(entry.trace) ? answers.get(entry.trace.callId) : undefined;
    if (!result) {
      return entry;
    }
    moved.add(result);
    // The same pair keeps the same row object, so memoised rows do not render again.
    let row = foldedEntries.get(entry);
    if (row?.result !== result) {
      row = { ...entry, result };
      foldedEntries.set(entry, row);
    }
    return row as CliTranscriptEntry;
  });
  return moved.size === 0 ? entries : rows.filter((entry) => !moved.has(entry));
}
