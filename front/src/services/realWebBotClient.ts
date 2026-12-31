import { bindChatSession } from "./chatSessionClient";
import { mapChatTranslation, mapUserTranslationUpdate } from "../utils/chatTranslation";
import {
  mapAgentProviderChange,
  mapAgentProviderOffer,
  mapAgentProviderOverview,
  mapAgentSourceOffer,
  serializeAgentProviderInput,
  type AgentProviderChange,
  type AgentProviderCheckInput,
  type AgentProviderInput,
  type AgentProviderOffer,
  type AgentProviderOverview,
  type AgentSourceOffer,
} from "./agentProviders";
import { createBenchmarkClient } from "./benchmarks";
import { mapRemoteWorkspace, remoteConnectionBody } from "./remoteWorkspace";
import { cliTypeLabel, isCodexCli } from "../utils/cliType";
import {
  CLI_TYPES,
  GIT_CAPABILITY_NAMES,
  WebApiClientError,
} from "./types";
import { appendFileLocation } from "../utils/fileLinks";
import { readHostClock } from "../utils/hostClock";
import { buildWsUrl, withApiBase } from "../utils/publicBase";
import { ChatStreamIncompleteError } from "./chatStreamError";
import { UploadedChatImages } from "./chatAttachmentImages";
import type {
  ActivitySnapshot,
  ThemeLibrary,
  ThemeCreateInput,
  ThemeUpdateInput,
  ThemeImportInput,
  ThemeIllustrationAsset,
  BotChatTranslationConfig,
  ChatTranslationConfig,
  ChatTranslationConfigInput,
  ChatTranslation,
  ChatTurnFailure,
  ChatQueueCancelResult,
  ChatQueueInput,
  ChatQueueMessage,
  ChatQueueState,
  AdminUser,
  AdminUserUpdateInput,
  AccountRole,
  AnnouncementCategory,
  CreateAnnouncementInput,
  AnnouncementItem,
  AnnouncementListResult,
  ChatReadState,
  AnnouncementSeverity,
  ScheduledTask,
  ScheduledTaskInput,
  ScheduledTaskListResult,
  ScheduledTaskPatchInput,
  ScheduledTaskRun,
  ScheduledTaskRunStatus,
  ScheduledTaskTrigger,
  ScheduledTaskWeekday,
  AppUpdateDownloadProgress,
  AppUpdateJob,
  AppUpdateLauncher,
  AppUpdatePackageKind,
  AppUpdateStatus,
  Capability,
  FrontendRebuildStatus,
  AgentListResult,
  AgentScopedOptions,
  ChatSessionList,
  ChatSessionSummary,
  AgentSummary,
  GitActionResult,
  GitBranchResetResult,
  GitBranchList,
  GitCommitGraphEdge,
  GitCommitGraphOptions,
  GitCommitGraphPayload,
  GitCommitGraphRefKind,
  GitCommitMessageCliConfig,
  GitCommitMessageCliConfigUpdateInput,
  GitCommitMessageGenerateResult,
  GitCapabilities,
  GitCapabilityName,
  GitCommitSummary,
  GitDiffPayload,
  GitIdentityConfig,
  GitIdentityScope,
  GitRemoteEntry,
  GitRemoteList,
  GitHubAccountStatus,
  GitHubCreateRepositoryInput,
  GitHubDeviceFlow,
  GitHubDevicePollResult,
  GitHubOwner,
  GitHubRepository,
  GitHubRepositoryPage,
  GitResetMode,
  GitOverview,
  GitSmartCommitJob,
  GitOperationJob,
  GitOperationKind,
  GitStashList,
  GitTreeStatus,
  BotOverview,
  RemoteWorkspaceMcpDiagnostic,
  RemoteWorkspaceMcpState,
  RemoteWorkspaceMcpStatus,
  CodexVoiceCapability,
  CodexVoiceConnection,
  CodexVoiceConnectionOptions,
  CodexVoiceMessage,
  BotWorkdirOpenResult,
  BotStatus,
  BotSummary,
  ChatAttachmentDeleteResult,
  ChatAttachmentUploadResult,
  ChatExecutionMode,
  ChatSendOptions,
  ChatMessage,
  ChatMessageContextUsage,
  ChatEndlessEvent,
  ChatSyncEvent,
  ChatTraceDetails,
  ChatTraceEventRef,
  ChatTraceRequestOptions,
  ChatMessageMetaInfo,
  ChatStatusUpdate,
  ChatTraceEvent,
  CliErrorStatsFilters,
  CliErrorStatsItem,
  CliErrorStatsResult,
  CliErrorStatsSummary,
  TranslationErrorStatsItem,
  TranslationErrorStatsResult,
  CliErrorTopItem,
  CodexUsageAvailableRange,
  CodexUsageConfig,
  CodexRateLimitSample,
  CodexUsageProvider,
  CodexUsageProviderKind,
  CodexUsageProviderResolution,
  CodexUsageStats,
  CodexUsageStatsQuery,
  CodexUsageStatsRange,
  CodexUsageTimeBasis,
  ClaudeUsageConfig,
  ClaudeUsageStats,
  ClaudeUsageStatsQuery,
  UsageSamplesExportResult,
  CostStats,
  CostStatsConfig,
  CostStatsDimension,
  CostStatsGranularity,
  CostStatsProvider,
  CostStatsQuery,
  CostStatsRow,
  UsageSamplesImportResult,
  CliParamsPayload,
  CliModelOption,
  CliProviderOption,
  CliSelectionRequest,
  CliType,
  AgentClusterConfig,
  BotClusterConfig,
  ClusterConfigUpdateInput,
  ClusterConfigUpdateResult,
  ClusterMcpState,
  ClusterMcpTargetStatus,
  ClusterModelTier,
  ClusterTierConfig,
  ClusterTierConfigs,
  ClusterModelTiers,
  ClusterReasoningEfforts,
  ClusterSetupTarget,
  ClusterSetupPrepareResult,
  ClusterStatus,
  ClusterAgentTask,
  ClusterResizeBlockedData,
  ClusterResizeBlocker,
  ClusterSlotStatus,
  ClusterTeam,
  ClusterTeamAssignment,
  ClusterTaskMessage,
  ClusterTaskStatus,
  ConversationBulkDeleteResult,
  ConversationListResult,
  ConversationSearchHit,
  ConversationSearchMatchSource,
  ConversationSearchOptions,
  ConversationSearchResult,
  ConversationDeleteResult,
  ConversationArchiveResult,
  FavoriteAnswerInput,
  FavoriteAnswerItem,
  FavoriteAnswerListResult,
  PlanExecuteInput,
  PlanExecuteResult,
  ConversationSelectResult,
  ConversationExport,
  ConversationSummary,
  CreateBotInput,
  RemoveBotOptions,
  RemoveBotResult,
  DebugBreakpoint,
  DebugCapabilityMap,
  DebugFrame,
  DebugLaunchField,
  DebugLaunchSchema,
  DebugProfile,
  DebugScope,
  DebugState,
  DebugVariable,
  DirectoryListing,
  DirectoryListingOptions,
  EnvConfigFieldType,
  EnvConfigItem,
  EnvConfigPatchInput,
  EnvConfigPatchResult,
  EnvConfigPatchValue,
  EnvConfigSnapshot,
  WeixinGatewayStatus,
  WeixinSetup,
  WeixinSetupState,
  FileOpenTarget,
  FileTreeRevealResult,
  FileCopyResult,
  FileCompressResult,
  FileCreateResult,
  FileDeleteOptions,
  FileUploadProgress,
  FileEntry,
  FileEntryChainLink,
  FileMoveResult,
  FileReadMode,
  FileReadOptions,
  FileReadResult,
  HtmlPreviewSession,
  FileRenameResult,
  FileWriteResult,
  InlineCompletionConfig,
  InlineCompletionConfigInput,
  InlineCompletionRequest,
  InlineCompletionResult,
  LanguageServerCatalog,
  LanguageServerInstallOptions,
  LanguageServerProviderId,
  LanguageServerRestartResult,
  LanguageServerProviderStatus,
  PluginActionInvokeInput,
  PluginActionResult,
  PluginRuntimeInstallResult,
  InstallablePluginSummary,
  PluginInstallBatchResult,
  PluginMarketCatalog,
  PluginMarketInstallItem,
  PluginMarketOperation,
  OfflineUpdatePackageList,
  PluginViewWindowRequest,
  PluginViewWindowPayload,
  PluginRenderResult,
  PluginSummary,
  PluginUpdateInput,
  PromptPreset,
  PersistentTerminalSnapshot,
  PublicHostInfo,
  RegisterCodeCreateResult,
  RegisterCodeGrant,
  RegisterCodeItem,
  RunningReply,
  SessionState,
  TerminalAction,
  TerminalActionRunInput,
  TerminalActionRunResult,
  TerminalActionsConfig,
  TerminalActionsEditableConfig,
  TerminalRuntimePlatform,
  TunnelSnapshot,
  UpdateBotWorkdirOptions,
  UserBotPermissions,
  CodeIntelligenceRequest,
  CodeIntelligenceResult,
  CodeNavigationRequest,
  CodeNavigationResult,
  ExternalSourceReadResult,
  WorkspaceDocumentSyncInput,
  WorkspaceDocumentSyncResult,
  WorkspaceDocumentCloseInput,
  WorkspaceDocumentCloseResult,
  WorkspaceOutlineResult,
  WorkspaceQuickOpenResult,
  WorkspaceSearchResult,
  WorkdirChangeConflict,
  HistoryDeltaResult,
  HistoryDeltaOptions,
  HistorySnapshotResult,
  SteerMessageResult,
  VoiceTaskBinding,
  VoiceTranscriptDetails,
  LanChatConfig,
  LanChatConfigInput,
  LanChatConversation,
  LanChatEvent,
  LanChatMessage,
  LanChatParticipant,
  LanChatStatus,
  NotificationPresenceUpdate,
  NotificationSettingsStatus,
  NotificationSocketStatus,
  NotificationSubscription,
  NotificationSubscriptionOptions,
  NotificationTestResult,
  StorageMigrationPreview,
  StorageMigrationSnapshot,
  StorageMigrationState,
  StorageMigrationStatus,
  WebNotificationEvent,
} from "./types";
import type { WebBotClient } from "./webBotClient";
import {
  emptyCodeIntelligenceResult,
  mapCodeIntelligenceResult,
  mapLanguageServerConfiguration,
} from "./codeIntelligenceMapping";
import { mergeMessageMeta, summarizeTrace } from "../utils/chatMessageMeta";
import { mapChatMessageContextUsage } from "../utils/contextUsage";
import {
  appendChatTraceEvent,
  mergeChatTraceEvents,
  traceEventsEquivalent,
} from "../utils/cliTranscript";

type JsonEnvelope<T> = {
  ok: boolean;
  data: T;
  error?: {
    code?: string;
    message?: string;
    data?: unknown;
  };
};

type RawCodeNavigationLocation = {
  target_type?: "workspace" | "external";
  targetType?: "workspace" | "external";
  path?: string;
  display_path?: string;
  displayPath?: string;
  source_id?: string;
  sourceId?: string;
  provider?: string;
  range?: {
    start?: { line?: number; column?: number };
    end?: { line?: number; column?: number };
  };
  selection_range?: {
    start?: { line?: number; column?: number };
    end?: { line?: number; column?: number };
  };
  selectionRange?: {
    start?: { line?: number; column?: number };
    end?: { line?: number; column?: number };
  };
};

type RawCodeNavigationResult = {
  request_id?: string;
  requestId?: string;
  message?: string;
  items?: RawCodeNavigationLocation | RawCodeNavigationLocation[] | null;
};

type RawWorkspaceDocumentSyncResult = {
  accepted?: number;
  unchanged?: number;
  rejected?: number;
  closed?: number;
  documents?: Array<Record<string, unknown>>;
  rejections?: Array<Record<string, unknown>>;
  missing?: string[];
  sync_kind?: string;
  syncKind?: string;
  supports_incremental_changes?: boolean;
  supportsIncrementalChanges?: boolean;
  max_document_bytes?: number;
  maxDocumentBytes?: number;
  max_batch_documents?: number;
  maxBatchDocuments?: number;
  max_batch_bytes?: number;
  maxBatchBytes?: number;
};

function mapWorkspaceDocumentSyncResult(raw: RawWorkspaceDocumentSyncResult | null | undefined): WorkspaceDocumentSyncResult {
  if (!raw) {
    return {};
  }
  const result: WorkspaceDocumentSyncResult = {};
  if (typeof raw.accepted === "number") result.accepted = raw.accepted;
  if (typeof raw.unchanged === "number") result.unchanged = raw.unchanged;
  if (typeof raw.rejected === "number") result.rejected = raw.rejected;
  if (Array.isArray(raw.documents)) result.documents = raw.documents;
  if (Array.isArray(raw.rejections)) result.rejections = raw.rejections;
  const syncKind = raw.syncKind || raw.sync_kind;
  if (typeof syncKind === "string" && syncKind) result.syncKind = syncKind;
  const supportsIncrementalChanges = typeof raw.supportsIncrementalChanges === "boolean"
    ? raw.supportsIncrementalChanges
    : raw.supports_incremental_changes;
  if (typeof supportsIncrementalChanges === "boolean") {
    result.supportsIncrementalChanges = supportsIncrementalChanges;
  }
  const maxDocumentBytes = typeof raw.maxDocumentBytes === "number"
    ? raw.maxDocumentBytes
    : raw.max_document_bytes;
  if (typeof maxDocumentBytes === "number") result.maxDocumentBytes = maxDocumentBytes;
  const maxBatchDocuments = typeof raw.maxBatchDocuments === "number"
    ? raw.maxBatchDocuments
    : raw.max_batch_documents;
  if (typeof maxBatchDocuments === "number") result.maxBatchDocuments = maxBatchDocuments;
  const maxBatchBytes = typeof raw.maxBatchBytes === "number" ? raw.maxBatchBytes : raw.max_batch_bytes;
  if (typeof maxBatchBytes === "number") result.maxBatchBytes = maxBatchBytes;
  return result;
}

function mapWorkspaceDocumentCloseResult(raw: RawWorkspaceDocumentSyncResult | null | undefined): WorkspaceDocumentCloseResult {
  if (!raw) return {};
  return {
    ...(typeof raw.closed === "number" ? { closed: raw.closed } : {}),
    ...(Array.isArray(raw.documents) ? { documents: raw.documents } : {}),
    ...(Array.isArray(raw.missing) ? { missing: raw.missing } : {}),
  };
}

type RawBotSummary = {
  voice?: CodexVoiceCapability;
  remote_workspace?: import("./remoteWorkspace").RawRemoteWorkspace;
  remote_workspace_status?: string;
  remoteWorkspaceStatus?: string;
  remote_workspace_mcp?: unknown;
  remoteWorkspaceMcp?: unknown;
  alias: string;
  display_name?: string;
  cli_type: CliType;
  cli_path?: string;
  status: string;
  is_processing?: boolean;
  service_status?: string;
  serviceStatus?: string;
  activity_status?: string;
  activityStatus?: string;
  busy_chat_sessions?: RawChatSession[];
  busy_agent_ids?: string[];
  busyAgentIds?: string[];
  busy_agent_names?: string[];
  busyAgentNames?: string[];
  busy_agent_count?: number;
  busyAgentCount?: number;
  agents?: RawAgentSummary[];
  working_dir: string;
  last_answer_completed_at?: string;
  lastAnswerCompletedAt?: string;
  last_answer_terminal_at?: string;
  lastAnswerTerminalAt?: string;
  last_answer_preview?: string;
  lastAnswerPreview?: string;
  enabled?: boolean;
  archived?: boolean;
  is_archived?: boolean;
  isArchived?: boolean;
  is_main?: boolean;
  can_operate?: boolean;
  canOperate?: boolean;
  effective_capabilities?: Capability[];
  effectiveCapabilities?: Capability[];
  owner_account_id?: string;
  ownerAccountId?: string;
  owner_username?: string;
  ownerUsername?: string;
  is_owned_by_current_user?: boolean;
  isOwnedByCurrentUser?: boolean;
  cluster?: Record<string, unknown>;
  prompt_presets?: RawPromptPreset[];
  promptPresets?: RawPromptPreset[];
  global_prompt_presets?: RawPromptPreset[];
  globalPromptPresets?: RawPromptPreset[];
  execution_mode?: string;
  executionMode?: string;
};

type RawPromptPreset = {
  id?: unknown;
  title?: unknown;
  content?: unknown;
};

type RawAgentSummary = {
  id?: string;
  name?: string;
  system_prompt?: string;
  systemPrompt?: string;
  enabled?: boolean;
  is_main?: boolean;
  isMain?: boolean;
  is_processing?: boolean;
  isProcessing?: boolean;
  message_count?: number;
  messageCount?: number;
  active_conversation_id?: string;
  activeConversationId?: string;
  created_at?: string;
  createdAt?: string;
  updated_at?: string;
  updatedAt?: string;
  cluster?: Record<string, unknown>;
};

type RawPublicHostInfo = {
  username?: string;
  operating_system?: string;
  hardware_platform?: string;
  hardware_spec?: string;
};

type RawHealthResponse = {
  ok?: boolean;
  service?: string;
  web_enabled?: boolean;
  host?: string;
  port?: number;
  host_info?: RawPublicHostInfo;
};

type RawInlineCompletionConfig = {
  enabled?: boolean;
  provider_type?: string;
  base_url?: string;
  api_key_set?: boolean;
  configured?: boolean;
  model?: string;
  temperature?: number;
  max_output_tokens?: number;
  request_timeout_seconds?: number;
  auto_trigger_enabled?: boolean;
  auto_trigger_delay_ms?: number;
  manual_trigger_enabled?: boolean;
  max_prefix_chars?: number;
  max_suffix_chars?: number;
  max_related_files?: number;
  max_related_file_bytes?: number;
  deny_globs?: string[];
};

type RawLanguageServerProviderStatus = {
  id?: string;
  provider?: string;
  status?: string;
  source?: string | null;
  version?: string;
  managedVersion?: string;
  managed_version?: string;
  commandSummary?: string;
  command_summary?: string;
  canInstall?: boolean;
  can_install?: boolean;
  canUpdate?: boolean;
  can_update?: boolean;
  message?: string;
  error?: string;
  runtimeState?: string;
  runtime_state?: string;
  runtimeMessage?: string;
  runtime_message?: string;
  implementationSupported?: boolean;
  implementation_supported?: boolean;
  configuration?: unknown;
};

type RawLanguageServerCatalog = {
  providers?: RawLanguageServerProviderStatus[];
  canRefresh?: boolean;
  can_refresh?: boolean;
};

type RawLanguageServerInstallResult = RawLanguageServerCatalog & {
  catalog?: RawLanguageServerCatalog;
};

type RawLanguageServerRestartResult = {
  provider?: string;
  provider_id?: string;
  restarted?: boolean;
  runtimeState?: string;
  runtime_state?: string;
  runtimeMessage?: string;
  runtime_message?: string;
};

type RawNotificationSettings = {
  pushplus_enabled?: boolean;
  pushplus_configured?: boolean;
  pushplus_topic_configured?: boolean;
  pushPlusEnabled?: boolean;
  pushPlusConfigured?: boolean;
  pushPlusTopicConfigured?: boolean;
};

type RawChatTranslationConfig = Omit<ChatTranslationConfig, "api_key_configured"> & {
  api_key_configured?: boolean;
  api_key_set?: boolean;
};

function mapChatTranslationConfig(raw: RawChatTranslationConfig): ChatTranslationConfig {
  const { api_key_set, ...config } = raw;
  return {
    ...config,
    method: raw.method === "cli" ? "cli" : "llm",
    cli_type: raw.cli_type || "codex",
    cli_path: raw.cli_path || "codex",
    cli_params: raw.cli_params || {},
    cli_defaults: raw.cli_defaults || {},
    cli_schema: raw.cli_schema || {},
    cli_options: raw.cli_options || {},
    target_languages: Array.isArray(raw.target_languages) ? raw.target_languages : [],
    user_failure_action: raw.user_failure_action === "wait" ? "wait" : "send_original",
    api_key_configured: Boolean(raw.api_key_configured ?? api_key_set),
  };
}

type RawHistoryItem = {
  translation?: unknown;
  agent_input_text?: string | null;
  id?: string;
  revision?: number | string | null;
  turn_id?: string;
  turnId?: string;
  conversation_id?: string;
  conversationId?: string;
  timestamp?: string;
  created_at?: string;
  updated_at?: string;
  updatedAt?: string;
  role: "user" | "assistant" | "system";
  content: string;
  state?: ChatMessage["state"];
  elapsed_seconds?: number;
  meta?: RawChatMessageMeta;
  author?: RawChatMessageAuthor | null;
};

type RawVoiceTaskBinding = {
  type?: string;
  seq?: number;
  tcb_turn_id?: string;
  tcbTurnId?: string;
  assistant_message_id?: string;
  assistantMessageId?: string;
  codex_turn_id?: string;
  codexTurnId?: string;
  thread_id?: string;
  threadId?: string;
  recovery_token?: string;
  recoveryToken?: string;
  client_generation?: string;
  clientGeneration?: string;
  realtime_session_id?: string;
  realtimeSessionId?: string;
  conversation_id?: string;
  conversationId?: string;
  state?: string;
  transcript_state?: string | VoiceTranscriptDetails;
  transcriptState?: string | VoiceTranscriptDetails;
  session_epoch?: number | string;
  sessionEpoch?: number | string;
};

type RawSteerChatResult = {
  status?: string;
  request_id?: string;
  requestId?: string;
  turn_id?: string;
  turnId?: string;
  assistant_message_id?: string;
  assistantMessageId?: string;
  user_message_id?: string;
  userMessageId?: string;
  conversation_id?: string;
  conversationId?: string;
  user_message?: RawHistoryItem | null;
  userMessage?: RawHistoryItem | null;
  user?: RawHistoryItem | null;
  message?: RawHistoryItem | null;
};

type RawChatMessageAuthor = {
  user_id?: number | string | null;
  userId?: number | string | null;
  account_id?: string | null;
  accountId?: string | null;
  username?: string | null;
  is_current_user?: boolean | null;
  isCurrentUser?: boolean | null;
};

type RawConversationSummary = {
  id?: string;
  bot_alias?: string;
  botAlias?: string;
  agent_id?: string;
  agentId?: string;
  cli_type?: string;
  cliType?: string;
  working_dir?: string;
  workingDir?: string;
  status?: string;
  native_provider?: string;
  nativeProvider?: string;
  native_session_id?: string;
  nativeSessionId?: string;
  title?: string;
  last_message_preview?: string;
  lastMessagePreview?: string;
  message_count?: number;
  messageCount?: number;
  pinned?: boolean;
  active?: boolean;
  cluster_team?: unknown;
  clusterTeam?: unknown;
  cluster_team_revision?: number;
  clusterTeamRevision?: number;
  created_at?: string;
  createdAt?: string;
  updated_at?: string;
  updatedAt?: string;
};

type RawFavoriteAnswerItem = {
  id?: string;
  bot_id?: number;
  botId?: number;
  bot_alias?: string;
  botAlias?: string;
  user_id?: number;
  userId?: number;
  agent_id?: string;
  agentId?: string;
  execution_mode?: string;
  executionMode?: string;
  conversation_id?: string;
  conversationId?: string;
  message_id?: string;
  messageId?: string;
  message_key?: string;
  messageKey?: string;
  turn_id?: string;
  turnId?: string;
  title?: string;
  preview?: string;
  answer_text?: string;
  answerText?: string;
  created_at?: string;
  createdAt?: string;
  favorited_at?: string;
  favoritedAt?: string;
};

type RawPlanExecuteResult = {
  plan_path?: string;
  conversation: RawConversationSummary;
  messages: RawHistoryItem[];
  execution_message?: string;
};

type RawConversationDeleteResult = {
  deleted_conversation_id?: string;
  deleted_favorite_count?: number;
  active_conversation_id?: string;
  native_session_cleared?: boolean;
  items?: RawConversationSummary[];
  messages?: RawHistoryItem[] | null;
};

type RawConversationBulkDeleteResult = {
  deleted_count?: number;
  deleted_favorite_count?: number;
  active_conversation_id?: string;
  native_session_cleared?: boolean;
  items?: RawConversationSummary[];
  messages?: RawHistoryItem[] | null;
};

type RawRemoveBotResult = {
  removed?: boolean;
  alias?: string;
  history_deleted?: boolean;
  history_deleted_count?: number;
  favorite_deleted_count?: number;
  workspace_path?: string;
  workspace_deleted?: boolean;
  workspace_missing?: boolean;
  errors?: Array<{ code?: string; message?: string }>;
};

type RawChatTraceEvent = {
  id?: string;
  ordinal?: number;
  sequence?: number;
  created_at?: string;
  createdAt?: string;
  kind?: string;
  summary?: string;
  source?: string;
  raw_type?: string;
  rawType?: string;
  title?: string;
  tool_name?: string;
  toolName?: string;
  call_id?: string;
  callId?: string;
  payload?: unknown;
  content_truncated?: boolean;
  payload_chars?: number;
  summary_chars?: number;
};

type RawActivitySnapshot = {
  now?: string;
  items?: {
    alias?: string;
    chats?: {
      id?: string;
      title?: string;
      cli_type?: string;
      turn_id?: string;
      assistant_message_id?: string;
      started_at?: string;
      trace?: RawChatTraceEvent[];
      context_usage?: unknown;
      waiting_approval?: boolean;
    }[];
    agents?: {
      name?: string;
      chat_id?: string;
      task_id?: string;
      status?: string;
      model_tier?: string;
      cli_type?: string;
      started_at?: string;
      trace?: RawChatTraceEvent[];
    }[];
  }[];
};

type RawChatMessageMeta = {
  completion_state?: string;
  completionState?: string;
  failure?: { kind?: string; provider?: string; resets_at?: string } | null;
  summary_kind?: string;
  summaryKind?: string;
  trace_version?: number;
  traceVersion?: number;
  trace_count?: number;
  traceCount?: number;
  tool_call_count?: number;
  toolCallCount?: number;
  process_count?: number;
  processCount?: number;
  trace?: RawChatTraceEvent[];
  native_source?: {
    provider?: string;
    session_id?: string;
  };
  nativeSource?: {
    provider?: string;
    sessionId?: string;
  };
  context_usage?: RawChatMessageContextUsage | null;
  contextUsage?: RawChatMessageContextUsage | null;
  endless_events?: RawChatEndlessEvent[];
  endlessEvents?: RawChatEndlessEvent[];
  endless_continue_count?: number;
  endlessContinueCount?: number;
  endless_group_id?: string;
  endlessGroupId?: string;
  voice?: RawVoiceTaskBinding | null;
};

type RawChatEndlessEvent = {
  kind?: string;
  type?: string;
  sequence?: number;
  order?: number;
  attempt?: number;
  text?: string;
  message?: string;
  code?: string;
  created_at?: string;
  createdAt?: string;
};

type RawChatMessageContextUsage = {
  provider?: string;
  source?: string;
  session_id?: string;
  used_tokens?: number;
  context_window?: number;
  context_left_percent?: number;
  context_used?: number;
  context_used_percent?: number;
  input_tokens?: number;
  cache_read_tokens?: number;
  cache_write_tokens?: number;
  output_tokens?: number;
  reasoning_tokens?: number;
  model?: string;
  used_display?: string;
  window_display?: string;
  status_text?: string;
  compaction_count?: number;
};

type RawChatTraceDetails = {
  message_id?: string;
  trace_count?: number;
  tool_call_count?: number;
  process_count?: number;
  trace?: RawChatTraceEvent[];
};

type RawClusterAgentTask = {
  task_id?: string;
  taskId?: string;
  agent_id?: string;
  agentId?: string;
  role_name?: string;
  roleName?: string;
  responsibility?: string;
  team_revision?: number;
  teamRevision?: number;
  assignment_revision?: number;
  assignmentRevision?: number;
  message?: string;
  status?: string;
  model_tier?: string;
  modelTier?: string;
  cli_type?: string;
  cliType?: string;
  execution_mode?: string;
  executionMode?: string;
  model?: string;
  reasoning_effort?: string;
  reasoningEffort?: string;
  timeout_seconds?: number;
  timeoutSeconds?: number;
  deadline_exceeded?: boolean;
  deadlineExceeded?: boolean;
  allow_write?: boolean;
  allowWrite?: boolean;
  created_at?: string;
  createdAt?: string;
  started_at?: string;
  startedAt?: string;
  completed_at?: string;
  completedAt?: string;
  message_count?: number;
  messageCount?: number;
  latest_message_sequence?: number;
  latestMessageSequence?: number;
  messages?: RawClusterTaskMessage[];
  output?: string;
  error?: string;
};

type RawClusterTaskMessage = {
  sequence?: number;
  task_id?: string;
  taskId?: string;
  agent_id?: string;
  agentId?: string;
  kind?: string;
  content?: string;
  created_at?: string;
  createdAt?: string;
};

type RawClusterTaskStatus = {
  tasks?: RawClusterAgentTask[];
  queued_count?: number;
  queuedCount?: number;
  running_count?: number;
  runningCount?: number;
  completed_count?: number;
  completedCount?: number;
  failed_count?: number;
  failedCount?: number;
  pending_count?: number;
  pendingCount?: number;
};

type RawActiveClusterRun = {
  run_id?: string;
  runId?: string;
  status?: string;
  team?: unknown;
  team_revision?: number;
  teamRevision?: number;
  capacity?: number;
  free_slots?: number;
  freeSlots?: number;
  slots?: unknown[];
  tasks?: RawClusterTaskStatus;
};

type RawFileEntry = {
  name: string;
  is_dir: boolean;
  child_count?: number;
  compact_chain?: Array<{ name?: unknown; child_count?: unknown }>;
  size?: number;
  updated_at?: string;
};

type RawFileReadResult = {
  content: string;
  mode?: FileReadMode;
  working_dir?: string;
  file_size_bytes?: number;
  is_full_content?: boolean;
  last_modified_ns?: string | number;
  encoding?: string;
  preview_kind?: "text" | "image";
  content_type?: string;
  content_base64?: string;
};

type RawExternalSourceReadResult = {
  source_id?: string;
  sourceId?: string;
  display_path?: string;
  displayPath?: string;
  path?: string;
  content?: string;
  encoding?: string;
  language_id?: string;
  languageId?: string;
  last_modified_ns?: string | number;
  lastModifiedNs?: string | number;
  file_size_bytes?: number;
  fileSizeBytes?: number;
  uri?: string;
  scheme?: string;
};

type RawFileWriteResult = {
  path: string;
  file_size_bytes: number;
  last_modified_ns: string | number;
  encoding?: string;
};

type RawFileCreateResult = {
  path: string;
  file_size_bytes: number;
  last_modified_ns: string | number;
};

type RawFileCopyResult = {
  source_path: string;
  path: string;
  file_size_bytes: number;
  last_modified_ns: string | number;
};

type RawFileCompressResult = RawFileCreateResult & {
  source_path: string;
};

type RawFileRenameResult = {
  old_path: string;
  path: string;
};

type RawFileMoveResult = {
  old_path: string;
  path: string;
};

type RawChatAttachmentUploadResult = {
  filename: string;
  saved_path: string;
  size: number;
};

type RawChatAttachmentDeleteResult = {
  filename: string;
  saved_path: string;
  existed: boolean;
  deleted: boolean;
};

type RawPersistentTerminalSnapshot = {
  started: boolean;
  closed: boolean;
  cwd: string;
  pty_mode?: boolean | null;
  connection_text?: string;
  last_seq?: number;
};

type RawTerminalActionRunResult = {
  actionId: string;
  command: string;
  cwd: string;
  startedTerminal: boolean;
  snapshot: RawPersistentTerminalSnapshot;
};

type RawRunningReply = {
  user_text?: string;
  preview_text?: string;
  started_at?: string;
  startedAt?: string;
  updated_at?: string;
  voice?: RawVoiceTaskBinding | null;
  meta?: { voice?: RawVoiceTaskBinding | null } | null;
};

type RawAuthSession = {
  user_id?: number;
  account_id?: string;
  username?: string;
  role?: AccountRole;
  capabilities?: Capability[];
  current_bot_alias?: string;
  current_path?: string;
  is_logged_in?: boolean;
  token?: string;
  allowed_user_ids?: number[];
  is_local_admin?: boolean;
};

type RawRegisterCodeUsage = {
  used_at: string;
  used_by: string;
};

type RawRegisterCodeItem = {
  code_id: string;
  code_preview: string;
  disabled: boolean;
  max_uses: number;
  used_count: number;
  remaining_uses: number;
  created_at: string;
  created_by: string;
  last_used_at: string;
  usage: RawRegisterCodeUsage[];
  grant?: RawRegisterCodeGrant | null;
};

type RawRegisterCodeGrant = {
  capabilities?: Capability[];
  allowed_bots?: string[];
};

type RawRegisterCodeCreateResult = RawRegisterCodeItem & {
  code: string;
};

type RawAdminUser = {
  account_id?: string;
  username?: string;
  role?: AccountRole;
  disabled?: boolean;
  capabilities?: Capability[];
  created_at?: string;
  allowed_bots?: string[];
  owned_bots?: string[];
  owned_bot_count?: number;
  bot_create_limit?: number;
};

type RawEnvConfigOption = string | {
  value?: string;
  label?: string;
};

type RawEnvConfigItem = {
  key?: string;
  label?: string;
  description?: string;
  type?: string;
  category?: string;
  value?: unknown;
  default?: unknown;
  default_value?: unknown;
  defaultValue?: unknown;
  source?: string;
  sensitive?: boolean;
  masked?: boolean;
  restart_required?: boolean;
  restartRequired?: boolean;
  rebuild_required?: boolean;
  rebuildRequired?: boolean;
  process_overridden?: boolean;
  processOverridden?: boolean;
  options?: RawEnvConfigOption[];
  validation?: Record<string, unknown>;
};

type RawEnvConfigSnapshot = {
  envPath?: string;
  env_path?: string;
  examplePath?: string;
  example_path?: string;
  items?: RawEnvConfigItem[];
};

type RawEnvConfigPatchResult = {
  changedKeys?: string[];
  changed_keys?: string[];
  reloadedKeys?: string[];
  reloaded_keys?: string[];
  restartRequiredKeys?: string[];
  restart_required_keys?: string[];
  rebuildRequiredKeys?: string[];
  rebuild_required_keys?: string[];
  backupPath?: string;
  backup_path?: string;
  projectEnvReloaded?: boolean;
  project_env_reloaded?: boolean;
  systemEnvironmentReloaded?: boolean;
  system_environment_reloaded?: boolean;
  systemEnvironmentSupported?: boolean;
  system_environment_supported?: boolean;
};

type RawWeixinSetup = {
  setup_id?: string;
  setupId?: string;
  status?: string;
  account_id?: string;
  accountId?: string;
  enabled?: boolean;
  configured?: boolean;
  needs_restart?: boolean;
  needsRestart?: boolean;
  expires_at?: number;
  expiresAt?: number;
  error_code?: string;
  errorCode?: string;
  error_message?: string;
  errorMessage?: string;
  qr_code_url?: string;
  qrCodeUrl?: string;
  qr_code_content?: string;
  qrCodeContent?: string;
  qr_code_image?: string;
  qrCodeImage?: string;
};

type RawWeixinStatus = {
  enabled?: boolean;
  configured?: boolean;
  account_id?: string;
  accountId?: string;
  allowed_user_count?: number;
  allowedUserCount?: number;
  connection_status?: string;
  connectionStatus?: string;
  setup?: RawWeixinSetup | null;
};

type RawAnnouncementSection = {
  label?: string;
  items?: unknown[];
};

type RawAnnouncementItem = {
  id?: string;
  published_at?: string;
  publishedAt?: string;
  publisher?: string;
  title?: string;
  category?: string;
  severity?: string;
  summary?: string;
  sections?: RawAnnouncementSection[];
};

type RawAnnouncementListResult = {
  items?: RawAnnouncementItem[];
  latest_id?: string;
  latestId?: string;
  last_seen_id?: string;
  lastSeenId?: string;
  has_unseen?: boolean;
  hasUnseen?: boolean;
};

type RawOfflineUpdatePackageItem = {
  name?: string;
  path?: string;
  version?: string;
  package_kind?: AppUpdatePackageKind;
  size_bytes?: number;
  valid?: boolean;
  error?: string;
};

type RawOfflineUpdatePackageList = {
  artifacts_dir?: string;
  items?: RawOfflineUpdatePackageItem[];
};

type RawCliParamsPayload = {
  cli_type?: CliType;
  cliType?: CliType;
  params: Record<string, unknown>;
  defaults: Record<string, unknown>;
  schema: Record<string, {
    type: "boolean" | "string" | "number" | "string_list";
    enum?: string[];
    description?: string;
    nullable?: boolean;
    integer?: boolean;
  }>;
  provider_options?: unknown;
  providerOptions?: unknown;
  model_options_by_provider?: unknown;
  modelOptionsByProvider?: unknown;
  selected_provider?: unknown;
  selectedProvider?: unknown;
  catalog_status?: unknown;
  catalogStatus?: unknown;
  catalog_diagnostic?: unknown;
  catalogDiagnostic?: unknown;
  availability?: unknown;
  available?: unknown;
  diagnostic?: unknown;
  status?: unknown;
};

const RESTART_SERVICE_REQUEST_TIMEOUT_MS = 4000;
const GET_NETWORK_RETRY_DELAY_MS = 500;

type RawTunnelSnapshot = {
  mode: "disabled" | "cloudflare_quick" | "manual" | "fixed_public_forward";
  status: "stopped" | "waiting_local" | "waiting_url" | "connected" | "verifying_public" | "starting" | "running" | "error";
  phase?: string;
  source: "disabled" | "quick_tunnel" | "manual_config" | "fixed_public_forward";
  public_url?: string;
  local_url?: string;
  last_error?: string;
  verified?: boolean;
  last_probe_at?: string;
  last_probe_elapsed_ms?: number;
  last_probe_error?: {
    error_class?: string;
    error_text?: string;
    status_code?: number | null;
  };
  registered_at?: string;
  log_tail?: string[];
  pid?: number | null;
  fixed_public_forward_enabled?: boolean;
  node_id?: string;
  base_path?: string;
  frpc_managed?: boolean;
  frpc_external?: boolean;
  frpc_note?: string;
  frpc_status?: string;
  frpc_pid?: number | null;
  frpc_last_error?: string;
  heartbeat_status?: string;
  heartbeat_last_at?: string;
  heartbeat_last_error?: string;
};

type RawGitChangedFile = {
  path: string;
  status: string;
  staged: boolean;
  unstaged: boolean;
  untracked: boolean;
  additions?: number;
  deletions?: number;
  staged_additions?: number;
  staged_deletions?: number;
  unstaged_additions?: number;
  unstaged_deletions?: number;
};

type RawGitCommitSummary = {
  hash: string;
  short_hash: string;
  author_name: string;
  authored_at: string;
  subject: string;
  message?: string;
};

type RawGitOverview = {
  repo_found: boolean;
  can_init: boolean;
  working_dir: string;
  repo_path: string;
  repo_name: string;
  current_branch: string;
  is_clean: boolean;
  ahead_count: number;
  behind_count: number;
  changed_files: RawGitChangedFile[];
  changed_files_truncated: boolean;
  changed_files_total_estimate: number;
  status_truncated: boolean;
  untracked_files_truncated: boolean;
  count_lower_bound: number;
  count_exact: boolean;
  truncation_reason: string;
  recent_commits: RawGitCommitSummary[];
};

type RawGitCapability = {
  available?: boolean;
  reason?: string;
  requires_confirmation?: boolean;
};

type RawGitCapabilities = {
  capabilities?: Partial<Record<GitCapabilityName, RawGitCapability>>;
};

type RawGitTreeStatus = {
  repo_found: boolean;
  working_dir: string;
  repo_path: string;
  items: Record<string, "added" | "modified" | "ignored">;
};

type RawGitCommitGraphRef = {
  name?: string;
  kind?: string;
  current?: boolean;
};

type RawGitCommitGraphEdge = {
  from?: unknown;
  to?: unknown;
  commit?: string;
};

type RawGitCommitGraphNode = {
  hash?: string;
  short_hash?: string;
  parents?: string[];
  author_name?: string;
  authored_at?: string;
  subject?: string;
  message?: string;
  refs?: RawGitCommitGraphRef[];
  graph?: {
    column?: number;
    width?: number;
    edges?: RawGitCommitGraphEdge[];
  };
  can_reset?: boolean;
};

type RawGitCommitGraphPayload = {
  repo_found?: boolean;
  scope?: string;
  nodes?: RawGitCommitGraphNode[];
  has_more?: boolean;
  next_cursor?: string;
};

type RawGitDiffPayload = {
  path: string;
  staged: boolean;
  diff: string;
  truncated: boolean;
};

type RawGitActionResult = {
  message: string;
  overview: RawGitOverview;
};

type RawGitBranchSummary = {
  name: string;
  current: boolean;
  upstream?: string;
  short_hash?: string;
  subject?: string;
};

type RawGitBranchList = {
  current_branch?: string;
  branches?: RawGitBranchSummary[];
};

type RawGitBranchResetResult = {
  message?: string;
  overview: RawGitOverview;
  branches?: RawGitBranchSummary[];
  current_branch?: string;
  head_commit?: string;
};

type RawGitStashEntry = {
  ref: string;
  hash?: string;
  created_at?: string;
  message?: string;
};

type RawGitStashList = {
  items?: RawGitStashEntry[];
};

type RawGitIdentity = {
  name?: string;
  email?: string;
};

type RawGitIdentityConfig = {
  repo_found?: boolean;
  repo_path?: string;
  global?: RawGitIdentity;
  local?: RawGitIdentity;
};

type RawGitCommitMessageCliConfig = {
  method?: "cli" | "llm";
  cli_type?: CliType;
  cli_path?: string;
  timeout_seconds?: number;
  params?: Record<string, unknown>;
  defaults?: Record<string, unknown>;
  schema?: RawCliParamsPayload["schema"];
};

type RawGitCommitMessageGenerateResult = {
  message?: string;
};

type RawGitSmartCommitJob = {
  job_id?: string;
  alias?: string;
  user_id?: number;
  status?: string;
  phase?: string;
  message?: string;
  error?: string;
  overview?: RawGitOverview | null;
};

type RawGitOperationJob = {
  operation_id?: string;
  alias?: string;
  kind?: string;
  status?: string;
  started_at?: number;
  finished_at?: number | null;
  notice?: string;
  commit_message?: string;
  overview?: RawGitOverview | null;
  error?: { status?: number; code?: string; message?: string; data?: unknown } | null;
};

type RawGitRemoteEntry = {
  name?: string;
  fetch_url?: string;
  push_url?: string;
  protocol?: string;
  has_embedded_credentials?: boolean;
  github?: {
    owner?: string;
    repo?: string;
    full_name?: string;
    html_url?: string;
    protocol?: string;
  } | null;
};

type RawGitRemoteList = {
  repo_found?: boolean;
  working_dir?: string;
  repo_path?: string;
  current_branch?: string;
  upstream?: string;
  has_commits?: boolean;
  remotes?: RawGitRemoteEntry[];
  github_account_auth?: boolean;
};

type RawGitHubAccountStatus = {
  connected?: boolean;
  login?: string;
  name?: string;
  avatar_url?: string;
  html_url?: string;
  auth_method?: string;
  token_kind?: string;
  scopes?: string[];
  connected_at?: string;
  device_flow_available?: boolean;
  token_create_url?: string;
  required_scopes?: string[];
};

type RawGitHubDeviceFlow = {
  flow_id?: string;
  user_code?: string;
  verification_uri?: string;
  expires_in?: number;
  interval?: number;
};

type RawGitHubDevicePollResult = {
  status?: string;
  interval?: number;
  expires_in?: number;
  account?: RawGitHubAccountStatus | null;
};

type RawGitHubRepository = {
  id?: number;
  name?: string;
  full_name?: string;
  owner?: string;
  private?: boolean;
  archived?: boolean;
  description?: string;
  html_url?: string;
  clone_url?: string;
  ssh_url?: string;
  default_branch?: string;
  pushed_at?: string;
  can_push?: boolean;
};

type RawGitHubRepositoryPage = {
  items?: RawGitHubRepository[];
  page?: number;
  has_more?: boolean;
};

type RawGitHubOwner = {
  login?: string;
  type?: string;
  avatar_url?: string;
};

type RawFrontendRebuildStatus = {
  status?: string;
  started_at?: string | null;
  finished_at?: string | null;
  error?: string;
  restart_requested?: boolean;
};

type RawAppUpdateStatus = {
  revision?: number;
  job?: {
    job_id: string;
    revision: number;
    phase: AppUpdateJob["phase"];
    current_version?: string;
    target_version?: string;
    package_kind?: AppUpdatePackageKind;
    package_sha256?: string;
    progress?: RawAppUpdateDownloadProgress;
    error?: string;
    launcher?: Partial<AppUpdateLauncher>;
    backup_dir?: string;
    job_dir?: string;
    preparation_log?: string;
    runner_log?: string;
    result?: unknown;
    requires_preparation?: boolean;
  } | null;
  launcher?: Partial<AppUpdateLauncher>;
  last_check?: { checked_at?: string; ok?: boolean; cached?: boolean; error?: string };
  current_version: string;
  current_package_kind?: AppUpdatePackageKind;
  update_enabled: boolean;
  update_channel: "release";
  last_checked_at?: string;
  last_available_version?: string;
  update_available?: boolean;
  last_available_release_url?: string;
  last_available_notes?: string;
  pending_update_version?: string;
  pending_update_path?: string;
  pending_update_notes?: string;
  pending_update_platform?: string;
  pending_update_package_kind?: AppUpdatePackageKind;
  update_last_error?: string;
};

type RawAppUpdateDownloadProgress = {
  phase?: string;
  downloaded_bytes?: number;
  total_bytes?: number;
  percent?: number;
  message?: string;
};

type RawCliErrorStatsItem = {
  bot_alias?: string;
  cli_type?: string;
  working_dir?: string;
  conversation_id?: string;
  turn_id?: string;
  started_at?: string;
  completed_at?: string;
  error_code?: string;
  error_message?: string;
  category?: string;
  duration_ms?: number | null;
};

type RawCliErrorTopItem = {
  message?: string;
  count?: number;
  category?: string;
  latest_at?: string;
};

type RawCliErrorStatsSummary = {
  total?: number;
  by_cli_type?: Record<string, number>;
  by_bot?: Record<string, number>;
  by_category?: Record<string, number>;
  latest_at?: string;
};

type RawCliErrorStatsResult = {
  summary?: RawCliErrorStatsSummary;
  top_errors?: RawCliErrorTopItem[];
  items?: RawCliErrorStatsItem[];
};

type RawTranslationErrorStatsItem = {
  id?: number;
  occurred_at?: string;
  bot_alias?: string;
  direction?: string;
  method?: string;
  backend?: string;
  error_code?: string;
  detail?: string;
  elapsed_ms?: number | null;
  message_id?: string;
};

type RawTranslationErrorStatsResult = {
  summary?: {
    total?: number;
    by_error?: Record<string, number>;
    by_direction?: Record<string, number>;
    by_bot?: Record<string, number>;
    latest_at?: string;
  };
  items?: RawTranslationErrorStatsItem[];
};

type RawCodexUsageProvider = {
  key?: string;
  kind?: string;
  label?: string;
  base_url?: string | null;
  resolution?: string;
};

type RawCodexUsageTimeBasis = {
  mode?: string;
  utc_offset?: string;
  today?: string;
};

type RawCodexUsageAvailableRange = {
  first_date?: string | null;
  last_date?: string | null;
};

type RawCodexRateLimitSample = {
  limit_id?: unknown;
  sampled_at?: unknown;
  used_percent?: unknown;
  window_minutes?: unknown;
  resets_at?: unknown;
  plan_type?: unknown;
  credits_balance?: unknown;
  origin?: unknown;
};

type RawUsageSamplesExport = {
  filename?: unknown;
  sample_count?: unknown;
  document?: unknown;
};

type RawUsageSamplesImport = {
  total?: unknown;
  inserted?: unknown;
  duplicates?: unknown;
  invalid?: unknown;
  inserted_by_provider?: {
    codex?: unknown;
    claude?: unknown;
  };
};

type RawCodexUsageConfig = {
  enabled?: boolean;
  current_provider?: RawCodexUsageProvider;
  time_basis?: RawCodexUsageTimeBasis;
  available_range?: RawCodexUsageAvailableRange;
};

type RawCostStatsConfig = {
  enabled?: Record<string, unknown>;
  time_basis?: RawCodexUsageTimeBasis;
  available_range?: RawCodexUsageAvailableRange;
};

type RawCostStats = RawCostStatsConfig & {
  range?: { start_date?: string; end_date?: string };
  granularity?: string;
  buckets?: unknown;
  dimensions?: Record<string, unknown>;
  rows?: unknown;
  previous_period?: {
    start_date?: string;
    end_date?: string;
    totals?: Array<{ provider?: string; currency?: string; amount?: unknown; turns?: unknown }>;
  };
};

type RawCodexUsageStats = {
  range?: {
    start_date?: string;
    end_date?: string;
  };
  enabled?: boolean;
  time_basis?: RawCodexUsageTimeBasis;
  available_range?: RawCodexUsageAvailableRange;
  rate_limit_samples?: RawCodexRateLimitSample[];
};

type StreamEventPayload =
  | { type: "meta"; [key: string]: unknown }
  | { type: "delta"; text?: string }
  | { type: "snapshot"; text?: string; elapsed_seconds?: number }
  | RawAppUpdateDownloadProgress & { type: "progress" }
  | {
      type: "status";
      elapsed_seconds?: number;
      preview_text?: string;
      replace_text?: string;
      context_usage?: RawChatMessageContextUsage | null;
      phase?: string;
      message?: string;
      lifecycle?: string;
    }
  | { type: "trace"; event?: RawChatTraceEvent }
  | { type: "log"; text?: string }
  | {
      type: "done";
      output?: string;
      elapsed_seconds?: number;
      script_name?: string;
      success?: boolean;
      message?: RawHistoryItem;
      status?: RawAppUpdateStatus;
    }
  | {
      type: "endless_error";
      output?: string;
      attempt?: number;
      next_delay_ms?: number;
      retry_at_ms?: number;
      created_at?: string;
      createdAt?: string;
      user_message_id?: string;
      message?: RawHistoryItem;
    }
  | {
      type: "endless_continue";
      attempt?: number;
      text?: string;
      created_at?: string;
      createdAt?: string;
    }
  | { type: "error"; message?: string; code?: string };

type StreamEvent = StreamEventPayload & {
  sequence?: number;
  turn_id?: string;
  turnId?: string;
  assistant_message_id?: string;
  assistantMessageId?: string;
};

function mapStatus(status: string, isProcessing = false): BotStatus {
  if (isProcessing) {
    return "busy";
  }
  if (status === "stopped" || status === "offline") {
    return "offline";
  }
  return "running";
}

function mapStatusText(status: BotStatus): string {
  if (status === "busy") {
    return "处理中";
  }
  if (status === "unread") {
    return "未读";
  }
  if (status === "offline") {
    return "离线";
  }
  return "运行中";
}

function mapPromptPresets(raw: unknown): PromptPreset[] {
  if (!Array.isArray(raw)) {
    return [];
  }
  return raw.map((item, index) => {
    const value = item && typeof item === "object" ? item as RawPromptPreset : {};
    return {
      id: String(value.id || `preset-${index + 1}`),
      title: String(value.title || ""),
      content: String(value.content || ""),
    };
  }).filter((item) => item.title.trim() && item.content.trim());
}

function serializePromptPresets(presets: PromptPreset[]) {
  return presets.map((preset) => ({
    id: preset.id,
    title: preset.title,
    content: preset.content,
  }));
}

function mapCliType(value: unknown): CliType {
  return value === "claude" || value === "codex_server" || value === "antigravity" || value === "deepseek" || value === "opencode" ? value : "codex";
}

function sessionCliType(raw: unknown): CliType {
  const cliType = CLI_TYPES.find((value) => value === raw);
  if (!cliType) throw new Error("服务返回了未知的聊天工具");
  return cliType;
}

type RawChatSession = {
  id: string;
  title: string;
  is_processing?: boolean;
  selected_cli_type?: string | null;
  effective_cli_type?: string;
};

const MAIN_AGENT_TITLE = "主 Agent";

function mapChatSession(raw: RawChatSession): ChatSessionSummary {
  if (!raw || typeof raw.id !== "string" || typeof raw.title !== "string") {
    throw new Error("服务返回了无效的 Agent");
  }
  // Older hosts title the default chat "主会话"; the interface always calls it the main Agent.
  const item: ChatSessionSummary = { id: raw.id, title: raw.id === "main" ? MAIN_AGENT_TITLE : raw.title };
  if (typeof raw.is_processing === "boolean") item.isProcessing = raw.is_processing;
  // A damaged saved choice has a public "unknown" marker. Other chats remain usable.
  const displayType = (value: string) => value === "unknown" ? "unknown" : sessionCliType(value);
  if (raw.selected_cli_type !== undefined) {
    item.selectedCliType = raw.selected_cli_type === null ? null : displayType(raw.selected_cli_type);
  }
  if (raw.effective_cli_type !== undefined) item.effectiveCliType = displayType(raw.effective_cli_type);
  return item;
}

function mapRemoteWorkspaceStatus(value: unknown) {
  return value === "disconnected" ? "disconnected" as const : "connected" as const;
}

function mapRemoteWorkspaceMcpStatus(value: unknown): RemoteWorkspaceMcpStatus | undefined {
  if (!value || typeof value !== "object") {
    return undefined;
  }
  const raw = value as Record<string, unknown>;
  const stateValue = String(raw.state || "missing");
  const state: RemoteWorkspaceMcpState = stateValue === "installed"
    || stateValue === "conflict"
    || stateValue === "broken"
    || stateValue === "stale"
    ? stateValue
    : "missing";
  const diagnostics = Array.isArray(raw.diagnostics)
    ? raw.diagnostics
      .filter((item): item is Record<string, unknown> => Boolean(item && typeof item === "object"))
      .map((item): RemoteWorkspaceMcpDiagnostic => ({
        code: typeof item.code === "string" ? item.code : undefined,
        kind: typeof item.kind === "string" ? item.kind : "unknown",
        message: String(item.message || ""),
        action: typeof item.action === "string" ? item.action : undefined,
      }))
      .filter((item) => item.message.trim())
    : [];
  const rawStatusLineCommand = raw.status_line_command ?? raw.statusLineCommand;
  const statusLineCommand = Array.isArray(rawStatusLineCommand)
    ? rawStatusLineCommand.map((item) => String(item))
    : undefined;
  const rawAllowedTools = raw.allowed_tools ?? raw.allowedTools;
  return {
    state,
    serverName: String(raw.server_name ?? raw.serverName ?? "tcb-remote"),
    message: typeof raw.message === "string" ? raw.message : undefined,
    configPath: typeof (raw.config_path ?? raw.configPath) === "string" ? String(raw.config_path ?? raw.configPath) : undefined,
    scope: typeof raw.scope === "string" ? raw.scope : undefined,
    allowedTools: Array.isArray(rawAllowedTools)
      ? rawAllowedTools.map((item) => String(item))
      : [],
    diagnostics,
    statusLineCommand,
    statusLineSnippet: typeof (raw.status_line_snippet ?? raw.statusLineSnippet) === "string"
      ? String(raw.status_line_snippet ?? raw.statusLineSnippet)
      : undefined,
    mcpSetupSnippet: typeof (raw.mcp_setup_snippet ?? raw.mcpSetupSnippet) === "string"
      ? String(raw.mcp_setup_snippet ?? raw.mcpSetupSnippet)
      : undefined,
    setupInstructions: typeof (raw.setup_instructions ?? raw.setupInstructions) === "string"
      ? String(raw.setup_instructions ?? raw.setupInstructions)
      : undefined,
    askPolicy: typeof (raw.ask_policy ?? raw.askPolicy) === "string"
      ? String(raw.ask_policy ?? raw.askPolicy)
      : undefined,
  };
}

function mapBotSummary(raw: RawBotSummary, isProcessing = false): BotSummary {
  const busyChatSessions = Array.isArray(raw.busy_chat_sessions) ? raw.busy_chat_sessions.map(mapChatSession) : undefined;
  const busyAgentIds = (raw.busy_agent_ids ?? raw.busyAgentIds ?? []).map((item) => String(item));
  const busyAgentNames = (raw.busy_agent_names ?? raw.busyAgentNames ?? []).map((item) => String(item));
  const hasExplicitBusyAgentCount = typeof raw.busy_agent_count !== "undefined" || typeof raw.busyAgentCount !== "undefined";
  const legacyProcessing = !busyChatSessions && busyAgentIds.length === 0 && isProcessing;
  const resolvedBusyAgentIds = legacyProcessing ? ["main"] : busyAgentIds;
  const resolvedBusyAgentNames = legacyProcessing ? ["主 agent"] : busyAgentNames;
  const busyAgentCount = legacyProcessing
    ? 1
    : Number(raw.busy_agent_count ?? raw.busyAgentCount ?? resolvedBusyAgentIds.length);
  const serviceStatus = (raw.service_status ?? raw.serviceStatus) === "offline" || raw.status === "stopped" || raw.status === "offline"
    ? "offline"
    : "online";
  const activityStatus = (raw.activity_status ?? raw.activityStatus) === "busy" || busyAgentCount > 0 || busyChatSessions?.length || isProcessing
    ? "busy"
    : "idle";
  const status = mapStatus(raw.status, activityStatus === "busy");
  const remoteWorkspace = raw.remote_workspace ? mapRemoteWorkspace(raw.remote_workspace) : undefined;
  const remoteWorkspaceMcp = mapRemoteWorkspaceMcpStatus(raw.remote_workspace_mcp ?? raw.remoteWorkspaceMcp);
  const summary: BotSummary = {
    alias: raw.alias,
    ...(typeof raw.display_name === "string" && raw.display_name.trim() ? { displayName: raw.display_name.trim() } : {}),
    cliType: mapCliType(raw.cli_type),
    status,
    serviceStatus,
    activityStatus,
    ...(busyChatSessions ? { busyChatSessions } : {}),
    busyAgentIds: resolvedBusyAgentIds,
    busyAgentNames: resolvedBusyAgentNames,
    busyAgentCount: hasExplicitBusyAgentCount || resolvedBusyAgentIds.length > 0 ? busyAgentCount : 0,
    workingDir: raw.working_dir,
    ...(remoteWorkspace ? {
      remoteWorkspace,
      remoteWorkspaceStatus: mapRemoteWorkspaceStatus(raw.remote_workspace_status ?? raw.remoteWorkspaceStatus),
    } : {}),
    ...(remoteWorkspaceMcp ? { remoteWorkspaceMcp } : {}),
    lastActiveText: mapStatusText(status),
    archived: Boolean(raw.archived ?? raw.is_archived ?? raw.isArchived),
  };
  if (raw.voice && typeof raw.voice.enabled === "boolean") {
    summary.voice = { enabled: raw.voice.enabled, reason: raw.voice.reason || "disabled" };
  }
  const latestAnswerCompletedAt = raw.last_answer_completed_at ?? raw.lastAnswerCompletedAt;
  if (typeof latestAnswerCompletedAt === "string" && latestAnswerCompletedAt.trim()) {
    summary.lastAnswerCompletedAt = latestAnswerCompletedAt;
  }
  const latestAnswerTerminalAt = raw.last_answer_terminal_at ?? raw.lastAnswerTerminalAt;
  if (typeof latestAnswerTerminalAt === "string" && latestAnswerTerminalAt.trim()) {
    summary.lastAnswerTerminalAt = latestAnswerTerminalAt;
  }
  const latestAnswerPreview = raw.last_answer_preview ?? raw.lastAnswerPreview;
  if (typeof latestAnswerPreview === "string" && latestAnswerPreview.trim()) {
    summary.lastAnswerPreview = latestAnswerPreview.trim();
  }
  if (Array.isArray(raw.agents)) {
    summary.agents = raw.agents.map(mapAgentSummary);
  }
  if (raw.cluster) {
    summary.cluster = mapBotClusterConfig(raw.cluster);
  }
  const rawPromptPresets = raw.prompt_presets ?? raw.promptPresets;
  if (Array.isArray(rawPromptPresets)) {
    summary.promptPresets = mapPromptPresets(rawPromptPresets);
  }
  const rawGlobalPromptPresets = raw.global_prompt_presets ?? raw.globalPromptPresets;
  if (Array.isArray(rawGlobalPromptPresets)) {
    summary.globalPromptPresets = mapPromptPresets(rawGlobalPromptPresets);
  }
  if (raw.cli_path) {
    summary.cliPath = raw.cli_path;
  }
  if (typeof raw.enabled === "boolean") {
    summary.enabled = raw.enabled;
  }
  if (typeof raw.is_main === "boolean") {
    summary.isMain = raw.is_main;
  }
  if (typeof raw.can_operate === "boolean" || typeof raw.canOperate === "boolean") {
    summary.canOperate = raw.can_operate ?? raw.canOperate;
  }
  if (Array.isArray(raw.effective_capabilities) || Array.isArray(raw.effectiveCapabilities)) {
    summary.effectiveCapabilities = (raw.effective_capabilities ?? raw.effectiveCapabilities ?? []).map((item) => item as Capability);
  }
  const executionMode = normalizeExecutionMode(raw.execution_mode ?? raw.executionMode);
  if (executionMode) {
    summary.executionMode = executionMode;
  }
  if (raw.owner_account_id || raw.ownerAccountId) {
    summary.ownerAccountId = String(raw.owner_account_id ?? raw.ownerAccountId ?? "");
  }
  if (raw.owner_username || raw.ownerUsername) {
    summary.ownerUsername = String(raw.owner_username ?? raw.ownerUsername ?? "");
  }
  if (typeof raw.is_owned_by_current_user === "boolean" || typeof raw.isOwnedByCurrentUser === "boolean") {
    summary.isOwnedByCurrentUser = raw.is_owned_by_current_user ?? raw.isOwnedByCurrentUser;
  }
  if (summary.cliType === "deepseek") {
    summary.cliPath ||= "dsh";
    summary.executionMode = "cli";
    summary.voice = { enabled: false, reason: "unsupported_cli" };
  } else if (summary.cliType === "opencode") {
    summary.cliPath ||= "opencode";
    summary.executionMode = "cli";
    summary.voice = { enabled: false, reason: "unsupported_cli" };
  }
  return summary;
}

function mapClusterModelTiers(raw: unknown): ClusterModelTiers {
  const value = raw && typeof raw === "object" ? raw as Record<string, unknown> : {};
  return {
    low: String(value.low || ""),
    medium: String(value.medium || ""),
    high: String(value.high || ""),
    professional: String(value.professional || ""),
  };
}

function mapClusterReasoningEfforts(raw: unknown): ClusterReasoningEfforts {
  return mapClusterModelTiers(raw);
}

const CLUSTER_MODEL_TIERS: ClusterModelTier[] = ["low", "medium", "high", "professional"];

function mapClusterTierConfig(
  raw: unknown,
  fallbackModel = "",
  fallbackReasoningEffort = "",
): ClusterTierConfig {
  const value = raw && typeof raw === "object" ? raw as Record<string, unknown> : {};
  return {
    cliType: String(value.cli_type ?? value.cliType ?? "").trim(),
    cliPath: String(value.cli_path ?? value.cliPath ?? "").trim(),
    provider: String(value.provider ?? "").trim(),
    model: String(value.model ?? fallbackModel ?? "").trim(),
    reasoningEffort: String(value.reasoning_effort ?? value.reasoningEffort ?? fallbackReasoningEffort ?? "").trim(),
  };
}

function mapClusterTierConfigs(
  raw: unknown,
  modelTiers: ClusterModelTiers,
  reasoningEfforts: ClusterReasoningEfforts,
): ClusterTierConfigs {
  const value = raw && typeof raw === "object" ? raw as Record<string, unknown> : {};
  return Object.fromEntries(CLUSTER_MODEL_TIERS.map((tier) => [
    tier,
    mapClusterTierConfig(value[tier], modelTiers[tier], reasoningEfforts[tier]),
  ])) as ClusterTierConfigs;
}

function mapBotClusterConfig(raw: unknown): BotClusterConfig {
  const value = raw && typeof raw === "object" ? raw as Record<string, unknown> : {};
  const rawWritePolicy = String(value.write_policy ?? value.writePolicy ?? "all_agents");
  const modelTiers = mapClusterModelTiers(value.model_tiers ?? value.modelTiers);
  const reasoningEfforts = mapClusterReasoningEfforts(value.reasoning_efforts ?? value.reasoningEfforts);
  return {
    enabled: Boolean(value.enabled),
    writePolicy: rawWritePolicy === "all_agents" ? "all_agents" : "main_only",
    maxParallelAgents: Number(value.max_parallel_agents ?? value.maxParallelAgents ?? 3),
    defaultTimeoutSeconds: Number(value.default_timeout_seconds ?? value.defaultTimeoutSeconds ?? 1800),
    modelTiers,
    reasoningEfforts,
    tierConfigs: mapClusterTierConfigs(value.tier_configs ?? value.tierConfigs, modelTiers, reasoningEfforts),
  };
}

function mapClusterTeamAssignment(raw: unknown): ClusterTeamAssignment {
  const value = raw && typeof raw === "object" ? raw as Record<string, unknown> : {};
  return {
    agentId: String(value.agent_id ?? value.agentId ?? value.id ?? ""),
    name: String(value.name ?? value.role_name ?? value.roleName ?? ""),
    responsibility: String(value.responsibility ?? value.description ?? ""),
    assignmentRevision: Number(value.assignment_revision ?? value.assignmentRevision ?? 0),
    lastModelTier: String(value.last_model_tier ?? value.lastModelTier ?? "") || undefined,
    lastCliType: String(value.last_cli_type ?? value.lastCliType ?? "") || undefined,
  };
}

function mapClusterTeam(raw: unknown): ClusterTeam | undefined {
  if (!raw || (typeof raw !== "object" && !Array.isArray(raw))) {
    return undefined;
  }
  const value = Array.isArray(raw) ? {} : raw as Record<string, unknown>;
  const assignments = Array.isArray(raw)
    ? raw
    : Array.isArray(value.assignments) ? value.assignments : [];
  return {
    version: 1,
    assignments: assignments.map(mapClusterTeamAssignment).filter((item) => item.agentId),
  };
}

function mapClusterSlotStatus(raw: unknown): ClusterSlotStatus {
  const value = raw && typeof raw === "object" ? raw as Record<string, unknown> : {};
  const status = String(value.status || "idle");
  return {
    agentId: String(value.agent_id ?? value.agentId ?? ""),
    assigned: Boolean(value.assigned),
    roleName: String(value.role_name ?? value.roleName ?? ""),
    responsibility: String(value.responsibility ?? ""),
    assignmentRevision: Number(value.assignment_revision ?? value.assignmentRevision ?? 0),
    status: status === "queued" || status === "running" || status === "idle" ? status : "unknown",
  };
}

function mapAgentClusterConfig(raw: unknown): AgentClusterConfig {
  const value = raw && typeof raw === "object" ? raw as Record<string, unknown> : {};
  return {
    allowCluster: value.allow_cluster !== false && value.allowCluster !== false,
    allowWrite: Boolean(value.allow_write ?? value.allowWrite ?? false),
    sessionPolicy: String(value.session_policy ?? value.sessionPolicy ?? "persistent") as AgentClusterConfig["sessionPolicy"],
    timeoutSeconds: Number(value.timeout_seconds ?? value.timeoutSeconds ?? 600),
  };
}

function mapAgentSummary(raw: RawAgentSummary): AgentSummary {
  return {
    id: String(raw.id || "main"),
    name: String(raw.name || (raw.id === "main" ? "主 agent" : raw.id || "agent")),
    systemPrompt: String(raw.system_prompt ?? raw.systemPrompt ?? ""),
    enabled: raw.enabled !== false,
    isMain: Boolean(raw.is_main ?? raw.isMain ?? raw.id === "main"),
    isProcessing: Boolean(raw.is_processing ?? raw.isProcessing ?? false),
    messageCount: Number(raw.message_count ?? raw.messageCount ?? 0),
    activeConversationId: String(raw.active_conversation_id ?? raw.activeConversationId ?? ""),
    createdAt: String(raw.created_at ?? raw.createdAt ?? ""),
    updatedAt: String(raw.updated_at ?? raw.updatedAt ?? ""),
    cluster: mapAgentClusterConfig(raw.cluster),
  };
}

function mapClusterStatus(raw: unknown): ClusterStatus {
  const value = raw && typeof raw === "object" ? raw as Record<string, unknown> : {};
  const mcp = value.mcp && typeof value.mcp === "object" ? value.mcp as Record<string, unknown> : {};
  const mapTarget = (target: unknown): ClusterMcpTargetStatus => {
    const item = target && typeof target === "object" ? target as Record<string, unknown> : {};
    return {
      state: String(item.state || "not_checked") as ClusterMcpState,
      message: String(item.message || ""),
      configPath: String(item.config_path || item.configPath || "") || undefined,
      scope: String(item.scope || "") || undefined,
      allowedTools: Array.isArray(item.allowed_tools ?? item.allowedTools)
        ? ((item.allowed_tools ?? item.allowedTools) as unknown[]).map((tool) => String(tool))
        : undefined,
    };
  };
  const rawTargets = mcp.targets ?? mcp.by_cli_type ?? mcp.byCliType ?? mcp.target_statuses ?? mcp.targetStatuses;
  const targets: Record<string, ClusterMcpTargetStatus> = {};
  if (rawTargets && typeof rawTargets === "object" && !Array.isArray(rawTargets)) {
    for (const [cliType, target] of Object.entries(rawTargets as Record<string, unknown>)) {
      targets[cliType] = mapTarget(target);
    }
  }
  const targetFor = (cliType: string, legacy: unknown) => mapTarget(legacy ?? targets[cliType]);
  const modelTiers = mapClusterModelTiers(value.model_tiers ?? value.modelTiers);
  const reasoningEfforts = mapClusterReasoningEfforts(value.reasoning_efforts ?? value.reasoningEfforts);
  return {
    enabled: Boolean(value.enabled),
    modelTiers,
    reasoningEfforts,
    tierConfigs: mapClusterTierConfigs(value.tier_configs ?? value.tierConfigs, modelTiers, reasoningEfforts),
    mcp: {
      serverName: String(mcp.server_name || mcp.serverName || "tcb-cluster"),
      activeCliType: String(mcp.active_cli_type || mcp.activeCliType || "codex"),
      tools: Array.isArray(mcp.tools) ? mcp.tools.map((tool) => String(tool)) : undefined,
      runtime: mapTarget(mcp.runtime),
      codex: targetFor("codex", mcp.codex),
      codexServer: mcp.codex_server || targets.codex_server ? targetFor("codex_server", mcp.codex_server) : undefined,
      claude: targetFor("claude", mcp.claude),
      deepseek: mcp.deepseek || targets.deepseek ? targetFor("deepseek", mcp.deepseek) : undefined,
      opencode: mcp.opencode || targets.opencode ? targetFor("opencode", mcp.opencode) : undefined,
      antigravity: mcp.antigravity || targets.antigravity ? targetFor("antigravity", mcp.antigravity) : undefined,
      ...(Object.keys(targets).length ? { targets, byCliType: targets } : {}),
    },
    agents: Array.isArray(value.agents) ? value.agents.map((rawAgent) => {
      const agent = rawAgent && typeof rawAgent === "object" ? rawAgent as Record<string, unknown> : {};
      return {
        id: String(agent.id || ""),
        name: String(agent.name || agent.id || ""),
        enabled: agent.enabled !== false,
        allowCluster: agent.allow_cluster !== false && agent.allowCluster !== false,
        allowWrite: Boolean(agent.allow_write ?? agent.allowWrite ?? false),
        sessionPolicy: String(agent.session_policy ?? agent.sessionPolicy ?? "persistent") as AgentClusterConfig["sessionPolicy"],
        timeoutSeconds: Number(agent.timeout_seconds ?? agent.timeoutSeconds ?? 600),
      };
    }) : [],
  };
}

function mapClusterTaskMessage(raw: RawClusterTaskMessage): ClusterTaskMessage {
  return {
    sequence: Number(raw.sequence ?? 0),
    taskId: String(raw.task_id ?? raw.taskId ?? ""),
    agentId: String(raw.agent_id ?? raw.agentId ?? ""),
    kind: String(raw.kind || "progress"),
    content: String(raw.content || ""),
    createdAt: String(raw.created_at ?? raw.createdAt ?? ""),
  };
}

function mapClusterAgentTask(raw: RawClusterAgentTask): ClusterAgentTask {
  return {
    taskId: String(raw.task_id ?? raw.taskId ?? ""),
    agentId: String(raw.agent_id ?? raw.agentId ?? ""),
    roleName: String(raw.role_name ?? raw.roleName ?? "") || undefined,
    responsibility: String(raw.responsibility ?? "") || undefined,
    teamRevision: typeof (raw.team_revision ?? raw.teamRevision) === "number"
      ? Number(raw.team_revision ?? raw.teamRevision)
      : undefined,
    assignmentRevision: typeof (raw.assignment_revision ?? raw.assignmentRevision) === "number"
      ? Number(raw.assignment_revision ?? raw.assignmentRevision)
      : undefined,
    status: String(raw.status || "queued") as ClusterAgentTask["status"],
    modelTier: String(raw.model_tier ?? raw.modelTier ?? "") as ClusterAgentTask["modelTier"],
    cliType: String(raw.cli_type ?? raw.cliType ?? "") || undefined,
    executionMode: String(raw.execution_mode ?? raw.executionMode ?? "") || undefined,
    model: String(raw.model || "") || undefined,
    reasoningEffort: String(raw.reasoning_effort ?? raw.reasoningEffort ?? "") || undefined,
    allowWrite: Boolean(raw.allow_write ?? raw.allowWrite),
    createdAt: String(raw.created_at ?? raw.createdAt ?? ""),
    startedAt: String(raw.started_at ?? raw.startedAt ?? ""),
    completedAt: String(raw.completed_at ?? raw.completedAt ?? ""),
    message: typeof raw.message === "string" ? raw.message : undefined,
    timeoutSeconds:
      typeof raw.timeout_seconds === "number"
        ? raw.timeout_seconds
        : typeof raw.timeoutSeconds === "number"
          ? raw.timeoutSeconds
          : undefined,
    deadlineExceeded:
      typeof raw.deadline_exceeded === "boolean"
        ? raw.deadline_exceeded
        : typeof raw.deadlineExceeded === "boolean"
          ? raw.deadlineExceeded
          : undefined,
    messageCount:
      typeof raw.message_count === "number"
        ? raw.message_count
        : typeof raw.messageCount === "number"
          ? raw.messageCount
          : undefined,
    latestMessageSequence:
      typeof raw.latest_message_sequence === "number"
        ? raw.latest_message_sequence
        : typeof raw.latestMessageSequence === "number"
          ? raw.latestMessageSequence
          : undefined,
    messages: Array.isArray(raw.messages) ? raw.messages.map(mapClusterTaskMessage) : undefined,
    output: typeof raw.output === "string" ? raw.output : undefined,
    error: String(raw.error || ""),
  };
}

function mapClusterTaskStatus(raw: unknown): ClusterTaskStatus {
  const value = raw && typeof raw === "object" ? raw as RawClusterTaskStatus : {};
  return {
    tasks: (value.tasks || []).map(mapClusterAgentTask),
    queuedCount: Number(value.queued_count ?? value.queuedCount ?? 0),
    runningCount: Number(value.running_count ?? value.runningCount ?? 0),
    completedCount: Number(value.completed_count ?? value.completedCount ?? 0),
    failedCount: Number(value.failed_count ?? value.failedCount ?? 0),
    pendingCount: Number(value.pending_count ?? value.pendingCount ?? 0),
  };
}

function mapActiveClusterRun(raw: unknown) {
  const value = raw && typeof raw === "object" ? raw as RawActiveClusterRun : null;
  const runId = String(value?.run_id ?? value?.runId ?? "");
  if (!runId) {
    return null;
  }
  return {
    runId,
    status: String(value?.status || ""),
    team: mapClusterTeam(value?.team),
    teamRevision: typeof (value?.team_revision ?? value?.teamRevision) === "number"
      ? Number(value?.team_revision ?? value?.teamRevision)
      : undefined,
    capacity: typeof value?.capacity === "number" ? value.capacity : undefined,
    freeSlots: typeof (value?.free_slots ?? value?.freeSlots) === "number"
      ? Number(value?.free_slots ?? value?.freeSlots)
      : undefined,
    slots: Array.isArray(value?.slots) ? value.slots.map(mapClusterSlotStatus).filter((slot) => slot.agentId) : undefined,
    tasks: value?.tasks ? mapClusterTaskStatus(value.tasks) : undefined,
  };
}

function mapClusterSetupTarget(raw: unknown, cliType?: string): ClusterSetupTarget {
  const value = raw && typeof raw === "object" ? raw as Record<string, unknown> : {};
  const list = (snake: string, camel: string) => {
    const rawList = value[snake] ?? value[camel];
    return Array.isArray(rawList) ? rawList.map((item) => String(item)) : undefined;
  };
  return {
    cliType: String(value.cli_type ?? value.cliType ?? cliType ?? "") || undefined,
    deepseekPatchPath: String(value.deepseek_patch_path || value.deepseekPatchPath || "") || undefined,
    opencodeMcpPath: String(value.opencode_mcp_path || value.opencodeMcpPath || "") || undefined,
    installCommand: list("install_command", "installCommand"),
    verifyCommand: list("verify_command", "verifyCommand"),
    removeCommand: list("remove_command", "removeCommand"),
    workspaceMcpConfigPath: String(value.workspace_mcp_config_path || value.workspaceMcpConfigPath || "") || undefined,
    workspaceMcpScope: String(value.workspace_mcp_scope || value.workspaceMcpScope || "") || undefined,
    mcpAllowedTools: Array.isArray(value.mcp_allowed_tools ?? value.mcpAllowedTools)
      ? ((value.mcp_allowed_tools ?? value.mcpAllowedTools) as unknown[]).map((tool) => String(tool))
      : undefined,
    mcpSetupState: String(value.mcp_setup_state || value.mcpSetupState || "") || undefined,
    mcpSetupSnippet: String(value.mcp_setup_snippet || value.mcpSetupSnippet || "") || undefined,
    statuslineCommand: list("statusline_command", "statuslineCommand"),
    unsupported: value.unsupported === true,
    code: String(value.code || "") || undefined,
    message: String(value.message || "") || undefined,
  };
}

function mapClusterSetupPrepare(raw: unknown): ClusterSetupPrepareResult {
  const value = raw && typeof raw === "object" ? raw as Record<string, unknown> : {};
  const list = (snake: string, camel: string) => {
    const rawList = value[snake] ?? value[camel];
    return Array.isArray(rawList) ? rawList.map((item) => String(item)) : [];
  };
  const rawTargets = value.targets ?? value.by_cli_type ?? value.byCliType ?? value.target_setups ?? value.targetSetups;
  const targets: Record<string, ClusterSetupTarget> = {};
  if (rawTargets && typeof rawTargets === "object") {
    if (Array.isArray(rawTargets)) {
      for (const target of rawTargets) {
        const item = target && typeof target === "object" ? target as Record<string, unknown> : {};
        const cliType = String(item.cli_type ?? item.cliType ?? "").trim();
        if (cliType) targets[cliType] = mapClusterSetupTarget(item, cliType);
      }
    } else {
      for (const [cliType, target] of Object.entries(rawTargets as Record<string, unknown>)) {
        targets[cliType] = mapClusterSetupTarget(target, cliType);
      }
    }
  }
  return {
    serverName: String(value.server_name || value.serverName || "tcb-cluster"),
    launcherPath: String(value.launcher_path || value.launcherPath || ""),
    configPath: String(value.config_path || value.configPath || ""),
    tokenPath: String(value.token_path || value.tokenPath || ""),
    deepseekPatchPath: String(value.deepseek_patch_path || value.deepseekPatchPath || "") || undefined,
    opencodeMcpPath: String(value.opencode_mcp_path || value.opencodeMcpPath || "") || undefined,
    installCommand: list("install_command", "installCommand"),
    verifyCommand: list("verify_command", "verifyCommand"),
    removeCommand: list("remove_command", "removeCommand"),
    workspaceMcpConfigPath: String(value.workspace_mcp_config_path || value.workspaceMcpConfigPath || ""),
    workspaceMcpScope: String(value.workspace_mcp_scope || value.workspaceMcpScope || ""),
    mcpAllowedTools: Array.isArray(value.mcp_allowed_tools ?? value.mcpAllowedTools)
      ? ((value.mcp_allowed_tools ?? value.mcpAllowedTools) as unknown[]).map((tool) => String(tool))
      : undefined,
    mcpSetupState: String(value.mcp_setup_state || value.mcpSetupState || ""),
    mcpSetupSnippet: String(value.mcp_setup_snippet || value.mcpSetupSnippet || "") || undefined,
    statuslineCommand: list("statusline_command", "statuslineCommand"),
    unsupported: value.unsupported === true,
    code: String(value.code || ""),
    message: String(value.message || ""),
    ...(Object.keys(targets).length ? { targets, byCliType: targets } : {}),
  };
}

function mapClusterConfigInput(input: ClusterConfigUpdateInput): Record<string, unknown> {
  const tierConfigs = input.tierConfigs
    ? Object.fromEntries(Object.entries(input.tierConfigs).map(([tier, config]) => [tier, {
      cli_type: config.cliType,
      cli_path: config.cliPath,
      provider: config.provider,
      model: config.model,
      reasoning_effort: config.reasoningEffort,
    }]))
    : undefined;
  return {
    ...(typeof input.enabled !== "undefined" ? { enabled: input.enabled } : {}),
    ...(input.writePolicy ? { write_policy: input.writePolicy } : {}),
    ...(typeof input.maxParallelAgents !== "undefined" ? { max_parallel_agents: input.maxParallelAgents } : {}),
    ...(typeof input.defaultTimeoutSeconds !== "undefined" ? { default_timeout_seconds: input.defaultTimeoutSeconds } : {}),
    ...(input.modelTiers ? { model_tiers: input.modelTiers } : {}),
    ...(input.reasoningEfforts ? { reasoning_efforts: input.reasoningEfforts } : {}),
    ...(tierConfigs ? { tier_configs: tierConfigs } : {}),
  };
}

function appendAgentParam(params: URLSearchParams, agentId?: string) {
  const normalized = String(agentId || "").trim();
  if (normalized && normalized !== "main") {
    params.set("agent_id", normalized);
  }
}

function scopedRequestBody(options: AgentScopedOptions = {}) {
  return {
    ...(options.agentId ? { agent_id: options.agentId } : {}),
  };
}

function mapWorkdirChangeConflict(raw: unknown): WorkdirChangeConflict | undefined {
  if (!raw || typeof raw !== "object") {
    return undefined;
  }
  const data = raw as Record<string, unknown>;
  return {
    currentWorkingDir: String(data.current_working_dir || ""),
    requestedWorkingDir: String(data.requested_working_dir || ""),
    historyCount: Number(data.history_count || 0),
    messageCount: Number(data.message_count || 0),
  };
}

function mapApiErrorData(code: string | undefined, raw: unknown): unknown {
  if (code === "workdir_change_requires_reset" || code === "workdir_change_blocked_processing") {
    return mapWorkdirChangeConflict(raw);
  }
  const value = raw && typeof raw === "object" ? raw as Record<string, unknown> : {};
  if (code === "cluster_resize_blocked" || value.code === "cluster_resize_blocked") {
    const blockers = Array.isArray(value.blockers) ? value.blockers : [];
    return {
      code: "cluster_resize_blocked",
      targetSize: Number(value.target_size ?? value.targetSize ?? 0),
      minimumSize: Number(value.minimum_size ?? value.minimumSize ?? 0),
      blockers: blockers.map((rawBlocker): ClusterResizeBlocker => {
        const blocker = rawBlocker && typeof rawBlocker === "object" ? rawBlocker as Record<string, unknown> : {};
        const minimumSize = blocker.minimum_size ?? blocker.minimumSize;
        const outsideAgentIds = blocker.outside_agent_ids ?? blocker.outsideAgentIds;
        return {
          conversationId: String(blocker.conversation_id ?? blocker.conversationId ?? ""),
          title: String(blocker.title || "新会话"),
          executionMode: "cli",
          roleCount: Number(blocker.role_count ?? blocker.roleCount ?? 0),
          outsideAgentIds: Array.isArray(outsideAgentIds)
            ? outsideAgentIds.map((item) => String(item))
            : [],
          ...(typeof minimumSize === "number" ? { minimumSize } : {}),
        };
      }),
    } satisfies ClusterResizeBlockedData;
  }
  return raw;
}

function mapFileEntryChain(raw: RawFileEntry["compact_chain"]): FileEntryChainLink[] {
  if (!Array.isArray(raw)) {
    return [];
  }
  const chain: FileEntryChainLink[] = [];
  for (const link of raw) {
    if (typeof link?.name !== "string" || !link.name) {
      break;
    }
    chain.push({
      name: link.name,
      ...(typeof link.child_count === "number" ? { childCount: link.child_count } : {}),
    });
  }
  return chain;
}

function mapFileEntry(raw: RawFileEntry): FileEntry {
  const compactChain = raw.is_dir ? mapFileEntryChain(raw.compact_chain) : [];
  return {
    name: raw.name,
    isDir: raw.is_dir,
    ...(typeof raw.child_count === "number" ? { childCount: raw.child_count } : {}),
    ...(compactChain.length > 0 ? { compactChain } : {}),
    ...(typeof raw.size === "number" ? { size: raw.size } : {}),
    ...(raw.updated_at ? { updatedAt: raw.updated_at } : {}),
  };
}

const INVALID_TERMINAL_ACTIONS_CONFIG_MESSAGE = "快捷命令配置格式无效";

function isPlainRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function mapTerminalAction(raw: unknown): TerminalAction | null {
  if (!isPlainRecord(raw)) return null;
  const { id, label, icon, windowsCommand, linuxCommand, macosCommand, cwd, confirm, enabled } = raw;
  if (typeof id !== "string" || !id || typeof label !== "string" || typeof icon !== "string"
    || typeof windowsCommand !== "string" || typeof linuxCommand !== "string" || typeof macosCommand !== "string"
    || typeof cwd !== "string" || typeof confirm !== "boolean" || typeof enabled !== "boolean") {
    return null;
  }
  return { id, label, icon, windowsCommand, linuxCommand, macosCommand, cwd, confirm, enabled };
}

function isTerminalRuntimePlatform(value: unknown): value is TerminalRuntimePlatform {
  return value === "windows" || value === "linux" || value === "macos";
}

/**
 * The terminal toolbar renders this config directly, so a malformed response must not reach it.
 * Invalid actions are dropped, and a config that was not fully understood is reported and never editable,
 * so the dialog cannot save it back over the file.
 */
function mapTerminalActionsConfig(raw: unknown): TerminalActionsConfig {
  const value = isPlainRecord(raw) ? raw : {};
  const rawActions = Array.isArray(value.actions) ? value.actions : [];
  const actions = rawActions.map(mapTerminalAction).filter((action): action is TerminalAction => action !== null);
  const errors = Array.isArray(value.errors) ? value.errors.filter((error): error is string => typeof error === "string") : [];
  const understood = isPlainRecord(raw)
    && value.schemaVersion === 1
    && Array.isArray(value.actions)
    && actions.length === rawActions.length
    && isTerminalRuntimePlatform(value.runtimePlatform);
  return {
    schemaVersion: 1,
    actions,
    configPath: typeof value.configPath === "string" ? value.configPath : "",
    exists: value.exists === true,
    mtimeNs: typeof value.mtimeNs === "string" || typeof value.mtimeNs === "number" ? String(value.mtimeNs) : "",
    editable: understood && value.editable === true,
    errors: understood ? errors : [INVALID_TERMINAL_ACTIONS_CONFIG_MESSAGE, ...errors],
    runtimePlatform: isTerminalRuntimePlatform(value.runtimePlatform) ? value.runtimePlatform : "windows",
  };
}

function mapPersistentTerminalSnapshot(raw: RawPersistentTerminalSnapshot): PersistentTerminalSnapshot {
  return {
    started: Boolean(raw.started),
    closed: Boolean(raw.closed),
    cwd: String(raw.cwd || ""),
    ptyMode: typeof raw.pty_mode === "boolean" ? raw.pty_mode : null,
    connectionText: String(raw.connection_text || ""),
    lastSeq: Number(raw.last_seq || 0),
  };
}

function mapTerminalActionRunResult(raw: RawTerminalActionRunResult): TerminalActionRunResult {
  return {
    actionId: String(raw.actionId || ""),
    command: String(raw.command || ""),
    cwd: String(raw.cwd || ""),
    startedTerminal: Boolean(raw.startedTerminal),
    snapshot: mapPersistentTerminalSnapshot(raw.snapshot),
  };
}

function mapChatAttachmentUploadResult(raw: RawChatAttachmentUploadResult): ChatAttachmentUploadResult {
  return {
    filename: raw.filename,
    savedPath: raw.saved_path,
    size: raw.size,
  };
}

function mapChatAttachmentDeleteResult(raw: RawChatAttachmentDeleteResult): ChatAttachmentDeleteResult {
  return {
    filename: raw.filename,
    savedPath: raw.saved_path,
    existed: Boolean(raw.existed),
    deleted: Boolean(raw.deleted),
  };
}

function mapVoiceTaskBinding(raw?: RawVoiceTaskBinding | null): VoiceTaskBinding | undefined {
  if (!raw || typeof raw !== "object") {
    return undefined;
  }
  const state = String(raw.state || "unknown").trim().toLowerCase();
  const transcriptPayload = raw.transcript_state ?? raw.transcriptState;
  const transcriptDetails = transcriptPayload && typeof transcriptPayload === "object"
    ? transcriptPayload as VoiceTranscriptDetails
    : undefined;
  const userDetails = transcriptDetails?.user && typeof transcriptDetails.user === "object"
    ? transcriptDetails.user as Record<string, unknown>
    : {};
  const assistantDetails = transcriptDetails?.assistant && typeof transcriptDetails.assistant === "object"
    ? transcriptDetails.assistant as Record<string, unknown>
    : {};
  const userPersisted = userDetails.persisted === true || transcriptDetails?.user_persisted === true;
  const assistantPersisted = assistantDetails.persisted === true || transcriptDetails?.assistant_persisted === true;
  const transcriptState = typeof transcriptPayload === "string"
    ? transcriptPayload.trim().toLowerCase()
    : userPersisted && assistantPersisted ? "saved" : "syncing";
  const sessionEpoch = Number(raw.session_epoch ?? raw.sessionEpoch);
  return {
    ...(raw.type === "voice.task" ? { type: "voice.task" as const } : {}),
    ...(typeof raw.seq === "number" && Number.isFinite(raw.seq) ? { seq: raw.seq } : {}),
    ...((raw.tcb_turn_id ?? raw.tcbTurnId) ? { tcbTurnId: String(raw.tcb_turn_id ?? raw.tcbTurnId) } : {}),
    ...((raw.assistant_message_id ?? raw.assistantMessageId) ? { assistantMessageId: String(raw.assistant_message_id ?? raw.assistantMessageId) } : {}),
    ...((raw.codex_turn_id ?? raw.codexTurnId) ? { codexTurnId: String(raw.codex_turn_id ?? raw.codexTurnId) } : {}),
    ...((raw.thread_id ?? raw.threadId) ? { threadId: String(raw.thread_id ?? raw.threadId) } : {}),
    ...((raw.recovery_token ?? raw.recoveryToken) ? { recoveryToken: String(raw.recovery_token ?? raw.recoveryToken) } : {}),
    ...((raw.client_generation ?? raw.clientGeneration) ? { clientGeneration: String(raw.client_generation ?? raw.clientGeneration) } : {}),
    ...((raw.realtime_session_id ?? raw.realtimeSessionId) ? { realtimeSessionId: String(raw.realtime_session_id ?? raw.realtimeSessionId) } : {}),
    ...((raw.conversation_id ?? raw.conversationId) ? { conversationId: String(raw.conversation_id ?? raw.conversationId) } : {}),
    state: ["active", "completed", "failed", "interrupted", "unknown"].includes(state)
      ? state as VoiceTaskBinding["state"]
      : "unknown",
    transcriptState: transcriptState === "saved" ? "saved" : "syncing",
    ...(transcriptDetails ? { transcriptDetails } : {}),
    ...(Number.isFinite(sessionEpoch) ? { sessionEpoch } : {}),
  };
}

type RawChatQueueMessage = {
  id?: string;
  text?: string;
  attachments?: { id?: string; filename?: string; saved_path?: string; size?: number }[];
  task_mode?: string;
  status?: string;
  error_code?: string;
  error_message?: string;
  created_at?: string;
  updated_at?: string;
  author_name?: string;
};

type RawChatQueueState = { revision?: number; message?: RawChatQueueMessage | null };

function mapChatQueueMessage(raw?: RawChatQueueMessage | null): ChatQueueMessage | null {
  if (!raw || typeof raw !== "object" || !raw.id) {
    return null;
  }
  return {
    id: String(raw.id),
    text: String(raw.text || ""),
    attachments: (Array.isArray(raw.attachments) ? raw.attachments : []).map((item) => ({
      id: String(item.id || ""),
      filename: String(item.filename || ""),
      savedPath: String(item.saved_path || ""),
      size: Number(item.size || 0),
    })),
    taskMode: raw.task_mode === "plan" ? "plan" : "standard",
    status: raw.status === "failed" ? "failed" : "queued",
    errorCode: String(raw.error_code || ""),
    errorMessage: String(raw.error_message || ""),
    createdAt: String(raw.created_at || ""),
    updatedAt: String(raw.updated_at || ""),
    authorName: String(raw.author_name || ""),
  };
}

function mapChatQueueState(raw?: RawChatQueueState | null): ChatQueueState {
  return { revision: Number(raw?.revision || 0), message: mapChatQueueMessage(raw?.message) };
}

function mapRunningReply(raw?: RawRunningReply | null): RunningReply | null {
  const voice = mapVoiceTaskBinding(raw?.voice || raw?.meta?.voice);
  if (!raw || (!raw.started_at && !raw.startedAt && !voice)) {
    return null;
  }
  return {
    userText: raw.user_text,
    previewText: raw.preview_text,
    startedAt: raw.started_at || raw.startedAt || "",
    ...(raw.updated_at ? { updatedAt: raw.updated_at } : {}),
    ...(voice ? { voice } : {}),
  };
}

function mapTraceEvent(raw?: RawChatTraceEvent | null): ChatTraceEvent | null {
  if (!raw) {
    return null;
  }
  const kind = String(raw.kind || "").trim();
  const summary = String(raw.summary || "").trim();
  if (!kind && !summary) {
    return null;
  }

  const event: ChatTraceEvent = {
    kind: kind || "unknown",
    summary,
  };
  if (typeof raw.id === "string" || typeof raw.id === "number") {
    const id = String(raw.id).trim();
    if (id) {
      event.id = id;
    }
  }
  if (typeof raw.ordinal === "number") {
    event.ordinal = raw.ordinal;
  }
  if (typeof raw.sequence === "number") {
    event.sequence = raw.sequence;
  }
  if (raw.created_at || raw.createdAt) {
    event.createdAt = raw.created_at || raw.createdAt;
  }
  if (raw.source) {
    event.source = raw.source;
  }
  if (raw.raw_type || raw.rawType) {
    event.rawType = raw.raw_type || raw.rawType;
  }
  if (raw.title) {
    event.title = raw.title;
  }
  if (raw.tool_name || raw.toolName) {
    event.toolName = raw.tool_name || raw.toolName;
  }
  if (raw.call_id || raw.callId) {
    event.callId = raw.call_id || raw.callId;
  }
  if (typeof raw.payload !== "undefined") {
    event.payload = raw.payload;
  }
  if (raw.content_truncated) {
    if (typeof raw.payload_chars === "number" && Number.isFinite(raw.payload_chars)) {
      event.payloadChars = raw.payload_chars;
    }
    if (typeof raw.summary_chars === "number" && Number.isFinite(raw.summary_chars)) {
      event.summaryChars = raw.summary_chars;
    }
  }
  return event;
}

function normalizeExecutionMode(value: unknown): ChatExecutionMode | undefined {
  const normalized = String(value || "").trim().toLowerCase();
  if (normalized === "cli") {
    return normalized;
  }
  return undefined;
}

function displayNativeProvider(provider?: string) {
  const normalized = String(provider || "").trim().toLowerCase();
  if (isCodexCli(normalized)) return "codex";
  return provider || undefined;
}

function mapContextUsage(raw?: unknown): ChatMessageContextUsage | undefined {
  return mapChatMessageContextUsage(raw);
}

function mapMessageMeta(raw?: RawChatMessageMeta | null): ChatMessageMetaInfo | undefined {
  if (!raw) {
    return undefined;
  }

  const rawNativeSource = raw.native_source || (raw.nativeSource
    ? {
        provider: raw.nativeSource.provider,
        session_id: raw.nativeSource.sessionId,
      }
    : undefined);
  const rawContextUsage = raw.context_usage ?? raw.contextUsage;
  const rawEndlessEvents = raw.endless_events || raw.endlessEvents || [];
  const voice = mapVoiceTaskBinding(raw.voice);
  const rawTrace = (raw.trace || [])
    .map((item) => mapTraceEvent(item))
    .filter((item): item is ChatTraceEvent => Boolean(item));
  const trace = mergeChatTraceEvents([rawTrace]);
  const traceSummary = summarizeTrace(trace);

  const meta: ChatMessageMetaInfo = {};
  if (raw.completion_state || raw.completionState) {
    meta.completionState = raw.completion_state || raw.completionState;
  }
  if (raw.failure?.kind) {
    meta.failure = {
      kind: raw.failure.kind as ChatTurnFailure["kind"],
      ...(raw.failure.provider ? { provider: raw.failure.provider } : {}),
      ...(raw.failure.resets_at ? { resetsAt: raw.failure.resets_at } : {}),
    };
  }
  if (raw.summary_kind || raw.summaryKind) {
    meta.summaryKind = raw.summary_kind || raw.summaryKind;
  }
  if (typeof (raw.trace_version ?? raw.traceVersion) === "number") {
    meta.traceVersion = raw.trace_version ?? raw.traceVersion;
  }
  if (traceSummary.traceCount > 0) {
    meta.traceCount = traceSummary.traceCount;
  } else if (typeof (raw.trace_count ?? raw.traceCount) === "number") {
    meta.traceCount = raw.trace_count ?? raw.traceCount;
  }
  if (traceSummary.traceCount > 0) {
    meta.toolCallCount = traceSummary.toolCallCount;
    meta.processCount = traceSummary.processCount;
  } else {
    if (typeof (raw.tool_call_count ?? raw.toolCallCount) === "number") {
      meta.toolCallCount = raw.tool_call_count ?? raw.toolCallCount;
    }
    if (typeof (raw.process_count ?? raw.processCount) === "number") {
      meta.processCount = raw.process_count ?? raw.processCount;
    }
  }
  if ((trace || []).length > 0) {
    meta.trace = trace;
  }
  if (rawNativeSource?.provider || rawNativeSource?.session_id) {
    meta.nativeSource = {
      provider: displayNativeProvider(rawNativeSource.provider),
      sessionId: rawNativeSource.session_id || undefined,
    };
  }
  const contextUsage = mapContextUsage(rawContextUsage);
  if (contextUsage) {
    meta.contextUsage = contextUsage;
  }
  const endlessEvents: ChatEndlessEvent[] = rawEndlessEvents
    .map((event, index) => {
      const kind = String(event.kind || event.type || "").trim().toLowerCase();
      const text = String(event.text || event.message || "").trim();
      if ((kind !== "error" && kind !== "continue") || !text) {
        return null;
      }
      return {
        kind: kind as ChatEndlessEvent["kind"],
        sequence: Math.max(1, Math.floor(Number(event.sequence ?? event.order ?? index + 1) || index + 1)),
        attempt: Math.max(0, Math.floor(Number(event.attempt) || 0)),
        text,
        ...(event.code ? { code: String(event.code) } : {}),
        ...((event.created_at || event.createdAt) ? { createdAt: String(event.created_at || event.createdAt) } : {}),
      } satisfies ChatEndlessEvent;
    })
    .filter((event): event is ChatEndlessEvent => Boolean(event));
  const endlessContinueCount = Number(raw.endless_continue_count ?? raw.endlessContinueCount);
  if (endlessEvents.length > 0) {
    meta.endlessEvents = endlessEvents;
  }
  if (Number.isFinite(endlessContinueCount) && endlessContinueCount >= 0) {
    meta.endlessContinueCount = Math.floor(endlessContinueCount);
  }
  const endlessGroupId = String(raw.endless_group_id ?? raw.endlessGroupId ?? "").trim();
  if (endlessGroupId) {
    meta.endlessGroupId = endlessGroupId;
  }
  if (voice) {
    meta.voice = voice;
  }

  return Object.keys(meta).length > 0 ? meta : undefined;
}

function normalizeResolvedFinalMessage(message: ChatMessage): ChatMessage {
  if (message.state === "error") {
    return message;
  }
  const completionState = String(message.meta?.completionState || "").trim().toLowerCase();
  if (["cancelled", "canceled", "error", "failed"].includes(completionState)) {
    return {
      ...message,
      state: "error",
    };
  }
  return {
    ...message,
    state: "done",
  };
}

function mapChatMessageAuthor(raw?: RawChatMessageAuthor | null): ChatMessage["author"] | undefined {
  if (!raw || typeof raw !== "object") {
    return undefined;
  }
  const rawUserId = raw.user_id ?? raw.userId;
  const parsedUserId = typeof rawUserId === "number" ? rawUserId : Number.parseInt(String(rawUserId || ""), 10);
  const accountId = String(raw.account_id ?? raw.accountId ?? "").trim();
  const username = String(raw.username ?? "").trim();
  const isCurrentUser = raw.is_current_user ?? raw.isCurrentUser;
  const author = {
    ...(Number.isFinite(parsedUserId) ? { userId: parsedUserId } : {}),
    ...(accountId ? { accountId } : {}),
    ...(username ? { username } : {}),
    ...(typeof isCurrentUser === "boolean" ? { isCurrentUser } : {}),
  };
  return Object.keys(author).length > 0 ? author : undefined;
}

function mapChatMessage(raw: RawHistoryItem, index: number, fallbackState: ChatMessage["state"] = "done"): ChatMessage {
  const author = mapChatMessageAuthor(raw.author);
  const turnId = raw.turn_id ?? raw.turnId;
  const conversationId = raw.conversation_id ?? raw.conversationId;
  const meta = mapMessageMeta(raw.meta);
  const parsedRevision = Number(raw.revision);
  const revision = Number.isSafeInteger(parsedRevision) && parsedRevision > 0 ? parsedRevision : undefined;
  return {
    id: raw.id || `${raw.timestamp || raw.created_at || "history"}-${index}`,
    ...(revision !== undefined ? { revision } : {}),
    ...(typeof turnId === "string" && turnId ? { turnId } : {}),
    ...(typeof conversationId === "string" && conversationId ? { conversationId } : {}),
    role: raw.role,
    text: raw.content,
    ...(raw.translation !== undefined ? { translation: mapChatTranslation(raw.translation) } : {}),
    ...(raw.agent_input_text !== undefined ? { agentInputText: raw.agent_input_text } : {}),
    createdAt: raw.created_at || raw.timestamp || new Date().toISOString(),
    ...(raw.updated_at || raw.updatedAt ? { updatedAt: raw.updated_at || raw.updatedAt } : {}),
    state: raw.state || fallbackState,
    ...(typeof raw.elapsed_seconds === "number" ? { elapsedSeconds: raw.elapsed_seconds } : {}),
    ...(meta ? { meta } : {}),
    ...(author ? { author } : {}),
  };
}

function mapConversationSummary(raw: RawConversationSummary): ConversationSummary {
  const nativeProvider = String(raw.native_provider ?? raw.nativeProvider ?? "");
  const nativeSessionId = String(raw.native_session_id ?? raw.nativeSessionId ?? "");
  const clusterTeam = mapClusterTeam(raw.cluster_team ?? raw.clusterTeam);
  const clusterTeamRevision = raw.cluster_team_revision ?? raw.clusterTeamRevision;
  return {
    id: String(raw.id || ""),
    title: String(raw.title || "新会话"),
    lastMessagePreview: String(raw.last_message_preview ?? raw.lastMessagePreview ?? ""),
    messageCount: Number(raw.message_count ?? raw.messageCount ?? 0),
    pinned: Boolean(raw.pinned),
    active: Boolean(raw.active),
    status: String(raw.status || "active"),
    botAlias: String(raw.bot_alias ?? raw.botAlias ?? ""),
    cliType: String(raw.cli_type ?? raw.cliType ?? ""),
    agentId: String(raw.agent_id ?? raw.agentId ?? "main"),
    workingDir: String(raw.working_dir ?? raw.workingDir ?? ""),
    ...(nativeProvider || nativeSessionId ? {
      nativeSource: {
        provider: displayNativeProvider(nativeProvider),
        sessionId: nativeSessionId,
      },
    } : {}),
    ...(clusterTeam ? { clusterTeam } : {}),
    ...(typeof clusterTeamRevision === "number" ? { clusterTeamRevision } : {}),
    createdAt: String(raw.created_at ?? raw.createdAt ?? ""),
    updatedAt: String(raw.updated_at ?? raw.updatedAt ?? ""),
  };
}

function normalizeFavoriteExecutionMode(value: unknown): ChatExecutionMode {
  return "cli";
}

function mapFavoriteAnswerItem(raw: RawFavoriteAnswerItem): FavoriteAnswerItem {
  return {
    id: String(raw.id || ""),
    botId: Number(raw.bot_id ?? raw.botId ?? 0),
    botAlias: String(raw.bot_alias ?? raw.botAlias ?? ""),
    userId: Number(raw.user_id ?? raw.userId ?? 0),
    agentId: String(raw.agent_id ?? raw.agentId ?? "main"),
    executionMode: normalizeFavoriteExecutionMode(raw.execution_mode ?? raw.executionMode),
    conversationId: String(raw.conversation_id ?? raw.conversationId ?? ""),
    messageId: String(raw.message_id ?? raw.messageId ?? ""),
    messageKey: String(raw.message_key ?? raw.messageKey ?? ""),
    turnId: String(raw.turn_id ?? raw.turnId ?? ""),
    title: String(raw.title || ""),
    preview: String(raw.preview || ""),
    answerText: String(raw.answer_text ?? raw.answerText ?? ""),
    createdAt: String(raw.created_at ?? raw.createdAt ?? ""),
    favoritedAt: String(raw.favorited_at ?? raw.favoritedAt ?? ""),
  };
}

function mapCliModelOption(raw: unknown): CliModelOption | null {
  if (typeof raw === "string") {
    const id = raw.trim();
    return id ? { id, label: id } : null;
  }
  if (!raw || typeof raw !== "object") {
    return null;
  }
  const item = raw as Record<string, unknown>;
  const id = String(item.id ?? item.model_id ?? item.model ?? item.value ?? "").trim();
  if (!id) {
    return null;
  }
  const rawReasoningEfforts = item.reasoning_efforts ?? item.reasoningEfforts;
  const reasoningEfforts = Array.isArray(rawReasoningEfforts)
    ? rawReasoningEfforts.map(String).filter(Boolean)
    : undefined;
  const defaultReasoningEffort = String(item.default_reasoning_effort ?? item.defaultReasoningEffort ?? "").trim();
  const label = String(item.label ?? item.display_name ?? item.name ?? id).trim() || id;
  return {
    id,
    label,
    ...(reasoningEfforts ? { reasoningEfforts } : {}),
    ...(defaultReasoningEffort ? { defaultReasoningEffort } : {}),
  };
}

function mapCliProviderOption(raw: unknown): CliProviderOption | null {
  if (typeof raw === "string") {
    const id = raw.trim();
    return id ? { id, label: id } : null;
  }
  if (!raw || typeof raw !== "object") {
    return null;
  }
  const item = raw as Record<string, unknown>;
  const id = String(item.id ?? item.provider_id ?? item.provider ?? "").trim();
  if (!id) {
    return null;
  }
  const models = item.model_options ?? item.modelOptions ?? item.models;
  const modelOptions = Array.isArray(models)
    ? models.map(mapCliModelOption).filter((model): model is CliModelOption => Boolean(model))
    : undefined;
  const rawReasoningEfforts = item.reasoning_efforts ?? item.reasoningEfforts;
  const reasoningEfforts = Array.isArray(rawReasoningEfforts)
    ? rawReasoningEfforts.map(String).filter(Boolean)
    : undefined;
  const defaultModel = String(item.default_model ?? item.defaultModel ?? "").trim();
  const defaultReasoningEffort = String(item.default_reasoning_effort ?? item.defaultReasoningEffort ?? "").trim();
  const label = String(item.label ?? item.display_name ?? item.name ?? id).trim() || id;
  return {
    id,
    label,
    ...(defaultModel ? { defaultModel } : {}),
    ...(defaultReasoningEffort ? { defaultReasoningEffort } : {}),
    ...(modelOptions ? { modelOptions } : {}),
    ...(reasoningEfforts?.length ? { reasoningEfforts } : {}),
  };
}

function mapCliModelOptionsByProvider(raw: unknown): Record<string, CliModelOption[]> {
  if (!raw || typeof raw !== "object") {
    return {};
  }
  const result: Record<string, CliModelOption[]> = {};
  for (const [provider, models] of Object.entries(raw as Record<string, unknown>)) {
    if (!Array.isArray(models)) {
      continue;
    }
    const normalized = models
      .map(mapCliModelOption)
      .filter((model): model is CliModelOption => Boolean(model));
    result[provider] = normalized;
  }
  return result;
}

function mapCliParamsPayload(raw: RawCliParamsPayload): CliParamsPayload {
  const rawProviderOptions = raw.provider_options ?? raw.providerOptions;
  const providerOptions = Array.isArray(rawProviderOptions)
    ? rawProviderOptions
      .map(mapCliProviderOption)
      .filter((provider): provider is CliProviderOption => Boolean(provider))
    : undefined;
  const modelOptionsByProvider = mapCliModelOptionsByProvider(raw.model_options_by_provider ?? raw.modelOptionsByProvider);
  for (const provider of providerOptions || []) {
    if (!Object.prototype.hasOwnProperty.call(modelOptionsByProvider, provider.id)) {
      modelOptionsByProvider[provider.id] = provider.modelOptions || [];
    }
  }
  const selectedProvider = String(raw.selected_provider ?? raw.selectedProvider ?? raw.params?.provider ?? "").trim();
  const catalogStatus = String(raw.catalog_status ?? raw.catalogStatus ?? "").trim();
  const catalogDiagnostic = String(raw.catalog_diagnostic ?? raw.catalogDiagnostic ?? "").trim();
  const availability = String(raw.availability ?? (raw.available === false ? "missing" : "") ?? "").trim();
  const diagnostic = String(raw.diagnostic ?? raw.status ?? "").trim();
  return {
    cliType: raw.cli_type ?? raw.cliType ?? "codex",
    ...(String((raw as RawCliParamsPayload & { cli_path?: unknown; cliPath?: unknown }).cli_path ?? (raw as RawCliParamsPayload & { cliPath?: unknown }).cliPath ?? "").trim()
      ? { cliPath: String((raw as RawCliParamsPayload & { cli_path?: unknown; cliPath?: unknown }).cli_path ?? (raw as RawCliParamsPayload & { cliPath?: unknown }).cliPath).trim() }
      : {}),
    params: raw.params || {},
    defaults: raw.defaults || {},
    schema: raw.schema || {},
    ...(availability ? { availability } : {}),
    ...(diagnostic ? { diagnostic } : {}),
    ...(providerOptions ? { providerOptions } : {}),
    ...(Object.keys(modelOptionsByProvider).length ? { modelOptionsByProvider } : {}),
    ...(selectedProvider ? { selectedProvider } : {}),
    ...(catalogStatus ? { catalogStatus } : {}),
    ...(catalogDiagnostic ? { catalogDiagnostic } : {}),
  };
}

function mapTunnelSnapshot(raw: RawTunnelSnapshot): TunnelSnapshot {
  return {
    mode: raw.mode,
    status: raw.status,
    phase: raw.phase || raw.status,
    source: raw.source,
    publicUrl: raw.public_url || "",
    localUrl: raw.local_url || "",
    lastError: raw.last_error || "",
    verified: Boolean(raw.verified),
    lastProbeAt: raw.last_probe_at || "",
    lastProbeElapsedMs: typeof raw.last_probe_elapsed_ms === "number" ? raw.last_probe_elapsed_ms : 0,
    lastProbeError: raw.last_probe_error
      ? {
          errorClass: raw.last_probe_error.error_class || "",
          errorText: raw.last_probe_error.error_text || "",
          statusCode: raw.last_probe_error.status_code ?? null,
        }
      : undefined,
    registeredAt: raw.registered_at || "",
    logTail: Array.isArray(raw.log_tail) ? raw.log_tail.map(String) : [],
    pid: raw.pid ?? null,
    fixedPublicForwardEnabled: Boolean(raw.fixed_public_forward_enabled),
    nodeId: raw.node_id || "",
    basePath: raw.base_path || "",
    frpcManaged: Boolean(raw.frpc_managed),
    frpcExternal: Boolean(raw.frpc_external),
    frpcNote: raw.frpc_note || "",
    frpcStatus: raw.frpc_status || "",
    frpcPid: raw.frpc_pid ?? null,
    frpcLastError: raw.frpc_last_error || "",
    heartbeatStatus: raw.heartbeat_status || "",
    heartbeatLastAt: raw.heartbeat_last_at || "",
    heartbeatLastError: raw.heartbeat_last_error || "",
  };
}

function mapPublicHostInfo(raw?: RawPublicHostInfo | null): PublicHostInfo {
  return {
    username: raw?.username || "未知",
    operatingSystem: raw?.operating_system || "未知",
    hardwarePlatform: raw?.hardware_platform || "未知",
    hardwareSpec: raw?.hardware_spec || "未知",
  };
}

function asLanChatRecord(raw: unknown): Record<string, unknown> {
  return raw && typeof raw === "object" ? raw as Record<string, unknown> : {};
}

function mapLanChatParticipant(raw: unknown): LanChatParticipant {
  const item = asLanChatRecord(raw);
  return {
    roomUserId: String(item.room_user_id || item.roomUserId || ""),
    accountId: String(item.account_id || item.accountId || ""),
    username: String(item.username || ""),
    displayName: String(item.display_name || item.displayName || item.username || ""),
    instanceId: String(item.instance_id || item.instanceId || ""),
    instanceName: String(item.instance_name || item.instanceName || ""),
    online: Boolean(item.online),
    lastSeenAt: String(item.last_seen_at || item.lastSeenAt || ""),
  };
}

function mapLanChatMessage(raw: unknown): LanChatMessage {
  const item = asLanChatRecord(raw);
  return {
    id: String(item.id || ""),
    seq: Number(item.seq || 0),
    conversationId: String(item.conversation_id || item.conversationId || ""),
    kind: item.kind === "dm" ? "dm" : "group",
    sender: mapLanChatParticipant(item.sender),
    text: String(item.text || ""),
    createdAt: String(item.created_at || item.createdAt || ""),
  };
}

function mapLanChatConversation(raw: unknown): LanChatConversation {
  const item = asLanChatRecord(raw);
  const participantIds = item.participant_ids || item.participantIds;
  const lastMessage = item.last_message || item.lastMessage;
  return {
    id: String(item.id || ""),
    kind: item.kind === "dm" ? "dm" : "group",
    title: String(item.title || ""),
    participantIds: Array.isArray(participantIds) ? participantIds.map(String) : [],
    lastMessage: lastMessage ? mapLanChatMessage(lastMessage) : null,
    unreadCount: Number(item.unread_count || item.unreadCount || 0),
    updatedAt: String(item.updated_at || item.updatedAt || ""),
  };
}

function mapLanChatConfig(raw: unknown): LanChatConfig {
  const item = asLanChatRecord(raw);
  return {
    mode: item.mode === "host" || item.mode === "join" ? item.mode : "off",
    roomName: String(item.room_name || item.roomName || "工作室"),
    instanceId: String(item.instance_id || item.instanceId || ""),
    instanceName: String(item.instance_name || item.instanceName || ""),
    hostUrl: String(item.host_url || item.hostUrl || ""),
    roomKey: item.room_key || item.roomKey ? String(item.room_key || item.roomKey) : undefined,
    roomKeyPreview: String(item.room_key_preview || item.roomKeyPreview || ""),
    lanOnly: Boolean(item.lan_only ?? item.lanOnly),
    autoConnect: Boolean(item.auto_connect ?? item.autoConnect),
  };
}

function mapLanChatStatus(raw: unknown): LanChatStatus {
  const item = asLanChatRecord(raw);
  const onlineUsers = item.online_users || item.onlineUsers;
  const onlineNodes = item.online_nodes || item.onlineNodes;
  return {
    mode: item.mode === "host" || item.mode === "join" ? item.mode : "off",
    connected: Boolean(item.connected),
    roomName: String(item.room_name || item.roomName || "工作室"),
    self: mapLanChatParticipant(item.self),
    onlineUsers: Array.isArray(onlineUsers) ? onlineUsers.map(mapLanChatParticipant) : [],
    onlineNodes: Array.isArray(onlineNodes) ? onlineNodes.map((node) => {
      const itemNode = asLanChatRecord(node);
      return {
        instanceId: String(itemNode.instance_id || itemNode.instanceId || ""),
        connected: Boolean(itemNode.connected),
      };
    }) : [],
    lastError: String(item.last_error || item.lastError || ""),
  };
}

function mapLanChatEvent(raw: unknown): LanChatEvent | null {
  const event = asLanChatRecord(raw);
  if (event.type === "snapshot") {
    return { type: "snapshot", status: mapLanChatStatus(event.status) };
  }
  if (event.type === "message_created") {
    return { type: "message_created", message: mapLanChatMessage(event.message) };
  }
  if (event.type === "conversation_updated") {
    return { type: "conversation_updated", conversation: mapLanChatConversation(event.conversation) };
  }
  if (event.type === "presence_updated") {
    return {
      type: "presence_updated",
      ...(event.status ? { status: mapLanChatStatus(event.status) } : {}),
    };
  }
  if (event.type === "read_updated") {
    return {
      type: "read_updated",
      conversationId: String(event.conversation_id || event.conversationId || ""),
      lastReadSeq: Number(event.last_read_seq || event.lastReadSeq || 0),
    };
  }
  if (event.type === "config_updated") {
    return { type: "config_updated", config: mapLanChatConfig(event.config) };
  }
  return null;
}

function normalizeEnvFieldType(type: unknown): EnvConfigFieldType {
  return type === "number"
    || type === "boolean"
    || type === "select"
    || type === "csv"
    || type === "json"
    || type === "path"
    || type === "password"
    ? type
    : "string";
}

function normalizeEnvConfigValue(value: unknown, type: EnvConfigFieldType) {
  if (type === "boolean") {
    return value === true || value === "true" || value === "1";
  }
  if (type === "number") {
    return typeof value === "number" ? value : Number(value || 0);
  }
  if (type === "csv") {
    if (Array.isArray(value)) {
      return value.map(String);
    }
    return typeof value === "string" && value.trim()
      ? value.split(",").map((item) => item.trim()).filter(Boolean)
      : [];
  }
  return value === null || typeof value === "undefined" ? "" : String(value);
}

function mapEnvConfigItem(raw: RawEnvConfigItem): EnvConfigItem {
  const fieldType = normalizeEnvFieldType(raw.type);
  return {
    key: String(raw.key || ""),
    label: String(raw.label || raw.key || ""),
    description: String(raw.description || ""),
    type: fieldType,
    category: String(raw.category || "advanced"),
    value: normalizeEnvConfigValue(raw.value, fieldType),
    defaultValue: normalizeEnvConfigValue(raw.default_value ?? raw.defaultValue ?? raw.default, fieldType),
    source: String(raw.source || ""),
    sensitive: Boolean(raw.sensitive),
    masked: Boolean(raw.masked),
    restartRequired: Boolean(raw.restart_required ?? raw.restartRequired),
    rebuildRequired: Boolean(raw.rebuild_required ?? raw.rebuildRequired),
    processOverridden: Boolean(raw.process_overridden ?? raw.processOverridden),
    options: (raw.options || []).map((option) => {
      if (typeof option === "string") {
        return { value: option, label: raw.key === "CLI_TYPE" ? cliTypeLabel(option) : option };
      }
      return {
        value: String(option.value || ""),
        label: raw.key === "CLI_TYPE" ? cliTypeLabel(String(option.value || "")) : String(option.label || option.value || ""),
      };
    }),
    validation: raw.validation || {},
  };
}

function mapEnvConfigSnapshot(raw: RawEnvConfigSnapshot): EnvConfigSnapshot {
  return {
    envPath: String(raw.env_path || raw.envPath || ""),
    examplePath: String(raw.example_path || raw.examplePath || ""),
    items: (raw.items || []).map(mapEnvConfigItem),
  };
}

function mapEnvPatchValue(value: EnvConfigPatchValue): unknown {
  if (value && typeof value === "object" && !Array.isArray(value) && !(value instanceof Date)) {
    return {
      ...("value" in value ? { value: value.value } : {}),
      ...(typeof value.masked === "boolean" ? { masked: value.masked } : {}),
      ...(value.action ? { action: value.action } : {}),
    };
  }
  return value;
}

function mapEnvPatchInput(input: EnvConfigPatchInput) {
  return {
    values: Object.fromEntries(
      Object.entries(input.values).map(([key, value]) => [key, mapEnvPatchValue(value)]),
    ),
  };
}

function mapEnvPatchResult(raw: RawEnvConfigPatchResult): EnvConfigPatchResult {
  return {
    changedKeys: raw.changed_keys || raw.changedKeys || [],
    reloadedKeys: raw.reloaded_keys || raw.reloadedKeys || [],
    restartRequiredKeys: raw.restart_required_keys || raw.restartRequiredKeys || [],
    rebuildRequiredKeys: raw.rebuild_required_keys || raw.rebuildRequiredKeys || [],
    backupPath: String(raw.backup_path || raw.backupPath || ""),
    ...(typeof raw.project_env_reloaded === "boolean" || typeof raw.projectEnvReloaded === "boolean"
      ? { projectEnvReloaded: raw.project_env_reloaded ?? raw.projectEnvReloaded }
      : {}),
    ...(typeof raw.system_environment_reloaded === "boolean" || typeof raw.systemEnvironmentReloaded === "boolean"
      ? { systemEnvironmentReloaded: raw.system_environment_reloaded ?? raw.systemEnvironmentReloaded }
      : {}),
    ...(typeof raw.system_environment_supported === "boolean" || typeof raw.systemEnvironmentSupported === "boolean"
      ? { systemEnvironmentSupported: raw.system_environment_supported ?? raw.systemEnvironmentSupported }
      : {}),
  };
}

function mapWeixinSetup(raw: RawWeixinSetup | null | undefined): WeixinSetup {
  const value = raw || {};
  const allowed: WeixinSetupState[] = ["idle", "waiting_scan", "scanned", "confirmed", "expired", "cancelled", "failed"];
  const status = String(value.status || "idle");
  return {
    setupId: String(value.setup_id ?? value.setupId ?? ""),
    status: (allowed.includes(status as WeixinSetupState) ? status : "failed") as WeixinSetupState,
    accountId: String(value.account_id ?? value.accountId ?? ""),
    enabled: Boolean(value.enabled),
    configured: Boolean(value.configured),
    needsRestart: Boolean(value.needs_restart ?? value.needsRestart),
    expiresAt: Number(value.expires_at ?? value.expiresAt ?? 0),
    errorCode: String(value.error_code ?? value.errorCode ?? ""),
    errorMessage: String(value.error_message ?? value.errorMessage ?? ""),
    ...(value.qr_code_url || value.qrCodeUrl ? { qrCodeUrl: String(value.qr_code_url ?? value.qrCodeUrl) } : {}),
    ...(value.qr_code_content || value.qrCodeContent ? { qrCodeContent: String(value.qr_code_content ?? value.qrCodeContent) } : {}),
    ...(value.qr_code_image || value.qrCodeImage ? { qrCodeImage: String(value.qr_code_image ?? value.qrCodeImage) } : {}),
  };
}

function mapWeixinStatus(raw: RawWeixinStatus): WeixinGatewayStatus {
  return {
    enabled: Boolean(raw.enabled),
    configured: Boolean(raw.configured),
    accountId: String(raw.account_id ?? raw.accountId ?? ""),
    allowedUserCount: Number(raw.allowed_user_count ?? raw.allowedUserCount ?? 0),
    connectionStatus: String(raw.connection_status ?? raw.connectionStatus ?? "disabled"),
    setup: raw.setup ? mapWeixinSetup(raw.setup) : null,
  };
}

function mapSessionState(raw: RawAuthSession): SessionState {
  return {
    currentBotAlias: raw.current_bot_alias || "",
    currentPath: raw.current_path || "",
    isLoggedIn: raw.is_logged_in !== false,
    ...(raw.token ? { token: raw.token } : {}),
    ...(typeof raw.user_id === "number" ? { userId: raw.user_id } : {}),
    ...(raw.account_id ? { accountId: raw.account_id } : {}),
    username: raw.username || "",
    role: raw.role || "member",
    capabilities: Array.isArray(raw.capabilities) ? raw.capabilities : [],
    ...(Array.isArray(raw.allowed_user_ids) ? { allowedUserIds: raw.allowed_user_ids } : {}),
    ...(typeof raw.is_local_admin === "boolean" ? { isLocalAdmin: raw.is_local_admin } : {}),
  };
}

function mapRegisterCodeUsage(raw: RawRegisterCodeUsage) {
  return {
    usedAt: raw.used_at || "",
    usedBy: raw.used_by || "",
  };
}

function mapRegisterCodeItem(raw: RawRegisterCodeItem): RegisterCodeItem {
  return {
    codeId: raw.code_id || "",
    codePreview: raw.code_preview || "",
    disabled: Boolean(raw.disabled),
    maxUses: Number(raw.max_uses || 0),
    usedCount: Number(raw.used_count || 0),
    remainingUses: Number(raw.remaining_uses || 0),
    createdAt: raw.created_at || "",
    createdBy: raw.created_by || "",
    lastUsedAt: raw.last_used_at || "",
    usage: Array.isArray(raw.usage) ? raw.usage.map((item) => mapRegisterCodeUsage(item)) : [],
    grant: raw.grant ? mapRegisterCodeGrant(raw.grant) : null,
  };
}

function mapRegisterCodeGrant(raw: RawRegisterCodeGrant): RegisterCodeGrant {
  return {
    capabilities: Array.isArray(raw.capabilities) ? raw.capabilities : [],
    allowedBots: Array.isArray(raw.allowed_bots) ? raw.allowed_bots : [],
  };
}

function toRawRegisterCodeGrant(grant: RegisterCodeGrant): RawRegisterCodeGrant {
  return {
    capabilities: [...grant.capabilities],
    allowed_bots: [...grant.allowedBots],
  };
}

function mapRegisterCodeCreateResult(raw: RawRegisterCodeCreateResult): RegisterCodeCreateResult {
  return {
    ...mapRegisterCodeItem(raw),
    code: raw.code || "",
  };
}

function mapAdminUser(raw: RawAdminUser): AdminUser {
  return {
    accountId: String(raw.account_id || ""),
    username: String(raw.username || ""),
    role: (raw.role as AdminUser["role"]) || "member",
    disabled: Boolean(raw.disabled),
    capabilities: Array.isArray(raw.capabilities) ? raw.capabilities.map((item) => item as Capability) : [],
    createdAt: String(raw.created_at || ""),
    allowedBots: Array.isArray(raw.allowed_bots) ? raw.allowed_bots.map((item) => String(item)) : [],
    ownedBots: Array.isArray(raw.owned_bots) ? raw.owned_bots.map((item) => String(item)) : [],
    ownedBotCount: Number(raw.owned_bot_count || 0),
    botCreateLimit: Number(raw.bot_create_limit || 0),
  };
}

function mapAnnouncementCategory(value: unknown): AnnouncementCategory {
  const normalized = String(value || "notice");
  return ["release", "feature", "fix", "maintenance", "notice"].includes(normalized)
    ? normalized as AnnouncementCategory
    : "notice";
}

function mapAnnouncementSeverity(value: unknown): AnnouncementSeverity {
  const normalized = String(value || "info");
  return ["info", "success", "warning", "danger"].includes(normalized)
    ? normalized as AnnouncementSeverity
    : "info";
}

function mapAnnouncementItem(raw: RawAnnouncementItem): AnnouncementItem {
  return {
    id: String(raw.id || ""),
    publishedAt: String(raw.published_at || raw.publishedAt || ""),
    publisher: String(raw.publisher || ""),
    title: String(raw.title || ""),
    category: mapAnnouncementCategory(raw.category),
    severity: mapAnnouncementSeverity(raw.severity),
    summary: String(raw.summary || ""),
    sections: Array.isArray(raw.sections)
      ? raw.sections.map((section) => ({
          label: String(section.label || ""),
          items: Array.isArray(section.items) ? section.items.map((item) => String(item)) : [],
        })).filter((section) => section.label || section.items.length > 0)
      : [],
  };
}

function mapChatReadState(raw: { initialized?: unknown; reads?: unknown }): ChatReadState {
  const reads: Record<string, string> = {};
  if (raw.reads && typeof raw.reads === "object" && !Array.isArray(raw.reads)) {
    for (const [alias, value] of Object.entries(raw.reads as Record<string, unknown>)) {
      if (alias && typeof value === "string" && value.trim()) {
        reads[alias] = value.trim();
      }
    }
  }
  return { initialized: Boolean(raw.initialized), reads };
}

function mapAnnouncementList(raw: RawAnnouncementListResult): AnnouncementListResult {
  return {
    items: Array.isArray(raw.items) ? raw.items.map((item) => mapAnnouncementItem(item)) : [],
    latestId: String(raw.latest_id || raw.latestId || ""),
    lastSeenId: String(raw.last_seen_id || raw.lastSeenId || ""),
    hasUnseen: Boolean(raw.has_unseen ?? raw.hasUnseen),
  };
}

function mapAnnouncementInput(input: CreateAnnouncementInput): Record<string, unknown> {
  return {
    publisher: input.publisher,
    title: input.title,
    category: input.category,
    severity: input.severity,
    summary: input.summary,
    sections: input.sections.map((section) => ({
      label: section.label,
      items: [...section.items],
    })),
  };
}

const SCHEDULED_TASK_RUN_STATUSES: readonly ScheduledTaskRunStatus[] = [
  "pending",
  "waiting",
  "running",
  "completed",
  "failed",
  "cancelled",
  "skipped",
  "missed",
  "interrupted",
];

function scheduleRecord(raw: unknown): Record<string, unknown> {
  return raw && typeof raw === "object" ? raw as Record<string, unknown> : {};
}

function scheduleText(value: unknown) {
  return typeof value === "string" ? value : value === null || value === undefined ? "" : String(value);
}

function scheduleNumber(value: unknown, fallback = 0) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function mapScheduledTaskTrigger(raw: unknown): ScheduledTaskTrigger {
  const value = scheduleRecord(raw);
  if (value.type === "interval") {
    const anchor = scheduleText(value.anchor);
    return { type: "interval", minutes: scheduleNumber(value.minutes), ...(anchor ? { anchor } : {}) };
  }
  if (value.type === "once") {
    return { type: "once", at: scheduleText(value.at) };
  }
  const weekdays = Array.isArray(value.weekdays)
    ? value.weekdays
      .map((day) => Number(day))
      .filter((day): day is ScheduledTaskWeekday => Number.isInteger(day) && day >= 1 && day <= 7)
    : [];
  return { type: "daily", time: scheduleText(value.time), weekdays };
}

function serializeScheduledTaskTrigger(trigger: ScheduledTaskTrigger): Record<string, unknown> {
  if (trigger.type === "interval") {
    return { type: "interval", minutes: trigger.minutes, ...(trigger.anchor ? { anchor: trigger.anchor } : {}) };
  }
  if (trigger.type === "once") {
    return { type: "once", at: trigger.at };
  }
  return { type: "daily", time: trigger.time, weekdays: [...trigger.weekdays] };
}

function mapScheduledTaskRun(raw: unknown): ScheduledTaskRun {
  const value = scheduleRecord(raw);
  const status = scheduleText(value.status) as ScheduledTaskRunStatus;
  return {
    id: scheduleText(value.id),
    scheduleId: scheduleText(value.schedule_id),
    plannedAt: scheduleText(value.planned_at),
    trigger: value.trigger === "manual" ? "manual" : "schedule",
    status: SCHEDULED_TASK_RUN_STATUSES.includes(status) ? status : "pending",
    reasonCode: scheduleText(value.reason_code),
    reasonMessage: scheduleText(value.reason_message),
    botAlias: scheduleText(value.bot_alias),
    conversationId: scheduleText(value.conversation_id),
    turnId: scheduleText(value.turn_id),
    assistantMessageId: scheduleText(value.assistant_message_id),
    preview: scheduleText(value.preview),
    unsafeDowngraded: Boolean(value.unsafe_downgraded),
    createdAt: scheduleText(value.created_at),
    startedAt: scheduleText(value.started_at),
    finishedAt: scheduleText(value.finished_at),
  };
}

function mapScheduledTask(raw: unknown): ScheduledTask {
  const value = scheduleRecord(raw);
  const createdBy = scheduleRecord(value.created_by);
  const disabledReason = scheduleText(value.disabled_reason);
  return {
    id: scheduleText(value.id),
    name: scheduleText(value.name),
    enabled: Boolean(value.enabled),
    revision: scheduleNumber(value.revision),
    botAlias: scheduleText(value.bot_alias),
    agentId: scheduleText(value.agent_id) || "main",
    prompt: scheduleText(value.prompt),
    trigger: mapScheduledTaskTrigger(value.trigger),
    timezone: scheduleText(value.timezone),
    busyPolicy: value.busy_policy === "skip" ? "skip" : "wait",
    maxWaitMinutes: scheduleNumber(value.max_wait_minutes),
    misfireGraceMinutes: scheduleNumber(value.misfire_grace_minutes),
    allowUnsafeCli: Boolean(value.allow_unsafe_cli),
    nextRunAt: scheduleText(value.next_run_at) || null,
    disabledReason: disabledReason === "bot_removed" || disabledReason === "once_finished" ? disabledReason : "",
    createdBy: { accountId: scheduleText(createdBy.account_id), username: scheduleText(createdBy.username) },
    createdAt: scheduleText(value.created_at),
    updatedAt: scheduleText(value.updated_at),
    activeRunId: scheduleText(value.active_run_id),
    lastRun: value.last_run ? mapScheduledTaskRun(value.last_run) : null,
  };
}

function mapScheduledTaskList(raw: unknown): ScheduledTaskListResult {
  const value = scheduleRecord(raw);
  const limits = scheduleRecord(value.limits);
  return {
    items: Array.isArray(value.items) ? value.items.map((item) => mapScheduledTask(item)) : [],
    defaultTimezone: scheduleText(value.default_timezone) || "Asia/Shanghai",
    canAllowUnsafeCli: Boolean(value.can_allow_unsafe_cli),
    targets: Array.isArray(value.targets)
      ? value.targets.map((item) => {
        const target = scheduleRecord(item);
        return { alias: scheduleText(target.alias), cliType: scheduleText(target.cli_type) };
      }).filter((target) => target.alias)
      : [],
    limits: {
      minIntervalMinutes: scheduleNumber(limits.min_interval_minutes, 5),
      maxPromptChars: scheduleNumber(limits.max_prompt_chars, 20000),
      maxWaitMinutes: scheduleNumber(limits.max_wait_minutes, 120),
      maxMisfireGraceMinutes: scheduleNumber(limits.max_misfire_grace_minutes, 1440),
    },
  };
}

/** Only the fields present in `input` are sent, so PATCH stays a partial update. */
function serializeScheduledTaskInput(input: Partial<ScheduledTaskInput>): Record<string, unknown> {
  const body: Record<string, unknown> = {};
  if (input.name !== undefined) body.name = input.name;
  if (input.botAlias !== undefined) body.bot_alias = input.botAlias;
  if (input.prompt !== undefined) body.prompt = input.prompt;
  if (input.trigger !== undefined) body.trigger = serializeScheduledTaskTrigger(input.trigger);
  if (input.timezone !== undefined) body.timezone = input.timezone;
  if (input.busyPolicy !== undefined) body.busy_policy = input.busyPolicy;
  if (input.maxWaitMinutes !== undefined) body.max_wait_minutes = input.maxWaitMinutes;
  if (input.misfireGraceMinutes !== undefined) body.misfire_grace_minutes = input.misfireGraceMinutes;
  if (input.allowUnsafeCli !== undefined) body.allow_unsafe_cli = input.allowUnsafeCli;
  if (input.enabled !== undefined) body.enabled = input.enabled;
  return body;
}

function mapUserBotPermissions(raw: { account_id?: string; allowed_bots?: string[] }): UserBotPermissions {
  return {
    accountId: String(raw.account_id || ""),
    allowedBots: Array.isArray(raw.allowed_bots) ? raw.allowed_bots.map((item) => String(item)) : [],
  };
}

function mapOfflineUpdatePackageList(raw: RawOfflineUpdatePackageList): OfflineUpdatePackageList {
  return {
    artifactsDir: String(raw.artifacts_dir || ""),
    items: Array.isArray(raw.items)
      ? raw.items.map((item) => ({
          name: String(item.name || ""),
          path: String(item.path || ""),
          version: String(item.version || ""),
          packageKind: (item.package_kind || "") as AppUpdatePackageKind,
          sizeBytes: Number(item.size_bytes || 0),
          valid: item.valid !== false,
          error: String(item.error || ""),
        }))
      : [],
  };
}

function mapGitChangedFile(raw: RawGitChangedFile) {
  return {
    path: raw.path,
    status: raw.status,
    staged: Boolean(raw.staged),
    unstaged: Boolean(raw.unstaged),
    untracked: Boolean(raw.untracked),
    additions: Number(raw.additions || 0),
    deletions: Number(raw.deletions || 0),
    stagedAdditions: Number(raw.staged_additions || 0),
    stagedDeletions: Number(raw.staged_deletions || 0),
    unstagedAdditions: Number(raw.unstaged_additions || 0),
    unstagedDeletions: Number(raw.unstaged_deletions || 0),
  };
}

function mapGitCommitSummary(raw: RawGitCommitSummary): GitCommitSummary {
  const subject = raw.subject || "";
  return {
    hash: raw.hash,
    shortHash: raw.short_hash,
    authorName: raw.author_name,
    authoredAt: raw.authored_at,
    subject,
    message: raw.message || subject,
  };
}

function mapGitOverview(raw: RawGitOverview): GitOverview {
  return {
    repoFound: Boolean(raw.repo_found),
    canInit: Boolean(raw.can_init),
    workingDir: raw.working_dir || "",
    repoPath: raw.repo_path || "",
    repoName: raw.repo_name || "",
    currentBranch: raw.current_branch || "",
    isClean: Boolean(raw.is_clean),
    aheadCount: Number(raw.ahead_count || 0),
    behindCount: Number(raw.behind_count || 0),
    changedFiles: (raw.changed_files || []).map(mapGitChangedFile),
    changedFilesTruncated: Boolean(raw.changed_files_truncated),
    changedFilesTotalEstimate: Number(raw.changed_files_total_estimate || 0),
    statusTruncated: Boolean(raw.status_truncated),
    untrackedFilesTruncated: Boolean(raw.untracked_files_truncated),
    countLowerBound: Number(raw.count_lower_bound || 0),
    countExact: Boolean(raw.count_exact),
    truncationReason: raw.truncation_reason || "",
    recentCommits: (raw.recent_commits || []).map(mapGitCommitSummary),
  };
}

function mapGitCapabilities(raw: RawGitCapabilities): GitCapabilities {
  const rawCapabilities = raw.capabilities || {};
  return {
    capabilities: Object.fromEntries(
      GIT_CAPABILITY_NAMES.map((name) => {
        const capability = rawCapabilities[name] || {};
        return [name, {
          available: Boolean(capability.available),
          reason: capability.reason || "",
          requiresConfirmation: Boolean(capability.requires_confirmation),
        }];
      }),
    ) as GitCapabilities["capabilities"],
  };
}

function mapGitTreeStatus(raw: RawGitTreeStatus): GitTreeStatus {
  return {
    repoFound: Boolean(raw.repo_found),
    workingDir: raw.working_dir || "",
    repoPath: raw.repo_path || "",
    items: raw.items || {},
  };
}

function mapGitCommitGraph(raw: RawGitCommitGraphPayload): GitCommitGraphPayload {
  return {
    repoFound: Boolean(raw.repo_found),
    scope: raw.scope === "current" ? "current" : "all",
    nodes: (raw.nodes || []).map((node) => {
      const graph = node.graph || {};
      return {
        hash: node.hash || "",
        shortHash: node.short_hash || "",
        parents: Array.isArray(node.parents) ? node.parents : [],
        authorName: node.author_name || "",
        authoredAt: node.authored_at || "",
        subject: node.subject || "",
        message: node.message || "",
        refs: (node.refs || []).map((ref) => ({
          name: ref.name || "",
          kind: (ref.kind || "local_branch") as GitCommitGraphRefKind,
          current: Boolean(ref.current),
        })),
        graph: {
          column: mapGitCommitGraphNumber(graph.column, 0),
          width: mapGitCommitGraphNumber(graph.width, 1),
          edges: mapGitCommitGraphEdges(graph.edges),
        },
        ...(typeof node.can_reset === "boolean" ? { canReset: node.can_reset } : {}),
      };
    }),
    hasMore: Boolean(raw.has_more),
    nextCursor: raw.next_cursor || "",
  };
}

function mapGitCommitGraphEdges(raw: RawGitCommitGraphEdge[] | undefined): GitCommitGraphEdge[] {
  return (raw || [])
    .filter((edge): edge is RawGitCommitGraphEdge => Boolean(edge) && typeof edge === "object")
    .map((edge) => {
      const from = Number(edge.from);
      const to = Number(edge.to);
      return {
        from: Number.isFinite(from) ? from : 0,
        to: Number.isFinite(to) ? to : 0,
        ...(edge.commit ? { commit: String(edge.commit) } : {}),
      };
    });
}

function mapGitCommitGraphNumber(value: unknown, fallback: number) {
  if (value === null || value === undefined || value === "") {
    return fallback;
  }
  const numberValue = Number(value);
  return Number.isFinite(numberValue) ? numberValue : fallback;
}

function mapGitDiffPayload(raw: RawGitDiffPayload): GitDiffPayload {
  return {
    path: raw.path,
    staged: Boolean(raw.staged),
    diff: raw.diff || "",
    truncated: Boolean(raw.truncated),
  };
}

function mapGitActionResult(raw: RawGitActionResult): GitActionResult {
  return {
    message: raw.message || "",
    overview: mapGitOverview(raw.overview),
  };
}

function mapGitBranchList(raw: RawGitBranchList): GitBranchList {
  return {
    currentBranch: raw.current_branch || "",
    branches: (raw.branches || []).map((item) => ({
      name: item.name,
      current: Boolean(item.current),
      upstream: item.upstream || "",
      shortHash: item.short_hash || "",
      subject: item.subject || "",
    })),
  };
}

function mapGitBranchResetResult(raw: RawGitBranchResetResult): GitBranchResetResult {
  return {
    message: raw.message || "",
    overview: mapGitOverview(raw.overview),
    branches: mapGitBranchList({ current_branch: raw.current_branch, branches: raw.branches }).branches,
    currentBranch: raw.current_branch || "",
    headCommit: raw.head_commit || "",
  };
}

function mapGitStashList(raw: RawGitStashList): GitStashList {
  return {
    items: (raw.items || []).map((item) => ({
      ref: item.ref,
      hash: item.hash || "",
      createdAt: item.created_at || "",
      message: item.message || "",
    })),
  };
}

function mapGitIdentityConfig(raw: RawGitIdentityConfig): GitIdentityConfig {
  return {
    repoFound: Boolean(raw.repo_found),
    repoPath: raw.repo_path || "",
    global: {
      name: raw.global?.name || "",
      email: raw.global?.email || "",
    },
    local: {
      name: raw.local?.name || "",
      email: raw.local?.email || "",
    },
  };
}

function defaultCliPathForType(cliType: CliType) {
  if (cliType === "claude") return "claude";
  if (cliType === "antigravity") return "agy";
  if (cliType === "deepseek") return "dsh";
  if (cliType === "opencode") return "opencode";
  return "codex";
}

function mapGitCommitMessageCliConfig(raw: RawGitCommitMessageCliConfig): GitCommitMessageCliConfig {
  const cliType = mapCliType(raw.cli_type);
  return {
    method: raw.method === "llm" ? "llm" : "cli",
    cliType,
    cliPath: raw.cli_path || defaultCliPathForType(cliType),
    timeoutSeconds: Number(raw.timeout_seconds ?? 1800),
    params: raw.params || {},
    defaults: raw.defaults || {},
    schema: raw.schema || {},
  };
}

function mapGitCommitMessageGenerateResult(raw: RawGitCommitMessageGenerateResult): GitCommitMessageGenerateResult {
  return {
    message: raw.message || "",
  };
}

function hasRawGitOverview(raw: RawGitOverview | null | undefined): raw is RawGitOverview {
  return Boolean(raw && ("repo_found" in raw || "working_dir" in raw || "repo_path" in raw));
}

function mapGitSmartCommitJob(raw: RawGitSmartCommitJob): GitSmartCommitJob {
  return {
    jobId: raw.job_id || "",
    alias: raw.alias || "",
    userId: Number(raw.user_id || 0),
    status: raw.status || "",
    phase: raw.phase || "",
    message: raw.message || "",
    error: raw.error || "",
    overview: hasRawGitOverview(raw.overview) ? mapGitOverview(raw.overview) : null,
  };
}

function mapGitOperationJob(raw: RawGitOperationJob): GitOperationJob {
  // An unknown status must not keep the page polling forever.
  const status = raw.status === "running" || raw.status === "succeeded" ? raw.status : "failed";
  return {
    operationId: raw.operation_id || "",
    alias: raw.alias || "",
    kind: (raw.kind || "fetch") as GitOperationKind,
    status,
    startedAt: Number(raw.started_at || 0) * 1000,
    finishedAt: raw.finished_at ? Number(raw.finished_at) * 1000 : null,
    notice: raw.notice || "",
    commitMessage: raw.commit_message || "",
    overview: hasRawGitOverview(raw.overview) ? mapGitOverview(raw.overview) : null,
    error: raw.error || status === "failed"
      ? {
        status: Number(raw.error?.status || 0),
        code: raw.error?.code || "",
        message: raw.error?.message || "Git 操作失败",
        data: raw.error?.data ?? null,
      }
      : null,
  };
}

function mapGitRemoteEntry(raw: RawGitRemoteEntry): GitRemoteEntry {
  const github = raw.github && raw.github.full_name
    ? {
      owner: raw.github.owner || "",
      repo: raw.github.repo || "",
      fullName: raw.github.full_name || "",
      htmlUrl: raw.github.html_url || "",
      protocol: raw.github.protocol || "",
    }
    : null;
  return {
    name: raw.name || "",
    fetchUrl: raw.fetch_url || "",
    pushUrl: raw.push_url || raw.fetch_url || "",
    protocol: raw.protocol || "other",
    hasEmbeddedCredentials: Boolean(raw.has_embedded_credentials),
    github,
  };
}

function mapGitRemoteList(raw: RawGitRemoteList): GitRemoteList {
  return {
    repoFound: Boolean(raw.repo_found),
    workingDir: raw.working_dir || "",
    repoPath: raw.repo_path || "",
    currentBranch: raw.current_branch || "",
    upstream: raw.upstream || "",
    hasCommits: Boolean(raw.has_commits),
    remotes: (raw.remotes || []).map(mapGitRemoteEntry),
    githubAccountAuth: Boolean(raw.github_account_auth),
  };
}

function mapGitHubAccountStatus(raw: RawGitHubAccountStatus): GitHubAccountStatus {
  const authMethod = raw.auth_method === "device" || raw.auth_method === "token" ? raw.auth_method : "";
  return {
    connected: Boolean(raw.connected),
    login: raw.login || "",
    name: raw.name || "",
    avatarUrl: raw.avatar_url || "",
    htmlUrl: raw.html_url || "",
    authMethod,
    tokenKind: raw.token_kind || "",
    scopes: Array.isArray(raw.scopes) ? raw.scopes.map(String) : [],
    connectedAt: raw.connected_at || "",
    deviceFlowAvailable: Boolean(raw.device_flow_available),
    tokenCreateUrl: raw.token_create_url || "",
    requiredScopes: Array.isArray(raw.required_scopes) ? raw.required_scopes.map(String) : [],
  };
}

function mapGitHubRepository(raw: RawGitHubRepository): GitHubRepository {
  return {
    id: Number(raw.id || 0),
    name: raw.name || "",
    fullName: raw.full_name || "",
    owner: raw.owner || "",
    private: Boolean(raw.private),
    archived: Boolean(raw.archived),
    description: raw.description || "",
    htmlUrl: raw.html_url || "",
    cloneUrl: raw.clone_url || "",
    sshUrl: raw.ssh_url || "",
    defaultBranch: raw.default_branch || "",
    pushedAt: raw.pushed_at || "",
    canPush: Boolean(raw.can_push),
  };
}

function mapGitHubDevicePollStatus(status: string | undefined): GitHubDevicePollResult["status"] {
  return status === "connected" || status === "expired" || status === "denied" ? status : "pending";
}

function mapUpdateLauncher(raw?: Partial<AppUpdateLauncher>): AppUpdateLauncher {
  return {
    supported: raw?.supported === true,
    protocol: raw?.protocol ?? 0,
    command: raw?.command || "",
    reason: raw?.reason || "",
  };
}

const FRONTEND_REBUILD_PHASES = new Set<FrontendRebuildStatus["status"]>(["idle", "running", "succeeded", "failed"]);

function mapFrontendRebuildStatus(raw: RawFrontendRebuildStatus): FrontendRebuildStatus {
  const status = raw?.status as FrontendRebuildStatus["status"];
  return {
    status: FRONTEND_REBUILD_PHASES.has(status) ? status : "idle",
    startedAt: raw?.started_at || "",
    finishedAt: raw?.finished_at || "",
    error: raw?.error || "",
    restartRequested: raw?.restart_requested === true,
  };
}

function mapAppUpdateStatus(raw: RawAppUpdateStatus): AppUpdateStatus {
  return {
    revision: raw.revision ?? raw.job?.revision ?? 0,
    launcher: mapUpdateLauncher(raw.launcher ?? raw.job?.launcher),
    lastCheck: {
      checkedAt: raw.last_check?.checked_at || raw.last_checked_at || "",
      ok: raw.last_check?.ok ?? null,
      cached: raw.last_check?.cached === true,
      error: raw.last_check?.error || "",
    },
    job: raw.job ? {
      jobId: raw.job.job_id,
      revision: raw.job.revision,
      phase: raw.job.phase,
      currentVersion: raw.job.current_version || "",
      targetVersion: raw.job.target_version || "",
      packageKind: raw.job.package_kind || "",
      packageSha256: raw.job.package_sha256 || "",
      progress: mapAppUpdateDownloadProgress(raw.job.progress || {}),
      error: raw.job.error || "",
      launcher: mapUpdateLauncher(raw.job.launcher ?? raw.launcher),
      backupDir: raw.job.backup_dir || "",
      jobDir: raw.job.job_dir || "",
      preparationLog: raw.job.preparation_log || "",
      runnerLog: raw.job.runner_log || "",
      result: raw.job.result ?? null,
      requiresPreparation: raw.job.requires_preparation === true,
    } : null,
    currentVersion: raw.current_version || "",
    currentPackageKind: raw.current_package_kind || "",
    updateEnabled: Boolean(raw.update_enabled),
    updateChannel: raw.update_channel || "release",
    lastCheckedAt: raw.last_checked_at || "",
    latestVersion: raw.last_available_version || "",
    updateAvailable: raw.update_available === true,
    latestReleaseUrl: raw.last_available_release_url || "",
    latestNotes: raw.last_available_notes || "",
    pendingUpdateVersion: raw.pending_update_version || "",
    pendingUpdatePath: raw.pending_update_path || "",
    pendingUpdateNotes: raw.pending_update_notes || "",
    pendingUpdatePlatform: raw.pending_update_platform || "",
    pendingUpdatePackageKind: raw.pending_update_package_kind || "",
    lastError: raw.update_last_error || "",
  };
}

function mapAppUpdateDownloadProgress(raw: RawAppUpdateDownloadProgress): AppUpdateDownloadProgress {
  return {
    phase: raw.phase || "",
    downloadedBytes: Number(raw.downloaded_bytes || 0),
    ...(typeof raw.total_bytes === "number" ? { totalBytes: raw.total_bytes } : {}),
    ...(typeof raw.percent === "number" ? { percent: raw.percent } : {}),
    ...(raw.message ? { message: raw.message } : {}),
  };
}

function mapInlineCompletionConfig(raw: RawInlineCompletionConfig): InlineCompletionConfig {
  return {
    enabled: Boolean(raw.enabled),
    providerType: String(raw.provider_type || "openai_compatible"),
    baseUrl: String(raw.base_url || ""),
    apiKeySet: Boolean(raw.api_key_set),
    configured: Boolean(raw.configured),
    model: String(raw.model || ""),
    temperature: Number(raw.temperature ?? 0.2),
    maxOutputTokens: Number(raw.max_output_tokens ?? 96),
    requestTimeoutSeconds: Number(raw.request_timeout_seconds ?? 8),
    autoTriggerEnabled: raw.auto_trigger_enabled !== false,
    autoTriggerDelayMs: Number(raw.auto_trigger_delay_ms ?? 700),
    manualTriggerEnabled: raw.manual_trigger_enabled !== false,
    maxPrefixChars: Number(raw.max_prefix_chars ?? 16000),
    maxSuffixChars: Number(raw.max_suffix_chars ?? 4000),
    maxRelatedFiles: Number(raw.max_related_files ?? 4),
    maxRelatedFileBytes: Number(raw.max_related_file_bytes ?? 4096),
    denyGlobs: Array.isArray(raw.deny_globs) ? raw.deny_globs.map((item) => String(item)) : [],
  };
}

function mapInlineCompletionConfigInput(input: InlineCompletionConfigInput) {
  return {
    ...(input.enabled !== undefined ? { enabled: input.enabled } : {}),
    ...(input.providerType !== undefined ? { provider_type: input.providerType } : {}),
    ...(input.baseUrl !== undefined ? { base_url: input.baseUrl } : {}),
    ...(input.apiKey ? { api_key: input.apiKey } : {}),
    ...(input.clearApiKey !== undefined ? { clear_api_key: input.clearApiKey } : {}),
    ...(input.model !== undefined ? { model: input.model } : {}),
    ...(input.temperature !== undefined ? { temperature: input.temperature } : {}),
    ...(input.maxOutputTokens !== undefined ? { max_output_tokens: input.maxOutputTokens } : {}),
    ...(input.requestTimeoutSeconds !== undefined ? { request_timeout_seconds: input.requestTimeoutSeconds } : {}),
    ...(input.autoTriggerEnabled !== undefined ? { auto_trigger_enabled: input.autoTriggerEnabled } : {}),
    ...(input.autoTriggerDelayMs !== undefined ? { auto_trigger_delay_ms: input.autoTriggerDelayMs } : {}),
    ...(input.manualTriggerEnabled !== undefined ? { manual_trigger_enabled: input.manualTriggerEnabled } : {}),
    ...(input.maxPrefixChars !== undefined ? { max_prefix_chars: input.maxPrefixChars } : {}),
    ...(input.maxSuffixChars !== undefined ? { max_suffix_chars: input.maxSuffixChars } : {}),
    ...(input.maxRelatedFiles !== undefined ? { max_related_files: input.maxRelatedFiles } : {}),
    ...(input.maxRelatedFileBytes !== undefined ? { max_related_file_bytes: input.maxRelatedFileBytes } : {}),
    ...(input.denyGlobs !== undefined ? { deny_globs: input.denyGlobs } : {}),
  };
}

function mapLanguageServerProviderId(raw: unknown): LanguageServerProviderId | null {
  switch (String(raw || "").trim()) {
    case "pyright":
    case "typescript":
    case "clangd":
      return String(raw).trim() as LanguageServerProviderId;
    default:
      return null;
  }
}

function mapLanguageServerProviderStatus(raw: RawLanguageServerProviderStatus): LanguageServerProviderStatus | null {
  const provider = mapLanguageServerProviderId(raw.id ?? raw.provider);
  if (!provider) {
    return null;
  }
  const rawStatus = String(raw.status || "").trim();
  const status = rawStatus === "available" || rawStatus === "missing" || rawStatus === "installing" || rawStatus === "error"
    ? rawStatus
    : "error";
  const rawSource = String(raw.source || "").trim();
  const source = rawSource === "custom" || rawSource === "path" || rawSource === "managed"
    ? rawSource
    : null;
  const canInstall = Boolean(raw.canInstall ?? raw.can_install);
  const managedVersion = String(raw.managedVersion ?? raw.managed_version ?? "").trim();
  const canUpdate = raw.canUpdate ?? raw.can_update ?? (canInstall && Boolean(managedVersion));
  const backendMessage = String(raw.message ?? raw.error ?? "").trim();
  const message = backendMessage || (status === "error" ? "语言服务检测失败，请重新检测" : "");
  const rawRuntimeState = String(raw.runtimeState ?? raw.runtime_state ?? "").trim();
  const runtimeState = rawRuntimeState === "starting"
    || rawRuntimeState === "indexing"
    || rawRuntimeState === "restarting"
    || rawRuntimeState === "degraded"
    || rawRuntimeState === "ready"
    || rawRuntimeState === "error"
    || rawRuntimeState === "stopped"
    ? rawRuntimeState
    : undefined;
  const implementationSupported = raw.implementationSupported ?? raw.implementation_supported;
  const configuration = mapLanguageServerConfiguration(raw.configuration);
  return {
    provider,
    status,
    source,
    version: String(raw.version || ""),
    commandSummary: String(raw.commandSummary ?? raw.command_summary ?? ""),
    canInstall,
    canUpdate: Boolean(canUpdate),
    message,
    error: status === "error" ? message : "",
    ...(runtimeState ? { runtimeState } : {}),
    ...(raw.runtimeMessage ?? raw.runtime_message
      ? { runtimeMessage: String(raw.runtimeMessage ?? raw.runtime_message) }
      : {}),
    ...(typeof implementationSupported === "boolean" ? { implementationSupported } : {}),
    ...(configuration ? { configuration } : {}),
  } as LanguageServerProviderStatus;
}

function mapLanguageServerCatalog(raw: RawLanguageServerCatalog): LanguageServerCatalog {
  const providers = Array.isArray(raw.providers)
    ? raw.providers
      .map(mapLanguageServerProviderStatus)
      .filter((item): item is LanguageServerProviderStatus => item !== null)
    : [];
  return {
    providers,
    canRefresh: raw.canRefresh !== false && raw.can_refresh !== false,
  };
}

function mapLanguageServerRestartResult(
  raw: RawLanguageServerRestartResult,
  fallbackProvider: LanguageServerProviderId,
): LanguageServerRestartResult {
  const provider = mapLanguageServerProviderId(raw.provider ?? raw.provider_id) || fallbackProvider;
  const rawRuntimeState = String(raw.runtimeState ?? raw.runtime_state ?? "").trim();
  const runtimeState = rawRuntimeState === "starting"
    || rawRuntimeState === "indexing"
    || rawRuntimeState === "restarting"
    || rawRuntimeState === "degraded"
    || rawRuntimeState === "ready"
    || rawRuntimeState === "error"
    || rawRuntimeState === "stopped"
    ? rawRuntimeState as LanguageServerRestartResult["runtimeState"]
    : "starting";
  return {
    provider,
    restarted: raw.restarted !== false,
    runtimeState,
    runtimeMessage: String(raw.runtimeMessage ?? raw.runtime_message ?? "正在重启语言服务").trim() || "正在重启语言服务",
  };
}

function mapCliErrorStatsSummary(raw: RawCliErrorStatsSummary | undefined): CliErrorStatsSummary {
  return {
    total: Number(raw?.total || 0),
    byCliType: raw?.by_cli_type || {},
    byBot: raw?.by_bot || {},
    byCategory: raw?.by_category || {},
    latestAt: raw?.latest_at || "",
  };
}

function mapCliErrorStatsItem(raw: RawCliErrorStatsItem): CliErrorStatsItem {
  return {
    botAlias: raw.bot_alias || "",
    cliType: raw.cli_type || "",
    workingDir: raw.working_dir || "",
    conversationId: raw.conversation_id || "",
    turnId: raw.turn_id || "",
    startedAt: raw.started_at || "",
    completedAt: raw.completed_at || "",
    errorCode: raw.error_code || "",
    errorMessage: raw.error_message || "",
    category: raw.category || "unknown",
    durationMs: typeof raw.duration_ms === "number" ? raw.duration_ms : null,
  };
}

function mapCliErrorTopItem(raw: RawCliErrorTopItem): CliErrorTopItem {
  return {
    message: raw.message || "",
    count: Number(raw.count || 0),
    category: raw.category || "unknown",
    latestAt: raw.latest_at || "",
  };
}

function mapCliErrorStatsResult(raw: RawCliErrorStatsResult): CliErrorStatsResult {
  return {
    summary: mapCliErrorStatsSummary(raw.summary),
    topErrors: (raw.top_errors || []).map(mapCliErrorTopItem),
    items: (raw.items || []).map(mapCliErrorStatsItem),
  };
}

function mapTranslationErrorStatsItem(raw: RawTranslationErrorStatsItem): TranslationErrorStatsItem {
  return {
    id: Number(raw.id || 0),
    occurredAt: raw.occurred_at || "",
    botAlias: raw.bot_alias || "",
    direction: raw.direction || "",
    method: raw.method || "",
    backend: raw.backend || "",
    errorCode: raw.error_code || "",
    detail: raw.detail || "",
    elapsedMs: typeof raw.elapsed_ms === "number" ? raw.elapsed_ms : null,
    messageId: raw.message_id || "",
  };
}

function mapTranslationErrorStatsResult(raw: RawTranslationErrorStatsResult): TranslationErrorStatsResult {
  return {
    summary: {
      total: Number(raw.summary?.total || 0),
      byError: raw.summary?.by_error || {},
      byDirection: raw.summary?.by_direction || {},
      byBot: raw.summary?.by_bot || {},
      latestAt: raw.summary?.latest_at || "",
    },
    items: (raw.items || []).map(mapTranslationErrorStatsItem),
  };
}

function numberOrZero(value: unknown): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function mapCodexUsageProviderKind(value: unknown): CodexUsageProviderKind {
  if (value === "openai_official" || value === "base_url" || value === "unknown") {
    return value;
  }
  return "unknown";
}

function mapCodexUsageProviderResolution(value: unknown): CodexUsageProviderResolution | undefined {
  if (
    value === "resolved"
    || value === "config_missing"
    || value === "config_invalid"
    || value === "provider_missing"
    || value === "invalid_base_url"
    || value === "unsupported_override"
  ) {
    return value;
  }
  return undefined;
}

function mapCodexUsageProvider(raw: RawCodexUsageProvider | undefined): CodexUsageProvider {
  const kind = mapCodexUsageProviderKind(raw?.kind);
  return {
    key: String(raw?.key || "unknown"),
    kind,
    label: String(raw?.label || (kind === "openai_official" ? "OpenAI 官方" : kind === "unknown" ? "无法识别" : "自定义 Provider")),
    baseUrl: raw?.base_url ? String(raw.base_url) : null,
    ...(mapCodexUsageProviderResolution(raw?.resolution) ? { resolution: mapCodexUsageProviderResolution(raw?.resolution) } : {}),
  };
}

function mapCodexUsageTimeBasis(raw: RawCodexUsageTimeBasis | undefined): CodexUsageTimeBasis {
  return {
    mode: String(raw?.mode || "server_local"),
    utcOffset: String(raw?.utc_offset || ""),
    today: String(raw?.today || ""),
  };
}

function mapCodexUsageAvailableRange(raw: RawCodexUsageAvailableRange | undefined): CodexUsageAvailableRange {
  return {
    firstDate: raw?.first_date ? String(raw.first_date) : null,
    lastDate: raw?.last_date ? String(raw.last_date) : null,
  };
}

function mapCodexUsageConfig(raw: RawCodexUsageConfig): CodexUsageConfig {
  return {
    enabled: Boolean(raw.enabled),
    currentProvider: mapCodexUsageProvider(raw.current_provider),
    timeBasis: mapCodexUsageTimeBasis(raw.time_basis),
    availableRange: mapCodexUsageAvailableRange(raw.available_range),
  };
}

function mapCodexRateLimitSample(raw: RawCodexRateLimitSample): CodexRateLimitSample | null {
  const sampledAt = typeof raw.sampled_at === "string" ? raw.sampled_at.trim() : "";
  const resetsAt = typeof raw.resets_at === "string" ? raw.resets_at.trim() : "";
  const sampledAtMs = Date.parse(sampledAt);
  const resetsAtMs = Date.parse(resetsAt);
  const usedPercent = raw.used_percent;
  const windowMinutes = raw.window_minutes;
  if (
    !sampledAt
    || !Number.isFinite(sampledAtMs)
    || !resetsAt
    || !Number.isFinite(resetsAtMs)
    || resetsAtMs < 0
    || typeof usedPercent !== "number"
    || !Number.isFinite(usedPercent)
    || usedPercent < 0
    || usedPercent > 100
    || typeof windowMinutes !== "number"
    || !Number.isInteger(windowMinutes)
    || windowMinutes <= 0
  ) {
    return null;
  }
  const planType = typeof raw.plan_type === "string" && raw.plan_type.trim()
    ? raw.plan_type.trim()
    : null;
  const creditsBalance = typeof raw.credits_balance === "string" && raw.credits_balance.trim()
    ? raw.credits_balance.trim()
    : undefined;
  const limitId = typeof raw.limit_id === "string" ? raw.limit_id.trim() : "";
  if (!limitId) {
    return null;
  }
  const origin = typeof raw.origin === "string" ? raw.origin.trim() : "";
  return {
    limitId,
    sampledAt,
    usedPercent,
    windowMinutes,
    resetsAt,
    planType,
    ...(creditsBalance ? { creditsBalance } : {}),
    ...(origin ? { origin } : {}),
  };
}

function countValue(value: unknown) {
  return typeof value === "number" && Number.isInteger(value) && value >= 0 ? value : 0;
}

function mapUsageSamplesImport(raw: RawUsageSamplesImport): UsageSamplesImportResult {
  return {
    total: countValue(raw.total),
    inserted: countValue(raw.inserted),
    duplicates: countValue(raw.duplicates),
    invalid: countValue(raw.invalid),
    insertedByProvider: {
      codex: countValue(raw.inserted_by_provider?.codex),
      claude: countValue(raw.inserted_by_provider?.claude),
    },
  };
}

// Stay under the host's 25 MiB request limit, whose plain-text 413 reply
// would otherwise surface as an unreadable response.
const MAX_USAGE_SAMPLES_IMPORT_BYTES = 24 * 1024 * 1024;

const COST_STATS_DIMENSIONS: CostStatsDimension[] = ["provider", "bot", "agent", "user", "model", "currency"];
const COST_STATS_GRANULARITIES: CostStatsGranularity[] = ["hour", "day", "week", "month"];

function mapCostStatsEnabled(raw: Record<string, unknown> | undefined): Record<CostStatsProvider, boolean> {
  return { codex: raw?.codex === true, claude: raw?.claude === true };
}

function mapCostStatsConfig(raw: RawCostStatsConfig): CostStatsConfig {
  return {
    enabled: mapCostStatsEnabled(raw.enabled),
    timeBasis: mapCodexUsageTimeBasis(raw.time_basis),
    availableRange: mapCodexUsageAvailableRange(raw.available_range),
  };
}

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.map((item) => String(item ?? "")) : [];
}

function mapCostStats(raw: RawCostStats): CostStats {
  const buckets = stringList(raw.buckets);
  const dimensions = Object.fromEntries(
    COST_STATS_DIMENSIONS.map((key) => [key, stringList(raw.dimensions?.[key])]),
  ) as Record<CostStatsDimension, string[]>;
  // 行内下标越界或度量非法时整行丢弃，避免图表按错位的维度聚合。
  const limits = [buckets.length, ...COST_STATS_DIMENSIONS.map((key) => dimensions[key].length)];
  const rows = (Array.isArray(raw.rows) ? raw.rows : []).filter((row): row is CostStatsRow => (
    Array.isArray(row) && row.length === 10
    && row.every((value) => typeof value === "number" && Number.isFinite(value) && value >= 0)
    && limits.every((limit, index) => Number.isInteger(row[index]) && row[index] < limit)
  ));
  const granularity = COST_STATS_GRANULARITIES.find((item) => item === raw.granularity) || "day";
  return {
    range: {
      startDate: String(raw.range?.start_date || ""),
      endDate: String(raw.range?.end_date || ""),
    },
    granularity,
    enabled: mapCostStatsEnabled(raw.enabled),
    timeBasis: mapCodexUsageTimeBasis(raw.time_basis),
    availableRange: mapCodexUsageAvailableRange(raw.available_range),
    buckets,
    dimensions,
    rows,
    previousPeriod: {
      startDate: String(raw.previous_period?.start_date || ""),
      endDate: String(raw.previous_period?.end_date || ""),
      totals: (raw.previous_period?.totals || []).map((item) => ({
        provider: String(item.provider || ""),
        currency: String(item.currency || ""),
        amount: numberOrZero(item.amount),
        turns: numberOrZero(item.turns),
      })),
    },
  };
}

function mapCodexUsageStats(raw: RawCodexUsageStats): CodexUsageStats {
  return {
    range: {
      startDate: String(raw.range?.start_date || ""),
      endDate: String(raw.range?.end_date || ""),
    },
    enabled: Boolean(raw.enabled),
    timeBasis: mapCodexUsageTimeBasis(raw.time_basis),
    availableRange: mapCodexUsageAvailableRange(raw.available_range),
    rateLimitSamples: (raw.rate_limit_samples || [])
      .map(mapCodexRateLimitSample)
      .filter((sample): sample is CodexRateLimitSample => sample !== null),
  };
}

function createUploadAbortError() {
  return new DOMException("上传已取消", "AbortError");
}

/**
 * The multipart body is slightly larger than the file, so progress is reported
 * as a ratio of the request and scaled back to the file size the user knows.
 */
function emitFileUploadProgress(
  onProgress: ((progress: FileUploadProgress) => void) | undefined,
  ratio: number,
  fileSize: number,
) {
  if (!onProgress) {
    return;
  }
  const clampedRatio = Math.min(1, Math.max(0, ratio));
  onProgress({
    uploadedBytes: Math.round(clampedRatio * fileSize),
    totalBytes: fileSize,
    percent: Math.floor(clampedRatio * 100),
  });
}

const OLD_HOST = "后端还是旧版本，重启后端后即可使用";

function isOrbitAppShell(contentType: string, body: string) {
  return contentType.split(";")[0].trim().toLowerCase() === "text/html"
    && /<title>\s*Orbit Safe Claw\s*<\/title>/i.test(body)
    && /<div\s+id=["']root["']/i.test(body);
}

/**
 * Orbit answers every API request with JSON, so another body says who answered instead.
 * The running host lacks the route when it serves its own page for a GET or rejects the
 * method (405) on another request. Other error statuses come from a gateway or forwarding
 * hop, such as frps serving its HTML "not found" page while its tunnel reconnects.
 */
function nonJsonResponseError(
  response: { ok: boolean; status?: number; contentType: string; body: string },
  failureMessage = "",
): Error {
  const prefix = failureMessage ? `${failureMessage}：` : "";
  const httpStatus = response.status ? `HTTP ${response.status}` : "HTTP 错误";
  if (!response.ok && response.status === 405) {
    return new Error(`${prefix}服务不支持此接口（${httpStatus}），请确认前后端版本已同步更新`);
  }
  if (!response.ok) {
    // Without `status`: callers read 404 as a missing resource, which a gateway page is not.
    return new WebApiClientError(
      `${prefix}网关或转发服务返回了错误（${httpStatus}），连接可能暂时中断，请稍后重试`,
      { code: "gateway_error" },
    );
  }
  if (isOrbitAppShell(response.contentType, response.body)) {
    return new Error(`${prefix}服务返回了页面内容而不是 JSON，请确认 Web API 已启动，并且前后端版本已同步更新`);
  }
  const looksLikeHtml = response.contentType.includes("text/html") || /^\s*</.test(response.body);
  return new Error(looksLikeHtml
    ? `${prefix}收到了其他网页而不是 JSON，请求可能被代理或网络登录页拦截，请刷新页面后重试`
    : `${prefix}服务返回了无法解析的数据，请刷新页面后重试`);
}

function parseUploadResponse<T>(
  response: { status: number; body: string; contentType: string },
  fallbackMessage: string,
): T {
  const succeeded = response.status >= 200 && response.status < 300;
  let payload: JsonEnvelope<T> | null = null;
  try {
    const parsed = JSON.parse(response.body) as unknown;
    payload = parsed && typeof parsed === "object" ? parsed as JsonEnvelope<T> : null;
  } catch {
    payload = null;
  }
  if (!payload) {
    throw nonJsonResponseError({ ok: succeeded, ...response }, fallbackMessage);
  }
  if (!succeeded || !payload.ok) {
    throw new WebApiClientError(payload.error?.message || fallbackMessage, {
      status: response.status,
      code: payload.error?.code,
      data: mapApiErrorData(payload.error?.code, payload.error?.data),
    });
  }
  return payload.data;
}

function mapChatTraceDetails(raw: RawChatTraceDetails): ChatTraceDetails {
  const rawTrace = (raw.trace || [])
    .map((item) => mapTraceEvent(item))
    .filter((item): item is ChatTraceEvent => Boolean(item));
  const trace = mergeChatTraceEvents([rawTrace]) || [];
  const summary = summarizeTrace(trace);
  return {
    traceCount: summary.traceCount,
    toolCallCount: summary.toolCallCount,
    processCount: summary.processCount,
    trace,
  };
}

function mapActivitySnapshot(raw: RawActivitySnapshot): ActivitySnapshot {
  const mapTrace = (trace: RawChatTraceEvent[] = []) => trace
    .map((item) => mapTraceEvent(item))
    .filter((item): item is ChatTraceEvent => Boolean(item));
  return {
    now: raw.now || "",
    items: (raw.items || []).map((item) => ({
      alias: item.alias || "",
      chats: (item.chats || []).map((chat) => ({
        id: chat.id || "main",
        title: chat.title || "",
        ...(chat.cli_type ? { cliType: chat.cli_type } : {}),
        turnId: chat.turn_id || "",
        answerId: chat.assistant_message_id || "",
        startedAt: chat.started_at || "",
        trace: mapTrace(chat.trace),
        contextUsage: mapContextUsage(chat.context_usage),
        waitingApproval: Boolean(chat.waiting_approval),
      })),
      tasks: (item.agents || []).map((task) => ({
        taskId: task.task_id || "",
        name: task.name || "",
        chatId: task.chat_id || "main",
        status: task.status || "",
        modelTier: task.model_tier || "",
        cliType: task.cli_type || "",
        startedAt: task.started_at || "",
        trace: mapTrace(task.trace),
      })),
    })),
  };
}

function mapDebugVariable(raw: Record<string, unknown>): DebugVariable {
  return {
    name: String(raw.name || ""),
    value: String(raw.value || ""),
    ...(raw.type ? { type: String(raw.type) } : {}),
    ...(raw.variablesReference || raw.variables_reference
      ? { variablesReference: String(raw.variablesReference || raw.variables_reference || "") }
      : {}),
  };
}

function mapDebugPhase(rawPhase: unknown): DebugState["phase"] {
  const phase = String(rawPhase || "idle");
  if (phase === "preparing" || phase === "deploying" || phase === "starting_gdb" || phase === "connecting_remote") {
    return "starting";
  }
  if (phase === "terminating") {
    return "stopping";
  }
  if (phase === "idle" || phase === "starting" || phase === "running" || phase === "paused" || phase === "stopping" || phase === "error") {
    return phase;
  }
  return "idle";
}

function mapDebugState(raw: Record<string, unknown>): DebugState {
  return {
    phase: mapDebugPhase(raw.phase),
    detailPhase: String(raw.detailPhase || raw.detail_phase || ""),
    message: String(raw.message || ""),
    breakpoints: Array.isArray(raw.breakpoints)
      ? raw.breakpoints
        .filter((item): item is Record<string, unknown> => Boolean(item) && typeof item === "object")
        .map((item) => ({
          source: String(item.source || ""),
          line: Number(item.line || 0),
          verified: Boolean(item.verified),
          status: String(item.status || (item.verified ? "verified" : "pending")) as DebugBreakpoint["status"],
          type: String(item.type || "line") as DebugBreakpoint["type"],
          function: String(item.function || ""),
          condition: String(item.condition || ""),
          hitCondition: String(item.hitCondition || item.hit_condition || ""),
          logMessage: String(item.logMessage || item.log_message || ""),
          message: String(item.message || ""),
        } satisfies DebugBreakpoint))
      : [],
    frames: Array.isArray(raw.frames)
      ? raw.frames
        .filter((item): item is Record<string, unknown> => Boolean(item) && typeof item === "object")
        .map((item) => ({
          id: String(item.id || ""),
          name: String(item.name || ""),
          source: String(item.source || ""),
          line: Number(item.line || 0),
          sourceResolved: Boolean(item.sourceResolved ?? item.source_resolved ?? true),
          sourceReason: String(item.sourceReason || item.source_reason || ""),
          originalSource: String(item.originalSource || item.original_source || ""),
        } satisfies DebugFrame))
      : [],
    currentFrameId: String(raw.current_frame_id || raw.currentFrameId || ""),
    scopes: Array.isArray(raw.scopes)
      ? raw.scopes
        .filter((item): item is Record<string, unknown> => Boolean(item) && typeof item === "object")
        .map((item) => ({
          name: String(item.name || ""),
          variablesReference: String(item.variablesReference || item.variables_reference || ""),
        } satisfies DebugScope))
      : [],
    variables: Object.fromEntries(
      Object.entries(raw.variables && typeof raw.variables === "object" ? raw.variables as Record<string, unknown> : {})
        .map(([key, value]) => [
          key,
          Array.isArray(value)
            ? value
              .filter((item): item is Record<string, unknown> => Boolean(item) && typeof item === "object")
              .map(mapDebugVariable)
            : [],
        ]),
    ) as Record<string, DebugVariable[]>,
  };
}

function mapDebugLaunchSchema(raw: unknown): DebugLaunchSchema {
  if (!raw || typeof raw !== "object") {
    return { fields: [] };
  }
  const schema = raw as Record<string, unknown>;
  return {
    ...schema,
    fields: Array.isArray(schema.fields) ? schema.fields as DebugLaunchField[] : [],
  } as DebugLaunchSchema;
}

function parseSseBlock(block: string): StreamEvent | null {
  const lines = block.split("\n");
  let eventType = "message";
  let eventId = "";
  const dataLines: string[] = [];

  for (const line of lines) {
    if (line.startsWith("event:")) {
      eventType = line.slice(6).trim();
    } else if (line.startsWith("id:")) {
      eventId = line.slice(3).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trim());
    }
  }

  if (dataLines.length === 0) {
    return null;
  }

  try {
    const parsed = JSON.parse(dataLines.join("\n")) as Record<string, unknown>;
    const payloadSequence = typeof parsed.sequence === "number" && Number.isFinite(parsed.sequence)
      ? parsed.sequence
      : undefined;
    const sseSequence = payloadSequence ?? (
      eventId && /^\d+$/.test(eventId) ? Number(eventId) : undefined
    );
    return {
      type: eventType,
      ...parsed,
      ...(typeof sseSequence === "number" ? { sequence: sseSequence } : {}),
    } as StreamEvent;
  } catch {
    return {
      type: "error",
      message: "无法解析流式响应",
      code: "invalid_stream_event",
    };
  }
}

function findSseSeparator(buffer: string): { index: number; length: number } | null {
  const lfIndex = buffer.indexOf("\n\n");
  const crlfIndex = buffer.indexOf("\r\n\r\n");
  if (lfIndex < 0 && crlfIndex < 0) {
    return null;
  }
  if (lfIndex < 0) {
    return { index: crlfIndex, length: 4 };
  }
  if (crlfIndex < 0 || lfIndex < crlfIndex) {
    return { index: lfIndex, length: 2 };
  }
  return { index: crlfIndex, length: 4 };
}

function mapNotificationSettings(data: RawNotificationSettings | null | undefined): NotificationSettingsStatus {
  return {
    pushPlusEnabled: Boolean(data?.pushplus_enabled ?? data?.pushPlusEnabled),
    pushPlusConfigured: Boolean(data?.pushplus_configured ?? data?.pushPlusConfigured),
    pushPlusTopicConfigured: Boolean(data?.pushplus_topic_configured ?? data?.pushPlusTopicConfigured),
  };
}

const STORAGE_MIGRATION_STATES: StorageMigrationState[] = [
  "preparing",
  "stopping",
  "copying",
  "rewriting",
  "verifying",
  "awaiting_restart",
  "cleanup_pending",
  "completed",
  "failed",
];

function mapStorageMigrationSource(value: unknown): StorageMigrationSnapshot["sources"][number] {
  const item = value && typeof value === "object" ? value as Record<string, unknown> : {};
  return {
    id: String(item.id || item.key || item.kind || ""),
    label: String(item.label || item.name || ""),
    path: String(item.path || item.source_path || item.sourcePath || ""),
    exists: Boolean(item.exists),
    sizeBytes: Number(item.sizeBytes ?? item.size_bytes ?? item.bytes ?? 0) || 0,
    fileCount: Number(item.fileCount ?? item.file_count ?? 0) || 0,
    ...(item.sizePending || item.size_pending ? { sizePending: true } : {}),
  };
}

function mapStorageMigrationSnapshot(value: unknown): StorageMigrationSnapshot {
  const data = value && typeof value === "object" ? value as Record<string, unknown> : {};
  const rawPhase = String(data.phase || "").trim() as StorageMigrationState;
  const rawState = String(data.state || data.status || rawPhase || (data.jobId || data.job_id ? "preparing" : "failed")) as StorageMigrationState;
  const state = STORAGE_MIGRATION_STATES.includes(rawState) ? rawState : "failed";
  const totalBytes = Number(data.totalBytes ?? data.total_bytes ?? 0) || 0;
  const completedBytes = Number(
    data.completedBytes
      ?? data.completed_bytes
      ?? data.progressBytes
      ?? data.progress_bytes
      ?? data.processedBytes
      ?? data.processed_bytes
      ?? 0,
  ) || 0;
  const totalFiles = Number(data.totalFiles ?? data.total_files ?? data.fileCount ?? data.file_count ?? 0) || 0;
  const completedFiles = Number(
    data.completedFiles
      ?? data.completed_files
      ?? data.processedFiles
      ?? data.processed_files
      ?? 0,
  ) || 0;
  const rawEta = data.etaSeconds ?? data.eta_seconds ?? data.eta;
  const progress = data.progress !== undefined
    ? Number(data.progress) || 0
    : totalBytes > 0
      ? completedBytes / totalBytes
      : totalFiles > 0
        ? completedFiles / totalFiles
        : undefined;
  return {
    state,
    ...(rawPhase && STORAGE_MIGRATION_STATES.includes(rawPhase) ? { phase: rawPhase } : { phase: state }),
    maintenance: Boolean(data.maintenance),
    available: data.available === undefined ? true : Boolean(data.available),
    ...(data.canMigrate !== undefined ? { canMigrate: Boolean(data.canMigrate) } : {}),
    currentRoot: String(data.currentRoot || data.current_root || ""),
    sources: Array.isArray(data.sources) ? data.sources.map(mapStorageMigrationSource) : [],
    totalBytes,
    ...(data.jobId || data.job_id ? { jobId: String(data.jobId || data.job_id) } : {}),
    ...(completedBytes > 0 || data.completedBytes !== undefined || data.completed_bytes !== undefined || data.progressBytes !== undefined || data.progress_bytes !== undefined
      ? { completedBytes: Math.max(0, completedBytes) }
      : {}),
    ...(totalFiles > 0 || data.totalFiles !== undefined || data.total_files !== undefined || data.fileCount !== undefined || data.file_count !== undefined
      ? { totalFiles: Math.max(0, totalFiles) }
      : {}),
    ...(completedFiles > 0 || data.completedFiles !== undefined || data.completed_files !== undefined || data.processedFiles !== undefined || data.processed_files !== undefined
      ? { completedFiles: Math.max(0, completedFiles) }
      : {}),
    ...(data.currentItem || data.current_item || data.currentPath || data.current_path
      ? { currentItem: String(data.currentItem || data.current_item || data.currentPath || data.current_path) }
      : {}),
    ...(data.speedBytesPerSecond !== undefined || data.speed_bytes_per_second !== undefined || data.speed !== undefined
      ? { speedBytesPerSecond: Number(data.speedBytesPerSecond ?? data.speed_bytes_per_second ?? data.speed) || 0 }
      : {}),
    ...(data.etaSeconds !== undefined || data.eta_seconds !== undefined || data.eta !== undefined
      ? { etaSeconds: rawEta === null ? null : Number(rawEta) || 0 }
      : {}),
    ...(data.sizePending || data.size_pending ? { sizePending: true } : {}),
    ...(Array.isArray(data.blockers) ? { blockers: data.blockers.map((item) => String(item)) } : {}),
    ...(Array.isArray(data.warnings) ? { warnings: data.warnings.map((item) => String(item)) } : {}),
    ...(data.planId || data.plan_id ? { planId: String(data.planId || data.plan_id) } : {}),
    ...(data.previewReady !== undefined || data.preview_ready !== undefined
      ? { previewReady: Boolean(data.previewReady ?? data.preview_ready) }
      : {}),
    ...(data.targetRoot || data.target_root ? { targetRoot: String(data.targetRoot || data.target_root) } : {}),
    ...(progress !== undefined ? { progress: Math.min(1, Math.max(0, progress > 1 ? progress / 100 : progress)) } : {}),
    ...(data.message ? { message: String(data.message) } : {}),
    ...(data.error ? { error: String(data.error) } : {}),
    ...(data.errorCode || data.error_code ? { errorCode: String(data.errorCode || data.error_code) } : {}),
    ...(data.recoveryMessage || data.recovery_message || data.recoveryHint || data.recovery_hint
      ? { recoveryMessage: String(data.recoveryMessage || data.recovery_message || data.recoveryHint || data.recovery_hint) }
      : {}),
    ...(data.restartRequired || data.restart_required ? { restartRequired: Boolean(data.restartRequired || data.restart_required) } : {}),
    ...(data.cleanupPending || data.cleanup_pending ? { cleanupPending: Boolean(data.cleanupPending || data.cleanup_pending) } : {}),
  };
}

function mapStorageMigrationPreview(value: unknown): StorageMigrationPreview {
  const snapshot = mapStorageMigrationSnapshot(value);
  const data = value && typeof value === "object" ? value as Record<string, unknown> : {};
  return {
    ...snapshot,
    planId: String(data.planId || data.plan_id || snapshot.planId || ""),
    targetRoot: String(data.targetRoot || data.target_root || snapshot.targetRoot || ""),
  };
}

function buildWebSocketUrl(path: string) {
  return buildWsUrl(path);
}

function isWebNotificationEvent(value: unknown): value is WebNotificationEvent {
  return Boolean(value && typeof value === "object" && typeof (value as { type?: unknown }).type === "string");
}

function isRetryableFetchNetworkError(error: unknown) {
  if (typeof error !== "object" || error === null) {
    return error instanceof TypeError;
  }
  const name = "name" in error ? String((error as { name?: unknown }).name || "") : "";
  return name !== "AbortError" && (error instanceof TypeError || name === "TypeError" || name === "NetworkError");
}

export class RealWebBotClient implements WebBotClient {
  private readonly chatSessionClients = new Map<string, WebBotClient>();
  // Only IDs acknowledged by a title-only catalog can use Bot-scoped controls.
  // A null entry records a pin-aware host, including across late catalog responses.
  private readonly legacyCliControlSessions = new Map<string, Set<string> | null>();
  private namedChat = false;

  private chatBasePath(botAlias: string): string {
    return `/api/bots/${encodeURIComponent(botAlias)}`;
  }

  async listChatSessions(botAlias: string): Promise<ChatSessionList> {
    const key = botAlias.trim().toLowerCase();
    const previousLegacyIds = this.legacyCliControlSessions.get(key);
    const catalog = await this.requestJson<{
      enabled: boolean;
      items: RawChatSession[];
      cli_options?: { cli_type: string; available: boolean }[];
    }>(`${this.chatBasePath(botAlias)}/sessions`, {}, async () => {
      // Older hosts serve their SPA for unknown GETs. Confirm access to this Bot before
      // letting the UI drop its saved named session and open the default chat.
      const overview = await this.getBotOverview(botAlias).catch((error: unknown) => {
        // A missing Bot is distinct from a missing catalog route to the caller.
        if (error instanceof WebApiClientError && error.status === 404) throw new Error(error.message, { cause: error });
        throw error;
      });
      if (overview.alias !== botAlias.trim().toLowerCase()) throw new Error("无法确认 Bot 的默认会话");
      return { enabled: false, items: [{ id: "main", title: MAIN_AGENT_TITLE }] };
    });
    if (typeof catalog?.enabled !== "boolean" || !Array.isArray(catalog.items)
      || (catalog.cli_options !== undefined && !Array.isArray(catalog.cli_options))) {
      throw new Error("服务返回了无效的 Agent 列表");
    }
    const result: ChatSessionList = {
      enabled: catalog.enabled,
      items: catalog.items.map(mapChatSession),
      ...(catalog.cli_options ? { cliOptions: catalog.cli_options.map((option) => ({
        cliType: sessionCliType(option?.cli_type),
        available: option.available === true,
      })) } : {}),
    };
    if (result.cliOptions !== undefined || result.items.some((item) => item.selectedCliType !== undefined || item.effectiveCliType !== undefined)) {
      this.legacyCliControlSessions.set(key, null);
    } else if (this.legacyCliControlSessions.get(key) !== null) {
      if (result.enabled) {
        const ids = new Set(result.items.map((item) => item.id));
        // A create or another listing may have confirmed more title-only IDs during this GET.
        const latest = this.legacyCliControlSessions.get(key);
        if (latest && latest !== previousLegacyIds) {
          for (const id of latest) if (!previousLegacyIds?.has(id)) ids.add(id);
        }
        this.legacyCliControlSessions.set(key, ids);
      } else {
        this.legacyCliControlSessions.delete(key);
      }
    }
    return result;
  }

  async createChatSession(botAlias: string, title: string, cliType?: CliType): Promise<ChatSessionSummary> {
    const raw = await this.requestJson<RawChatSession>(`${this.chatBasePath(botAlias)}/sessions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, cli_type: cliType }),
    });
    const item = mapChatSession(raw);
    const key = botAlias.trim().toLowerCase();
    if (cliType !== undefined || item.selectedCliType !== undefined || item.effectiveCliType !== undefined) {
      this.legacyCliControlSessions.set(key, null);
    } else {
      const ids = this.legacyCliControlSessions.get(key);
      if (ids) this.legacyCliControlSessions.set(key, new Set(ids).add(item.id));
    }
    if (cliType !== undefined && item.selectedCliType !== cliType) throw new Error("服务未确认所选的 AI 工具");
    return item;
  }

  async deleteChatSession(botAlias: string, sessionId: string): Promise<void> {
    await this.requestJson(`${this.chatBasePath(botAlias)}/sessions/${encodeURIComponent(sessionId)}`, { method: "DELETE" });
    this.chatSessionClients.delete(JSON.stringify([botAlias, sessionId]));
  }

  forChatSession(botAlias: string, sessionId: string): WebBotClient {
    return bindChatSession(this, this.chatSessionClients, botAlias, sessionId, () => {
      const basePath = `${this.chatBasePath(botAlias)}/sessions/${encodeURIComponent(sessionId)}`;
      const chat = Object.create(this) as this;
      chat.namedChat = true;
      chat.chatBasePath = () => basePath;
      return chat;
    }, () => this.legacyCliControlSessions.get(botAlias.trim().toLowerCase())?.has(sessionId) === true);
  }

  private token = "";
  private readonly uploadedChatImages = new UploadedChatImages();
  private notificationPresence: NotificationPresenceUpdate | null = null;
  private notificationPresenceSenders = new Set<(presence: NotificationPresenceUpdate) => void>();
  private chatSyncListeners = new Set<(event: ChatSyncEvent) => void>();
  // Open notification sockets whose host announced the `chat_sync` feature.
  private chatSyncSockets = new Set<WebSocket>();

  private emitChatSync(event: ChatSyncEvent) {
    this.chatSyncListeners.forEach((listener) => {
      try {
        listener(event);
      } catch {
        // One failing chat must not stop the others from syncing.
      }
    });
  }

  private setChatSyncSocket(socket: WebSocket, active: boolean) {
    const wasActive = this.chatSyncSockets.size > 0;
    if (active) {
      this.chatSyncSockets.add(socket);
    } else {
      this.chatSyncSockets.delete(socket);
    }
    const isActive = this.chatSyncSockets.size > 0;
    if (wasActive !== isActive) {
      this.emitChatSync({ type: "status", active: isActive });
    }
  }

  subscribeChatSync(listener: (event: ChatSyncEvent) => void): () => void {
    this.chatSyncListeners.add(listener);
    return () => {
      this.chatSyncListeners.delete(listener);
    };
  }

  isChatSyncActive(): boolean {
    return this.chatSyncSockets.size > 0;
  }

  private headers(extraHeaders: HeadersInit = {}) {
    return {
      ...extraHeaders,
      ...(this.token ? { Authorization: `Bearer ${this.token}` } : {}),
    };
  }

  private async requestJson<T>(path: string, init: RequestInit = {}, onAppShell?: () => Promise<T>): Promise<T> {
    const method = String(init.method || "GET").toUpperCase();
    const canRetry = method === "GET";
    const requestInit: RequestInit = {
      ...init,
      cache: "no-store",
      credentials: "same-origin",
      headers: this.headers(init.headers),
    };
    let response: Response | undefined;
    for (let attempt = 0; attempt < (canRetry ? 2 : 1); attempt += 1) {
      try {
        response = await fetch(withApiBase(path), requestInit);
        readHostClock(response.headers?.get?.("date"));
        break;
      } catch (error) {
        if (!canRetry || attempt !== 0 || !isRetryableFetchNetworkError(error)) {
          throw error;
        }
        await new Promise<void>((resolve) => {
          window.setTimeout(resolve, GET_NETWORK_RETRY_DELAY_MS);
        });
      }
    }
    if (!response) {
      throw new Error("请求失败");
    }
    const responseClone = typeof response.clone === "function" ? response.clone() : null;
    let payload: JsonEnvelope<T>;
    try {
      payload = (await response.json()) as JsonEnvelope<T>;
    } catch {
      const contentType = response.headers?.get?.("content-type") || "";
      let previewText = "";
      try {
        previewText = responseClone && typeof responseClone.text === "function"
          ? await responseClone.text()
          : "";
      } catch {
        previewText = "";
      }
      if (onAppShell && response.status === 200 && !response.redirected && isOrbitAppShell(contentType, previewText)) {
        return onAppShell();
      }
      throw nonJsonResponseError({ ok: response.ok, status: response.status, contentType, body: previewText });
    }
    if (!response.ok || !payload.ok) {
      throw new WebApiClientError(payload.error?.message || "请求失败", {
        status: response.status,
        code: payload.error?.code,
        data: mapApiErrorData(payload.error?.code, payload.error?.data),
      });
    }
    return payload.data;
  }

  /** fetch() cannot observe request-body progress, so multipart uploads use XMLHttpRequest. */
  private uploadMultipartFile<T>(
    path: string,
    file: File,
    fallbackMessage: string,
    onProgress?: (progress: FileUploadProgress) => void,
    signal?: AbortSignal,
  ): Promise<T> {
    return new Promise<T>((resolve, reject) => {
      if (signal?.aborted) {
        reject(createUploadAbortError());
        return;
      }
      const formData = new FormData();
      formData.append("file", file);
      const xhr = new XMLHttpRequest();
      let settled = false;
      function settle(complete: () => void) {
        if (settled) {
          return;
        }
        settled = true;
        signal?.removeEventListener("abort", handleAbort);
        complete();
      }
      function handleAbort() {
        settle(() => reject(createUploadAbortError()));
        xhr.abort();
      }

      xhr.open("POST", withApiBase(path));
      Object.entries(this.headers() as Record<string, string>).forEach(([name, value]) => {
        xhr.setRequestHeader(name, value);
      });
      xhr.upload.onprogress = (event) => {
        const total = event.lengthComputable && event.total > 0 ? event.total : file.size;
        if (!settled && total > 0) {
          emitFileUploadProgress(onProgress, event.loaded / total, file.size);
        }
      };
      xhr.upload.onload = () => {
        if (!settled) {
          emitFileUploadProgress(onProgress, 1, file.size);
        }
      };
      xhr.onload = () => settle(() => {
        try {
          resolve(parseUploadResponse<T>({
            status: xhr.status,
            body: xhr.responseText,
            contentType: xhr.getResponseHeader("content-type") || "",
          }, fallbackMessage));
        } catch (error) {
          reject(error);
        }
      });
      xhr.onerror = () => settle(() => reject(new Error(`${fallbackMessage}：网络连接中断`)));
      xhr.onabort = () => settle(() => reject(createUploadAbortError()));
      signal?.addEventListener("abort", handleAbort, { once: true });
      emitFileUploadProgress(onProgress, 0, file.size);
      xhr.send(formData);
    });
  }

  private async requestUpdateStatusStream(
    path: string,
    body: Record<string, unknown>,
    onProgress: (event: AppUpdateDownloadProgress) => void,
    fallbackMessage: string,
  ): Promise<AppUpdateStatus> {
    const response = await fetch(withApiBase(path), {
      method: "POST",
      credentials: "same-origin",
      headers: this.headers({
        "Content-Type": "application/json",
      }),
      body: JSON.stringify(body),
    });

    if (!response.ok || !response.body) {
      let message = fallbackMessage;
      try {
        const payload = (await response.json()) as JsonEnvelope<unknown>;
        message = payload.error?.message || message;
      } catch {
        // ignore parse failures
      }
      throw new Error(message);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let finalStatus: AppUpdateStatus | null = null;

    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        break;
      }
      buffer += decoder.decode(value, { stream: true });

      let separator = findSseSeparator(buffer);
      while (separator) {
        const block = buffer.slice(0, separator.index);
        buffer = buffer.slice(separator.index + separator.length);

        const event = parseSseBlock(block);
        if (!event) {
          separator = findSseSeparator(buffer);
          continue;
        }

        if (event.type === "progress") {
          onProgress(mapAppUpdateDownloadProgress(event));
        } else if (event.type === "log" && event.text) {
          onProgress({
            phase: "log",
            downloadedBytes: 0,
            message: event.text,
          });
        } else if (event.type === "done" && event.status) {
          finalStatus = mapAppUpdateStatus(event.status);
        } else if (event.type === "error") {
          throw new Error(event.message || fallbackMessage);
        }

        separator = findSseSeparator(buffer);
      }
    }

    if (!finalStatus) {
      throw new Error(`${fallbackMessage}，连接已中断`);
    }
    return finalStatus;
  }

  async getPublicHostInfo(): Promise<PublicHostInfo> {
    const response = await fetch(withApiBase("/api/health"), {
      cache: "no-store",
      credentials: "same-origin",
      headers: this.headers(),
    });
    if (!response.ok) {
      throw new Error("读取主机信息失败");
    }

    let payload: RawHealthResponse;
    try {
      payload = (await response.json()) as RawHealthResponse;
    } catch {
      throw new Error("主机信息响应无法解析");
    }

    return mapPublicHostInfo(payload.host_info);
  }

  async getNotificationSettings(): Promise<NotificationSettingsStatus> {
    const data = await this.requestJson<RawNotificationSettings>("/api/notifications/settings");
    return mapNotificationSettings(data);
  }

  async sendPushPlusTest(): Promise<NotificationTestResult> {
    const data = await this.requestJson<NotificationTestResult>("/api/notifications/pushplus/test", {
      method: "POST",
      headers: this.headers({ "Content-Type": "application/json" }),
    });
    return { sent: Boolean(data.sent) };
  }

  subscribeNotifications(
    onEvent: (event: WebNotificationEvent) => void,
    options: NotificationSubscriptionOptions = {},
  ): NotificationSubscription {
    const HEARTBEAT_INTERVAL_MS = 25000;
    const MAX_RECONNECT_DELAY_MS = 30000;
    let socket: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let heartbeatTimer: number | null = null;
    let closedByClient = false;
    let reconnectAttempt = 0;

    const clearReconnectTimer = () => {
      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }
    };

    const clearHeartbeatTimer = () => {
      if (heartbeatTimer !== null) {
        window.clearInterval(heartbeatTimer);
        heartbeatTimer = null;
      }
    };

    const sendJson = (payload: Record<string, unknown>) => {
      if (socket?.readyState !== WebSocket.OPEN) {
        return;
      }
      try {
        socket.send(JSON.stringify(payload));
      } catch {
        // Socket may close while the page is being hidden.
      }
    };

    const sendPresence = (presence: NotificationPresenceUpdate) => {
      this.notificationPresence = presence;
      sendJson({ type: "presence_update", ...presence });
    };

    const startHeartbeat = () => {
      clearHeartbeatTimer();
      heartbeatTimer = window.setInterval(() => {
        sendJson({ type: "heartbeat", sentAt: new Date().toISOString() });
      }, HEARTBEAT_INTERVAL_MS);
    };

    const notifyStatus = (status: NotificationSocketStatus) => {
      options.onStatus?.(status);
    };

    const scheduleReconnect = () => {
      if (closedByClient || reconnectTimer !== null) {
        return;
      }
      const delay = Math.min(1000 * (2 ** reconnectAttempt), MAX_RECONNECT_DELAY_MS);
      reconnectAttempt += 1;
      notifyStatus("reconnecting");
      reconnectTimer = window.setTimeout(() => {
        reconnectTimer = null;
        connect();
      }, delay);
    };

    const connect = () => {
      if (closedByClient) {
        return;
      }
      clearReconnectTimer();
      clearHeartbeatTimer();
      if (socket && socket.readyState !== WebSocket.CLOSED) {
        try {
          socket.close();
        } catch {
          // ignore close failures
        }
      }
      notifyStatus(reconnectAttempt === 0 ? "connecting" : "reconnecting");
      const currentSocket = new WebSocket(buildWebSocketUrl("/api/notifications/ws"));
      socket = currentSocket;
      socket.addEventListener("open", () => {
        reconnectAttempt = 0;
        notifyStatus("open");
        sendJson({ type: "hello", sentAt: new Date().toISOString() });
        if (this.notificationPresence) {
          sendPresence(this.notificationPresence);
        }
        startHeartbeat();
      });
      socket.addEventListener("message", (event) => {
        try {
          const payload = JSON.parse(event.data);
          if (payload?.type === "hello") {
            // Only a host that announces the feature pushes hints; others keep being polled.
            this.setChatSyncSocket(
              currentSocket,
              Array.isArray(payload.features) && payload.features.includes("chat_sync"),
            );
          } else if (payload?.type === "chat_sync") {
            this.emitChatSync({
              type: "change",
              botAlias: String(payload.botAlias || ""),
              agentId: String(payload.agentId || "main"),
              reason: String(payload.reason || ""),
            });
            return;
          }
          if (isWebNotificationEvent(payload)) {
            onEvent(payload);
          }
        } catch {
          return;
        }
      });
      socket.addEventListener("close", () => {
        this.setChatSyncSocket(currentSocket, false);
        clearHeartbeatTimer();
        if (closedByClient) {
          notifyStatus("closed");
          return;
        }
        scheduleReconnect();
      });
      socket.addEventListener("error", () => {
        notifyStatus("error");
      });
    };

    const trackedSendPresence = (presence: NotificationPresenceUpdate) => {
      sendPresence(presence);
    };

    this.notificationPresenceSenders.add(trackedSendPresence);
    connect();

    return {
      close: () => {
        closedByClient = true;
        clearReconnectTimer();
        clearHeartbeatTimer();
        this.notificationPresenceSenders.delete(trackedSendPresence);
        if (socket) {
          this.setChatSyncSocket(socket, false);
        }
        if (socket && socket.readyState !== WebSocket.CLOSED) {
          socket.close();
        } else {
          notifyStatus("closed");
        }
      },
      sendPresenceUpdate: trackedSendPresence,
    };
  }

  sendNotificationPresenceUpdate(presence: NotificationPresenceUpdate): void {
    this.notificationPresence = presence;
    this.notificationPresenceSenders.forEach((sendPresence) => sendPresence(presence));
  }

  async login(input: { username: string; password: string } | string): Promise<SessionState> {
    if (typeof input === "string") {
      return this.restoreSession(input);
    }
    const data = await this.requestJson<RawAuthSession>("/api/auth/login", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(input),
    });
    this.token = "";
    return mapSessionState(data);
  }

  async register(input: { username: string; password: string; registerCode: string }): Promise<SessionState> {
    const data = await this.requestJson<RawAuthSession>("/api/auth/register", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        username: input.username,
        password: input.password,
        register_code: input.registerCode,
      }),
    });
    this.token = "";
    return mapSessionState(data);
  }

  async loginGuest(): Promise<SessionState> {
    const data = await this.requestJson<RawAuthSession>("/api/auth/guest", {
      method: "POST",
    });
    this.token = "";
    return mapSessionState(data);
  }

  async restoreSession(token = ""): Promise<SessionState> {
    const legacyToken = token.trim();
    this.token = legacyToken;
    try {
      const data = await this.requestJson<RawAuthSession>("/api/auth/me");
      return {
        ...mapSessionState(data),
        token: "",
      };
    } finally {
      this.token = "";
    }
  }

  async logout(): Promise<void> {
    try {
      await this.requestJson("/api/auth/logout", {
        method: "POST",
      });
    } finally {
      this.token = "";
      this.uploadedChatImages.clear();
    }
  }

  /**
   * The theme list is a read-only set of packaged presets. When the caller already
   * holds it, send its digest so the server can answer with the account state only.
   */
  private async requestThemeLibrary(path: string, known?: ThemeLibrary, init?: RequestInit): Promise<ThemeLibrary> {
    const knownDigest = known?.themesDigest && Array.isArray(known.themes) && known.themes.length > 0
      ? known.themesDigest
      : "";
    const data = await this.requestJson<ThemeLibrary & { themesUnchanged?: boolean }>(
      knownDigest ? `${path}?themes_digest=${encodeURIComponent(knownDigest)}` : path,
      init,
    );
    if (Array.isArray(data?.themes)) {
      return data;
    }
    if (data?.themesUnchanged && known && data.themesDigest === knownDigest) {
      const { themesUnchanged: _themesUnchanged, ...library } = data;
      return { ...library, themes: known.themes };
    }
    if (knownDigest && (!init || String(init.method || "GET").toUpperCase() === "GET")) {
      return this.requestJson<ThemeLibrary>(path, init);
    }
    return data;
  }

  async listPublicUiThemes(known?: ThemeLibrary): Promise<ThemeLibrary> {
    return this.requestThemeLibrary("/api/public/ui/themes", known);
  }

  async listUiThemes(known?: ThemeLibrary): Promise<ThemeLibrary> {
    return this.requestThemeLibrary("/api/ui/themes", known);
  }

  async createUiTheme(input: ThemeCreateInput): Promise<ThemeLibrary> {
    return this.requestJson<ThemeLibrary>("/api/ui/themes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    });
  }

  async importUiThemes(input: ThemeImportInput): Promise<ThemeLibrary> {
    return this.requestJson<ThemeLibrary>("/api/ui/themes/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    });
  }

  async uploadThemeAsset(file: File): Promise<ThemeIllustrationAsset> {
    const form = new FormData();
    form.append("file", file, file.name);
    return this.requestJson<ThemeIllustrationAsset>("/api/ui/theme-assets", {
      method: "POST",
      body: form,
    });
  }

  async updateUiTheme(id: string, input: ThemeUpdateInput): Promise<ThemeLibrary> {
    return this.requestJson<ThemeLibrary>(`/api/ui/themes/${encodeURIComponent(id)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    });
  }

  async deleteUiTheme(id: string, expectedRevision: number): Promise<ThemeLibrary> {
    return this.requestJson<ThemeLibrary>(`/api/ui/themes/${encodeURIComponent(id)}`, {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ expectedRevision }),
    });
  }

  async selectUiTheme(id: string, expectedRevision: number, known?: ThemeLibrary): Promise<ThemeLibrary> {
    return this.requestThemeLibrary("/api/ui/theme-selection", known, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ themeId: id, expectedRevision }),
    });
  }

  async setCurrentBot(alias: string): Promise<void> {
    await this.requestJson<Record<string, unknown>>("/api/auth/current-bot", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ alias }),
    });
  }

  async getChatReadState(): Promise<ChatReadState> {
    return mapChatReadState(await this.requestJson<Record<string, unknown>>("/api/chat/read-state", {}, async () => {
      // An older host serves its page here; the browser then keeps the read state itself.
      throw new WebApiClientError("当前主机不支持跨设备同步未读状态", { status: 404, code: "chat_read_state_unsupported" });
    }));
  }

  async markChatRead(reads: Record<string, string>): Promise<ChatReadState> {
    return mapChatReadState(await this.requestJson<Record<string, unknown>>("/api/chat/read-state", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ reads }),
    }));
  }

  async listAnnouncements(): Promise<AnnouncementListResult> {
    const data = await this.requestJson<RawAnnouncementListResult>("/api/announcements");
    return mapAnnouncementList(data);
  }

  async markAnnouncementsSeen(latestId: string): Promise<AnnouncementListResult> {
    const data = await this.requestJson<RawAnnouncementListResult>("/api/announcements/seen", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ latest_id: latestId }),
    });
    return mapAnnouncementList(data);
  }

  async upsertAnnouncement(input: CreateAnnouncementInput): Promise<AnnouncementItem> {
    const data = await this.requestJson<RawAnnouncementItem>("/api/admin/announcements", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(mapAnnouncementInput(input)),
    });
    return mapAnnouncementItem(data);
  }

  async deleteAnnouncement(id: string): Promise<{ deleted: boolean }> {
    const data = await this.requestJson<{ deleted?: boolean }>(`/api/admin/announcements/${encodeURIComponent(id)}`, {
      method: "DELETE",
    });
    return { deleted: Boolean(data.deleted) };
  }

  async listScheduledTasks(): Promise<ScheduledTaskListResult> {
    return mapScheduledTaskList(await this.requestJson<unknown>("/api/admin/schedules"));
  }

  async createScheduledTask(input: ScheduledTaskInput): Promise<ScheduledTask> {
    const data = await this.requestJson<unknown>("/api/admin/schedules", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(serializeScheduledTaskInput(input)),
    });
    return mapScheduledTask(data);
  }

  async updateScheduledTask(id: string, input: ScheduledTaskPatchInput): Promise<ScheduledTask> {
    const { revision, ...fields } = input;
    const data = await this.requestJson<unknown>(`/api/admin/schedules/${encodeURIComponent(id)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...serializeScheduledTaskInput(fields), revision }),
    });
    return mapScheduledTask(data);
  }

  async deleteScheduledTask(id: string): Promise<{ deleted: boolean; id: string }> {
    const data = await this.requestJson<{ deleted?: boolean; id?: string }>(`/api/admin/schedules/${encodeURIComponent(id)}`, {
      method: "DELETE",
    });
    return { deleted: Boolean(data.deleted), id: String(data.id || id) };
  }

  async runScheduledTaskNow(id: string): Promise<ScheduledTaskRun> {
    const data = await this.requestJson<{ run?: unknown }>(`/api/admin/schedules/${encodeURIComponent(id)}/run`, {
      method: "POST",
    });
    return mapScheduledTaskRun(data.run);
  }

  async listScheduledTaskRuns(id: string, limit = 20): Promise<ScheduledTaskRun[]> {
    const params = new URLSearchParams({ limit: String(limit) });
    const data = await this.requestJson<{ items?: unknown[] }>(
      `/api/admin/schedules/${encodeURIComponent(id)}/runs?${params.toString()}`,
    );
    return Array.isArray(data.items) ? data.items.map((item) => mapScheduledTaskRun(item)) : [];
  }

  async cancelScheduledTaskRun(id: string, runId: string): Promise<ScheduledTaskRun> {
    const data = await this.requestJson<{ run?: unknown }>(
      `/api/admin/schedules/${encodeURIComponent(id)}/runs/${encodeURIComponent(runId)}/cancel`,
      { method: "POST" },
    );
    return mapScheduledTaskRun(data.run);
  }

  async listRegisterCodes(): Promise<RegisterCodeItem[]> {
    const data = await this.requestJson<{ items: RawRegisterCodeItem[] }>("/api/admin/register-codes");
    return Array.isArray(data.items) ? data.items.map((item) => mapRegisterCodeItem(item)) : [];
  }

  async createRegisterCode(input: { maxUses: number; grant: RegisterCodeGrant }): Promise<RegisterCodeCreateResult> {
    const data = await this.requestJson<RawRegisterCodeCreateResult>("/api/admin/register-codes", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ max_uses: input.maxUses, grant: toRawRegisterCodeGrant(input.grant) }),
    });
    return mapRegisterCodeCreateResult(data);
  }

  async updateRegisterCode(
    codeId: string,
    input: { maxUsesDelta?: number; disabled?: boolean; grant?: RegisterCodeGrant },
  ): Promise<RegisterCodeItem> {
    const data = await this.requestJson<RawRegisterCodeItem>(`/api/admin/register-codes/${encodeURIComponent(codeId)}`, {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        ...(typeof input.maxUsesDelta === "number" ? { max_uses_delta: input.maxUsesDelta } : {}),
        ...(typeof input.disabled === "boolean" ? { disabled: input.disabled } : {}),
        ...(input.grant ? { grant: toRawRegisterCodeGrant(input.grant) } : {}),
      }),
    });
    return mapRegisterCodeItem(data);
  }

  async deleteRegisterCode(codeId: string): Promise<void> {
    await this.requestJson(`/api/admin/register-codes/${encodeURIComponent(codeId)}`, {
      method: "DELETE",
    });
  }

  async listAdminUsers(): Promise<AdminUser[]> {
    const data = await this.requestJson<{ items: RawAdminUser[] }>("/api/admin/users");
    return Array.isArray(data.items) ? data.items.map((item) => mapAdminUser(item)) : [];
  }

  async updateUser(accountId: string, input: AdminUserUpdateInput): Promise<AdminUser> {
    const data = await this.requestJson<RawAdminUser>(`/api/admin/users/${encodeURIComponent(accountId)}`, {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        ...(typeof input.disabled === "boolean" ? { disabled: input.disabled } : {}),
        ...(Array.isArray(input.capabilities) ? { capabilities: input.capabilities } : {}),
        ...(input.role ? { role: input.role } : {}),
      }),
    });
    return mapAdminUser(data);
  }

  async updateUserBotPermissions(accountId: string, allowedBots: string[]): Promise<UserBotPermissions> {
    const data = await this.requestJson<{ account_id?: string; allowed_bots?: string[] }>(
      `/api/admin/users/${encodeURIComponent(accountId)}/permissions`,
      {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          allowed_bots: allowedBots,
        }),
      },
    );
    return mapUserBotPermissions(data);
  }

  async getChatTranslationConfig(): Promise<ChatTranslationConfig> {
    return mapChatTranslationConfig(await this.requestJson<RawChatTranslationConfig>("/api/admin/chat-translation/config"));
  }

  async updateChatTranslationConfig(input: ChatTranslationConfigInput): Promise<ChatTranslationConfig> {
    return mapChatTranslationConfig(await this.requestJson<RawChatTranslationConfig>("/api/admin/chat-translation/config", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    }));
  }

  async getBotChatTranslationConfig(botAlias: string): Promise<BotChatTranslationConfig> {
    return this.requestJson<BotChatTranslationConfig>(`/api/bots/${encodeURIComponent(botAlias)}/chat-translation`);
  }

  async updateBotChatTranslationConfig(botAlias: string, enabled: boolean): Promise<BotChatTranslationConfig> {
    return this.requestJson<BotChatTranslationConfig>(`/api/bots/${encodeURIComponent(botAlias)}/chat-translation`, {
      method: "PATCH", body: JSON.stringify({ enabled }),
    });
  }

  async getInlineCompletionConfig(): Promise<InlineCompletionConfig> {
    const data = await this.requestJson<RawInlineCompletionConfig>("/api/admin/inline-completion/config");
    return mapInlineCompletionConfig(data);
  }

  async updateInlineCompletionConfig(input: InlineCompletionConfigInput): Promise<InlineCompletionConfig> {
    const data = await this.requestJson<RawInlineCompletionConfig>("/api/admin/inline-completion/config", {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(mapInlineCompletionConfigInput(input)),
    });
    return mapInlineCompletionConfig(data);
  }

  async getInlineCompletionRuntimeConfig(botAlias: string): Promise<InlineCompletionConfig> {
    const data = await this.requestJson<RawInlineCompletionConfig>(
      `/api/bots/${encodeURIComponent(botAlias)}/workspace/inline-completion/config`,
    );
    return mapInlineCompletionConfig(data);
  }

  async requestInlineCompletion(
    botAlias: string,
    input: InlineCompletionRequest,
    signal?: AbortSignal,
  ): Promise<InlineCompletionResult> {
    return this.requestJson<InlineCompletionResult>(
      `/api/bots/${encodeURIComponent(botAlias)}/workspace/inline-completion`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(input),
        signal,
      },
    );
  }

  async getLanguageServerCatalog(
    botAlias: string,
    provider?: LanguageServerProviderId,
  ): Promise<LanguageServerCatalog> {
    const query = provider
      ? `?provider=${encodeURIComponent(provider)}&prewarm=1`
      : "";
    return mapLanguageServerCatalog(await this.requestJson<RawLanguageServerCatalog>(
      `/api/bots/${encodeURIComponent(botAlias)}/workspace/language-servers${query}`,
    ));
  }

  async restartLanguageServer(
    botAlias: string,
    provider: LanguageServerProviderId,
  ): Promise<LanguageServerRestartResult> {
    const result = await this.requestJson<RawLanguageServerRestartResult>(
      `/api/bots/${encodeURIComponent(botAlias)}/workspace/language-servers/${encodeURIComponent(provider)}/restart`,
      {
        method: "POST",
      },
    );
    return mapLanguageServerRestartResult(result, provider);
  }

  async refreshLanguageServerCatalog(): Promise<LanguageServerCatalog> {
    return mapLanguageServerCatalog(await this.requestJson<RawLanguageServerCatalog>("/api/admin/language-servers/redetect", {
      method: "POST",
    }));
  }

  async installLanguageServer(
    provider: LanguageServerProviderId,
    options: LanguageServerInstallOptions = {},
  ): Promise<LanguageServerCatalog> {
    const action = options.update ? "update" : "install";
    const result = await this.requestJson<RawLanguageServerInstallResult>(
      `/api/admin/language-servers/${encodeURIComponent(provider)}/${action}`,
      {
        method: "POST",
      },
    );
    return mapLanguageServerCatalog(result.catalog || result);
  }

  async getEnvConfig(): Promise<EnvConfigSnapshot> {
    const data = await this.requestJson<RawEnvConfigSnapshot>("/api/admin/env");
    return mapEnvConfigSnapshot(data);
  }

  async getStorageMigrationSnapshot(): Promise<StorageMigrationSnapshot> {
    return mapStorageMigrationSnapshot(await this.requestJson("/api/admin/storage"));
  }

  async previewStorageMigration(targetRoot: string): Promise<StorageMigrationPreview> {
    const preview = mapStorageMigrationPreview(await this.requestJson("/api/admin/storage/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ targetRoot }),
    }));
    return {
      ...preview,
      targetRoot: preview.targetRoot || targetRoot.trim(),
    };
  }

  async startStorageMigration(planId: string, confirmStopAllAgents: boolean): Promise<StorageMigrationStatus> {
    return mapStorageMigrationSnapshot(await this.requestJson("/api/admin/storage/migrate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ planId, confirmStopAllAgents }),
    }));
  }

  async retryStorageMigrationCleanup(): Promise<StorageMigrationStatus> {
    return mapStorageMigrationSnapshot(await this.requestJson("/api/admin/storage/cleanup/retry", {
      method: "POST",
    }));
  }

  async previewEnvConfig(input: EnvConfigPatchInput): Promise<EnvConfigPatchResult> {
    const data = await this.requestJson<RawEnvConfigPatchResult>("/api/admin/env/reload-preview", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(mapEnvPatchInput(input)),
    });
    return mapEnvPatchResult(data);
  }

  async updateEnvConfig(input: EnvConfigPatchInput): Promise<EnvConfigPatchResult> {
    const data = await this.requestJson<RawEnvConfigPatchResult>("/api/admin/env", {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(mapEnvPatchInput(input)),
    });
    return mapEnvPatchResult(data);
  }

  async reloadEnvConfig(keys?: string[]): Promise<EnvConfigPatchResult> {
    const data = await this.requestJson<RawEnvConfigPatchResult>("/api/admin/env/reload", {
      method: "POST",
      ...(keys
        ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify({ keys }) }
        : {}),
    });
    return mapEnvPatchResult(data);
  }

  async reloadSystemEnvConfig(): Promise<EnvConfigPatchResult> {
    const data = await this.requestJson<RawEnvConfigPatchResult>("/api/admin/env/reload-system", {
      method: "POST",
    });
    return mapEnvPatchResult(data);
  }

  async getWeixinStatus(): Promise<WeixinGatewayStatus> {
    return mapWeixinStatus(await this.requestJson<RawWeixinStatus>("/api/admin/weixin/status"));
  }

  async startWeixinSetup(): Promise<WeixinSetup> {
    return mapWeixinSetup(await this.requestJson<RawWeixinSetup>("/api/admin/weixin/setup", { method: "POST" }));
  }

  async getWeixinSetup(setupId: string): Promise<WeixinSetup> {
    return mapWeixinSetup(await this.requestJson<RawWeixinSetup>(`/api/admin/weixin/setup/${encodeURIComponent(setupId)}`));
  }

  async cancelWeixinSetup(setupId: string): Promise<WeixinSetup> {
    return mapWeixinSetup(await this.requestJson<RawWeixinSetup>(`/api/admin/weixin/setup/${encodeURIComponent(setupId)}`, { method: "DELETE" }));
  }

  async getCliErrorStats(filters: CliErrorStatsFilters = {}): Promise<CliErrorStatsResult> {
    const params = new URLSearchParams();
    if (filters.hours) params.set("hours", String(filters.hours));
    if (filters.alias) params.set("alias", filters.alias);
    if (filters.cliType) params.set("cli_type", filters.cliType);
    if (filters.category) params.set("category", filters.category);
    if (filters.limit) params.set("limit", String(filters.limit));
    const query = params.toString();
    const data = await this.requestJson<RawCliErrorStatsResult>(`/api/admin/cli-errors${query ? `?${query}` : ""}`);
    return mapCliErrorStatsResult(data);
  }

  async getTranslationErrorStats(filters: { hours?: number; limit?: number } = {}): Promise<TranslationErrorStatsResult> {
    const params = new URLSearchParams();
    if (filters.hours) params.set("hours", String(filters.hours));
    if (filters.limit) params.set("limit", String(filters.limit));
    const query = params.toString();
    const data = await this.requestJson<RawTranslationErrorStatsResult>(`/api/admin/translation-errors${query ? `?${query}` : ""}`);
    return mapTranslationErrorStatsResult(data);
  }

  async getCodexUsageConfig(): Promise<CodexUsageConfig> {
    const data = await this.requestJson<RawCodexUsageConfig>("/api/admin/codex-usage/config");
    return mapCodexUsageConfig(data);
  }

  async updateCodexUsageConfig(input: { enabled: boolean }): Promise<CodexUsageConfig> {
    const data = await this.requestJson<RawCodexUsageConfig>("/api/admin/codex-usage/config", {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ enabled: input.enabled }),
    });
    return mapCodexUsageConfig(data);
  }

  async getCodexUsageStats(queryInput: CodexUsageStatsQuery = {}): Promise<CodexUsageStats> {
    const params = new URLSearchParams();
    if (queryInput.startDate) params.set("start_date", queryInput.startDate);
    if (queryInput.endDate) params.set("end_date", queryInput.endDate);
    const query = params.toString();
    const data = await this.requestJson<RawCodexUsageStats>(
      `/api/admin/codex-usage/stats${query ? `?${query}` : ""}`,
    );
    return mapCodexUsageStats(data);
  }

  async getClaudeUsageConfig(): Promise<ClaudeUsageConfig> {
    const data = await this.requestJson<RawCodexUsageConfig>("/api/admin/claude-usage/config");
    return mapCodexUsageConfig(data);
  }

  async updateClaudeUsageConfig(input: { enabled: boolean }): Promise<ClaudeUsageConfig> {
    const data = await this.requestJson<RawCodexUsageConfig>("/api/admin/claude-usage/config", {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ enabled: input.enabled }),
    });
    return mapCodexUsageConfig(data);
  }

  async getClaudeUsageStats(queryInput: ClaudeUsageStatsQuery = {}): Promise<ClaudeUsageStats> {
    const params = new URLSearchParams();
    if (queryInput.startDate) params.set("start_date", queryInput.startDate);
    if (queryInput.endDate) params.set("end_date", queryInput.endDate);
    const query = params.toString();
    const data = await this.requestJson<RawCodexUsageStats>(
      `/api/admin/claude-usage/stats${query ? `?${query}` : ""}`,
    );
    return mapCodexUsageStats(data);
  }

  async exportUsageSamples(range: CodexUsageStatsRange): Promise<UsageSamplesExportResult> {
    const params = new URLSearchParams({ start_date: range.startDate, end_date: range.endDate });
    const data = await this.requestJson<RawUsageSamplesExport>(`/api/admin/usage-samples/export?${params}`);
    if (!data.document || typeof data.document !== "object") {
      throw new Error("服务返回的额度样本内容无效");
    }
    const filename = typeof data.filename === "string" && data.filename.trim()
      ? data.filename.trim()
      : "orbit-quota-samples.json";
    const blob = new Blob([JSON.stringify(data.document)], { type: "application/json" });
    const downloadUrl = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = downloadUrl;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(downloadUrl);
    return { filename, sampleCount: countValue(data.sample_count) };
  }

  async importUsageSamples(file: File): Promise<UsageSamplesImportResult> {
    if (file.size > MAX_USAGE_SAMPLES_IMPORT_BYTES) {
      throw new Error("额度样本文件超过 24 MB，无法导入");
    }
    const data = await this.requestJson<RawUsageSamplesImport>("/api/admin/usage-samples/import", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: await file.text(),
    });
    return mapUsageSamplesImport(data);
  }

  async deleteImportedUsageSamples(): Promise<{ deleted: number }> {
    const data = await this.requestJson<{ deleted?: unknown }>("/api/admin/usage-samples/imported", {
      method: "DELETE",
    });
    return { deleted: countValue(data.deleted) };
  }

  async getCostStatsConfig(): Promise<CostStatsConfig> {
    return mapCostStatsConfig(await this.requestJson<RawCostStatsConfig>("/api/admin/cost-stats/config"));
  }

  async updateCostStatsConfig(input: { provider: CostStatsProvider; enabled: boolean }): Promise<CostStatsConfig> {
    const data = await this.requestJson<RawCostStatsConfig>("/api/admin/cost-stats/config", {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ provider: input.provider, enabled: input.enabled }),
    });
    return mapCostStatsConfig(data);
  }

  async getCostStats(queryInput: CostStatsQuery = {}): Promise<CostStats> {
    const params = new URLSearchParams();
    if (queryInput.startDate) params.set("start_date", queryInput.startDate);
    if (queryInput.endDate) params.set("end_date", queryInput.endDate);
    if (queryInput.granularity && queryInput.granularity !== "auto") params.set("granularity", queryInput.granularity);
    const query = params.toString();
    return mapCostStats(await this.requestJson<RawCostStats>(`/api/admin/cost-stats/stats${query ? `?${query}` : ""}`));
  }

  async listBots(options?: { includeArchived?: boolean }): Promise<BotSummary[]> {
    const data = await this.requestJson<RawBotSummary[]>(options?.includeArchived ? "/api/admin/bots" : "/api/bots");
    return data.map((item) => mapBotSummary(item, Boolean(item.is_processing)));
  }

  async getActivity(): Promise<ActivitySnapshot | null> {
    // An older host serves its page here.
    const raw = await this.requestJson<RawActivitySnapshot | null>("/api/activity", {}, async () => null);
    return raw ? mapActivitySnapshot(raw) : null;
  }

  async listPlugins(refresh = false): Promise<PluginSummary[]> {
    const data = await this.requestJson<PluginSummary[]>(refresh ? "/api/plugins?refresh=1" : "/api/plugins");
    return Array.isArray(data) ? data : [];
  }

  async listInstallablePlugins(): Promise<InstallablePluginSummary[]> {
    const data = await this.requestJson<InstallablePluginSummary[]>("/api/plugins/installable");
    return Array.isArray(data) ? data : [];
  }

  async installPlugin(input: string | {
    pluginId?: string;
    sourcePath?: string;
    force?: boolean;
    allowDevSourcePath?: boolean;
  }): Promise<PluginSummary> {
    const body = typeof input === "string" ? { pluginId: input } : input;
    return this.requestJson<PluginSummary>("/api/plugins/install", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(body),
    });
  }

  async installPluginsFromPath(sourcePath: string, options: {
    force?: boolean;
    allowDevSourcePath?: boolean;
  } = {}): Promise<PluginInstallBatchResult> {
    return this.requestJson<PluginInstallBatchResult>("/api/plugins/install-directory", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        sourcePath,
        ...options,
      }),
    });
  }

  async uninstallPlugin(pluginId: string): Promise<void> {
    await this.requestJson(`/api/plugins/${encodeURIComponent(pluginId)}`, {
      method: "DELETE",
    });
  }

  async updatePlugin(pluginId: string, input: PluginUpdateInput): Promise<PluginSummary> {
    return this.requestJson<PluginSummary>(`/api/plugins/${encodeURIComponent(pluginId)}`, {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(input),
    });
  }

  async getPluginMarket(options: { refresh?: boolean } = {}): Promise<PluginMarketCatalog> {
    return this.requestJson<PluginMarketCatalog>(options.refresh ? "/api/plugin-market?refresh=1" : "/api/plugin-market");
  }

  async startPluginMarketOperation(items: PluginMarketInstallItem[]): Promise<PluginMarketOperation> {
    return this.requestJson<PluginMarketOperation>("/api/plugin-market/operations", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ items }),
    });
  }

  async getPluginMarketOperation(operationId: string): Promise<PluginMarketOperation> {
    return this.requestJson<PluginMarketOperation>(`/api/plugin-market/operations/${encodeURIComponent(operationId)}`);
  }

  async getActivePluginMarketOperation(): Promise<PluginMarketOperation | null> {
    const data = await this.requestJson<PluginMarketOperation | null>("/api/plugin-market/operations/active");
    return data ?? null;
  }

  async uploadPluginMarketPackage(file: File): Promise<PluginMarketOperation> {
    const body = new FormData();
    body.append("file", file);
    return this.requestJson<PluginMarketOperation>(`/api/plugin-market/packages?size=${file.size}`, {
      method: "POST", body,
    });
  }

  async listAgents(botAlias: string): Promise<AgentListResult> {
    const data = await this.requestJson<{ items: RawAgentSummary[] }>(
      `/api/bots/${encodeURIComponent(botAlias)}/agents`,
    );
    return { items: (data.items || []).map(mapAgentSummary) };
  }

  async getClusterStatus(botAlias: string): Promise<ClusterStatus> {
    const data = await this.requestJson<unknown>(`/api/bots/${encodeURIComponent(botAlias)}/cluster/status`);
    return mapClusterStatus(data);
  }

  async getClusterTaskStatus(
    botAlias: string,
    runId: string,
    options?: { includeOutput?: boolean },
  ): Promise<ClusterTaskStatus> {
    const params = new URLSearchParams({ include_output: options?.includeOutput === false ? "0" : "1" });
    const data = await this.requestJson<unknown>(
      `/api/bots/${encodeURIComponent(botAlias)}/cluster/runs/${encodeURIComponent(runId)}/tasks?${params.toString()}`,
    );
    return mapClusterTaskStatus(data);
  }

  async prepareClusterSetup(botAlias: string): Promise<ClusterSetupPrepareResult> {
    const data = await this.requestJson<unknown>(`/api/admin/bots/${encodeURIComponent(botAlias)}/cluster/setup/prepare`, {
      method: "POST",
      headers: this.headers(),
    });
    return mapClusterSetupPrepare(data);
  }

  async updateClusterConfig(botAlias: string, input: ClusterConfigUpdateInput): Promise<ClusterConfigUpdateResult> {
    const data = await this.requestJson<{ cluster?: unknown; status?: unknown }>(
      `/api/admin/bots/${encodeURIComponent(botAlias)}/cluster/config`,
      {
        method: "POST",
        headers: this.headers({ "Content-Type": "application/json" }),
        body: JSON.stringify({ cluster: mapClusterConfigInput(input) }),
      },
    );
    return {
      cluster: mapBotClusterConfig(data.cluster),
      status: mapClusterStatus(data.status),
    };
  }

  async getBotOverview(botAlias: string, options: AgentScopedOptions = {}): Promise<BotOverview> {
    const params = new URLSearchParams();
    appendAgentParam(params, options.agentId);
    const suffix = params.toString() ? `?${params.toString()}` : "";
    const data = await this.requestJson<{
      bot: RawBotSummary;
      session: {
        cli_type?: string;
        working_dir: string;
        message_count: number;
        history_count: number;
        is_processing: boolean;
        endless_mode?: boolean;
        endless_attempt?: number;
        endless_group_id?: string;
        endless_retry_at_ms?: number;
        endlessMode?: boolean;
        endlessAttempt?: number;
        running_reply?: RawRunningReply | null;
        active_conversation_id?: string;
        activeConversationId?: string;
        session_epoch?: number;
        sessionEpoch?: number;
      };
      agents?: RawAgentSummary[];
      active_agent_id?: string;
      busy_agent_ids?: string[];
      active_cluster_run?: RawActiveClusterRun | null;
      voice?: CodexVoiceCapability;
      chat_queue?: RawChatQueueState | null;
    }>(`${this.chatBasePath(botAlias)}${suffix}`);

    const summary = mapBotSummary(data.bot, data.session.is_processing);
    if (this.namedChat) {
      if (data.session.cli_type !== undefined) summary.cliType = sessionCliType(data.session.cli_type);
      delete summary.cliPath;
    }
    const overview: BotOverview = {
      ...summary,
      voice: {
        enabled: !this.namedChat && summary.cliType !== "deepseek" && summary.cliType !== "opencode" && (data.voice ?? data.bot.voice)?.enabled === true,
        reason: this.namedChat || summary.cliType === "deepseek" || summary.cliType === "opencode" ? "unsupported_cli" : (data.voice ?? data.bot.voice)?.reason || "disabled",
      },
      workingDir: data.session.working_dir || summary.workingDir,
      messageCount: data.session.message_count,
      historyCount: data.session.history_count,
      isProcessing: data.session.is_processing,
      endlessMode: Boolean(data.session.endless_mode ?? data.session.endlessMode ?? false),
      endlessAttempt: Number(data.session.endless_attempt ?? data.session.endlessAttempt ?? 0),
      endlessGroupId: data.session.endless_group_id || "",
      endlessRetryAtMs: Number(data.session.endless_retry_at_ms || 0),
      runningReply: mapRunningReply(data.session.running_reply),
      activeConversationId: String(data.session.active_conversation_id ?? data.session.activeConversationId ?? ""),
      ...(Number.isFinite(Number(data.session.session_epoch ?? data.session.sessionEpoch))
        ? { sessionEpoch: Number(data.session.session_epoch ?? data.session.sessionEpoch) }
        : {}),
      agents: (data.agents || []).map(mapAgentSummary),
      activeClusterRun: mapActiveClusterRun(data.active_cluster_run),
      activeAgentId: String(data.active_agent_id || options.agentId || "main"),
      busyAgentIds: summary.busyAgentIds || [],
      busyAgentNames: summary.busyAgentNames || [],
      busyAgentCount: summary.busyAgentCount || 0,
      ...(data.chat_queue ? { chatQueue: mapChatQueueState(data.chat_queue) } : {}),
    };
    return overview;
  }

  connectCodexVoice(botAlias: string, options: CodexVoiceConnectionOptions): CodexVoiceConnection {
    const socket = new WebSocket(buildWsUrl(`/api/bots/${encodeURIComponent(botAlias)}/chat/voice`, {
      agent_id: options.agentId || "main",
      execution_mode: "cli",
      protocol_version: options.protocolVersion ?? 1,
      conversation_id: options.conversationId?.trim() || undefined,
      session_epoch: options.sessionEpoch,
      recovery_token: options.recoveryToken?.trim() || undefined,
      client_generation: options.clientGeneration?.trim() || undefined,
      thread_id: options.threadId?.trim() || undefined,
      codex_turn_id: options.codexTurnId?.trim() || undefined,
      tcb_turn_id: options.tcbTurnId?.trim() || undefined,
    }));
    let closed = false;
    let opened = false;
    let resolveReady!: () => void;
    let rejectReady!: (error: Error) => void;
    const ready = new Promise<void>((resolve, reject) => { resolveReady = resolve; rejectReady = reject; });
    const cleanup = () => {
      window.clearTimeout(timer);
      socket.removeEventListener("open", onOpen);
      socket.removeEventListener("message", onMessage);
      socket.removeEventListener("close", onClose);
      socket.removeEventListener("error", onError);
    };
    const close = () => {
      if (closed) return;
      closed = true;
      cleanup();
      if (!opened) rejectReady(new Error("语音控制连接已关闭"));
      socket.close();
    };
    const fail = () => {
      if (closed) return;
      close();
      options.onClose();
    };
    const onOpen = () => { opened = true; window.clearTimeout(timer); resolveReady(); };
    const onClose = () => fail();
    const onError = () => fail();
    const onMessage = (event: MessageEvent) => {
      let message: CodexVoiceMessage;
      try { message = JSON.parse(event.data); } catch { return; }
      if (message && ["voice.state", "voice.sdp", "voice.event", "voice.task", "voice.error", "error"].includes(message.type)) {
        options.onMessage(message);
      }
    };
    const timer = window.setTimeout(fail, 15000);
    socket.addEventListener("open", onOpen);
    socket.addEventListener("message", onMessage);
    socket.addEventListener("close", onClose);
    socket.addEventListener("error", onError);
    return {
      ready,
      send: (command) => {
        if (closed || socket.readyState !== WebSocket.OPEN) throw new Error("语音控制连接未打开");
        const operationId = typeof crypto?.randomUUID === "function"
          ? crypto.randomUUID()
          : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
        socket.send(JSON.stringify({ ...command, id: operationId }));
      },
      close,
    };
  }

  async listMessages(botAlias: string, options: AgentScopedOptions = {}): Promise<HistorySnapshotResult> {
    const params = new URLSearchParams();
    appendAgentParam(params, options.agentId);
    const suffix = params.toString() ? `?${params.toString()}` : "";
    const data = await this.requestJson<{
      items: RawHistoryItem[];
      current_revision?: number;
      revision?: number;
    }>(`${this.chatBasePath(botAlias)}/history${suffix}`);
    const revision = typeof data.current_revision === "number"
      ? data.current_revision
      : typeof data.revision === "number" ? data.revision : undefined;
    return {
      items: data.items.map((item, index) => mapChatMessage(item, index)),
      ...(revision !== undefined ? { revision } : {}),
    };
  }

  async enqueueChatMessage(botAlias: string, input: ChatQueueInput): Promise<ChatQueueState> {
    const data = await this.requestJson<{ chat_queue?: RawChatQueueState }>(`${this.chatBasePath(botAlias)}/chat/queue`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message: input.text,
        attachments: input.attachments.map((item) => ({
          id: item.id,
          filename: item.filename,
          saved_path: item.savedPath,
          size: item.size,
        })),
        ...(input.taskMode ? { task_mode: input.taskMode } : {}),
      }),
    });
    return mapChatQueueState(data.chat_queue);
  }

  async cancelQueuedChatMessage(botAlias: string, id?: string): Promise<ChatQueueCancelResult> {
    const query = id ? `?id=${encodeURIComponent(id)}` : "";
    const data = await this.requestJson<{ removed?: RawChatQueueMessage | null; chat_queue?: RawChatQueueState }>(
      `${this.chatBasePath(botAlias)}/chat/queue${query}`,
      { method: "DELETE" },
    );
    return { removed: mapChatQueueMessage(data.removed), chatQueue: mapChatQueueState(data.chat_queue) };
  }

  async retryQueuedChatMessage(botAlias: string, id?: string): Promise<ChatQueueState> {
    const data = await this.requestJson<{ chat_queue?: RawChatQueueState }>(`${this.chatBasePath(botAlias)}/chat/queue/retry`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(id ? { id } : {}),
    });
    return mapChatQueueState(data.chat_queue);
  }

  async steerMessage(
    botAlias: string,
    text: string,
    turnId: string,
    options?: ChatSendOptions,
  ): Promise<ChatMessage | SteerMessageResult> {
    const data = await this.requestJson<RawSteerChatResult>(
      `${this.chatBasePath(botAlias)}/chat/steer`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          message: text,
          turn_id: turnId,
          ...(options?.visibleText ? { visible_text: options.visibleText } : {}),
          ...(options?.agentId ? { agent_id: options.agentId } : {}),
          ...(options?.executionMode ? { execution_mode: options.executionMode } : {}),
          ...(options?.conversationId ? { conversation_id: options.conversationId } : {}),
          ...(typeof options?.sessionEpoch === "number" ? { session_epoch: options.sessionEpoch } : {}),
          ...(options?.codexTurnId ? { codex_turn_id: options.codexTurnId } : {}),
          ...(options?.requestId ? { request_id: options.requestId } : {}),
        }),
      },
    );
    const rawMessage = data.user_message || data.userMessage || data.user || data.message;
    const message = rawMessage && typeof rawMessage === "object" ? mapChatMessage(rawMessage, 0) : undefined;
    const responseTurnId = String(data.turn_id ?? data.turnId ?? "").trim();
    const status = String(data.status || "accepted").trim().toLowerCase() === "unknown" ? "unknown" : "accepted";
    if (!message && status !== "unknown") {
      throw new Error("转向消息响应无效");
    }
    const mappedMessage = message
      ? (responseTurnId && !message.turnId ? { ...message, turnId: responseTurnId } : message)
      : undefined;
    const result = {
      ...(mappedMessage || {}),
      status,
      ...(String(data.request_id ?? data.requestId ?? options?.requestId ?? "").trim()
        ? { requestId: String(data.request_id ?? data.requestId ?? options?.requestId).trim() }
        : {}),
      ...(responseTurnId ? { turnId: responseTurnId } : {}),
      ...(String(data.assistant_message_id ?? data.assistantMessageId ?? "").trim()
        ? { assistantMessageId: String(data.assistant_message_id ?? data.assistantMessageId).trim() }
        : {}),
      ...(String(data.user_message_id ?? data.userMessageId ?? message?.id ?? "").trim()
        ? { userMessageId: String(data.user_message_id ?? data.userMessageId ?? message?.id).trim() }
        : {}),
      ...(String(data.conversation_id ?? data.conversationId ?? options?.conversationId ?? "").trim()
        ? { conversationId: String(data.conversation_id ?? data.conversationId ?? options?.conversationId).trim() }
        : {}),
      ...(mappedMessage ? { message: mappedMessage } : {}),
    };
    return result as ChatMessage | SteerMessageResult;
  }

  async listConversations(botAlias: string, query = "", options: AgentScopedOptions = {}): Promise<ConversationListResult> {
    const params = new URLSearchParams({ limit: "80" });
    if (query.trim()) {
      params.set("q", query.trim());
    }
    appendAgentParam(params, options.agentId);
    const data = await this.requestJson<{ items: RawConversationSummary[]; active_conversation_id: string }>(
      `${this.chatBasePath(botAlias)}/conversations?${params.toString()}`,
    );
    const activeConversationId = String(data.active_conversation_id || "");
    return {
      items: data.items.map(mapConversationSummary).map((item) => ({
        ...item,
        active: activeConversationId ? item.id === activeConversationId : item.active,
      })),
      activeConversationId,
    };
  }

  async searchConversations(
    botAlias: string,
    query: string,
    options: ConversationSearchOptions = {},
  ): Promise<ConversationSearchResult> {
    const trimmed = query.trim();
    if (!trimmed) {
      return { query: "", items: [] };
    }
    const params = new URLSearchParams({
      q: trimmed,
      limit: String(options.limit ?? 50),
    });
    if (options.sessionId && options.sessionId.trim()) {
      params.set("session_id", options.sessionId.trim());
    }
    const data = await this.requestJson<{
      query?: string;
      items?: Array<Record<string, unknown>>;
    }>(`/api/bots/${encodeURIComponent(botAlias)}/conversations/search?${params.toString()}`);
    const items: ConversationSearchHit[] = (Array.isArray(data.items) ? data.items : []).map((raw) => {
      const roleValue = String(raw.role || "").trim();
      const role: ConversationSearchHit["role"] = roleValue === "user" || roleValue === "assistant" ? roleValue : "";
      const sourceValue = String(raw.match_source || "").trim();
      const matchSource: ConversationSearchMatchSource = (
        sourceValue === "translation" || sourceValue === "title" ? sourceValue : "content"
      );
      return {
        sessionId: String(raw.session_id || "main"),
        sessionTitle: String(raw.session_title || "主 Agent"),
        agentId: String(raw.agent_id || "main"),
        conversationId: String(raw.conversation_id || ""),
        conversationTitle: String(raw.conversation_title || ""),
        conversationActive: Boolean(raw.conversation_active),
        pinned: Boolean(raw.pinned),
        messageId: String(raw.message_id || ""),
        turnId: String(raw.turn_id || ""),
        role,
        matchSource,
        titleMatched: Boolean(raw.title_matched),
        snippet: String(raw.snippet || ""),
        conversationMatchCount: Math.max(1, Number(raw.conversation_match_count || 1)),
        createdAt: String(raw.created_at || ""),
        updatedAt: String(raw.updated_at || ""),
      };
    });
    return {
      query: String(data.query ?? trimmed),
      items,
    };
  }

  async createConversation(botAlias: string, title = "", options: AgentScopedOptions = {}): Promise<ConversationSelectResult> {
    const data = await this.requestJson<{ conversation: RawConversationSummary; messages: RawHistoryItem[] }>(
      `${this.chatBasePath(botAlias)}/conversations`,
      {
        method: "POST",
        headers: this.headers({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          title,
          ...scopedRequestBody(options),
        }),
      },
    );
    return {
      conversation: mapConversationSummary(data.conversation),
      messages: data.messages.map((item, index) => mapChatMessage(item, index)),
    };
  }

  async executePlan(botAlias: string, input: PlanExecuteInput): Promise<PlanExecuteResult> {
    const data = await this.requestJson<RawPlanExecuteResult>(
      `${this.chatBasePath(botAlias)}/plans/execute`,
      {
        method: "POST",
        headers: this.headers({
          "Content-Type": "application/json",
        }),
        body: JSON.stringify({
          content: input.content,
          ...(input.title ? { title: input.title } : {}),
          ...(input.agentId ? { agent_id: input.agentId } : {}),
          ...(input.executionMode ? { execution_mode: input.executionMode } : {}),
        }),
      },
    );
    return {
      planPath: String(data.plan_path || ""),
      conversation: mapConversationSummary(data.conversation),
      messages: (data.messages || []).map((item, index) => mapChatMessage(item, index)),
      executionMessage: String(data.execution_message || ""),
    };
  }

  async selectConversation(botAlias: string, conversationId: string, options: AgentScopedOptions = {}): Promise<ConversationSelectResult> {
    const data = await this.requestJson<{ conversation: RawConversationSummary; messages: RawHistoryItem[] }>(
      `${this.chatBasePath(botAlias)}/conversations/${encodeURIComponent(conversationId)}/select`,
      {
        method: "POST",
        headers: this.headers({ "Content-Type": "application/json" }),
        body: JSON.stringify(scopedRequestBody(options)),
      },
    );
    return {
      conversation: mapConversationSummary(data.conversation),
      messages: data.messages.map((item, index) => mapChatMessage(item, index)),
    };
  }

  async exportConversation(botAlias: string, conversationId: string, options: AgentScopedOptions = {}): Promise<ConversationExport> {
    const params = new URLSearchParams();
    appendAgentParam(params, options.agentId);
    const suffix = params.toString() ? `?${params.toString()}` : "";
    const data = await this.requestJson<{
      conversation?: { id?: string; title?: string; created_at?: string; updated_at?: string };
      items?: RawHistoryItem[];
    }>(`${this.chatBasePath(botAlias)}/conversations/${encodeURIComponent(conversationId)}/export${suffix}`);
    return {
      conversation: {
        id: String(data.conversation?.id || conversationId),
        title: String(data.conversation?.title || ""),
        createdAt: String(data.conversation?.created_at || ""),
        updatedAt: String(data.conversation?.updated_at || ""),
      },
      items: (data.items || []).map((item, index) => mapChatMessage(item, index)),
    };
  }

  async listFavoriteAnswers(botAlias: string, query = "", options: AgentScopedOptions = {}): Promise<FavoriteAnswerListResult> {
    const params = new URLSearchParams();
    if (query.trim()) {
      params.set("q", query.trim());
    }
    appendAgentParam(params, options.agentId);
    const suffix = params.toString() ? `?${params.toString()}` : "";
    const data = await this.requestJson<{ items?: RawFavoriteAnswerItem[]; execution_mode?: string; executionMode?: string }>(
      `${this.chatBasePath(botAlias)}/favorites${suffix}`,
    );
    return {
      items: (data.items || []).map(mapFavoriteAnswerItem),
      executionMode: normalizeFavoriteExecutionMode(data.execution_mode ?? data.executionMode ?? options.executionMode),
    };
  }

  async favoriteAnswer(botAlias: string, input: FavoriteAnswerInput, options: AgentScopedOptions = {}): Promise<FavoriteAnswerItem> {
    const data = await this.requestJson<{ item: RawFavoriteAnswerItem }>(
      `${this.chatBasePath(botAlias)}/favorites`,
      {
        method: "POST",
        headers: this.headers({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          conversation_id: input.conversationId,
          message_id: input.messageId,
          message_key: input.messageKey,
          ...(input.turnId ? { turn_id: input.turnId } : {}),
          ...(input.title ? { title: input.title } : {}),
          ...(input.preview ? { preview: input.preview } : {}),
          ...(input.answerText ? { answer_text: input.answerText } : {}),
          ...scopedRequestBody(options),
        }),
      },
    );
    return mapFavoriteAnswerItem(data.item);
  }

  async deleteFavoriteAnswer(botAlias: string, favoriteId: string, options: AgentScopedOptions = {}): Promise<{ deleted: boolean; favoriteId: string }> {
    const params = new URLSearchParams();
    appendAgentParam(params, options.agentId);
    const suffix = params.toString() ? `?${params.toString()}` : "";
    const data = await this.requestJson<{ deleted?: boolean; favorite_id?: string; favoriteId?: string }>(
      `${this.chatBasePath(botAlias)}/favorites/${encodeURIComponent(favoriteId)}${suffix}`,
      {
        method: "DELETE",
        headers: this.headers(),
      },
    );
    return {
      deleted: Boolean(data.deleted),
      favoriteId: String(data.favorite_id ?? data.favoriteId ?? favoriteId),
    };
  }

  async deleteConversation(
    botAlias: string,
    conversationId: string,
    options: AgentScopedOptions & { deleteNativeSession?: boolean } = {},
  ): Promise<ConversationDeleteResult> {
    const params = new URLSearchParams();
    appendAgentParam(params, options.agentId);
    if (options.deleteNativeSession) {
      params.set("delete_native_session", "true");
    }
    const suffix = params.toString() ? `?${params.toString()}` : "";
    const data = await this.requestJson<RawConversationDeleteResult>(
      `${this.chatBasePath(botAlias)}/conversations/${encodeURIComponent(conversationId)}${suffix}`,
      {
        method: "DELETE",
        headers: this.headers(),
      },
    );
    return {
      deletedConversationId: String(data.deleted_conversation_id || ""),
      deletedFavoriteCount: Number(data.deleted_favorite_count || 0),
      activeConversationId: String(data.active_conversation_id || ""),
      nativeSessionCleared: Boolean(data.native_session_cleared),
      items: (data.items || []).map(mapConversationSummary),
      ...(Array.isArray(data.messages) ? { messages: data.messages.map((item, index) => mapChatMessage(item, index)) } : {}),
    };
  }

  async archiveConversation(
    botAlias: string,
    conversationId: string,
    options: AgentScopedOptions = {},
  ): Promise<ConversationArchiveResult> {
    const data = await this.requestJson<{
      archived_conversation_id?: string;
      active_conversation_id?: string;
      items?: RawConversationSummary[];
      messages?: RawHistoryItem[];
    }>(
      `${this.chatBasePath(botAlias)}/conversations/${encodeURIComponent(conversationId)}/archive`,
      {
        method: "POST",
        headers: this.headers(),
        body: JSON.stringify({
          ...scopedRequestBody(options),
          ...(options.executionMode ? { execution_mode: options.executionMode } : {}),
        }),
      },
    );
    return {
      archivedConversationId: String(data.archived_conversation_id || conversationId),
      activeConversationId: String(data.active_conversation_id || ""),
      items: (data.items || []).map(mapConversationSummary),
      ...(Array.isArray(data.messages) ? { messages: data.messages.map((item, index) => mapChatMessage(item, index)) } : {}),
    };
  }

  async deleteAllConversations(
    botAlias: string,
    options: AgentScopedOptions & { deleteNativeSession?: boolean } = {},
  ): Promise<ConversationBulkDeleteResult> {
    const params = new URLSearchParams();
    appendAgentParam(params, options.agentId);
    if (options.deleteNativeSession) {
      params.set("delete_native_session", "true");
    }
    const suffix = params.toString() ? `?${params.toString()}` : "";
    const data = await this.requestJson<RawConversationBulkDeleteResult>(
      `${this.chatBasePath(botAlias)}/conversations${suffix}`,
      {
        method: "DELETE",
        headers: this.headers(),
      },
    );
    return {
      deletedCount: Number(data.deleted_count || 0),
      deletedFavoriteCount: Number(data.deleted_favorite_count || 0),
      activeConversationId: String(data.active_conversation_id || ""),
      nativeSessionCleared: Boolean(data.native_session_cleared),
      items: (data.items || []).map(mapConversationSummary),
      messages: Array.isArray(data.messages) ? data.messages.map((item, index) => mapChatMessage(item, index)) : [],
    };
  }

  async listMessageDelta(botAlias: string, afterId: string, limit = 50, options: HistoryDeltaOptions = {}): Promise<HistoryDeltaResult> {
    const params = new URLSearchParams({
      after_id: afterId,
      limit: String(limit),
    });
    appendAgentParam(params, options.agentId);
    if (typeof options.revision === "number") {
      params.set("revision", String(options.revision));
    }
    if (options.cursor) {
      params.set("cursor", options.cursor);
    }
    const data = await this.requestJson<{
      items: RawHistoryItem[];
      deleted_ids?: string[];
      revision?: number;
      current_revision?: number;
      next_cursor?: string;
      has_more?: boolean;
      reset: boolean;
      reason?: string;
    }>(
      `${this.chatBasePath(botAlias)}/history/delta?${params.toString()}`,
    );
    return {
      items: data.items.map((item, index) => mapChatMessage(item, index)),
      deletedIds: Array.isArray(data.deleted_ids) ? data.deleted_ids.map(String) : [],
      revision: typeof data.current_revision === "number"
        ? data.current_revision
        : typeof data.revision === "number" ? data.revision : undefined,
      nextCursor: String(data.next_cursor || ""),
      hasMore: Boolean(data.has_more),
      reset: Boolean(data.reset),
      reason: String(data.reason || ""),
    };
  }

  async getMessageTrace(botAlias: string, messageId: string, options: ChatTraceRequestOptions = {}): Promise<ChatTraceDetails> {
    const params = new URLSearchParams();
    appendAgentParam(params, options.agentId);
    if (!options.fullPayload) {
      // Large summaries and payloads arrive as previews; getMessageTraceEvent reads one in full.
      params.set("payload", "compact");
    }
    const suffix = params.toString() ? `?${params.toString()}` : "";
    const data = await this.requestJson<RawChatTraceDetails>(
      `${this.chatBasePath(botAlias)}/history/${encodeURIComponent(messageId)}/trace${suffix}`,
    );
    return mapChatTraceDetails(data);
  }

  async getMessageTraceEvent(
    botAlias: string,
    messageId: string,
    ref: ChatTraceEventRef,
    options: AgentScopedOptions = {},
  ): Promise<ChatTraceEvent | null> {
    const params = new URLSearchParams();
    appendAgentParam(params, options.agentId);
    if (ref.id) {
      params.set("id", ref.id);
    }
    if (ref.kind && ref.callId) {
      params.set("kind", ref.kind);
      params.set("call_id", ref.callId);
    }
    const data = await this.requestJson<{ event?: RawChatTraceEvent }>(
      `${this.chatBasePath(botAlias)}/history/${encodeURIComponent(messageId)}/trace/event?${params.toString()}`,
    );
    return mapTraceEvent(data.event);
  }

  async sendMessage(
    botAlias: string,
    text: string,
    onChunk: (chunk: string) => void,
    onStatus?: (status: ChatStatusUpdate) => void,
    onTrace?: (trace: ChatTraceEvent) => void,
    options?: ChatSendOptions,
    onEndlessError?: (message: ChatMessage, attempt: number, nextDelayMs?: number, retryAtMs?: number) => void,
    onEndlessContinue?: (attempt: number) => void,
  ): Promise<ChatMessage> {
    const streamUrl = `${this.chatBasePath(botAlias)}/chat/stream`;
    const response = await fetch(withApiBase(streamUrl), {
      method: "POST",
      credentials: "same-origin",
      signal: options?.signal,
      headers: this.headers({
        "Content-Type": "application/json",
      }),
      body: JSON.stringify({
        message: text,
        stream_protocol_version: 2,
        // Trace events carry capped previews; expanded entries read the full event on demand.
        trace_payload: "compact",
        ...(options?.taskMode ? { task_mode: options.taskMode } : {}),
        ...(options?.taskPayload ? { task_payload: options.taskPayload } : {}),
        ...(options?.visibleText ? { visible_text: options.visibleText } : {}),
        ...(options?.agentId ? { agent_id: options.agentId } : {}),
        ...(options?.executionMode ? { execution_mode: options.executionMode } : {}),
        ...(options?.endlessMode ? { endless_mode: true } : {}),
        ...(options?.endlessGroupId ? { endless_group_id: options.endlessGroupId } : {}),
        ...(options?.endlessParentMessageId ? { endless_parent_message_id: options.endlessParentMessageId } : {}),
        ...(options?.skipInputTranslation ? { skip_input_translation: true } : {}),
      }),
    });

    if (!response.ok || !response.body) {
      let apiError: JsonEnvelope<unknown>["error"];
      try {
        const payload = (await response.json()) as JsonEnvelope<unknown>;
        apiError = payload.error;
      } catch {
        // ignore parse failures
      }
      throw new WebApiClientError(apiError?.message || "发送消息失败", {
        status: response.status,
        code: apiError?.code,
        data: mapApiErrorData(apiError?.code, apiError?.data),
      });
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let streamedText = "";
    let finalText = "";
    let finalElapsedSeconds: number | undefined;
    let finalMessage: ChatMessage | null = null;
    let streamTurnId = "";
    let streamAssistantMessageId = "";
    let streamedTrace: ChatTraceEvent[] = [];
    let streamedContextUsage: ChatMessageContextUsage | undefined;
    let streamFinished = false;
    let terminalSeen = false;
    const seenStreamSequences = new Set<number>();

    const captureStreamBinding = (event: StreamEvent) => {
      const turnIdValue = event.turn_id ?? event.turnId;
      const assistantMessageIdValue = event.assistant_message_id ?? event.assistantMessageId;
      const turnId = typeof turnIdValue === "string" ? turnIdValue : "";
      const assistantMessageId = typeof assistantMessageIdValue === "string" ? assistantMessageIdValue : "";
      if (turnId) {
        streamTurnId = turnId;
      }
      if (assistantMessageId) {
        streamAssistantMessageId = assistantMessageId;
      }
      return { turnId, assistantMessageId };
    };

    // Returns the event to show (the added one, or the one it merged into), or null for a repeat.
    const appendStreamTrace = (traceEvent: ChatTraceEvent) => {
      const appended = appendChatTraceEvent(streamedTrace, traceEvent);
      if (appended) {
        streamedTrace = appended.trace;
        return appended.changed ? appended.event : null;
      }
      const previousTrace = streamedTrace;
      const mergedTrace = mergeChatTraceEvents([streamedTrace, [traceEvent]]) || [];
      streamedTrace = mergedTrace;
      const maxLength = Math.max(previousTrace.length, mergedTrace.length);
      for (let index = 0; index < maxLength; index += 1) {
        const previous = previousTrace[index];
        const next = mergedTrace[index];
        if (!previous || !next || !traceEventsEquivalent(previous, next)) {
          return next || traceEvent;
        }
      }
      return null;
    };

    while (!streamFinished) {
      const { value, done } = await reader.read();
      if (done) {
        buffer += decoder.decode();
        if (!buffer.trim()) {
          break;
        }
        buffer += "\n\n";
      } else {
        buffer += decoder.decode(value, { stream: true });
      }

      let separator = findSseSeparator(buffer);
      while (separator) {
        const block = buffer.slice(0, separator.index);
        buffer = buffer.slice(separator.index + separator.length);

        const event = parseSseBlock(block);
        if (!event) {
          separator = findSseSeparator(buffer);
          continue;
        }

        if (typeof event.sequence === "number" && event.sequence > 0) {
          if (seenStreamSequences.has(event.sequence)) {
            separator = findSseSeparator(buffer);
            continue;
          }
          seenStreamSequences.add(event.sequence);
        }

        const { turnId, assistantMessageId } = captureStreamBinding(event);
        if (event.type === "endless_error") {
          const message = normalizeResolvedFinalMessage({
            ...mapChatMessage(event.message as RawHistoryItem, 0, "error"),
            text: event.output || event.message?.content || "",
            state: "error",
          });
          const receivedAtMs = Date.now();
          const declaredDelayMs = typeof event.next_delay_ms === "number" && Number.isFinite(event.next_delay_ms)
            ? Math.max(0, event.next_delay_ms)
            : 0;
          const serverRetryAtMs = typeof event.retry_at_ms === "number" && Number.isFinite(event.retry_at_ms)
            ? Math.max(0, event.retry_at_ms)
            : undefined;
          const nextDelayMs = serverRetryAtMs && serverRetryAtMs > receivedAtMs
            ? serverRetryAtMs - receivedAtMs
            : declaredDelayMs;
          const retryAtMs = serverRetryAtMs;
          onEndlessError?.(message, Number(event.attempt || 0), nextDelayMs, retryAtMs);
          separator = findSseSeparator(buffer);
          continue;
        }
        if (event.type === "endless_continue") {
          onEndlessContinue?.(Number(event.attempt || 0));
          separator = findSseSeparator(buffer);
          continue;
        }

        if (event.type === "delta" && event.text) {
          streamedText += event.text;
          onChunk(event.text);
        } else if (event.type === "snapshot") {
          streamedText = typeof event.text === "string" ? event.text : "";
          onStatus?.({
            elapsedSeconds: event.elapsed_seconds,
            previewText: streamedText,
            replaceText: streamedText,
          });
        } else if (event.type === "meta") {
          const clusterRunId = typeof event.cluster_run_id === "string" ? event.cluster_run_id : "";
          const translationUpdate = mapUserTranslationUpdate(event);
          if (clusterRunId || turnId || assistantMessageId || Object.keys(translationUpdate).length) {
            onStatus?.({
              ...translationUpdate,
              ...(clusterRunId ? { clusterRunId } : {}),
              ...(turnId ? { turnId } : {}),
              ...(assistantMessageId ? { assistantMessageId } : {}),
            });
          }
        } else if (event.type === "status") {
          if (typeof event.elapsed_seconds === "number") {
            finalElapsedSeconds = event.elapsed_seconds;
          }
          const contextUsage = mapContextUsage(event.context_usage);
          if (contextUsage) {
            streamedContextUsage = contextUsage;
          }
          const statusUpdate: ChatStatusUpdate = {
            ...mapUserTranslationUpdate(event),
            elapsedSeconds: event.elapsed_seconds,
            previewText: event.preview_text,
            replaceText: event.replace_text,
            ...(turnId ? { turnId } : {}),
            ...(assistantMessageId ? { assistantMessageId } : {}),
          };
          if (contextUsage) {
            statusUpdate.contextUsage = contextUsage;
          }
          onStatus?.(statusUpdate);
        } else if (event.type === "trace") {
          const traceEvent = mapTraceEvent(event.event);
          if (traceEvent) {
            const acceptedTrace = appendStreamTrace(traceEvent);
            if (acceptedTrace) {
              onTrace?.(acceptedTrace);
            }
          }
        } else if (event.type === "done") {
          if (event.message) {
            finalMessage = mapChatMessage(event.message, 0);
            finalMessage.text = finalMessage.text || event.output || streamedText;
            finalMessage.meta = mergeMessageMeta(
              streamedContextUsage ? { contextUsage: streamedContextUsage } : undefined,
              finalMessage.meta,
              streamedTrace,
              { traceMode: "replace" },
            );
            finalText = finalMessage.text;
          } else {
            finalText = event.output || streamedText;
          }
          if (typeof event.elapsed_seconds === "number") {
            finalElapsedSeconds = event.elapsed_seconds;
          }
          terminalSeen = true;
          streamFinished = true;
          await reader.cancel().catch(() => undefined);
          break;
        } else if (event.type === "error") {
          throw new WebApiClientError(event.message || "流式响应失败", { code: event.code });
        }

        separator = findSseSeparator(buffer);
      }

      if (done) {
        break;
      }
    }

    if (!terminalSeen) {
      const meta = mergeMessageMeta(
        streamedContextUsage ? { contextUsage: streamedContextUsage } : undefined,
        undefined,
        streamedTrace,
      );
      const partialMessage: ChatMessage = {
        id: streamAssistantMessageId || `assistant-${Date.now()}`,
        ...(streamTurnId ? { turnId: streamTurnId } : {}),
        role: "assistant",
        text: streamedText || finalText,
        createdAt: new Date().toISOString(),
        state: "streaming",
        ...(typeof finalElapsedSeconds === "number"
          ? { elapsedSeconds: finalElapsedSeconds }
          : {}),
        ...(meta ? { meta } : {}),
      };
      throw new ChatStreamIncompleteError({
        partialMessage,
        turnId: streamTurnId,
        assistantMessageId: streamAssistantMessageId,
      });
    }

    if (finalMessage) {
      return normalizeResolvedFinalMessage({
        ...finalMessage,
        ...(!finalMessage.turnId && streamTurnId ? { turnId: streamTurnId } : {}),
        elapsedSeconds: finalMessage.elapsedSeconds ?? finalElapsedSeconds,
        meta: finalMessage.meta,
      });
    }

    const messageText = finalText || streamedText;
    const meta = mergeMessageMeta(
      streamedContextUsage ? { contextUsage: streamedContextUsage } : undefined,
      undefined,
      streamedTrace,
    );
    return {
      id: streamAssistantMessageId || `assistant-${Date.now()}`,
      ...(streamTurnId ? { turnId: streamTurnId } : {}),
      role: "assistant",
      text: messageText,
      createdAt: new Date().toISOString(),
      state: "done",
      ...(typeof finalElapsedSeconds === "number" ? { elapsedSeconds: finalElapsedSeconds } : {}),
      ...(meta ? { meta } : {}),
    };
  }

  async getDebugProfile(botAlias: string): Promise<DebugProfile | null> {
    const data = await this.requestJson<Record<string, unknown> | null>(`/api/bots/${encodeURIComponent(botAlias)}/debug/profile`);
    if (!data) {
      return null;
    }
    const rawSourceMaps = data.sourceMaps || data.source_maps;
    const target = data.target && typeof data.target === "object" ? data.target as Record<string, unknown> : {};
    const prepare = data.prepare && typeof data.prepare === "object" ? data.prepare as Record<string, unknown> : {};
    const launchSchema = mapDebugLaunchSchema(data.launchSchema || data.launch_schema);
    const capabilities = data.capabilities && typeof data.capabilities === "object"
      ? data.capabilities as DebugCapabilityMap
      : {};
    const remoteConfig = data.remote && typeof data.remote === "object" ? data.remote as Record<string, unknown> : undefined;
    const ui = data.ui && typeof data.ui === "object" ? data.ui as Record<string, unknown> : {};
    return {
      specVersion: Number(data.specVersion || data.spec_version || 0) || undefined,
      providerId: String(data.providerId || data.provider_id || "cpp-gdb"),
      providerLabel: String(data.providerLabel || data.provider_label || "C++ GDB"),
      language: String(data.language || ""),
      configName: String(data.configName || data.config_name || ""),
      workspace: String(data.workspace || ""),
      target,
      prepare,
      capabilities,
      ui,
      launchSchema,
      launchDefaults: data.launchDefaults && typeof data.launchDefaults === "object" ? data.launchDefaults as Record<string, unknown> : {},
      providerConfig: data.providerConfig && typeof data.providerConfig === "object" ? data.providerConfig as Record<string, unknown> : {},
      program: String(data.program || target.program || ""),
      cwd: String(data.cwd || target.cwd || ""),
      miDebuggerPath: String(data.mi_debugger_path || data.miDebuggerPath || ""),
      compileCommands: String(data.compile_commands || data.compileCommands || ""),
      prepareCommand: String(data.prepare_command || data.prepareCommand || prepare.command || ""),
      stopAtEntry: Boolean(data.stop_at_entry ?? data.stopAtEntry ?? ui.stopAtEntry ?? true),
      setupCommands: Array.isArray(data.setup_commands) ? data.setup_commands.map((item) => String(item)) : [],
      remoteHost: String(data.remote_host || data.remoteHost || remoteConfig?.host || ""),
      remoteUser: String(data.remote_user || data.remoteUser || remoteConfig?.user || ""),
      remoteDir: String(data.remote_dir || data.remoteDir || remoteConfig?.dir || ""),
      remotePort: Number(data.remote_port || data.remotePort || remoteConfig?.port || 0),
      remote: remoteConfig,
      gdb: data.gdb && typeof data.gdb === "object" ? data.gdb as Record<string, unknown> : undefined,
      sourceMaps: Array.isArray(rawSourceMaps)
        ? rawSourceMaps
          .filter((item): item is Record<string, unknown> => Boolean(item) && typeof item === "object")
          .map((item) => ({ remote: String(item.remote || ""), local: String(item.local || "") }))
        : [],
    };
  }

  async getDebugState(botAlias: string): Promise<DebugState> {
    const data = await this.requestJson<Record<string, unknown>>(`/api/bots/${encodeURIComponent(botAlias)}/debug/state`);
    return mapDebugState(data);
  }

  async getTerminalSession(ownerId: string): Promise<PersistentTerminalSnapshot> {
    const params = new URLSearchParams({ owner_id: ownerId });
    const data = await this.requestJson<RawPersistentTerminalSnapshot>(`/api/terminal/session?${params.toString()}`);
    return mapPersistentTerminalSnapshot(data);
  }

  async connectRemote(input: import("./types").RemoteConnectionInput, botAlias?: string): Promise<import("./types").RemoteWorkspace> {
    const path = botAlias ? `/api/bots/${encodeURIComponent(botAlias)}/remote/connect` : "/api/remote/connections";
    const data = await this.requestJson<import("./remoteWorkspace").RawRemoteWorkspace>(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(remoteConnectionBody(input, Boolean(botAlias))),
    });
    return mapRemoteWorkspace(data);
  }

  async retryAnswerTranslation(botAlias: string, messageId: string, options: AgentScopedOptions = {}): Promise<ChatTranslation> {
    const params = new URLSearchParams();
    appendAgentParam(params, options.agentId);
    const suffix = params.toString() ? `?${params.toString()}` : "";
    return this.requestJson<ChatTranslation>(
      `${this.chatBasePath(botAlias)}/history/${encodeURIComponent(messageId)}/translation/retry${suffix}`,
      { method: "POST", headers: this.headers() },
    );
  }

  async getRemoteCredentialStatus(botAlias: string): Promise<{ passwordSaved: boolean }> {
    const data = await this.requestJson<{ password_saved: boolean }>(`/api/bots/${encodeURIComponent(botAlias)}/remote/credentials`);
    return { passwordSaved: data.password_saved === true };
  }

  async disconnectRemote(botAlias: string): Promise<void> {
    await this.requestJson(`/api/bots/${encodeURIComponent(botAlias)}/remote/disconnect`, { method: "POST" });
  }

  async listRemoteDirectories(connectionId: string, path: string): Promise<DirectoryListing> {
    const query = new URLSearchParams({ path });
    const data = await this.requestJson<{ working_dir: string; entries: RawFileEntry[] }>(
      `/api/remote/connections/${encodeURIComponent(connectionId)}/directories?${query}`,
    );
    return { workingDir: data.working_dir, entries: data.entries.map(mapFileEntry) };
  }

  async createTerminalSession(ownerId: string, cwd: string, shell = "auto", botAlias?: string): Promise<PersistentTerminalSnapshot> {
    const data = await this.requestJson<RawPersistentTerminalSnapshot>("/api/terminal/session/create", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        owner_id: ownerId,
        cwd,
        shell,
        ...(botAlias ? { bot_alias: botAlias } : {}),
      }),
    });
    return mapPersistentTerminalSnapshot(data);
  }

  async rebuildTerminalSession(ownerId: string, cwd: string, shell = "auto"): Promise<PersistentTerminalSnapshot> {
    return this.createTerminalSession(ownerId, cwd, shell);
  }

  async closeTerminalSession(ownerId: string): Promise<PersistentTerminalSnapshot> {
    const data = await this.requestJson<RawPersistentTerminalSnapshot>("/api/terminal/session/close", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        owner_id: ownerId,
      }),
    });
    return mapPersistentTerminalSnapshot(data);
  }

  async getTerminalActionsConfig(botAlias: string): Promise<TerminalActionsConfig> {
    return mapTerminalActionsConfig(await this.requestJson<unknown>(
      `/api/bots/${encodeURIComponent(botAlias)}/terminal-actions/config`,
      { method: "GET" },
    ));
  }

  async saveTerminalActionsConfig(
    botAlias: string,
    config: TerminalActionsEditableConfig,
    expectedMtimeNs: string,
  ): Promise<TerminalActionsConfig> {
    return mapTerminalActionsConfig(await this.requestJson<unknown>(
      `/api/bots/${encodeURIComponent(botAlias)}/terminal-actions/config`,
      {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ config, expectedMtimeNs }),
      },
    ));
  }

  async runTerminalAction(
    botAlias: string,
    actionId: string,
    input: TerminalActionRunInput,
  ): Promise<TerminalActionRunResult> {
    const data = await this.requestJson<RawTerminalActionRunResult>(
      `/api/bots/${encodeURIComponent(botAlias)}/terminal-actions/${encodeURIComponent(actionId)}/run`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(input),
      },
    );
    return mapTerminalActionRunResult(data);
  }

  async getCurrentPath(botAlias: string): Promise<string> {
    const data = await this.requestJson<{ working_dir: string }>(`/api/bots/${encodeURIComponent(botAlias)}/pwd`);
    return data.working_dir;
  }

  async listFiles(botAlias: string, path?: string, options?: DirectoryListingOptions): Promise<DirectoryListing> {
    const params = new URLSearchParams();
    if (path && path.trim()) {
      params.set("path", path.trim());
    }
    if (options?.includeChildCounts) {
      params.set("include_child_counts", "1");
    }
    const query = params.toString();
    const suffix = query ? `?${query}` : "";
    const data = await this.requestJson<{
      working_dir: string;
      entries: RawFileEntry[];
      is_virtual_root?: boolean;
      supports_workspace_file_base?: boolean;
    }>(`/api/bots/${encodeURIComponent(botAlias)}/ls${suffix}`);
    return {
      workingDir: data.working_dir,
      entries: data.entries.map(mapFileEntry),
      ...(data.supports_workspace_file_base === true ? { supportsWorkspaceFileBase: true } : {}),
      ...(data.is_virtual_root ? { isVirtualRoot: true } : {}),
    };
  }

  async openBotWorkdir(botAlias: string): Promise<BotWorkdirOpenResult> {
    return this.requestJson<BotWorkdirOpenResult>(`/api/bots/${encodeURIComponent(botAlias)}/files/open-workdir`, {
      method: "POST",
    });
  }

  async revealFileTreePath(botAlias: string, path: string): Promise<FileTreeRevealResult> {
    const data = await this.requestJson<{
      root_path: string;
      highlight_path: string;
      expanded_paths?: string[];
      branches: Record<string, RawFileEntry[]>;
    }>(`/api/bots/${encodeURIComponent(botAlias)}/files/reveal`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ path }),
    });
    return {
      rootPath: data.root_path,
      highlightPath: data.highlight_path,
      expandedPaths: Array.isArray(data.expanded_paths) ? data.expanded_paths.map((item) => String(item)) : [],
      branches: Object.fromEntries(
        Object.entries(data.branches || {}).map(([branchPath, entries]) => [
          branchPath,
          entries.map(mapFileEntry),
        ]),
      ),
    };
  }

  async changeDirectory(botAlias: string, path: string): Promise<string> {
    const data = await this.requestJson<{ working_dir: string }>(`/api/bots/${encodeURIComponent(botAlias)}/cd`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ path }),
    });
    return data.working_dir;
  }

  async createDirectory(botAlias: string, name: string, parentPath?: string): Promise<void> {
    await this.requestJson(`/api/bots/${encodeURIComponent(botAlias)}/files/mkdir`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        name,
        ...(parentPath ? { parent_path: parentPath } : {}),
      }),
    });
  }

  async createWorkdirDirectory(botAlias: string, parentPath: string, name: string): Promise<void> {
    await this.requestJson(`/api/bots/${encodeURIComponent(botAlias)}/workdir/mkdir`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        parent_path: parentPath,
        name,
      }),
    });
  }

  async deletePath(botAlias: string, path: string, options: FileDeleteOptions = {}): Promise<void> {
    await this.requestJson(`/api/bots/${encodeURIComponent(botAlias)}/files/delete`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ path, ...(options.confirmReadonly ? { confirm_readonly: true } : {}) }),
    });
  }

  async resolveFileOpenTarget(botAlias: string, path: string): Promise<FileOpenTarget> {
    return this.requestJson<FileOpenTarget>(`/api/bots/${encodeURIComponent(botAlias)}/plugins/resolve-file-target`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ path }),
    });
  }

  async createHtmlPreview(botAlias: string, filename: string, options: AgentScopedOptions & FileReadOptions = {}): Promise<HtmlPreviewSession> {
    const params = new URLSearchParams();
    appendAgentParam(params, options.agentId);
    appendFileLocation(params, options);
    const query = params.size ? `?${params}` : "";
    const data = await this.requestJson<{ session_id: string; entry_url: string; entry_path: string; expires_at: string }>(
      `/api/bots/${encodeURIComponent(botAlias)}/files/html-preview${query}`,
      { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ filename }) },
    );
    // The server already supplies the deployment prefix; do not run this through the API URL builder.
    const entryUrl = new URL(data.entry_url, window.location.origin);
    if (entryUrl.origin !== window.location.origin) throw new Error("预览地址必须属于当前站点");
    return { sessionId: data.session_id, entryUrl: entryUrl.href, entryPath: data.entry_path, expiresAt: data.expires_at };
  }

  async closeHtmlPreview(botAlias: string, sessionId: string, options: AgentScopedOptions = {}): Promise<void> {
    const params = new URLSearchParams();
    appendAgentParam(params, options.agentId);
    const query = params.size ? `?${params}` : "";
    await this.requestJson(`/api/bots/${encodeURIComponent(botAlias)}/files/html-preview/${encodeURIComponent(sessionId)}${query}`, { method: "DELETE" });
  }

  async readFile(botAlias: string, filename: string, options: FileReadOptions = {}): Promise<FileReadResult> {
    const params = new URLSearchParams({
      filename,
      mode: "head",
      lines: "80",
    });
    appendFileLocation(params, options);
    const data = await this.requestJson<RawFileReadResult>(`/api/bots/${encodeURIComponent(botAlias)}/files/read?${params.toString()}`);
    const result: FileReadResult = {
      content: data.content || "",
      mode: data.mode || "head",
      workingDir: data.working_dir || "",
      fileSizeBytes: data.file_size_bytes,
      isFullContent: data.is_full_content,
      lastModifiedNs: typeof data.last_modified_ns === "undefined" ? undefined : String(data.last_modified_ns),
      encoding: data.encoding,
    };
    if (data.preview_kind) {
      result.previewKind = data.preview_kind;
    }
    if (data.content_type) {
      result.contentType = data.content_type;
    }
    if (data.content_base64) {
      result.contentBase64 = data.content_base64;
    }
    return result;
  }

  async readFileFull(botAlias: string, filename: string, options: FileReadOptions = {}): Promise<FileReadResult> {
    const params = new URLSearchParams({
      filename,
      mode: "cat",
      lines: "0",
    });
    appendFileLocation(params, options);
    const data = await this.requestJson<RawFileReadResult>(`/api/bots/${encodeURIComponent(botAlias)}/files/read?${params.toString()}`);
    const result: FileReadResult = {
      content: data.content || "",
      mode: data.mode || "cat",
      workingDir: data.working_dir || "",
      fileSizeBytes: data.file_size_bytes,
      isFullContent: data.is_full_content ?? true,
      lastModifiedNs: typeof data.last_modified_ns === "undefined" ? undefined : String(data.last_modified_ns),
      encoding: data.encoding,
    };
    if (data.preview_kind) {
      result.previewKind = data.preview_kind;
    }
    if (data.content_type) {
      result.contentType = data.content_type;
    }
    if (data.content_base64) {
      result.contentBase64 = data.content_base64;
    }
    return result;
  }

  async readExternalSource(botAlias: string, sourceId: string): Promise<ExternalSourceReadResult> {
    const normalizedSourceId = String(sourceId || "").trim();
    if (!normalizedSourceId) {
      throw new Error("外部源码令牌为空");
    }
    const data = await this.requestJson<RawExternalSourceReadResult>(
      `/api/bots/${encodeURIComponent(botAlias)}/workspace/external-sources/${encodeURIComponent(normalizedSourceId)}`,
    );
    const sourceIdValue = String(data.source_id || data.sourceId || normalizedSourceId).trim();
    const displayPath = String(data.display_path || data.displayPath || data.path || "外部源码").trim() || "外部源码";
    return {
      sourceId: sourceIdValue,
      displayPath,
      content: typeof data.content === "string" ? data.content : "",
      ...(data.encoding ? { encoding: data.encoding } : {}),
      ...(data.language_id || data.languageId ? { languageId: data.language_id || data.languageId } : {}),
      ...(typeof data.last_modified_ns !== "undefined" || typeof data.lastModifiedNs !== "undefined"
        ? { lastModifiedNs: String(data.last_modified_ns ?? data.lastModifiedNs) }
        : {}),
      ...(typeof data.file_size_bytes === "number" || typeof data.fileSizeBytes === "number"
        ? { fileSizeBytes: Number(data.file_size_bytes ?? data.fileSizeBytes) }
        : {}),
      ...(data.uri ? { uri: data.uri } : {}),
      ...(data.scheme ? { scheme: data.scheme } : {}),
    };
  }

  async openPluginView(
    botAlias: string,
    pluginId: string,
    viewId: string,
    input: Record<string, unknown>,
    options: { isolatedSession?: boolean } = {},
  ): Promise<PluginRenderResult> {
    return this.requestJson<PluginRenderResult>(
      `/api/bots/${encodeURIComponent(botAlias)}/plugins/${encodeURIComponent(pluginId)}/views/${encodeURIComponent(viewId)}/open`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ input, ...(options.isolatedSession ? { isolated_session: true } : {}) }),
      },
    );
  }

  async queryPluginViewWindow(
    botAlias: string,
    pluginId: string,
    sessionId: string,
    request: PluginViewWindowRequest,
    signal?: AbortSignal,
  ): Promise<PluginViewWindowPayload> {
    return this.requestJson<PluginViewWindowPayload>(
      `/api/bots/${encodeURIComponent(botAlias)}/plugins/${encodeURIComponent(pluginId)}/sessions/${encodeURIComponent(sessionId)}/window`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(request),
        signal,
      },
    );
  }

  async disposePluginViewSession(botAlias: string, pluginId: string, sessionId: string): Promise<void> {
    await this.requestJson<{ disposed: boolean }>(
      `/api/bots/${encodeURIComponent(botAlias)}/plugins/${encodeURIComponent(pluginId)}/sessions/${encodeURIComponent(sessionId)}`,
      {
        method: "DELETE",
      },
    );
  }

  async invokePluginAction(
    botAlias: string,
    pluginId: string,
    input: PluginActionInvokeInput,
  ): Promise<PluginActionResult> {
    return this.requestJson<PluginActionResult>(
      `/api/bots/${encodeURIComponent(botAlias)}/plugins/${encodeURIComponent(pluginId)}/actions/invoke`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(input),
      },
    );
  }

  async installPluginRuntime(botAlias: string, pluginId: string): Promise<PluginRuntimeInstallResult> {
    return this.requestJson<PluginRuntimeInstallResult>(
      `/api/bots/${encodeURIComponent(botAlias)}/plugins/${encodeURIComponent(pluginId)}/runtime/install`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({}),
      },
    );
  }

  async getPluginArtifactBlob(botAlias: string, artifactId: string): Promise<Blob> {
    const response = await fetch(
      withApiBase(`/api/bots/${encodeURIComponent(botAlias)}/plugins/artifacts/${encodeURIComponent(artifactId)}`),
      {
        credentials: "same-origin",
        headers: this.headers(),
      },
    );
    if (!response.ok) {
      throw new Error("读取插件产物失败");
    }
    return response.blob();
  }

  async downloadPluginArtifact(botAlias: string, artifactId: string, filename: string): Promise<void> {
    const response = await fetch(
      withApiBase(`/api/bots/${encodeURIComponent(botAlias)}/plugins/artifacts/${encodeURIComponent(artifactId)}`),
      {
        credentials: "same-origin",
        headers: this.headers(),
      },
    );
    if (!response.ok) {
      throw new Error("下载插件产物失败");
    }
    const blob = await response.blob();
    const downloadUrl = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = downloadUrl;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(downloadUrl);
  }

  async writeFile(botAlias: string, path: string, content: string, expectedMtimeNs?: string, encoding?: string, options: FileReadOptions = {}): Promise<FileWriteResult> {
    const params = new URLSearchParams();
    appendFileLocation(params, options);
    const query = params.size ? `?${params}` : "";
    const data = await this.requestJson<RawFileWriteResult>(`/api/bots/${encodeURIComponent(botAlias)}/files/write${query}`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        path,
        content,
        expected_mtime_ns: expectedMtimeNs,
        encoding,
      }),
    });
    return {
      path: data.path,
      fileSizeBytes: data.file_size_bytes,
      lastModifiedNs: String(data.last_modified_ns),
      encoding: data.encoding,
    };
  }

  async createTextFile(botAlias: string, filename: string, content = "", parentPath?: string): Promise<FileCreateResult> {
    const data = await this.requestJson<RawFileCreateResult>(`/api/bots/${encodeURIComponent(botAlias)}/files/create`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        filename,
        content,
        ...(parentPath ? { parent_path: parentPath } : {}),
      }),
    });
    return {
      path: data.path,
      fileSizeBytes: data.file_size_bytes,
      lastModifiedNs: String(data.last_modified_ns),
    };
  }

  async renamePath(botAlias: string, path: string, newName: string): Promise<FileRenameResult> {
    const data = await this.requestJson<RawFileRenameResult>(`/api/bots/${encodeURIComponent(botAlias)}/files/rename`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ path, new_name: newName }),
    });
    return {
      oldPath: data.old_path,
      path: data.path,
    };
  }

  async copyPath(botAlias: string, path: string): Promise<FileCopyResult> {
    const data = await this.requestJson<RawFileCopyResult>(`/api/bots/${encodeURIComponent(botAlias)}/files/copy`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ path }),
    });
    return {
      sourcePath: data.source_path,
      path: data.path,
      fileSizeBytes: data.file_size_bytes,
      lastModifiedNs: String(data.last_modified_ns),
    };
  }

  async compressDirectory(botAlias: string, path: string): Promise<FileCompressResult> {
    const data = await this.requestJson<RawFileCompressResult>(`/api/bots/${encodeURIComponent(botAlias)}/files/compress`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path }),
    });
    return {
      sourcePath: data.source_path,
      path: data.path,
      fileSizeBytes: data.file_size_bytes,
      lastModifiedNs: String(data.last_modified_ns),
    };
  }

  async movePath(botAlias: string, path: string, targetParentPath: string): Promise<FileMoveResult> {
    const data = await this.requestJson<RawFileMoveResult>(`/api/bots/${encodeURIComponent(botAlias)}/files/move`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ path, target_parent_path: targetParentPath }),
    });
    return {
      oldPath: data.old_path,
      path: data.path,
    };
  }

  async quickOpenWorkspace(botAlias: string, query: string, limit = 50): Promise<WorkspaceQuickOpenResult> {
    const params = new URLSearchParams({
      q: query,
      limit: String(limit),
    });
    return this.requestJson<WorkspaceQuickOpenResult>(
      `/api/bots/${encodeURIComponent(botAlias)}/workspace/quick-open?${params.toString()}`,
    );
  }

  async searchWorkspace(
    botAlias: string,
    query: string,
    limit = 100,
    signal?: AbortSignal,
  ): Promise<WorkspaceSearchResult> {
    const params = new URLSearchParams({
      q: query,
      limit: String(limit),
    });
    return this.requestJson<WorkspaceSearchResult>(
      `/api/bots/${encodeURIComponent(botAlias)}/workspace/search?${params.toString()}`,
      { signal },
    );
  }

  async getWorkspaceOutline(botAlias: string, path: string): Promise<WorkspaceOutlineResult> {
    const params = new URLSearchParams({ path });
    return this.requestJson<WorkspaceOutlineResult>(
      `/api/bots/${encodeURIComponent(botAlias)}/workspace/outline?${params.toString()}`,
    );
  }

  async resolveCodeNavigation(
    botAlias: string,
    input: CodeNavigationRequest,
    signal?: AbortSignal,
  ): Promise<CodeNavigationResult> {
    const basePath = `/api/bots/${encodeURIComponent(botAlias)}/workspace/code-navigation`;
    const cancelRequest = () => {
      void this.requestJson<{ cancelled?: boolean }>(`${basePath}/cancel`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ requestId: input.requestId }),
      }).catch(() => undefined);
    };
    if (signal && !signal.aborted) {
      signal.addEventListener("abort", cancelRequest, { once: true });
    }
    let data: RawCodeNavigationResult | null;
    try {
      data = await this.requestJson<RawCodeNavigationResult | null>(`${basePath}/resolve`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(input),
        signal,
      });
    } finally {
      signal?.removeEventListener("abort", cancelRequest);
    }
    const mapPosition = (position?: { line?: number; column?: number }) => ({
      line: Math.max(1, Number(position?.line) || 1),
      column: Math.max(1, Number(position?.column) || 1),
    });
    const rawItems = data?.items;
    const items = Array.isArray(rawItems) ? rawItems : rawItems ? [rawItems] : [];
    return {
      requestId: data?.request_id || data?.requestId || input.requestId,
      message: data?.message || "",
      items: items.map((item) => {
        const targetType = item.target_type || item.targetType;
        const path = item.path || item.display_path || item.displayPath;
        const displayPath = item.display_path || item.displayPath || path;
        const sourceId = item.source_id || item.sourceId;
        const range = item.range;
        const selectionRange = item.selection_range || item.selectionRange;
        return {
          targetType: targetType === "external" ? "external" : "workspace",
          ...(path ? { path } : {}),
          ...(targetType === "external" && displayPath ? { displayPath } : {}),
          ...(sourceId ? { sourceId } : {}),
          provider: item.provider || "unknown",
          range: {
            start: mapPosition(range?.start),
            end: mapPosition(range?.end),
          },
          selectionRange: {
            start: mapPosition(selectionRange?.start),
            end: mapPosition(selectionRange?.end),
          },
        };
      }),
    };
  }

  async queryCodeIntelligence(
    botAlias: string,
    input: CodeIntelligenceRequest,
    signal?: AbortSignal,
  ): Promise<CodeIntelligenceResult> {
    const basePath = `/api/bots/${encodeURIComponent(botAlias)}/workspace`;
    // Cancellation shares the navigation registry: both are keyed by the request ID.
    const cancelRequest = () => {
      void this.requestJson<{ cancelled?: boolean }>(`${basePath}/code-navigation/cancel`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ requestId: input.requestId }),
      }).catch(() => undefined);
    };
    if (signal?.aborted) {
      return emptyCodeIntelligenceResult(input.kind, input.requestId);
    }
    signal?.addEventListener("abort", cancelRequest, { once: true });
    try {
      const data = await this.requestJson<unknown>(`${basePath}/code-intelligence/query`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(input),
        signal,
      });
      return mapCodeIntelligenceResult(data, input.kind, input.requestId);
    } finally {
      signal?.removeEventListener("abort", cancelRequest);
    }
  }

  async syncWorkspaceDocuments(
    botAlias: string,
    input: WorkspaceDocumentSyncInput,
    signal?: AbortSignal,
  ): Promise<WorkspaceDocumentSyncResult> {
    const basePath = `/api/bots/${encodeURIComponent(botAlias)}/workspace/code-navigation/documents`;
    const data = await this.requestJson<RawWorkspaceDocumentSyncResult | null>(`${basePath}/sync`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(input),
      signal,
    });
    return mapWorkspaceDocumentSyncResult(data);
  }

  async closeWorkspaceDocuments(
    botAlias: string,
    input: WorkspaceDocumentCloseInput,
    signal?: AbortSignal,
  ): Promise<WorkspaceDocumentCloseResult> {
    const basePath = `/api/bots/${encodeURIComponent(botAlias)}/workspace/code-navigation/documents`;
    const data = await this.requestJson<RawWorkspaceDocumentSyncResult | null>(`${basePath}/close`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(input),
      signal,
    });
    return mapWorkspaceDocumentCloseResult(data);
  }

  async uploadChatAttachment(
    botAlias: string,
    file: File,
    onProgress?: (progress: FileUploadProgress) => void,
    signal?: AbortSignal,
  ): Promise<ChatAttachmentUploadResult> {
    const data = await this.uploadMultipartFile<RawChatAttachmentUploadResult>(
      `/api/bots/${encodeURIComponent(botAlias)}/chat/attachments`,
      file,
      "上传附件失败",
      onProgress,
      signal,
    );
    const result = mapChatAttachmentUploadResult(data);
    await this.uploadedChatImages.remember(botAlias, result, file);
    return result;
  }

  async deleteChatAttachment(botAlias: string, savedPath: string): Promise<ChatAttachmentDeleteResult> {
    const data = await this.requestJson<RawChatAttachmentDeleteResult>(
      `/api/bots/${encodeURIComponent(botAlias)}/chat/attachments/delete`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          saved_path: savedPath,
        }),
      },
    );
    this.uploadedChatImages.forget(botAlias, savedPath);
    return mapChatAttachmentDeleteResult(data);
  }

  async getChatAttachmentImage(botAlias: string, savedPath: string, signal?: AbortSignal): Promise<Blob> {
    const uploaded = this.uploadedChatImages.get(botAlias, savedPath);
    if (uploaded) {
      return uploaded;
    }
    const params = new URLSearchParams({ saved_path: savedPath });
    const response = await fetch(
      withApiBase(`/api/bots/${encodeURIComponent(botAlias)}/chat/attachments/image?${params.toString()}`),
      {
        credentials: "same-origin",
        headers: this.headers(),
        signal,
      },
    );
    if (!response.ok) {
      throw new WebApiClientError("读取图片附件失败", { status: response.status });
    }
    return response.blob();
  }

  async uploadFile(
    botAlias: string,
    file: File,
    onProgress?: (progress: FileUploadProgress) => void,
    signal?: AbortSignal,
    parentPath?: string,
  ): Promise<void> {
    const query = parentPath ? `?parent_path=${encodeURIComponent(parentPath)}` : "";
    await this.uploadMultipartFile<unknown>(
      `/api/bots/${encodeURIComponent(botAlias)}/files/upload${query}`,
      file,
      "上传失败",
      onProgress,
      signal,
    );
  }

  /**
   * Hands the file to the browser's downloads, which show progress, keep going without this page
   * and resume an interrupted transfer with Range. A HEAD request first checks access and the file,
   * so failures still reach the page; the navigation itself authenticates with the session cookie.
   */
  async downloadFile(
    botAlias: string,
    filename: string,
    signal?: AbortSignal,
    options: FileReadOptions = {},
  ): Promise<void> {
    const params = new URLSearchParams({ filename });
    appendFileLocation(params, options);
    const url = withApiBase(`/api/bots/${encodeURIComponent(botAlias)}/files/download?${params.toString()}`);
    const response = await fetch(url, {
      method: "HEAD",
      cache: "no-store",
      credentials: "same-origin",
      headers: this.headers(),
      signal,
    });
    // A proxy or tunnel page can answer 200 too; only the download route marks an attachment.
    if (!response.ok || !/^attachment\b/i.test(response.headers.get("content-disposition") || "")) {
      throw new WebApiClientError("下载失败", { status: response.status });
    }
    signal?.throwIfAborted();
    const link = document.createElement("a");
    // A navigation cannot opt out of the HTTP cache, so a unique URL keeps it away from copies
    // browsers cached before the host sent no-store. A resume repeats this same URL.
    link.href = `${url}&_=${Date.now().toString(36)}`;
    link.download = filename.split(/[\\/]/).pop() || filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  async resetSession(botAlias: string): Promise<void> {
    await this.requestJson(`${this.chatBasePath(botAlias)}/reset`, {
      method: "POST",
    });
  }

  async skipInputTranslation(botAlias: string, messageId: string, options: AgentScopedOptions = {}): Promise<{ skipped: boolean }> {
    const data = await this.requestJson<{ skipped?: boolean }>(`${this.chatBasePath(botAlias)}/chat/translation/skip`, {
      method: "POST",
      headers: this.headers({ "Content-Type": "application/json" }),
      body: JSON.stringify({ ...scopedRequestBody(options), message_id: messageId }),
    });
    return { skipped: data.skipped === true };
  }

  async retryInputTranslation(botAlias: string, messageId: string, options: AgentScopedOptions = {}): Promise<{ retrying: boolean }> {
    const data = await this.requestJson<{ retrying?: boolean }>(`${this.chatBasePath(botAlias)}/chat/translation/retry`, {
      method: "POST",
      headers: this.headers({ "Content-Type": "application/json" }),
      body: JSON.stringify({ ...scopedRequestBody(options), message_id: messageId }),
    });
    return { retrying: data.retrying === true };
  }

  async killTask(botAlias: string, options: AgentScopedOptions = {}) {
    return this.requestJson<{ killed: boolean; message: string }>(`${this.chatBasePath(botAlias)}/kill`, {
      method: "POST",
      headers: this.headers({ "Content-Type": "application/json" }),
      body: JSON.stringify(scopedRequestBody(options)),
    });
  }

  async restartService(): Promise<void> {
    const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    const timeoutId = controller
      ? window.setTimeout(() => {
          controller.abort();
        }, RESTART_SERVICE_REQUEST_TIMEOUT_MS)
      : null;
    try {
      const response = await fetch(withApiBase("/api/admin/restart"), {
        method: "POST",
        cache: "no-store",
        credentials: "same-origin",
        keepalive: true,
        headers: this.headers(),
        signal: controller?.signal,
      });
      try {
        const payload = (await response.json()) as JsonEnvelope<{ restart_requested: boolean }>;
        if (!response.ok || !payload.ok) {
          throw new Error(payload.error?.message || "请求失败");
        }
      } catch (error) {
        if (!response.ok) {
          throw error;
        }
      }
    } catch (error) {
      if (error instanceof TypeError) {
        return;
      }
      if (typeof DOMException !== "undefined" && error instanceof DOMException && error.name === "AbortError") {
        return;
      }
      throw error;
    } finally {
      if (timeoutId !== null) {
        window.clearTimeout(timeoutId);
      }
    }
  }

  async rebuildFrontendAndRestart(): Promise<FrontendRebuildStatus> {
    return mapFrontendRebuildStatus(
      await this.requestJson<RawFrontendRebuildStatus>("/api/admin/frontend-rebuild", { method: "POST" }),
    );
  }

  async getFrontendRebuildStatus(): Promise<FrontendRebuildStatus> {
    return mapFrontendRebuildStatus(await this.requestJson<RawFrontendRebuildStatus>("/api/admin/frontend-rebuild"));
  }

  async getUpdateStatus(): Promise<AppUpdateStatus> {
    const data = await this.requestJson<RawAppUpdateStatus>("/api/admin/update");
    return mapAppUpdateStatus(data);
  }

  async getCurrentUpdateJob(): Promise<AppUpdateStatus> {
    return mapAppUpdateStatus(await this.requestJson<RawAppUpdateStatus>("/api/admin/update/jobs/current"));
  }

  private async updateJobAction(jobId: string, revision: number, action: "apply" | "cancel" | "retry"): Promise<AppUpdateStatus> {
    const data = await this.requestJson<RawAppUpdateStatus>(`/api/admin/update/jobs/${encodeURIComponent(jobId)}/${action}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ revision }),
    });
    return mapAppUpdateStatus(data);
  }

  async applyUpdateJob(jobId: string, revision: number): Promise<AppUpdateStatus> {
    return this.updateJobAction(jobId, revision, "apply");
  }

  async cancelUpdateJob(jobId: string, revision: number): Promise<AppUpdateStatus> {
    return this.updateJobAction(jobId, revision, "cancel");
  }

  async retryUpdateJob(jobId: string, revision: number): Promise<AppUpdateStatus> {
    return this.updateJobAction(jobId, revision, "retry");
  }

  async uploadOfflineUpdate(file: File): Promise<AppUpdateStatus> {
    const body = new FormData();
    body.append("file", file);
    return mapAppUpdateStatus(await this.requestJson<RawAppUpdateStatus>(`/api/admin/update/offline/upload?size=${file.size}`, {
      method: "POST", body,
    }));
  }

  async setUpdateEnabled(enabled: boolean): Promise<AppUpdateStatus> {
    const data = await this.requestJson<RawAppUpdateStatus>("/api/admin/update", {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ update_enabled: enabled }),
    });
    return mapAppUpdateStatus(data);
  }

  async checkForUpdate(): Promise<AppUpdateStatus> {
    const data = await this.requestJson<RawAppUpdateStatus>("/api/admin/update/check", {
      method: "POST",
    });
    return mapAppUpdateStatus(data);
  }

  async downloadUpdate(): Promise<AppUpdateStatus> {
    const data = await this.requestJson<RawAppUpdateStatus>("/api/admin/update/download", {
      method: "POST",
    });
    return mapAppUpdateStatus(data);
  }

  async downloadUpdateStream(onProgress: (event: AppUpdateDownloadProgress) => void): Promise<AppUpdateStatus> {
    return this.requestUpdateStatusStream(
      "/api/admin/update/download/stream",
      {},
      onProgress,
      "下载更新失败",
    );
  }

  async listOfflineUpdatePackages(): Promise<OfflineUpdatePackageList> {
    const data = await this.requestJson<RawOfflineUpdatePackageList>("/api/admin/update/offline/packages");
    return mapOfflineUpdatePackageList(data);
  }

  async prepareOfflineUpdate(path: string, version = ""): Promise<AppUpdateStatus> {
    const data = await this.requestJson<RawAppUpdateStatus>("/api/admin/update/offline/prepare", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        path,
        ...(version ? { version } : {}),
      }),
    });
    return mapAppUpdateStatus(data);
  }

  async prepareOfflineUpdateStream(
    path: string,
    version: string | undefined,
    onProgress: (event: AppUpdateDownloadProgress) => void,
  ): Promise<AppUpdateStatus> {
    return this.requestUpdateStatusStream(
      "/api/admin/update/offline/prepare/stream",
      {
        path,
        ...(version ? { version } : {}),
      },
      onProgress,
      "设置离线更新失败",
    );
  }

  async getGitOverview(botAlias: string): Promise<GitOverview> {
    const data = await this.requestJson<RawGitOverview>(`/api/bots/${encodeURIComponent(botAlias)}/git`);
    return mapGitOverview(data);
  }

  async getGitCapabilities(botAlias: string): Promise<GitCapabilities> {
    const data = await this.requestJson<RawGitCapabilities>(`/api/bots/${encodeURIComponent(botAlias)}/git/capabilities`);
    return mapGitCapabilities(data);
  }

  async getGitTreeStatus(botAlias: string): Promise<GitTreeStatus> {
    const data = await this.requestJson<RawGitTreeStatus>(`/api/bots/${encodeURIComponent(botAlias)}/git/tree-status`);
    return mapGitTreeStatus(data);
  }

  async getGitCommitGraph(botAlias: string, options: GitCommitGraphOptions = {}): Promise<GitCommitGraphPayload> {
    const params = new URLSearchParams();
    params.set("scope", options.scope || "all");
    if (typeof options.limit === "number") {
      params.set("limit", String(options.limit));
    }
    if (options.cursor) {
      params.set("cursor", options.cursor);
    }
    const data = await this.requestJson<RawGitCommitGraphPayload>(
      `/api/bots/${encodeURIComponent(botAlias)}/git/graph?${params.toString()}`,
    );
    return mapGitCommitGraph(data);
  }

  async initGitRepository(botAlias: string): Promise<GitOverview> {
    const data = await this.requestJson<RawGitOverview>(`/api/bots/${encodeURIComponent(botAlias)}/git/init`, {
      method: "POST",
    });
    return mapGitOverview(data);
  }

  async getGitDiff(botAlias: string, path: string, staged = false): Promise<GitDiffPayload> {
    const params = new URLSearchParams({
      path,
      staged: staged ? "true" : "false",
    });
    const data = await this.requestJson<RawGitDiffPayload>(`/api/bots/${encodeURIComponent(botAlias)}/git/diff?${params.toString()}`);
    return mapGitDiffPayload(data);
  }

  async stageGitPaths(botAlias: string, paths: string[]): Promise<GitActionResult> {
    const data = await this.requestJson<RawGitActionResult>(`/api/bots/${encodeURIComponent(botAlias)}/git/stage`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ paths }),
    });
    return mapGitActionResult(data);
  }

  async unstageGitPaths(botAlias: string, paths: string[]): Promise<GitActionResult> {
    const data = await this.requestJson<RawGitActionResult>(`/api/bots/${encodeURIComponent(botAlias)}/git/unstage`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ paths }),
    });
    return mapGitActionResult(data);
  }

  async discardGitPaths(botAlias: string, paths: string[]): Promise<GitActionResult> {
    const data = await this.requestJson<RawGitActionResult>(`/api/bots/${encodeURIComponent(botAlias)}/git/discard`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ paths }),
    });
    return mapGitActionResult(data);
  }

  async discardAllGitChanges(botAlias: string): Promise<GitActionResult> {
    const data = await this.requestJson<RawGitActionResult>(`/api/bots/${encodeURIComponent(botAlias)}/git/discard-all`, {
      method: "POST",
    });
    return mapGitActionResult(data);
  }

  async commitGitChanges(botAlias: string, message: string): Promise<GitActionResult> {
    const data = await this.requestJson<RawGitActionResult>(`/api/bots/${encodeURIComponent(botAlias)}/git/commit`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ message }),
    });
    return mapGitActionResult(data);
  }

  async fetchGitRemote(botAlias: string): Promise<GitActionResult> {
    const data = await this.requestJson<RawGitActionResult>(`/api/bots/${encodeURIComponent(botAlias)}/git/fetch`, {
      method: "POST",
    });
    return mapGitActionResult(data);
  }

  async pullGitRemote(botAlias: string): Promise<GitActionResult> {
    const data = await this.requestJson<RawGitActionResult>(`/api/bots/${encodeURIComponent(botAlias)}/git/pull`, {
      method: "POST",
    });
    return mapGitActionResult(data);
  }

  async mergeGitRemote(botAlias: string): Promise<GitActionResult> {
    const data = await this.requestJson<RawGitActionResult>(`/api/bots/${encodeURIComponent(botAlias)}/git/merge`, {
      method: "POST",
    });
    return mapGitActionResult(data);
  }

  async pushGitRemote(botAlias: string): Promise<GitActionResult> {
    const data = await this.requestJson<RawGitActionResult>(`/api/bots/${encodeURIComponent(botAlias)}/git/push`, {
      method: "POST",
    });
    return mapGitActionResult(data);
  }

  async startGitOperation(botAlias: string, kind: GitOperationKind, options: { message?: string } = {}): Promise<GitOperationJob> {
    const data = await this.requestJson<RawGitOperationJob>(`/api/bots/${encodeURIComponent(botAlias)}/git/operations`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(kind === "commit" ? { kind, message: options.message || "" } : { kind }),
    });
    return mapGitOperationJob(data);
  }

  async getGitOperation(botAlias: string, operationId: string): Promise<GitOperationJob> {
    const data = await this.requestJson<RawGitOperationJob>(
      `/api/bots/${encodeURIComponent(botAlias)}/git/operations/${encodeURIComponent(operationId)}`,
    );
    return mapGitOperationJob(data);
  }

  async getActiveGitOperation(botAlias: string): Promise<GitOperationJob | null> {
    const data = await this.requestJson<RawGitOperationJob | null>(
      `/api/bots/${encodeURIComponent(botAlias)}/git/operations/active`,
    );
    return data?.operation_id ? mapGitOperationJob(data) : null;
  }

  async listGitRemotes(botAlias: string): Promise<GitRemoteList> {
    const data = await this.requestJson<RawGitRemoteList>(`/api/bots/${encodeURIComponent(botAlias)}/git/remotes`);
    return mapGitRemoteList(data);
  }

  async cloneGitRepository(botAlias: string, name: string, url: string): Promise<GitActionResult> {
    const data = await this.requestJson<RawGitActionResult>(`/api/bots/${encodeURIComponent(botAlias)}/git/clone`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, url }),
    });
    return mapGitActionResult(data);
  }

  private async postGitRemoteMutation(botAlias: string, suffix: string, body: Record<string, string>): Promise<GitRemoteList> {
    const data = await this.requestJson<RawGitRemoteList>(`/api/bots/${encodeURIComponent(botAlias)}/git/remotes${suffix}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    return mapGitRemoteList(data);
  }

  async addGitRemote(botAlias: string, name: string, url: string): Promise<GitRemoteList> {
    return this.postGitRemoteMutation(botAlias, "", { name, url });
  }

  async updateGitRemote(botAlias: string, name: string, url: string): Promise<GitRemoteList> {
    return this.postGitRemoteMutation(botAlias, "/update", { name, url });
  }

  async removeGitRemote(botAlias: string, name: string): Promise<GitRemoteList> {
    return this.postGitRemoteMutation(botAlias, "/remove", { name });
  }

  async publishGitBranch(botAlias: string, remote: string): Promise<GitActionResult> {
    const data = await this.requestJson<RawGitActionResult>(`/api/bots/${encodeURIComponent(botAlias)}/git/publish`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ remote }),
    });
    return mapGitActionResult(data);
  }

  async getGitHubAccount(): Promise<GitHubAccountStatus> {
    return mapGitHubAccountStatus(await this.requestJson<RawGitHubAccountStatus>("/api/github/account"));
  }

  async connectGitHubWithToken(token: string): Promise<GitHubAccountStatus> {
    const data = await this.requestJson<RawGitHubAccountStatus>("/api/github/account/token", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token }),
    });
    return mapGitHubAccountStatus(data);
  }

  async startGitHubDeviceLogin(): Promise<GitHubDeviceFlow> {
    const data = await this.requestJson<RawGitHubDeviceFlow>("/api/github/device", { method: "POST" });
    return {
      flowId: data.flow_id || "",
      userCode: data.user_code || "",
      verificationUri: data.verification_uri || "https://github.com/login/device",
      expiresIn: Number(data.expires_in || 0),
      interval: Number(data.interval || 5),
    };
  }

  async pollGitHubDeviceLogin(flowId: string): Promise<GitHubDevicePollResult> {
    const data = await this.requestJson<RawGitHubDevicePollResult>(
      `/api/github/device/${encodeURIComponent(flowId)}/poll`,
      { method: "POST" },
    );
    return {
      status: mapGitHubDevicePollStatus(data.status),
      interval: Number(data.interval || 5),
      expiresIn: Number(data.expires_in || 0),
      account: data.account ? mapGitHubAccountStatus(data.account) : null,
    };
  }

  async disconnectGitHub(): Promise<GitHubAccountStatus> {
    return mapGitHubAccountStatus(await this.requestJson<RawGitHubAccountStatus>("/api/github/account", { method: "DELETE" }));
  }

  async listGitHubOwners(): Promise<GitHubOwner[]> {
    const data = await this.requestJson<{ items?: RawGitHubOwner[] }>("/api/github/owners");
    return (data.items || []).map((item) => ({
      login: item.login || "",
      type: item.type === "org" ? "org" : "user",
      avatarUrl: item.avatar_url || "",
    }));
  }

  async listGitHubRepositories(page = 1): Promise<GitHubRepositoryPage> {
    const data = await this.requestJson<RawGitHubRepositoryPage>(`/api/github/repos?page=${encodeURIComponent(String(page))}`);
    return {
      items: (data.items || []).map(mapGitHubRepository),
      page: Number(data.page || page),
      hasMore: Boolean(data.has_more),
    };
  }

  async createGitHubRepository(input: GitHubCreateRepositoryInput): Promise<GitHubRepository> {
    const data = await this.requestJson<RawGitHubRepository>("/api/github/repos", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    });
    return mapGitHubRepository(data);
  }

  async stashGitChanges(botAlias: string): Promise<GitActionResult> {
    const data = await this.requestJson<RawGitActionResult>(`/api/bots/${encodeURIComponent(botAlias)}/git/stash`, {
      method: "POST",
    });
    return mapGitActionResult(data);
  }

  async popGitStash(botAlias: string): Promise<GitActionResult> {
    const data = await this.requestJson<RawGitActionResult>(`/api/bots/${encodeURIComponent(botAlias)}/git/stash/pop`, {
      method: "POST",
    });
    return mapGitActionResult(data);
  }

  async listGitBranches(botAlias: string): Promise<GitBranchList> {
    const data = await this.requestJson<RawGitBranchList>(`/api/bots/${encodeURIComponent(botAlias)}/git/branches`);
    return mapGitBranchList(data);
  }

  async createGitBranch(botAlias: string, name: string, startPoint = ""): Promise<GitBranchList> {
    const data = await this.requestJson<RawGitBranchList>(`/api/bots/${encodeURIComponent(botAlias)}/git/branches`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ name, start_point: startPoint }),
    });
    return mapGitBranchList(data);
  }

  async switchGitBranch(botAlias: string, name: string): Promise<GitBranchList> {
    const data = await this.requestJson<RawGitBranchList>(`/api/bots/${encodeURIComponent(botAlias)}/git/branches/switch`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ name }),
    });
    return mapGitBranchList(data);
  }

  async resetGitBranch(botAlias: string, commit: string, mode: GitResetMode): Promise<GitBranchResetResult> {
    const data = await this.requestJson<RawGitBranchResetResult>(`/api/bots/${encodeURIComponent(botAlias)}/git/branches/reset`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ commit, mode }),
    });
    return mapGitBranchResetResult(data);
  }

  async listGitStashes(botAlias: string): Promise<GitStashList> {
    const data = await this.requestJson<RawGitStashList>(`/api/bots/${encodeURIComponent(botAlias)}/git/stashes`);
    return mapGitStashList(data);
  }

  async applyGitStash(botAlias: string, ref: string): Promise<GitActionResult> {
    const data = await this.requestJson<RawGitActionResult>(`/api/bots/${encodeURIComponent(botAlias)}/git/stashes/apply`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ ref }),
    });
    return mapGitActionResult(data);
  }

  async dropGitStash(botAlias: string, ref: string): Promise<GitActionResult> {
    const data = await this.requestJson<RawGitActionResult>(`/api/bots/${encodeURIComponent(botAlias)}/git/stashes/drop`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ ref }),
    });
    return mapGitActionResult(data);
  }

  async getGitIdentityConfig(botAlias: string): Promise<GitIdentityConfig> {
    const data = await this.requestJson<RawGitIdentityConfig>(`/api/bots/${encodeURIComponent(botAlias)}/git/identity`);
    return mapGitIdentityConfig(data);
  }

  async updateGitIdentityConfig(
    botAlias: string,
    input: { scope: GitIdentityScope; name: string; email: string },
  ): Promise<GitIdentityConfig> {
    const data = await this.requestJson<RawGitIdentityConfig>(`/api/bots/${encodeURIComponent(botAlias)}/git/identity`, {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        scope: input.scope,
        name: input.name,
        email: input.email,
      }),
    });
    return mapGitIdentityConfig(data);
  }

  async getGitCommitMessageConfig(botAlias: string): Promise<GitCommitMessageCliConfig> {
    const data = await this.requestJson<RawGitCommitMessageCliConfig>(
      `/api/bots/${encodeURIComponent(botAlias)}/git/commit-message/config`,
    );
    return mapGitCommitMessageCliConfig(data);
  }

  async updateGitCommitMessageConfig(
    botAlias: string,
    input: GitCommitMessageCliConfigUpdateInput,
  ): Promise<GitCommitMessageCliConfig> {
    const data = await this.requestJson<RawGitCommitMessageCliConfig>(
      `/api/bots/${encodeURIComponent(botAlias)}/git/commit-message/config`,
      {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          ...(input.method ? { method: input.method } : {}),
          ...(input.cliType ? { cli_type: input.cliType } : {}),
          ...(input.cliPath !== undefined ? { cli_path: input.cliPath } : {}),
          ...(input.timeoutSeconds !== undefined ? { timeout_seconds: input.timeoutSeconds } : {}),
          ...(input.params ? { params: input.params } : {}),
        }),
      },
    );
    return mapGitCommitMessageCliConfig(data);
  }

  async resetGitCommitMessageConfig(botAlias: string): Promise<GitCommitMessageCliConfig> {
    const data = await this.requestJson<RawGitCommitMessageCliConfig>(
      `/api/bots/${encodeURIComponent(botAlias)}/git/commit-message/config/reset`,
      {
        method: "POST",
      },
    );
    return mapGitCommitMessageCliConfig(data);
  }

  async generateGitCommitMessage(botAlias: string): Promise<GitCommitMessageGenerateResult> {
    const data = await this.requestJson<RawGitCommitMessageGenerateResult>(
      `/api/bots/${encodeURIComponent(botAlias)}/git/commit-message/generate`,
      {
        method: "POST",
      },
    );
    return mapGitCommitMessageGenerateResult(data);
  }

  async startGitSmartCommit(botAlias: string): Promise<GitSmartCommitJob> {
    const data = await this.requestJson<RawGitSmartCommitJob>(`/api/bots/${encodeURIComponent(botAlias)}/git/smart-commit`, {
      method: "POST",
    });
    return mapGitSmartCommitJob(data);
  }

  async getActiveGitSmartCommit(botAlias: string): Promise<GitSmartCommitJob | null> {
    const data = await this.requestJson<RawGitSmartCommitJob | null>(
      `/api/bots/${encodeURIComponent(botAlias)}/git/smart-commit/active`,
    );
    return data ? mapGitSmartCommitJob(data) : null;
  }

  async getGitSmartCommitJob(botAlias: string, jobId: string): Promise<GitSmartCommitJob> {
    const data = await this.requestJson<RawGitSmartCommitJob>(
      `/api/bots/${encodeURIComponent(botAlias)}/git/smart-commit/${encodeURIComponent(jobId)}`,
    );
    return mapGitSmartCommitJob(data);
  }

  async getLanChatConfig(): Promise<LanChatConfig> {
    return mapLanChatConfig(await this.requestJson("/api/admin/lan-chat/config"));
  }

  async updateLanChatConfig(input: LanChatConfigInput): Promise<LanChatConfig> {
    return mapLanChatConfig(await this.requestJson("/api/admin/lan-chat/config", {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        ...(input.mode ? { mode: input.mode } : {}),
        ...(input.roomName !== undefined ? { room_name: input.roomName } : {}),
        ...(input.instanceName !== undefined ? { instance_name: input.instanceName } : {}),
        ...(input.hostUrl !== undefined ? { host_url: input.hostUrl } : {}),
        ...(input.roomKey !== undefined ? { room_key: input.roomKey } : {}),
        ...(input.lanOnly !== undefined ? { lan_only: input.lanOnly } : {}),
        ...(input.autoConnect !== undefined ? { auto_connect: input.autoConnect } : {}),
      }),
    }));
  }

  async getLanChatStatus(): Promise<LanChatStatus> {
    return mapLanChatStatus(await this.requestJson("/api/lan-chat/status"));
  }

  async listLanChatConversations(): Promise<LanChatConversation[]> {
    const data = await this.requestJson<{ items?: unknown[] }>("/api/lan-chat/conversations");
    return Array.isArray(data.items) ? data.items.map(mapLanChatConversation) : [];
  }

  async listLanChatMessages(conversationId: string, afterSeq = 0, limit = 50): Promise<LanChatMessage[]> {
    const data = await this.requestJson<{ items?: unknown[] }>(
      `/api/lan-chat/conversations/${encodeURIComponent(conversationId)}/messages?after_seq=${afterSeq}&limit=${limit}`,
    );
    return Array.isArray(data.items) ? data.items.map(mapLanChatMessage) : [];
  }

  async createLanChatPrivateConversation(targetRoomUserId: string): Promise<LanChatConversation> {
    return mapLanChatConversation(await this.requestJson("/api/lan-chat/private-conversations", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ target_room_user_id: targetRoomUserId }),
    }));
  }

  async sendLanChatMessage(conversationId: string, text: string): Promise<LanChatMessage> {
    return mapLanChatMessage(await this.requestJson(
      `/api/lan-chat/conversations/${encodeURIComponent(conversationId)}/messages`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ text }),
      },
    ));
  }

  async markLanChatRead(conversationId: string, seq: number): Promise<void> {
    await this.requestJson(`/api/lan-chat/conversations/${encodeURIComponent(conversationId)}/read`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ seq }),
    });
  }

  openLanChatSocket(onEvent: (event: LanChatEvent) => void): () => void {
    const socket = new WebSocket(buildWsUrl("/lan-chat/ws"));
    socket.addEventListener("message", (event) => {
      try {
        const mapped = mapLanChatEvent(JSON.parse(event.data));
        if (mapped) {
          onEvent(mapped);
        }
      } catch {
        return;
      }
    });
    return () => socket.close();
  }

  async updateBotCli(botAlias: string, cliType: string, cliPath: string): Promise<BotSummary> {
    const data = await this.requestJson<{ bot: RawBotSummary }>(`/api/admin/bots/${encodeURIComponent(botAlias)}/cli`, {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ cli_type: cliType, cli_path: cliPath }),
    });
    return mapBotSummary(data.bot, Boolean(data.bot.is_processing));
  }

  async updateBotWorkdir(
    botAlias: string,
    workingDir: string,
    options: UpdateBotWorkdirOptions = {},
  ): Promise<BotSummary> {
    const data = await this.requestJson<{ bot: RawBotSummary }>(`/api/admin/bots/${encodeURIComponent(botAlias)}/workdir`, {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        working_dir: workingDir,
        force_reset: Boolean(options.forceReset),
        ...(options.remoteWorkspace ? { remote_workspace: {
          connection_id: options.remoteWorkspace.connectionId,
          root: options.remoteWorkspace.root,
        } } : {}),
      }),
    });
    return mapBotSummary(data.bot, Boolean(data.bot.is_processing));
  }

  async updateBotPromptPresets(botAlias: string, presets: PromptPreset[]): Promise<BotSummary> {
    const data = await this.requestJson<{ bot: RawBotSummary }>(`/api/admin/bots/${encodeURIComponent(botAlias)}/prompt-presets`, {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ prompt_presets: serializePromptPresets(presets) }),
    });
    return mapBotSummary(data.bot, Boolean(data.bot.is_processing));
  }

  async updateBotDisplayName(botAlias: string, displayName: string): Promise<BotSummary> {
    const data = await this.requestJson<{ bot: RawBotSummary }>(`/api/admin/bots/${encodeURIComponent(botAlias)}/display-name`, {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ display_name: displayName }),
    });
    return mapBotSummary(data.bot, Boolean(data.bot.is_processing));
  }

  async updateGlobalPromptPresets(presets: PromptPreset[]): Promise<PromptPreset[]> {
    const data = await this.requestJson<{ global_prompt_presets: RawPromptPreset[] }>(
      "/api/admin/prompt-presets/global",
      {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ prompt_presets: serializePromptPresets(presets) }),
      },
    );
    return mapPromptPresets(data.global_prompt_presets);
  }

  async addBot(input: CreateBotInput): Promise<BotSummary> {
    const data = await this.requestJson<{ bot: RawBotSummary }>("/api/admin/bots", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        alias: input.alias,
        ...(input.displayName?.trim() ? { display_name: input.displayName.trim() } : {}),
        cli_type: input.cliType,
        cli_path: input.cliType === "deepseek"
          ? input.cliPath.trim() || "dsh"
          : input.cliType === "opencode"
            ? input.cliPath.trim() || "opencode"
            : input.cliPath,
        ...(input.remoteWorkspace ? {
          remote_workspace: { connection_id: input.remoteWorkspace.connectionId, root: input.remoteWorkspace.root },
        } : { working_dir: input.workingDir }),
        bypass_approval_and_sandbox: Boolean(input.bypassApprovalAndSandbox),
      }),
    });
    return mapBotSummary(data.bot, Boolean(data.bot.is_processing));
  }

  async renameBot(botAlias: string, newAlias: string): Promise<BotSummary> {
    const data = await this.requestJson<{ bot: RawBotSummary }>(`/api/admin/bots/${encodeURIComponent(botAlias)}/alias`, {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ new_alias: newAlias }),
    });
    return mapBotSummary(data.bot, Boolean(data.bot.is_processing));
  }

  async removeBot(botAlias: string, options: RemoveBotOptions = {}): Promise<RemoveBotResult> {
    const params = new URLSearchParams();
    if (options.deleteHistory || options.deleteWorkspace) {
      params.set("delete_history", "true");
    }
    if (options.deleteWorkspace) {
      params.set("delete_workspace", "true");
    }
    const suffix = params.toString() ? `?${params.toString()}` : "";
    const data = await this.requestJson<RawRemoveBotResult>(`/api/admin/bots/${encodeURIComponent(botAlias)}${suffix}`, {
      method: "DELETE",
    });
    return {
      removed: Boolean(data.removed),
      alias: String(data.alias || botAlias),
      historyDeleted: Boolean(data.history_deleted),
      historyDeletedCount: Number(data.history_deleted_count || 0),
      favoriteDeletedCount: Number(data.favorite_deleted_count || 0),
      workspacePath: String(data.workspace_path || ""),
      workspaceDeleted: Boolean(data.workspace_deleted),
      workspaceMissing: Boolean(data.workspace_missing),
      errors: Array.isArray(data.errors)
        ? data.errors.map((item) => ({ code: item?.code ? String(item.code) : undefined, message: String(item?.message || "") }))
        : [],
    };
  }

  async startBot(botAlias: string): Promise<BotSummary> {
    const data = await this.requestJson<{ bot: RawBotSummary }>(`/api/admin/bots/${encodeURIComponent(botAlias)}/start`, {
      method: "POST",
    });
    return mapBotSummary(data.bot, Boolean(data.bot.is_processing));
  }

  async stopBot(botAlias: string): Promise<BotSummary> {
    const data = await this.requestJson<{ bot: RawBotSummary }>(`/api/admin/bots/${encodeURIComponent(botAlias)}/stop`, {
      method: "POST",
    });
    return mapBotSummary(data.bot, Boolean(data.bot.is_processing));
  }

  async archiveBot(botAlias: string): Promise<BotSummary> {
    const data = await this.requestJson<{ bot: RawBotSummary }>(`/api/admin/bots/${encodeURIComponent(botAlias)}/archive`, {
      method: "POST",
    });
    return mapBotSummary(data.bot, Boolean(data.bot.is_processing));
  }

  async unarchiveBot(botAlias: string): Promise<BotSummary> {
    const data = await this.requestJson<{ bot: RawBotSummary }>(`/api/admin/bots/${encodeURIComponent(botAlias)}/unarchive`, {
      method: "POST",
    });
    return mapBotSummary(data.bot, Boolean(data.bot.is_processing));
  }

  async getCliParams(botAlias: string, cliType?: CliType): Promise<CliParamsPayload> {
    const params = new URLSearchParams();
    if (cliType) params.set("cli_type", cliType);
    const suffix = params.toString() ? `?${params.toString()}` : "";
    const data = await this.requestJson<RawCliParamsPayload>(`${this.chatBasePath(botAlias)}/cli-params${suffix}`);
    return mapCliParamsPayload(data);
  }

  async updateCliParam(botAlias: string, key: string, value: unknown, cliType?: string): Promise<CliParamsPayload> {
    const data = await this.requestJson<RawCliParamsPayload>(`${this.chatBasePath(botAlias)}/cli-params`, {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        key,
        value,
        ...(cliType ? { cli_type: cliType } : {}),
      }),
    });
    return mapCliParamsPayload(data);
  }

  async updateCliSelection(botAlias: string, selection: CliSelectionRequest): Promise<CliParamsPayload> {
    const data = await this.requestJson<RawCliParamsPayload>(`${this.chatBasePath(botAlias)}/cli-params`, {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        cli_type: selection.cliType,
        selection: {
          provider: selection.provider,
          model: selection.model,
          reasoning_effort: selection.reasoningEffort,
          ...(selection.agentId && selection.agentId !== "main" ? { agent_id: selection.agentId } : {}),
        },
      }),
    });
    return mapCliParamsPayload(data);
  }

  readonly benchmarks = createBenchmarkClient(
    (path, method, body) => this.requestOfNewHost(path, method, body), mapCliParamsPayload, (path) => this.downloadOfNewHost(path));

  private agentProviderRequest(path = "", method = "GET", body?: object): Promise<unknown> {
    return this.requestOfNewHost(`/api/admin/agent-providers${path}`, method, body);
  }

  private requestOfNewHost(path: string, method = "GET", body?: object): Promise<unknown> {
    return this.requestJson<unknown>(path, {
      method,
      ...(body instanceof Blob ? { headers: { "Content-Type": "application/zip" }, body }
        : body ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {}),
    }, async () => {
      // The page is newer than the running host, which happens after every update of the files.
      throw new Error(OLD_HOST);
    });
  }

  private async downloadOfNewHost(path: string): Promise<Blob> {
    const response = await fetch(withApiBase(path), { cache: "no-store", credentials: "same-origin", headers: this.headers() });
    const contentType = response.headers.get("content-type") || "";
    if (response.ok && contentType.startsWith("application/zip")) return response.blob();
    const body = await response.text();
    if (response.ok && isOrbitAppShell(contentType, body)) throw new Error(OLD_HOST);
    let error: { message?: string; code?: string } | undefined;
    try {
      error = (JSON.parse(body) as JsonEnvelope<unknown>).error;
    } catch {
      throw nonJsonResponseError({ ok: response.ok, status: response.status, contentType, body });
    }
    throw new WebApiClientError(error?.message || "下载失败", { status: response.status, code: error?.code });
  }

  async getAgentProviders(fresh = false): Promise<AgentProviderOverview> {
    return mapAgentProviderOverview(await this.agentProviderRequest(fresh ? "?fresh=1" : ""));
  }

  async checkAgentProvider(input: AgentProviderCheckInput): Promise<AgentProviderOffer> {
    return mapAgentProviderOffer(await this.agentProviderRequest("/check", "POST", input));
  }

  async createAgentProvider(input: AgentProviderInput): Promise<AgentProviderChange> {
    return mapAgentProviderChange(await this.agentProviderRequest("", "POST", serializeAgentProviderInput(input)));
  }

  async updateAgentProvider(providerId: string, input: AgentProviderInput): Promise<AgentProviderChange> {
    return mapAgentProviderChange(
      await this.agentProviderRequest(`/${encodeURIComponent(providerId)}`, "PATCH", serializeAgentProviderInput(input)),
    );
  }

  async deleteAgentProvider(providerId: string): Promise<AgentProviderChange> {
    return mapAgentProviderChange(await this.agentProviderRequest(`/${encodeURIComponent(providerId)}`, "DELETE"));
  }

  async setAgentProviderAgents(providerId: string, agentIds: string[]): Promise<AgentProviderChange> {
    return mapAgentProviderChange(
      await this.agentProviderRequest(`/${encodeURIComponent(providerId)}/agents`, "PUT", { agents: agentIds }),
    );
  }

  async testAgentProvider(providerId: string, agentId: string): Promise<AgentProviderOverview> {
    return mapAgentProviderOverview(
      await this.agentProviderRequest(`/${encodeURIComponent(providerId)}/test`, "POST", { agent: agentId }),
    );
  }

  async setAgentDefaultProvider(agentId: string, providerId: string): Promise<AgentProviderChange> {
    return mapAgentProviderChange(
      await this.agentProviderRequest(`/agents/${encodeURIComponent(agentId)}/default`, "PUT", { provider: providerId }),
    );
  }

  async startAgentSignIn(agentId: string, terminalOwnerId?: string): Promise<AgentProviderOverview> {
    return mapAgentProviderOverview(await this.agentProviderRequest(
      `/agents/${encodeURIComponent(agentId)}/sign-in`, "POST", terminalOwnerId ? { owner_id: terminalOwnerId } : undefined,
    ));
  }

  async cancelAgentSignIn(agentId: string): Promise<AgentProviderOverview> {
    return mapAgentProviderOverview(await this.agentProviderRequest(`/agents/${encodeURIComponent(agentId)}/sign-in`, "DELETE"));
  }

  async checkAgentSource(agentId: string, source: string): Promise<AgentSourceOffer> {
    return mapAgentSourceOffer(
      await this.agentProviderRequest(`/agents/${encodeURIComponent(agentId)}/install?source=${encodeURIComponent(source)}`),
    );
  }

  async startAgentInstall(agentId: string, source: string): Promise<AgentProviderOverview> {
    return mapAgentProviderOverview(
      await this.agentProviderRequest(`/agents/${encodeURIComponent(agentId)}/install`, "POST", { source }),
    );
  }

  async cancelAgentInstall(agentId: string): Promise<AgentProviderOverview> {
    return mapAgentProviderOverview(await this.agentProviderRequest(`/agents/${encodeURIComponent(agentId)}/install`, "DELETE"));
  }

  async resetCliParams(botAlias: string, cliType?: string): Promise<CliParamsPayload> {
    const data = await this.requestJson<RawCliParamsPayload>(`/api/bots/${encodeURIComponent(botAlias)}/cli-params/reset`, {
      method: "POST",
      ...(cliType ? {
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ cli_type: cliType }),
      } : {}),
    });
    return mapCliParamsPayload(data);
  }

  async getTunnelStatus(): Promise<TunnelSnapshot> {
    const data = await this.requestJson<RawTunnelSnapshot>("/api/admin/tunnel");
    return mapTunnelSnapshot(data);
  }

  async startTunnel(): Promise<TunnelSnapshot> {
    const data = await this.requestJson<RawTunnelSnapshot>("/api/admin/tunnel/start", {
      method: "POST",
    });
    return mapTunnelSnapshot(data);
  }

  async stopTunnel(): Promise<TunnelSnapshot> {
    const data = await this.requestJson<RawTunnelSnapshot>("/api/admin/tunnel/stop", {
      method: "POST",
    });
    return mapTunnelSnapshot(data);
  }

  async restartTunnel(): Promise<TunnelSnapshot> {
    const data = await this.requestJson<RawTunnelSnapshot>("/api/admin/tunnel/restart", {
      method: "POST",
    });
    return mapTunnelSnapshot(data);
  }
}
