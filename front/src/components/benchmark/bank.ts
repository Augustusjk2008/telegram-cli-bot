/** What the questions of the bank are called on the page. */
import type { BenchmarkCli, BenchmarkFamily, BenchmarkSuite } from "../../services/benchmarks";

export type SheetRow = { key: string; number: number };
/** The questions of one kind, printed together on the sheet. */
export type SheetBlock = { key: string; label: string; rows: SheetRow[] };

const FAMILY_NAMES: Record<string, string> = {
  registers: "寄存器推演", gridpaths: "网格路径", lines: "限定写作", exprlang: "表达式求值", shapes: "图形计数",
  tangle: "缠线追踪", dials: "仪表读数", solid_drawing: "看图建模", schedule: "作业排序", relevance: "数据筛选",
  ledger: "账本程序", solid_text: "文字建模", longlog: "长日志",
  machine: "未知指令", conflict: "规则冲突", journal: "残缺流水", folding: "翻滚立方", circuit: "看图走线", wiring: "照表走线",
  revisions: "多次改口", repair: "最少修复", evidence: "时钟证词", exprvalue: "陌生运算", views: "三面投影",
  threads: "线程交错", mutants: "变异测试", alias: "共享对象", policy: "权限裁决", records: "标签排单",
  rotor: "回流开关", ricochet: "滑行机器人", towers: "楼群视线", matches: "正则计数", steps: "循环求值", cipher: "逆推密钥",
  maze: "分隔迷宫", gears: "齿轮传动", differ: "双图找异", typeset: "窄栏排版",
  draft: "先决轮选", twenty: "二十格记录", swaps: "邻值互换", vigil: "九铃守夜",
  strands: "缠绕曲线", guests: "最大宾客", flowshop: "五机排程", unlock: "解锁轮取", network: "残缺排序网", scribe: "逐字改稿",
  part: "工程图建模", rebuild: "双视还原", turn: "空间旋转", twins: "旋转配对", assembly: "积木拼装", snake: "折叠链条",
  shadow: "影子造型", links: "闭环相扣", slices: "斜切截面", "facts-zh": "中文知识", "facts-en": "英文知识",
  "tarn-64k": "长程序 64K", "tarn-200k": "长程序 200K", "tarn-400k": "长程序 400K",
  window: "会话窗口", wal: "预写日志", dunlin: "SQL 数据库", landing: "产品网页", pelican: "骑车的鹈鹕",
  kiln: "窑炉排产", scales: "天平装车", mosaic: "十格细读", census: "自述文本", crossword: "纵横填字", news: "2026 时事",
};

const SUITE_NAMES: Record<string, string> = {
  quick: "快速 12 题", reasoning: "推理 18 题", coding: "编程 17 题", seeing: "视觉空间 34 题", instructions: "指令 14 题",
  knowledge: "知识 20 题", attention: "注意力 9 题", design: "设计 2 题", summit: "挑战 5 题", all: "全部 119 题",
  // Only older runs have these.
  full: "完整 60 题", "space-facts": "空间与知识 40 题", projects: "项目与网页 5 题", "all@1.0": "旧版全部 105 题", "all@1.1": "旧版全部 114 题",
  "all@1.2": "旧版全部 119 题", "summit@1.0": "旧版挑战 5 题",
  "quick@1.0": "旧版快速 12 题", "full@1.0": "旧版完整 57 题",
  core: "旧版 12 题", challenge: "旧版挑战 41 题", "challenge@1.0": "旧版挑战 27 题", "legacy-24": "旧版 24 题", "legacy-96": "旧版 96 题", "legacy-long": "长日志",
};

/** The overall board comes first, and efficiency only counts there. */
const BOARD_NAMES: Record<string, string> = {
  overall: "总榜", reasoning: "推理", coding: "编程", seeing: "视觉空间", instructions: "指令", knowledge: "知识", attention: "注意力", design: "设计", summit: "挑战", efficiency: "效率",
};

const CLI_NAMES: Record<BenchmarkCli, string> = {
  codex: "Codex", claude: "Claude Code", deepseek: "DeepSeek Harness", antigravity: "Antigravity", opencode: "OpenCode",
};

export const suiteName = (suiteId: string) => SUITE_NAMES[suiteId] || SUITE_NAMES[suiteId.split("@")[0]] || suiteId;
export const cliName = (cliType: BenchmarkCli) => CLI_NAMES[cliType] || cliType;

/** Of a board, or of the suite that has its questions. */
export const boardName = (id: string) => BOARD_NAMES[id.split("@")[0]] || suiteName(id);

