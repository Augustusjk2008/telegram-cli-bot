export type {
  UiTheme,
  ThemeAppearance,
  ThemeLibrary,
  ThemeCreateInput,
  ThemeUpdateInput,
  ThemeImportInput,
  ThemeIllustrationAsset,
  ThemeIllustrationAssetImport,
} from "../theme/types";

export const CLI_TYPES = ["codex", "codex_server", "claude", "antigravity", "deepseek", "opencode"] as const;
export type CliType = typeof CLI_TYPES[number];
export type ChatExecutionMode = "cli";
export type BotStatus = "running" | "busy" | "unread" | "offline";
export type BotServiceStatus = "online" | "offline";
export type BotActivityStatus = "idle" | "busy";
export type AccountRole = "member" | "admin" | "guest";
export type Capability =
  | "view_bots"
  | "view_bot_status"
  | "view_file_tree"
  | "mutate_browse_state"
  | "view_chat_history"
  | "view_chat_trace"
  | "read_file_content"
  | "inline_completion"
  | "write_files"
  | "chat_send"
  | "terminal_exec"
  | "debug_exec"
  | "git_ops"
  | "manage_cli_params"
  | "manage_bots"
  | "create_workdir_directory"
  | "view_plugins"
  | "run_plugins"
  | "run_benchmarks"
  | "run_unsafe_cli"
  | "manage_register_codes"
  | "admin_ops";

export type RegisterCodeUsage = {
  usedAt: string;
  usedBy: string;
};

/** Permissions an invite code applies to accounts registered with it. */
export type RegisterCodeGrant = {
  /** Full capability list of the new account, including the base read-only set. */
  capabilities: Capability[];
  allowedBots: string[];
};

export type RegisterCodeItem = {
  codeId: string;
  codePreview: string;
  disabled: boolean;
  maxUses: number;
  usedCount: number;
  remainingUses: number;
  createdAt: string;
  createdBy: string;
  lastUsedAt: string;
  usage: RegisterCodeUsage[];
  /** `null` for legacy codes: registrants get the read-only member set and no Bot. */
  grant: RegisterCodeGrant | null;
};

export type RegisterCodeCreateResult = RegisterCodeItem & {
  code: string;
};

export type AnnouncementSeverity = "info" | "success" | "warning" | "danger";
export type AnnouncementCategory = "release" | "feature" | "fix" | "maintenance" | "notice";

export type AnnouncementSection = {
  label: string;
  items: string[];
};

export type AnnouncementItem = {
  id: string;
  publishedAt: string;
  publisher: string;
  title: string;
  category: AnnouncementCategory;
  severity: AnnouncementSeverity;
  summary: string;
  sections: AnnouncementSection[];
};

export type CreateAnnouncementInput = Omit<AnnouncementItem, "id" | "publishedAt">;

export type AnnouncementListResult = {
  items: AnnouncementItem[];
  latestId: string;
  lastSeenId: string;
  hasUnseen: boolean;
};

/** ISO weekdays: 1 = Monday … 7 = Sunday. */
export type ScheduledTaskWeekday = 1 | 2 | 3 | 4 | 5 | 6 | 7;

export type ScheduledTaskTrigger =
  | { type: "daily"; time: string; weekdays: ScheduledTaskWeekday[] }
  | { type: "interval"; minutes: number; anchor?: string }
  | { type: "once"; at: string };

export type ScheduledTaskTriggerType = ScheduledTaskTrigger["type"];
export type ScheduledTaskBusyPolicy = "wait" | "skip";
export type ScheduledTaskDisabledReason = "" | "bot_removed" | "once_finished";
export type ScheduledTaskRunTrigger = "schedule" | "manual";
export type ScheduledTaskRunStatus =
  | "pending"
  | "waiting"
  | "running"
  | "completed"
  | "failed"
  | "cancelled"
  | "skipped"
  | "missed"
  | "interrupted";

export type ScheduledTaskRun = {
  id: string;
  scheduleId: string;
  plannedAt: string;
  trigger: ScheduledTaskRunTrigger;
  status: ScheduledTaskRunStatus;
  reasonCode: string;
  reasonMessage: string;
  botAlias: string;
  conversationId: string;
  turnId: string;
  assistantMessageId: string;
  preview: string;
  unsafeDowngraded: boolean;
  createdAt: string;
  startedAt: string;
  finishedAt: string;
};

export type ScheduledTask = {
  id: string;
  name: string;
  enabled: boolean;
  revision: number;
  botAlias: string;
  agentId: string;
  prompt: string;
  trigger: ScheduledTaskTrigger;
  timezone: string;
  busyPolicy: ScheduledTaskBusyPolicy;
  maxWaitMinutes: number;
  misfireGraceMinutes: number;
  allowUnsafeCli: boolean;
  nextRunAt: string | null;
  disabledReason: ScheduledTaskDisabledReason;
  createdBy: { accountId: string; username: string };
  createdAt: string;
  updatedAt: string;
  activeRunId: string;
  lastRun: ScheduledTaskRun | null;
};

export type ScheduledTaskTarget = {
  alias: string;
  cliType: string;
};

export type ScheduledTaskLimits = {
  minIntervalMinutes: number;
  maxPromptChars: number;
  maxWaitMinutes: number;
  maxMisfireGraceMinutes: number;
};

export type ScheduledTaskListResult = {
  items: ScheduledTask[];
  defaultTimezone: string;
  canAllowUnsafeCli: boolean;
  targets: ScheduledTaskTarget[];
  limits: ScheduledTaskLimits;
};

export type ScheduledTaskInput = {
  name: string;
  botAlias: string;
  prompt: string;
  trigger: ScheduledTaskTrigger;
  timezone: string;
  busyPolicy: ScheduledTaskBusyPolicy;
  maxWaitMinutes: number;
  misfireGraceMinutes: number;
  allowUnsafeCli: boolean;
  enabled: boolean;
};

/** PATCH carries any subset of the create fields plus the revision it was edited from. */
export type ScheduledTaskPatchInput = Partial<ScheduledTaskInput> & { revision: number };

export type AdminUser = {
  accountId: string;
  username: string;
  role: "member" | "admin";
  disabled: boolean;
  capabilities: Capability[];
  createdAt: string;
  allowedBots: string[];
  ownedBots: string[];
  ownedBotCount: number;
  botCreateLimit: number;
};

export type AdminUserUpdateInput = {
  disabled?: boolean;
  capabilities?: Capability[];
  role?: "member" | "admin";
};

export type UserBotPermissions = {
  accountId: string;
  allowedBots: string[];
};

export type InlineCompletionConfig = {
  enabled: boolean;
  providerType: "openai_compatible" | string;
  baseUrl: string;
  apiKeySet: boolean;
  configured: boolean;
  model: string;
  temperature: number;
  maxOutputTokens: number;
  requestTimeoutSeconds: number;
  autoTriggerEnabled: boolean;
  autoTriggerDelayMs: number;
  manualTriggerEnabled: boolean;
  maxPrefixChars: number;
  maxSuffixChars: number;
  maxRelatedFiles: number;
  maxRelatedFileBytes: number;
  denyGlobs: string[];
};

export type InlineCompletionConfigInput = Partial<Omit<InlineCompletionConfig, "apiKeySet" | "configured" | "providerType">> & {
  providerType?: string;
  apiKey?: string;
  clearApiKey?: boolean;
};

export type InlineCompletionRequest = {
  requestId: string;
  editorId: string;
  path: string;
  languageId: string;
  cursor: { line: number; column: number; offset: number };
  prefix: string;
  suffix: string;
  trigger: "auto" | "manual";
  lastModifiedNs?: string;
};

export type InlineCompletionResult = {
  requestId: string;
  model: string;
  items: Array<{
    insertText: string;
    displayText?: string;
    replaceFrom?: number;
    replaceTo?: number;
  }>;
  usage?: { inputTokens?: number; outputTokens?: number };
  latencyMs: number;
  context: {
    relatedFiles: string[];
    truncated: boolean;
  };
};

export type LanguageServerProviderId = "pyright" | "typescript" | "clangd";

export type LanguageServerAvailability = "available" | "missing" | "installing" | "error";

export type LanguageServerSource = "custom" | "path" | "managed";

export type LanguageServerRuntimeState = "starting" | "indexing" | "restarting" | "degraded" | "ready" | "error" | "stopped";

export type LanguageServerProviderStatus = {
  provider: LanguageServerProviderId;
  status: LanguageServerAvailability;
  source: LanguageServerSource | null;
  version: string;
  commandSummary: string;
  canInstall: boolean;
  canUpdate: boolean;
  message: string;
  error: string;
  runtimeState?: LanguageServerRuntimeState;
  runtimeMessage?: string;
  implementationSupported?: boolean;
  configuration?: LanguageServerConfiguration;
};

export type LanguageServerConfigurationMode = "compile_commands" | "project_config" | "fallback";

/** How the provider found the project's build settings; `fallback` means generic default flags. */
export type LanguageServerConfiguration = {
  mode: LanguageServerConfigurationMode;
  summary: string;
  hint: string;
};

export type LanguageServerCatalog = {
  providers: LanguageServerProviderStatus[];
  canRefresh: boolean;
};

export type LanguageServerRestartResult = {
  provider: LanguageServerProviderId;
  restarted: boolean;
  runtimeState: LanguageServerRuntimeState;
  runtimeMessage: string;
};

export type LanguageServerInstallOptions = {
  update?: boolean;
};

export type EnvConfigFieldType = "string" | "number" | "boolean" | "select" | "csv" | "json" | "path" | "password";

export type EnvConfigValue = string | number | boolean | string[];

export type EnvConfigOption = {
  value: string;
  label: string;
};

export type EnvConfigItem = {
  key: string;
  label: string;
  description: string;
  type: EnvConfigFieldType;
  category: string;
  value: EnvConfigValue;
  defaultValue: EnvConfigValue;
  source: string;
  sensitive: boolean;
  masked: boolean;
  restartRequired: boolean;
  rebuildRequired: boolean;
  processOverridden?: boolean;
  options?: EnvConfigOption[];
  validation?: Record<string, unknown>;
};

export type EnvConfigSnapshot = {
  envPath: string;
  examplePath: string;
  items: EnvConfigItem[];
};

export type EnvConfigPatchValue =
  | EnvConfigValue
  | ""
  | null
  | {
      value?: EnvConfigValue | "";
      masked?: boolean;
      action?: "clear" | "regenerate";
    };

export type EnvConfigPatchInput = {
  values: Record<string, EnvConfigPatchValue>;
};

export type EnvConfigPatchResult = {
  changedKeys: string[];
  reloadedKeys?: string[];
  restartRequiredKeys: string[];
  rebuildRequiredKeys: string[];
  backupPath: string;
  projectEnvReloaded?: boolean;
  systemEnvironmentReloaded?: boolean;
  systemEnvironmentSupported?: boolean;
};

export type WeixinSetupState =
  | "idle"
  | "waiting_scan"
  | "scanned"
  | "confirmed"
  | "expired"
  | "cancelled"
  | "failed";

export type WeixinSetup = {
  setupId: string;
  status: WeixinSetupState;
  accountId: string;
  enabled: boolean;
  configured: boolean;
  needsRestart: boolean;
  expiresAt: number;
  errorCode: string;
  errorMessage: string;
  qrCodeUrl?: string;
  qrCodeContent?: string;
  qrCodeImage?: string;
};

export type WeixinGatewayStatus = {
  enabled: boolean;
  configured: boolean;
  accountId: string;
  allowedUserCount: number;
  connectionStatus: string;
  setup: WeixinSetup | null;
};

export type StorageMigrationState =
  | "preparing"
  | "stopping"
  | "copying"
  | "rewriting"
  | "verifying"
  | "awaiting_restart"
  | "cleanup_pending"
  | "completed"
  | "failed";

export type StorageMigrationSource = {
  id: string;
  label: string;
  path: string;
  exists: boolean;
  sizeBytes: number;
  fileCount: number;
  sizePending?: boolean;
};

export type StorageMigrationSnapshot = {
  state: StorageMigrationState;
  phase?: StorageMigrationState;
  maintenance: boolean;
  available?: boolean;
  canMigrate?: boolean;
  currentRoot: string;
  sources: StorageMigrationSource[];
  totalBytes: number;
  jobId?: string;
  completedBytes?: number;
  totalFiles?: number;
  completedFiles?: number;
  currentItem?: string;
  speedBytesPerSecond?: number;
  etaSeconds?: number | null;
  sizePending?: boolean;
  blockers?: string[];
  warnings?: string[];
  planId?: string;
  previewReady?: boolean;
  targetRoot?: string;
  progress?: number;
  message?: string;
  error?: string;
  errorCode?: string;
  recoveryMessage?: string;
  restartRequired?: boolean;
  cleanupPending?: boolean;
};

export type StorageMigrationPreview = StorageMigrationSnapshot & {
  planId: string;
  targetRoot: string;
};

export type StorageMigrationStatus = StorageMigrationSnapshot & {
  planId?: string;
};

