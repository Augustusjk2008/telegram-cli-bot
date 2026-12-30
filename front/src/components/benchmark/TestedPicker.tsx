import type { BenchmarkRunSummary } from "../../services/benchmarks";
import { RecordRow } from "./RecordRow";
import { isActive, isAnswered } from "./results";

type Props = {
  runs: BenchmarkRunSummary[];
  /** What the ticked records have answered, by target. */
  tested: Record<string, string[]>;
  /** The questions of the suite that is being set up. */
  questionIds: string[];
  onTick: (runId: string, targetId: string, on: boolean) => void;
  /** Missing once all runs are here. */
  onMore?: () => void;
};

/** Finished results, newest first. A ticked one takes the questions it has answered off the sheet. */
export function TestedPicker({ runs, tested, questionIds, onTick, onMore }: Props) {
  const own = new Set(questionIds);
  return (
    <section className="bench-picker" aria-label="已测记录">
      <ul>
        {runs.filter((run) => !isActive(run.status)).flatMap((run) => run.targets.map((target) => {
          const ticked = tested[target.id];
          const answers = Object.entries(target.counts).reduce((sum, [status, count]) => sum + (isAnswered(status) ? count : 0), 0);
          return answers ? (
            <RecordRow key={target.id} run={run} target={target} checked={Boolean(ticked)} onCheck={(on) => onTick(run.id, target.id, on)}>
              {ticked ? <>本套已测 <b>{ticked.filter((id) => own.has(id)).length}</b> 题</>
                : <>已测 <b>{Math.ceil(answers / run.settings.repetitions)}</b> 题</>}
            </RecordRow>
          ) : null;
        }))}
      </ul>
      {onMore ? <footer><button type="button" className="bench-key" onClick={onMore}>更早的记录</button></footer> : null}
    </section>
  );
}
