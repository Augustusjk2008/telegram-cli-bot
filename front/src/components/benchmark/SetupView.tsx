import { Copy, Download, Image, ListX, LoaderCircle, Plus, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import {
  BENCHMARK_CLIS,
  MAX_BENCHMARK_TARGETS,
  type BenchmarkCheck,
  type BenchmarkCli,
  type BenchmarkRunSummary,
  type BenchmarkSettings,
  type BenchmarkSuite,
  type BenchmarkTargetCheck,
  type CliOptions,
} from "../../services/benchmarks";
import { WebApiClientError } from "../../services/types";
import type { WebBotClient } from "../../services/webBotClient";
import { effortNames, modelNames } from "../../utils/cliSelection";
import { getErrorMessage } from "../../utils/errorMessage";
import { CustomOptionSelect } from "../CustomOptionSelect";
import { AnswerSheet, Bubble } from "./AnswerSheet";
import { cliName, letterOf, suiteBlocks, suiteName } from "./bank";
import { addTarget, changeTarget, chooseSuite, gradedQuestions, leaveOut, planOf, testedQuestions, usualChoice, type Draft, type DraftTarget } from "./draft";
import { TestedPicker } from "./TestedPicker";
import { usePolling } from "./usePolling";

type Props = {
  client: WebBotClient;
  suites: BenchmarkSuite[];
  runs: BenchmarkRunSummary[];
  /** Reads older runs. Missing once all are here. */
  onMore?: () => void;
  /** Undefined while the CLIs are read. */
  options: CliOptions | undefined;
  draft: Draft;
  onChange: (draft: Draft) => void;
  onStarted: (runId: string) => void;
};

const REPETITIONS = [1, 2, 3, 5, 10];
const CONCURRENCY = [1, 2, 3, 4];

/** The blank sheet: who is asked, what, and under which conditions. Nothing is sent before it has been checked. */
export function SetupView({ client, suites, runs, onMore, options, draft, onChange, onStarted }: Props) {
  const [busy, setBusy] = useState<"check" | "start" | "read" | "">("");
  const [error, setError] = useState("");
  const [checked, setChecked] = useState<{ plan: string; result: BenchmarkCheck } | null>(null);
  const [downloading, setDownloading] = useState(false);
  const [picking, setPicking] = useState(false);
  const alive = useRef(false);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);
  const suite = suites.find((item) => item.id === draft.suiteId)!;
  const blocks = suiteBlocks(suite);
  const selected = new Set(draft.questionIds);
  const plan = planOf(draft);
  const planKey = JSON.stringify(plan);
  // An answer about another plan says nothing about this one.
  const check = checked?.plan === planKey ? checked.result : null;
  const { settings, targets } = draft;
  const calls = check ? check.calls : targets.length * draft.questionIds.length * settings.repetitions;

  function change(next: Partial<Draft>) {
    setError("");
    onChange({ ...draft, ...next });
  }
  const set = (next: Partial<BenchmarkSettings>) => change({ settings: { ...settings, ...next } });
  const setTarget = (target: DraftTarget) => change({ targets: targets.map((item) => (item.key === target.key ? target : item)) });

  function select(questionIds: string[], on: boolean) {
    const next = new Set(selected);
    questionIds.forEach((id) => (on ? next.add(id) : next.delete(id)));
    change({ questionIds: gradedQuestions(suite).filter((id) => next.has(id)) });
  }

  async function run(kind: "check" | "start" | "read", action: () => Promise<void>, fallback: string) {
    setBusy(kind);
    setError("");
    try {
      await action();
    } catch (err) {
      setError(getErrorMessage(err, fallback));
      // The host refused what it had checked. After a lost connection the same check can still be used.
      if (err instanceof WebApiClientError) setChecked(null);
    } finally {
      setBusy("");
    }
  }

  const checkPlan = () => run("check", async () => {
    setChecked({ plan: planKey, result: await client.benchmarks.check(plan) });
  }, "检查失败");
  const start = () => run("start", async () => {
    onStarted(await client.benchmarks.start(check!.revision!));
  }, "启动评测失败");

  function tick(runId: string, targetId: string, on: boolean) {
    const { [targetId]: _, ...others } = draft.tested;
    if (!on) return change(leaveOut(draft, suite, others));
    void run("read", async () => {
      const report = await client.benchmarks.run(runId);
      // Another draft may have taken the place of this one, once the page has been left.
      if (report && alive.current) change(leaveOut(draft, suite, { ...others, [targetId]: testedQuestions(report, targetId) }));
    }, "读取记录失败");
  }

  async function download() {
    setError("");
    setDownloading(true);
    try {
      await client.benchmarks.downloadSandbox();
    } catch (err) {
      setDownloading(false);
      setError(getErrorMessage(err, "下载失败"));
    }
  }
  usePolling(async () => {
    const box = await client.benchmarks.sandbox().catch(() => null);
    if (!box || box.downloading) return;
    setDownloading(false);
    if (box.state !== "ready") setError(box.error || "下载失败");
    // The plan that asked for it, unless it was changed in the meantime.
    else if (check) await checkPlan();
  }, 2000, downloading);

  const lacking = targets.map((_, index) => new Map(
    check?.targets[index]?.unsupported.flatMap((item) => item.questionIds.map((id) => [id, item.message] as const)),
  ));
  return (
    <div className="bench-setup">
      <fieldset className="bench-form" disabled={busy !== ""}>
        <legend className="sr-only">评测设置</legend>
        <div className="bench-conditions">
          <Choice label="题集" value={suite.id} options={suites.map((item) => [item.id, suiteName(item.id)])}
            onChange={(id) => {
              const next = suites.find((item) => item.id === id)!;
              change(leaveOut(chooseSuite(draft, suites, next), next, draft.tested));
            }} />
          <Choice label="条件" value={settings.executionProfile} options={[["standardized", "统一条件"], ["existing", "沿用我的配置"]]}
            onChange={(executionProfile) => set({ executionProfile })} />
          <NumberField label="重复" value={settings.repetitions} options={REPETITIONS} onChange={(repetitions) => set({ repetitions })} />
          <NumberField label="同时作答" value={settings.concurrency} options={CONCURRENCY} onChange={(concurrency) => set({ concurrency })} />
        </div>

        <ol className="bench-drafts" aria-label="评测对象">
          {targets.map((target, index) => (
            <TargetRow
              key={target.key}
              letter={letterOf(index)}
              target={target}
              options={options}
              check={check?.targets[index]}
              onChange={setTarget}
              onCopy={targets.length < MAX_BENCHMARK_TARGETS ? () => change({ targets: addTarget(targets, target, index) }) : undefined}
              onRemove={targets.length > 1 ? () => change({ targets: targets.filter((item) => item !== target) }) : undefined}
            />
          ))}
        </ol>
        {targets.length < MAX_BENCHMARK_TARGETS ? (
          <button type="button" className="bench-add" disabled={!options}
            onClick={() => change({ targets: addTarget(targets, usualChoice(targets.at(-1)!.cliType, options![targets.at(-1)!.cliType])) })}>
            <Plus className="h-4 w-4" aria-hidden="true" />添加对象
          </button>
        ) : null}

        {runs.length ? (
          <button type="button" className="bench-add" aria-expanded={picking} onClick={() => setPicking(!picking)}>
            <ListX className="h-4 w-4" aria-hidden="true" />去掉已测题目
          </button>
        ) : null}
        {picking ? <TestedPicker runs={runs} tested={draft.tested} questionIds={gradedQuestions(suite)} onTick={tick} onMore={onMore} /> : null}

        <AnswerSheet
          label="题目"
          checking={busy === "check"}
          columns={targets.length}
          blocks={blocks.map((block) => (block.unavailable ? { ...block, rows: [] } : block))}
          markAt={(row, column) => {
            if (!selected.has(row)) return undefined;
            const reason = lacking[column].get(row);
            return { kind: reason ? "skipped" : "queued", label: reason || "" };
          }}
          header={({ key }) => {
            const block = blocks.find((item) => item.key === key)!;
            const ids = block.rows.map((row) => row.key);
            const count = ids.filter((id) => selected.has(id)).length;
            return (
              <label className="bench-block-name" data-off={block.unavailable ? "" : undefined}>
                <input
                  type="checkbox"
                  disabled={Boolean(block.unavailable)}
                  checked={count > 0}
                  ref={(input) => { if (input) input.indeterminate = count > 0 && count < ids.length; }}
                  onChange={() => select(ids, count < ids.length)}
                />
                <span>{block.label}</span>
                {block.image ? <Image className="h-3.5 w-3.5" role="img" aria-label="图片题" /> : null}
                {block.unavailable ? <small>{block.unavailable}</small> : null}
                {block.seconds && block.toolPolicy?.match(/^(project|file)_tools$/) ? <small>限时 {Math.round(block.seconds / 60)} 分钟</small> : null}
              </label>
            );
          }}
          number={(block, row) => (
            <button
              type="button"
              className="bench-number"
              aria-pressed={selected.has(row.key)}
              aria-label={`${block.label} ${row.number}`}
              onClick={() => select([row.key], !selected.has(row.key))}
            >
              {row.number}
            </button>
          )}
        />
      </fieldset>

      <footer className="bench-go">
        <div className="bench-go-notes" aria-live="polite">
          {error ? <p className="bench-note" data-tone="danger">{error}</p> : null}
          {check?.problems.map((problem) => (
            <p key={problem.code} className="bench-note" data-tone="danger">
              {problem.message}
              {problem.code === "docker_no_image" ? (
                <button type="button" className="orbit-btn orbit-btn--secondary orbit-btn--sm" disabled={downloading} onClick={() => void download()}>
                  {downloading ? <LoaderCircle className="h-3.5 w-3.5 animate-spin" aria-hidden="true" /> : <Download className="h-3.5 w-3.5" aria-hidden="true" />}
                  {downloading ? "正在下载" : "下载 45 MB"}
                </button>
              ) : null}
            </p>
          ))}
        </div>
        <p className="bench-calls">
          {check ? "" : "至多 "}<b>{calls}</b> 次调用
        </p>
        {check?.ready ? (
          <button type="button" className="orbit-btn orbit-btn--primary orbit-btn--lg" disabled={busy !== ""} onClick={() => void start()}>
            {busy === "start" ? <LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
            {busy === "start" ? "正在启动" : "开始评测"}
          </button>
        ) : (
          <button type="button" className="orbit-btn orbit-btn--primary orbit-btn--lg" disabled={busy !== "" || !calls} onClick={() => void checkPlan()}>
            {busy === "check" ? <LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
            {busy === "check" ? "正在检查" : check ? "重新检查" : "检查"}
          </button>
        )}
      </footer>
    </div>
  );
}

function Choice<T extends string>({ label, value, options, onChange }: {
  label: string; value: T; options: [T, string][]; onChange: (value: T) => void;
}) {
  return (
    <div className="bench-field">
      <span>{label}</span>
      <div className="orbit-segmented bench-segmented" role="group" aria-label={label}>
        {options.map(([id, name]) => (
          <button key={id} type="button" aria-pressed={id === value} onClick={() => { if (id !== value) onChange(id); }}>{name}</button>
        ))}
      </div>
    </div>
  );
}

function NumberField({ label, value, options, onChange }: { label: string; value: number; options: number[]; onChange: (value: number) => void }) {
  return (
    <label className="bench-field">
      <span>{label}</span>
      <select className="bench-control" value={value} onChange={(event) => onChange(Number(event.target.value))}>
        {[...new Set([...options, value])].sort((left, right) => left - right).map((item) => <option key={item} value={item}>{item}</option>)}
      </select>
    </label>
  );
}

const CHECK_NAMES = { ready: ["可以评测", "success"], limited: ["部分题目", "warning"], blocked: ["无法评测", "danger"] } as const;

function TargetRow({ letter, target, options, check, onChange, onCopy, onRemove }: {
  letter: string;
  target: DraftTarget;
  options: CliOptions | undefined;
  check: BenchmarkTargetCheck | undefined;
  onChange: (target: DraftTarget) => void;
  onCopy?: () => void;
  onRemove?: () => void;
}) {
  const params = options?.[target.cliType];
  const services = params?.providerOptions || [];
  const update = (change: Partial<DraftTarget>) => options && onChange(changeTarget(target, change, options));
  const list = (names: string[]) => names.map((value) => ({ value }));
  return (
    <li className="bench-draft">
      <Bubble letter={letter} kind="passed" className="bench-bubble--key" />
      <div className="bench-draft-fields">
        <select className="bench-control" aria-label={`${letter} 工具`} value={target.cliType} disabled={!options}
          onChange={(event) => update({ cliType: event.target.value as BenchmarkCli })}>
          {BENCHMARK_CLIS.filter((cliType) => cliType === target.cliType || options?.[cliType] !== undefined)
            .map((cliType) => <option key={cliType} value={cliType}>{cliName(cliType)}</option>)}
        </select>
        {services.length ? (
          <select className="bench-control" aria-label={`${letter} 供应商`} value={target.provider}
            onChange={(event) => update({ provider: event.target.value })}>
            {services.some((item) => item.id === target.provider) ? null : <option value={target.provider}>{target.provider || "默认供应商"}</option>}
            {services.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
          </select>
        ) : null}
        <CustomOptionSelect
          label={`${letter} 模型`}
          inputLabel={`${letter} 自定义模型`}
          value={target.model}
          options={params ? list(modelNames(params, target.provider)) : []}
          disabled={!options}
          onCommit={(model) => update({ model })}
          selectClassName="bench-control bench-control--model"
          inputClassName="bench-control bench-control--model"
        />
        <CustomOptionSelect
          label={`${letter} 思考深度`}
          inputLabel={`${letter} 自定义思考深度`}
          value={target.effort}
          options={params ? list(effortNames(params, target.model, target.provider)) : []}
          disabled={!options}
          onCommit={(effort) => update({ effort })}
          selectClassName="bench-control"
          inputClassName="bench-control"
        />
      </div>
      <div className="bench-draft-actions">
        <button type="button" className="orbit-btn orbit-btn--ghost orbit-btn--icon orbit-btn--sm" aria-label={`复制 ${letter}`} title="复制" disabled={!onCopy} onClick={onCopy}>
          <Copy className="h-4 w-4" aria-hidden="true" />
        </button>
        <button type="button" className="orbit-btn orbit-btn--ghost orbit-btn--icon orbit-btn--sm" aria-label={`移除 ${letter}`} title="移除" disabled={!onRemove} onClick={onRemove}>
          <Trash2 className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
      {check ? (
        <ul className="bench-findings">
          <li>
            <span className="orbit-chip" data-tone={CHECK_NAMES[check.status][1]}>{CHECK_NAMES[check.status][0]}</span>
            {check.resolved ? `${check.calls} 次调用 · ${cliName(target.cliType)} ${check.resolved.cliVersion || ""}` : null}
          </li>
          {check.problems.map((item) => <li key={item.code} data-tone="danger">{item.message}</li>)}
          {check.unsupported.map((item) => <li key={item.message} data-tone="warning">{item.questionIds.length} 题不发送：{item.message}</li>)}
          {check.warnings.map((item) => <li key={item.code} data-tone="warning">{item.message}</li>)}
        </ul>
      ) : null}
    </li>
  );
}
