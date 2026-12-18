import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { CliTranscript } from "../components/CliTranscript";
import type { ChatEndlessEvent, ChatTraceEvent } from "../services/types";
import { mergeMessageMeta, summarizeTrace } from "../utils/chatMessageMeta";
import {
  appendChatTraceEvent,
  buildCliTranscriptEntries,
  mergeChatTraceEvents,
  traceEventFingerprint,
} from "../utils/cliTranscript";

function toolCall(index: number, extra: Partial<ChatTraceEvent> = {}): ChatTraceEvent {
  return {
    id: `call-event-${index}`,
    ordinal: index,
    kind: "tool_call",
    toolName: "shell",
    callId: `call-${index}`,
    summary: `run step ${index}`,
    payload: { arguments: { cmd: `echo ${index}` } },
    ...extra,
  };
}

function toolResult(index: number, output: string, extra: Partial<ChatTraceEvent> = {}): ChatTraceEvent {
  return {
    kind: "tool_result",
    callId: `call-${index}`,
    summary: `result ${index}`,
    payload: { output },
    ...extra,
  };
}

function commentary(index: number, summary = `thinking ${index}`): ChatTraceEvent {
  return { id: `note-${index}`, kind: "commentary", summary };
}

/** What the stream used to do for every event: merge the whole trace again. */
function fullMergeFold(events: ChatTraceEvent[]) {
  let trace: ChatTraceEvent[] = [];
  for (const event of events) {
    trace = mergeChatTraceEvents([trace, [event]]) || [];
  }
  return trace;
}

describe("incremental trace append", () => {
  it("adds a new event without copying earlier events and drops an exact repeat", () => {
    const first = toolCall(1);
    const second = commentary(2);
    const one = appendChatTraceEvent(undefined, first)!;
    const two = appendChatTraceEvent(one.trace, second)!;
    expect(two.changed).toBe(true);
    expect(two.index).toBe(1);
    expect(two.trace).not.toBe(one.trace);
    expect(two.trace[0]).toBe(first);
    expect(two.trace[1]).toBe(second);

    const repeat = appendChatTraceEvent(two.trace, { ...second })!;
    expect(repeat.changed).toBe(false);
    expect(repeat.trace).toBe(two.trace);
    expect(repeat.event).toBe(second);
  });

  it("merges by call id, row id, ordinal and fallback key like the full merge", () => {
    const events: ChatTraceEvent[] = [
      toolCall(1),
      toolResult(1, "partial"),
      toolResult(1, "partial output that grew"),
      commentary(2),
      { id: "note-2", kind: "commentary", summary: "thinking 2, revised" },
      { ordinal: 9, kind: "status", summary: "indexing" },
      { ordinal: 9, kind: "status", summary: "indexing done" },
      { kind: "event", rawType: "file.edited", summary: "a.ts" },
      { kind: "event", rawType: "file.edited", summary: "a.ts", payload: { path: "a.ts" } },
      toolCall(3),
    ];
    let trace: ChatTraceEvent[] = [];
    for (const event of events) {
      const appended = appendChatTraceEvent(trace, event);
      expect(appended).not.toBeNull();
      trace = appended!.trace;
    }
    const expected = fullMergeFold(events);
    expect(trace.map(traceEventFingerprint)).toEqual(expected.map(traceEventFingerprint));
    expect(trace).toHaveLength(6);
  });

  it("keeps the message meta of a streamed append equal to the full merge", () => {
    const events: ChatTraceEvent[] = [];
    for (let index = 0; index < 60; index += 1) {
      events.push(toolCall(index), toolResult(index, `out ${index}`), commentary(index));
      if (index % 7 === 0) {
        events.push(toolResult(index, `out ${index} with more`));
      }
    }
    let incremental = mergeMessageMeta(undefined, { contextUsage: undefined, completionState: "streaming" });
    for (const event of events) {
      incremental = mergeMessageMeta(incremental, { trace: [event], traceVersion: 1 });
    }
    const expected = fullMergeFold(events);
    expect(incremental?.trace?.map(traceEventFingerprint)).toEqual(expected.map(traceEventFingerprint));
    const summary = summarizeTrace(expected);
    expect(incremental?.traceCount).toBe(summary.traceCount);
    expect(incremental?.toolCallCount).toBe(summary.toolCallCount);
    expect(incremental?.processCount).toBe(summary.processCount);
  });

  it("falls back to the full merge for a trace whose events share a key", () => {
    const shared: ChatTraceEvent[] = [toolCall(1), toolCall(1, { id: "other", summary: "again" })];
    expect(appendChatTraceEvent(shared, commentary(3))).toBeNull();
    const meta = mergeMessageMeta({ trace: shared }, { trace: [commentary(3)], traceVersion: 1 });
    expect(meta?.trace).toHaveLength(2);
    expect(meta?.traceCount).toBe(2);
  });

  it("keeps trace and endless lists unchanged when meta without a trace is merged", () => {
    const trace = [toolCall(1), commentary(2)];
    const endlessEvents: ChatEndlessEvent[] = [{ kind: "error", sequence: 1, attempt: 1, text: "rate limited" }];
    const meta = mergeMessageMeta({ trace, endlessEvents }, { completionState: "streaming" });
    expect(meta?.trace).toBe(trace);
    expect(meta?.endlessEvents).toBe(endlessEvents);
  });
});

describe("transcript entries across appends", () => {
  it("reuses the entry object of every unchanged event", () => {
    let trace: ChatTraceEvent[] = [];
    for (let index = 0; index < 5; index += 1) {
      trace = appendChatTraceEvent(trace, toolCall(index))!.trace;
    }
    const before = buildCliTranscriptEntries({ trace });
    trace = appendChatTraceEvent(trace, toolResult(4, "done"))!.trace;
    trace = appendChatTraceEvent(trace, commentary(9))!.trace;
    const after = buildCliTranscriptEntries({ trace });
    // A result has its own call key, so both events are added after the five calls.
    expect(after).toHaveLength(7);
    after.slice(0, 5).forEach((entry, index) => expect(entry).toBe(before[index]));
  });

  it("keeps an opened row open while later events stream in", () => {
    let trace: ChatTraceEvent[] = [commentary(0, "start")];
    for (let index = 1; index <= 90; index += 1) {
      trace = appendChatTraceEvent(trace, toolCall(index))!.trace;
      trace = appendChatTraceEvent(trace, commentary(index, `step ${index} done`))!.trace;
    }
    const renderTranscript = () => (
      <CliTranscript entries={buildCliTranscriptEntries({ trace })} resultText="" state="streaming" />
    );
    const { rerender } = render(renderTranscript());
    const firstTool = screen.getByText("run step 1").closest("details")!;
    firstTool.open = true;
    fireEvent(firstTool, new Event("toggle"));
    expect(screen.getByText(/"cmd": "echo 1"/)).toBeInTheDocument();

    trace = appendChatTraceEvent(trace, toolCall(91))!.trace;
    rerender(renderTranscript());
    expect(screen.getByText("run step 91")).toBeInTheDocument();
    expect(screen.getByText("run step 1").closest("details")).toBe(firstTool);
    expect(firstTool.open).toBe(true);
  });
});
