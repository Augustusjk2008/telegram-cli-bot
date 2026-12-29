import { ChartBarDecreasing, Columns3, LoaderCircle, Plus } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import {
  FULL_POINTS, MAX_BENCHMARK_TARGETS, type BenchmarkLadder, type BenchmarkRunSummary, type LadderResult, type LadderWeights,
} from "../../services/benchmarks";
import type { WebBotClient } from "../../services/webBotClient";
import { getErrorMessage } from "../../utils/errorMessage";
import { cliName, laneName, partName, suiteName } from "./bank";
import type { Pick } from "./CompareView";
import { Digits } from "./Digits";
import { formatMoment, formatPoints, formatTokens, targetDetails } from "./format";
import { candidatesOf, LadderPicker } from "./LadderPicker";
import { ABILITY_NAMES, baseOf, bestOf, climb, moveEdge, shownPoints, topOf, weightsOf, type Entry, type Rung } from "./ladder";
import { Strokes } from "./Strokes";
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

/** A board with one line for each tested model: strokes for what it solved, and a bar as long as the score, one piece for each suite. */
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
  const best = useMemo(() => (ladder ? bestOf(ladder, rungs) : {}), [ladder, rungs]);
  const top = ladder ? topOf(ladder) : 0;
  useClimb(pageRef, rungs.length > 0, top, turn);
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
    () => (ladder ? candidatesOf(runs, ladder.suites, new Set(ladder.results.map(({ id }) => id))) : []),
    [ladder, runs],
  );

  // Only the full suite has enough questions in common to be worth comparing one by one.
  const comparable = rungs.flatMap((rung) => baseOf(rung) ?? []).slice(0, MAX_BENCHMARK_TARGETS);

  const leave = (result: LadderResult) => act(async () => {
    await client.benchmarks.leaveLadder(result.id);
    onChanged();
    await load();
  }, "移出失败");

  return (
    <article className="bench-result" aria-label="天梯">
      <header className="bench-result-head">
        <h2>天梯</h2>
        <p className="bench-result-notes">{ladder ? <span>智力分 · 满分 {formatPoints(top)}</span> : null}</p>
        <div className="bench-result-actions">
          {rungs.length && candidates.length ? (
            <button type="button" className="orbit-btn orbit-btn--secondary" aria-expanded={picking} onClick={() => setPicking(!picking)}>
              <Plus className="h-4 w-4" aria-hidden="true" />加入成绩
            </button>
          ) : null}
          {comparable.length > 1 ? (
            <button type="button" className="orbit-btn orbit-btn--secondary"
              onClick={() => onCompare(comparable.map(({ runId, id }) => ({ runId, targetId: id })))}>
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
            <div className="bench-lanes">
              <Weights ladder={ladder} weights={weights} onDone={() => void save()}
                onChange={(next) => { latest.current = next; setWeights(next); }} />
              {ladder.suites.slice(1).map(({ id, points }) => (
                <span key={id} style={{ flexGrow: points }}>{laneName(id)} <b>{formatPoints(points)}</b></span>
              ))}
            </div>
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
                  <Row key={rung.key} rung={rung} ladder={ladder} weights={weights} best={best} top={top} lead={rungs[0].points} open={open === rung.key}
                    onToggle={() => setOpen(open === rung.key ? "" : rung.key)} onOpen={onOpen} onLeave={(result) => void leave(result)} />
                ))}
              </ol>
              <div className="bench-ruler" aria-hidden="true">
                {[25, 50, 75, 100].map((at) => <span key={at} style={{ left: `${at}%` }}>{formatPoints((top * at) / 100)}</span>)}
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

const total = (solved: LadderWeights) =>
  Number((solved.reasoning + solved.coding + solved.seeing + solved.instructions).toFixed(1));