export type CliErrorStatsItem = {
  botAlias: string;
  cliType: CliType | string;
  workingDir: string;
  conversationId: string;
  turnId: string;
  startedAt: string;
  completedAt: string;
  errorCode: string;
  errorMessage: string;
  category: string;
  durationMs: number | null;
};

export type CliErrorTopItem = {
  message: string;
  count: number;
  category: string;
  latestAt: string;
};

export type CliErrorStatsSummary = {
  total: number;
  byCliType: Record<string, number>;
  byBot: Record<string, number>;
  byCategory: Record<string, number>;
  latestAt: string;
};

export type CliErrorStatsResult = {
  summary: CliErrorStatsSummary;
  topErrors: CliErrorTopItem[];
  items: CliErrorStatsItem[];
};

export type TranslationErrorStatsItem = {
  id: number;
  occurredAt: string;
  botAlias: string;
  direction: "user" | "assistant" | string;
  method: "llm" | "cli" | string;
  backend: string;
  errorCode: string;
  detail: string;
  elapsedMs: number | null;
  messageId: string;
};

export type TranslationErrorStatsSummary = {
  total: number;
  byError: Record<string, number>;
  byDirection: Record<string, number>;
  byBot: Record<string, number>;
  latestAt: string;
};

export type TranslationErrorStatsResult = {
  summary: TranslationErrorStatsSummary;
  items: TranslationErrorStatsItem[];
};

export type CliErrorStatsFilters = {
  hours?: number;
  alias?: string;
  cliType?: string;
  category?: string;
  limit?: number;
};

export type CodexUsageProviderKind = "openai_official" | "claude_official" | "base_url" | "unknown";

export type CodexUsageProviderResolution =
  | "resolved"
  | "config_missing"
  | "config_invalid"
  | "provider_missing"
  | "invalid_base_url"
  | "unsupported_override";

export type CodexUsageProvider = {
  key: string;
  kind: CodexUsageProviderKind;
  label: string;
  baseUrl: string | null;
  resolution?: CodexUsageProviderResolution;
};

export const GENERAL_CODEX_RATE_LIMIT_ID = "codex";
export const SECONDARY_CODEX_RATE_LIMIT_ID = "codex_bengalfox";
export const GPT_RESERVE_RATE_LIMIT_ID = "base_model_inference";

export type CodexUsageTimeBasis = {
  mode: "server_local" | string;
  utcOffset: string;
  today: string;
};

export type CodexUsageAvailableRange = {
  firstDate: string | null;
  lastDate: string | null;
};

export type CodexRateLimitSample = {
  limitId: string;
  sampledAt: string;
  usedPercent: number;
  windowMinutes: number;
  resetsAt: string;
  planType: string | null;
  creditsBalance?: string | null;
  /** Machine label of an imported sample; absent for samples taken on this host. */
  origin?: string;
};

export type UsageSamplesExportResult = {
  filename: string;
  sampleCount: number;
};

export type UsageSamplesImportResult = {
  total: number;
  inserted: number;
  duplicates: number;
  invalid: number;
  insertedByProvider: {
    codex: number;
    claude: number;
  };
};

export type CodexUsageConfig = {
  enabled: boolean;
  currentProvider: CodexUsageProvider;
  timeBasis: CodexUsageTimeBasis;
  availableRange: CodexUsageAvailableRange;
};

export type CodexUsageStatsQuery = {
  startDate?: string;
  endDate?: string;
};

export type CodexUsageStatsRange = {
  startDate: string;
  endDate: string;
};

export type CodexUsageStats = {
  range: CodexUsageStatsRange;
  enabled: boolean;
  timeBasis: CodexUsageTimeBasis;
  availableRange: CodexUsageAvailableRange;
  rateLimitSamples: CodexRateLimitSample[];
};

export const GENERAL_CLAUDE_RATE_LIMIT_ID = "claude";
export const CLAUDE_OVERAGE_RATE_LIMIT_ID = "claude_overage_included";
export type ClaudeUsageProviderKind = CodexUsageProviderKind;
export type ClaudeUsageProviderResolution = CodexUsageProviderResolution;
export type ClaudeUsageProvider = CodexUsageProvider;
export type ClaudeUsageTimeBasis = CodexUsageTimeBasis;
export type ClaudeUsageAvailableRange = CodexUsageAvailableRange;
export type ClaudeRateLimitSample = CodexRateLimitSample;
export type ClaudeUsageConfig = CodexUsageConfig;
export type ClaudeUsageStatsQuery = CodexUsageStatsQuery;
export type ClaudeUsageStatsRange = CodexUsageStatsRange;
export type ClaudeUsageStats = CodexUsageStats;

export type CostStatsProvider = "codex" | "claude";
export type CostStatsGranularity = "hour" | "day" | "week" | "month";
export type CostStatsDimension = "provider" | "bot" | "agent" | "user" | "model" | "currency";

export type CostStatsConfig = {
  enabled: Record<CostStatsProvider, boolean>;
  timeBasis: CodexUsageTimeBasis;
  availableRange: CodexUsageAvailableRange;
};

export type CostStatsQuery = {
  startDate?: string;
  endDate?: string;
  granularity?: CostStatsGranularity | "auto";
};

/**
 * One aggregated cell: indexes into `buckets` and `dimensions`, then the measures.
 * `[bucket, provider, bot, agent, user, model, currency, amount, turns, partialTurns]`
 */
export type CostStatsRow = readonly [
  number, number, number, number, number, number, number, number, number, number,
];

export type CostStatsPeriodTotal = {
  provider: string;
  currency: string;
  amount: number;
  turns: number;
};

export type CostStats = {
  range: CodexUsageStatsRange;
  granularity: CostStatsGranularity;
  enabled: Record<CostStatsProvider, boolean>;
  timeBasis: CodexUsageTimeBasis;
  availableRange: CodexUsageAvailableRange;
  /** Every bucket of the range in order, including the ones without data. */
  buckets: string[];
  dimensions: Record<CostStatsDimension, string[]>;
  rows: CostStatsRow[];
  previousPeriod: {
    startDate: string;
    endDate: string;
    totals: CostStatsPeriodTotal[];
  };
};

export type RemoteWorkspace = {
  platform?: "posix" | "windows";
  connectionId: string;
  host: string;
  port: number;
  username: string;
  root: string;
  hostKeyFingerprint: string;
  keyFilename?: string;
};

export type RemoteWorkspaceConnectionStatus = "connected" | "disconnected";

export type RemoteWorkspaceMcpState = "missing" | "installed" | "conflict" | "broken" | "stale";

export type RemoteWorkspaceMcpDiagnostic = {
  code?: string;
  kind?: "bridge" | "auth" | "config" | "unknown" | string;
  message: string;
  action?: string;
};

export type RemoteWorkspaceMcpStatus = {
  state: RemoteWorkspaceMcpState;
  serverName: string;
  message?: string;
  configPath?: string;
  scope?: string;
  allowedTools: string[];
  diagnostics?: RemoteWorkspaceMcpDiagnostic[];
  statusLineCommand?: string[];
  statusLineSnippet?: string;
  mcpSetupSnippet?: string;
  setupInstructions?: string;
  askPolicy?: "ask" | "approve" | "yolo" | string;
};

export type RemoteConnectionInput = {
  platform?: "posix" | "windows";
  host: string;
  port: number;
  username: string;
  password?: string;
  rememberPassword?: boolean;
  useSavedPassword?: boolean;
  keyFilename?: string;
  passphrase?: string;
  hostKeyFingerprint?: string;
  replaceHostKey?: boolean;
};

export type BotSummary = {
  voice?: CodexVoiceCapability;
  remoteWorkspace?: RemoteWorkspace;
  remoteWorkspaceStatus?: RemoteWorkspaceConnectionStatus;
  remoteWorkspaceMcp?: RemoteWorkspaceMcpStatus;
  alias: string;
  /** Optional free-form name in any language; empty means the UI shows the alias. */
  displayName?: string;
  cliType: CliType;
  status: BotStatus;
  workingDir: string;
  lastActiveText: string;
  lastAnswerCompletedAt?: string;
  lastAnswerTerminalAt?: string;
  lastAnswerPreview?: string;
  serviceStatus?: BotServiceStatus;
  activityStatus?: BotActivityStatus;
  busyChatSessions?: ChatSessionSummary[];
  busyAgentIds?: string[];
  busyAgentNames?: string[];
  busyAgentCount?: number;
  agents?: AgentSummary[];
  cliPath?: string;
  enabled?: boolean;
  archived?: boolean;
  isMain?: boolean;
  canOperate?: boolean;
  effectiveCapabilities?: Capability[];
  ownerAccountId?: string;
  ownerUsername?: string;
  isOwnedByCurrentUser?: boolean;
  cluster?: BotClusterConfig;
  promptPresets?: PromptPreset[];
  globalPromptPresets?: PromptPreset[];
  executionMode?: ChatExecutionMode;
};

export type PromptPreset = {
  id: string;
  title: string;
  content: string;
};

export type AgentSummary = {
  id: string;
  name: string;
  systemPrompt: string;
  enabled: boolean;
  isMain: boolean;
  isProcessing?: boolean;
  messageCount?: number;
  activeConversationId?: string;
  createdAt?: string;
  updatedAt?: string;
  cluster?: AgentClusterConfig;
};

export type AgentListResult = {
  items: AgentSummary[];
};

export type ClusterModelTier = "low" | "medium" | "high" | "professional";

export type ClusterTierValues = {
  low: string;
  medium: string;
  high: string;
  professional: string;
};

export type ClusterModelTiers = ClusterTierValues;
export type ClusterReasoningEfforts = ClusterTierValues;

export type ClusterTierConfig = {
  cliType: CliType | string;
  cliPath: string;
  provider: string;
  model: string;
  reasoningEffort: string;
};

export type ClusterTierConfigs = Record<ClusterModelTier, ClusterTierConfig>;

export type BotClusterConfig = {
  enabled: boolean;
  writePolicy: "main_only" | "all_agents";
  maxParallelAgents: number;
  defaultTimeoutSeconds: number;
  modelTiers: ClusterModelTiers;
  reasoningEfforts: ClusterReasoningEfforts;
  tierConfigs?: ClusterTierConfigs;
};

export type AgentClusterConfig = {
  allowCluster: boolean;
  allowWrite: boolean;
  sessionPolicy: "persistent" | "ephemeral" | "fork";
  timeoutSeconds: number;
};

export type ClusterMcpState =
  | "not_checked"
  | "cli_missing"
  | "launcher_missing"
  | "mcp_missing"
  | "runtime_ready"
  | "installed"
  | "stale"
  | "conflict"
  | "broken"
  | "app_not_running"
  | "unsupported";

export type ClusterMcpTargetStatus = {
  state: ClusterMcpState;
  message: string;
  configPath?: string;
  scope?: string;
  allowedTools?: string[];
};

export type ClusterAgentStatus = {
  id: string;
  name: string;
  enabled: boolean;
  allowCluster: boolean;
  allowWrite: boolean;
  sessionPolicy: AgentClusterConfig["sessionPolicy"];
  timeoutSeconds: number;
};

export type ClusterStatus = {
  enabled: boolean;
  modelTiers: ClusterModelTiers;
  reasoningEfforts: ClusterReasoningEfforts;
  tierConfigs?: ClusterTierConfigs;
  mcp: {
    serverName: string;
    activeCliType: CliType | string;
    tools?: string[];
    runtime?: ClusterMcpTargetStatus;
    codex: ClusterMcpTargetStatus;
    codexServer?: ClusterMcpTargetStatus;
    claude: ClusterMcpTargetStatus;
    deepseek?: ClusterMcpTargetStatus;
    opencode?: ClusterMcpTargetStatus;
    antigravity?: ClusterMcpTargetStatus;
    targets?: Record<string, ClusterMcpTargetStatus>;
    byCliType?: Record<string, ClusterMcpTargetStatus>;
  };
  agents: ClusterAgentStatus[];
};

export type ClusterAgentTask = {
  taskId: string;
  agentId: string;
  roleName?: string;
  responsibility?: string;
  teamRevision?: number;
  assignmentRevision?: number;
  status: "queued" | "running" | "completed" | "failed" | "cancelled" | string;
  modelTier: ClusterModelTier | string;
  cliType?: CliType | string;
  executionMode?: ChatExecutionMode | string;
  model?: string;
  reasoningEffort?: string;
  allowWrite: boolean;
  createdAt: string;
  startedAt: string;
  completedAt: string;
  message?: string;
  timeoutSeconds?: number;
  deadlineExceeded?: boolean;
  messageCount?: number;
  latestMessageSequence?: number;
  messages?: ClusterTaskMessage[];
  output?: string;
  error: string;
};

export type ClusterTaskStatus = {
  tasks: ClusterAgentTask[];
  queuedCount: number;
  runningCount: number;
  completedCount: number;
  failedCount: number;
  pendingCount: number;
};

