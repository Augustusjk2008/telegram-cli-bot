import { ChartBarDecreasing, LoaderCircle, Plus } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import type { BenchmarkLadder, BenchmarkRunSummary, LadderModel, LadderResult } from "../../services/benchmarks";
import type { WebBotClient } from "../../services/webBotClient";
import { getErrorMessage } from "../../utils/errorMessage";
import { boardName, cliName, suiteName } from "./bank";
import { Digits } from "./Digits";
import { formatDuration, formatMoment, formatPoints, formatTokens, targetDetails } from "./format";
import { candidatesOf, LadderPicker } from "./LadderPicker";
import { climb, EFFICIENCY, medalsOf, OVERALL, shownPoints, topOf, type Rung } from "./ladder";
import { Medal } from "./Medal";
import { Reach } from "./Reach";
import { useClimb } from "./useClimb";
import { useEntry } from "./useEntry";

type Props = {
  client: WebBotClient;
  /** May choose the results and start evaluations. */
  canRun: boolean;
  runs: BenchmarkRunSummary[];
  /** Reads older runs. Missing once all are here. */
  onMore?: () => void;
  onOpen: (runId: string) => void;
  /** Sets up an evaluation of a suite, or of the questions that a model still misses. */
  onStart: (suiteId: string, missing?: Rung) => void;
  /** A result has entered or left the ladder. */
  onChanged: () => void;
};

/** An overall board and one for each ability, every one in a colour of its own. A model is a name, a bar and a score. */
export function LadderView({ client, canRun, runs, onMore, onOpen, onStart, onChanged }: Props) {
  const [ladder, setLadder] = useState<BenchmarkLadder | null>(null);
  const [board, setBoard] = useState(OVERALL);
  const [error, setError] = useState("");
  const [open, setOpen] = useState("");
  const [picking, setPicking] = useState(false);
  const [busy, setBusy] = useState(false);
  /** Counts the times that results entered. */
  const [turn, setTurn] = useState(0);
  const pageRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try {
      setLadder(await client.benchmarks.ladder());
    } catch (err) {
      setError(getErrorMessage(err, "加载天梯失败"));
    }
  }, [client]);
  // Others choose results as well, and every change raises the revision of its run.
  const entered = runs.filter((run) => run.targets.some((target) => target.onLadder)).map(({ id, revision }) => `${id} ${revision}`).join();
  useEffect(() => { void load(); }, [entered, load]);

  const rungs = useMemo(() => (ladder ? climb(ladder, board) : []), [board, ladder]);
  // The overall board shows what share of the first place a model reaches.
  const top = !ladder ? 0 : board === OVERALL ? 100 : topOf(ladder, board);
  const places = String(top).length + (board === OVERALL ? 1 : 0);
  useClimb(pageRef, rungs.length > 0, top, `${board} ${turn}`);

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
    () => (ladder && canRun ? candidatesOf(runs, new Set(ladder.models.flatMap(({ results }) => results.map(({ id }) => id)))) : []),
    [canRun, ladder, runs],
  );
  const leave = (result: LadderResult) => act(async () => {
    await client.benchmarks.leaveLadder(result.id);
    onChanged();
    await load();
  }, "移出失败");

  const suiteId = ladder?.boards.find(({ id }) => id === board)?.suiteId ?? ladder?.suiteId ?? "";
  const list = (shown: Rung[]) => shown.map((rung) => (
    <Row key={rung.key} rung={rung} ladder={ladder!} board={board} places={places} open={open === rung.key}
      onToggle={() => setOpen(open === rung.key ? "" : rung.key)} onOpen={onOpen}
      onFill={canRun ? () => onStart(suiteId, rung) : undefined} onLeave={canRun ? (result) => void leave(result) : undefined} />
  ));
  const unplaced = rungs.filter(({ rank }) => !rank);
  return (
    <article className="bench-result" aria-label="天梯">
      <header className="bench-result-head">
        <h2>天梯</h2>
        <p className="bench-result-notes">{ladder ? <span>满分 {formatPoints(topOf(ladder, board))}</span> : null}</p>
        <div className="bench-result-actions">
          {ladder?.models.length && candidates.length ? (
            <button type="button" className="orbit-btn orbit-btn--secondary" aria-expanded={picking} onClick={() => setPicking(!picking)}>
              <Plus className="h-4 w-4" aria-hidden="true" />加入成绩
            </button>
          ) : null}
        </div>
      </header>
      {error ? <p className="bench-note" data-tone="danger" role="alert">{error}</p> : null}
      {!ladder && !error ? (
        <p className="bench-wait" role="status"><LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" />正在加载</p>
      ) : null}
      {ladder ? (
        <div ref={pageRef} className="bench-reader bench-ladder">
          <div className="bench-boards" role="group" aria-label="榜单">
            {[OVERALL, ...ladder.boards.map(({ id }) => id)].map((id) => (
              <button key={id} type="button" data-board={id} aria-pressed={id === board} onClick={() => setBoard(id)}><span>{boardName(id)}</span></button>
            ))}
          </div>
          {candidates.length && (picking || !ladder.models.length) ? (
            <LadderPicker candidates={candidates} busy={busy} onMore={onMore} onEnter={(targets) => void enter(targets)}
              onCancel={ladder.models.length ? () => setPicking(false) : undefined} />
          ) : null}
          {rungs.length ? (
            // Another board begins from the start.
            <div key={`${board} ${turn}`}>
              {unplaced.length < rungs.length ? <ol aria-label="排名">{list(rungs.filter(({ rank }) => rank))}</ol> : null}
              {unplaced.length ? (
                <>
                  <h3 className="bench-unplaced">未测完</h3>
                  <ul aria-label="未测完">{list(unplaced)}</ul>
                </>
              ) : null}
            </div>
          ) : candidates.length && !ladder.models.length ? null : (
            <div className="bench-ladder-empty">
              <ChartBarDecreasing className="h-8 w-8" aria-hidden="true" />
              <p>还没有成绩</p>
              {canRun ? <button type="button" className="bench-key" onClick={() => onStart(suiteId)}>评测{suiteName(suiteId)}</button> : null}
            </div>
          )}
        </div>
      ) : null}
      {question}
    </article>
  );
}

