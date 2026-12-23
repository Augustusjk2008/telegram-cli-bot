import { useMemo } from "react";
import type { WorkStep } from "../chat/workSteps";
import { ChatMarkdownMessage } from "../components/ChatMarkdownMessage";
import { ToolCallRow } from "../components/ToolCallRow";
import { TraceEventBody, TraceEventDetailContext, TraceEventDetailError, useTraceEventDetail, type TraceEventDetailLoader } from "../components/TraceEventDetail";
import type { ChatTraceEvent } from "../services/types";
import { buildCliTranscriptEntries, foldToolResults, traceEntryBody } from "../utils/cliTranscript";
import { toolCallView } from "../utils/toolCallView";

function EventText({ title, trace }: { title: string; trace: ChatTraceEvent }) {
  const detail = useTraceEventDetail(trace, true);
  const body = traceEntryBody(detail.trace ?? trace) || trace.summary;
  return body?.trim() ? (
    <section>
      <h4>{title}</h4>
      <TraceEventBody body={body} />
      {detail.failed ? <TraceEventDetailError onRetry={detail.retry} /> : null}
    </section>
  ) : null;
}

/** What one step did: the diff, the command with its output, or the call and its answer. */
export function StepDetail({ step, load }: { step: WorkStep; load: TraceEventDetailLoader }) {
  const { call, result } = step;
  const entries = useMemo(
    () => foldToolResults(buildCliTranscriptEntries({ trace: result ? [call, result] : [call] })),
    [call, result],
  );
  if (step.kind === "say") return <ChatMarkdownMessage content={step.headline} className="chat-final-answer-compact" />;
  const [entry] = entries;
  return (
    <TraceEventDetailContext.Provider value={load}>
      {entry?.trace && toolCallView(entry.trace) ? (
        <ToolCallRow entry={{ ...entry, collapsedByDefault: false }} trace={entry.trace} rowClassName="house-step-card" />
      ) : (
        <>
          <EventText title="调用" trace={call} />
          {result ? <EventText title="结果" trace={result} /> : <p>还没有返回结果。</p>}
        </>
      )}
    </TraceEventDetailContext.Provider>
  );
}