export type ActiveClusterRun = {
  runId: string;
  status: string;
  team?: ClusterTeam;
  teamRevision?: number;
  capacity?: number;
  freeSlots?: number;
  slots?: ClusterSlotStatus[];
  tasks?: ClusterTaskStatus;
};

export type ClusterTeamAssignment = {
  agentId: string;
  name: string;
  responsibility: string;
  assignmentRevision: number;
  /** What its latest task ran on; missing before the first one and on hosts that do not store it. */
  lastModelTier?: ClusterModelTier | string;
  lastCliType?: CliType | string;
};

export type ClusterTeam = {
  version: 1;
  assignments: ClusterTeamAssignment[];
};

export type ClusterSlotStatus = {
  agentId: string;
  assigned: boolean;
  roleName: string;
  responsibility: string;
  assignmentRevision: number;
  status: "idle" | "queued" | "running" | "unknown";
};

export type ClusterResizeBlocker = {
  conversationId: string;
  title: string;
  executionMode: ChatExecutionMode;
  roleCount: number;
  outsideAgentIds: string[];
  minimumSize?: number;
};

export type ClusterResizeBlockedData = {
  code: "cluster_resize_blocked";
  targetSize: number;
  minimumSize: number;
  blockers: ClusterResizeBlocker[];
};

export type ClusterTaskMessage = {
  sequence: number;
  taskId: string;
  agentId: string;
  kind: "progress" | "final" | string;
  content: string;
  createdAt: string;
};

export type ClusterSetupPrepareResult = {
  serverName: string;
  launcherPath: string;
  configPath: string;
  tokenPath: string;
  deepseekPatchPath?: string;
  opencodeMcpPath?: string;
  installCommand: string[];
  verifyCommand: string[];
  removeCommand: string[];
  workspaceMcpConfigPath?: string;
  workspaceMcpScope?: string;
  mcpAllowedTools?: string[];
  mcpSetupState?: string;
  mcpSetupSnippet?: string;
  statuslineCommand?: string[];
  statusLineSnippet?: string;
  setupInstructions?: string;
  askPolicy?: string;
  diagnostics?: RemoteWorkspaceMcpDiagnostic[];
  unsupported?: boolean;
  code?: string;
  message?: string;
  targets?: Record<string, ClusterSetupTarget>;
  byCliType?: Record<string, ClusterSetupTarget>;
};

export type ClusterSetupTarget = {
  cliType?: CliType | string;
  deepseekPatchPath?: string;
  opencodeMcpPath?: string;
  installCommand?: string[];
  verifyCommand?: string[];
  removeCommand?: string[];
  workspaceMcpConfigPath?: string;
  workspaceMcpScope?: string;
  mcpAllowedTools?: string[];
  mcpSetupState?: string;
  mcpSetupSnippet?: string;
  statuslineCommand?: string[];
  unsupported?: boolean;
  code?: string;
  message?: string;
};

export type ClusterConfigUpdateInput = {
  enabled?: boolean;
  writePolicy?: BotClusterConfig["writePolicy"];
  maxParallelAgents?: number;
  defaultTimeoutSeconds?: number;
  modelTiers?: ClusterModelTiers;
  reasoningEfforts?: ClusterReasoningEfforts;
  tierConfigs?: ClusterTierConfigs;
};

export type ClusterConfigUpdateResult = {
  cluster: BotClusterConfig;
  status: ClusterStatus;
};

export type ChatSessionSummary = {
  id: string;
  title: string;
  isProcessing?: boolean;
  selectedCliType?: CliType | "unknown" | null;
  effectiveCliType?: CliType | "unknown";
};

export type ChatSessionList = {
  enabled: boolean;
  items: ChatSessionSummary[];
  cliOptions?: { cliType: CliType; available: boolean }[];
};

export type AgentScopedOptions = {
  agentId?: string;
  executionMode?: ChatExecutionMode;
};

export type ChatTraceRequestOptions = AgentScopedOptions & {
  /** Read every payload in full instead of capped previews (used when copying a whole transcript). */
  fullPayload?: boolean;
};

export type WorkdirChangeConflict = {
  currentWorkingDir: string;
  requestedWorkingDir: string;
  historyCount: number;
  messageCount: number;
};

export type UpdateBotWorkdirOptions = {
  forceReset?: boolean;
  remoteWorkspace?: Pick<RemoteWorkspace, "connectionId" | "root">;
};

export type RemoveBotOptions = {
  deleteHistory?: boolean;
  deleteWorkspace?: boolean;
};

export type RemoveBotResult = {
  removed: boolean;
  alias: string;
  historyDeleted: boolean;
  historyDeletedCount: number;
  favoriteDeletedCount: number;
  workspacePath: string;
  workspaceDeleted: boolean;
  workspaceMissing: boolean;
  errors: Array<{ code?: string; message: string }>;
};

export class WebApiClientError extends Error {
  status?: number;
  code?: string;
  data?: unknown;

  constructor(message: string, init: { status?: number; code?: string; data?: unknown } = {}) {
    super(message);
    this.name = "WebApiClientError";
    this.status = init.status;
    this.code = init.code;
    this.data = init.data;
    Object.setPrototypeOf(this, WebApiClientError.prototype);
  }
}

/**
 * Backend messages remain the fallback so newly introduced diagnostics are
 * still visible without leaking an opaque token or absolute path.
 */
export function getExternalSourceErrorMessage(error: unknown): string {
  const candidate = error as { code?: unknown; message?: unknown } | null;
  const code = String(candidate?.code || "").trim().toLowerCase();
  const rawMessage = String(candidate?.message || (error instanceof Error ? error.message : "") || "").trim();
  const signal = `${code} ${rawMessage}`.toLowerCase();
  if (
    signal.includes("unauthorized")
    || signal.includes("scope_mismatch")
    || signal.includes("scope_invalid")
    || signal.includes("cross_user")
    || signal.includes("不属于当前范围")
    || signal.includes("越权")
  ) {
    return "外部源码令牌无权访问或已失效，请重新执行代码跳转后再试";
  }
  if (
    signal.includes("expired")
    || signal.includes("过期")
    || signal.includes("stale")
    || signal.includes("token_invalid")
    || signal.includes("source_not_found")
    || signal.includes("source_missing")
  ) {
    return "外部源码令牌已过期或失效，请重新执行代码跳转后再试";
  }
  if (
    (signal.includes("unsupported") && (signal.includes("uri") || signal.includes("scheme") || signal.includes("source")))
    || signal.includes("不支持的外部源码")
    || signal.includes("unsupported_uri")
    || signal.includes("unsupported_scheme")
  ) {
    return "不支持的外部源码类型，仅支持 file:// 源码";
  }
  if (
    signal.includes("policy")
    || signal.includes("forbidden")
    || signal.includes("denied")
    || signal.includes("not_allowed")
    || signal.includes("not_approved")
    || signal.includes("external_source_not_file")
    || signal.includes("策略拒绝")
    || signal.includes("批准目录")
    || signal.includes("拒绝")
  ) {
    return "外部源码被安全策略拒绝，无法打开";
  }
  return rawMessage || "读取外部源码失败";
}

export type RunningReply = {
  userText?: string;
  previewText?: string;
  startedAt: string;
  updatedAt?: string;
  voice?: VoiceTaskBinding;
};

export type CodexVoiceCapability = {
  enabled: boolean;
  reason: "disabled" | "unsupported_cli" | "unsupported_execution_mode" | "available" | (string & {});
};

export type CodexVoiceState = "idle" | "negotiating" | "active" | "stopping" | "closed" | "error" | "unknown";

export type VoiceTaskState = "active" | "completed" | "failed" | "interrupted" | "unknown";

export type VoiceTranscriptState = "syncing" | "saved";

export type VoiceTranscriptDetails = Record<string, unknown>;

export type VoiceTranscriptStatePayload = VoiceTranscriptState | VoiceTranscriptDetails;

export type VoiceTaskBinding = {
  type?: "voice.task";
  seq?: number;
  tcbTurnId?: string;
  assistantMessageId?: string;
  codexTurnId?: string;
  threadId?: string;
  recoveryToken?: string;
  clientGeneration?: string;
  realtimeSessionId?: string;
  conversationId?: string;
  state: VoiceTaskState;
  transcriptState: VoiceTranscriptState;
  transcriptDetails?: VoiceTranscriptDetails;
  sessionEpoch?: number;
};

export type CodexVoiceMessage =
  | {
    type: "voice.state";
    seq: number;
    state: CodexVoiceState;
    connection_id?: string;
    thread_id?: string;
    conversation_id?: string;
    session_epoch?: number;
    recovery_token?: string;
    resume_token?: string;
    client_generation?: string;
    tcb_turn_id?: string;
    codex_turn_id?: string;
    turn_id?: string;
    last_seq?: number;
    code?: string;
    message?: string;
    outcome?: string;
  }
  | ({
    type: "voice.task";
    seq: number;
    tcb_turn_id?: string;
    assistant_message_id?: string;
    codex_turn_id?: string;
    thread_id?: string;
    recovery_token?: string;
    client_generation?: string;
    realtime_session_id?: string;
    conversation_id?: string;
    state: VoiceTaskState;
    transcript_state: VoiceTranscriptStatePayload;
    session_epoch?: number;
  } & Partial<Pick<VoiceTaskBinding, "tcbTurnId" | "assistantMessageId" | "codexTurnId" | "threadId" | "recoveryToken" | "clientGeneration" | "realtimeSessionId" | "conversationId" | "transcriptState" | "sessionEpoch">>)
  | { type: "voice.sdp"; seq: number; connection_id?: string; sdp: string }
  | { type: "voice.event"; seq: number; event_id?: string; name: string; thread_id?: string; turn_id?: string; tcb_turn_id?: string; codex_turn_id?: string; recovery_token?: string; client_generation?: string; realtime_session_id?: string; item_id?: string; data: Record<string, unknown> }
  | { type: "voice.error" | "error"; seq?: number; code?: string; message?: string; state?: CodexVoiceState; error?: { code?: string; message?: string }; outcome?: string };

export type CodexVoiceCommand =
  | { op: "start"; sdp: string }
  | { op: "stop_voice" | "summary" }
  | { op: "browser_event"; name: string; data: Record<string, unknown> };

export type CodexVoiceSessionDetails = {
  agentId?: string;
  conversationId?: string;
  sessionEpoch?: number;
  recoveryToken?: string;
  clientGeneration?: string;
  threadId?: string;
  codexTurnId?: string;
  tcbTurnId?: string;
  reconnectAttempt?: number;
  lastSeq?: number;
};

export type CodexVoiceConnection = {
  ready: Promise<void>;
  send: (command: CodexVoiceCommand) => void;
  close: () => void;
};

export type CodexVoiceConnectionOptions = {
  agentId?: string;
  conversationId?: string;
  sessionEpoch?: number;
  recoveryToken?: string;
  clientGeneration?: string;
  threadId?: string;
  codexTurnId?: string;
  tcbTurnId?: string;
  protocolVersion?: number;
  onMessage: (message: CodexVoiceMessage) => void;
  onClose: () => void;
};

export type BotOverview = {
  voice?: CodexVoiceCapability;
  remoteWorkspace?: RemoteWorkspace;
  remoteWorkspaceMcp?: RemoteWorkspaceMcpStatus;
  alias: string;
  /** Optional free-form name in any language; empty means the UI shows the alias. */
  displayName?: string;
  cliType: CliType;
  status: BotStatus;
  workingDir: string;
  cliPath?: string;
  enabled?: boolean;
  isMain?: boolean;
  messageCount?: number;
  historyCount?: number;
  isProcessing?: boolean;
  endlessMode?: boolean;
  endlessAttempt?: number;
  endlessGroupId?: string;
  endlessRetryAtMs?: number;
  runningReply?: RunningReply | null;
  agents?: AgentSummary[];
  cluster?: BotClusterConfig;
  activeClusterRun?: ActiveClusterRun | null;
  activeAgentId?: string;
  activeConversationId?: string;
  sessionEpoch?: number;
  busyChatSessions?: ChatSessionSummary[];
  busyAgentIds?: string[];
  busyAgentNames?: string[];
  busyAgentCount?: number;
  canOperate?: boolean;
  effectiveCapabilities?: Capability[];
  promptPresets?: PromptPreset[];
  globalPromptPresets?: PromptPreset[];
  executionMode?: ChatExecutionMode;
  /** Absent on hosts without the server-side chat queue. */
  chatQueue?: ChatQueueState;
};

export type ChatTraceEvent = {
  id?: string;
  ordinal?: number;
  sequence?: number;
  createdAt?: string;
  kind: string;
  summary: string;
  source?: string;
  rawType?: string;
  title?: string;
  toolName?: string;
  callId?: string;
  payload?: unknown;
  /**
   * Set when the server sent a capped preview of `payload` / `summary`: the original
   * size in characters. The full event is read on demand with `getMessageTraceEvent`.
   */
  payloadChars?: number;
  summaryChars?: number;
};

