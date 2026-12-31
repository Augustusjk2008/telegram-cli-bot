import { ChartBarDecreasing, LoaderCircle, Plus } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import type { BenchmarkLadder, BenchmarkRunSummary, LadderResult } from "../../services/benchmarks";
import type { WebBotClient } from "../../services/webBotClient";
import { getErrorMessage } from "../../utils/errorMessage";
import { boardName, cliName, suiteName } from "./bank";
import { Digits } from "./Digits";
import { formatDuration, formatMoment, formatPoints, formatTokens, targetDetails } from "./format";
import { candidatesOf, LadderPicker } from "./LadderPicker";
import { climb, EFFICIENCY, MEDALS, OVERALL, shownPoints, topOf, type Rung } from "./ladder";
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
  const top = ladder ? topOf(ladder, board) : 0;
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
    <Row key={rung.key} rung={rung} ladder={ladder!} board={board} top={top} places={places} open={open === rung.key}
      onToggle={() => setOpen(open === rung.key ? "" : rung.key)} onOpen={onOpen}
      onFill={canRun ? () => onStart(suiteId, rung) : undefined} onLeave={canRun ? (result) => void leave(result) : undefined} />
  ));
  const unplaced = rungs.filter(({ rank }) => !rank);
  return (
    <article className="bench-result" aria-label="天梯">
      <header className="bench-result-head">
        <h2>天梯</h2>
        <p className="bench-result-notes">{!ladder ? null : board !== OVERALL ? <span>满分 {formatPoints(top)}</span> : (
          <>
            {MEDALS.map((counts, index) => <span key={counts} className="bench-worth"><Medal place={index + 1} />{counts}</span>)}
            <span>效率减半</span>
          </>
        )}</p>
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

function Row({ rung, ladder, board, top, places, open, onToggle, onOpen, onFill, onLeave }: {
  rung: Rung;
  ladder: BenchmarkLadder;
  board: string;
  /** What the board is worth, and how many digits and units a score has. */
  top: number;
  places: number;
  open: boolean;
  onToggle: () => void;
  onOpen: (runId: string) => void;
  onFill?: () => void;
  onLeave?: (result: LadderResult) => void;
}) {
  const { model } = rung;
  const service = targetDetails({ ...model, effort: null });
  const waiting = Object.entries(model.boards).some(([id, standing]) => standing.waiting && (board === OVERALL || id === board));
  const shown = shownPoints(rung.points, top);
  const lengths = (board !== OVERALL && model.boards[board].lengths) || [];
  const results = board === OVERALL ? model.results : model.results.filter(({ boards }) => boards.includes(board));
  // Gold first. The medals of efficiency count, but are not drawn.
  const medals = rung.places.filter(({ id, counts }) => counts && id !== EFFICIENCY).sort((left, right) => left.rank! - right.rank!);
  const placeOn = (board: string) => {
    const { rank, counts } = rung.places.find(({ id }) => id === board)!;
    return rank ? <span>第 {rank} 名{counts ? `，计 ${counts}` : ""}</span> : null;
  };
  let from = 0;
  const pieces = rung.pieces.map(({ id, points }) => ({ id, points, from, to: from += (points * 100) / top }));
  return (
    <li data-first={rung.rank === 1 || undefined} data-open={open || undefined}>
      <button type="button" className="bench-place" aria-expanded={open} onClick={onToggle}>
        {rung.rank ? <Digits className="bench-rank" value={rung.rank} /> : <span className="bench-rank" />}
        <span className="bench-rung-name">
          <span className="bench-target-model">{model.model}{model.effort ? <i> {model.effort}</i> : null}</span>
          <span className="bench-target-notes">
            <span>{cliName(model.cliType)}</span>
            {service ? <span>{service}</span> : null}
            {rung.durationMs === null ? null : <span title="本榜各题作答时间之和">用时 {formatDuration(rung.durationMs)}</span>}
            <Reach tokens={rung.reach} />
            {waiting ? <span>作品待评分</span> : null}
            {board === OVERALL && rung.gaps.length ? <span>缺{rung.gaps.map(boardName).join("、")}</span> : null}
          </span>
          {medals.length ? <span className="bench-medals">{medals.map(({ id, rank }) => <Medal key={id} place={rank!} board={id} />)}</span> : null}
        </span>
        <Digits value={shown} unit={board === OVERALL ? "%" : ""} places={places} data-score={shown} />
        <span className="bench-track" style={{ "--end": `${from}%` } as CSSProperties}>
          {pieces.map((piece) => (
            <i key={piece.id} className="bench-piece" data-board={piece.id} data-from={piece.from} data-to={piece.to}
              title={board === OVERALL ? boardName(piece.id) : `${boardName(piece.id)} ${formatPoints(piece.points)}`} style={{ left: `${piece.from}%`, width: `${piece.to - piece.from}%` }}>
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
                    ? <><b>{formatPoints(shownPoints(model.boards[id].points, points))}</b>/{formatPoints(points)}{placeOn(id)}</> : "未测"}</dd>
                </div>
              ))}
              <div data-board={EFFICIENCY}>
                <dt>{boardName(EFFICIENCY)}</dt>
                <dd title="平均每道文字题的输出 token">
                  {model.tokensPerQuestion ? <><b>{formatTokens(model.tokensPerQuestion)}</b> token/题{placeOn(EFFICIENCY)}</> : "未测"}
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
