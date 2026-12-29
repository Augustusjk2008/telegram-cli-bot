import { ChartBarDecreasing, Columns3, LoaderCircle, Plus } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import {
  MAX_BENCHMARK_TARGETS, type BenchmarkLadder, type BenchmarkRunSummary, type LadderResult, type LadderWeights,
} from "../../services/benchmarks";
import type { WebBotClient } from "../../services/webBotClient";
import { getErrorMessage } from "../../utils/errorMessage";
import { cliName, suiteName } from "./bank";
import type { Pick } from "./CompareView";
import { Digits } from "./Digits";
import { formatMoment, formatTokens, targetDetails } from "./format";
import { candidatesOf, LadderPicker } from "./LadderPicker";
import { ABILITY_NAMES, bestOf, climb, moveEdge, shownScore, weightsOf, type Rung } from "./ladder";
import { useClimb, useSliding } from "./useClimb";
import { useEntry } from "./useEntry";

type Props = {
  client: WebBotClient;
  runs: BenchmarkRunSummary[];
  /** Reads older runs. Missing once all are here. */
  onMore?: () => void;
  onOpen: (runId: string) => void;
  onCompare: (picks: Pick[]) => void;
  /** Sets up an evaluation whose results can enter. */
  onStart: () => void;
  /** A result has entered or left the ladder. */
  onChanged: () => void;
};

/** A board with one line for each tested model: a stroke for every solved question, and a bar as long as the score. */
export function LadderView({ client, runs, onMore, onOpen, onCompare, onStart, onChanged }: Props) {
  const [ladder, setLadder] = useState<BenchmarkLadder | null>(null);
  /** Runs ahead of the stored ones while an edge is moved. */
  const [weights, setWeights] = useState<LadderWeights | null>(null);
  /** The end of a movement can come before its last step is drawn. */
  const latest = useRef<LadderWeights | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState("");
  const [picking, setPicking] = useState(false);
  const [busy, setBusy] = useState(false);
  /** Counts the times that results entered. */
  const [turn, setTurn] = useState(0);
  const pageRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLOListElement>(null);

  const load = useCallback(async () => {
    try {
      const next = await client.benchmarks.ladder();
      setLadder(next);
      setWeights(weightsOf(next));
    } catch (err) {
      setError(getErrorMessage(err, "加载天梯失败"));
    }
  }, [client]);
  useEffect(() => { void load(); }, [load]);

  const rungs = useMemo(() => (ladder && weights ? climb(ladder, weights) : []), [ladder, weights]);
  const best = useMemo(() => bestOf(rungs), [rungs]);
  useClimb(pageRef, rungs.length > 0, turn);
  useSliding(listRef);

  async function save() {
    const next = latest.current;
    latest.current = null;
    if (!ladder || !next || JSON.stringify(next) === JSON.stringify(weightsOf(ladder))) return;
    setError("");
    try {
      await client.benchmarks.setLadderWeights(next);
      setLadder((known) => known && { ...known, abilities: known.abilities.map((ability) => ({ ...ability, weight: next[ability.id] })) });
    } catch (err) {
      setError(getErrorMessage(err, "保存权重失败"));
      setWeights(weightsOf(ladder));
    }
  }

  async function act(action: () => Promise<void>, fallback: string) {
    setError("");
    setBusy(true);
    try {
      await action();
    } catch (err) {
      setError(getErrorMessage(err, fallback));
    } finally {
      setBusy(false);
    }
  }
  const { enter, question } = useEntry(client, act, async () => {
    setPicking(false);
    await load();
    setTurn((known) => known + 1);
    onChanged();
  });
  const candidates = useMemo(
    () => (ladder ? candidatesOf(runs, ladder.suiteId, new Set(ladder.results.map(({ id }) => id))) : []),
    [ladder, runs],
  );

  const leave = (result: LadderResult) => act(async () => {
    await client.benchmarks.leaveLadder(result.id);
    onChanged();
    await load();
  }, "移出失败");

  return (
    <article className="bench-result" aria-label="天梯">
      <header className="bench-result-head">
        <h2>天梯</h2>
        <p className="bench-result-notes">{ladder ? <span>智力分 · {suiteName(ladder.suiteId)}</span> : null}</p>
        <div className="bench-result-actions">
          {rungs.length && candidates.length ? (
            <button type="button" className="orbit-btn orbit-btn--secondary" aria-expanded={picking} onClick={() => setPicking(!picking)}>
              <Plus className="h-4 w-4" aria-hidden="true" />加入成绩
            </button>
          ) : null}
          {rungs.length > 1 ? (
            <button type="button" className="orbit-btn orbit-btn--secondary"
              onClick={() => onCompare(rungs.slice(0, MAX_BENCHMARK_TARGETS).map(({ results: [{ result }] }) => ({ runId: result.runId, targetId: result.id })))}>
              <Columns3 className="h-4 w-4" aria-hidden="true" />逐题对比
            </button>
          ) : null}
        </div>
      </header>
      {error ? <p className="bench-note" data-tone="danger" role="alert">{error}</p> : null}
      {!ladder && !error ? (
        <p className="bench-wait" role="status"><LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" />正在加载</p>
      ) : null}
      {ladder && weights ? (
        <div ref={pageRef} className="bench-reader bench-ladder">
          <i className="bench-climb-light" aria-hidden="true" />
          <div className="bench-rung bench-ladder-head">
            <Weights ladder={ladder} weights={weights} onDone={() => void save()}
              onChange={(next) => { latest.current = next; setWeights(next); }} />
            <span>智力分</span>
          </div>
          {candidates.length && (picking || !rungs.length) ? (
            <LadderPicker candidates={candidates} busy={busy} onMore={onMore} onEnter={(targets) => void enter(targets)}
              onCancel={rungs.length ? () => setPicking(false) : undefined} />
          ) : null}
          {rungs.length ? (
            <>
              <ol ref={listRef} aria-label="排名">
                {rungs.map((rung) => (
                  <Row key={rung.key} rung={rung} ladder={ladder} weights={weights} best={best} lead={rungs[0].results[0].score} open={open === rung.key}
                    onToggle={() => setOpen(open === rung.key ? "" : rung.key)} onOpen={onOpen} onLeave={(result) => void leave(result)} />
                ))}
              </ol>
              <div className="bench-ruler" aria-hidden="true">
                {[25, 50, 75, 100].map((at) => <span key={at} style={{ left: `${at}%` }}>{shownScore(at)}</span>)}
              </div>
            </>
          ) : candidates.length ? null : (
            <div className="bench-ladder-empty">
              <ChartBarDecreasing className="h-8 w-8" aria-hidden="true" />
              <p>还没有成绩</p>
              <button type="button" className="bench-key" onClick={onStart}>评测{suiteName(ladder.suiteId)}</button>
            </div>
          )}
        </div>
      ) : null}
      {question}
    </article>
  );
}

