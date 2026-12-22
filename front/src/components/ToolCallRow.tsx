import { createContext, memo, useContext, useMemo, useState, type ReactNode } from "react";
import { FilePen, LoaderCircle, SquareTerminal } from "lucide-react";
import type { ChatTraceEvent } from "../services/types";
import { ansiSegments } from "../utils/ansiText";
import { traceEntryBody, type CliTranscriptEntry } from "../utils/cliTranscript";
import {
  editNotice,
  splitPath,
  toolCallHeadline,
  toolCallView,
  toolOutcome,
  type CommandView,
  type EditView,
  type FileChange,
  type ToolOutcome,
} from "../utils/toolCallView";
import { TraceEventBody, TraceEventDetailError, useTraceEventDetail } from "./TraceEventDetail";
import "./ToolCallRow.css";

/** True while the turn that a transcript belongs to is still running. */
export const TranscriptStreamingContext = createContext(false);

type Status = { tone: "failed" | "idle" | "running" | "success"; text: string };

function commandStatus(outcome: ToolOutcome | undefined, streaming: boolean): Status {
  if (!outcome) return streaming ? { tone: "running", text: "运行中" } : { tone: "idle", text: "" };
  if (outcome.failed) return { tone: "failed", text: outcome.exitCode ? `退出码 ${outcome.exitCode}` : "失败" };
  return outcome.stillRunning ? { tone: "running", text: "仍在运行" } : { tone: "success", text: "" };
}

function editStatus(outcome: ToolOutcome | undefined): Status {
  if (!outcome) return { tone: "idle", text: "" };
  return editNotice(outcome)?.failed ? { tone: "failed", text: "失败" } : { tone: "success", text: "" };
}

const ACTION_LABELS: Record<FileChange["action"], string> = { add: "新建", delete: "删除", update: "", write: "写入" };

function actionLabel(file: FileChange) {
  return file.movedTo ? "移动" : ACTION_LABELS[file.action];
}

function ChangeCounts({ files }: { files: FileChange[] }) {
  const added = files.reduce((sum, file) => sum + file.added, 0);
  const removed = files.reduce((sum, file) => sum + file.removed, 0);
  return (
    <span className="shrink-0 tabular-nums">
      {added > 0 ? <span className="text-[var(--feedback-success-text-strong)]">+{added}</span> : null}
      {added > 0 && removed > 0 ? " " : null}
      {removed > 0 ? <span className="text-[var(--feedback-error-text-strong)]">-{removed}</span> : null}
    </span>
  );
}

/** The closed row: the command itself, or which file changed and by how much. */
function Headline({ view, status, cut }: { view: CommandView | EditView; status: Status; cut: boolean }) {
  const Icon = view.kind === "command" ? SquareTerminal : FilePen;
  const [file] = view.kind === "edit" ? view.files : [];
  const single = view.kind === "edit" && view.files.length === 1;
  const mark = status.tone === "failed" || (view.kind === "command" && status.tone === "running") ? status.text : "";
  return (
    <>
      <Icon
        aria-hidden="true"
        className={`mr-1.5 inline h-3.5 w-3.5 align-[-0.125em] ${status.tone === "failed" ? "text-[var(--feedback-error-text-strong)]" : ""}`}
      />
      {mark ? (
        <span className={`mr-2 text-xs ${status.tone === "failed" ? "text-[var(--feedback-error-text-strong)]" : "text-[var(--accent)]"}`}>
          {mark}
        </span>
      ) : null}
      {view.kind === "command" ? (
        <span className="font-mono text-[0.8125rem] text-[var(--text)]">{toolCallHeadline(view)}</span>
      ) : (
        <>
          <span className="font-medium text-[var(--text)]">
            {single ? splitPath(file.path).name : `${view.files.length} 个文件`}
          </span>
          <span className="ml-2 space-x-2 text-xs">
            {single && actionLabel(file) ? <span>{actionLabel(file)}</span> : null}
            {cut ? null : <ChangeCounts files={view.files} />}
            <span>{single ? splitPath(file.path).folder : toolCallHeadline(view)}</span>
          </span>
        </>
      )}
    </>
  );
}

