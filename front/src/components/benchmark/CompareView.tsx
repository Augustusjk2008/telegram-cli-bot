import { LoaderCircle } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { BenchmarkReport, BenchmarkSuite } from "../../services/benchmarks";
import type { WebBotClient } from "../../services/webBotClient";
import { getErrorMessage } from "../../utils/errorMessage";
import { buildSheet } from "./results";
import { ResultSheet } from "./ResultSheet";

export type Pick = { runId: string; targetId: string };

/** Targets of any runs side by side, by the questions that all of them were asked. */
export function CompareView({ client, suites, picks, onWork }: {
  client: WebBotClient;
  suites: BenchmarkSuite[];
  picks: Pick[];
  onWork: (workId: string) => void;
}) {
  const [runs, setRuns] = useState<Map<string, BenchmarkReport> | null>(null);
  const [error, setError] = useState("");
  const runIds = [...new Set(picks.map((pick) => pick.runId))].join(" ");

  useEffect(() => {
    let current = true;
    setError("");
    Promise.all(runIds.split(" ").map((id) => client.benchmarks.run(id))).then(
      (reports) => { if (current) setRuns(new Map(reports.map((report) => [report!.id, report!]))); },
      (err) => { if (current) setError(getErrorMessage(err, "加载评测失败")); },
    );
    return () => { current = false; };
  }, [client, runIds]);

  const sheet = useMemo(() => runs && buildSheet(picks.flatMap(({ runId, targetId }) => {
    const run = runs.get(runId);
    return run ? [{ run, targetId }] : [];
  }), true), [picks, runs]);
  const shared = sheet?.blocks.reduce((sum, block) => sum + block.rows.length, 0) ?? 0;
  return (
    <article className="bench-result" aria-label="对比">
      <header className="bench-result-head">
        <h2>对比</h2>
        {sheet ? <p className="bench-result-notes"><span>{shared ? `${shared} 道共同题目` : "没有共同题目"}</span></p> : null}
      </header>
      {error ? <p className="bench-note" data-tone="danger" role="alert">{error}</p> : null}
      {!sheet && !error ? (
        <p className="bench-wait" role="status"><LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" />正在加载</p>
      ) : null}
      {sheet && shared ? <ResultSheet client={client} suites={suites} sheet={sheet} dated onWork={onWork} /> : null}
    </article>
  );
}