const total = (solved: LadderResult["solved"]) =>
  Number((solved.reasoning + solved.coding + solved.seeing + solved.instructions).toFixed(1));

function Row({ rung, ladder, weights, best, lead, open, onToggle, onOpen, onLeave }: {
  rung: Rung;
  ladder: BenchmarkLadder;
  weights: LadderWeights;
  best: Partial<LadderWeights>;
  /** The score at the top. */
  lead: number;
  open: boolean;
  onToggle: () => void;
  onOpen: (runId: string) => void;
  onLeave: (result: LadderResult) => void;
}) {
  const [{ result, score }] = rung.results;
  const details = targetDetails({ ...result, effort: null });
  return (
    <li data-first={rung.rank === 1 || undefined} data-open={open || undefined}>
      <button type="button" className="bench-rung" aria-expanded={open} onClick={onToggle}>
        <i className="bench-fill" style={{ width: `${score}%` }} />
        <Digits className="bench-rank" value={rung.rank} />
        <span className="bench-rung-name">
          <span className="bench-target-model">{result.model}{result.effort ? <i> {result.effort}</i> : null}</span>
          <span className="bench-target-notes">
            <span>{cliName(result.cliType)}</span>
            {details ? <span>{details}</span> : null}
            {result.msPerQuestion ? <span>{Math.round(result.msPerQuestion / 1000)} 秒/题</span> : null}
            {rung.results.length > 1 ? <span>{rung.results.length} 次取最高</span> : null}
            {result.unanswered ? <span className="bench-trouble">{result.unanswered} 题无结果</span> : null}
          </span>
        </span>
        <Lanes ladder={ladder} weights={weights}>
          {({ id, questions }) => (
            <span className="bench-lane-count" data-best={best[id] === result.solved[id] || undefined}>
              {id === "efficiency" ? <b title="平均每道文字题的输出 token">{formatTokens(result.tokensPerQuestion ?? null)}</b>
                : <><b>{Number(result.solved[id].toFixed(1))}</b>/{questions}</>}
              <Strokes share={result.solved[id] / questions} count={id === "efficiency" ? 10 : questions} />
            </span>
          )}
        </Lanes>
        <span className="bench-rung-score">
          <Digits value={shownScore(score)} places={4} data-score={score} />
          <small>{score < lead ? `−${shownScore(lead) - shownScore(score)}` : null}</small>
        </span>
      </button>
      {open ? (
        <ul className="bench-entries" aria-label="入榜成绩">
          {rung.results.map((entry) => (
            <li key={entry.result.id}>
              <Digits value={shownScore(entry.score)} places={4} />
              <span>
                <time dateTime={new Date(entry.result.createdAt).toISOString()}>{formatMoment(entry.result.createdAt)}</time>
                <span>通过 {total(entry.result.solved)}</span>
                {entry.result.tokensPerQuestion ? <span>{formatTokens(entry.result.tokensPerQuestion)} token/题</span> : null}
                {entry.result.cliVersion ? <span>{cliName(entry.result.cliType)} {entry.result.cliVersion}</span> : null}
              </span>
              <button type="button" className="bench-key" onClick={() => onOpen(entry.result.runId)}>答题卡</button>
              <button type="button" className="bench-key" onClick={() => onLeave(entry.result)}>移出天梯</button>
            </li>
          ))}
        </ul>
      ) : null}
    </li>
  );
}

