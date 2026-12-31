import { useLayoutEffect, useRef, type CSSProperties } from "react";
import type { BenchmarkLadder } from "../../services/benchmarks";
import { boardName, cliName } from "./bank";
import { formatPoints } from "./format";
import { OVERALL, placeBy, shownShare, TOKENS, type Rung } from "./ladder";
import { EASE, isStill } from "./motion";
import { fillOf, vendorOf } from "./vendors";
import { useSize } from "./WorkFrame";

/** The colours of a model for everything below it. */
export const colorsOf = (model: string | null) => {
  const vendor = vendorOf(model);
  return { "--c": vendor.color, "--g": fillOf(vendor) } as CSSProperties;
};
export const shownPercent = (value: number) => (value >= 99.95 ? "100" : value.toFixed(1));
export const shownTokens = (tokens: number | null) => (tokens === null ? "—" : `${(tokens / 1000).toFixed(1)}k`);

export function Medal({ place }: { place: number }) {
  return <i className="ladder-medal" data-place={place}>{place}</i>;
}

type Props = {
  ladder: BenchmarkLadder;
  /** In the order of the table. */
  rungs: Rung[];
  sort: string;
  onSort: (by: string) => void;
  onOpen: (rung: Rung, row: HTMLElement) => void;
};

/** Every model against every area. A click on a head sorts by it, and the rows glide to their new places. */
export function LadderTable({ ladder, rungs, sort, onSort, onOpen }: Props) {
  const cardRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLOListElement>(null);
  /** Where the rows were before the last sorting. */
  const tops = useRef<Map<Element, number> | null>(null);
  const { width } = useSize(cardRef);
  const columns = [{ id: OVERALL, name: "总分" }, ...ladder.areas.map(({ id }) => ({ id, name: boardName(id) })), { id: TOKENS, name: "token/题" }];

  // The mark behind the sorted column, in the head of the table or in the sorter of a narrow page.
  useLayoutEffect(() => {
    for (const mark of cardRef.current!.parentElement!.querySelectorAll<HTMLElement>(".ladder-mark")) {
      const button = mark.parentElement!.querySelector<HTMLElement>(`[data-sort="${sort}"]`)!;
      mark.style.width = `${button.offsetWidth}px`;
      mark.style.translate = `${button.offsetLeft}px`;
    }
  }, [sort, width]);

  useLayoutEffect(() => {
    const before = tops.current;
    tops.current = null;
    if (!before || isStill()) return;
    const rows = [...listRef.current!.children] as HTMLElement[];
    for (const row of rows) for (const running of row.getAnimations()) running.cancel();
    for (const [row, way] of rows.map((item) => [item, before.has(item) ? before.get(item)! - item.getBoundingClientRect().top : null] as const)) {
      // Whoever climbs passes above the others.
      row.style.zIndex = way && way > 0 ? "2" : "";
      if (way === null) row.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 500, easing: "ease-in" });
      else if (way) row.animate([{ translate: `0 ${way}px` }, { translate: "0 0" }], { duration: 600, easing: EASE });
    }
  }, [sort]);

  function choose(by: string) {
    if (by === sort) return;
    tops.current = new Map([...listRef.current!.children].map((row) => [row, row.getBoundingClientRect().top]));
    onSort(by);
  }
  const sorter = columns.map(({ id, name }) => (
    <button key={id} type="button" data-sort={id} aria-pressed={id === sort} onClick={() => choose(id)}
      title={id === TOKENS ? "平均每道文字题的输出 token" : undefined}>{name}</button>
  ));
  const firstOpen = sort === OVERALL ? rungs.find(({ rank }) => !rank) : undefined;
  return (
    <>
      <div className="ladder-sorter" role="group" aria-label="排序"><i className="ladder-mark" />{sorter}</div>
      <div ref={cardRef} className="ladder-card" data-sort={sort}>
        <i className="ladder-mark" />
        <div className="ladder-head" role="group" aria-label="排序"><span /><span>模型</span>{sorter}</div>
        <ol ref={listRef} aria-label="排名">
          {rungs.flatMap((rung, index) => [
            rung === firstOpen ? <li key="open" className="ladder-group">未测完</li> : null,
            <li key={rung.key}>
              <Row rung={rung} ladder={ladder} place={sort !== TOKENS ? placeBy(rung, sort) : rung.model.tokensPerQuestion === null ? null : index + 1} plain={sort === TOKENS} onOpen={(row) => onOpen(rung, row)} />
            </li>,
          ])}
        </ol>
      </div>
      {rungs.some(({ model }) => ladder.areas.some(({ id }) => model.areas[id].open)) ? <p className="ladder-key"><i />未测</p> : null}
    </>
  );
}

function Row({ rung, ladder, place, plain, onOpen }: {
  rung: Rung;
  ladder: BenchmarkLadder;
  place: number | null;
  /** The order says nothing about how good the models are. */
  plain: boolean;
  onOpen: (row: HTMLElement) => void;
}) {
  const { model, share } = rung;
  const clis = [...new Set(model.results.filter(({ boards }) => boards.length).map(({ cliType }) => cliType))];
  return (
    <button type="button" className="ladder-row" data-open={!rung.rank || undefined} style={colorsOf(model.model)} aria-haspopup="dialog"
      aria-label={[rung.rank ? `第 ${rung.rank} 名` : "未测完", model.model, model.effort, `${shownShare(share)}%`].filter(Boolean).join(" ")}
      onClick={(event) => onOpen(event.currentTarget)}>
      <span className="ladder-rank">{place && place <= 3 && !plain ? <Medal place={place} /> : place ?? "–"}</span>
      <span className="ladder-name">
        <b>{model.model}</b>
        <small>{model.effort}{rung.rank ? null : <span> · 未测完</span>}{clis.map((cli) => ` · ${cliName(cli)}`)}</small>
      </span>
      <span className="ladder-total">
        <span className="ladder-value"><b>{shownShare(share)}%</b><small>{formatPoints(model.points)}</small></span>
        <Bar percent={share} />
      </span>
      {ladder.areas.map(({ id, points }) => {
        const area = model.areas[id];
        const own = rung.places[id];
        return own ? (
          <span key={id} className="ladder-cell" data-label={boardName(id)}>
            <span className="ladder-value"><b>{shownPercent((area.points * 100) / points)}</b>{own <= 3 && area.points ? <Medal place={own} /> : null}</span>
            <Bar percent={(area.points * 100) / points} open={(area.open * 100) / points} />
          </span>
        ) : <span key={id} className="ladder-cell" data-none data-label={boardName(id)}>—</span>;
      })}
      <span className="ladder-tokens">{shownTokens(model.tokensPerQuestion)}</span>
    </button>
  );
}

function Bar({ percent, open = 0 }: { percent: number; open?: number }) {
  return <span className="ladder-bar"><i style={{ width: `${percent}%` }} />{open ? <u style={{ width: `${open}%` }} /> : null}</span>;
}