/** Through which CLI and service a result came. An older host only knows those of the model. */
const sourceOf = ({ cliType, provider }: LadderModel, result: LadderResult) =>
  [cliName(result.cliType ?? cliType), targetDetails({ provider: result.provider ?? provider, effort: null })].filter(Boolean).join(" · ");

function Row({ rung, ladder, board, places, open, onToggle, onOpen, onFill, onLeave }: {
  rung: Rung;
  ladder: BenchmarkLadder;
  board: string;
  /** Digits and unit of a score together. */
  places: number;
  open: boolean;
  onToggle: () => void;
  onOpen: (runId: string) => void;
  onFill?: () => void;
  onLeave?: (result: LadderResult) => void;
}) {
  const { model } = rung;
  const waiting = Object.entries(model.boards).some(([id, standing]) => standing.waiting && (board === OVERALL || id === board));
  const shown = board === OVERALL ? shownPoints((rung.points * 100) / rung.whole, 100) : shownPoints(rung.points, rung.whole);
  const lengths = (board !== OVERALL && model.boards[board].lengths) || [];
  const results = board === OVERALL ? model.results : model.results.filter(({ boards }) => boards.includes(board));
  // The same model can have answered through several CLIs.
  const sources = [...new Set((results.some(({ boards }) => boards.length) ? results.filter(({ boards }) => boards.length) : results).map((result) => sourceOf(model, result)))];
  const medals = medalsOf(rung);
  let from = 0;
  const pieces = rung.pieces.map(({ id, points }) => ({ id, points, from, to: from += (points * 100) / rung.whole }));
  return (
    <li data-first={rung.rank === 1 || undefined} data-open={open || undefined}>
      <button type="button" className="bench-place" aria-expanded={open} onClick={onToggle}>
        {rung.rank ? <Digits className="bench-rank" value={rung.rank} /> : <span className="bench-rank" />}
        <span className="bench-rung-name">
          <span className="bench-target-model">{model.model}{model.effort ? <i> {model.effort}</i> : null}</span>
          <span className="bench-target-notes">
            {sources.map((source) => <span key={source}>{source}</span>)}
            {board === OVERALL ? <span>{formatPoints(rung.points)} 分</span> : null}
            {board === OVERALL || rung.outputTokens === null ? null : <span title="本榜各题输出 token 之和">{formatTokens(rung.outputTokens)} token</span>}
            {rung.durationMs === null ? null : <span title="本榜各题作答时间之和">用时 {formatDuration(rung.durationMs)}</span>}
            <Reach tokens={rung.reach} />
            {waiting ? <span>作品待评分</span> : null}
            {board === OVERALL && rung.gaps.length ? <span>缺{rung.gaps.map(boardName).join("、")}</span> : null}
          </span>
          {medals.length ? <span className="bench-medals">{medals.map(({ id, place }) => <Medal key={id} place={place} board={id} />)}</span> : null}
        </span>
        <Digits value={shown} unit={board === OVERALL ? "%" : ""} places={places} data-score={shown} />
        <span className="bench-track" style={{ "--end": `${from}%` } as CSSProperties}>
          {pieces.map((piece) => (
            <i key={piece.id} className="bench-piece" data-board={piece.id} data-from={piece.from} data-to={piece.to}
              title={`${boardName(piece.id)} ${formatPoints(piece.points)}`} style={{ left: `${piece.from}%`, width: `${piece.to - piece.from}%` }}>
              {piece.id !== board && rung.rank === 1 && piece.id !== EFFICIENCY ? <b>{boardName(piece.id)}</b> : null}
            </i>
          ))}
        </span>
      </button>
      {rung.rank || !onFill ? null : <button type="button" className="bench-key bench-fill" onClick={onFill}>补测</button>}
      {open ? (
        <div className="bench-behind">
          {board === OVERALL ? (
            <dl>
              {ladder.boards.map(({ id, points }) => (
                <div key={id} data-board={id}>
                  <dt>{boardName(id)}</dt>
                  <dd>{model.results.some(({ boards }) => boards.includes(id))
                    ? <><b>{formatPoints(shownPoints(model.boards[id].points, points))}</b>/{formatPoints(points)}{rung.places[id] ? <span>第 {rung.places[id]} 名</span> : null}</> : "未测"}</dd>
                </div>
              ))}
              <div data-board={EFFICIENCY}>
                <dt>{boardName(EFFICIENCY)}</dt>
                <dd title="平均每道文字题的输出 token">
                  <b>{formatPoints(shownPoints(model.efficiency, ladder.efficiency))}</b>/{formatPoints(ladder.efficiency)}
                  {model.tokensPerQuestion ? <span>{formatTokens(model.tokensPerQuestion)} token/题</span> : null}
                </dd>
              </div>
            </dl>
          ) : lengths.length ? (
            <dl>
              {lengths.map(({ tokens, points, full }) => (
                <div key={tokens} data-board={`${tokens}K`}>
                  <dt>{tokens}K</dt>
                  <dd>{points === null ? "未测" : <><b>{formatPoints(shownPoints(points, full))}</b>/{formatPoints(full)}</>}</dd>
                </div>
              ))}
            </dl>
          ) : null}
          <ul aria-label="入榜成绩">
            {results.map((result) => (
              <li key={result.id} data-off={!result.boards.length || undefined}>
                <span>
                  <b>{suiteName(result.suiteId)}</b>
                  <span>{sourceOf(model, result)}</span>
                  <time dateTime={new Date(result.createdAt).toISOString()}>{formatMoment(result.createdAt)}</time>
                </span>
                <button type="button" className="bench-key" onClick={() => onOpen(result.runId)}>答题卡</button>
                {onLeave ? <button type="button" className="bench-key" onClick={() => onLeave(result)}>移出天梯</button> : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </li>
  );
}
