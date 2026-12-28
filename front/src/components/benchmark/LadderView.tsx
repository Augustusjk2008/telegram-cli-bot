import { ChartBarDecreasing, Columns3, LoaderCircle, Plus } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import {
  MAX_BENCHMARK_TARGETS, type BenchmarkLadder, type BenchmarkRunSummary, type LadderResult, type LadderWeights,
} from "../../services/benchmarks";
import type { WebBotClient } from "../../services/webBotClient";
import { getErrorMessage } from "../../utils/errorMessage";
import { cliName, suiteName } from "./bank";
import type { Pick } from "./CompareView";
import { formatMoment, targetDetails } from "./format";
import { candidatesOf, LadderPicker } from "./LadderPicker";
import { ABILITY_NAMES, climb, moveEdge, scoreOf, shownScore, weightsOf, type Rung } from "./ladder";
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

/** One number for each tested model: the length of a row is the sum of the questions it solved. */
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
          <div className="bench-rung">
            <Weights ladder={ladder} weights={weights} onDone={() => void save()}
              onChange={(next) => { latest.current = next; setWeights(next); }} />
          </div>
          {candidates.length && (picking || !rungs.length) ? (
            <LadderPicker candidates={candidates} busy={busy} onMore={onMore} onEnter={(targets) => void enter(targets)}
              onCancel={rungs.length ? () => setPicking(false) : undefined} />
          ) : null}
          {rungs.length ? (
            <ol ref={listRef} aria-label="排名">
              {rungs.map((rung) => (
                <Row key={rung.key} rung={rung} ladder={ladder} weights={weights} open={open === rung.key}
                  onToggle={() => setOpen(open === rung.key ? "" : rung.key)} onOpen={onOpen} onLeave={(result) => void leave(result)} />
              ))}
            </ol>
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

function Row({ rung, ladder, weights, open, onToggle, onOpen, onLeave }: {
  rung: Rung;
  ladder: BenchmarkLadder;
  weights: LadderWeights;
  open: boolean;
  onToggle: () => void;
  onOpen: (runId: string) => void;
  onLeave: (result: LadderResult) => void;
}) {
  const [{ result, score }] = rung.results;
  const width = open ? 100 : score;
  return (
    <li data-first={rung.rank === 1 || undefined} data-open={open || undefined}>
      <button type="button" className="bench-rung" aria-expanded={open} onClick={onToggle}>
        <span className="bench-rank">{rung.rank}</span>
        <span className="bench-rung-name">
          <span className="bench-target-model">{result.model}{result.effort ? <i> {result.effort}</i> : null}</span>
          <span className="bench-target-notes">
            <span>{cliName(result.cliType)}</span>
            {targetDetails({ ...result, effort: null }) ? <span>{targetDetails({ ...result, effort: null })}</span> : null}
            {rung.results.length > 1 ? <span>{rung.results.length} 次取最高</span> : null}
            {result.unanswered ? <span className="bench-trouble">{result.unanswered} 题无结果</span> : null}
          </span>
        </span>
        <span className="bench-lane-track">
          <span className="bench-climb" data-width={width} style={{ width: `${width}%` }}>
            <span className="bench-climb-ink" aria-hidden="true"><span><Strip ladder={ladder} weights={weights} solved={result.solved} spread={open} /></span></span>
            <b data-score={score}>{shownScore(score)}</b>
          </span>
        </span>
      </button>
      {open ? (
        <div className="bench-rung">
          <Abilities ladder={ladder} weights={weights} solved={result.solved} />
          <ul className="bench-entries" aria-label="入榜成绩">
            {rung.results.map((entry) => (
              <li key={entry.result.id}>
                <b>{shownScore(entry.score)}</b>
                <span>
                  <time dateTime={new Date(entry.result.createdAt).toISOString()}>{formatMoment(entry.result.createdAt)}</time>
                  {entry.result.cliVersion ? <small>{cliName(entry.result.cliType)} {entry.result.cliVersion}</small> : null}
                </span>
                <button type="button" className="bench-key" onClick={() => onOpen(entry.result.runId)}>答题卡</button>
                <button type="button" className="bench-key" onClick={() => onLeave(entry.result)}>移出天梯</button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </li>
  );
}

const BAR = 0.74;

/** Where the ability before each one ends, in percent of the lane. */
function starts(ladder: BenchmarkLadder, widthOf: (id: BenchmarkLadder["abilities"][number]["id"]) => number) {
  let at = 0;
  return ladder.abilities.map(({ id }) => {
    const start = at;
    at += widthOf(id);
    return start;
  });
}

/** Every solved question as a bar as wide as its worth: end to end, or parted by ability with the missing ones. */
function Strip({ ladder, weights, solved, spread }: { ladder: BenchmarkLadder; weights: LadderWeights; solved: LadderResult["solved"]; spread: boolean }) {
  const places = starts(ladder, (id) => (spread ? weights[id] : scoreOf({ ...ladder, abilities: ladder.abilities.filter((item) => item.id === id) }, weights, solved)));
  return (
    <>
      {ladder.abilities.map(({ id, questions }, index) => {
        const shares = Array.from({ length: questions }, (_, item) => Math.min(1, Math.max(0, solved[id] - item)) * BAR);
        const bar = (from: number, to: number) => (to > from ? `M${from} 1V0H${to}V1z` : "");
        return (
          <svg key={id} className="bench-zone" viewBox={`0 0 ${questions} 1`} preserveAspectRatio="none" data-spread={spread || undefined}
            style={{ left: `${places[index]}%`, width: `calc(${weights[id]}% - 3px)` }}>
            <path className="bench-bar-paper" d={shares.map((share, item) => bar(item + share, item + BAR)).join("")} />
            <path className="bench-bar-ink" d={shares.map((share, item) => bar(item, item + share)).join("")} />
          </svg>
        );
      })}
    </>
  );
}

function Abilities({ ladder, weights, solved }: { ladder: BenchmarkLadder; weights: LadderWeights; solved: LadderResult["solved"] }) {
  const places = starts(ladder, (id) => weights[id]);
  return (
    <ul className="bench-lane-track bench-abilities" aria-label="能力">
      {ladder.abilities.map(({ id, questions }, index) => (
        <li key={id} style={{ left: `${places[index]}%`, width: `${weights[id]}%` }}>
          <span>{ABILITY_NAMES[id]} </span><span><b>{Number(solved[id].toFixed(1))}</b>/{questions}</span>
        </li>
      ))}
    </ul>
  );
}

/** The lane as a scale. Its edges can be moved, and every row follows at once. */
function Weights({ ladder, weights, onChange, onDone }: {
  ladder: BenchmarkLadder;
  weights: LadderWeights;
  onChange: (weights: LadderWeights) => void;
  onDone: () => void;
}) {
  const trackRef = useRef<HTMLDivElement>(null);
  const ids = ladder.abilities.map(({ id }) => id);
  const places = starts(ladder, (id) => weights[id]);

  function drag(event: PointerEvent, edge: number) {
    if (!event.currentTarget.hasPointerCapture(event.pointerId)) return;
    const { left, width } = trackRef.current!.getBoundingClientRect();
    onChange(moveEdge(ids, weights, edge, ((event.clientX - left) / width) * 100));
  }
  function step(event: KeyboardEvent, edge: number) {
    const by = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[event.key];
    if (!by) return;
    event.preventDefault();
    onChange(moveEdge(ids, weights, edge, places[edge + 1] + by));
  }
  return (
    <div ref={trackRef} className="bench-lane-track bench-weights" role="group" aria-label="权重">
      {ids.map((id, index) => (
        <span key={id} style={{ left: `${places[index]}%`, width: `${weights[id]}%` }}>{ABILITY_NAMES[id]} <b>{weights[id]}</b></span>
      ))}
      {ids.slice(1).map((id, edge) => (
        <i
          key={id}
          role="slider"
          tabIndex={0}
          aria-label={`${ABILITY_NAMES[ids[edge]]}和${ABILITY_NAMES[id]}的权重`}
          aria-valuemin={0}
          aria-valuemax={weights[ids[edge]] + weights[id]}
          aria-valuenow={weights[ids[edge]]}
          aria-valuetext={`${ABILITY_NAMES[ids[edge]]} ${weights[ids[edge]]}，${ABILITY_NAMES[id]} ${weights[id]}`}
          style={{ left: `${places[edge + 1]}%` }}
          onPointerDown={(event) => event.currentTarget.setPointerCapture(event.pointerId)}
          onPointerMove={(event) => drag(event, edge)}
          onLostPointerCapture={onDone}
          onKeyDown={(event) => step(event, edge)}
          onKeyUp={onDone}
        />
      ))}
    </div>
  );
}