function Row({ rung, ladder, weights, best, top, lead, open, onToggle, onOpen, onLeave }: {
  rung: Rung;
  ladder: BenchmarkLadder;
  weights: LadderWeights;
  best: Record<string, number>;
  /** All there is to earn. */
  top: number;
  /** The points of the first model. */
  lead: number;
  open: boolean;
  onToggle: () => void;
  onOpen: (runId: string) => void;
  onLeave: (result: LadderResult) => void;
}) {
  const base = baseOf(rung);
  const counted = rung.suites.flatMap(([entry]) => entry ?? []);
  const [{ result }] = counted;
  const details = targetDetails({ ...result, effort: null });
  const unanswered = counted.reduce((sum, entry) => sum + entry.result.unanswered, 0);
  const shown = shownPoints(rung.points, top);
  // One piece of the bar behind the other.
  let from = 0;
  const pieces = counted.map(({ points }) => ({ from, to: from += (points * 100) / top })).filter((piece) => piece.to > piece.from);
  return (
    <li data-first={rung.rank === 1 || undefined} data-open={open || undefined}>
      <button type="button" className="bench-rung" aria-expanded={open} onClick={onToggle}>
        {pieces.map((piece) => (
          <i key={piece.from} className="bench-fill" data-from={piece.from} data-to={piece.to}
            style={{ left: `${piece.from}%`, width: `${piece.to - piece.from}%` }} />
        ))}
        <Digits className="bench-rank" value={rung.rank} />
        <span className="bench-rung-name">
          <span className="bench-target-model">{result.model}{result.effort ? <i> {result.effort}</i> : null}</span>
          <span className="bench-target-notes">
            <span>{cliName(result.cliType)}</span>
            {details ? <span>{details}</span> : null}
            {base?.msPerQuestion ? <span>{Math.round(base.msPerQuestion / 1000)} 秒/题</span> : null}
            {rung.suites.some((entries) => entries.length > 1) ? <span>多次取最高</span> : null}
            {unanswered ? <span className="bench-trouble">{unanswered} 题无结果</span> : null}
          </span>
        </span>
        <span className="bench-lanes" data-basic={rung.suites.slice(1).every((entries) => !entries.length) || undefined}>
          <span style={{ flexGrow: ladder.suites[0].points }}>
            {ladder.abilities.map(({ id, questions }) => (
              <span key={id} style={laneWidth(weights[id])}>
                <span className="bench-lane-count" data-best={base && best[id] === base.solved[id] || undefined}>
                  {!base ? "未测" : id === "efficiency" ? <b title="平均每道文字题的输出 token">{formatTokens(base.tokensPerQuestion ?? null)}</b>
                    : <><b>{Number(base.solved[id].toFixed(1))}</b>/{questions}</>}
                  <Strokes groups={[{ share: base ? base.solved[id] / questions : 0, count: id === "efficiency" ? 10 : questions }]} />
                </span>
              </span>
            ))}
          </span>
          {ladder.suites.slice(1).map(({ id, points }, index) => (
            <span key={id} style={{ flexGrow: points }}>
              <ExtraLane entry={rung.suites[index + 1][0]} points={points} best={best[id]} />
            </span>
          ))}
        </span>
        <span className="bench-rung-score">
          <Digits value={shown} places={String(top).length} data-score={shown} />
          <small>{rung.points < lead ? `−${formatPoints(shownPoints(lead, top) - shown)}` : null}</small>
        </span>
      </button>
      {open ? (
        <ul className="bench-entries" aria-label="入榜成绩">
          {rung.suites.flatMap((entries, index) => entries.map((entry, place) => (
            <li key={entry.result.id} data-off={place > 0 || undefined}>
              <Digits value={shownPoints(entry.points, ladder.suites[index].points)} places={String(top).length} />
              <span>
                <b>{suiteName(entry.result.suiteId)}</b>
                <time dateTime={new Date(entry.result.createdAt).toISOString()}>{formatMoment(entry.result.createdAt)}</time>
                {"solved" in entry.result ? <span>通过 {total(entry.result.solved)}</span>
                  : entry.result.parts.map((part) => (
                    <span key={part.id}>{partName(part.id)} {part.waiting ? "待评分" : `${formatPoints(part.points)}/${formatPoints(part.of)}`}</span>
                  ))}
                {"solved" in entry.result && entry.result.tokensPerQuestion ? <span>{formatTokens(entry.result.tokensPerQuestion)} token/题</span> : null}
                {entry.result.cliVersion ? <span>{cliName(entry.result.cliType)} {entry.result.cliVersion}</span> : null}
              </span>
              <button type="button" className="bench-key" onClick={() => onOpen(entry.result.runId)}>答题卡</button>
              <button type="button" className="bench-key" onClick={() => onLeave(entry.result)}>移出天梯</button>
            </li>
          )))}
        </ul>
      ) : null}
    </li>
  );
}

/** Every ability has room for its number. The rest of the lane of the full suite is shared by weight. */
const LEAST_WIDTH = 46;
const laneWidth = (weight: number) => ({ flex: `${weight} 1 ${LEAST_WIDTH}px` });

/** What a stroke of an advanced suite is worth. */
const STROKE_POINTS = 125;

/** An advanced suite in one number, and its parts as groups of strokes. */
function ExtraLane({ entry, points, best }: { entry: Entry | undefined; points: number; best: number | undefined }) {
  const parts = entry && "parts" in entry.result ? entry.result.parts : [{ id: "", points: 0, of: points, waiting: false }];
  return (
    <span className="bench-lane-count" data-best={entry && best === entry.points || undefined}>
      {entry ? <b>{formatPoints(entry.points)}</b> : "未测"}{parts.some((part) => part.waiting) ? " 待评分" : null}
      <Strokes groups={parts.map((part) => ({ share: part.points / part.of, count: Math.round(part.of / STROKE_POINTS) }))} />
    </span>
  );
}

/** The heading of the abilities. Its edges can be moved, and every row follows at once. */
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
    <div ref={laneRef} className="bench-weights" role="group" aria-label="权重" style={{ flexGrow: FULL_POINTS }}>
      {ids.map((id, index) => (
        <span key={id} style={laneWidth(weights[id])}>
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