/** Addresses one trace event: its row id, or kind + callId for an event streamed before it had one. */
export type ChatTraceEventRef = {
  id?: string;
  kind?: string;
  callId?: string;
};

export type ChatMessageNativeSource = {
  provider?: string;
  sessionId?: string;
};

export type ChatMessageEstimatedCost = {
  model: string;
  currency: string;
  scope: "session" | "turn" | "request";
  total: number;
  input?: number;
  cacheRead?: number;
  cacheWrite?: number;
  output?: number;
  isPartial?: boolean;
  /** `turn`: the amount is this turn's own cost; never subtract another turn from it. */
  basis?: "turn";
};

export type ChatMessageTokenUsage = {
  inputTokens?: number;
  outputTokens?: number;
  thinkingTokens?: number;
  cacheReadTokens?: number;
  cacheWriteTokens?: number;
  totalTokens?: number;
};

export type ChatMessageContextUsage = {
  provider?: string;
  source?: string;
  sessionId?: string;
  usedTokens?: number;
  contextWindow?: number;
  contextLeftPercent?: number;
  usedDisplay?: string;
  windowDisplay?: string;
  statusText?: string;
  compactionCount?: number;
  contextUsed?: number;
  contextUsedPercent?: number;
  inputTokens?: number;
  cacheReadTokens?: number;
  cacheWriteTokens?: number;
  outputTokens?: number;
  reasoningTokens?: number;
  totalTokens?: number;
  usageScope?: string;
  currentUsage?: ChatMessageTokenUsage;
  turnUsage?: ChatMessageTokenUsage;
  model?: string;
  estimatedCost?: ChatMessageEstimatedCost;
};

export type ChatEndlessEvent = {
  kind: "error" | "continue";
  sequence: number;
  attempt: number;
  text: string;
  code?: string;
  createdAt?: string;
  created_at?: string;
};

/** Why a turn could not be answered, when the way out is another service, sign-in, key or model. */
export type ChatTurnFailure = {
  kind: "usage_limit" | "balance" | "auth" | "model" | "busy";
  /** The service that failed, by its ID in the chat's provider list. */
  provider?: string;
  resetsAt?: string;
};

export type ChatMessageMetaInfo = {
  completionState?: string;
  failure?: ChatTurnFailure;
  summaryKind?: string;
  renderKey?: string;
  traceVersion?: number;
  traceCount?: number;
  traceLoadedCount?: number;
  toolCallCount?: number;
  processCount?: number;
  trace?: ChatTraceEvent[];
  nativeSource?: ChatMessageNativeSource;
  contextUsage?: ChatMessageContextUsage;
  endlessEvents?: ChatEndlessEvent[];
  endlessContinueCount?: number;
  endlessGroupId?: string;
  tracePresentation?: "generic";
  voice?: VoiceTaskBinding;
};

export type ChatMessageAuthor = {
  userId?: number;
  accountId?: string;
  username?: string;
  isCurrentUser?: boolean;
};

export type ChatTraceDetails = {
  traceCount: number;
  toolCallCount: number;
  processCount: number;
  trace: ChatTraceEvent[];
};

export type BotChatTranslationConfig = {
  enabled: boolean;
  global_translate_user_enabled: boolean;
  global_translate_assistant_enabled: boolean;
  can_edit: boolean;
};

/** One CLI's parameters, defaults and schema, as the translation settings form edits them. */
export type ChatTranslationCliOption = {
  params: Record<string, unknown>;
  defaults: Record<string, unknown>;
  schema: Record<string, CliParamField>;
};

/** A target language the built-in translation prompt supports. */
export type ChatTranslationTargetLanguage = {
  code: string;
  label: string;
};

export type ChatTranslationConfig = {
  method: "llm" | "cli";
  reasoning_effort: "none" | "low" | "medium" | "high";
  /** The prompt is built in; administrators choose only each direction's target language. */
  user_target_language: string;
  assistant_target_language: string;
  target_languages: ChatTranslationTargetLanguage[];
  /** What a Web question does when its translation fails: send the original, or wait for the user. */
  user_failure_action: "send_original" | "wait";
  translate_user_enabled: boolean;
  translate_assistant_enabled: boolean;
  base_url: string;
  api_key_configured: boolean;
  model: string;
  request_timeout_seconds: number;
  cli_type: CliType;
  cli_path: string;
  cli_params: Record<string, unknown>;
  cli_defaults: Record<string, unknown>;
  cli_schema: Record<string, CliParamField>;
  /** Every CLI the translation can run, so the form can switch types before saving. */
  cli_options: Partial<Record<CliType, ChatTranslationCliOption>>;
  cli_configured?: boolean;
  llm_configured?: boolean;
};

export type ChatTranslationConfigInput = Partial<Omit<ChatTranslationConfig, "api_key_configured" | "cli_options" | "target_languages">> & {
  api_key?: string;
  clear_api_key?: boolean;
};

export type ChatTranslation = {
  status: "pending" | "completed" | "failed";
  text?: string;
  target_language: string;
  source_digest: string;
  completed_at?: string;
  error?: string;
  /** The question's translation failed and its turn waits for the user to send the original or stop. */
  awaiting_decision?: boolean;
};

export type ChatMessage = {
  id: string;
  /** Persisted message revision used to reuse unchanged history objects. */
  revision?: number;
  turnId?: string;
  conversationId?: string;
  role: "user" | "assistant" | "system";
  text: string;
  createdAt: string;
  updatedAt?: string;
  elapsedSeconds?: number;
  state?: "done" | "streaming" | "error";
  meta?: ChatMessageMetaInfo;
  author?: ChatMessageAuthor;
  translation?: ChatTranslation | null;
  agentInputText?: string | null;
  translationView?: "original" | "translated";
};

export type HistorySnapshotResult = {
  items: ChatMessage[];
  revision?: number;
};

export type HistoryDeltaResult = {
  items: ChatMessage[];
  deletedIds?: string[];
  revision?: number;
  nextCursor?: string;
  hasMore?: boolean;
  reset: boolean;
  reason?: string;
};

export type HistoryDeltaOptions = AgentScopedOptions & {
  revision?: number;
  cursor?: string;
};

export type ConversationSummary = {
  id: string;
  title: string;
  lastMessagePreview: string;
  messageCount: number;
  pinned: boolean;
  active: boolean;
  status: string;
  botAlias: string;
  cliType: string;
  agentId?: string;
  workingDir: string;
  nativeSource?: ChatMessageNativeSource;
  clusterTeam?: ClusterTeam;
  clusterTeamRevision?: number;
  createdAt: string;
  updatedAt: string;
};

export type ConversationListResult = {
  items: ConversationSummary[];
  activeConversationId: string;
};

export type ConversationSearchMatchSource = "content" | "translation" | "title";

export type ConversationSearchHit = {
  sessionId: string;
  sessionTitle: string;
  agentId: string;
  conversationId: string;
  conversationTitle: string;
  conversationActive: boolean;
  pinned: boolean;
  messageId: string;
  turnId: string;
  role: "user" | "assistant" | "";
  matchSource: ConversationSearchMatchSource;
  titleMatched: boolean;
  snippet: string;
  conversationMatchCount: number;
  createdAt: string;
  updatedAt: string;
};

export type ConversationSearchOptions = {
  sessionId?: string;
  limit?: number;
};

export type ConversationSearchResult = {
  query: string;
  items: ConversationSearchHit[];
};

export type ConversationSelectResult = {
  conversation: ConversationSummary;
  messages: ChatMessage[];
};

/** Every stored message of one conversation, oldest first, without traces. */
export type ConversationExport = {
  conversation: { id: string; title: string; createdAt: string; updatedAt: string };
  items: ChatMessage[];
};

export type ConversationDeleteResult = {
  deletedConversationId: string;
  deletedFavoriteCount?: number;
  activeConversationId: string;
  nativeSessionCleared: boolean;
  items: ConversationSummary[];
  messages?: ChatMessage[];
};

export type ConversationArchiveResult = {
  archivedConversationId: string;
  activeConversationId: string;
  items: ConversationSummary[];
  messages?: ChatMessage[];
};

export type ConversationBulkDeleteResult = {
  deletedCount: number;
  deletedFavoriteCount?: number;
  activeConversationId: string;
  nativeSessionCleared: boolean;
  items: ConversationSummary[];
  messages: ChatMessage[];
};

export type FavoriteAnswerItem = {
  id: string;
  botId: number;
  botAlias: string;
  userId: number;
  agentId: string;
  executionMode: ChatExecutionMode;
  conversationId: string;
  messageId: string;
  messageKey: string;
  turnId: string;
  title: string;
  preview: string;
  answerText: string;
  createdAt: string;
  favoritedAt: string;
};

export type FavoriteAnswerListResult = {
  items: FavoriteAnswerItem[];
  executionMode: ChatExecutionMode;
};

export type FavoriteAnswerInput = {
  conversationId: string;
  messageId: string;
  messageKey: string;
  turnId?: string;
  title?: string;
  preview?: string;
  answerText?: string;
};

export type ChatStatusUpdate = {
  userMessageId?: string;
  userTranslation?: ChatTranslation | null;
  agentInputText?: string | null;
  elapsedSeconds?: number;
  previewText?: string;
  replaceText?: string;
  clusterRunId?: string;
  turnId?: string;
  assistantMessageId?: string;
  contextUsage?: ChatMessageContextUsage;
};

export type ChatTaskMode = "standard" | "plan";

export type PlanExecuteInput = {
  content: string;
  title?: string;
  agentId?: string;
  executionMode?: ChatExecutionMode;
};

export type PlanExecuteResult = {
  planPath: string;
  conversation: ConversationSummary;
  messages: ChatMessage[];
  executionMessage: string;
};

export type ChatSendOptions = {
  taskMode?: ChatTaskMode;
  taskPayload?: Record<string, unknown>;
  visibleText?: string;
  agentId?: string;
  executionMode?: ChatExecutionMode;
  endlessMode?: boolean;
  endlessGroupId?: string;
  endlessParentMessageId?: string;
  /** Send the text to the agent as-is; answer translation still follows the settings. */
  skipInputTranslation?: boolean;
  signal?: AbortSignal;
  conversationId?: string;
  sessionEpoch?: number;
  codexTurnId?: string;
  requestId?: string;
};

export type SteerMessageResult = {
  status: "accepted" | "unknown";
  requestId?: string;
  turnId?: string;
  assistantMessageId?: string;
  userMessageId?: string;
  conversationId?: string;
  message?: ChatMessage;
};

export type BrowserNotificationPermission = NotificationPermission | "unsupported";

export type NotificationPresenceUpdate = {
  visible: boolean;
  focused: boolean;
  permission: BrowserNotificationPermission;
  webNotificationsEnabled: boolean;
  currentBotAlias?: string | null;
  updatedAt?: string;
};

export type ChatCompletedNotificationEvent = {
  type: "chat_completed";
  id: string;
  dedupeKey: string;
  botAlias: string;
  /** Bot display name, sent only when one is set. */
  botName?: string;
  agentId?: string;
  /** Set when a named chat finished; it runs as the `main` agent. */
  sessionId?: string;
  sessionTitle?: string;
  conversationId?: string;
  status: "success" | "error" | string;
  title: string;
  preview: string;
  elapsedSeconds?: number;
  completedAt: string;
  terminalAt?: string;
  url?: string;
};

/** Bots the signed-in account read on another page or device, as `alias -> read through`. */
export type ChatReadNotificationEvent = {
  type: "chat_read";
  reads: Record<string, string>;
};

/**
 * Per-account Bot read watermarks kept by the host. `initialized` is false until a
 * client of this account first uploads its view; a Bot without a watermark is unread
 * once it has a terminal answer.
 */
export type ChatReadState = {
  initialized: boolean;
  reads: Record<string, string>;
};

/** A running chat of a Bot, with the latest steps of its turn. */
export type ChatActivity = {
  /** `main` for the default chat, otherwise the ID of a named one. */
  id: string;
  title: string;
  /** The CLI it runs, which a named chat may have chosen for itself; older hosts leave it out. */
  cliType?: string;
  /** Empty while the turn is being prepared. */
  turnId: string;
  /** The message that takes the answer. */
  answerId: string;
  startedAt: string;
  /** The latest execution events, oldest first; long ones arrive shortened. */
  trace: ChatTraceEvent[];
  contextUsage?: ChatMessageContextUsage;
  waitingApproval: boolean;
};

/** A child task of a cluster team. An ended one stays listed for a minute, without its events. */
export type TeamTaskActivity = {
  taskId: string;
  /** Role of the child agent. */
  name: string;
  /** The chat that leads the team. */
  chatId: string;
  status: string;
  modelTier: string;
  cliType: string;
  startedAt: string;
  trace: ChatTraceEvent[];
};

export type BotActivity = { alias: string; chats: ChatActivity[]; tasks: TeamTaskActivity[] };

/** What every busy agent is doing; Bots without work are left out. */
export type ActivitySnapshot = {
  /** The host's clock when it answered. */
  now: string;
  items: BotActivity[];
};