/** A target goes by its letter everywhere on the page, like the choices of an answer sheet. */
export const letterOf = (index: number) => String.fromCharCode(65 + index);

/** `registers-2` is the third question of its family, `longlog-1500-2` the third one about 1500 lines, `facts-zh-2` the third sheet in Chinese. */
export function questionPlace(questionId: string, family: string) {
  const end = questionId.lastIndexOf("-");
  const block = questionId.slice(0, end);
  const lines = block.slice(family.length + 1);
  return {
    block,
    label: FAMILY_NAMES[block] || `${FAMILY_NAMES[family] || family}${lines ? ` ${lines} 行` : ""}`,
    number: Number(questionId.slice(end + 1)) + 1,
  };
}

/** The blocks of a suite. Those that cannot be graded yet have a reason and come last. */
export function suiteBlocks(suite: BenchmarkSuite) {
  const blocks = new Map<string, SheetBlock & Pick<BenchmarkFamily, "image" | "unavailable" | "toolPolicy" | "seconds">>();
  for (const { questionIds, ...family } of suite.families) {
    for (const questionId of questionIds) {
      const { block, label, number } = questionPlace(questionId, family.id);
      if (!blocks.has(block)) blocks.set(block, { ...family, key: block, label, rows: [] });
      blocks.get(block)!.rows.push({ key: questionId, number });
    }
  }
  return [...blocks.values()].sort((left, right) => Number(Boolean(left.unavailable)) - Number(Boolean(right.unavailable)));
}

const CHECK_NAMES: Record<string, string> = {
  ids: "商品编号", net: "合计", line_count: "行数", commas: "逗号", last_word: "末词长度", no_digits: "不含数字",
  undetermined: "无法确定的状态", conflict: "冲突的规则", drop: "舍弃的规则", cost: "代价", order: "顺序", delay: "延误",
  refused: "被拒绝的条目", balances: "余额", replay: "重放后的余额", up: "字母朝向", never: "未触地的面", exits: "出口", filled: "实心开关",
  edits: "修改", fails: "反例", returns: "返回值", still: "仍出错的输入", answers: "判断", gap: "间隔", badge: "门禁钟偏差",
  false: "不实证词", unproven: "未证实的证词", values: "算式", max: "最多", min: "最少", certain: "必有的位置",
  top1: "第一次朝上", top2: "第二次朝上", top3: "最后朝上", run1: "程序 1", run2: "程序 2", run3: "程序 3",
  finals: "可能的终值", locked: "加锁后的终值", pairs: "可能的组合", alive: "漏网的变异", equal: "等效的变异", smallest: "最小的一组", input: "输入",
  same: "同一对象", decisions: "裁决", rules: "依据的规则", changed: "受影响的请求", labels: "标签", out: "不印的包裹", total: "总额",
  visits: "经过次数", moves: "最少步数", solution: "走法", rows: "行", p: "匹配 P", q: "匹配 Q", both: "同时匹配", shortest: "最短的例外",
  f: "f 的返回值", g: "g 的返回值", h: "h 的返回值", key: "缺失的密钥", reach: "可到达", way: "途经的字母", cells: "格子",
  turns: "圈数", clockwise: "顺时针的齿轮", turned: "只转了方向的格子", dots: "圆点数", lines: "各段行数", divided: "断开的词",
  pages: "各页行数", tops: "页首词",
  v1: "W1 的分差", moves1: "W1 的首选", v2: "W2 的分差", moves2: "W2 的首选", count: "有效记录", count_no7: "去掉 R7 的记录", lex: "最小的记录",
  parts: "连通块", far: "最远距离", far_min: "最远的最小排列", final: "最终结果", bell4: "4 号铃的天数", c1_200: "第 200 天的 c1",
  ends: "终点", size: "人数", people: "宾客", time: "最早完成", lead: "先手分差", first: "首选", failing: "排不好的数组", ones: "指定个数的 1", length: "长度",
  base: "底板", wall: "立板", bore: "主孔", holes: "孔", notch: "缺角", boss: "凸台", rib: "斜筋", counterbore: "沉孔", slot: "槽", pocket: "凹槽",
  block: "主体", flange: "法兰", step: "台阶", slope: "斜面", left_bore: "左端孔", right_bore: "右端孔", top_bore: "顶孔", nothing_else: "没有多余部分",
  cube_count: "方块数", connected: "连成一体", along_x: "侧面影子", along_y: "正面影子", along_z: "顶面影子",
  triangles: "三角形", hexagons: "六边形", pieces: "块数",
  circles: "圆", crossings: "交点", sheets: "叠纸次序", strands: "走线终点", gauges: "仪表", differences: "不同的格子", lengths: "曲线长短",
  squares: "正方形", rings: "缺口环", inside: "圈内的字母", number: "字母计数", line: "整行",
  runs: "行列皆成词", needed: "必用的词", apart: "不同用的词", initials: "交叉词首字母不同", long: "长词的交叉", balance: "横竖词数",
};

