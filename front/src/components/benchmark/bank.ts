/** What the questions of the bank are called on the page. */
import type { BenchmarkCli, BenchmarkFamily, BenchmarkSuite } from "../../services/benchmarks";

export type SheetRow = { key: string; number: number };
/** The questions of one kind, printed together on the sheet. */
export type SheetBlock = { key: string; label: string; rows: SheetRow[] };

const FAMILY_NAMES: Record<string, string> = {
  registers: "寄存器推演", gridpaths: "网格路径", lines: "限定写作", exprlang: "表达式求值", shapes: "图形计数",
  tangle: "缠线追踪", dials: "仪表读数", solid_drawing: "看图建模", schedule: "作业排序", relevance: "数据筛选",
  ledger: "账本程序", solid_text: "文字建模", longlog: "长日志",
};

const SUITE_NAMES: Record<string, string> = { "legacy-24": "24 题", "legacy-96": "96 题", "legacy-long": "长日志" };

const CLI_NAMES: Record<BenchmarkCli, string> = { codex: "Codex", claude: "Claude Code", deepseek: "DeepSeek Harness" };

export const suiteName = (suiteId: string) => SUITE_NAMES[suiteId.split("@")[0]] || suiteId;
export const cliName = (cliType: BenchmarkCli) => CLI_NAMES[cliType] || cliType;

/** A target goes by its letter everywhere on the page, like the choices of an answer sheet. */
export const letterOf = (index: number) => String.fromCharCode(65 + index);

/** `registers-2` is the third question of its family, `longlog-1500-2` the third one about 1500 lines. */
export function questionPlace(questionId: string, family: string) {
  const end = questionId.lastIndexOf("-");
  const block = questionId.slice(0, end);
  const lines = block.slice(family.length + 1);
  return {
    block,
    label: `${FAMILY_NAMES[family] || family}${lines ? ` ${lines} 行` : ""}`,
    number: Number(questionId.slice(end + 1)) + 1,
  };
}

/** The blocks of a suite. Those that cannot be graded yet have a reason and come last. */
export function suiteBlocks(suite: BenchmarkSuite) {
  const blocks = new Map<string, SheetBlock & Pick<BenchmarkFamily, "image" | "unavailable">>();
  for (const { id, image, unavailable, questionIds } of suite.families) {
    for (const questionId of questionIds) {
      const { block, label, number } = questionPlace(questionId, id);
      if (!blocks.has(block)) blocks.set(block, { key: block, label, image, unavailable, rows: [] });
      blocks.get(block)!.rows.push({ key: questionId, number });
    }
  }
  return [...blocks.values()].sort((left, right) => Number(Boolean(left.unavailable)) - Number(Boolean(right.unavailable)));
}

const CHECK_NAMES: Record<string, string> = {
  ids: "商品编号", net: "合计", line_count: "行数", commas: "逗号", last_word: "末词长度", no_digits: "不含数字",
};

/** What was graded on its own: a position of the answer, a line, or one rule. */
export function checkName(check: string) {
  return CHECK_NAMES[check] || (/^\d+$/.test(check) ? `第 ${check} 项` : check.replace(/^line_(\d+)$/, "第 $1 行"));
}

const REASONS: Record<string, string> = {
  cli_usage_limit: "额度已用完", cli_balance: "余额不足", cli_auth: "登录或密钥无效", cli_model: "模型不可用",
  cli_busy: "服务繁忙", cli_failed: "CLI 异常退出", incomplete_protocol: "回答不完整", model_token_limit: "超过模型的输出上限",
  benchmark_output_limit: "输出超出限制", benchmark_invalid_output: "CLI 输出无法识别", model_timeout: "超过单题时限",
  host_interrupted: "Orbit 已停止或重启", run_timeout: "超过评测总时限", benchmark_target_changed: "CLI、服务或配置已变更",
  benchmark_bot_changed: "智能体已变更", benchmark_bot_unavailable: "智能体不可用", benchmark_forbidden: "权限已收回",
  bot_forbidden: "权限已收回", expected_single_final_answer: "没有唯一的 ANSWER 行", invalid_number_list: "答案不是要求的数列",
  invalid_endpoint: "答案超出范围", expected_single_line: "答案不是单行", invalid_relevance_object: "答案不是要求的 JSON",
  line_count: "行数不符", invalid_word: "含有无效的词", empty_line: "含有空行",
};

/** A code the page does not know is still better than nothing. */
export const reasonName = (code: string) => REASONS[code] || code;
