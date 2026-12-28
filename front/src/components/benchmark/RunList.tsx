import { Pin } from "lucide-react";
import { MAX_BENCHMARK_TARGETS, type BenchmarkRunSummary } from "../../services/benchmarks";
import { Bubble } from "./AnswerSheet";
import { BarcodeThumb } from "./Barcode";
import { cliName, letterOf, suiteName } from "./bank";
import type { Pick } from "./CompareView";
import { formatMoment, targetName } from "./format";
import { countTotals, isActive, markKinds, RUN_NAMES } from "./results";

type Props = {
  runs: BenchmarkRunSummary[];
  more: boolean;
  openRunId: string;
  picks: Pick[];
  onOpen: (runId: string) => void;
  onPick: (picks: Pick[]) => void;
  onCompare: () => void;
  onMore: () => void;
};

/** Every run with its scores. Ticked targets, of any runs, can be put side by side. */
export function RunList({ runs, more, openRunId, picks, onOpen, onPick, onCompare, onMore }: Props) {
  const picked = new Set(picks.map((pick) => pick.targetId));
  return (
    <>
      {runs.length ? (
        <ol className="bench-list" aria-label="评测记录">
          {runs.map((run) => {
            const totals = run.targets.map((target) => countTotals(target.counts));
            const open = totals.reduce((sum, item) => sum + item.open, 0);
            const all = totals.reduce((sum, item) => sum + item.open + item.graded + item.failed, 0);
            return (
              <li key={run.id} data-open={run.id === openRunId || undefined}>
                <button type="button" className="bench-list-run" aria-current={run.id === openRunId || undefined} onClick={() => onOpen(run.id)}>
                  <b>{suiteName(run.suiteId)}</b>
                  <time dateTime={new Date(run.createdAt).toISOString()}>{formatMoment(run.createdAt)}</time>
                  {run.pinned ? <Pin className="h-3 w-3" role="img" aria-label="已固定" /> : null}
                  {run.status === "completed" ? null : (
                    <span data-status={run.status}>{isActive(run.status) ? `${all - open}/${all}` : RUN_NAMES[run.status]}</span>
                  )}
                </button>
                {run.targets.map((target, index) => (
                  <label key={target.id} className="bench-list-target" title={targetName(target)}>
                    <input
                      type="checkbox"
                      aria-label={`对比 ${targetName(target)}，${formatMoment(run.createdAt)}`}
                      checked={picked.has(target.id)}
                      disabled={!picked.has(target.id) && picks.length >= MAX_BENCHMARK_TARGETS}
                      onChange={(event) => onPick(event.target.checked
                        ? [...picks, { runId: run.id, targetId: target.id }]
                        : picks.filter((pick) => pick.targetId !== target.id))}
                    />
                    <Bubble letter={letterOf(index)} kind="queued" />
                    <span>{target.model || cliName(target.cliType)}<small>{target.effort}</small></span>
                    <b>{totals[index].passed}/{totals[index].graded}</b>
                    {target.results?.length ? <BarcodeThumb kinds={markKinds(target)} /> : null}
                  </label>
                ))}
              </li>
            );
          })}
        </ol>
      ) : <p className="bench-empty">暂无记录</p>}
      {more ? <button type="button" className="orbit-btn orbit-btn--ghost bench-more" onClick={onMore}>更早的记录</button> : null}
      {picks.length ? (
        <div className="bench-list-compare">
          <button type="button" className="orbit-btn orbit-btn--ghost" onClick={() => onPick([])}>清除</button>
          <button type="button" className="orbit-btn orbit-btn--primary" disabled={picks.length < 2} onClick={onCompare}>对比 {picks.length} 项</button>
        </div>
      ) : null}
    </>
  );
}
