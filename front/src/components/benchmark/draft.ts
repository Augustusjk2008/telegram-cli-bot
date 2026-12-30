/** The evaluation that is being set up. */
import {
  BENCHMARK_CLIS,
  MAX_BENCHMARK_TARGETS,
  type BenchmarkChoice,
  type BenchmarkCli,
  type BenchmarkPlan,
  type BenchmarkReport,
  type BenchmarkRunSummary,
  type BenchmarkSettings,
  type BenchmarkSuite,
  type BenchmarkTarget,
  type CliOptions,
  type LadderModel,
} from "../../services/benchmarks";
import type { CliParamsPayload } from "../../services/types";
import { effortNames, usedProvider } from "../../utils/cliSelection";
import { normalizeCustomValue } from "../CustomOptionSelect";
import { isAnswered } from "./results";

export type DraftTarget = BenchmarkChoice & { key: number };
export type Draft = {
  suiteId: string;
  /** In the order of the suite. */
  questionIds: string[];
  targets: DraftTarget[];
  settings: BenchmarkSettings;
  /** What earlier results have answered already, by target. */
  tested: Record<string, string[]>;
  /** The questions that they took off the sheet. */
  dropped: string[];
};

let lastKey = 0;
const withKey = (choice: BenchmarkChoice): DraftTarget => ({ ...choice, key: ++lastKey });

export const gradedQuestions = (suite: BenchmarkSuite) =>
  suite.families.flatMap((family) => (family.unavailable ? [] : family.questionIds));

/** Projects take so long that two of them run at a time, unless the account wants it otherwise. */
const usualConcurrency = (suite: BenchmarkSuite | undefined) => (suite?.families.some((family) => family.toolPolicy === "project_tools") ? 2 : 1);

export function chooseSuite(draft: Draft, suites: BenchmarkSuite[], suite: BenchmarkSuite): Draft {
  const { settings } = draft;
  const before = usualConcurrency(suites.find((item) => item.id === draft.suiteId));
  return {
    ...draft, suiteId: suite.id, questionIds: gradedQuestions(suite), tested: {}, dropped: [],
    settings: settings.concurrency === before ? { ...settings, concurrency: usualConcurrency(suite) } : settings,
  };
}

const isMissing = (params: CliParamsPayload | null | undefined) => params === undefined || params?.availability === "missing" || params?.availability === "unsupported";

/** What this CLI uses as long as nobody has chosen anything else. */
export function usualChoice(cliType: BenchmarkCli, params: CliParamsPayload | null | undefined): BenchmarkChoice {
  return {
    cliType,
    provider: params ? usedProvider(params) : "",
    model: normalizeCustomValue(params?.params.model),
    effort: normalizeCustomValue(params?.params.effort ?? params?.params.reasoning_effort),
  };
}

const asBefore = ({ cliType, provider, model, effort }: Pick<BenchmarkTarget, "cliType" | "provider" | "model" | "effort">) =>
  withKey({ cliType, provider, model: model || "", effort: effort || "" });

/** Starts with the models of the last run, or else with every CLI that is installed. */
export function newDraft(suite: BenchmarkSuite, options: CliOptions, last?: BenchmarkRunSummary): Draft {
  const before = last?.targets.filter(({ cliType }) => !isMissing(options[cliType])) || [];
  const installed = BENCHMARK_CLIS.filter((cliType) => !isMissing(options[cliType]));
  return {
    suiteId: suite.id,
    questionIds: gradedQuestions(suite),
    targets: before.length ? before.map(asBefore)
      : (installed.length ? installed : BENCHMARK_CLIS.slice(0, 1)).map((cliType) => withKey(usualChoice(cliType, options[cliType]))),
    settings: { executionProfile: "standardized", repetitions: 1, concurrency: 1 },
    tested: {},
    dropped: [],
  };
}

