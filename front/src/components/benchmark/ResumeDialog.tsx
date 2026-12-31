import { useState } from "react";
import type { BenchmarkReport, BenchmarkResult, BenchmarkResume } from "../../services/benchmarks";
import { ChatConfirmDialog } from "../ChatConfirmDialog";
import { letterOf, questionPlace, reasonName } from "./bank";
import { targetName } from "./format";
import { CONCURRENCY, NumberField } from "./NumberField";
import { RESULT_NAMES } from "./results";

type Props = {
  run: BenchmarkReport;
  onChoose: (choice: BenchmarkResume) => void;
  onCancel: () => void;
};

/** Which questions without a result are asked again, and whether they go on in their sessions or start over in new ones. */
export function ResumeDialog({ run, onChoose, onCancel }: Props) {
  const { settings, targets } = run;
  // An older host does not say which questions these are and always asks all of them.
  const open = run.instances.filter(({ continuable }) => continuable !== undefined);
  const [chosen, setChosen] = useState(() => new Set(open.map(({ id }) => id)));
  const [concurrency, setConcurrency] = useState(settings.concurrency);
  const asked = open.filter(({ id }) => chosen.has(id));
  const count = open.length ? asked.length : run.resumable ?? 0;
  const going = open.length ? asked.filter(({ continuable }) => continuable).length : run.continuable ?? 0;
  const lost = count - going;

  const choose = (session: BenchmarkResume["session"]) => onChoose({
    session,
    concurrency: concurrency === settings.concurrency ? undefined : concurrency,
    instanceIds: asked.length === open.length ? undefined : asked.map(({ id }) => id),
  });
  function tick(ids: string[], on: boolean) {
    setChosen((known) => new Set(on ? [...known, ...ids] : [...known].filter((id) => !ids.includes(id))));
  }
  function nameOf({ questionId, family, repetition }: BenchmarkResult) {
    const { label, number } = questionPlace(questionId, family);
    return `${label} ${number}${settings.repetitions > 1 ? ` · 第 ${repetition} 次` : ""}`;
  }

  const groups = targets.map((target, index) => ({
    id: target.id,
    label: targets.length > 1 ? `${letterOf(index)} · ${targetName(target)}` : "全选",
    results: open.filter(({ targetId }) => targetId === target.id),
  })).filter(({ results }) => results.length);
  const choice = {
    label: "继续评测", title: `继续 ${count} 题`, onCancel, disabled: !count,
    children: (
      <>
        {open.length > 1 ? (
          <div className="bench-open">
            {groups.map(({ id, label, results }) => {
              const ids = results.map((result) => result.id);
              const ticked = ids.filter((item) => chosen.has(item)).length;
              return (
                <fieldset key={id} aria-label={label}>
                  <label>
                    <input type="checkbox" checked={ticked === ids.length}
                      ref={(input) => { if (input) input.indeterminate = ticked > 0 && ticked < ids.length; }}
                      onChange={() => tick(ids, ticked < ids.length)} />
                    <b>{label}</b>
                  </label>
                  {results.map((result) => (
                    <label key={result.id}>
                      <input type="checkbox" checked={chosen.has(result.id)} onChange={(event) => tick([result.id], event.target.checked)} />
                      <span>{nameOf(result)}</span>
                      <small>{result.errorCode ? reasonName(result.errorCode) : RESULT_NAMES[result.status]}</small>
                    </label>
                  ))}
                </fieldset>
              );
            })}
          </div>
        ) : null}
        <NumberField label="同时作答" value={concurrency} options={CONCURRENCY} onChange={setConcurrency} />
      </>
    ),
  };
  if (!going) {
    return (
      <ChatConfirmDialog {...choice} description={count ? "没有保留的会话，只能重新开始。" : "没有选择题目。"}
        confirmLabel="新会话重新开始" onConfirm={() => choose("new")} />
    );
  }
  return (
    <ChatConfirmDialog
      {...choice}
      description={lost ? `${going} 题的会话还在，另外 ${lost} 题只能重新开始。` : "出错前的会话都还在。"}
      alternateLabel="新会话重新开始"
      onAlternate={() => choose("new")}
      confirmLabel="在原会话中继续"
      onConfirm={() => choose("same")}
    />
  );
}
