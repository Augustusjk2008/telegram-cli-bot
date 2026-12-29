import { useState } from "react";
import type { BenchmarkRunSummary } from "../../services/benchmarks";
import { BarcodeThumb } from "./Barcode";
import { cliName, suiteName } from "./bank";
import { formatMoment, formatPoints, targetDetails, targetName } from "./format";
import { countTotals, isActive, markKinds, RUN_NAMES } from "./results";

type Target = BenchmarkRunSummary["targets"][number];
export type Candidate = { run: BenchmarkRunSummary; target: Target };

/** What could enter the ladder: every finished result of its suites that is not on it yet, newest first. */
export function candidatesOf(runs: BenchmarkRunSummary[], suites: { id: string }[], entered: Set<string>): Candidate[] {
  return runs.filter((run) => suites.some(({ id }) => id === run.suiteId) && !isActive(run.status))
    .flatMap((run) => run.targets.filter((target) => target.model && !entered.has(target.id)).map((target) => ({ run, target })));
}

type Props = {
  candidates: Candidate[];
  busy: boolean;
  onEnter: (targets: Target[]) => void;
  /** Missing while there is nothing else to see. */
  onCancel?: () => void;
  /** Missing once all runs are here. */
  onMore?: () => void;
};

/** The finished results next to each other, so that the reasonable ones can be ticked. */
export function LadderPicker({ candidates, busy, onEnter, onCancel, onMore }: Props) {
  const [ticked, setTicked] = useState<ReadonlySet<string>>(new Set());
  const chosen = candidates.filter(({ target }) => ticked.has(target.id)).map(({ target }) => target);

  function tick(id: string, on: boolean) {
    const next = new Set(ticked);
    if (on) next.add(id);
    else next.delete(id);
    setTicked(next);
  }
  return (
    <section className="bench-picker" aria-label="选择成绩">
      <ul>
        {candidates.map(({ run, target }) => {
          const totals = countTotals(target.counts);
          const details = targetDetails({ ...target, effort: null });
          return (
            <li key={target.id}>
              <label className="bench-rung">
                <input type="checkbox" checked={ticked.has(target.id)} disabled={busy}
                  aria-label={`${targetName(target)}，${suiteName(run.suiteId)}，${formatMoment(run.createdAt)}`}
                  onChange={(event) => tick(target.id, event.target.checked)} />
                <span className="bench-rung-name">
                  <span className="bench-target-model">{target.model}{target.effort ? <i> {target.effort}</i> : null}</span>
                  <span className="bench-target-notes">
                    <span>{suiteName(run.suiteId)}</span>
                    <time dateTime={new Date(run.createdAt).toISOString()}>{formatMoment(run.createdAt)}</time>
                    <span>{cliName(target.cliType)}</span>
                    {details ? <span>{details}</span> : null}
                    {run.status === "completed" ? null : <span className="bench-trouble">{RUN_NAMES[run.status]}</span>}
                    {totals.failed ? <span className="bench-trouble">{totals.failed} 题出错</span> : null}
                    {totals.waiting ? <span>{totals.waiting} 件待评分</span> : null}
                  </span>
                </span>
                <span className="bench-picker-lane">{target.results?.length ? <BarcodeThumb kinds={markKinds(target)} /> : null}</span>
                <span className="bench-picker-count">
                  {target.points === undefined ? <><b>{totals.passed}</b>/{totals.graded}</> : <><b>{formatPoints(target.points)}</b> 分</>}
                </span>
              </label>
            </li>
          );
        })}
      </ul>
      <footer>
        {onMore ? <button type="button" className="bench-key" onClick={onMore}>更早的记录</button> : null}
        {onCancel ? <button type="button" className="bench-key" disabled={busy} onClick={onCancel}>取消</button> : null}
        <button type="button" className="bench-key bench-key--main" disabled={busy || !chosen.length} onClick={() => onEnter(chosen)}>
          加入天梯{chosen.length ? ` ${chosen.length} 项` : ""}
        </button>
      </footer>
    </section>
  );
}
