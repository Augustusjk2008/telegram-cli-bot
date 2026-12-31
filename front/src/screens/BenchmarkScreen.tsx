import { ArrowLeft, ChartBarDecreasing, Download, LoaderCircle, PanelsTopLeft, Plus, Upload } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { chooseSuite, draftOf, draftOfMissing, leaveOut, newDraft, type Draft } from "../components/benchmark/draft";
import { ChatConfirmDialog } from "../components/ChatConfirmDialog";
import { CompareView, type Pick } from "../components/benchmark/CompareView";
import { suiteName } from "../components/benchmark/bank";
import { fileStamp, formatMoment } from "../components/benchmark/format";
import { isActive } from "../components/benchmark/results";
import { LadderView } from "../components/benchmark/LadderView";
import { ResumeDialog } from "../components/benchmark/ResumeDialog";
import { RunList } from "../components/benchmark/RunList";
import { RunView } from "../components/benchmark/RunView";
import { SetupView } from "../components/benchmark/SetupView";
import { WorksView } from "../components/benchmark/WorksView";
import { usePolling } from "../components/benchmark/usePolling";
import "../components/benchmark/benchmark.css";
import type { BenchmarkReport, BenchmarkResume, BenchmarkRunSummary, BenchmarkSuite, CliOptions } from "../services/benchmarks";
import type { WebBotClient } from "../services/webBotClient";
import { downloadBlob } from "../utils/conversationExport";
import { getErrorMessage } from "../utils/errorMessage";

type Props = {
  client: WebBotClient;
  /** Everybody sees the same records and the same ladder. Without the right to run evaluations that is all. */
  canRun: boolean;
  onClose: () => void;
};

type View = { kind: "setup" } | { kind: "ladder" } | { kind: "works"; workId?: string }
  | { kind: "run"; runId: string; resumed?: number } | { kind: "compare"; picks: Pick[] };

