import { LoaderCircle, PanelsTopLeft, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import type { BenchmarkWork } from "../../services/benchmarks";
import type { WebBotClient } from "../../services/webBotClient";
import { getErrorMessage } from "../../utils/errorMessage";
import { cliName, questionPlace } from "./bank";
import { Digits } from "./Digits";
import { formatMoment, targetDetails } from "./format";
import { ScoreScale } from "./ScoreScale";
import { WorkPicture } from "./WorkFrame";
import { arrange, batchesOf, bestScore, isBlind, isWaiting } from "./works";
import { WorkViewer } from "./WorkViewer";

type Props = {
  client: WebBotClient;
  /** May score the pages. */
  canRun: boolean;
  /** Of the questions whose answers are pages. */
  families: string[];
  /** The work to open at once. */
  workId?: string;
  onOpenRun: (runId: string) => void;
  /** Sets up an evaluation that makes works. */
  onStart: () => void;
  /** The points of a run have changed. */
  onChanged: () => void;
};

/** A wall with the pages that models have made. People score them, once for everybody, and until all of a batch have a score, no names are shown. */
export function WorksView({ client, canRun, families, workId, onOpenRun, onStart, onChanged }: Props) {
  const [works, setWorks] = useState<BenchmarkWork[] | null>(null);
  const [error, setError] = useState("");
  const [family, setFamily] = useState(families[0]);
  const [open, setOpen] = useState(workId || "");
  /** Batches whose names are shown early. */
  const [named, setNamed] = useState<ReadonlySet<string>>(new Set());

  const load = useCallback(async () => {
    setError("");
    try {
      const next = arrange(await client.benchmarks.works());
      setWorks(next);
      const first = next.find((work) => work.id === workId) || next.find(isWaiting) || next[0];
      if (first) setFamily(first.family);
    } catch (err) {
      setError(getErrorMessage(err, "加载作品失败"));
    }
  }, [client, workId]);
  useEffect(() => { void load(); }, [load]);

  async function rate(work: BenchmarkWork, score: number | null) {
    const show = (value: number | null) => setWorks((known) => known && known.map((item) => (item.id === work.id ? { ...item, score: value } : item)));
    setError("");
    show(score);
    try {
      await client.benchmarks.rate(work.id, score);
      onChanged();
    } catch (err) {
      show(work.score);
      setError(getErrorMessage(err, "保存评分失败"));
    }
  }

  const batches = batchesOf(works || [], family);
  const shown = batches.flatMap((batch) => {
    const hidden = isBlind(batch) && !named.has(batch.key);
    const best = bestScore(batch);
    return batch.works.map((work, index) => ({
      work, number: index + 1, hidden, best: best !== null && work.score === best,
      title: `${labelOf(work.family)} ${hidden ? index + 1 : modelOf(work)}`,
    }));
  });
  const at = shown.findIndex(({ work }) => work.id === open);
  const caption = ({ work, ...rest }: typeof shown[number]) => <Caption key={work.id} work={work} {...rest} onRate={canRun ? (score) => void rate(work, score) : undefined} />;
  return (
    <article className="bench-result" aria-label="作品">
      <header className="bench-result-head">
        <h2>作品</h2>
      </header>
      {error ? <p className="bench-note" data-tone="danger" role="alert">{error}</p> : null}
      {!works && !error ? (
        <p className="bench-wait" role="status"><LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" />正在加载</p>
      ) : null}
      {works?.length ? (
        <div className="bench-reader bench-wall">
          <div className="bench-tabs" role="group" aria-label="题目">
            {families.map((id) => {
              const waiting = works.filter((work) => work.family === id && isWaiting(work)).length;
              return (
                <button key={id} type="button" aria-pressed={id === family} onClick={() => setFamily(id)}>
                  <span>{labelOf(id)}{waiting ? <small>{waiting} 件待评分</small> : null}</span>
                </button>
              );
            })}
          </div>
          {batches.map((batch) => (
            <section key={batch.key} aria-label={formatMoment(batch.createdAt)}>
              <header>
                <h3><time dateTime={new Date(batch.createdAt).toISOString()}>{formatMoment(batch.createdAt)}</time></h3>
                {isBlind(batch) ? (
                  <button type="button" className="bench-key" aria-pressed={named.has(batch.key)}
                    onClick={() => setNamed(new Set(named.has(batch.key) ? [...named].filter((key) => key !== batch.key) : [...named, batch.key]))}>
                    显示模型
                  </button>
                ) : null}
                <button type="button" className="bench-key" onClick={() => onOpenRun(batch.runId)}>答题卡</button>
              </header>
              <ul>
                {shown.filter(({ work }) => batch.works.includes(work)).map((item) => (
                  <li key={item.work.id}>
                    <button type="button" className="bench-open" aria-label={`打开 ${item.title}`} onClick={() => setOpen(item.work.id)}>
                      <WorkPicture src={client.benchmarks.workUrl(item.work.id)} title={item.title} paused={at >= 0} />
                    </button>
                    {caption(item)}
                  </li>
                ))}
              </ul>
            </section>
          ))}
          {batches.length ? null : <p className="bench-ladder-empty">还没有作品</p>}
        </div>
      ) : null}
      {works && !works.length ? (
        <div className="bench-reader bench-ladder-empty">
          <PanelsTopLeft className="h-8 w-8" aria-hidden="true" />
          <p>还没有作品</p>
          {canRun ? <button type="button" className="bench-key" onClick={onStart}>开始评测</button> : null}
        </div>
      ) : null}
      {at >= 0 ? (
        <WorkViewer
          src={client.benchmarks.workUrl(open)}
          title={shown[at].title}
          scrolls={shown[at].work.family === "landing"}
          onPrevious={at ? () => setOpen(shown[at - 1].work.id) : undefined}
          onNext={at < shown.length - 1 ? () => setOpen(shown[at + 1].work.id) : undefined}
          onClose={() => setOpen("")}
        >
          {caption(shown[at])}
        </WorkViewer>
      ) : null}
    </article>
  );
}

const labelOf = (family: string) => questionPlace(`${family}-0`, family).label;
const modelOf = (work: BenchmarkWork) => [work.model || cliName(work.cliType), work.effort].filter(Boolean).join(" ");

/** Whose work it is and its score, the same below a picture and below the open page. */
function Caption({ work, number, hidden, best, title, onRate }: {
  work: BenchmarkWork;
  number: number;
  hidden: boolean;
  /** No other work of its batch has a better score. */
  best: boolean;
  title: string;
  /** Missing without the right to score. */
  onRate?: (score: number | null) => void;
}) {
  const [moved, setMoved] = useState<number | null>(null);
  const wasHidden = useRef(hidden);
  if (hidden) wasHidden.current = true;
  const score = moved ?? work.score;
  const details = targetDetails({ ...work, effort: null });
  return (
    <div className="bench-judge">
      <Digits className="bench-rank" value={number} />
      {hidden ? <span className="bench-blind" role="img" aria-label="模型未公布" /> : (
        <span className="bench-rung-name" data-best={best || undefined} data-revealed={wasHidden.current || undefined}>
          <span className="bench-target-model">{work.model || cliName(work.cliType)}{work.effort ? <i> {work.effort}</i> : null}</span>
          <span className="bench-target-notes"><span>{cliName(work.cliType)}</span>{details ? <span>{details}</span> : null}</span>
        </span>
      )}
      {score === null ? <small>待评分</small> : <Digits value={score} places={3} />}
      {work.score === null || !onRate ? null : (
        <button type="button" className="bench-key" aria-label={`清除 ${title} 的评分`} title="清除评分" onClick={() => onRate(null)}><X aria-hidden="true" /></button>
      )}
      {onRate ? <ScoreScale label={`${title} 的评分`} score={work.score} onMove={setMoved} onScore={onRate} /> : null}
    </div>
  );
}
