import { Check, LoaderCircle, Minus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { BenchmarkAnswer } from "../../services/benchmarks";
import type { WebBotClient } from "../../services/webBotClient";
import { getErrorMessage } from "../../utils/errorMessage";
import { formatCostAmount } from "../admin/costStatsModel";
import { Bubble } from "./AnswerSheet";
import { checkName, letterOf, reasonName } from "./bank";
import { formatDuration, formatTokens, targetName } from "./format";
import { isGraded, RESULT_NAMES, type Column } from "./results";

type Props = {
  client: WebBotClient;
  title: string;
  columns: Column[];
  row: string;
  column: number;
  onColumn: (column: number) => void;
  onClose: () => void;
};

/** One question: what was asked, what each target answered and how that was graded. */
export function AnswerPanel({ client, title, columns, row, column, onColumn, onClose }: Props) {
  const [repetition, setRepetition] = useState(0);
  const [answer, setAnswer] = useState<BenchmarkAnswer | null>(null);
  const [error, setError] = useState("");
  const panelRef = useRef<HTMLElement>(null);
  const results = columns[column].marks.get(row)?.results || [];
  const result = results[Math.min(repetition, results.length - 1)];

  useEffect(() => {
    const previous = document.activeElement;
    panelRef.current?.focus();
    return () => { if (previous instanceof HTMLElement && previous.isConnected) previous.focus(); };
  }, []);

  // A question that is still being answered is read again once its result is there.
  const { id, status } = result || {};
  useEffect(() => {
    if (!id) return;
    let current = true;
    setError("");
    client.benchmarks.answer(id).then(
      (next) => { if (current) setAnswer(next); },
      (err) => { if (current) setError(getErrorMessage(err, "加载答题记录失败")); },
    );
    return () => { current = false; };
  }, [client, id, status]);

  const shown = answer && answer.id === id ? answer : null;
  return (
    <aside
      ref={panelRef}
      className="bench-panel"
      role="region"
      aria-label={title}
      tabIndex={-1}
      onKeyDown={(event) => { if (event.key === "Escape") { event.stopPropagation(); onClose(); } }}
    >
      <header>
        <h2>{title}</h2>
        <button type="button" className="orbit-btn orbit-btn--ghost orbit-btn--icon" aria-label="关闭答题记录" onClick={onClose}>
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </header>
      {columns.length > 1 ? (
        <div className="bench-panel-targets" role="group" aria-label="评测对象">
          {columns.map((item, index) => {
            const mark = item.marks.get(row);
            return (
              <button
                key={item.key}
                type="button"
                className="bench-hit"
                disabled={!mark}
                aria-label={`${letterOf(index)} · ${targetName(item.target)}`}
                title={targetName(item.target)}
                aria-pressed={index === column}
                onClick={() => onColumn(index)}
              >
                <Bubble letter={letterOf(index)} kind={mark?.kind || "skipped"} credit={mark?.credit} />
              </button>
            );
          })}
        </div>
      ) : null}
      <p className="bench-panel-target">{targetName(columns[column].target)}</p>
      {results.length > 1 ? (
        <div className="orbit-segmented bench-segmented" role="group" aria-label="重复">
          {results.map((item, index) => (
            <button key={item.id} type="button" aria-pressed={item === result} onClick={() => setRepetition(index)}>
              第 {item.repetition} 次
            </button>
          ))}
        </div>
      ) : null}
      {result ? (
        <dl className="bench-facts">
          <div data-tone={result.status === "passed" ? "good" : isGraded(result) ? undefined : "muted"}>
            <dt>结果</dt>
            <dd>{RESULT_NAMES[result.status]}{result.score !== null ? ` ${Math.round(result.score)}/${result.maxScore}` : ""}</dd>
          </div>
          <div><dt>耗时</dt><dd>{formatDuration(result.durationMs)}</dd></div>
          <div><dt>输入 / 输出 tokens</dt><dd>{shown ? formatTokens(shown.inputTokens) : "—"} / {formatTokens(result.outputTokens)}</dd></div>
          {result.costAmount && result.costCurrency ? (
            <div><dt>费用</dt><dd>{formatCostAmount(Number(result.costAmount), result.costCurrency)}</dd></div>
          ) : null}
          {shown?.identityMismatch ? <div data-tone="warn"><dt>实际作答的模型</dt><dd>{shown.attempt?.reportedModel || "未知"}</dd></div> : null}
          {shown?.attempt?.toolCount ? <div data-tone="warn"><dt>工具调用</dt><dd>{shown.attempt.toolCount}</dd></div> : null}
        </dl>
      ) : null}
      {error ? <p className="bench-note" data-tone="danger" role="alert">{error}</p> : null}
      {!shown && !error && result ? (
        <p className="bench-wait" role="status"><LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" />正在加载</p>
      ) : null}
      {shown ? <AnswerBody answer={shown} /> : null}
    </aside>
  );
}

function AnswerBody({ answer }: { answer: BenchmarkAnswer }) {
  const { question, checks } = answer;
  const reason = answer.reason || answer.errorCode;
  const finished = answer.status !== "queued" && answer.status !== "running" && answer.status !== "unsupported";
  return (
    <>
      {reason ? <p className="bench-note" data-tone={isGraded(answer) ? "warning" : "danger"}>{reasonName(reason)}</p> : null}
      {checks && Object.keys(checks).length > 1 ? (
        <ul className="bench-checks" aria-label="判分项">
          {Object.entries(checks).map(([name, passed]) => {
            // Null is a fact that the model did not answer.
            const [Icon, verdict] = passed === null ? [Minus, "未作答"] as const : passed ? [Check, "正确"] as const : [X, "错误"] as const;
            return <li key={name} data-passed={String(passed)}><Icon aria-hidden="true" />{checkName(name)}<span className="sr-only">{verdict}</span></li>;
          })}
        </ul>
      ) : null}
      {finished ? (
        <section>
          <h3>回答{answer.attempt?.outputTruncated ? "（不完整）" : ""}</h3>
          <pre>{answer.answer ?? "没有保存的回答"}</pre>
        </section>
      ) : null}
      {question?.expected ? <section><h3>参考答案</h3><pre>{question.expected}</pre></section> : null}
      <section>
        <h3>题目</h3>
        {question?.images.map((image, index) => <img key={index} src={image} alt={`题目图片 ${index + 1}`} />)}
        <pre>{question ? question.prompt : "当前版本的题库中没有这道题"}</pre>
      </section>
    </>
  );
}
