/** The evaluation that is being set up. */
import {
  BENCHMARK_CLIS,
  MAX_BENCHMARK_TARGETS,
  type BenchmarkChoice,
  type BenchmarkCli,
  type BenchmarkPlan,
  type BenchmarkReport,
  type BenchmarkSettings,
  type BenchmarkSuite,
} from "../../services/benchmarks";
import type { CliParamsPayload } from "../../services/types";
import { effortNames, usedProvider } from "../../utils/cliSelection";
import { normalizeCustomValue } from "../CustomOptionSelect";

export type DraftTarget = BenchmarkChoice & { key: number };
export type Draft = {
  alias: string;
  suiteId: string;
  /** In the order of the suite. */
  questionIds: string[];
  targets: DraftTarget[];
  settings: BenchmarkSettings;
};
/** What the installed CLIs offer to a Bot. Null when that could not be read. */
export type CliOptions = Record<BenchmarkCli, CliParamsPayload | null>;

let lastKey = 0;
const withKey = (choice: BenchmarkChoice): DraftTarget => ({ ...choice, key: ++lastKey });

export const gradedQuestions = (suite: BenchmarkSuite) =>
  suite.families.flatMap((family) => (family.unavailable ? [] : family.questionIds));

const isMissing = (params: CliParamsPayload | null) => params?.availability === "missing" || params?.availability === "unsupported";

/** What the Bot would use for a chat with this CLI. */
export function botChoice(cliType: BenchmarkCli, params: CliParamsPayload | null): BenchmarkChoice {
  return {
    cliType,
    provider: params ? usedProvider(params) : "",
    model: normalizeCustomValue(params?.params.model),
    effort: normalizeCustomValue(params?.params.effort ?? params?.params.reasoning_effort),
  };
}

/** Starts with every CLI that is installed, each as the Bot uses it. */
export function newDraft(alias: string, suite: BenchmarkSuite, options: CliOptions): Draft {
  const installed = BENCHMARK_CLIS.filter((cliType) => !isMissing(options[cliType]));
  return {
    alias,
    suiteId: suite.id,
    questionIds: gradedQuestions(suite),
    targets: (installed.length ? installed : BENCHMARK_CLIS.slice(0, 1)).map((cliType) => withKey(botChoice(cliType, options[cliType]))),
    settings: { executionProfile: "standardized", repetitions: 1, concurrency: 1 },
  };
}

/** The same evaluation once more, with what this program can still ask. */
export function draftOf(run: BenchmarkReport, suites: BenchmarkSuite[], fallback: Draft): Draft {
  const suite = suites.find((item) => item.id === run.suiteId);
  const asked = new Set(run.instances.map((result) => result.questionId));
  return {
    ...fallback,
    ...(suite ? { suiteId: suite.id, questionIds: gradedQuestions(suite).filter((id) => asked.has(id)) } : {}),
    targets: run.targets.map(({ cliType, provider, model, effort }) => withKey({ cliType, provider, model: model || "", effort: effort || "" })),
    settings: run.settings,
  };
}

export function planOf({ suiteId, questionIds, targets, settings }: Draft): BenchmarkPlan {
  return {
    suiteId, questionIds, settings,
    targets: targets.map(({ cliType, provider, model, effort }) => ({ cliType, provider, model, effort })),
  };
}

/** Another service brings its own model, and another Harness model drops an effort that it does not have. */
export function changeTarget(target: DraftTarget, change: Partial<BenchmarkChoice>, options: CliOptions): DraftTarget {
  if (change.cliType && change.cliType !== target.cliType) {
    return { ...botChoice(change.cliType, options[change.cliType]), key: target.key };
  }
  const next = { ...target, ...change };
  const params = options[next.cliType];
  if (!params) return next;
  if (next.provider !== target.provider) {
    const provider = params.providerOptions?.find((item) => item.id === next.provider);
    const first = params.modelOptionsByProvider?.[next.provider]?.[0]?.id;
    next.model = provider?.defaultModel || (next.cliType === "deepseek" && first) || "";
    next.effort = provider?.defaultReasoningEffort || (next.cliType === "deepseek" ? target.effort : "");
  }
  if (next.cliType === "deepseek" && next.model !== target.model && change.effort === undefined) {
    const efforts = effortNames(params, next.model, next.provider);
    if (efforts.length && !efforts.includes(next.effort)) next.effort = "";
  }
  return next;
}

export function addTarget(targets: DraftTarget[], choice: BenchmarkChoice, after = targets.length - 1): DraftTarget[] {
  if (targets.length >= MAX_BENCHMARK_TARGETS) return targets;
  return [...targets.slice(0, after + 1), withKey(choice), ...targets.slice(after + 1)];
}