/** Every ability has room for its number. The rest of the line is shared by weight. */
const LEAST_WIDTH = 46;

function Lanes({ ladder, weights, children }: { ladder: BenchmarkLadder; weights: LadderWeights; children: (ability: BenchmarkLadder["abilities"][number]) => ReactNode }) {
  return (
    <span className="bench-lanes">
      {ladder.abilities.map((ability) => (
        <span key={ability.id} style={{ flex: `${weights[ability.id]} 1 ${LEAST_WIDTH}px` }}>{children(ability)}</span>
      ))}
    </span>
  );
}

const STROKE = 0.62;

/** A stroke for each question, the solved ones first. */
function Strokes({ share, count }: { share: number; count: number }) {
  const lit = Array.from({ length: count }, (_, index) => Math.min(1, Math.max(0, share * count - index)) * STROKE);
  const stroke = (from: number, to: number) => (to - from > 0.01 ? `M${from} 1V0H${to}V1z` : "");
  return (
    <svg viewBox={`0 0 ${count - 1 + STROKE} 1`} preserveAspectRatio="none" aria-hidden="true">
      <path className="bench-stroke-off" d={lit.map((width, index) => stroke(index + width, index + STROKE)).join("")} />
      <path d={lit.map((width, index) => stroke(index, index + width)).join("")} />
    </svg>
  );
}

/** The heading of the lanes. Its edges can be moved, and every row follows at once. */
function Weights({ ladder, weights, onChange, onDone }: {
  ladder: BenchmarkLadder;
  weights: LadderWeights;
  onChange: (weights: LadderWeights) => void;
  onDone: () => void;
}) {
  const laneRef = useRef<HTMLDivElement>(null);
  /** Where the pointer took hold of an edge, and where that edge was. */
  const hold = useRef({ x: 0, at: 0 });
  const ids = ladder.abilities.map(({ id }) => id);
  const edgeAt = (edge: number) => ids.slice(0, edge + 1).reduce((sum, id) => sum + weights[id], 0);

  function drag(event: PointerEvent, edge: number) {
    if (!event.currentTarget.hasPointerCapture(event.pointerId)) return;
    const shared = laneRef.current!.getBoundingClientRect().width - ids.length * LEAST_WIDTH;
    onChange(moveEdge(ids, weights, edge, hold.current.at + ((event.clientX - hold.current.x) / shared) * 100));
  }
  function step(event: KeyboardEvent, edge: number) {
    const by = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[event.key];
    if (!by) return;
    event.preventDefault();
    onChange(moveEdge(ids, weights, edge, edgeAt(edge) + by));
  }
  return (
    <div ref={laneRef} className="bench-lanes bench-weights" role="group" aria-label="权重">
      {ids.map((id, index) => (
        <span key={id} style={{ flex: `${weights[id]} 1 ${LEAST_WIDTH}px` }}>
          {ABILITY_NAMES[id]} <b>{weights[id]}</b>
          {index ? (
            <i
              role="slider"
              tabIndex={0}
              aria-label={`${ABILITY_NAMES[ids[index - 1]]}和${ABILITY_NAMES[id]}的权重`}
              aria-valuemin={0}
              aria-valuemax={weights[ids[index - 1]] + weights[id]}
              aria-valuenow={weights[ids[index - 1]]}
              aria-valuetext={`${ABILITY_NAMES[ids[index - 1]]} ${weights[ids[index - 1]]}，${ABILITY_NAMES[id]} ${weights[id]}`}
              onPointerDown={(event) => {
                hold.current = { x: event.clientX, at: edgeAt(index - 1) };
                event.currentTarget.setPointerCapture(event.pointerId);
              }}
              onPointerMove={(event) => drag(event, index - 1)}
              onLostPointerCapture={onDone}
              onKeyDown={(event) => step(event, index - 1)}
              onKeyUp={onDone}
            />
          ) : null}
        </span>
      ))}
    </div>
  );
}
