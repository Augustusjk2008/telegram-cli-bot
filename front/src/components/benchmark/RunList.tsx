import { ChartBarDecreasing, LoaderCircle, Pin, Play, Trash2 } from "lucide-react";
import { MAX_BENCHMARK_TARGETS, type BenchmarkRunSummary } from "../../services/benchmarks";
import { Bubble } from "./AnswerSheet";
import { BarcodeThumb } from "./Barcode";
import { cliName, letterOf, suiteName } from "./bank";
import type { Pick } from "./CompareView";
import { formatMoment, formatPoints, targetName } from "./format";
import { countTotals, isActive, markKinds, RUN_NAMES } from "./results";

type Props = {
  runs: BenchmarkRunSummary[];
  more: boolean;
  openRunId: string;
  picks: Pick[];
  /** May resume and delete runs. */
  canRun: boolean;
  /** The run that is being resumed. */
  resuming: string;
  onOpen: (runId: string) => void;
  onResume: (runId: string) => void;
  onRemove: (runId: string) => void;
  onPick: (picks: Pick[]) => void;
  onCompare: () => void;
  onMore: () => void;
};

/** Every run with its scores. Ticked targets, of any runs, can be put side by side. */
export function RunList({ runs, more, openRunId, picks, canRun, resuming, onOpen, onResume, onRemove, onPick, onCompare, onMore }: Props) {
  const picked = new Set(picks.map((pick) => pick.targetId));
  return (
    <>
      {runs.length ? (
        <ol className="bench-list" aria-label="评测记录">
          {runs.map((run) => {
            const totals = run.targets.map((target) => countTotals(target.counts));
            const open = totals.reduce((sum, item) => sum + item.open, 0);
            const all = totals.reduce((sum, item) => sum + item.open + item.graded + item.waiting + item.failed, 0);
            const waiting = totals.reduce((sum, item) => sum + item.waiting, 0);
            const onLadder = run.targets.some((target) => target.onLadder);
            return (
              <li key={run.id} data-open={run.id === openRunId || undefined}>
                <div className="bench-list-head">
                  <button type="button" className="bench-list-run" aria-current={run.id === openRunId || undefined} onClick={() => onOpen(run.id)}>
                    <b>{suiteName(run.suiteId)}</b>
                    <time dateTime={new Date(run.createdAt).toISOString()}>{formatMoment(run.createdAt)}</time>
                    {run.pinned ? <Pin className="h-3 w-3" role="img" aria-label="已固定" /> : null}
                    {onLadder ? <ChartBarDecreasing className="h-3.5 w-3.5" role="img" aria-label="已在天梯" /> : null}
                    {waiting && !open ? <span data-status="submitted">待评分 {waiting}</span> : run.status === "completed" ? null : (
                      <span data-status={run.status}>{isActive(run.status) ? `${all - open}/${all}` : RUN_NAMES[run.status]}</span>
                    )}
                  </button>
                  {canRun && run.resumable ? (
                    <button type="button" className="bench-list-act" title={`继续 ${run.resumable} 题`} disabled={Boolean(resuming)}
                      aria-label={`继续 ${suiteName(run.suiteId)}，${formatMoment(run.createdAt)}`} onClick={() => onResume(run.id)}>
                      {resuming === run.id ? <LoaderCircle className="h-3.5 w-3.5 animate-spin" aria-hidden="true" /> : <Play className="h-3.5 w-3.5" aria-hidden="true" />}
                    </button>
                  ) : null}
                  {/* A run that is pinned, on the ladder or under way has to be released or stopped first. */}
                  {!canRun || run.pinned || onLadder || isActive(run.status) ? null : (
                    <button type="button" className="bench-list-act" data-tone="danger" title="删除" aria-label={`删除 ${suiteName(run.suiteId)}，${formatMoment(run.createdAt)}`}
                      onClick={() => onRemove(run.id)}>
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  )}
                </div>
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
                    <b>{target.points === undefined ? `${totals[index].passed}/${totals[index].graded}` : formatPoints(target.points)}</b>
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