export type WebNotificationEvent =
  | ChatCompletedNotificationEvent
  | ChatReadNotificationEvent
  | {
      type: string;
      id?: string;
      dedupeKey?: string;
      [key: string]: unknown;
    };

export type NotificationSocketStatus = "connecting" | "open" | "closed" | "reconnecting" | "error";

/**
 * Server hints that a chat session changed (`change`), and whether such hints are
 * currently being delivered (`status`). Chats sync on a hint and poll slowly while
 * hints are active; without them they keep the regular polling intervals.
 */
export type ChatSyncEvent =
  | { type: "change"; botAlias: string; agentId: string; reason: string }
  | { type: "status"; active: boolean };

export type NotificationSubscriptionOptions = {
  onStatus?: (status: NotificationSocketStatus) => void;
};

export type NotificationSubscription = {
  close: () => void;
  sendPresenceUpdate: (presence: NotificationPresenceUpdate) => void;
};

export type NotificationSettingsStatus = {
  pushPlusEnabled: boolean;
  pushPlusConfigured: boolean;
  pushPlusTopicConfigured?: boolean;
};

export type NotificationTestResult = {
  sent: boolean;
};

export type TerminalRuntimePlatform = "windows" | "linux" | "macos";

export type TerminalAction = {
  id: string;
  label: string;
  icon: string;
  windowsCommand: string;
  linuxCommand: string;
  macosCommand: string;
  cwd: string;
  confirm: boolean;
  enabled: boolean;
};

export type TerminalActionsEditableConfig = {
  schemaVersion: 1;
  actions: TerminalAction[];
};

export type TerminalActionsConfig = TerminalActionsEditableConfig & {
  configPath: string;
  exists: boolean;
  mtimeNs: string;
  editable: boolean;
  errors: string[];
  runtimePlatform: TerminalRuntimePlatform;
};

export type TerminalActionRunInput = {
  ownerId: string;
  confirmed?: boolean;
  cols?: number;
  rows?: number;
  shell?: string;
};

export type TerminalActionRunResult = {
  actionId: string;
  command: string;
  cwd: string;
  startedTerminal: boolean;
  snapshot: PersistentTerminalSnapshot;
};

/** One directory of a chain in which every directory holds only the next one. */
export type FileEntryChainLink = {
  name: string;
  childCount?: number;
};

export type FileEntry = {
  name: string;
  isDir: boolean;
  childCount?: number;
  /** Directories below this one that are its only descendants, outermost first. */
  compactChain?: FileEntryChainLink[];
  size?: number;
  updatedAt?: string;
};

export type FileReadOptions = { workspaceRelative?: boolean; expectedDirectory?: string };

export type FileUploadProgress = {
  uploadedBytes: number;
  totalBytes?: number;
  percent?: number;
};

export type FileReadMode = "head" | "cat";
export type FilePreviewKind = "text" | "image" | "html";

export type HtmlPreviewSession = {
  sessionId: string;
  entryUrl: string;
  entryPath: string;
  expiresAt: string;
};

export type FileReadResult = {
  content: string;
  mode: FileReadMode;
  workingDir?: string;
  fileSizeBytes?: number;
  isFullContent?: boolean;
  lastModifiedNs?: string;
  encoding?: string;
  previewKind?: FilePreviewKind;
  contentType?: string;
  contentBase64?: string;
};

/** A short-lived, read-only source snapshot issued by a language server. */
export type ExternalSourceReadResult = {
  sourceId: string;
  displayPath: string;
  content: string;
  encoding?: string;
  languageId?: string;
  lastModifiedNs?: string;
  fileSizeBytes?: number;
  uri?: string;
  scheme?: string;
};

export type FileWriteResult = {
  path: string;
  fileSizeBytes: number;
  lastModifiedNs: string;
  encoding?: string;
};

export type PluginViewRenderer = "waveform" | "table" | "tree" | "document" | "hex" | "media";
export type PluginViewMode = "snapshot" | "session";
export type PluginViewDataProfile = "light" | "heavy";

export type HostEffect =
  | { type: "open_file"; path: string; line?: number; column?: number }
  | { type: "reveal_in_files"; path: string }
  | { type: "copy_text"; text: string }
  | { type: "download_artifact"; artifactId: string; filename: string }
  | { type: "install_plugin_runtime" }
  | {
      type: "open_plugin_view";
      pluginId: string;
      viewId: string;
      title: string;
      input: Record<string, unknown>;
    };

export type PluginAction = {
  id: string;
  label: string;
  target: "plugin" | "host";
  location: "catalog" | "toolbar" | "row" | "node";
  icon?: string;
  tooltip?: string;
  variant?: "default" | "primary" | "danger";
  disabled?: boolean;
  payload?: Record<string, unknown>;
  confirm?: {
    title?: string;
    message?: string;
    confirmLabel?: string;
  };
  hostAction?: HostEffect;
};

export type PluginActionResult = {
  message?: string;
  refresh?: "none" | "view" | "session";
  hostEffects?: HostEffect[];
  closeSession?: boolean;
};

export type PluginActionInvokeInput = {
  viewId: string;
  sessionId?: string;
  actionId: string;
  payload?: Record<string, unknown>;
};

export type PluginRuntimeInstallResult = {
  ok: boolean;
  runtimeId: string;
  version: string;
  message: string;
  dotPath?: string;
};

export type PluginConfigFieldOption = {
  value: string;
  label: string;
};

export type PluginConfigField =
  | {
      key: string;
      label: string;
      type: "boolean";
      default?: boolean;
      description?: string;
    }
  | {
      key: string;
      label: string;
      type: "string";
      default?: string;
      description?: string;
      placeholder?: string;
    }
  | {
      key: string;
      label: string;
      type: "integer" | "number";
      default?: number;
      description?: string;
      placeholder?: string;
      minimum?: number;
      maximum?: number;
      step?: number;
    }
  | {
      key: string;
      label: string;
      type: "select";
      default?: string;
      description?: string;
      options: PluginConfigFieldOption[];
    };

export type PluginConfigSchema = {
  title?: string;
  sections: Array<{
    id: string;
    title?: string;
    description?: string;
    fields: PluginConfigField[];
  }>;
};

export type PluginRuntimePermissions = {
  workspaceRead: boolean;
  workspaceList: boolean;
  workspaceWrite: boolean;
  tempArtifacts: boolean;
};

/** An MCP server whose tools the plugin adds to local chats of these CLIs. */
export type PluginMcpServer = {
  id: string;
  cliTypes: string[];
  /** Tools of a `prompt` server only reach chats that bypass approvals. */
  approvalMode: "approve" | "prompt";
};

export type PluginSummary = {
  id: string;
  schemaVersion: 2;
  name: string;
  version: string;
  description: string;
  /** Inline data URL built by the host from the manifest `icon` file. */
  iconUrl?: string;
  enabled?: boolean;
  config?: Record<string, unknown>;
  views: Array<{
    id: string;
    title: string;
    renderer: PluginViewRenderer;
    viewMode: PluginViewMode;
    dataProfile: PluginViewDataProfile;
  }>;
  fileHandlers: Array<{ id: string; label: string; extensions: string[]; viewId: string }>;
  configSchema?: PluginConfigSchema;
  catalogActions: PluginAction[];
  mcpServers?: PluginMcpServer[];
  runtime: {
    type: string;
    entry: string;
    protocol: string;
    permissions: PluginRuntimePermissions;
  };
};

export type InstallablePluginSummary = {
  id: string;
  pluginId?: string;
  name: string;
  version: string;
  description: string;
  installed: boolean;
};

/** What a directory install did to the copy of the plugin installed before it. */
export type PluginInstallOutcome = "installed" | "upgraded" | "reinstalled" | "downgraded";

export type PluginInstallBatchItem = PluginSummary & {
  installOutcome: PluginInstallOutcome;
  /** Version installed before this batch; null when the plugin is new. */
  previousVersion: string | null;
};

export type PluginInstallBatchResult = {
  sourcePath: string;
  discovered: number;
  installed: PluginInstallBatchItem[];
};

export type PluginMarketInstalledSource = "market" | "bundled" | "local";

export type PluginMarketInstalled = {
  version: string;
  /** market = installed from the market; bundled = from examples/plugins; local = dev/other copy. */
  source: PluginMarketInstalledSource;
  enabled: boolean;
  /** Host Python/platform changed since install; reinstall the same version to repair. */
  dependenciesStale: boolean;
};

export type PluginMarketVersion = {
  version: string;
  channel: "stable" | "beta";
  /** RFC 3339 or "". */
  publishedAt: string;
  /** Plain text, may contain newlines. */
  changelog: string;
  yanked: boolean;
  compatible: boolean;
  /** Chinese text from the host, "" when compatible. */
  incompatibleReason: string;
  permissions: PluginRuntimePermissions;
  /** Bytes of the package the host would install, null if none for this platform. */
  packageSize: number | null;
};

export type PluginMarketPlugin = {
  id: string;
  name: string;
  summary: string;
  description: string;
  publisher: string;
  /** "" when absent. */
  homepage: string;
  license: string;
  categories: string[];
  /** e.g. [".csv", ".tsv"] */
  fileExtensions: string[];
  /** data: URL built by the host, "" when absent. */
  iconUrl: string;
  /** Newest compatible, non-yanked stable version; null = nothing installable. */
  latestVersion: string | null;
  installed: PluginMarketInstalled | null;
  /** Installed and latestVersion is newer. */
  updateAvailable: boolean;
  /** Newest first. */
  versions: PluginMarketVersion[];
};

export type PluginMarketOperationStage = "queued" | "downloading" | "verifying" | "dependencies" | "activating" | "done";

export type PluginMarketOperationItem = {
  pluginId: string;
  name: string;
  version: string;
  status: "pending" | "running" | "succeeded" | "failed";
  installOutcome: PluginInstallOutcome | null;
  previousVersion: string | null;
  error: { code: string; message: string } | null;
};

export type PluginMarketOperation = {
  operationId: string;
  kind: "install" | "upload";
  /** failed if any item failed. */
  status: "running" | "succeeded" | "failed";
  /** Stage of the item currently processed. */
  stage: PluginMarketOperationStage;
  /** Epoch seconds. */
  startedAt: number;
  finishedAt: number | null;
  /** Current download. */
  progress: { downloadedBytes: number; totalBytes: number } | null;
  items: PluginMarketOperationItem[];
  /** Tail of dependency-install (pip) output, may be empty. */
  log: string[];
  /** First failure. */
  error: { code: string; message: string } | null;
};

export type PluginMarketCatalog = {
  enabled: boolean;
  url: string;
  /** Market display name, may be "". */
  name: string;
  generatedAt: string;
  /** Epoch seconds of the last successful fetch, null if never. */
  fetchedAt: number | null;
  lastError: { code: string; message: string } | null;
  host: { version: string; platform: string; python: string };
  canInstall: boolean;
  canUpload: boolean;
  updatesAvailable: number;
  plugins: PluginMarketPlugin[];
  /** Latest operation (running or finished). */
  activeOperation: PluginMarketOperation | null;
};

export type PluginMarketInstallItem = { pluginId: string; version?: string };

export type PluginUpdateInput = {
  enabled?: boolean;
  config?: Record<string, unknown>;
};

export type PluginOpenTarget = {
  pluginId: string;
  viewId: string;
  title: string;
  input: Record<string, unknown>;
};

export type FileOpenTarget =
  | { kind: "file"; pluginTargets?: PluginOpenTarget[] }
  | ({ kind: "plugin_view" } & PluginOpenTarget);

export type WaveformTrackSegment = {
  start: number;
  end: number;
  value: string;
  kind?: "dense";
  transitionCount?: number;
};

export type WaveformTrack = {
  signalId: string;
  label: string;
  width: number;
  segments: WaveformTrackSegment[];
};

export type WaveformSignalKind = "scalar" | "bus";

export type WaveformSignalSummary = {
  signalId: string;
  label: string;
  scopeParts?: string[];
  name?: string;
  width: number;
  kind: WaveformSignalKind;
  recorded?: boolean;
  changeCount?: number;
  firstChangeTime?: number | null;
  lastChangeTime?: number | null;
};

export type WaveformOverviewBin = {
  start: number;
  end: number;
  activeSignalCount: number;
  transitionCount: number;
};

export type WaveformIndexStats = {
  fileSizeBytes: number;
  declaredSignalCount: number;
  recordedSignalCount: number;
  totalChangeCount: number;
  indexCacheHit: boolean;
  indexBuildMs: number;
};

export type WaveformLogEvent = {
  id: string;
  kind: string;
  message: string;
  line: number;
  simTime: number | null;
  tags: string[];
};

export type WaveformLogSummary = {
  logPath?: string;
  testStatus: "pass" | "fail" | "unknown";
  testName?: string;
  finishTime?: number;
  elapsed?: number;
  events: WaveformLogEvent[];
  missingSignals: string[];
  warnings?: string[];
};

export type WaveformBusStyle = "cross" | "box";