/** Puts the questions of the bank to the installed CLIs and compares what they answered. */
export function BenchmarkScreen({ client, canRun, onClose }: Props) {
  const home: View = canRun ? { kind: "setup" } : { kind: "ladder" };
  const [suites, setSuites] = useState<BenchmarkSuite[] | null>(null);
  const [error, setError] = useState("");
  const [options, setOptions] = useState<CliOptions>();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [runs, setRuns] = useState<BenchmarkRunSummary[]>([]);
  const [more, setMore] = useState(false);
  const [view, setView] = useState<View>(home);
  const [picks, setPicks] = useState<Pick[]>([]);
  /** Narrow pages show either the list or what is next to it. */
  const [listOpen, setListOpen] = useState(false);
  const [removing, setRemoving] = useState("");
  const [resuming, setResuming] = useState("");
  const [choosing, setChoosing] = useState<BenchmarkReport | null>(null);
  const [listError, setListError] = useState("");
  /** Which way a file is on its way. */
  const [moving, setMoving] = useState<"" | "import" | "export">("");
  const [moved, setMoved] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  const pageRef = useRef<HTMLDivElement>(null);

  const loadRuns = useCallback(async (offset = 0) => {
    const page = await client.benchmarks.runs(offset);
    setRuns((known) => {
      // Reading the newest ones again keeps the older ones that were asked for.
      const fresh = new Set(page.runs.map((run) => run.id));
      const oldest = page.runs.at(-1);
      return offset || !page.more || !oldest ? [...(offset ? known.filter((run) => !fresh.has(run.id)) : []), ...page.runs]
        : [...page.runs, ...known.filter((run) => !fresh.has(run.id) && run.createdAt <= oldest.createdAt)];
    });
    if (offset || !page.more) setMore(page.more);
    return page;
  }, [client]);

  const load = useCallback(async () => {
    setError("");
    try {
      // The CLIs take longest to answer, and the older runs do not have to wait for them.
      if (canRun) void client.benchmarks.options().then(setOptions, (err) => setError(getErrorMessage(err, "读取 CLI 失败")));
      const [bank, page] = await Promise.all([client.benchmarks.suites(), loadRuns()]);
      setSuites(bank);
      setMore(page.more);
      const active = page.runs.find((run) => isActive(run.status));
      // Whoever has gone elsewhere in the meantime stays there.
      if (active) setView((known) => (known.kind === home.kind ? { kind: "run", runId: active.id } : known));
    } catch (err) {
      setError(getErrorMessage(err, "加载模型评测失败"));
    }
  }, [canRun, client, loadRuns]);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    if (!draft && suites?.length && options) setDraft(newDraft(suites[0], options, runs[0]));
  }, [draft, options, runs, suites]);

  // Others start and change evaluations as well.
  usePolling(async () => { await loadRuns().catch(() => undefined); }, runs.some((run) => isActive(run.status)) ? 5000 : 30_000, Boolean(suites));

  useEffect(() => {
    pageRef.current?.focus();
    // The workbench below stays as it is, and so its shortcuts have to stay out of reach.
    const keepShortcuts = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey) event.stopPropagation();
    };
    window.addEventListener("keydown", keepShortcuts, true);
    return () => window.removeEventListener("keydown", keepShortcuts, true);
  }, []);

  function show(next: View) {
    setView(next);
    setListOpen(false);
  }
  const refresh = () => void loadRuns().catch(() => undefined);

  async function remove(runId: string) {
    setRemoving("");
    setListError("");
    try {
      await client.benchmarks.remove(runId);
    } catch (err) {
      setListError(getErrorMessage(err, "删除失败"));
      return;
    }
    setRuns((known) => known.filter((run) => run.id !== runId));
    setPicks((known) => known.filter((pick) => pick.runId !== runId));
    // Its row is gone, so nobody could take it back any more.
    const gone = new Set(runs.find((run) => run.id === runId)?.targets.map(({ id }) => id));
    setDraft((known) => known && leaveOut(known, suites!.find(({ id }) => id === known.suiteId)!,
      Object.fromEntries(Object.entries(known.tested).filter(([id]) => !gone.has(id)))));
    // A comparison that shows the run goes with it.
    setView((known) => (known.kind === "run" && known.runId === runId
      || known.kind === "compare" && known.picks.some((pick) => pick.runId === runId) ? home : known));
  }

  /** The list does not know the questions of a run. */
  async function choose(runId: string) {
    setResuming(runId);
    setListError("");
    try {
      const run = await client.benchmarks.run(runId);
      // Somebody else can have been faster.
      if (run?.resumable) setChoosing(run);
      else openRun(runId);
    } catch (err) {
      setListError(getErrorMessage(err, "加载评测失败"));
    } finally {
      setResuming("");
    }
  }

  async function resume(runId: string, choice: BenchmarkResume) {
    setChoosing(null);
    setResuming(runId);
    setListError("");
    try {
      const { revision } = await client.benchmarks.resume(runId, choice);
      refresh();
      show({ kind: "run", runId, resumed: revision });
    } catch (err) {
      setListError(getErrorMessage(err, "继续失败"));
    } finally {
      setResuming("");
    }
  }

  const pickedRuns = [...new Set(picks.map((pick) => pick.runId))];
  const save = async (runIds: string[]) => downloadBlob(`模型评测-${fileStamp(new Date())}.zip`, await client.benchmarks.exportRuns(runIds));

  async function move(way: "import" | "export", action: () => Promise<void>) {
    setMoving(way);
    setMoved("");
    setListError("");
    try {
      await action();
    } catch (err) {
      setListError(getErrorMessage(err, way === "import" ? "导入失败" : "导出失败"));
    } finally {
      setMoving("");
    }
  }
  const importFile = (file: File) => move("import", async () => {
    const { imported, existing } = await client.benchmarks.importRuns(file);
    setMoved([imported.length ? `已导入 ${imported.length} 条` : "", existing.length ? `${existing.length} 条已存在` : ""].filter(Boolean).join("，"));
    if (!imported.length) return;
    // They can be of any age, also between those that were read already.
    const page = await client.benchmarks.runs();
    setRuns(page.runs);
    setMore(page.more);
  });
  const removed = runs.find((run) => run.id === removing);
  const pages = new Set(suites?.flatMap((suite) => suite.families.filter((family) => family.toolPolicy === "file_tools").map(({ id }) => id)));
  const unscored = runs.flatMap((run) => run.targets).reduce((sum, target) => sum + (target.counts.submitted || 0), 0);
  const readOlder = () => void loadRuns(runs.length).catch((err) => setError(getErrorMessage(err, "加载记录失败")));
  const compare = (chosen: Pick[]) => show({ kind: "compare", picks: chosen });
  const openRun = (runId: string) => show({ kind: "run", runId });
  const openWork = (workId?: string) => show({ kind: "works", workId });
  function prepare(next: (draft: Draft, suites: BenchmarkSuite[]) => Draft) {
    if (draft && suites) setDraft(next(draft, suites));
    show({ kind: "setup" });
  }

  let main;
  if (view.kind === "run") {
    main = (
      <RunView
        key={`${view.runId} ${view.resumed ?? ""}`}
        client={client}
        canRun={canRun}
        runId={view.runId}
        runs={runs}
        suites={suites || []}
        onChanged={refresh}
        onWork={openWork}
        onCompare={compare}
        onAgain={(run) => prepare((known, all) => draftOf(run, all, known))}
        onExport={() => save([view.runId])}
        onRemove={() => setRemoving(view.runId)}
      />
    );
  } else if (view.kind === "compare") {
    main = <CompareView client={client} suites={suites || []} picks={view.picks} onWork={openWork} />;
  } else if (view.kind === "works") {
    main = (
      <WorksView key={view.workId} client={client} canRun={canRun} families={[...pages]} workId={view.workId} onOpenRun={openRun} onChanged={refresh}
        onStart={() => prepare((known, all) => chooseSuite(known, all, all.find((suite) => suite.families.some(({ id }) => pages.has(id)))!))} />
    );
  } else if (view.kind === "ladder") {
    main = (
      <LadderView
        client={client}
        canRun={canRun}
        runs={runs}
        onMore={more ? readOlder : undefined}
        onOpen={openRun}
        onChanged={refresh}
        onStart={(suiteId, rung) => prepare((known, all) => (rung ? draftOfMissing(known, all, suiteId, rung.missing, rung.model)
          : chooseSuite(known, all, all.find(({ id }) => id === suiteId)!)))}
      />
    );
  } else if (error) {
    main = (
      <div className="bench-empty">
        <p role="alert">{error}</p>
        <button type="button" className="orbit-btn orbit-btn--secondary" onClick={() => void load()}>重试</button>
      </div>
    );
  } else if (!draft || !suites) {
    main = <p className="bench-wait" role="status"><LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" />正在读取题库和 CLI</p>;
  } else {
    main = (
      <SetupView client={client} suites={suites} runs={runs} onMore={more ? readOlder : undefined} options={options} draft={draft} onChange={setDraft}
        onStarted={(runId) => { refresh(); openRun(runId); }} />
    );
  }

  return (
    <div ref={pageRef} role="dialog" aria-modal="true" aria-label="模型评测" tabIndex={-1} className="bench" data-list-open={listOpen || undefined}>
      <header className="bench-bar">
        <button type="button" className="orbit-btn orbit-btn--ghost bench-back" aria-label="返回" onClick={onClose}>
          <ArrowLeft className="h-4 w-4" aria-hidden="true" /><span>返回</span>
        </button>
        <h1>模型评测</h1>
        <button type="button" className="orbit-btn orbit-btn--ghost bench-list-toggle" aria-pressed={listOpen} onClick={() => setListOpen(!listOpen)}>
          记录
        </button>
        <button type="button" className="orbit-btn orbit-btn--secondary" aria-pressed={view.kind === "ladder" && !listOpen} onClick={() => show({ kind: "ladder" })}>
          <ChartBarDecreasing className="h-4 w-4" aria-hidden="true" />天梯
        </button>
        {pages.size ? (
          <button type="button" className="orbit-btn orbit-btn--secondary" aria-pressed={view.kind === "works" && !listOpen} onClick={() => openWork()}>
            <PanelsTopLeft className="h-4 w-4" aria-hidden="true" />作品{canRun && unscored ? <b className="bench-count" aria-label={`${unscored} 件待评分`}>{unscored}</b> : null}
          </button>
        ) : null}
        {canRun ? (
          <button type="button" className="orbit-btn orbit-btn--secondary" aria-pressed={view.kind === "setup" && !listOpen} onClick={() => show({ kind: "setup" })}>
            <Plus className="h-4 w-4" aria-hidden="true" />新评测
          </button>
        ) : null}
      </header>
      <div className="bench-body">
        <nav className="bench-runs" aria-label="评测记录">
          {suites ? (
            <div className="bench-list-tools">
              {canRun ? (
                <button type="button" className="orbit-btn orbit-btn--ghost" disabled={Boolean(moving)} onClick={() => fileRef.current?.click()}>
                  {moving === "import" ? <LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Upload className="h-4 w-4" aria-hidden="true" />}导入
                </button>
              ) : null}
              <button type="button" className="orbit-btn orbit-btn--ghost" disabled={Boolean(moving) || runs.every((run) => isActive(run.status))}
                onClick={() => void move("export", () => save(pickedRuns))}>
                {moving === "export" ? <LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Download className="h-4 w-4" aria-hidden="true" />}
                {pickedRuns.length ? `导出 ${pickedRuns.length} 条` : "导出全部"}
              </button>
              <input ref={fileRef} type="file" accept=".zip,application/zip" hidden aria-label="评测记录文件" onChange={(event) => {
                const file = event.target.files?.[0];
                // The same file can be chosen again.
                event.target.value = "";
                if (file) void importFile(file);
              }} />
            </div>
          ) : null}
          {moved ? <p className="bench-note" role="status">{moved}</p> : null}
          {listError ? <p className="bench-note" data-tone="danger" role="alert">{listError}</p> : null}
          {suites ? (
            <RunList
              runs={runs}
              more={more}
              openRunId={view.kind === "run" ? view.runId : ""}
              picks={picks}
              canRun={canRun}
              resuming={resuming}
              onResume={(runId) => void choose(runId)}
              onOpen={openRun}
              onRemove={setRemoving}
              onPick={setPicks}
              onCompare={() => compare(picks)}
              onMore={readOlder}
            />
          ) : null}
        </nav>
        <main className="bench-main">{main}</main>
      </div>
      {choosing ? <ResumeDialog run={choosing} onCancel={() => setChoosing(null)} onChoose={(choice) => void resume(choosing.id, choice)} /> : null}
      {removed ? (
        <ChatConfirmDialog label="删除评测" title="删除评测？" confirmLabel="删除" tone="danger"
          description={`${suiteName(removed.suiteId)}（${formatMoment(removed.createdAt)}）的题目结果和回答会一并删除，无法恢复。`}
          onCancel={() => setRemoving("")} onConfirm={() => void remove(removed.id)} />
      ) : null}
    </div>
  );
}