/** The same evaluation once more, with what this program can still ask. */
export function draftOf(run: BenchmarkReport, suites: BenchmarkSuite[], fallback: Draft): Draft {
  const asked = new Set(run.instances.map((result) => result.questionId));
  const left = (item: BenchmarkSuite) => gradedQuestions(item).filter((id) => asked.has(id));
  // The suites that are offered now still have many questions of the older ones.
  const suite = suites.find((item) => item.id === run.suiteId)
    || [...suites].sort((one, other) => left(other).length - left(one).length)[0];
  const questionIds = suite ? left(suite) : [];
  return {
    ...fallback,
    ...(questionIds.length ? { suiteId: suite.id, questionIds } : {}),
    targets: run.targets.map(asBefore),
    settings: run.settings,
    tested: {},
    dropped: [],
  };
}

/** Every question that a target of the run has answered. IDs mean the same question in every suite. */
export function testedQuestions(run: BenchmarkReport, targetId: string) {
  return [...new Set(run.instances.filter((result) => result.targetId === targetId && isAnswered(result.status)).map((result) => result.questionId))];
}

/** Takes off what other results have answered now, and brings back what only the former ones had. Every other choice stays. */
export function leaveOut(draft: Draft, suite: BenchmarkSuite, tested: Draft["tested"]): Draft {
  const before = new Set(Object.values(draft.tested).flat());
  const now = new Set(Object.values(tested).flat());
  const selected = new Set(draft.questionIds);
  const dropped = new Set(draft.dropped);
  for (const id of gradedQuestions(suite)) {
    if (now.has(id) && !before.has(id) && selected.delete(id)) dropped.add(id);
    else if (!now.has(id) && dropped.delete(id)) selected.add(id);
  }
  return { ...draft, questionIds: gradedQuestions(suite).filter((id) => selected.has(id)), tested, dropped: [...dropped] };
}

/** What a model on the ladder has not been asked yet. */
export function draftOfMissing(draft: Draft, suites: BenchmarkSuite[], suiteId: string, questionIds: string[], model: LadderModel): Draft {
  const suite = suites.find((item) => item.id === suiteId)!;
  const missing = new Set(questionIds);
  const next = chooseSuite(draft, suites, suite);
  return { ...next, questionIds: next.questionIds.filter((id) => missing.has(id)), targets: [asBefore(model)] };
}

export function planOf({ suiteId, questionIds, targets, settings }: Draft): BenchmarkPlan {
  return {
    suiteId, questionIds, settings,
    targets: targets.map(({ cliType, provider, model, effort }) => ({ cliType, provider, model, effort })),
  };
}

/** Another service brings its own model, and another model drops a depth that its CLI does not list for it. */
export function changeTarget(target: DraftTarget, change: Partial<BenchmarkChoice>, options: CliOptions): DraftTarget {
  if (change.cliType && change.cliType !== target.cliType) {
    return { ...usualChoice(change.cliType, options[change.cliType]), key: target.key };
  }
  const next = { ...target, ...change };
  const params = options[next.cliType];
  if (!params) return next;
  if (next.provider !== target.provider) {
    const provider = params.providerOptions?.find((item) => item.id === next.provider);
    const first = params.modelOptionsByProvider?.[next.provider]?.[0]?.id;
    // These know a model only at its service, so there always is one.
    const bound = next.cliType === "deepseek" || next.cliType === "opencode";
    next.model = provider?.defaultModel || (bound && first) || "";
    next.effort = provider?.defaultReasoningEffort || (bound ? target.effort : "");
  }
  if (["deepseek", "antigravity", "opencode"].includes(next.cliType) && next.model !== target.model && change.effort === undefined) {
    const efforts = effortNames(params, next.model, next.provider);
    // OpenCode refuses a depth that it does not list, also where it lists none.
    if ((efforts.length || next.cliType === "opencode") && !efforts.includes(next.effort)) next.effort = "";
  }
  return next;
}

export function addTarget(targets: DraftTarget[], choice: BenchmarkChoice, after = targets.length - 1): DraftTarget[] {
  if (targets.length >= MAX_BENCHMARK_TARGETS) return targets;
  return [...targets.slice(0, after + 1), withKey(choice), ...targets.slice(after + 1)];
}