export type WaveformDisplayOptions = {
  defaultZoom?: number;
  zoomLevels?: number[];
  showTimeAxis?: boolean;
  busStyle?: WaveformBusStyle;
  labelWidth?: number;
  minWaveWidth?: number;
  pixelsPerTime?: number;
  axisHeight?: number;
  trackHeight?: number;
};

export type WaveformViewPayload = {
  path: string;
  timescale: string;
  startTime: number;
  endTime: number;
  tracks: WaveformTrack[];
  display?: WaveformDisplayOptions;
};

export type WaveformViewSummary = {
  path: string;
  timescale: string;
  startTime: number;
  endTime: number;
  display?: WaveformDisplayOptions;
  signals: WaveformSignalSummary[];
  defaultSignalIds: string[];
  overview?: { bins: WaveformOverviewBin[] };
  indexStats?: WaveformIndexStats;
  lodEnabled?: boolean;
  log?: WaveformLogSummary;
};

export type WaveformWindowPayload = {
  startTime: number;
  endTime: number;
  tracks: WaveformTrack[];
};

export type WaveformInspectValue = {
  signalId: string;
  value: string | null;
  recorded: boolean;
  exact: true;
};

export type WaveformInspectPayload = {
  time: number;
  values: WaveformInspectValue[];
};

export type TableColumn = {
  id: string;
  title: string;
  kind?: "text" | "number" | "badge" | "code" | "link";
  width?: number;
  align?: "left" | "center" | "right";
  sortable?: boolean;
  wrap?: boolean;
};

export type TableRow = {
  id: string;
  cells: Record<string, unknown>;
  actions?: PluginAction[];
};

export type TableSort = {
  columnId: string;
  direction: "asc" | "desc";
};

export type TableViewPayload = {
  columns: TableColumn[];
  rows: TableRow[];
  actions?: PluginAction[];
};

export type TableSheet = {
  id: string;
  title: string;
};

export type TableViewSummary = {
  columns: TableColumn[];
  totalRows: number;
  defaultPageSize: number;
  actions?: PluginAction[];
  /** Optional sheets of one session; windows are then requested with `sheetId`. */
  sheets?: TableSheet[];
  activeSheetId?: string | null;
  metadata?: {
    encoding?: string;
    delimiter?: string;
    hasHeader?: boolean;
    headerMode?: "auto" | "header" | "no-header";
    headerDecision?: string;
  };
};

export type TableWindowPayload = {
  offset?: number;
  limit?: number;
  totalRows: number;
  rows: TableRow[];
  appliedSort?: TableSort | null;
  /** Set by multi-sheet sessions; a window's own columns replace the summary columns. */
  sheetId?: string | null;
  columns?: TableColumn[];
  notice?: string;
};

export type TreeNode = {
  id: string;
  label: string;
  kind?: "folder" | "file" | "class" | "function" | "method" | "heading" | "symbol";
  secondaryText?: string;
  badges?: Array<{
    text: string;
    tone?: "default" | "info" | "success" | "warning" | "danger";
  }>;
  hasChildren?: boolean;
  payload?: Record<string, unknown>;
  description?: string;
  badge?: string;
  expandable?: boolean;
  children?: TreeNode[];
  actions?: PluginAction[];
};

/** `compact` draws single-line rows like the file tree: chevron, type icon, name, then badges as muted text. */
export type TreeViewDensity = "comfortable" | "compact";

export type TreeViewPayload = {
  roots: TreeNode[];
  actions?: PluginAction[];
  density?: TreeViewDensity;
  searchable?: boolean;
  searchPlaceholder?: string;
  statsText?: string;
  emptySearchText?: string;
};

export type TreeViewSummary = {
  roots?: TreeNode[];
  actions?: PluginAction[];
  density?: TreeViewDensity;
  searchable?: boolean;
  searchPlaceholder?: string;
  statsText?: string;
  emptySearchText?: string;
};

export type TreeWindowPayload = {
  op?: "children" | "search";
  nodeId?: string;
  roots?: TreeNode[];
  nodes?: TreeNode[];
  statsText?: string;
};

export type DocumentTextRun = {
  text: string;
  bold?: boolean;
  italic?: boolean;
  underline?: boolean;
  code?: boolean;
  color?: string;
  fontSizePx?: number;
  fontFamily?: string;
  fontFamilyEastAsia?: string;
  highlightColor?: string;
  shadingColor?: string;
};

export type DocumentParagraphFormat = {
  align?: "left" | "center" | "right" | "justify";
  indentLeftPx?: number;
  indentRightPx?: number;
  firstLineIndentPx?: number;
  spaceBeforePx?: number;
  spaceAfterPx?: number;
  lineSpacing?: { mode: "multiple" | "exact" | "atLeast"; value: number };
  textStyle?: Omit<DocumentTextRun, "text">;
};

export type DocumentWidth = { unit: "px" | "percent"; value: number };

export type DocumentBorder = {
  style: "none" | "solid" | "dashed" | "dotted" | "double";
  widthPx?: number;
  color?: string;
};

export type DocumentBorders = {
  top?: DocumentBorder;
  bottom?: DocumentBorder;
  left?: DocumentBorder;
  right?: DocumentBorder;
  insideHorizontal?: DocumentBorder;
  insideVertical?: DocumentBorder;
};

export type DocumentCellPadding = {
  topPx?: number;
  rightPx?: number;
  bottomPx?: number;
  leftPx?: number;
};

export type DocumentSlideFrame = {
  x: number;
  y: number;
  width: number;
  height: number;
};

export type DocumentSlideImageRef = {
  artifactId: string;
  filename: string;
  contentType: string;
  alt?: string;
  title?: string;
  widthPx?: number;
  heightPx?: number;
};

export type DocumentSlideBackground = {
  color?: string;
  image?: DocumentSlideImageRef;
};

export type DocumentSlideParagraph = {
  runs: DocumentTextRun[];
  bullet?: string;
  level?: number;
  align?: "left" | "center" | "right";
};

export type DocumentSlideItem =
  | {
      type: "text";
      frame: DocumentSlideFrame;
      paragraphs: DocumentSlideParagraph[];
      zIndex?: number;
    }
  | {
      type: "image";
      frame: DocumentSlideFrame;
      image: DocumentSlideImageRef;
      zIndex?: number;
    }
  | {
      type: "table";
      frame: DocumentSlideFrame;
      rows: Array<{
        cells: Array<{
          runs: DocumentTextRun[];
        }>;
      }>;
      zIndex?: number;
    }
  | {
      type: "unsupported";
      frame: DocumentSlideFrame;
      label: string;
      zIndex?: number;
    };

export type DocumentImageBlock = DocumentSlideImageRef & {
  type: "image";
  caption?: string;
};

export type DocumentParagraphBlock =
  | {
      type: "heading";
      level: 1 | 2 | 3 | 4 | 5 | 6;
      runs: DocumentTextRun[];
      format?: DocumentParagraphFormat;
    }
  | {
      type: "paragraph";
      runs: DocumentTextRun[];
      format?: DocumentParagraphFormat;
    }
  | {
      type: "list_item";
      ordered?: boolean;
      depth?: number;
      marker?: string;
      markerStyle?: Omit<DocumentTextRun, "text">;
      runs: DocumentTextRun[];
      format?: DocumentParagraphFormat;
    };

export type DocumentBlock =
  | DocumentParagraphBlock
  | {
      type: "slide";
      slideNumber: number;
      title?: string;
      widthPx: number;
      heightPx: number;
      background?: DocumentSlideBackground;
      items: DocumentSlideItem[];
    }
  | DocumentImageBlock
  | {
      type: "table";
      width?: DocumentWidth;
      columnWidthsPx?: number[];
      borders?: DocumentBorders;
      shadingColor?: string;
      cellPadding?: DocumentCellPadding;
      rows: Array<{
        cells: Array<{
          runs: DocumentTextRun[];
          paragraphs?: Array<DocumentParagraphBlock | DocumentImageBlock>;
          width?: DocumentWidth;
          borders?: DocumentBorders;
          shadingColor?: string;
          padding?: DocumentCellPadding;
          verticalAlign?: "top" | "center" | "bottom";
          rowSpan?: number;
          colSpan?: number;
        }>;
      }>;
    };

export type DocumentViewPayload = {
  path: string;
  pdf?: { artifactId: string };
  formatting?: "document";
  title?: string;
  statsText?: string;
  actions?: PluginAction[];
  blocks: DocumentBlock[];
};

export type DocumentSectionSummary = {
  id?: string;
  sectionId?: string;
  title?: string;
  label?: string;
  level?: number;
  headingLevel?: number | null;
  blockCount?: number;
};

export type DocumentViewSummary = {
  path: string;
  title?: string;
  statsText?: string;
  formatting?: "document";
  sections: DocumentSectionSummary[];
  actions?: PluginAction[];
};

export type DocumentWindowPayload = {
  sectionId: string;
  blocks: DocumentBlock[];
};

export type DocumentSessionSummary = DocumentViewSummary;
export type DocumentSessionWindow = DocumentWindowPayload;

export type HexEntropyBucket = {
  index: number;
  startOffset: number;
  endOffset: number;
  entropy: number;
};

export type HexRow = {
  offset: number;
  hex: string[];
  ascii: string;
};

export type HexViewPayload = {
  path: string;
  fileSizeBytes: number;
  previewBytes: number;
  bytesPerRow: number;
  truncated?: boolean;
  statsText?: string;
  entropyBuckets: HexEntropyBucket[];
  rows: HexRow[];
};

export type MediaViewPayload = {
  path: string;
  mediaType: "audio" | "video" | "midi";
};

export type PluginViewWindowRequest = Record<string, unknown>;
export type PluginViewWindowPayload = Record<string, unknown>;

export type WaveformSnapshotRenderResult = {
  pluginId: string;
  viewId: string;
  title: string;
  renderer: "waveform";
  mode: "snapshot";
  payload: WaveformViewPayload;
};

export type TableSnapshotRenderResult = {
  pluginId: string;
  viewId: string;
  title: string;
  renderer: "table";
  mode: "snapshot";
  payload: TableViewPayload;
};

export type TreeSnapshotRenderResult = {
  pluginId: string;
  viewId: string;
  title: string;
  renderer: "tree";
  mode: "snapshot";
  payload: TreeViewPayload;
};

export type DocumentSnapshotRenderResult = {
  pluginId: string;
  viewId: string;
  title: string;
  renderer: "document";
  mode: "snapshot";
  payload: DocumentViewPayload;
};

export type DocumentSessionRenderResult = {
  pluginId: string;
  viewId: string;
  title: string;
  renderer: "document";
  mode: "session";
  sessionId: string;
  summary: DocumentViewSummary;
  initialWindow: DocumentWindowPayload;
};

export type HexSnapshotRenderResult = {
  pluginId: string;
  viewId: string;
  title: string;
  renderer: "hex";
  mode: "snapshot";
  payload: HexViewPayload;
};

export type MediaSnapshotRenderResult = {
  pluginId: string;
  viewId: string;
  title: string;
  renderer: "media";
  mode: "snapshot";
  payload: MediaViewPayload;
};

export type WaveformSessionRenderResult = {
  pluginId: string;
  viewId: string;
  title: string;
  renderer: "waveform";
  mode: "session";
  sessionId: string;
  summary: WaveformViewSummary;
  initialWindow: WaveformWindowPayload;
};

export type TableSessionRenderResult = {
  pluginId: string;
  viewId: string;
  title: string;
  renderer: "table";
  mode: "session";
  sessionId: string;
  summary: TableViewSummary;
  initialWindow: TableWindowPayload;
};

export type TreeSessionRenderResult = {
  pluginId: string;
  viewId: string;
  title: string;
  renderer: "tree";
  mode: "session";
  sessionId: string;
  summary: TreeViewSummary;
  initialWindow: TreeWindowPayload;
};

export type PluginSnapshotRenderResult =
  | WaveformSnapshotRenderResult
  | TableSnapshotRenderResult
  | TreeSnapshotRenderResult
  | DocumentSnapshotRenderResult
  | HexSnapshotRenderResult
  | MediaSnapshotRenderResult;

export type PluginSessionRenderResult =
  | WaveformSessionRenderResult
  | TableSessionRenderResult
  | TreeSessionRenderResult
  | DocumentSessionRenderResult;

export type PluginRenderResult = PluginSnapshotRenderResult | PluginSessionRenderResult;

export type FileCreateResult = {
  path: string;
  fileSizeBytes: number;
  lastModifiedNs: string;
};

export type FileCopyResult = {
  sourcePath: string;
  path: string;
  fileSizeBytes: number;
  lastModifiedNs: string;
};

export type FileCompressResult = FileCreateResult & {
  sourcePath: string;
};

export type FileRenameResult = {
  oldPath: string;
  path: string;
};

export type FileMoveResult = {
  oldPath: string;
  path: string;
};

export type FileDeleteOptions = {
  confirmReadonly?: boolean;
};

export type WorkspaceQuickOpenItem = {
  path: string;
  score: number;
};