function Loading({ children }: { children: ReactNode }) {
  return (
    <div className="tool-card-muted flex items-center gap-2 px-2.5 py-1.5">
      <LoaderCircle className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
      <span>{children}</span>
    </div>
  );
}

function TerminalBody({ view, outcome, running, pending }: {
  view: CommandView;
  outcome: ToolOutcome | undefined;
  running: boolean;
  pending: boolean;
}) {
  const text = outcome?.text ?? "";
  // A cut JSON answer cannot be read yet, and its source is not what the command printed.
  const unreadable = pending && /^\s*[[{]/.test(text);
  const segments = useMemo(() => unreadable ? [] : ansiSegments(text), [text, unreadable]);
  return (
    <>
      {view.commands.length > 0 ? (
        <div className="tool-terminal-command">
          {view.commands.map((command, index) => (
            <div key={index} className="flex">
              {view.script ? null : <span aria-hidden="true" className="tool-terminal-prompt">$</span>}
              <pre>{command}</pre>
            </div>
          ))}
        </div>
      ) : null}
      {segments.length > 0 ? (
        <pre className="tool-terminal-output">
          {segments.map((segment, index) => segment.color || segment.bold || segment.dim ? (
            <span
              key={index}
              style={{ color: segment.color, fontWeight: segment.bold ? 700 : undefined, opacity: segment.dim ? 0.7 : undefined }}
            >
              {segment.text}
            </span>
          ) : segment.text)}
        </pre>
      ) : unreadable ? (
        <Loading>正在加载输出…</Loading>
      ) : running ? (
        <div className="tool-terminal-output"><span aria-hidden="true" className="tool-terminal-cursor" /></div>
      ) : outcome ? (
        <pre className="tool-terminal-output tool-card-muted">无输出</pre>
      ) : null}
    </>
  );
}

function FileTitle({ file, cut }: { file: FileChange; cut: boolean }) {
  const { folder, name } = splitPath(file.path);
  return (
    <>
      <span className="flex min-w-0 flex-1 text-xs" title={file.movedTo ? `${file.path} → ${file.movedTo}` : file.path}>
        <span className="truncate">{folder}</span>
        <span className="shrink-0 font-medium text-[var(--text)]">{name}</span>
        {file.movedTo ? <span className="truncate">&nbsp;→ {file.movedTo}</span> : null}
      </span>
      {actionLabel(file) ? <span className="shrink-0">{actionLabel(file)}</span> : null}
      {cut ? null : <ChangeCounts files={[file]} />}
    </>
  );
}

function DiffBody({ view, outcome }: { view: EditView; outcome: ToolOutcome | undefined }) {
  const notice = outcome ? editNotice(outcome) : null;
  return (
    <>
      <div className="tool-diff-body">
        {view.files.map((file, fileIndex) => (
          <section key={fileIndex} aria-label={file.path}>
            {view.files.length > 1 ? <div className="tool-card-bar"><FileTitle file={file} cut={false} /></div> : null}
            {file.runs.map((run, index) => (
              <pre key={index} className="tool-diff-run" data-kind={run.kind}>{run.text}</pre>
            ))}
          </section>
        ))}
      </div>
      {notice?.text ? (
        <pre className="tool-diff-notice" data-tone={notice.failed ? "failed" : undefined}>{notice.text}</pre>
      ) : null}
    </>
  );
}

function SourceText({ label, trace }: { label: string; trace: ChatTraceEvent }) {
  const body = useMemo(() => traceEntryBody(trace), [trace]);
  return body ? (
    <>
      <pre className="tool-card-muted">{label}</pre>
      <pre>{body}</pre>
    </>
  ) : null;
}

/** A command or a file change, together with its answer. */
export const ToolCallRow = memo(function ToolCallRow({ entry, trace, rowClassName }: {
  entry: CliTranscriptEntry;
  trace: ChatTraceEvent;
  rowClassName: string;
}) {
  const [open, setOpen] = useState(!entry.collapsedByDefault);
  const [showSource, setShowSource] = useState(false);
  const streaming = useContext(TranscriptStreamingContext);
  const call = useTraceEventDetail(trace, open);
  const view = toolCallView(call.trace ?? trace) ?? toolCallView(trace);
  const answer = entry.result?.trace;
  // The routine confirmation of an edit is not shown, so its full text is only read for the source.
  const needsAnswer = view?.kind === "command" || Boolean(answer && editNotice(toolOutcome(answer)));
  const result = useTraceEventDetail(answer, open && (showSource || needsAnswer));
  const outcome = result.trace ? toolOutcome(result.trace) : undefined;
  if (!view) {
    return null;
  }
  const status = view.kind === "command" ? commandStatus(outcome, streaming) : editStatus(outcome);
  const cutEdit = view.kind === "edit" && call.cut;

  return (
    <details
      data-transcript-entry-id={entry.id}
      className={rowClassName}
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary
        data-chat-scroll-lock-on-expand="true"
        className="cursor-pointer truncate text-[var(--muted)] marker:text-[var(--muted)]"
      >
        {/* The card below repeats what the closed row says, so an open row only names the tool. */}
        {open ? <span className="font-medium text-[var(--text)]">{entry.label}</span> : (
          <Headline view={view} status={status} cut={call.cut} />
        )}
      </summary>
      {open ? (
        <>
          <div className="tool-card" data-kind={view.kind} data-testid="tool-call-card">
            <div className="tool-card-bar">
              {view.kind === "command" ? (
                <>
                  <span aria-hidden="true" className="tool-terminal-dot" data-tone={status.tone} />
                  <span className="min-w-0 flex-1 truncate">
                    {view.description || view.cwd || (view.script ? "脚本" : "终端")}
                  </span>
                </>
              ) : view.files.length === 1 ? (
                <FileTitle file={view.files[0]} cut={cutEdit} />
              ) : (
                <>
                  <span className="min-w-0 flex-1 truncate text-xs font-medium">{view.files.length} 个文件</span>
                  {cutEdit ? null : <ChangeCounts files={view.files} />}
                </>
              )}
              {outcome?.seconds && outcome.seconds >= 0.1 ? (
                <span className="shrink-0 tabular-nums">{outcome.seconds.toFixed(1)} 秒</span>
              ) : null}
              {status.text ? <span className="shrink-0" data-tone={status.tone}>{status.text}</span> : null}
              <button
                type="button"
                aria-pressed={showSource}
                title="查看工具收到和返回的原始内容"
                onClick={() => setShowSource((value) => !value)}
                className="tool-card-source-toggle rounded-md"
              >
                <span className="text-[11px]">原文</span>
              </button>
            </div>
            {showSource ? (
              <div className="tool-card-source">
                <SourceText label="调用" trace={call.trace ?? trace} />
                {result.trace ? <SourceText label="结果" trace={result.trace} /> : null}
              </div>
            ) : view.kind === "command" ? (
              <TerminalBody view={view} outcome={outcome} running={streaming && !answer} pending={result.pending} />
            ) : call.pending ? (
              <Loading>正在加载完整改动…</Loading>
            ) : cutEdit ? null : (
              <DiffBody view={view} outcome={outcome} />
            )}
          </div>
          {/* A diff is never drawn from a cut preview: it would show half a change as the whole one. */}
          {cutEdit && !call.pending && !showSource ? <TraceEventBody body={entry.body} /> : null}
          {call.failed || result.failed ? (
            <TraceEventDetailError
              onRetry={() => {
                call.retry();
                result.retry();
              }}
            />
          ) : null}
        </>
      ) : null}
    </details>
  );
});
