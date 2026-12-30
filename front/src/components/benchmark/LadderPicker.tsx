import { useState } from "react";
import type { BenchmarkRunSummary } from "../../services/benchmarks";
import { formatPoints } from "./format";
import { RecordRow } from "./RecordRow";
import { countTotals, isActive } from "./results";

type Target = BenchmarkRunSummary["targets"][number];
export type Candidate = { run: BenchmarkRunSummary; target: Target };

/** What could enter the ladder: every finished result that is not on it yet, newest first. */
export function candidatesOf(runs: BenchmarkRunSummary[], entered: Set<string>): Candidate[] {
  return runs.filter((run) => run.ranked && !isActive(run.status))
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
          return (
            <RecordRow key={target.id} run={run} target={target} checked={ticked.has(target.id)} disabled={busy} onCheck={(on) => tick(target.id, on)}>
              {target.points === undefined ? <><b>{totals.passed}</b>/{totals.graded}</> : <><b>{formatPoints(target.points)}</b> 分</>}
            </RecordRow>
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