/** What was graded on its own: a position of the answer, a line, or one rule. */
export function checkName(check: string): string {
  // The checks of a project have whole titles, which can hold a point as well.
  const [, name, position] = /^(\w+)\.(\w+)$/.exec(check) || [];
  if (position) return `${checkName(name)} ${position}`;
  return CHECK_NAMES[check] || (/^\d+$/.test(check) ? `第 ${check} 项` : check.replace(/^line_(\d+)$/, "第 $1 行").replace(/^case_0?(\d+)$/, "用例 $1"));
}

const REASONS: Record<string, string> = {
  cli_usage_limit: "额度已用完", cli_balance: "余额不足", cli_auth: "登录或密钥无效", cli_model: "模型不可用",
  cli_busy: "服务繁忙", cli_failed: "CLI 异常退出", incomplete_protocol: "回答不完整", model_token_limit: "超过模型的输出上限",
  question_timeout: "超过单题时限", tools_unavailable: "CLI 没有连上题目的工具", sandbox_error: "隔离环境出错",
  docker_failed: "Docker 未能完成操作", docker_missing: "未安装 Docker", docker_unavailable: "Docker 或运行环境不可用",
  empty_or_invalid_text: "没有交出有效的内容", context_shortened: "题目没有完整送达模型", context_refused: "题目超出模型的上下文窗口", benchmark_output_limit: "输出超出限制", benchmark_invalid_output: "CLI 输出无法识别", model_timeout: "超过单题时限",
  host_interrupted: "Orbit 已停止或重启", run_timeout: "超过评测总时限", benchmark_target_changed: "CLI、服务或配置已变更",
  benchmark_bot_changed: "智能体已变更", benchmark_bot_unavailable: "智能体不可用", benchmark_forbidden: "权限已收回",
  bot_forbidden: "权限已收回", expected_single_final_answer: "没有唯一的 ANSWER 行", invalid_number_list: "答案不是要求的数列",
  invalid_endpoint: "答案超出范围", expected_single_line: "答案不是单行", invalid_relevance_object: "答案不是要求的 JSON",
  expected_final_answer: "没有 ANSWER 行", expected_answer_object: "答案不是要求的 JSON", invalid_json: "答案不是有效的 JSON",
  duplicate_key: "答案有重复的字段", non_integer_number: "答案含有非整数",
  expected_cubes: "答案不是方块坐标", expected_steps: "答案不是要求的步骤", expected_angles: "答案不是整数角度", expected_solids: "答案不是要求的实体列表", expected_program: "没有 Python 代码块",
  invalid_solid: "含有无效的实体", flat_solid: "含有没有厚度的实体", expected_whole_millimetres: "尺寸不是整数毫米",
  benchmark_cli_missing: "未安装 CLI", account_signed_out: "未登录官方账号", cli_options_rejected: "CLI 不接受评测所需的选项",
  benchmark_probe_failed: "无法检查 CLI", benchmark_version_unknown: "无法确认 CLI 版本", benchmark_policy_unavailable: "无法关闭 CLI 的工具",
  benchmark_provider_unavailable: "服务已不可用", provider_unavailable: "服务已不可用", benchmark_invalid_target: "CLI 配置有误",
  benchmark_unsupported: "无法作答剩余的题目", benchmark_model_required: "没有指定模型", provider_model_required: "没有指定模型",
  cancelled: "已停止", workspace_failed: "无法创建临时目录", coordinator_failed: "评测意外中断",
  cli_launch_failed: "CLI 无法启动", handshake_timeout: "CLI 没有响应", model_refusal: "模型拒绝作答", grader_failed: "评分程序出错",
  benchmark_model_unavailable: "CLI 没有所选的模型", benchmark_effort_unavailable: "CLI 没有所选的思考深度",
  line_count: "行数不符", invalid_word: "含有无效的词", empty_line: "含有空行",
};

/** A code the page does not know is still better than nothing. */
export const reasonName = (code: string) => REASONS[code] || code;