export type WorkspaceQuickOpenResult = {
  items: WorkspaceQuickOpenItem[];
};

export type WorkspaceSearchMatch = {
  path: string;
  line: number;
  column: number;
  preview: string;
};

export type WorkspaceSearchResult = {
  items: WorkspaceSearchMatch[];
};

export type WorkspaceOutlineItem = {
  name: string;
  kind: "class" | "function" | "method" | "heading";
  line: number;
  level?: number;
  children?: WorkspaceOutlineItem[];
};

export type WorkspaceOutlineResult = {
  items: WorkspaceOutlineItem[];
};

export type CodeNavigationKind = "definition" | "implementation";

export type CodePosition = {
  line: number;
  column: number;
};

export type CodeRange = {
  start: CodePosition;
  end: CodePosition;
};

export type CodeNavigationDocument = {
  path?: string;
  sourceId?: string;
  languageId: string;
  version: number;
  content: string;
};

export type CodeNavigationRequest = {
  kind: CodeNavigationKind;
  requestId: string;
  document: CodeNavigationDocument;
  position: CodePosition;
};

export type CodeNavigationDocumentSyncEvent = "didOpen" | "didChange";

export type CodeNavigationDocumentChange = {
  range: CodeRange;
  text: string;
};

export type CodeNavigationDocumentSyncItem = {
  path: string;
  languageId: string;
  version: number;
  /** Full text is sent for full-sync servers and document opens. */
  content?: string;
  /** A single contiguous edit for incremental-sync servers. */
  change?: CodeNavigationDocumentChange;
};

export type WorkspaceDocumentSyncInput = {
  documents: CodeNavigationDocumentSyncItem[];
  event?: CodeNavigationDocumentSyncEvent;
};

export type WorkspaceDocumentCloseItem = {
  path: string;
  version?: number;
};

export type WorkspaceDocumentCloseInput = {
  documents: WorkspaceDocumentCloseItem[];
};

export type WorkspaceDocumentSyncResult = {
  accepted?: number;
  unchanged?: number;
  rejected?: number;
  documents?: Array<Record<string, unknown>>;
  rejections?: Array<Record<string, unknown>>;
  syncKind?: "full" | "incremental" | string;
  supportsIncrementalChanges?: boolean;
  maxDocumentBytes?: number;
  maxBatchDocuments?: number;
  maxBatchBytes?: number;
};

export type WorkspaceDocumentCloseResult = {
  closed?: number;
  documents?: Array<Record<string, unknown>>;
  missing?: string[];
};

export type CodeLocation = {
  targetType: "workspace" | "external";
  path?: string;
  displayPath?: string;
  sourceId?: string;
  provider: string;
  range: CodeRange;
  selectionRange: CodeRange;
  /** Source line at the location, when the producer read it. */
  preview?: string;
};

export type CodeNavigationResult = {
  requestId: string;
  items: CodeLocation[];
  message: string;
};

/** What the editor asks the workbench to resolve; references are listed instead of opened. */
export type CodeNavigationIntentKind = CodeNavigationKind | "references";

export type CodeNavigationIntent = {
  kind: CodeNavigationIntentKind;
  path: string;
  sourceId?: string;
  line: number;
  column: number;
  symbol?: string;
};

export type CodeIntelligenceKind =
  | "hover"
  | "references"
  | "documentSymbols"
  | "semanticTokens"
  | "completion"
  | "diagnostics";

export type CodeIntelligenceRequest = {
  kind: CodeIntelligenceKind;
  requestId: string;
  document: CodeNavigationDocument;
  /** Required for hover, references and completion. */
  position?: CodePosition;
  context?: {
    triggerCharacter?: string;
    includeDeclaration?: boolean;
  };
  /** Diagnostics only: how long the server may wait for a fresh result. */
  waitMs?: number;
};

export type CodeHoverContent = {
  kind: "markdown" | "plaintext";
  value: string;
};

export type CodeDocumentSymbol = {
  name: string;
  detail: string;
  kind: string;
  range: CodeRange;
  selectionRange: CodeRange;
  containerName?: string;
  children: CodeDocumentSymbol[];
};

export type CodeSemanticTokens = {
  legend: { types: string[]; modifiers: string[] };
  /** Five integers per token: line, column (both 1-based, code points), length, type index, modifier bits. */
  tokens: number[];
  /** 1-based inclusive line ranges the preprocessor excludes. */
  inactiveRanges: Array<{ startLine: number; endLine: number }>;
  version: number | null;
};

export type CodeCompletionItem = {
  label: string;
  kind: string;
  detail: string;
  documentation: string;
  insertText: string;
  filterText: string;
  sortText: string;
  textEdit: { range: CodeRange; newText: string } | null;
  deprecated: boolean;
};

export type CodeDiagnosticSeverity = "error" | "warning" | "info" | "hint";

export type CodeDiagnostic = {
  range: CodeRange;
  severity: CodeDiagnosticSeverity;
  message: string;
  source: string;
  code: string;
};

export type CodeReferenceLocation = CodeLocation & { preview: string };

/**
 * One response shape for every kind; fields that do not belong to the requested kind stay empty.
 * `available` is false when no language service can serve the file, `supported` when it lacks the feature.
 */
export type CodeIntelligenceResult = {
  requestId: string;
  kind: CodeIntelligenceKind;
  provider: string;
  available: boolean;
  supported: boolean;
  message: string;
  truncated: boolean;
  hover: { contents: CodeHoverContent[]; range: CodeRange | null };
  references: CodeReferenceLocation[];
  symbols: CodeDocumentSymbol[];
  semanticTokens: CodeSemanticTokens;
  completion: { items: CodeCompletionItem[]; isIncomplete: boolean };
  diagnostics: { items: CodeDiagnostic[]; version: number | null; ready: boolean };
};

export type ChatAttachmentUploadResult = {
  filename: string;
  savedPath: string;
  size: number;
};

/** A message waiting on the host until its chat can take it; the host starts it, not the page. */
export type ChatQueueMessage = {
  id: string;
  text: string;
  attachments: (ChatAttachmentUploadResult & { id: string })[];
  taskMode: ChatTaskMode;
  /** `failed` entries wait for an explicit retry or cancel. */
  status: "queued" | "failed";
  errorCode: string;
  errorMessage: string;
  createdAt: string;
  updatedAt: string;
  authorName: string;
};

/** A higher revision always describes a later queue state. */
export type ChatQueueState = {
  revision: number;
  message: ChatQueueMessage | null;
};

export type ChatQueueInput = {
  text: string;
  attachments: (ChatAttachmentUploadResult & { id: string })[];
  taskMode?: ChatTaskMode;
};

export type ChatQueueCancelResult = {
  removed: ChatQueueMessage | null;
  chatQueue: ChatQueueState;
};

export type ChatAttachmentDeleteResult = {
  filename: string;
  savedPath: string;
  existed: boolean;
  deleted: boolean;
};

export type PublicHostInfo = {
  username: string;
  operatingSystem: string;
  hardwarePlatform: string;
  hardwareSpec: string;
};

export type SessionState = {
  currentBotAlias: string;
  currentPath: string;
  isLoggedIn: boolean;
  token?: string;
  userId?: number;
  accountId?: string;
  username: string;
  role: AccountRole;
  capabilities: Capability[];
  allowedUserIds?: number[];
  isLocalAdmin?: boolean;
};

export type PersistentTerminalSnapshot = {
  started: boolean;
  closed: boolean;
  cwd: string;
  ptyMode: boolean | null;
  connectionText: string;
  lastSeq: number;
};

export type DebugProfile = {
  specVersion?: number;
  providerId: string;
  providerLabel: string;
  language?: string;
  configName: string;
  workspace?: string;
  target: Record<string, unknown>;
  prepare?: Record<string, unknown>;
  capabilities: DebugCapabilityMap;
  ui?: Record<string, unknown>;
  launchSchema: DebugLaunchSchema;
  launchDefaults: Record<string, unknown>;
  providerConfig?: Record<string, unknown>;
  program: string;
  cwd: string;
  miDebuggerPath: string;
  compileCommands?: string;
  prepareCommand: string;
  stopAtEntry: boolean;
  setupCommands: string[];
  remoteHost: string;
  remoteUser: string;
  remoteDir: string;
  remotePort: number;
  remote?: Record<string, unknown>;
  gdb?: Record<string, unknown>;
  sourceMaps?: Array<{ remote: string; local: string }>;
};

export type DebugPhase = "idle" | "starting" | "running" | "paused" | "stopping" | "error";

export type DebugCapabilityMap = {
  continue?: boolean;
  continueExecution?: boolean;
  pause?: boolean;
  next?: boolean;
  stepIn?: boolean;
  stepOut?: boolean;
  variables?: boolean;
  evaluate?: boolean;
  threads?: boolean;
  functionBreakpoints?: boolean;
  conditionalBreakpoints?: boolean;
  logpoints?: boolean;
  memory?: boolean;
  registers?: boolean;
  disassembly?: boolean;
};

export type DebugLaunchField = {
  key: string;
  label: string;
  type: "string" | "path" | "number" | "boolean" | "stringList" | "env" | "select";
  required?: boolean;
  secret?: boolean;
  placeholder?: string;
  options?: Array<{ value: string; label: string }>;
};

export type DebugLaunchSchema = {
  fields: DebugLaunchField[];
};

export type DebugBreakpoint = {
  source: string;
  line: number;
  verified: boolean;
  status?: "pending" | "verified" | "rejected";
  type?: "line" | "function";
  function?: string;
  condition?: string;
  hitCondition?: string;
  logMessage?: string;
  message?: string;
};

export type DebugFrame = {
  id: string;
  name: string;
  source: string;
  line: number;
  sourceResolved?: boolean;
  sourceReason?: string;
  originalSource?: string;
};

export type DebugScope = {
  name: string;
  variablesReference: string;
};

export type DebugVariable = {
  name: string;
  value: string;
  type?: string;
  variablesReference?: string;
};

export type DebugState = {
  phase: DebugPhase;
  detailPhase?: string;
  message: string;
  breakpoints: DebugBreakpoint[];
  frames: DebugFrame[];
  currentFrameId: string;
  scopes: DebugScope[];
  variables: Record<string, DebugVariable[]>;
};

export type DirectoryListing = {
  workingDir: string;
  supportsWorkspaceFileBase?: boolean;
  entries: FileEntry[];
  isVirtualRoot?: boolean;
};

export type DirectoryListingOptions = {
  includeChildCounts?: boolean;
};

export type BotWorkdirOpenResult = {
  opened: boolean;
  path: string;
  platform: string;
};

export type FileTreeRevealResult = {
  rootPath: string;
  highlightPath: string;
  expandedPaths: string[];
  branches: Record<string, FileEntry[]>;
};

export type CliParamField = {
  type: "boolean" | "string" | "number" | "string_list";
  enum?: string[];
  description?: string;
  nullable?: boolean;
  integer?: boolean;
};

export type CliCatalogStatus = "ready" | "fallback" | "unavailable" | "error" | "unknown" | string;

export type CliModelOption = {
  id: string;
  label?: string;
  /** Empty when the model has none, missing when nobody knows. */
  reasoningEfforts?: string[];
  defaultReasoningEffort?: string;
};

export type CliProviderOption = {
  id: string;
  label: string;
  defaultModel?: string;
  defaultReasoningEffort?: string;
  modelOptions?: CliModelOption[];
  reasoningEfforts?: string[];
};

/** A service (供应商), a model and an effort that only make sense together, saved in one step. */
export type CliSelectionRequest = {
  cliType: CliType;
  provider: string | null;
  model: string | null;
  reasoningEffort: string | null;
  agentId?: string;
};

export type CliParamsPayload = {
  cliType: CliType;
  cliPath?: string;
  params: Record<string, unknown>;
  defaults: Record<string, unknown>;
  schema: Record<string, CliParamField>;
  availability?: "available" | "missing" | "unsupported" | "error" | string;
  diagnostic?: string;
  providerOptions?: CliProviderOption[];
  modelOptionsByProvider?: Record<string, CliModelOption[]>;
  selectedProvider?: string;
  catalogStatus?: CliCatalogStatus;
  catalogDiagnostic?: string;
};

export type CreateBotInput = {
  alias: string;
  displayName?: string;
  cliType: CliType;
  cliPath: string;
  workingDir?: string;
  remoteWorkspace?: Pick<RemoteWorkspace, "connectionId" | "root">;
  bypassApprovalAndSandbox?: boolean;
};

export type PublicExposureSnapshot = {
  mode: "disabled" | "cloudflare_quick" | "manual" | "fixed_public_forward";
  status: "stopped" | "waiting_local" | "waiting_url" | "connected" | "verifying_public" | "starting" | "running" | "error";
  phase?: string;
  source: "disabled" | "quick_tunnel" | "manual_config" | "fixed_public_forward";
  publicUrl: string;
  localUrl: string;
  lastError: string;
  verified?: boolean;
  lastProbeAt?: string;
  lastProbeElapsedMs?: number;
  lastProbeError?: {
    errorClass?: string;
    errorText?: string;
    statusCode?: number | null;
  };
  registeredAt?: string;
  logTail?: string[];
  pid?: number | null;
  fixedPublicForwardEnabled?: boolean;
  nodeId?: string;
  basePath?: string;
  frpcManaged?: boolean;
  frpcExternal?: boolean;
  frpcNote?: string;
  frpcStatus?: string;
  frpcPid?: number | null;
  frpcLastError?: string;
  heartbeatStatus?: string;
  heartbeatLastAt?: string;
  heartbeatLastError?: string;
};

