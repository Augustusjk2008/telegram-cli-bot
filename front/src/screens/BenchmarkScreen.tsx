import { ArrowLeft, LoaderCircle, Plus } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { newDraft, draftOf, type CliOptions, type Draft } from "../components/benchmark/draft";
import { CompareView, type Pick } from "../components/benchmark/CompareView";
import { isActive } from "../components/benchmark/results";
import { RunList } from "../components/benchmark/RunList";
import { RunView } from "../components/benchmark/RunView";
import { SetupView } from "../components/benchmark/SetupView";
import { usePolling } from "../components/benchmark/usePolling";
import "../components/benchmark/benchmark.css";
import { BENCHMARK_CLIS, type BenchmarkRunSummary, type BenchmarkSuite } from "../services/benchmarks";
import type { BotSummary } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";
import { botDisplayNameFor } from "../utils/botDisplayName";
import { getErrorMessage } from "../utils/errorMessage";

type Props = {
  client: WebBotClient;
  bots: BotSummary[];
  /** The Bot that the page was opened from. */
  botAlias: string;
  onClose: () => void;
};

type View = { kind: "setup" } | { kind: "run"; runId: string } | { kind: "compare"; picks: Pick[] };

/** An evaluation needs a Bot of this host that the account can use. */
const canBeEvaluated = (bot: BotSummary) => bot.canOperate !== false && !bot.remoteWorkspace && !bot.archived;

/** What the installed CLIs offer to a Bot. Undefined while that is being read. */
function useCliOptions(client: WebBotClient, botAlias: string) {
  const [known, setKnown] = useState<{ botAlias: string; options: CliOptions } | null>(null);
  useEffect(() => {
    if (!botAlias) return;
    let current = true;
    void Promise.all(BENCHMARK_CLIS.map((cliType) => client.getCliParams(botAlias, cliType).catch(() => null))).then((params) => {
      if (!current) return;
      setKnown({ botAlias, options: Object.fromEntries(BENCHMARK_CLIS.map((cliType, index) => [cliType, params[index]])) as CliOptions });
    });
    return () => { current = false; };
  }, [botAlias, client]);
  return known?.botAlias === botAlias ? known.options : undefined;
}

/** Puts the questions of the bank to the installed CLIs and compares what they answered. */
export function BenchmarkScreen({ client, bots, botAlias, onClose }: Props) {
  const usable = bots.filter(canBeEvaluated);
  const [suites, setSuites] = useState<BenchmarkSuite[] | null>(null);
  const [error, setError] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [runs, setRuns] = useState<BenchmarkRunSummary[]>([]);
  const [more, setMore] = useState(false);
  const [view, setView] = useState<View>({ kind: "setup" });
  const [picks, setPicks] = useState<Pick[]>([]);
  /** Narrow pages show either the list or what is next to it. */
  const [listOpen, setListOpen] = useState(false);
  const pageRef = useRef<HTMLDivElement>(null);
  const alias = draft?.alias || (usable.find((bot) => bot.alias === botAlias) || usable[0])?.alias || "";
  const options = useCliOptions(client, alias);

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
      const [bank, page] = await Promise.all([client.benchmarks.suites(), loadRuns()]);
      setSuites(bank);
      setMore(page.more);
      const active = page.runs.find((run) => isActive(run.status));
      if (active) setView({ kind: "run", runId: active.id });
    } catch (err) {
      setError(getErrorMessage(err, "加载模型评测失败"));
    }
  }, [client, loadRuns]);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    if (!draft && suites?.length && options) setDraft(newDraft(alias, suites[0], options));
  }, [alias, draft, options, suites]);

  usePolling(async () => { await loadRuns().catch(() => undefined); }, 5000, runs.some((run) => isActive(run.status)));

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

  let main;
  if (view.kind === "run") {
    main = (
      <RunView
        key={view.runId}
        client={client}
        runId={view.runId}
        botName={(name) => botDisplayNameFor(bots, name)}
        onChanged={refresh}
        onAgain={(run) => {
          if (!draft || !suites) return;
          setDraft(draftOf(run, suites, draft));
          show({ kind: "setup" });
        }}
        onRemoved={() => {
          setRuns((known) => known.filter((run) => run.id !== view.runId));
          setPicks((known) => known.filter((pick) => pick.runId !== view.runId));
          show({ kind: "setup" });
        }}
      />
    );
  } else if (view.kind === "compare") {
    main = <CompareView client={client} picks={view.picks} />;
  } else if (error) {
    main = (
      <div className="bench-empty">
        <p role="alert">{error}</p>
        <button type="button" className="orbit-btn orbit-btn--secondary" onClick={() => void load()}>重试</button>
      </div>
    );
  } else if (!usable.length) {
    main = <p className="bench-empty">没有可用于评测的本地智能体</p>;
  } else if (!draft || !suites) {
    main = <p className="bench-wait" role="status"><LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" />正在读取题库和 CLI</p>;
  } else {
    main = (
      <SetupView client={client} suites={suites} bots={usable} options={options} draft={draft} onChange={setDraft}
        onStarted={(runId) => { refresh(); show({ kind: "run", runId }); }} />
    );
  }

  return (
    <div ref={pageRef} role="dialog" aria-modal="true" aria-label="模型评测" tabIndex={-1} className="bench" data-list-open={listOpen || undefined}>
      <header className="bench-bar">
        <button type="button" className="orbit-btn orbit-btn--ghost" onClick={onClose}>
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />返回
        </button>
        <h1>模型评测</h1>
        <button type="button" className="orbit-btn orbit-btn--ghost bench-list-toggle" aria-pressed={listOpen} onClick={() => setListOpen(!listOpen)}>
          记录
        </button>
        <button type="button" className="orbit-btn orbit-btn--secondary" aria-pressed={view.kind === "setup" && !listOpen} onClick={() => show({ kind: "setup" })}>
          <Plus className="h-4 w-4" aria-hidden="true" />新评测
        </button>
      </header>
      <div className="bench-body">
        <nav className="bench-runs" aria-label="评测记录">
          {suites ? (
            <RunList
              runs={runs}
              more={more}
              openRunId={view.kind === "run" ? view.runId : ""}
              picks={picks}
              onOpen={(runId) => show({ kind: "run", runId })}
              onPick={setPicks}
              onCompare={() => show({ kind: "compare", picks })}
              onMore={() => void loadRuns(runs.length).catch((err) => setError(getErrorMessage(err, "加载记录失败")))}
            />
          ) : null}
        </nav>
        <main className="bench-main">{main}</main>
      </div>
    </div>
  );
}
