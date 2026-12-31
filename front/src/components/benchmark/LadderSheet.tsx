import { ChevronLeft, ChevronRight, X } from "lucide-react";
import { useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import type { BenchmarkLadder, LadderModel, LadderResult } from "../../services/benchmarks";
import { boardName, cliName, suiteName } from "./bank";
import { formatMoment, formatPoints, targetDetails } from "./format";
import { shownShare, type Rung } from "./ladder";
import { colorsOf, shownPercent, shownTokens } from "./LadderTable";
import { EASE, isStill } from "./motion";
import { Radar } from "./Radar";
import { Reach } from "./Reach";
import { vendorOf } from "./vendors";

type Props = {
  ladder: BenchmarkLadder;
  rung: Rung;
  rival: Rung | null;
  /** The row that the sheet grows out of. */
  from: DOMRect;
  error: string;
  busy: boolean;
  /** Shows the next model, or the one before. */
  onStep: (by: number) => void;
  onClose: () => void;
  onOpenRun: (runId: string) => void;
  /** Sets up an evaluation of the questions that the model still misses. */
  onFill?: () => void;
  onLeave?: (result: LadderResult) => void;
};

/** Two models of one vendor need two shades of its colour. */
function rivalColor(own: string | null, rival: string | null) {
  const { color } = vendorOf(rival);
  return color === vendorOf(own).color ? `color-mix(in srgb, ${color} 42%, var(--text))` : color;
}

const percentOf = (model: LadderModel, { id, points }: BenchmarkLadder["areas"][number]) => (model.areas[id].points * 100) / points;

/** What else there is to say about an area. */
function noteOf(model: LadderModel, id: string) {
  const { challenge } = model.areas[id];
  const { waiting, lengths } = model.boards[id];
  return [
    challenge ? (challenge.points === null ? "挑战题未测" : `挑战题 ${shownPercent((challenge.points * 100) / challenge.full)}`) : "",
    ...lengths.map(({ tokens, points, full }) => `${tokens}K ${points === null ? "未测" : shownPercent((points * 100) / full)}`),
    waiting ? "作品待评分" : "",
  ].filter(Boolean).join(" · ");
}

function difference(value: number) {
  const size = Math.abs(value).toFixed(1);
  return Number(size) ? { text: `${value > 0 ? "+" : "−"}${size}`, tone: value > 0 ? "up" : "down" } : { text: "0", tone: undefined };
}

/** One model next to the first place, or the first place next to the second. */
export function LadderSheet({ ladder, rung, rival, from, error, busy, onStep, onClose, onOpenRun, onFill, onLeave }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const closing = useRef(false);
  const start = useRef(from);
  const [hot, setHot] = useState("");
  const { model } = rung;

  useLayoutEffect(() => {
    const dialog = dialogRef.current!;
    dialog.showModal();
    if (isStill()) return;
    const { top } = dialog.getBoundingClientRect();
    dialog.style.transformOrigin = `50% ${start.current.top + start.current.height / 2 - top}px`;
    dialog.animate([{ opacity: 0, transform: "scale(.9)" }, { opacity: 1, transform: "none" }], { duration: 520, easing: EASE });
  }, []);

  async function close() {
    const dialog = dialogRef.current!;
    if (closing.current) return;
    closing.current = true;
    if (!isStill()) {
      dialog.dataset.closing = "";
      await dialog.animate([{ opacity: 1, transform: "none" }, { opacity: 0, transform: "scale(.95)" }], { duration: 240, easing: "ease-in", fill: "forwards" }).finished.catch(() => undefined);
    }
    // Gives the focus back to the page.
    dialog.close();
    onClose();
  }

  const taken = (item: Rung, id: string) => Boolean(item.places[id]);
  const shown = (item: Rung, area: BenchmarkLadder["areas"][number]) => (taken(item, area.id) ? (
    <>{item.model.areas[area.id].open ? <s title="未测完" /> : null}{shownPercent(percentOf(item.model, area))}</>
  ) : "—");
  const nameOf = ({ model: item }: Rung) => [item.model, item.effort].filter(Boolean).join(" ");
  const clis = [...new Set(model.results.filter(({ boards }) => boards.length).map(({ cliType }) => cliName(cliType)))];
  return (
    <dialog
      ref={dialogRef}
      className="ladder-sheet"
      aria-label={nameOf(rung)}
      style={{ ...colorsOf(model.model), "--c2": rivalColor(model.model, rival?.model.model ?? null) } as CSSProperties}
      onCancel={(event) => { event.preventDefault(); void close(); }}
      // The browser may close it by itself.
      onClose={() => { if (!closing.current) onClose(); }}
      onClick={(event) => { if (event.target === event.currentTarget) void close(); }}
      onKeyDown={(event) => {
        event.stopPropagation();
        if (event.key === "ArrowLeft") onStep(-1);
        if (event.key === "ArrowRight") onStep(1);
      }}
      onPointerOver={(event) => setHot((event.target as Element).closest<HTMLElement>("[data-area]")?.dataset.area ?? "")}
      onPointerLeave={() => setHot("")}
    >
      <div className="ladder-sheet-page">
        <header>
          <button type="button" className="ladder-round" aria-label="上一个" title="上一个" onClick={() => onStep(-1)}><ChevronLeft aria-hidden="true" /></button>
          <button type="button" className="ladder-round" aria-label="下一个" title="下一个" onClick={() => onStep(1)}><ChevronRight aria-hidden="true" /></button>
          <div className="ladder-title">
            <h2>{model.model}</h2>
            <p>{[rung.rank ? `第 ${rung.rank} 名` : "未测完", model.effort, ...clis].filter(Boolean).join(" · ")}{rung.reach === null ? null : <> · <Reach className="ladder-reach" tokens={rung.reach} /></>}</p>
          </div>
          <p className="ladder-score"><b>{shownShare(rung.share)}%</b><span>{formatPoints(model.points)} 分</span></p>
          <button type="button" className="ladder-round" aria-label="关闭" title="关闭" onClick={() => void close()}><X aria-hidden="true" /></button>
        </header>
        {error ? <p className="bench-note" data-tone="danger" role="alert">{error}</p> : null}
        <div className="ladder-compare">
          <div>
            <Radar label={rival ? `${nameOf(rung)} 与 ${nameOf(rival)} 的能力对比` : `${nameOf(rung)} 的能力`}
              axes={ladder.areas.map(({ id }) => ({ id, name: boardName(id) }))} hot={hot}
              own={{ values: ladder.areas.map((area) => percentOf(model, area)), open: ladder.areas.map(({ id }) => model.areas[id].open > 0) }}
              rival={rival && { values: ladder.areas.map((area) => percentOf(rival.model, area)) }} />
            {rival ? <p className="ladder-legend"><span><i />{nameOf(rung)}</span><span><i data-rival />{nameOf(rival)}</span></p> : null}
          </div>
          <table>
            <thead>
              <tr><td /><th scope="col"><i />本模型</th>{rival ? <><th scope="col"><i data-rival />第 {rival.rank} 名</th><th scope="col">差距</th></> : null}</tr>
            </thead>
            <tbody>
              {ladder.areas.map((area) => {
                const gap = rival && taken(rung, area.id) && taken(rival, area.id) ? difference(percentOf(model, area) - percentOf(rival.model, area)) : null;
                const note = noteOf(model, area.id);
                return (
                  <tr key={area.id} data-area={area.id} data-hot={hot === area.id || undefined}>
                    <th scope="row">{boardName(area.id)}{note ? <small>{note}</small> : null}</th>
                    <td>{shown(rung, area)}</td>
                    {rival ? <><td>{shown(rival, area)}</td><td data-tone={gap?.tone}>{gap?.text}</td></> : null}
                  </tr>
                );
              })}
              <tr>
                <th scope="row" title="平均每道文字题的输出 token">token/题</th>
                <td>{shownTokens(model.tokensPerQuestion)}</td>
                {rival ? <><td>{shownTokens(rival.model.tokensPerQuestion)}</td><td /></> : null}
              </tr>
            </tbody>
          </table>
        </div>
        <footer>
          <ul aria-label="入榜成绩">
            {model.results.map((result) => (
              <li key={result.id} data-off={!result.boards.length || undefined}>
                <span>
                  <b>{suiteName(result.suiteId)}</b>
                  <span>{[cliName(result.cliType), targetDetails({ provider: result.provider, effort: null })].filter(Boolean).join(" · ")}</span>
                  <time dateTime={new Date(result.createdAt).toISOString()}>{formatMoment(result.createdAt)}</time>
                </span>
                <button type="button" onClick={() => onOpenRun(result.runId)}>答题卡</button>
                {onLeave ? <button type="button" disabled={busy} onClick={() => onLeave(result)}>移出天梯</button> : null}
              </li>
            ))}
          </ul>
          {onFill && rung.missing.length ? <button type="button" className="ladder-fill" onClick={onFill}>补测 {rung.missing.length} 题</button> : null}
        </footer>
      </div>
    </dialog>
  );
}