export type TunnelSnapshot = PublicExposureSnapshot;

export type GitChangedFile = {
  path: string;
  status: string;
  staged: boolean;
  unstaged: boolean;
  untracked: boolean;
  additions: number;
  deletions: number;
  stagedAdditions: number;
  stagedDeletions: number;
  unstagedAdditions: number;
  unstagedDeletions: number;
};

export type GitCommitSummary = {
  hash: string;
  shortHash: string;
  authorName: string;
  authoredAt: string;
  subject: string;
  message?: string;
};

export type GitTreeDecorationKind = "added" | "modified" | "ignored";

export type GitTreeStatus = {
  repoFound: boolean;
  workingDir: string;
  repoPath: string;
  items: Record<string, GitTreeDecorationKind>;
};

export type GitGraphScope = "all" | "current";

export type GitCommitGraphOptions = {
  scope?: GitGraphScope;
  limit?: number;
  cursor?: string;
};

export type GitCommitGraphRefKind = "head" | "local_branch" | "remote_branch" | "tag";

export type GitCommitGraphRef = {
  name: string;
  kind: GitCommitGraphRefKind;
  current: boolean;
};

export type GitCommitGraphEdge = {
  from: number;
  to: number;
  commit?: string;
};

export type GitCommitGraphLane = {
  column: number;
  width: number;
  edges: GitCommitGraphEdge[];
};

export type GitCommitGraphNode = {
  hash: string;
  shortHash: string;
  parents: string[];
  authorName: string;
  authoredAt: string;
  subject: string;
  message?: string;
  refs: GitCommitGraphRef[];
  graph: GitCommitGraphLane;
  canReset?: boolean;
};

export type GitCommitGraphPayload = {
  repoFound: boolean;
  scope: GitGraphScope;
  nodes: GitCommitGraphNode[];
  hasMore: boolean;
  nextCursor: string;
};

export const GIT_CAPABILITY_NAMES = [
  "tree_status",
  "commit_graph",
  "branches",
  "branch_mutation",
  "discard",
  "stash",
  "stash_create",
  "identity",
  "fetch",
  "pull",
  "merge",
  "push",
  "remotes",
  "publish",
  "commit_message_generation",
  "smart_commit",
] as const;

export type GitCapabilityName = (typeof GIT_CAPABILITY_NAMES)[number];

export type GitCapability = {
  available: boolean;
  reason: string;
  requiresConfirmation: boolean;
};

export type GitCapabilities = {
  capabilities: Record<GitCapabilityName, GitCapability>;
};

export type GitWorkspaceIdentity = {
  accountId: string;
  botAlias: string;
  root: string;
  connectionId: string;
  platform: string;
};

export type GitOverview = {
  repoFound: boolean;
  canInit: boolean;
  workingDir: string;
  repoPath: string;
  repoName: string;
  currentBranch: string;
  isClean: boolean;
  aheadCount: number;
  behindCount: number;
  changedFiles: GitChangedFile[];
  changedFilesTruncated: boolean;
  changedFilesTotalEstimate: number;
  statusTruncated: boolean;
  untrackedFilesTruncated: boolean;
  countLowerBound: number;
  countExact: boolean;
  truncationReason: string;
  recentCommits: GitCommitSummary[];
};

export type GitDiffSource = {
  path: string;
  staged: boolean;
};

export type GitDiffPayload = GitDiffSource & {
  diff: string;
  truncated: boolean;
};

export type GitActionResult = {
  message: string;
  overview: GitOverview;
};

export type GitSmartCommitStatus = "queued" | "running" | "succeeded" | "failed" | "canceled" | string;

export type GitSmartCommitPhase = "preflight" | "generating" | "staging" | "committing" | "done" | string;

export type GitSmartCommitJob = {
  jobId: string;
  alias: string;
  userId: number;
  status: GitSmartCommitStatus;
  phase: GitSmartCommitPhase;
  message: string;
  error: string;
  overview: GitOverview | null;
};

/** A long Git page action that keeps running on the server after the page closes. */
export type GitOperationKind = "fetch" | "pull" | "merge" | "push" | "commit" | "commit_message";
export type GitOperationStatus = "running" | "succeeded" | "failed";

export type GitOperationError = {
  status: number;
  code: string;
  message: string;
  data: unknown;
};

export type GitOperationJob = {
  operationId: string;
  alias: string;
  kind: GitOperationKind;
  status: GitOperationStatus;
  /** Epoch milliseconds. */
  startedAt: number;
  finishedAt: number | null;
  notice: string;
  /** The generated text of a `commit_message` operation. */
  commitMessage: string;
  overview: GitOverview | null;
  error: GitOperationError | null;
};

export type GitBranchSummary = {
  name: string;
  current: boolean;
  upstream: string;
  shortHash: string;
  subject: string;
};

export type GitBranchList = {
  currentBranch: string;
  branches: GitBranchSummary[];
};

export type GitResetMode = "soft" | "mixed" | "hard";

export type GitBranchResetResult = {
  message: string;
  overview: GitOverview;
  branches: GitBranchSummary[];
  currentBranch: string;
  headCommit: string;
};

export type GitStashEntry = {
  ref: string;
  hash: string;
  createdAt: string;
  message: string;
};

export type GitStashList = {
  items: GitStashEntry[];
};

export type GitIdentityScope = "global" | "local";

export type GitIdentity = {
  name: string;
  email: string;
};

export type GitIdentityConfig = {
  repoFound: boolean;
  repoPath: string;
  global: GitIdentity;
  local: GitIdentity;
};

export type GitCommitMessageCliConfig = {
  method?: "cli" | "llm";
  cliType: CliType;
  cliPath: string;
  timeoutSeconds: number;
  params: Record<string, unknown>;
  defaults: Record<string, unknown>;
  schema: Record<string, CliParamField>;
};

export type GitCommitMessageCliConfigUpdateInput = Partial<{
  method: "cli" | "llm";
  cliType: CliType;
  cliPath: string;
  timeoutSeconds: number;
  params: Record<string, unknown>;
}>;

export type GitCommitMessageGenerateResult = {
  message: string;
};

export type GitRemoteGitHubInfo = {
  owner: string;
  repo: string;
  fullName: string;
  htmlUrl: string;
  protocol: string;
};

export type GitRemoteEntry = {
  name: string;
  fetchUrl: string;
  pushUrl: string;
  protocol: string;
  hasEmbeddedCredentials: boolean;
  github: GitRemoteGitHubInfo | null;
};

export type GitRemoteList = {
  repoFound: boolean;
  workingDir: string;
  repoPath: string;
  currentBranch: string;
  upstream: string;
  hasCommits: boolean;
  remotes: GitRemoteEntry[];
  /** Local workspaces use the signed-in account's GitHub token for HTTPS github.com remotes. */
  githubAccountAuth: boolean;
};

export type GitHubAccountStatus = {
  connected: boolean;
  login: string;
  name: string;
  avatarUrl: string;
  htmlUrl: string;
  authMethod: "device" | "token" | "";
  tokenKind: string;
  scopes: string[];
  connectedAt: string;
  deviceFlowAvailable: boolean;
  tokenCreateUrl: string;
  requiredScopes: string[];
};

export type GitHubDeviceFlow = {
  flowId: string;
  userCode: string;
  verificationUri: string;
  expiresIn: number;
  interval: number;
};

export type GitHubDevicePollResult = {
  status: "pending" | "connected" | "expired" | "denied";
  interval: number;
  expiresIn: number;
  account: GitHubAccountStatus | null;
};

export type GitHubRepository = {
  id: number;
  name: string;
  fullName: string;
  owner: string;
  private: boolean;
  archived: boolean;
  description: string;
  htmlUrl: string;
  cloneUrl: string;
  sshUrl: string;
  defaultBranch: string;
  pushedAt: string;
  canPush: boolean;
};

export type GitHubRepositoryPage = {
  items: GitHubRepository[];
  page: number;
  hasMore: boolean;
};

export type GitHubOwner = {
  login: string;
  type: "user" | "org";
  avatarUrl: string;
};

export type GitHubCreateRepositoryInput = {
  owner: string;
  name: string;
  description: string;
  private: boolean;
};

export type AppUpdatePackageKind = "installer" | "portable" | "linux" | "linux-portable" | "macos" | "unknown" | "";

export type AppUpdatePhase = "preparing" | "ready" | "waiting_restart" | "applying" | "awaiting_health"
  | "succeeded" | "failed" | "cancelled" | "rolling_back" | "rolled_back" | "recovery_required";

export type AppUpdateLauncher = {
  supported: boolean;
  protocol: number;
  command: string;
  reason: string;
};

export type AppUpdateJob = {
  jobId: string;
  revision: number;
  phase: AppUpdatePhase;
  currentVersion: string;
  targetVersion: string;
  packageKind: AppUpdatePackageKind;
  packageSha256: string;
  progress: AppUpdateDownloadProgress;
  error: string;
  launcher: AppUpdateLauncher;
  backupDir: string;
  jobDir: string;
  preparationLog: string;
  runnerLog: string;
  result: unknown;
  requiresPreparation?: boolean;
};

/** Host-side `npm run build` that precedes an Admin Center restart. */
export type FrontendRebuildStatus = {
  status: "idle" | "running" | "succeeded" | "failed";
  startedAt: string;
  finishedAt: string;
  error: string;
  restartRequested: boolean;
};

export type AppUpdateStatus = {
  revision: number;
  job: AppUpdateJob | null;
  launcher: AppUpdateLauncher;
  lastCheck: { checkedAt: string; ok: boolean | null; cached: boolean; error: string };
  currentVersion: string;
  currentPackageKind: AppUpdatePackageKind;
  updateEnabled: boolean;
  updateChannel: "release";
  lastCheckedAt: string;
  latestVersion: string;
  updateAvailable: boolean;
  latestReleaseUrl: string;
  latestNotes: string;
  pendingUpdateVersion: string;
  pendingUpdatePath: string;
  pendingUpdateNotes: string;
  pendingUpdatePlatform: string;
  pendingUpdatePackageKind: AppUpdatePackageKind;
  lastError: string;
};

export type AppUpdateDownloadProgress = {
  phase: string;
  downloadedBytes: number;
  totalBytes?: number;
  percent?: number;
  message?: string;
};

export type OfflineUpdatePackageItem = {
  name: string;
  path: string;
  version: string;
  packageKind: AppUpdatePackageKind;
  sizeBytes: number;
  valid: boolean;
  error: string;
};

export type OfflineUpdatePackageList = {
  artifactsDir: string;
  items: OfflineUpdatePackageItem[];
};

export type LanChatMode = "off" | "host" | "join";
export type LanChatConversationKind = "group" | "dm";

export type LanChatConfig = {
  mode: LanChatMode;
  roomName: string;
  instanceId: string;
  instanceName: string;
  hostUrl: string;
  roomKey?: string;
  roomKeyPreview: string;
  lanOnly: boolean;
  autoConnect: boolean;
};

export type LanChatConfigInput = Partial<{
  mode: LanChatMode;
  roomName: string;
  instanceName: string;
  hostUrl: string;
  roomKey: string;
  lanOnly: boolean;
  autoConnect: boolean;
}>;

export type LanChatParticipant = {
  roomUserId: string;
  accountId: string;
  username: string;
  displayName: string;
  instanceId: string;
  instanceName: string;
  online: boolean;
  lastSeenAt: string;
};

export type LanChatMessage = {
  id: string;
  seq: number;
  conversationId: string;
  kind: LanChatConversationKind;
  sender: LanChatParticipant;
  text: string;
  createdAt: string;
};

export type LanChatConversation = {
  id: string;
  kind: LanChatConversationKind;
  title: string;
  participantIds: string[];
  lastMessage: LanChatMessage | null;
  unreadCount: number;
  updatedAt: string;
};

export type LanChatStatus = {
  mode: LanChatMode;
  connected: boolean;
  roomName: string;
  self: LanChatParticipant;
  onlineUsers: LanChatParticipant[];
  onlineNodes: Array<{ instanceId: string; connected: boolean }>;
  lastError: string;
};

export type LanChatEvent =
  | { type: "snapshot"; status: LanChatStatus }
  | { type: "message_created"; message: LanChatMessage }
  | { type: "conversation_updated"; conversation: LanChatConversation }
  | { type: "presence_updated"; status?: LanChatStatus }
  | { type: "read_updated"; conversationId: string; lastReadSeq: number }
  | { type: "config_updated"; config: LanChatConfig };
