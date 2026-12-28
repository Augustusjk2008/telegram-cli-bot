import { bindChatSession } from "./chatSessionClient";
import { UploadedChatImages } from "./chatAttachmentImages";
import themeCatalog from "../../../bot/web/theme_catalog.json";
import themePresets from "../../../bot/web/theme_presets.json";
import { DEFAULT_CHAT_TRANSLATION_CONFIG } from "../utils/chatTranslation";
import { DEFAULT_CHAT_TYPOGRAPHY, isChatTypography, normalizeChatTypography } from "../theme/chatTypography";
import { isThemeMaterial, normalizeThemeMaterial } from "../theme/material";
import { normalizeIllustrations } from "../theme/resolveAppearance";
import {
  CLI_TYPES,
  GIT_CAPABILITY_NAMES,
  GENERAL_CLAUDE_RATE_LIMIT_ID,
  GENERAL_CODEX_RATE_LIMIT_ID,
  WebApiClientError,
} from "./types";
import type {
  AgentProviderChange,
  AgentProviderCheckInput,
  AgentProviderInput,
  AgentProviderOffer,
  AgentProviderOverview,
  AgentSourceOffer,
} from "./agentProviders";
import { MockAgentProviders } from "./mockAgentProviders";
import { MockBenchmarks } from "./mockBenchmarks";
import type {
  UiTheme,
  ThemeAppearance,
  ThemeLibrary,
  ThemeCreateInput,
  ThemeUpdateInput,
  ThemeImportInput,
  ThemeIllustrationAsset,
  BotChatTranslationConfig,
  ChatTranslationConfig,
  ChatTranslationConfigInput,
  ChatTranslation,
  ActivitySnapshot,
  AdminUser,
  AdminUserUpdateInput,
  CreateAnnouncementInput,
  AnnouncementItem,
  AnnouncementListResult,
  ChatReadState,
  ScheduledTask,
  ScheduledTaskInput,
  ScheduledTaskListResult,
  ScheduledTaskPatchInput,
  ScheduledTaskRun,
  ScheduledTaskTrigger,
  Capability,
  AppUpdateDownloadProgress,
  AppUpdatePackageKind,
  AppUpdateStatus,
  FrontendRebuildStatus,
  AgentListResult,
  AgentScopedOptions,
  ChatSessionList,
  ChatSessionSummary,
  ChatSyncEvent,
  AgentSummary,
  ChatSendOptions,
  ChatQueueCancelResult,
  ChatQueueInput,
  ChatQueueMessage,
  ChatQueueState,
  ConversationBulkDeleteResult,
  ConversationDeleteResult,
  ConversationArchiveResult,
  ConversationListResult,
  ConversationSearchHit,
  ConversationSearchOptions,
  ConversationSearchResult,
  FavoriteAnswerInput,
  FavoriteAnswerItem,
  FavoriteAnswerListResult,
  PlanExecuteInput,
  PlanExecuteResult,
  ConversationSelectResult,
  ConversationExport,
  ConversationSummary,
  RemoveBotOptions,
  RemoveBotResult,
  BotOverview,
  CodexVoiceConnection,
  CodexVoiceConnectionOptions,
  BotWorkdirOpenResult,
  BotSummary,
  ChatAttachmentDeleteResult,
  ChatAttachmentUploadResult,
  ChatMessage,
  ChatStatusUpdate,
  ChatTraceDetails,
  ChatTraceEventRef,
  ChatTraceEvent,
  CliErrorStatsFilters,
  CliErrorStatsResult,
  TranslationErrorStatsItem,
  TranslationErrorStatsResult,
  CodexUsageConfig,
  CodexUsageStats,
  CodexUsageStatsQuery,
  CodexUsageStatsRange,
  ClaudeUsageConfig,
  ClaudeUsageStats,
  ClaudeUsageStatsQuery,
  UsageSamplesExportResult,
  CostStats,
  CostStatsConfig,
  CostStatsProvider,
  CostStatsQuery,
  UsageSamplesImportResult,
  CliType,
  CliParamsPayload,
  CliModelOption,
  CliSelectionRequest,
  ClusterConfigUpdateInput,
  ClusterConfigUpdateResult,
  ClusterSetupPrepareResult,
  ClusterMcpTargetStatus,
  ClusterStatus,
  ClusterTaskStatus,
  CreateBotInput,
  DebugProfile,
  DebugState,
  DirectoryListing,
  DirectoryListingOptions,
  EnvConfigItem,
  EnvConfigPatchInput,
  EnvConfigPatchResult,
  EnvConfigPatchValue,
  EnvConfigSnapshot,
  WeixinGatewayStatus,
  WeixinSetup,
  FileOpenTarget,
  FileTreeRevealResult,
  ExternalSourceReadResult,
  FileCopyResult,
  FileCompressResult,
  FileCreateResult,
  FileUploadProgress,
  FileEntry,
  FileEntryChainLink,
  FileReadOptions,
  FileReadResult,
  HtmlPreviewSession,
  GitActionResult,
  GitBranchResetResult,
  GitBranchList,
  GitChangedFile,
  GitCommitGraphOptions,
  GitCommitGraphPayload,
  GitCommitMessageCliConfig,
  GitCommitMessageCliConfigUpdateInput,
  GitCommitMessageGenerateResult,
  GitCapabilities,
  GitDiffPayload,
  GitIdentityConfig,
  GitIdentityScope,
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
  FileMoveResult,
  FileRenameResult,
  InlineCompletionConfig,
  InlineCompletionConfigInput,
  InlineCompletionRequest,
  InlineCompletionResult,
  LanguageServerCatalog,
  LanguageServerInstallOptions,
  LanguageServerProviderId,
  LanguageServerRestartResult,
  LanChatConfig,
  LanChatConfigInput,
  LanChatConversation,
  LanChatEvent,
  LanChatMessage,
  LanChatParticipant,
  LanChatStatus,
  NotificationSettingsStatus,
  NotificationTestResult,
  StorageMigrationPreview,
  StorageMigrationSnapshot,
  StorageMigrationStatus,
  HostEffect,
  InstallablePluginSummary,
  PluginInstallBatchResult,
  PluginMarketCatalog,
  PluginMarketInstallItem,
  PluginMarketInstalledSource,
  PluginMarketOperation,
  PluginMarketOperationItem,
  PluginMarketPlugin,
  PluginMarketVersion,
  OfflineUpdatePackageList,
  PluginAction,
  PluginActionInvokeInput,
  PluginActionResult,
  PluginRuntimeInstallResult,
  PromptPreset,
  PluginViewWindowRequest,
  PluginViewWindowPayload,
  PluginRenderResult,
  PluginSummary,
  PluginUpdateInput,
  PersistentTerminalSnapshot,
  FileWriteResult,
  HistoryDeltaResult,
  HistorySnapshotResult,
  PublicHostInfo,
  RegisterCodeCreateResult,
  RegisterCodeGrant,
  RegisterCodeItem,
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
  CodeDocumentSymbol,
  CodeIntelligenceRequest,
  CodeIntelligenceResult,
  CodeNavigationRequest,
  CodeNavigationResult,
  WorkspaceDocumentSyncInput,
  WorkspaceDocumentSyncResult,
  WorkspaceDocumentCloseInput,
  WorkspaceDocumentCloseResult,
  WorkspaceOutlineResult,
  WorkspaceQuickOpenResult,
  WorkspaceSearchResult,
  DocumentViewPayload,
  DocumentWindowPayload,
  HexViewPayload,
  TableColumn,
  TableRow,
  TableViewSummary,
  TableWindowPayload,
  TreeNode,
  TreeViewSummary,
  TreeWindowPayload,
  WaveformTrack,
  WaveformSignalSummary,
  WaveformViewSummary,
  WaveformWindowPayload,
} from "./types";

const THEME_ASSET_MIMES = ["image/png", "image/jpeg", "image/webp"] as const;

function themeAssetBytes(data: string, mimeType: string) {
  const match = new RegExp(`^data:${mimeType.replace("/", "\\/")};base64,([A-Za-z0-9+/]+={0,2})$`).exec(data);
  if (!match) throw new WebApiClientError("主题包资源数据无效", { status: 400, code: "invalid_theme" });
  try {
    const binary = atob(match[1]);
    return Uint8Array.from(binary, (char) => char.charCodeAt(0));
  } catch {
    throw new WebApiClientError("主题包资源数据无效", { status: 400, code: "invalid_theme" });
  }
}

function themeAssetDimensions(bytes: Uint8Array, mimeType: string): [number, number] {
  if (mimeType === "image/png" && bytes.length >= 24
    && bytes.slice(0, 8).every((value, index) => value === [137, 80, 78, 71, 13, 10, 26, 10][index])
    && bytes.slice(12, 16).every((value, index) => value === [73, 72, 68, 82][index])) {
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    return [view.getUint32(16), view.getUint32(20)];
  }
  if (mimeType === "image/jpeg" && bytes.length >= 4 && bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff) {
    let offset = 2;
    while (offset + 3 < bytes.length) {
      if (bytes[offset] !== 0xff) { offset += 1; continue; }
      while (offset < bytes.length && bytes[offset] === 0xff) offset += 1;
      const marker = bytes[offset++];
      if (marker === undefined) break;
      if (marker === 0xd8 || marker === 0xd9) continue;
      if (offset + 2 > bytes.length) break;
      const length = new DataView(bytes.buffer, bytes.byteOffset + offset, 2).getUint16(0);
      if (length < 2 || offset + length > bytes.length) break;
      if ([0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7, 0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf].includes(marker)) {
        if (length < 7) break;
        const view = new DataView(bytes.buffer, bytes.byteOffset + offset, bytes.byteLength - offset);
        return [view.getUint16(5), view.getUint16(3)];
      }
      offset += length;
    }
  }
  if (mimeType === "image/webp" && bytes.length >= 30
    && bytes.slice(0, 4).every((value, index) => value === [82, 73, 70, 70][index])
    && bytes.slice(8, 12).every((value, index) => value === [87, 69, 66, 80][index])) {
    const chunk = String.fromCharCode(...bytes.slice(12, 16));
    if (chunk === "VP8X") {
      const width = 1 + bytes[24] + (bytes[25] << 8) + (bytes[26] << 16);
      const height = 1 + bytes[27] + (bytes[28] << 8) + (bytes[29] << 16);
      return [width, height];
    }
  }
  throw new WebApiClientError("无法读取插画尺寸", { status: 400, code: "theme_asset_dimensions_invalid" });
}

async function themeAssetDescriptor(file: File): Promise<ThemeIllustrationAsset> {
  if (!THEME_ASSET_MIMES.includes(file.type as typeof THEME_ASSET_MIMES[number])) {
    throw new WebApiClientError("上传插画格式只支持 PNG、JPEG 或 WebP", { status: 400, code: "theme_asset_mime_mismatch" });
  }
  if (file.size > 4 * 1024 * 1024) {
    throw new WebApiClientError("单张插画不能超过 4 MiB", { status: 413, code: "theme_asset_too_large" });
  }
  const bytes = new Uint8Array(await file.arrayBuffer());
  const [width, height] = themeAssetDimensions(bytes, file.type);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  const hash = Array.from(new Uint8Array(digest), (value) => value.toString(16).padStart(2, "0")).join("");
  return { kind: "uploaded", assetId: `asset_${hash}`, mimeType: file.type as ThemeIllustrationAsset["mimeType"], width, height, sha256: hash };
}
import { WebBotClient } from "./webBotClient";
import { emptyCodeIntelligenceResult } from "./codeIntelligenceMapping";
import { mockBots } from "../mocks/bots";
import { buildMockCostStats } from "../mocks/costStats";
import { readMockChatScript } from "../mocks/chatScript";
import { mockChatMessages } from "../mocks/chat";
import { mockFiles } from "../mocks/files";
import {
  DEMO_MAIN_WORKDIR,
  DEMO_TEAM_WORKDIR,
} from "../mocks/demoEnvironment";
import {
  buildMockPlanExecutionMessage,
  MOCK_PLAN_PATH,
} from "../mocks/planModeData";
import { APP_VERSION } from "../theme";
import { fallbackAgents } from "../utils/defaultAgents";

const MOCK_RELEASE_URL = `https://github.com/example/cli-bridge/releases/tag/v${APP_VERSION}`;
const MOCK_PERSISTENT_TERMINAL_STORAGE_KEY = "mock-web-persistent-terminal-session";
const MEMBER_BOT_LIMIT = 10;

function mockChatId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

function emitMockUploadProgress(file: File, onProgress?: (progress: FileUploadProgress) => void) {
  onProgress?.({ uploadedBytes: 0, totalBytes: file.size, percent: 0 });
  onProgress?.({ uploadedBytes: file.size, totalBytes: file.size, percent: 100 });
}

function getMockUpdatePath(packageKind: AppUpdatePackageKind) {
  if (packageKind === "portable") return ".updates/orbit-safe-claw-windows-x64.zip";
  if (packageKind === "linux") return ".updates/orbit-safe-claw-linux-x64.tar.gz";
  if (packageKind === "linux-portable") return ".updates/orbit-safe-claw-linux-x64-portable.tgz";
  if (packageKind === "macos") return ".updates/orbit-safe-claw-macos-universal.tar.gz";
  return ".updates/orbit-safe-claw-windows-x64-installer.zip";
}

function getMockUpdatePlatform(packageKind: AppUpdatePackageKind) {
  if (packageKind === "portable") return "windows-x64-portable";
  if (packageKind === "linux") return "linux-x64";
  if (packageKind === "linux-portable") return "linux-x64-portable";
  if (packageKind === "macos") return "macos-universal";
  return "windows-x64-installer";
}

function resolveMockTerminalActionCommand(action: TerminalAction, runtimePlatform: TerminalRuntimePlatform) {
  if (runtimePlatform === "windows") return (action.windowsCommand || "").trim();
  if (runtimePlatform === "macos") return ((action.macosCommand || "").trim() || (action.linuxCommand || "").trim());
  return (action.linuxCommand || "").trim();
}

const MEMBER_CAPABILITIES: Capability[] = [
  "view_bots",
  "view_bot_status",
  "view_file_tree",
  "mutate_browse_state",
  "view_chat_history",
  "view_chat_trace",
  "read_file_content",
  "write_files",
  "chat_send",
  "terminal_exec",
  "debug_exec",
  "git_ops",
  "manage_cli_params",
  "manage_bots",
  "create_workdir_directory",
  "view_plugins",
  "run_plugins",
  "admin_ops",
];
const SUPER_ADMIN_CAPABILITIES: Capability[] = [
  ...MEMBER_CAPABILITIES, "inline_completion", "run_benchmarks", "manage_register_codes",
];
const REGISTER_CODE_BASE_CAPABILITIES: Capability[] = [
  "view_bots",
  "view_bot_status",
  "view_file_tree",
  "mutate_browse_state",
  "view_chat_history",
  "view_chat_trace",
  "read_file_content",
  "view_plugins",
];
const GUEST_CAPABILITIES: Capability[] = [
  "view_bots",
  "view_bot_status",
  "view_file_tree",
  "view_chat_history",
];
const MOCK_GIT_IGNORED_ITEMS: Record<string, string[]> = {
  main: ["dist"],
};
const MOCK_GIT_FILE_STATS = {
  additions: 0,
  deletions: 0,
  stagedAdditions: 0,
  stagedDeletions: 0,
  unstagedAdditions: 0,
  unstagedDeletions: 0,
} satisfies Pick<
  GitChangedFile,
  "additions" | "deletions" | "stagedAdditions" | "stagedDeletions" | "unstagedAdditions" | "unstagedDeletions"
>;
const MOCK_CLI_MODEL_OPTIONS = [
  "gpt-5.5",
  "gpt-5.4",
  "gpt-5.4-mini",
  "gpt-5.3-codex",
  "claude-opus-4-7",
  "claude-sonnet-4-6",
  "none",
];
const CLUSTER_MCP_TOOLS = [
  "configure_team", "cluster_status", "get_agent_tiers", "update_agent_tier", "list_agents",
  "new_agent_session", "ask_agent", "cancel_agent_task", "poll_agent_tasks", "wait_agent_messages",
];
const DEFAULT_CLUSTER = {
  enabled: false,
  writePolicy: "all_agents" as const,
  maxParallelAgents: 3,
  defaultTimeoutSeconds: 1800,
  modelTiers: { low: "", medium: "", high: "", professional: "" },
  reasoningEfforts: { low: "", medium: "", high: "", professional: "" },
  tierConfigs: {
    low: { cliType: "", cliPath: "", provider: "", model: "", reasoningEffort: "" },
    medium: { cliType: "", cliPath: "", provider: "", model: "", reasoningEffort: "" },
    high: { cliType: "", cliPath: "", provider: "", model: "", reasoningEffort: "" },
    professional: { cliType: "", cliPath: "", provider: "", model: "", reasoningEffort: "" },
  },
};

function cloneClusterTierConfigs(value?: typeof DEFAULT_CLUSTER.tierConfigs) {
  return {
    low: { ...DEFAULT_CLUSTER.tierConfigs.low, ...(value?.low || {}) },
    medium: { ...DEFAULT_CLUSTER.tierConfigs.medium, ...(value?.medium || {}) },
    high: { ...DEFAULT_CLUSTER.tierConfigs.high, ...(value?.high || {}) },
    professional: { ...DEFAULT_CLUSTER.tierConfigs.professional, ...(value?.professional || {}) },
  };
}
const DEFAULT_AGENT_CLUSTER = {
  allowCluster: true,
  allowWrite: false,
  sessionPolicy: "persistent" as const,
  timeoutSeconds: 600,
};

function defaultCliPathForType(cliType: string) {
  if (cliType === "claude") return "claude";
  if (cliType === "antigravity") return "agy";
  if (cliType === "deepseek") return "dsh";
  if (cliType === "opencode") return "opencode";
  return "codex";
}

function buildMockCliParams(cliType: string): CliParamsPayload {
  if (cliType === "claude") {
    const defaults = {
      model: null, effort: "max", yolo: false, disable_prompts: true, stream_json: true, session_id: null, extra_args: [],
    };
    return {
      cliType,
      defaults,
      params: { ...defaults, model: "claude-opus-4-7" },
      schema: {
        model: {
          type: "string", description: "模型选择", nullable: true,
          enum: MOCK_CLI_MODEL_OPTIONS.filter((id) => id === "none" || id.startsWith("claude-")),
        },
        effort: { type: "string", description: "努力程度", enum: ["max", "xhigh", "high", "medium", "low"] },
        yolo: { type: "boolean", description: "跳过权限确认" },
        disable_prompts: { type: "boolean", description: "禁用交互式提示" },
        stream_json: { type: "boolean", description: "启用 stream-json 流式输出" },
        session_id: { type: "string", description: "会话 ID", nullable: true },
        extra_args: { type: "string_list", description: "额外参数" },
      },
    };
  }
  if (cliType === "deepseek") {
    const providerOptions = [
      {
        id: "deepseek",
        label: "DeepSeek",
        defaultModel: "deepseek-flash",
        defaultReasoningEffort: "off",
        reasoningEfforts: ["none", "off", "low", "high", "max"],
      },
      {
        id: "siliconflow",
        label: "SiliconFlow",
        defaultModel: "deepseek-v4-pro",
        defaultReasoningEffort: "high",
        reasoningEfforts: ["none", "low", "high", "max"],
      },
    ];
    const modelOptionsByProvider: Record<string, CliModelOption[]> = {
      deepseek: [
        { id: "deepseek-flash", label: "DeepSeek Flash", reasoningEfforts: ["none", "off", "low", "high", "max"], defaultReasoningEffort: "off" },
        { id: "deepseek-v4-pro", label: "DeepSeek V4 Pro", reasoningEfforts: ["none", "off", "low", "high", "max"], defaultReasoningEffort: "high" },
      ],
      siliconflow: [
        { id: "deepseek-v4-pro", label: "DeepSeek V4 Pro", reasoningEfforts: ["none", "low", "high", "max"], defaultReasoningEffort: "high" },
        { id: "deepseek-chat-custom", label: "自定义模型", reasoningEfforts: ["none", "low", "high", "max"], defaultReasoningEffort: "low" },
      ],
    };
    return {
      cliType,
      params: { provider: null, model: null, reasoning_effort: null, yolo: false, extra_args: [] },
      defaults: { provider: null, model: null, reasoning_effort: null, yolo: false, extra_args: [] },
      schema: {
        provider: {
          type: "string", description: "Provider", nullable: true,
          enum: providerOptions.map((provider) => provider.id),
        },
        model: {
          type: "string", description: "模型选择", nullable: true,
          enum: ["none", "deepseek-flash", "deepseek-v4-pro"],
        },
        reasoning_effort: {
          type: "string", description: "思考深度", nullable: true,
          enum: ["none", "off", "low", "high", "max"],
        },
        yolo: { type: "boolean", description: "跳过权限确认" },
        extra_args: { type: "string_list", description: "额外参数（仅支持 --patch）" },
      },
      providerOptions,
      modelOptionsByProvider,
      selectedProvider: "deepseek",
      catalogStatus: "ready",
    };
  }
  if (cliType === "opencode") {
    const providerOptions = [
      {
        id: "openai",
        label: "openai",
        defaultModel: "gpt-6.2-sol",
        reasoningEfforts: ["low", "medium", "high", "xhigh", "max"],
      },
      {
        id: "anthropic",
        label: "anthropic",
        defaultModel: "claude-sonnet-4-6",
        reasoningEfforts: ["low", "medium", "high", "max"],
      },
    ];
    const modelOptionsByProvider: Record<string, CliModelOption[]> = {
      openai: [
        { id: "gpt-6.2-sol", label: "GPT-6.2 Sol (gpt-6.2-sol)", reasoningEfforts: ["low", "medium", "high", "xhigh", "max"] },
        { id: "gpt-5.2-pro", label: "GPT-5.2 Pro (gpt-5.2-pro)", reasoningEfforts: ["medium", "high", "xhigh"] },
      ],
      anthropic: [
        { id: "claude-sonnet-4-6", label: "Claude Sonnet 4.6 (claude-sonnet-4-6)", reasoningEfforts: ["low", "medium", "high", "max"] },
        { id: "claude-opus-4-6", label: "Claude Opus 4.6 (claude-opus-4-6)", reasoningEfforts: ["low", "medium", "high", "max"] },
      ],
    };
    return {
      cliType,
      params: { provider: null, model: null, reasoning_effort: null, yolo: false, extra_args: [] },
      defaults: { provider: null, model: null, reasoning_effort: null, yolo: false, extra_args: [] },
      schema: {
        provider: {
          type: "string", description: "Provider", nullable: true,
          enum: providerOptions.map((provider) => provider.id),
        },
        model: {
          type: "string", description: "模型选择", nullable: true,
          enum: ["none", "gpt-6.2-sol", "gpt-5.2-pro"],
        },
        reasoning_effort: {
          type: "string", description: "思考深度", nullable: true,
          enum: ["none", "minimal", "low", "medium", "high", "xhigh", "max"],
        },
        yolo: { type: "boolean", description: "跳过权限确认" },
        extra_args: { type: "string_list", description: "额外运行参数" },
      },
      providerOptions,
      modelOptionsByProvider,
      selectedProvider: "openai",
      catalogStatus: "ready",
    };
  }
  if (cliType === "antigravity") {
    const params = {
      model: "none",
      effort: "low",
      agent: "",
      sandbox: false,
      yolo: false,
      print_timeout: 0,
      extra_args: [],
    };
    return {
      cliType: "antigravity",
      params,
      defaults: { ...params, extra_args: [] },
      schema: {
        model: {
          type: "string",
          description: "模型 slug",
          nullable: true,
          enum: [
            "gemini-3.8-flash-high",
            "gemini-3.8-flash-medium",
            "gemini-3.8-flash-low",
            "claude-sonnet-4-6",
            "claude-opus-4-6-thinking",
            "gpt-oss-120b-medium",
            "none",
          ],
        },
        effort: { type: "string", description: "推理努力程度", enum: ["low", "medium", "high", "xhigh", "max"] },
        agent: { type: "string", description: "Agent", nullable: true },
        sandbox: { type: "boolean", description: "启用终端沙箱" },
        yolo: { type: "boolean", description: "跳过权限确认" },
        print_timeout: { type: "number", description: "打印模式超时时间（秒）", integer: true },
        extra_args: { type: "string_list", description: "额外参数" },
      },
    };
  }
  return {
    cliType: cliType === "codex_server" ? cliType : "codex",
    params: {
      reasoning_effort: "xhigh",
      model: "gpt-5.4",
      skip_git_check: true,
      json_output: true,
      yolo: false,
      extra_args: [],
    },
    defaults: {
      reasoning_effort: "xhigh",
      model: "gpt-5.4",
      skip_git_check: true,
      json_output: true,
      yolo: false,
      extra_args: [],
    },
    schema: {
      reasoning_effort: {
        type: "string",
        enum: ["ultra", "max", "xhigh", "high", "medium", "low"],
        description: "推理努力程度",
      },
      model: {
        type: "string",
        description: "模型选择",
        nullable: true,
        enum: MOCK_CLI_MODEL_OPTIONS,
      },
      skip_git_check: {
        type: "boolean",
        description: "跳过 Git 仓库检查",
      },
      json_output: {
        type: "boolean",
        description: "JSON 格式输出",
      },
      yolo: {
        type: "boolean",
        description: "绕过审批和沙箱",
      },
      extra_args: {
        type: "string_list",
        description: "额外参数",
      },
    },
  };
}

function cloneCliParamsPayload(payload: CliParamsPayload): CliParamsPayload {
  return {
    cliType: payload.cliType,
    params: { ...payload.params },
    defaults: { ...payload.defaults },
    schema: Object.fromEntries(
      Object.entries(payload.schema).map(([key, field]) => [
        key,
        {
          ...field,
          ...(field.enum ? { enum: [...field.enum] } : {}),
        },
      ]),
    ),
    ...(payload.providerOptions ? {
      providerOptions: payload.providerOptions.map((provider) => ({
        ...provider,
        ...(provider.modelOptions ? { modelOptions: provider.modelOptions.map((model) => ({ ...model, reasoningEfforts: model.reasoningEfforts ? [...model.reasoningEfforts] : undefined })) } : {}),
        ...(provider.reasoningEfforts ? { reasoningEfforts: [...provider.reasoningEfforts] } : {}),
      })),
    } : {}),
    ...(payload.modelOptionsByProvider ? {
      modelOptionsByProvider: Object.fromEntries(
        Object.entries(payload.modelOptionsByProvider).map(([provider, models]) => [
          provider,
          models.map((model) => ({ ...model, reasoningEfforts: model.reasoningEfforts ? [...model.reasoningEfforts] : undefined })),
        ]),
      ),
    } : {}),
    ...(payload.selectedProvider ? { selectedProvider: payload.selectedProvider } : {}),
    ...(payload.catalogStatus ? { catalogStatus: payload.catalogStatus } : {}),
    ...(payload.catalogDiagnostic ? { catalogDiagnostic: payload.catalogDiagnostic } : {}),
  };
}

function cloneCodexUsageConfig(config: CodexUsageConfig): CodexUsageConfig {
  return {
    ...config,
    currentProvider: { ...config.currentProvider },
    timeBasis: { ...config.timeBasis },
    availableRange: { ...config.availableRange },
  };
}

function cloneCodexUsageStats(stats: CodexUsageStats): CodexUsageStats {
  return {
    ...stats,
    range: { ...stats.range },
    timeBasis: { ...stats.timeBasis },
    availableRange: { ...stats.availableRange },
    rateLimitSamples: stats.rateLimitSamples.map((sample) => ({ ...sample })),
  };
}

function buildMockGitCommitMessageConfig(cliType: CliType, cliPath?: string): GitCommitMessageCliConfig {
  const payload = buildMockCliParams(cliType);
  return {
    method: "cli",
    cliType: payload.cliType,
    cliPath: cliPath?.trim() || defaultCliPathForType(payload.cliType),
    timeoutSeconds: 1800,
    params: { ...payload.params },
    defaults: { ...payload.defaults },
    schema: { ...payload.schema },
  };
}

/** Mirrors the backend: one entry per CLI, without the output-format switch the host controls. */
function buildMockTranslationCliOptions(): ChatTranslationConfig["cli_options"] {
  const options: ChatTranslationConfig["cli_options"] = {};
  for (const cliType of CLI_TYPES) {
    const { params, defaults, schema } = buildMockCliParams(cliType);
    const { json_output, stream_json, session_id, ...visibleSchema } = schema;
    options[cliType] = { params: { ...params }, defaults: { ...defaults }, schema: visibleSchema };
  }
  return options;
}

function createMockEnvItems(): EnvConfigItem[] {
  return [
    {
      key: "CLI_TYPE",
      label: "CLI 类型",
      description: "主 Bot 下次启动使用的 CLI。",
      type: "select",
      category: "basic",
      value: "codex",
      defaultValue: "codex",
      source: "env",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
      options: [
        { value: "codex", label: "codex" },
        { value: "codex_server", label: "codex server" },
        { value: "claude", label: "claude" },
        { value: "antigravity", label: "Antigravity CLI" },
        { value: "deepseek", label: "DeepSeek Harness" },
        { value: "opencode", label: "OpenCode" },
      ],
    },
    {
      key: "CLI_PATH",
      label: "CLI 路径",
      description: "CLI 可执行文件名或绝对路径。",
      type: "path",
      category: "basic",
      value: "codex",
      defaultValue: "codex",
      source: "env",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "CLI_MODEL_OPTIONS",
      label: "模型选项表",
      description: "按 CLI 类型填写模型候选值的 JSON 对象。",
      type: "json",
      category: "basic",
      value: "{}",
      defaultValue: "{}",
      source: "default",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "CLI_GLOBAL_EXTRA_ARGS",
      label: "全局 CLI 额外参数",
      description: "按 CLI 类型填写额外参数数组的 JSON 对象。",
      type: "json",
      category: "basic",
      value: "{}",
      defaultValue: "{}",
      source: "default",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "MODEL_PRICES_FILE",
      label: "模型价格 CSV",
      description: "留空时使用内置模型价格表。",
      type: "path",
      category: "basic",
      value: "",
      defaultValue: "",
      source: "default",
      sensitive: false,
      masked: false,
      restartRequired: false,
      rebuildRequired: false,
    },
    {
      key: "TELEGRAM_ENABLED",
      label: "启用 Telegram",
      description: "启用单 Bot Telegram 接入；修改后需重启应用。",
      type: "boolean",
      category: "telegram",
      value: false,
      defaultValue: false,
      source: "default",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "TELEGRAM_BOT_TOKEN",
      label: "Telegram Bot Token",
      description: "由 BotFather 创建的 Telegram Bot Token。",
      type: "password",
      category: "telegram",
      value: "",
      defaultValue: "",
      source: "default",
      sensitive: true,
      masked: true,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "TELEGRAM_ALLOWED_USER_IDS",
      label: "Telegram 用户白名单",
      description: "允许操作 Telegram Bot 的数字用户 ID，逗号分隔；留空时关闭接入。",
      type: "csv",
      category: "telegram",
      value: [],
      defaultValue: [],
      source: "default",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "TELEGRAM_BROADCAST_COMPLETIONS",
      label: "Telegram 最终回复广播",
      description: "将 Web 或 Telegram 最终回复广播到 Telegram；修改后需重启应用。",
      type: "boolean",
      category: "telegram",
      value: false,
      defaultValue: false,
      source: "default",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "WEIXIN_ENABLED",
      label: "启用个人微信",
      description: "启用个人微信消息网关；修改后需重启应用。",
      type: "boolean",
      category: "weixin",
      value: false,
      defaultValue: false,
      source: "default",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "WEIXIN_ACCOUNT_ID",
      label: "微信 iLink 账号 ID",
      description: "扫码登录成功后由 iLink 返回的 Bot 账号 ID。",
      type: "string",
      category: "weixin",
      value: "",
      defaultValue: "",
      source: "default",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "WEIXIN_TOKEN",
      label: "微信 iLink Token",
      description: "扫码登录成功后保存的敏感 Token。",
      type: "password",
      category: "weixin",
      value: "",
      defaultValue: "",
      source: "default",
      sensitive: true,
      masked: true,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "WEIXIN_BASE_URL",
      label: "微信 iLink 地址",
      description: "iLink Bot API 基础地址。",
      type: "string",
      category: "weixin",
      value: "https://ilinkai.weixin.qq.com",
      defaultValue: "https://ilinkai.weixin.qq.com",
      source: "default",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "WEIXIN_ALLOWED_USER_IDS",
      label: "微信私聊白名单",
      description: "允许发送私聊文本的微信用户 ID，逗号分隔。",
      type: "csv",
      category: "weixin",
      value: [],
      defaultValue: [],
      source: "default",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "WORKING_DIR",
      label: "默认工作目录",
      description: "只影响主 Bot 下次启动默认值。",
      type: "path",
      category: "basic",
      value: DEMO_MAIN_WORKDIR,
      defaultValue: DEMO_MAIN_WORKDIR,
      source: "env",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "WEB_HOST",
      label: "Web 监听地址",
      description: "Web 服务监听 host。",
      type: "string",
      category: "web",
      value: "127.0.0.1",
      defaultValue: "127.0.0.1",
      source: "env",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "TCB_CODEX_SERVER_VOICE_ENABLED",
      label: "Codex server 语音",
      description: "启用 codex_server 语音入口；保存后需重启 Web 服务。",
      type: "boolean",
      category: "web",
      value: false,
      defaultValue: false,
      source: "default",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "WEB_PORT",
      label: "Web 端口",
      description: "Web 服务监听端口。",
      type: "number",
      category: "web",
      value: 8765,
      defaultValue: 8765,
      source: "env",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "WEB_ALLOWED_ORIGINS",
      label: "允许来源",
      description: "CORS 来源，逗号分隔。",
      type: "csv",
      category: "web",
      value: ["http://127.0.0.1:3000"],
      defaultValue: [],
      source: "env",
      sensitive: false,
      masked: false,
      restartRequired: false,
      rebuildRequired: false,
    },
    {
      key: "TCB_NODE_ID",
      label: "节点 ID",
      description: "Hub 固定公网转发节点 ID。",
      type: "string",
      category: "web",
      value: "demo-node",
      defaultValue: "",
      source: "env",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "WEB_BASE_PATH",
      label: "Web 子路径",
      description: "空或 /node/<节点 ID>。",
      type: "string",
      category: "web",
      value: "",
      defaultValue: "",
      source: "env",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: true,
    },
    {
      key: "TCB_LSP_ENABLED",
      label: "启用语言服务",
      description: "启用语言服务器发现与代码导航。",
      type: "boolean",
      category: "language-server",
      value: false,
      defaultValue: false,
      source: "default",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "VITE_BASE_PATH",
      label: "前端资源子路径",
      description: "留空则跟随 WEB_BASE_PATH。",
      type: "string",
      category: "frontend",
      value: "",
      defaultValue: "",
      source: "env",
      sensitive: false,
      masked: false,
      restartRequired: false,
      rebuildRequired: true,
    },
    {
      key: "VITE_API_BASE_URL",
      label: "前端 API 子路径",
      description: "留空则跟随 WEB_BASE_PATH。",
      type: "string",
      category: "frontend",
      value: "",
      defaultValue: "",
      source: "env",
      sensitive: false,
      masked: false,
      restartRequired: false,
      rebuildRequired: true,
    },
    {
      key: "WEB_FIXED_PUBLIC_FORWARD_ENABLED",
      label: "固定公网转发",
      description: "启用 Hub 固定公网转发。",
      type: "boolean",
      category: "tunnel",
      value: false,
      defaultValue: false,
      source: "env",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "WEB_FIXED_PUBLIC_FORWARD_URL",
      label: "固定公网入口",
      description: "Hub 公网入口 URL。",
      type: "string",
      category: "tunnel",
      value: "",
      defaultValue: "",
      source: "env",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "TCB_HUB_FRPS_PORT",
      label: "Hub frps 端口",
      description: "Hub 分配给 frpc 连接 frps 的端口，不是公网 HTTP 访问端口。",
      type: "number",
      category: "tunnel",
      value: "",
      defaultValue: "",
      source: "env",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "TCB_HUB_NODE_TOKEN",
      label: "Hub 节点授权码",
      description: "Hub 分配给本节点的授权码。",
      type: "password",
      category: "tunnel",
      value: "",
      defaultValue: "",
      source: "env",
      sensitive: true,
      masked: true,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "WEB_TUNNEL_MODE",
      label: "Tunnel 模式",
      description: "保存后需重启或手动重启 tunnel。",
      type: "select",
      category: "tunnel",
      value: "cloudflare_quick",
      defaultValue: "disabled",
      source: "env",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
      options: [
        { value: "disabled", label: "disabled" },
        { value: "cloudflare_quick", label: "cloudflare_quick" },
      ],
    },
    {
      key: "APP_UPDATE_REPOSITORY",
      label: "更新源地址",
      description: "完整 HTTP(S) 最新 Release 接口地址，或 GitHub 仓库地址；兼容 owner/repo。自定义接口需返回 GitHub Releases 格式的 JSON。",
      type: "string",
      category: "updates",
      value: "https://github.com/Augustusjk2008/telegram-cli-bot",
      defaultValue: "https://github.com/Augustusjk2008/telegram-cli-bot",
      source: "example",
      sensitive: false,
      masked: false,
      restartRequired: true,
      rebuildRequired: false,
    },
    {
      key: "CHAT_COMPLETION_NOTIFY_ENABLED",
      label: "聊天完成通知",
      description: "聊天完成后是否发送通知。",
      type: "boolean",
      category: "notifications",
      value: true,
      defaultValue: true,
      source: "default",
      sensitive: false,
      masked: false,
      restartRequired: false,
      rebuildRequired: false,
    },
    {
      key: "PUSHPLUS_ENABLED",
      label: "PushPlus 开关",
      description: "是否启用 PushPlus 推送。",
      type: "boolean",
      category: "notifications",
      value: true,
      defaultValue: false,
      source: "env",
      sensitive: false,
      masked: false,
      restartRequired: false,
      rebuildRequired: false,
    },
    {
      key: "PUSHPLUS_TOKEN",
      label: "PushPlus Token",
      description: "推送通知 token。",
      type: "password",
      category: "notifications",
      value: "",
      defaultValue: "",
      source: "env",
      sensitive: true,
      masked: true,
      restartRequired: false,
      rebuildRequired: false,
    },
    {
      key: "PUSHPLUS_TOPIC",
      label: "PushPlus Topic",
      description: "PushPlus 群组 topic。",
      type: "string",
      category: "notifications",
      value: "",
      defaultValue: "",
      source: "default",
      sensitive: false,
      masked: false,
      restartRequired: false,
      rebuildRequired: false,
    },
    {
      key: "TCB_DIAG_ENABLED",
      label: "诊断日志",
      description: "开启后重新加载 .env 生效。",
      type: "boolean",
      category: "diagnostics",
      value: false,
      defaultValue: false,
      source: "env",
      sensitive: false,
      masked: false,
      restartRequired: false,
      rebuildRequired: false,
    },
    {
      key: "VITE_CHAT_TRACE_PREVIEW_MAX_LINES",
      label: "Trace 预览行数",
      description: "前端构建项，保存后需重新 build。",
      type: "number",
      category: "frontend",
      value: 5,
      defaultValue: 5,
      source: "example",
      sensitive: false,
      masked: false,
      restartRequired: false,
      rebuildRequired: true,
    },
    {
      key: "TCB_STORAGE_MIGRATION_WORKERS",
      label: "存储迁移并行数",
      description: "存储迁移时同时处理的文件任务数，范围为 1 到 4。",
      type: "number",
      category: "advanced",
      value: 2,
      defaultValue: 2,
      source: "default",
      sensitive: false,
      masked: false,
      restartRequired: false,
      rebuildRequired: false,
    },
  ];
}

function cloneEnvItem(item: EnvConfigItem): EnvConfigItem {
  return {
    ...item,
    value: Array.isArray(item.value) ? [...item.value] : item.value,
    defaultValue: Array.isArray(item.defaultValue) ? [...item.defaultValue] : item.defaultValue,
    options: item.options?.map((option) => ({ ...option })),
    validation: item.validation ? { ...item.validation } : undefined,
  };
}

function mockTerminalStorageKey(ownerId: string) {
  return `${MOCK_PERSISTENT_TERMINAL_STORAGE_KEY}:${ownerId || "default"}`;
}

function readMockPersistentTerminalSnapshot(ownerId = ""): PersistentTerminalSnapshot {
  if (typeof localStorage === "undefined") {
    return {
      started: false,
      closed: false,
      cwd: "",
      ptyMode: null,
      connectionText: "未启动",
      lastSeq: 0,
    };
  }
  try {
    const raw = localStorage.getItem(mockTerminalStorageKey(ownerId))
      || (ownerId ? null : localStorage.getItem(MOCK_PERSISTENT_TERMINAL_STORAGE_KEY));
    if (!raw) {
      return {
        started: false,
        closed: false,
        cwd: "",
        ptyMode: null,
        connectionText: "未启动",
        lastSeq: 0,
      };
    }
    const parsed = JSON.parse(raw) as Partial<PersistentTerminalSnapshot>;
    return {
      started: Boolean(parsed.started),
      closed: Boolean(parsed.closed),
      cwd: typeof parsed.cwd === "string" ? parsed.cwd : "",
      ptyMode: typeof parsed.ptyMode === "boolean" ? parsed.ptyMode : null,
      connectionText: typeof parsed.connectionText === "string" ? parsed.connectionText : "未启动",
      lastSeq: typeof parsed.lastSeq === "number" ? parsed.lastSeq : 0,
    };
  } catch {
    return {
      started: false,
      closed: false,
      cwd: "",
      ptyMode: null,
      connectionText: "未启动",
      lastSeq: 0,
    };
  }
}

function writeMockPersistentTerminalSnapshot(snapshot: PersistentTerminalSnapshot, ownerId = "") {
  if (typeof localStorage === "undefined") {
    return;
  }
  localStorage.setItem(mockTerminalStorageKey(ownerId), JSON.stringify(snapshot));
}

function cloneRegisterCodeGrant(grant: RegisterCodeGrant): RegisterCodeGrant {
  return { capabilities: [...grant.capabilities], allowedBots: [...grant.allowedBots] };
}

function cloneRegisterCodeItem(item: RegisterCodeItem): RegisterCodeItem {
  return {
    ...item,
    usage: [...item.usage],
    grant: item.grant ? cloneRegisterCodeGrant(item.grant) : null,
  };
}

function resolveMemberCapabilities(username: string) {
  return username.trim() === "127.0.0.1"
    ? [...SUPER_ADMIN_CAPABILITIES]
    : [...MEMBER_CAPABILITIES];
}

function buildMockWaveformTracks(): WaveformTrack[] {
  return [
    {
      signalId: "tb.clk",
      label: "tb.clk",
      width: 1,
      segments: [
        { start: 0, end: 5, value: "0" },
        { start: 5, end: 10, value: "1" },
        { start: 10, end: 15, value: "0" },
        { start: 15, end: 20, value: "1" },
        { start: 20, end: 25, value: "0" },
        { start: 25, end: 30, value: "1" },
        { start: 30, end: 35, value: "0" },
        { start: 35, end: 40, value: "1" },
        { start: 40, end: 45, value: "0" },
        { start: 45, end: 50, value: "1" },
        { start: 50, end: 55, value: "0" },
        { start: 55, end: 60, value: "1" },
        { start: 60, end: 65, value: "0" },
        { start: 65, end: 70, value: "1" },
        { start: 70, end: 75, value: "0" },
        { start: 75, end: 80, value: "1" },
        { start: 80, end: 85, value: "0" },
        { start: 85, end: 90, value: "1" },
        { start: 90, end: 95, value: "0" },
        { start: 95, end: 100, value: "1" },
        { start: 100, end: 105, value: "0" },
        { start: 105, end: 110, value: "1" },
        { start: 110, end: 115, value: "0" },
        { start: 115, end: 120, value: "1" },
      ],
    },
    {
      signalId: "tb.rst_n",
      label: "tb.rst_n",
      width: 1,
      segments: [
        { start: 0, end: 10, value: "0" },
        { start: 10, end: 120, value: "1" },
      ],
    },
    {
      signalId: "tb.counter",
      label: "tb.counter",
      width: 4,
      segments: [
        { start: 0, end: 15, value: "0000" },
        { start: 15, end: 25, value: "0001" },
        { start: 25, end: 35, value: "0010" },
        { start: 35, end: 45, value: "0011" },
        { start: 45, end: 55, value: "0100" },
        { start: 55, end: 65, value: "0101" },
        { start: 65, end: 75, value: "0110" },
        { start: 75, end: 85, value: "0111" },
        { start: 85, end: 95, value: "1000" },
        { start: 95, end: 105, value: "1001" },
        { start: 105, end: 115, value: "1010" },
        { start: 115, end: 120, value: "1011" },
      ],
    },
  ];
}

function buildMockWaveformSummary(sourcePath: string): WaveformViewSummary {
  const tracks = buildMockWaveformTracks();
  const generatedSignals: WaveformSignalSummary[] = Array.from({ length: 179 }, (_, index) => {
    const signalId = `tb.dut.signal_${String(index + 1).padStart(3, "0")}`;
    return {
      signalId,
      label: signalId,
      scopeParts: ["tb", "dut"],
      name: `signal_${String(index + 1).padStart(3, "0")}`,
      width: index % 4 === 0 ? 8 : 1,
      kind: index % 4 === 0 ? "bus" as const : "scalar" as const,
      recorded: false,
      changeCount: 0,
      firstChangeTime: null,
      lastChangeTime: null,
    };
  });
  const bins = Array.from({ length: 24 }, (_, index) => ({
    start: index * 5,
    end: (index + 1) * 5,
    activeSignalCount: index % 3 === 0 ? 3 : 2,
    transitionCount: index % 3 === 0 ? 8 : 4,
  }));
  return {
    path: sourcePath,
    timescale: "1ns",
    startTime: 0,
    endTime: 120,
    display: {
      defaultZoom: 1,
      zoomLevels: [0.5, 0.75, 1, 1.5, 2, 3, 4],
      showTimeAxis: true,
      busStyle: "cross",
      labelWidth: 220,
      minWaveWidth: 840,
      pixelsPerTime: 18,
      axisHeight: 42,
      trackHeight: 64,
    },
    signals: tracks.map((track): WaveformSignalSummary => ({
      signalId: track.signalId,
      label: track.label,
      scopeParts: track.label.split(".").slice(0, -1),
      name: track.label.split(".").pop() || track.label,
      width: track.width,
      kind: track.width > 1 ? "bus" : "scalar",
      recorded: true,
      changeCount: track.segments.length,
      firstChangeTime: track.segments[0]?.start ?? null,
      lastChangeTime: track.segments.at(-1)?.end ?? null,
    })).concat(generatedSignals),
    defaultSignalIds: tracks.map((track) => track.signalId),
    overview: { bins },
    indexStats: {
      fileSizeBytes: 32716967,
      declaredSignalCount: 182,
      recordedSignalCount: 3,
      totalChangeCount: tracks.reduce((total, track) => total + track.segments.length, 0),
      indexCacheHit: true,
      indexBuildMs: 0,
    },
    lodEnabled: true,
    log: {
      logPath: `${sourcePath}.vivado.log`,
      testStatus: "pass",
      testName: "tb_uart_rx_tolerance",
      finishTime: 120,
      elapsed: 1.4,
      events: [
        { id: "line-12", kind: "pass", message: "TEST_PASS", line: 12, simTime: 120, tags: ["fast_out"] },
        { id: "line-18", kind: "warning", message: "VCD pattern not found", line: 18, simTime: null, tags: [] },
      ],
      missingSignals: [generatedSignals[0].signalId],
      warnings: ["部分信号未记录"],
    },
  };
}

const TIMING_COLUMNS: TableColumn[] = [
  { id: "endpoint", title: "Endpoint" },
  { id: "slack", title: "Slack", kind: "number", align: "right", sortable: true },
];

const TIMING_ROWS: TableRow[] = [
  {
    id: "path-1",
    cells: { endpoint: "rx_data", slack: -0.132 },
    actions: [{ id: "export-row", label: "导出行", target: "plugin", location: "row" }],
  },
  {
    id: "path-2",
    cells: { endpoint: "tx_data", slack: -0.081 },
    actions: [{ id: "export-row", label: "导出行", target: "plugin", location: "row" }],
  },
  {
    id: "path-3",
    cells: { endpoint: "ctrl_state", slack: 0.014 },
    actions: [{ id: "export-row", label: "导出行", target: "plugin", location: "row" }],
  },
];

function clonePluginActions(actions: PluginAction[] | undefined) {
  return (actions || []).map((action) => ({
    ...action,
    payload: action.payload ? { ...action.payload } : undefined,
    confirm: action.confirm ? { ...action.confirm } : undefined,
    hostAction: action.hostAction ? { ...action.hostAction } as HostEffect : undefined,
  }));
}

function buildPluginPermissions(
  permissions: Partial<PluginSummary["runtime"]["permissions"]> = {},
): PluginSummary["runtime"]["permissions"] {
  return {
    workspaceRead: false,
    workspaceList: false,
    workspaceWrite: false,
    tempArtifacts: false,
    ...permissions,
  };
}

type MockPluginMarketEntry = Omit<PluginMarketPlugin, "installed" | "updateAvailable" | "latestVersion">;

function mockMarketVersion(
  version: string,
  overrides: Partial<PluginMarketVersion> = {},
): PluginMarketVersion {
  return {
    version,
    channel: "stable",
    publishedAt: "",
    changelog: "",
    yanked: false,
    compatible: true,
    incompatibleReason: "",
    permissions: buildPluginPermissions({ workspaceRead: true }),
    packageSize: 48_000,
    ...overrides,
  };
}

const MOCK_PLUGIN_MARKET_ENTRIES: MockPluginMarketEntry[] = [
  {
    id: "vivado-waveform",
    name: "Vivado Waveform",
    summary: "Vivado/HDL 波形预览，支持 VCD 与 FST。",
    description: "在工作台中打开 VCD/FST 波形文件，支持信号搜索、缩放和光标测量。",
    publisher: "Orbit",
    homepage: "https://www.rnncode.cn/plugins/vivado-waveform",
    license: "MIT",
    categories: ["hdl"],
    fileExtensions: [".vcd", ".fst"],
    iconUrl: "",
    versions: [
      mockMarketVersion("0.2.0", {
        publishedAt: "2026-12-10T08:00:00Z",
        changelog: "新增 FST 支持\n修复大文件缩放卡顿",
        permissions: buildPluginPermissions({ workspaceRead: true, tempArtifacts: true }),
        packageSize: 1_572_864,
      }),
      mockMarketVersion("0.1.0", { publishedAt: "2026-10-02T08:00:00Z", changelog: "首个版本", packageSize: 1_258_291 }),
    ],
  },
  {
    id: "csv-preview",
    name: "CSV Preview",
    summary: "以表格预览 CSV/TSV 文件。",
    description: "按需分页加载大型 CSV/TSV 文件，支持列排序与筛选。",
    publisher: "Orbit",
    homepage: "",
    license: "Apache-2.0",
    categories: ["data"],
    fileExtensions: [".csv", ".tsv"],
    iconUrl: "",
    versions: [
      mockMarketVersion("0.4.0-beta.1", {
        channel: "beta",
        publishedAt: "2026-12-15T08:00:00Z",
        changelog: "试验性的列统计视图",
        permissions: buildPluginPermissions({ workspaceRead: true, workspaceList: true }),
      }),
      mockMarketVersion("0.3.0", {
        publishedAt: "2026-12-01T08:00:00Z",
        changelog: "支持 TSV\n列宽自适应",
        permissions: buildPluginPermissions({ workspaceRead: true, workspaceList: true }),
        packageSize: 262_144,
      }),
      mockMarketVersion("0.2.0", { publishedAt: "2026-11-01T08:00:00Z", changelog: "编码识别有误", yanked: true }),
    ],
  },
  {
    id: "timing-report",
    name: "Timing Report",
    summary: "结构化 timing 表格视图。",
    description: "解析 Vivado timing 报告并以表格展示关键路径。",
    publisher: "Orbit",
    homepage: "",
    license: "MIT",
    categories: ["hdl"],
    fileExtensions: [".rpt"],
    iconUrl: "",
    versions: [
      mockMarketVersion("0.2.0", { publishedAt: "2026-11-20T08:00:00Z", changelog: "支持 hold 路径" }),
      mockMarketVersion("0.1.0", { publishedAt: "2026-09-12T08:00:00Z", changelog: "首个版本" }),
    ],
  },
  {
    id: "cuda-profiler",
    name: "CUDA Profiler",
    summary: "查看 Nsight Systems 性能报告。",
    description: "解析 .nsys-rep 报告并展示内核时间线。",
    publisher: "Orbit",
    homepage: "",
    license: "MIT",
    categories: ["profiling"],
    fileExtensions: [".nsys-rep"],
    iconUrl: "",
    versions: [
      mockMarketVersion("0.1.0", {
        publishedAt: "2026-12-05T08:00:00Z",
        changelog: "首个版本",
        compatible: false,
        incompatibleReason: "需要 Windows x86-64 主机，当前主机为 linux-x86_64",
        packageSize: null,
      }),
    ],
  },
];

const MOCK_PLUGIN_MARKET_STAGES: PluginMarketOperation["stage"][] = ["downloading", "verifying", "dependencies", "activating"];

function compareMockVersions(left: string, right: string) {
  const parse = (value: string) => {
    const [core, pre = ""] = value.split("-", 2);
    return { parts: core.split(".").map((part) => Number.parseInt(part, 10) || 0), pre };
  };
  const a = parse(left);
  const b = parse(right);
  for (let index = 0; index < Math.max(a.parts.length, b.parts.length); index += 1) {
    const diff = (a.parts[index] || 0) - (b.parts[index] || 0);
    if (diff) return diff;
  }
  if (a.pre === b.pre) return 0;
  if (!a.pre) return 1;
  if (!b.pre) return -1;
  return a.pre < b.pre ? -1 : 1;
}

function cloneMockMarketOperation(operation: PluginMarketOperation): PluginMarketOperation {
  return {
    ...operation,
    progress: operation.progress ? { ...operation.progress } : null,
    items: operation.items.map((item) => ({ ...item, error: item.error ? { ...item.error } : null })),
    log: [...operation.log],
    error: operation.error ? { ...operation.error } : null,
  };
}

function clonePromptPresets(presets: PromptPreset[] = []) {
  return presets.map((preset) => ({ ...preset }));
}

function buildMockTimingRows(offset: number, limit: number, query = "", sort?: { columnId?: string; direction?: string }) {
  let rows = TIMING_ROWS.filter((row) =>
    !query.trim() || String(row.cells.endpoint || "").toLowerCase().includes(query.trim().toLowerCase()),
  );
  if (sort?.columnId === "slack") {
    rows = [...rows].sort((left, right) => {
      const diff = Number(left.cells.slack || 0) - Number(right.cells.slack || 0);
      return sort.direction === "desc" ? -diff : diff;
    });
  }
  return rows.slice(offset, offset + limit).map((row) => ({
    ...row,
    cells: { ...row.cells },
    actions: clonePluginActions(row.actions),
  }));
}

function buildMockTimingSummary(defaultPageSize = 2): TableViewSummary {
  return {
    columns: TIMING_COLUMNS.map((column) => ({ ...column })),
    totalRows: TIMING_ROWS.length,
    defaultPageSize,
    actions: [{ id: "export-all", label: "导出 CSV", target: "plugin", location: "toolbar", variant: "primary" }],
  };
}

function cloneTreeNodes(nodes: TreeNode[]): TreeNode[] {
  return nodes.map((node) => ({
    ...node,
    actions: clonePluginActions(node.actions),
    children: node.children ? cloneTreeNodes(node.children) : undefined,
  }));
}

function buildMockTreeRoots(): TreeNode[] {
  return [
    {
      id: "top",
      label: "top",
      kind: "folder",
      badges: [{ text: "root" }],
      hasChildren: true,
      expandable: true,
      actions: [{ id: "open-source", label: "打开源码", target: "plugin", location: "node" }],
    },
    {
      id: "tb_uart",
      label: "tb_uart",
      kind: "symbol",
      secondaryText: "uart block",
      expandable: false,
      actions: [{ id: "copy-name", label: "复制名", target: "host", location: "node", hostAction: { type: "copy_text", text: "tb_uart" } }],
    },
  ];
}

function buildMockTreeChildren(nodeId: string): TreeNode[] {
  if (nodeId === "top") {
    return [
      {
        id: "top.u_core",
        label: "u_core",
        kind: "symbol",
        expandable: false,
        actions: [{ id: "open-source", label: "打开源码", target: "plugin", location: "node" }],
      },
      {
        id: "top.u_mem",
        label: "u_mem",
        kind: "symbol",
        expandable: false,
        actions: [{ id: "copy-name", label: "复制名", target: "host", location: "node", hostAction: { type: "copy_text", text: "u_mem" } }],
      },
    ];
  }
  return [];
}

function buildMockTreeSummary(): TreeViewSummary {
  return {
    roots: cloneTreeNodes(buildMockTreeRoots()),
    searchable: true,
    searchPlaceholder: "搜索层级",
    actions: [
      {
        id: "open-timing",
        label: "打开 Timing",
        target: "host",
        location: "toolbar",
        hostAction: {
          type: "open_plugin_view",
          pluginId: "timing-report",
          viewId: "timing-table",
          title: "timing.rpt",
          input: { path: "reports/timing.rpt" },
        },
      },
    ],
  };
}

function buildMockWordSections(): Array<DocumentWindowPayload & { title: string; headingLevel: number }> {
  return [{
    sectionId: "section-1", title: "项目路线图", headingLevel: 1,
    blocks: [
      { type: "heading", level: 1, runs: [{ text: "项目路线图" }] },
      { type: "paragraph", runs: [{ text: "目标：" }, { text: "先打通 document renderer", bold: true }] },
      { type: "list_item", ordered: false, depth: 0, marker: "•", runs: [{ text: "支持标题和段落" }] },
      { type: "list_item", ordered: false, depth: 0, marker: "•", runs: [{ text: "支持列表和表格" }] },
    ],
  }, {
    sectionId: "section-2", title: "交付物", headingLevel: 2,
    blocks: [
      { type: "heading", level: 2, runs: [{ text: "交付物" }] },
      {
        type: "image",
        artifactId: "artifact-docx-image-1",
        filename: "image1.png",
        contentType: "image/png",
        alt: "系统架构图",
        title: "系统架构",
        widthPx: 320,
        heightPx: 160,
      },
      {
        type: "table",
        rows: [
          { cells: [{ runs: [{ text: "交付物" }] }, { runs: [{ text: "状态" }] }] },
          { cells: [{ runs: [{ text: "MVP" }] }, { runs: [{ text: "开发中" }] }] },
        ],
      },
    ],
  }];
}

function buildMockPdfDocumentPayload(sourcePath: string): DocumentViewPayload {
  return {
    path: sourcePath,
    title: "Project Roadmap",
    statsText: "1 页 · 2 段",
    blocks: [
      { type: "heading", level: 1, runs: [{ text: "Project Roadmap" }] },
      { type: "paragraph", runs: [{ text: "Current status: in progress." }] },
      { type: "paragraph", runs: [{ text: "Deliver text PDF preview first." }] },
    ],
  };
}

const MOCK_XLSX_SHEETS = [
  { id: "sheet-1", title: "Summary", rows: [["Milestone", "Status"], ["Renderer", "Done"], ["Plugin", "In Progress"]] },
  { id: "sheet-2", title: "Owners", rows: [["Area", "Owner"], ["Frontend", "Kai"]] },
];

function buildMockXlsxWindow(request: PluginViewWindowRequest, defaultPageSize: number): TableWindowPayload {
  const sheet = MOCK_XLSX_SHEETS.find((item) => item.id === (request.sheetId ?? MOCK_XLSX_SHEETS[0].id));
  if (!sheet) {
    throw new Error(`工作表不存在: ${String(request.sheetId)}`);
  }
  const letters = Array.from({ length: Math.max(...sheet.rows.map((row) => row.length)) }, (_, index) => String.fromCharCode(65 + index));
  const columns: TableColumn[] = [
    { id: "__row", title: "行", align: "right", sortable: true },
    ...letters.map((letter) => ({ id: letter, title: letter, sortable: true })),
  ];
  const query = String(request.query || "").trim().toLocaleLowerCase();
  const rows = sheet.rows
    .map((cells, index) => ({
      id: `row-${index + 1}`,
      cells: { __row: index + 1, ...Object.fromEntries(letters.map((letter, column) => [letter, cells[column] ?? ""])) },
    }))
    .filter((row) => !query || letters.some((letter) => String(row.cells[letter]).toLocaleLowerCase().includes(query)));
  const offset = Number(request.offset || 0);
  const limit = Number(request.limit || defaultPageSize);
  return { sheetId: sheet.id, columns, offset, limit, totalRows: rows.length, rows: rows.slice(offset, offset + limit), appliedSort: null };
}

function buildMockHexPayload(sourcePath: string): HexViewPayload {
  return {
    path: sourcePath,
    fileSizeBytes: 20,
    previewBytes: 16,
    bytesPerRow: 8,
    truncated: true,
    statsText: "20 B · preview 16 B",
    entropyBuckets: [
      { index: 0, startOffset: 0, endOffset: 8, entropy: 0.1 },
      { index: 1, startOffset: 8, endOffset: 16, entropy: 0.9 },
    ],
    rows: [
      { offset: 0, hex: ["00", "41", "42", "7F", "80", "FF", "20", "2E"], ascii: ".AB... ." },
      { offset: 8, hex: ["48", "65", "78", "21"], ascii: "Hex!" },
    ],
  };
}

function buildRepoOutlineFileNode(path: string, symbolCount?: number): TreeNode {
  const parts = path.split("/");
  const label = parts[parts.length - 1] || path;
  const parent = parts.slice(0, -1).join("/");
  return {
    id: `file:${path}`,
    label,
    kind: "file",
    secondaryText: parent,
    badges: typeof symbolCount === "number" ? [{ text: `${symbolCount} symbols` }] : undefined,
    hasChildren: path === "bot/web/api_service.py",
    expandable: path === "bot/web/api_service.py",
    payload: { path, nodeType: "file" },
    actions: [
      {
        id: "open-file",
        label: "打开文件",
        target: "host",
        location: "node",
        hostAction: { type: "open_file", path },
      },
    ],
  };
}

function buildRepoOutlineDirNode(path: string): TreeNode {
  const parts = path.split("/");
  const label = parts[parts.length - 1] || path;
  const parent = parts.slice(0, -1).join("/");
  return {
    id: `dir:${path}`,
    label,
    kind: "folder",
    secondaryText: parent,
    hasChildren: true,
    expandable: true,
    payload: { path, nodeType: "directory" },
  };
}

function buildRepoOutlineSymbolNode(): TreeNode {
  return {
    id: "symbol:bot/web/api_service.py:run_cli_chat:184",
    label: "run_cli_chat",
    kind: "function",
    secondaryText: "function · line 184",
    payload: {
      path: "bot/web/api_service.py",
      line: 184,
      symbol: "run_cli_chat",
      nodeType: "symbol",
    },
    actions: [
      {
        id: "jump-definition",
        label: "跳到定义",
        target: "host",
        location: "node",
        hostAction: { type: "open_file", path: "bot/web/api_service.py", line: 184 },
      },
    ],
  };
}

function normalizeRepoOutlineRoot(rootPath = ""): string {
  const normalized = rootPath.trim().replace(/\\/g, "/").replace(/\/+$/g, "");
  if (!normalized || normalized === ".") {
    return "";
  }
  if (normalized === "bot" || normalized.startsWith("bot/")) {
    return normalized;
  }
  const botIndex = normalized.lastIndexOf("/bot");
  if (botIndex >= 0) {
    return normalized.slice(botIndex + 1);
  }
  return "";
}

function buildRepoOutlineRoots(rootPath = ""): TreeNode[] {
  const root = normalizeRepoOutlineRoot(rootPath);
  if (root === "bot") {
    return [buildRepoOutlineDirNode("bot/web")];
  }
  if (root === "bot/web") {
    return [buildRepoOutlineFileNode("bot/web/api_service.py", 1)];
  }
  return [
    buildRepoOutlineDirNode("bot"),
    buildRepoOutlineFileNode("README.md"),
  ];
}

function buildRepoOutlineChildren(nodeId: string): TreeNode[] {
  if (nodeId === "dir:bot") {
    return [buildRepoOutlineDirNode("bot/web")];
  }
  if (nodeId === "dir:bot/web") {
    return [buildRepoOutlineFileNode("bot/web/api_service.py", 1)];
  }
  if (nodeId === "file:bot/web/api_service.py") {
    return [buildRepoOutlineSymbolNode()];
  }
  return [];
}

function buildRepoOutlineSearch(query: string, rootPath = ""): TreeWindowPayload {
  const keyword = query.trim().toLowerCase();
  const root = normalizeRepoOutlineRoot(rootPath);
  if (!keyword) {
    const roots = buildRepoOutlineRoots(root);
    return {
      op: "search",
      nodes: cloneTreeNodes(roots),
      statsText: repoOutlineStatsText(root),
    };
  }
  const canMatchApiFile = !root || "bot/web/api_service.py".startsWith(root);
  const matchesApiFile = canMatchApiFile && [
    "bot/web/api_service.py",
    "api_service.py",
    "web",
    "bot",
    "run_cli_chat",
  ].some((value) => value.toLowerCase().includes(keyword));
  const matchesReadme = !root && ["readme.md", "readme"].some((value) => value.includes(keyword));

  const nodes: TreeNode[] = [];
  if (matchesApiFile) {
    const fileNode = buildRepoOutlineFileNode("bot/web/api_service.py", 1);
    fileNode.children = keyword.includes("run") || keyword.includes("chat") || keyword.includes("api") || keyword.includes("web")
      ? [buildRepoOutlineSymbolNode()]
      : [];
    nodes.push(fileNode);
  }
  if (matchesReadme) {
    nodes.push(buildRepoOutlineFileNode("README.md"));
  }
  return {
    op: "search",
    nodes: cloneTreeNodes(nodes),
    statsText: `${nodes.length} 文件 · ${nodes.some((node) => node.id.startsWith("file:bot/web/api_service.py")) ? 1 : 0} 符号`,
  };
}

function repoOutlineStatsText(rootPath = ""): string {
  const root = normalizeRepoOutlineRoot(rootPath);
  if (root === "bot") {
    return "0 文件 · 0 符号";
  }
  if (root === "bot/web") {
    return "1 文件 · 1 符号";
  }
  return "2 文件 · 1 符号";
}

function buildRepoOutlineSummary(rootPath = ""): TreeViewSummary {
  const roots = buildRepoOutlineRoots(rootPath);
  return {
    roots: cloneTreeNodes(roots),
    searchable: true,
    searchPlaceholder: "搜当前文件夹目录、文件、符号",
    statsText: repoOutlineStatsText(rootPath),
    emptySearchText: "未找到匹配目录、文件、符号",
    actions: [
      { id: "refresh-tree", label: "刷新", target: "plugin", location: "toolbar" },
      { id: "collapse-all", label: "折叠全部", target: "plugin", location: "toolbar" },
    ],
  };
}

function buildMockZipTreeIndex(): Map<string | null, TreeNode[]> {
  const directory = (path: string): TreeNode => ({
    id: `dir:${path}`,
    label: path.split("/").pop()!,
    kind: "folder",
    hasChildren: true,
    expandable: true,
    payload: { path },
  });
  const file = (ordinal: number, path: string, size: number): TreeNode => ({
    id: `file:${ordinal}:${path}`,
    label: path.split("/").pop()!,
    kind: "file",
    badges: [{ text: `${size} B` }],
    hasChildren: false,
    expandable: false,
    payload: { path },
  });
  return new Map([
    [null, [directory("docs"), directory("src"), file(0, "README.md", 5), file(1, "README.md", 7)]],
    ["dir:docs", [directory("docs/guides"), file(2, "docs/readme.txt", 5)]],
    ["dir:docs/guides", [file(3, "docs/guides/setup.txt", 9)]],
    ["dir:src", [file(4, "src/main.py", 12)]],
  ]);
}

const MOCK_HDL_SOURCES: Record<string, string> = {
  "rtl/system.sv": "module system (\n  input logic clk,\n  input logic [7:0] data\n);\n  core #(.WIDTH(8)) u_core (\n    .clk(clk),\n    .data(data)\n  );\n`ifdef ENABLE_OPTIONAL\n  optional u_optional (.clk(clk));\n`endif\nendmodule\n",
  "rtl/core.sv": "module core #(\n  parameter int WIDTH = 4\n) (\n  input logic clk,\n  input logic [WIDTH-1:0] data\n);\n  logic reset_n;\n  logic [WIDTH-1:0] q;\n`ifdef ENABLE_REGISTERS\n  always_ff @(posedge clk or negedge reset_n) begin\n    if (!reset_n)\n      q <= '0;\n    else\n      q <= data;\n  end\n`endif\nendmodule\n",
  "rtl/optional.sv": "module optional (\n  input logic clk\n);\nendmodule\n",
  "rtl/utility.sv": "module utility (\n  input logic enable\n);\nendmodule\n",
};

const HDL_COLUMNS: TableColumn[] = [
  ["kind", "类别"], ["name", "名称"], ["direction", "方向"], ["type", "类型"],
  ["width", "位宽/数组"], ["default", "默认值"], ["override", "实例覆盖"], ["context", "静态条件"], ["evidence", "推断依据"], ["source", "声明位置"],
].map(([id, title]) => ({ id, title, sortable: true }));

type MockHdlField = { kind: string; name: string; line: number; direction?: string; type?: string; width?: string; default?: string; context?: string; evidence?: string };
type MockHdlDefinition = { id: string; name: string; path: string; line: number; rows: TableRow[] };
type MockHdlReference = { id: string; name: string; definitionId: string; path: string; line: number; conditional?: string };
type MockHdlProject = {
  path: string;
  definitions: Map<string, MockHdlDefinition>;
  references: Map<string, MockHdlReference>;
  children: Map<string | null, TreeNode[]>;
  nodes: Map<string, TreeNode>;
};
type MockHdlSession = {
  botAlias: string;
  accountId: string;
  viewId: "module-tree" | "module-details";
  project: MockHdlProject;
  fingerprints: Map<string, string>;
  definitionId?: string;
  rows?: TableRow[];
};

function buildMockHdlProject(path: string, topModule: string, sources: Record<string, string>): MockHdlProject {
  const topModules = topModule.split(",").map((name) => name.trim()).filter(Boolean);
  const definitions = new Map<string, MockHdlDefinition>();
  for (const name of ["system", "core", "optional", "utility"]) {
    const sourcePath = `${path}/rtl/${name}.sv`;
    const id = `definition:rtl/${name}.sv:${name}`;
    const lines = sources[`rtl/${name}.sv`].split(/\r?\n/);
    const fields: MockHdlField[] = name === "core"
      ? [
          { kind: "参数", name: "WIDTH", type: "int", default: "4", line: 2 },
          { kind: "端口", name: "clk", direction: "input", type: "logic", line: 4 },
          { kind: "端口", name: "data", direction: "input", type: "logic", width: "[WIDTH-1:0]", line: 5 },
        ]
      : name === "system"
        ? [{ kind: "端口", name: "clk", direction: "input", type: "logic", line: 2 },
           { kind: "端口", name: "data", direction: "input", type: "logic", width: "[7:0]", line: 3 }]
        : [{ kind: "端口", name: name === "utility" ? "enable" : "clk", direction: "input", type: "logic", line: 2 }];
    // Track edits to the known fixture declarations; this mock is not an HDL parser.
    for (const field of fields) {
      field.line = lines.findIndex((line) => new RegExp(`^\\s*${field.kind === "参数" ? "parameter int" : "input logic"}\\b.*\\b${field.name}\\b`).test(line)) + 1;
      const declaration = lines[field.line - 1] || "";
      if (field.kind === "参数") field.default = declaration.split("=")[1]?.trim().replace(/,$/, "") || "";
      if (field.kind === "端口") field.width = declaration.match(/\[[^\]]+\]/)?.[0] || "";
    }
    if (name === "core") {
      const eventLine = lines.findIndex((line) => line.trim().startsWith("always_ff @(posedge clk or negedge reset_n)")) + 1;
      const branchLine = lines.findIndex((line) => line.trim() === "if (!reset_n)") + 1;
      const context = lines.slice(0, eventLine).find((line) => line.trim() === "`ifdef ENABLE_REGISTERS")?.trim() || "";
      if (eventLine) {
        fields.push(
          { kind: "时钟候选", name: "clk", line: eventLine, context, evidence: `推断候选：事件控制 ${lines[eventLine - 1].trim()}；posedge clk` },
          { kind: "复位候选", name: "reset_n", line: eventLine, context, evidence: `推断候选：事件控制 ${lines[eventLine - 1].trim()}；negedge reset_n` },
        );
        if (branchLine) fields.push({ kind: "复位候选", name: "reset_n", line: branchLine, context, evidence: `推断候选：复位分支 ${lines[branchLine - 1].trim()}；${lines[branchLine]?.trim() || ""}` });
      }
    }
    definitions.set(id, {
      id, name, path: sourcePath, line: lines.findIndex((line) => line.trim().startsWith(`module ${name}`)) + 1,
      rows: fields.filter((field) => field.line > 0).map(({ line, ...cells }, index) => ({
        id: `${id}:${index}`,
        cells: { direction: "", type: "", width: "", default: "", override: "", context: "", evidence: "", ...cells, source: `${sourcePath}:${line}` },
        actions: [{ id: "open-declaration", label: "打开声明", target: "plugin", location: "row", payload: { rowId: `${id}:${index}` } }],
      })),
    });
  }
  const references = new Map<string, MockHdlReference>([
    ["reference:u_core", { id: "reference:u_core", name: "u_core", definitionId: "definition:rtl/core.sv:core", path: `${path}/rtl/system.sv`, line: 5 }],
    ["reference:u_optional", { id: "reference:u_optional", name: "u_optional", definitionId: "definition:rtl/optional.sv:optional", path: `${path}/rtl/system.sv`, line: 10, conditional: "`ifdef ENABLE_OPTIONAL" }],
  ]);
  const children = new Map<string | null, TreeNode[]>();
  const nodes = new Map<string, TreeNode>();
  const moduleNode = (definition: MockHdlDefinition, prefix: string): TreeNode => ({
    id: `${prefix}:${definition.id}`, label: definition.name, kind: "class",
    secondaryText: `${definition.path}:${definition.line}`,
    hasChildren: definition.name === "system", expandable: definition.name === "system",
    payload: { definitionId: definition.id, source: { path: definition.path, line: definition.line, column: 1 } },
    actions: [
      { id: "open-details", label: "查看端口/参数", target: "plugin", location: "node" },
      { id: "open-definition", label: "打开定义", target: "plugin", location: "node" },
    ],
  });
  const roots: TreeNode[] = [
    { id: "group:tops", label: topModules.length ? "指定顶层" : "候选顶层", kind: "folder", hasChildren: true, expandable: true },
    { id: "group:all", label: "全部模块", kind: "folder", hasChildren: true, expandable: true },
    { id: "group:diagnostics", label: "诊断", kind: "folder", hasChildren: true, expandable: true },
  ];
  children.set(null, roots);
  const all = [...definitions.values()];
  children.set("group:tops", all.filter((item) => topModules.length ? topModules.includes(item.name) : ["system", "utility"].includes(item.name)).map((item) => moduleNode(item, "top")));
  children.set("group:all", all.map((item) => moduleNode(item, "all")));
  children.set("group:diagnostics", [{ id: "diagnostic:conditional", label: "条件分支保留静态引用", kind: "symbol", description: "u_optional · `ifdef ENABLE_OPTIONAL · 未进行预处理", expandable: false }]);
  for (const group of children.values()) {
    for (const node of group) nodes.set(node.id, node);
  }
  for (const node of [...nodes.values()].filter((item) => item.payload?.definitionId)) {
    const instances: TreeNode[] = node.payload?.definitionId === "definition:rtl/system.sv:system"
      ? [...references.values()].map((reference) => ({
          id: `${node.id}:${reference.id}`, label: `${reference.name} : ${definitions.get(reference.definitionId)!.name}`, kind: "symbol",
          secondaryText: `${reference.path}:${reference.line}`,
          badges: reference.conditional ? [{ text: `条件分支 ${reference.conditional}`, tone: "warning" }] : undefined,
          hasChildren: false, expandable: false,
          payload: { definitionId: reference.definitionId, referenceId: reference.id, source: { path: reference.path, line: reference.line, column: 1 } },
          actions: [
            { id: "open-details", label: "查看端口/参数", target: "plugin", location: "node" },
            { id: "open-instance", label: "打开实例化位置", target: "plugin", location: "node" },
          ],
        }))
      : [];
    children.set(node.id, instances);
    for (const instance of instances) {
      nodes.set(instance.id, instance);
      children.set(instance.id, []);
    }
  }
  return { path, definitions, references, children, nodes };
}

function buildMockHdlWindow(rows: TableRow[], request: PluginViewWindowRequest): TableWindowPayload {
  const offset = Math.max(0, Math.floor(Number(request.offset) || 0));
  const limit = Math.max(1, Math.min(500, Math.floor(Number(request.limit) || 2)));
  const query = String(request.query || "").trim().toLocaleLowerCase();
  let filtered = rows.filter((row) => !query || Object.values(row.cells).some((cell) => String(cell).toLocaleLowerCase().includes(query)));
  const sort = request.sort as TableWindowPayload["appliedSort"];
  if (sort && HDL_COLUMNS.some((column) => column.id === sort.columnId)) {
    filtered = [...filtered].sort((a, b) => String(a.cells[sort.columnId]).localeCompare(String(b.cells[sort.columnId]), "zh-CN", { numeric: true }) * (sort.direction === "desc" ? -1 : 1));
  }
  return { offset, limit, totalRows: filtered.length, rows: filtered.slice(offset, offset + limit).map((row) => ({ ...row, cells: { ...row.cells }, actions: clonePluginActions(row.actions) })), appliedSort: sort };
}

type MockThemeLibraryState = ThemeLibrary & {
  selectedThemeIds?: Record<string, string>;
};

const MOCK_SCHEDULE_LIMITS = {
  minIntervalMinutes: 5,
  maxPromptChars: 20000,
  maxWaitMinutes: 120,
  maxMisfireGraceMinutes: 1440,
};

/** Mock-only next fire time, computed in the browser's local zone; the real backend honours `timezone`. */
function mockScheduleNextRunAt(trigger: ScheduledTaskTrigger, enabled: boolean, now = new Date()): string | null {
  if (!enabled) return null;
  if (trigger.type === "interval") {
    const anchor = trigger.anchor ? new Date(trigger.anchor).getTime() : now.getTime();
    const step = Math.max(1, trigger.minutes) * 60_000;
    const elapsed = Math.max(0, now.getTime() - anchor);
    return new Date(anchor + (Math.floor(elapsed / step) + 1) * step).toISOString();
  }
  if (trigger.type === "once") {
    const at = new Date(trigger.at);
    return Number.isNaN(at.getTime()) || at.getTime() <= now.getTime() ? null : at.toISOString();
  }
  const [hours, minutes] = trigger.time.split(":").map((part) => Number(part));
  for (let offset = 0; offset <= 7; offset += 1) {
    const candidate = new Date(now);
    candidate.setDate(now.getDate() + offset);
    candidate.setHours(hours || 0, minutes || 0, 0, 0);
    const isoWeekday = candidate.getDay() === 0 ? 7 : candidate.getDay();
    if (candidate.getTime() > now.getTime() && trigger.weekdays.includes(isoWeekday as 1)) {
      return candidate.toISOString();
    }
  }
  return null;
}

function cloneScheduledTaskRun(run: ScheduledTaskRun): ScheduledTaskRun {
  return { ...run };
}

function cloneScheduledTask(item: ScheduledTask): ScheduledTask {
  return {
    ...item,
    trigger: item.trigger.type === "daily"
      ? { ...item.trigger, weekdays: [...item.trigger.weekdays] }
      : { ...item.trigger },
    createdBy: { ...item.createdBy },
    lastRun: item.lastRun ? cloneScheduledTaskRun(item.lastRun) : null,
  };
}

function seedMockScheduledTasks(): { items: ScheduledTask[]; runs: Map<string, ScheduledTaskRun[]> } {
  const createdBy = { accountId: "127.0.0.1", username: "127.0.0.1" };
  const morningRun: ScheduledTaskRun = {
    id: "run_demo_morning_1",
    scheduleId: "sch_demo_morning",
    plannedAt: "2026-11-16T01:00:00Z",
    trigger: "schedule",
    status: "completed",
    reasonCode: "",
    reasonMessage: "",
    botAlias: "main",
    conversationId: "conv_demo_morning_1",
    turnId: "turn_demo_morning_1",
    assistantMessageId: "msg_demo_morning_1",
    preview: "昨日共合并 4 个 PR，CI 全部通过；待处理 issue 2 个。",
    unsafeDowngraded: false,
    createdAt: "2026-11-16T01:00:00Z",
    startedAt: "2026-11-16T01:00:02Z",
    finishedAt: "2026-11-16T01:03:41Z",
  };
  const auditRun: ScheduledTaskRun = {
    id: "run_demo_audit_1",
    scheduleId: "sch_demo_audit",
    plannedAt: "2026-11-15T22:00:00Z",
    trigger: "schedule",
    status: "skipped",
    reasonCode: "bot_busy",
    reasonMessage: "目标 Bot 忙碌，已按策略跳过本次运行",
    botAlias: "team2",
    conversationId: "",
    turnId: "",
    assistantMessageId: "",
    preview: "",
    unsafeDowngraded: false,
    createdAt: "2026-11-15T22:00:00Z",
    startedAt: "",
    finishedAt: "2026-11-15T22:00:00Z",
  };
  const morningTrigger: ScheduledTaskTrigger = { type: "daily", time: "09:00", weekdays: [1, 2, 3, 4, 5] };
  const auditTrigger: ScheduledTaskTrigger = { type: "interval", minutes: 240, anchor: "2026-11-15T18:00:00+08:00" };
  return {
    items: [
      {
        id: "sch_demo_morning",
        name: "每日晨报",
        enabled: true,
        revision: 3,
        botAlias: "main",
        agentId: "main",
        prompt: "汇总昨天仓库的合并记录、CI 结果和待处理 issue，输出一份简短晨报。",
        trigger: morningTrigger,
        timezone: "Asia/Shanghai",
        busyPolicy: "wait",
        maxWaitMinutes: 15,
        misfireGraceMinutes: 30,
        allowUnsafeCli: false,
        nextRunAt: mockScheduleNextRunAt(morningTrigger, true),
        disabledReason: "",
        createdBy,
        createdAt: "2026-11-10T08:00:00Z",
        updatedAt: "2026-11-12T08:00:00Z",
        activeRunId: "",
        lastRun: morningRun,
      },
      {
        id: "sch_demo_audit",
        name: "依赖安全巡检",
        enabled: false,
        revision: 1,
        botAlias: "team2",
        agentId: "main",
        prompt: "检查依赖锁文件中的已知漏洞，列出需要升级的包和建议版本。",
        trigger: auditTrigger,
        timezone: "Asia/Shanghai",
        busyPolicy: "skip",
        maxWaitMinutes: 15,
        misfireGraceMinutes: 30,
        allowUnsafeCli: false,
        nextRunAt: null,
        disabledReason: "",
        createdBy,
        createdAt: "2026-11-11T08:00:00Z",
        updatedAt: "2026-11-15T22:00:00Z",
        activeRunId: "",
        lastRun: auditRun,
      },
    ],
    runs: new Map([
      ["sch_demo_morning", [morningRun]],
      ["sch_demo_audit", [auditRun]],
    ]),
  };
}

export class MockWebBotClient implements WebBotClient {
  private static uiThemeMemory: MockThemeLibraryState | null = null;
  private static uiThemeAssets = new Map<string, { bytes: ArrayBuffer; mimeType: string }>();

  private bots = new Map<string, BotSummary>(
    mockBots.map((item) => [
      item.alias,
      {
        ...item,
        cliPath: defaultCliPathForType(item.cliType),
        enabled: true,
        archived: Boolean(item.archived),
        isMain: item.alias === "main",
        serviceStatus: item.status === "offline" ? "offline" : "online",
        activityStatus: item.status === "busy" ? "busy" : "idle",
        busyAgentIds: [],
        busyAgentNames: [],
        busyAgentCount: item.status === "busy" ? 1 : 0,
        ...(item.remoteWorkspace ? {
          remoteWorkspaceMcp: item.remoteWorkspaceMcp || {
            state: "missing" as const,
            serverName: "tcb-remote",
            configPath: `${item.workingDir}\\.agents\\mcp_config.json`,
            scope: "workspace",
            allowedTools: ["exec", "read", "write", "edit", "list"],
            askPolicy: "ask",
          },
        } : {}),
        promptPresets: clonePromptPresets(item.promptPresets),
        cluster: {
          ...DEFAULT_CLUSTER,
          modelTiers: { ...DEFAULT_CLUSTER.modelTiers },
          reasoningEfforts: { ...DEFAULT_CLUSTER.reasoningEfforts },
          tierConfigs: cloneClusterTierConfigs(),
        },
      },
    ]),
  );
  private readonly namedSessions = new Map<string, { id: string; title: string; selectedCliType: CliType | null }[]>();
  private readonly chatSessionClients = new Map<string, WebBotClient>();
  private readonly chatSessionReceivers = new Map<string, MockWebBotClient>();
  private readonly chatRuns = new Map<string, Map<string, AbortController>>();
  private readonly chatQueues = new Map<string, ChatQueueState>();
  private readonly chatSyncListeners = new Set<(event: ChatSyncEvent) => void>();
  private readonly uploadedChatImages = new UploadedChatImages();
  private chatSessionId = "main";
  private selectedCliType: CliType | null = null;
  private chatMessages = mockChatMessages;
  private namedConversationMessages?: Map<string, ChatMessage[]>;

  private chatSessionsEnabled(botAlias: string) {
    const bot = this.bots.get(botAlias);
    if (!bot) throw new WebApiClientError("Bot 不存在", { status: 404, code: "bot_not_found" });
    return !bot.remoteWorkspace && !bot.archived;
  }

  private chatSessionSummaries(bot: BotSummary): ChatSessionSummary[] {
    const runs = this.chatRuns.get(bot.alias);
    const named = this.namedSessions.get(bot.alias) || [];
    return [
      { id: "main", title: "主 Agent", selectedCliType: null, effectiveCliType: bot.cliType,
        isProcessing: !!runs?.has(JSON.stringify(["main", "main"])) || bot.status === "busy" },
      ...named.map((item) => ({
        ...item, effectiveCliType: item.selectedCliType ?? bot.cliType,
        isProcessing: !!runs?.has(JSON.stringify([item.id, "main"])),
      })),
    ];
  }

  async listChatSessions(botAlias: string): Promise<ChatSessionList> {
    const enabled = this.chatSessionsEnabled(botAlias);
    const items = this.chatSessionSummaries(this.bots.get(botAlias)!);
    return {
      enabled,
      cliOptions: enabled ? CLI_TYPES.map((cliType) => ({ cliType, available: true })) : [],
      items: enabled ? items : items.slice(0, 1),
    };
  }

  async createChatSession(botAlias: string, title: string, cliType?: CliType): Promise<ChatSessionSummary> {
    if (!this.chatSessionsEnabled(botAlias)) {
      throw new WebApiClientError("独立 Agent 仅支持本地工作区", { status: 409, code: "local_chat_sessions_unavailable" });
    }
    if (!this.effectiveCapabilitiesForBot(botAlias).includes("chat_send")) {
      throw new WebApiClientError("无权创建 Agent", { status: 403, code: "forbidden" });
    }
    if (cliType !== undefined && !CLI_TYPES.includes(cliType)) {
      throw new WebApiClientError("未知的 AI 工具", { status: 400, code: "invalid_cli_type" });
    }
    const name = title.trim();
    if (!name || Array.from(name).length > 80) {
      throw new WebApiClientError("会话名称须为 1 至 80 个字符", { status: 400, code: "invalid_session_title" });
    }
    const item = { id: `ses_${mockChatId()}`, title: name, selectedCliType: cliType ?? null };
    this.namedSessions.set(botAlias, [...(this.namedSessions.get(botAlias) || []), item]);
    return { ...item, effectiveCliType: cliType ?? this.bots.get(botAlias)!.cliType, isProcessing: false };
  }

  async deleteChatSession(botAlias: string, sessionId: string): Promise<void> {
    if (!this.effectiveCapabilitiesForBot(botAlias).includes("chat_send")) {
      throw new WebApiClientError("无权删除 Agent", { status: 403, code: "forbidden" });
    }
    if (sessionId === "main") throw new WebApiClientError("主 Agent 不能删除", { status: 400, code: "main_session_undeletable" });
    const named = this.namedSessions.get(botAlias) || [];
    if (!named.some((item) => item.id === sessionId)) {
      throw new WebApiClientError("Agent 不存在", { status: 404, code: "session_not_found" });
    }
    if (this.chatRuns.get(botAlias)?.has(JSON.stringify([sessionId, "main"]))) {
      throw new WebApiClientError("该 Agent 正在处理任务，请先停止或等待完成", { status: 409, code: "chat_session_busy" });
    }
    this.namedSessions.set(botAlias, named.filter((item) => item.id !== sessionId));
    const sessionKey = JSON.stringify([botAlias, sessionId]);
    this.chatSessionClients.delete(sessionKey);
    this.chatSessionReceivers.delete(sessionKey);
  }

  forChatSession(botAlias: string, sessionId: string): WebBotClient {
    return bindChatSession(this, this.chatSessionClients, botAlias, sessionId, () => {
      const item = this.namedSessions.get(botAlias)?.find((item) => item.id === sessionId);
      if (!item) {
        throw new WebApiClientError("Agent 不存在", { status: 404, code: "session_not_found" });
      }
      const chat = Object.create(this) as this;
      chat.chatSessionId = sessionId;
      chat.selectedCliType = item.selectedCliType;
      chat.chatMessages = {};
      chat.namedConversationMessages = new Map();
      chat.conversationsByBot = new Map();
      chat.activeConversationByBot = new Map();
      chat.favoriteAnswersByBot = new Map();
      this.chatSessionReceivers.set(JSON.stringify([botAlias, sessionId]), chat);
      return chat;
    });
  }

  private globalPromptPresets: PromptPreset[] = [];
  private currentPaths = new Map<string, string>();
  private cliParamsByBot = new Map<string, Partial<Record<CliType, CliParamsPayload>>>();
  private pluginSessions = new Map<
    string,
    | { pluginId: string; renderer: "waveform"; summary: WaveformViewSummary; window: WaveformWindowPayload }
    | { pluginId: string; renderer: "table"; summary: TableViewSummary; window: TableWindowPayload }
    | { pluginId: string; renderer: "document"; windows: DocumentWindowPayload[] }
    | { pluginId: string; renderer: "tree"; summary: TreeViewSummary; window: TreeWindowPayload; rootPath?: string; childrenByNodeId?: Map<string | null, TreeNode[]> }
  >();
  private pluginSessionCounter = 0;
  private hdlSessions = new Map<string, MockHdlSession>();
  private hdlSourcePaths = new Set<string>();
  private pluginArtifacts = new Map<string, { filename: string; content: string; contentType?: string }>([
    ["artifact-docx-image-1", { filename: "image1.png", content: "mock image", contentType: "image/png" }],
  ]);
  private pluginArtifactCounter = 0;
  private workdirOverrides = new Map<string, string>();
  private conversationsByBot = new Map<string, ConversationSummary[]>();
  private activeConversationByBot = new Map<string, string>();
  private favoriteAnswersByBot = new Map<string, FavoriteAnswerItem[]>();
  private agentsByBot = new Map<string, AgentSummary[]>();
  private terminalActionsConfig: TerminalActionsConfig = {
    schemaVersion: 1,
    configPath: `${DEMO_MAIN_WORKDIR}/scripts/terminal-actions.json`,
    exists: true,
    mtimeNs: "1",
    editable: true,
    errors: [],
    runtimePlatform: "windows",
    actions: [
      {
        id: "build",
        label: "构建",
        icon: "Hammer",
        windowsCommand: "npm run build",
        linuxCommand: "npm run build",
        macosCommand: "npm run build",
        cwd: ".",
        confirm: false,
        enabled: true,
      },
      {
        id: "test",
        label: "测试",
        icon: "TestTube2",
        windowsCommand: "python -m pytest tests -q",
        linuxCommand: "python3 -m pytest tests -q",
        macosCommand: "python3 -m pytest tests -q",
        cwd: ".",
        confirm: false,
        enabled: true,
      },
    ],
  };
  private chatTranslationConfig: ChatTranslationConfig = {
    ...DEFAULT_CHAT_TRANSLATION_CONFIG,
    cli_options: buildMockTranslationCliOptions(),
  };
  private inlineCompletionConfig: InlineCompletionConfig = {
    enabled: false,
    providerType: "openai_compatible",
    baseUrl: "",
    apiKeySet: false,
    configured: false,
    model: "",
    temperature: 0.2,
    maxOutputTokens: 96,
    requestTimeoutSeconds: 8,
    autoTriggerEnabled: true,
    autoTriggerDelayMs: 700,
    manualTriggerEnabled: true,
    maxPrefixChars: 16000,
    maxSuffixChars: 4000,
    maxRelatedFiles: 4,
    maxRelatedFileBytes: 4096,
    denyGlobs: [".env*", "managed_bots.json", "*.pem", "*.key", ".git/**", "node_modules/**", "dist/**", "build/**"],
  };
  private languageServerCatalog: LanguageServerCatalog = {
    canRefresh: true,
    providers: [
      {
        provider: "pyright",
        status: "missing",
        source: null,
        version: "",
        commandSummary: "pyright-langserver --stdio",
        canInstall: true,
        canUpdate: false,
        message: "未检测到 Pyright",
        error: "未检测到 Pyright",
      },
      {
        provider: "typescript",
        status: "available",
        source: "path",
        version: "5.8.3",
        commandSummary: "typescript-language-server --stdio",
        canInstall: false,
        canUpdate: false,
        message: "使用 PATH 中的命令",
        error: "",
        implementationSupported: true,
      },
      {
        provider: "clangd",
        status: "error",
        source: "path",
        version: "17.0.6",
        commandSummary: "clangd --stdio",
        canInstall: true,
        canUpdate: false,
        message: "clangd 检测失败，可重新检测或改用托管安装",
        error: "clangd 检测失败，可重新检测或改用托管安装",
      },
    ],
  };
  private restartingLanguageServers = new Set<LanguageServerProviderId>();
  private gitOverviews = new Map<string, GitOverview>([
    [
      "main",
      {
        repoFound: true,
        canInit: false,
        workingDir: DEMO_MAIN_WORKDIR,
        repoPath: DEMO_MAIN_WORKDIR,
        repoName: "demo",
        currentBranch: "main",
        isClean: false,
        aheadCount: 1,
        behindCount: 0,
        changedFiles: [
          {
            ...MOCK_GIT_FILE_STATS,
            path: "bot/web/server.py",
            status: "M ",
            staged: true,
            unstaged: false,
            untracked: false,
            additions: 12,
            deletions: 3,
            stagedAdditions: 12,
            stagedDeletions: 3,
          },
          {
            ...MOCK_GIT_FILE_STATS,
            path: "front/src/screens/GitScreen.tsx",
            status: "??",
            staged: false,
            unstaged: false,
            untracked: true,
            additions: 96,
            unstagedAdditions: 96,
          },
        ],
        changedFilesTruncated: false,
        changedFilesTotalEstimate: 2,
        statusTruncated: false,
        untrackedFilesTruncated: false,
        countLowerBound: 2,
        countExact: true,
        truncationReason: "",
        recentCommits: [
          {
            hash: "847b894",
            shortHash: "847b894",
            authorName: "Web Bot",
            authoredAt: "2026-04-08 03:00:00 +0800",
            subject: "feat: 实现完整的Web前端与后端集成",
          },
        ],
      },
    ],
    [
      "team2",
      {
        repoFound: true,
        canInit: false,
        workingDir: DEMO_TEAM_WORKDIR,
        repoPath: DEMO_TEAM_WORKDIR,
        repoName: "plans",
        currentBranch: "feature/git-panel",
        isClean: true,
        aheadCount: 0,
        behindCount: 0,
        changedFiles: [],
        changedFilesTruncated: false,
        changedFilesTotalEstimate: 0,
        statusTruncated: false,
        untrackedFilesTruncated: false,
        countLowerBound: 0,
        countExact: true,
        truncationReason: "",
        recentCommits: [
          {
            hash: "cfb8d40",
            shortHash: "cfb8d40",
            authorName: "Web Bot",
            authoredAt: "2026-04-09 13:00:00 +0800",
            subject: "docs: add web tunnel and cli settings design",
          },
        ],
      },
    ],
  ]);
  private gitBranches = new Map<string, GitBranchList>();
  private gitStashes = new Map<string, GitStashList>([
    [
      "main",
      {
        items: [
          {
            ref: "stash@{0}",
            hash: "abc1234",
            createdAt: "2026-04-28 10:30:00 +0800",
            message: "On main: Web Bot stash 2026-04-28 10:30:00",
          },
        ],
      },
    ],
  ]);
  private gitIdentityConfigs = new Map<string, GitIdentityConfig>();
  private gitCommitMessageConfig: GitCommitMessageCliConfig | null = null;
  private gitCommitParamsByCli: Partial<Record<CliType, Record<string, unknown>>> = {};
  private gitSmartCommitJobs = new Map<string, GitSmartCommitJob>();
  private gitSmartCommitActiveJobs = new Map<string, string>();
  private gitSmartCommitJobSeq = 1;
  private gitOperations = new Map<string, GitOperationJob>();
  private gitOperationSeq = 1;
  private gitRemoteLists = new Map<string, GitRemoteList>();
  private githubAccount: GitHubAccountStatus = {
    connected: false,
    login: "",
    name: "",
    avatarUrl: "",
    htmlUrl: "",
    authMethod: "",
    tokenKind: "",
    scopes: [],
    connectedAt: "",
    deviceFlowAvailable: true,
    tokenCreateUrl: "https://github.com/settings/tokens/new?scopes=repo,read:org&description=Orbit%20Safe%20Claw",
    requiredScopes: ["repo", "read:org"],
  };
  private githubDevicePolls = new Map<string, number>();
  private githubRepositories: GitHubRepository[] = [
    {
      id: 1,
      name: "orbit-notes",
      fullName: "orbit-demo/orbit-notes",
      owner: "orbit-demo",
      private: true,
      archived: false,
      description: "Demo repository",
      htmlUrl: "https://github.com/orbit-demo/orbit-notes",
      cloneUrl: "https://github.com/orbit-demo/orbit-notes.git",
      sshUrl: "git@github.com:orbit-demo/orbit-notes.git",
      defaultBranch: "main",
      pushedAt: "2026-11-01T08:00:00Z",
      canPush: true,
    },
  ];
  private storageMigration: StorageMigrationSnapshot = {
    state: "completed",
    phase: "completed",
    maintenance: false,
    available: true,
    canMigrate: true,
    currentRoot: "C:\\Users\\demo\\.tcb\\orbit-safe-claw",
    sources: [
      { id: "app-data", label: "应用数据", path: "C:\\Users\\demo\\.tcb\\orbit-safe-claw", exists: true, sizeBytes: 64 * 1024 * 1024, fileCount: 128 },
      { id: "chat-history", label: "聊天历史", path: "C:\\Users\\demo\\.tcb\\chat-history", exists: true, sizeBytes: 18 * 1024 * 1024, fileCount: 42 },
    ],
    totalBytes: 82 * 1024 * 1024,
  };
  private storageMigrationPlanTarget = "";
  private storageMigrationPreviewJobId = "";
  private storageMigrationPreviewPolls = 0;
  private cliErrorStats: CliErrorStatsResult = {
    summary: {
      total: 3,
      byCliType: { codex: 2, claude: 1 },
      byBot: { main: 2, reviewer: 1 },
      byCategory: { rate_limit: 2, resume_session: 1 },
      latestAt: "2026-05-31T10:20:00+08:00",
    },
    topErrors: [
      {
        message: "HTTP 429 rate limit reached",
        count: 2,
        category: "rate_limit",
        latestAt: "2026-05-31T10:20:00+08:00",
      },
      {
        message: "failed to resume: conversation not found",
        count: 1,
        category: "resume_session",
        latestAt: "2026-05-31T09:40:00+08:00",
      },
    ],
    items: [
      {
        botAlias: "main",
        cliType: "codex",
        workingDir: DEMO_MAIN_WORKDIR,
        conversationId: "conv_demo_1",
        turnId: "turn_demo_1",
        startedAt: "2026-05-31T10:20:00+08:00",
        completedAt: "2026-05-31T10:20:12+08:00",
        errorCode: "failed",
        errorMessage: "HTTP 429 rate limit reached",
        category: "rate_limit",
        durationMs: 12000,
      },
      {
        botAlias: "main",
        cliType: "codex",
        workingDir: DEMO_MAIN_WORKDIR,
        conversationId: "conv_demo_2",
        turnId: "turn_demo_2",
        startedAt: "2026-05-31T09:48:00+08:00",
        completedAt: "2026-05-31T09:48:04+08:00",
        errorCode: "failed",
        errorMessage: "HTTP 429 rate limit reached",
        category: "rate_limit",
        durationMs: 4000,
      },
      {
        botAlias: "reviewer",
        cliType: "claude",
        workingDir: DEMO_TEAM_WORKDIR,
        conversationId: "conv_demo_3",
        turnId: "turn_demo_3",
        startedAt: "2026-05-31T09:40:00+08:00",
        completedAt: "2026-05-31T09:40:08+08:00",
        errorCode: "error",
        errorMessage: "failed to resume: conversation not found",
        category: "resume_session",
        durationMs: 8000,
      },
    ],
  };
  private translationErrorItems: TranslationErrorStatsItem[] = [
    {
      id: 2,
      occurredAt: "2026-05-31T10:05:00+08:00",
      botAlias: "main",
      direction: "assistant",
      method: "llm",
      backend: "gpt-4.1-mini",
      errorCode: "http_error",
      detail: "http_status=502",
      elapsedMs: 2140,
      messageId: "msg_demo_assistant_1",
    },
    {
      id: 1,
      occurredAt: "2026-05-31T09:31:00+08:00",
      botAlias: "reviewer",
      direction: "user",
      method: "llm",
      backend: "gpt-4.1-mini",
      errorCode: "timeout",
      detail: "",
      elapsedMs: 15000,
      messageId: "msg_demo_user_1",
    },
  ];
  private costStatsConfig: CostStatsConfig = {
    enabled: { codex: true, claude: true },
    timeBasis: { mode: "server_local", utcOffset: "+08:00", today: "2026-07-26" },
    availableRange: { firstDate: "2026-04-28", lastDate: "2026-07-26" },
  };

  private codexUsageConfig: CodexUsageConfig = {
    enabled: false,
    currentProvider: {
      key: "openai_official",
      kind: "openai_official",
      label: "OpenAI 官方",
      baseUrl: null,
      resolution: "resolved",
    },
    timeBasis: {
      mode: "server_local",
      utcOffset: "+08:00",
      today: "2026-07-26",
    },
    availableRange: {
      firstDate: "2026-07-20",
      lastDate: "2026-07-26",
    },
  };
  private codexUsageStats: CodexUsageStats = {
    range: {
      startDate: "2026-06-27",
      endDate: "2026-07-26",
    },
    enabled: false,
    timeBasis: {
      mode: "server_local",
      utcOffset: "+08:00",
      today: "2026-07-26",
    },
    availableRange: {
      firstDate: "2026-07-20",
      lastDate: "2026-07-26",
    },
    rateLimitSamples: [
      {
        limitId: GENERAL_CODEX_RATE_LIMIT_ID,
        sampledAt: "2026-07-20T09:15:00+08:00",
        usedPercent: 18,
        windowMinutes: 10080,
        resetsAt: "2026-07-27T09:00:00+08:00",
        planType: "pro",
        creditsBalance: "1000",
      },
      {
        limitId: GENERAL_CODEX_RATE_LIMIT_ID,
        sampledAt: "2026-07-23T14:30:00+08:00",
        usedPercent: 36,
        windowMinutes: 10080,
        resetsAt: "2026-07-27T09:00:00+08:00",
        planType: "pro",
        creditsBalance: "760",
      },
      {
        limitId: GENERAL_CODEX_RATE_LIMIT_ID,
        sampledAt: "2026-07-26T18:45:00+08:00",
        usedPercent: 8,
        windowMinutes: 10080,
        resetsAt: "2026-08-02T09:00:00+08:00",
        planType: "pro",
        creditsBalance: "520",
      },
    ],
  };
  private claudeUsageConfig: ClaudeUsageConfig = {
    enabled: false,
    currentProvider: {
      key: "claude_official",
      kind: "claude_official",
      label: "Claude 官方订阅",
      baseUrl: null,
      resolution: "resolved",
    },
    timeBasis: {
      mode: "server_local",
      utcOffset: "+08:00",
      today: "2026-07-26",
    },
    availableRange: {
      firstDate: "2026-07-20",
      lastDate: "2026-07-26",
    },
  };
  private claudeUsageStats: ClaudeUsageStats = {
    range: {
      startDate: "2026-06-27",
      endDate: "2026-07-26",
    },
    enabled: false,
    timeBasis: {
      mode: "server_local",
      utcOffset: "+08:00",
      today: "2026-07-26",
    },
    availableRange: {
      firstDate: "2026-07-20",
      lastDate: "2026-07-26",
    },
    rateLimitSamples: [
      {
        limitId: GENERAL_CLAUDE_RATE_LIMIT_ID,
        sampledAt: "2026-07-20T09:15:00+08:00",
        usedPercent: 21,
        windowMinutes: 10080,
        resetsAt: "2026-07-27T09:00:00+08:00",
        planType: "pro",
      },
      {
        limitId: GENERAL_CLAUDE_RATE_LIMIT_ID,
        sampledAt: "2026-07-23T14:30:00+08:00",
        usedPercent: 39,
        windowMinutes: 10080,
        resetsAt: "2026-07-27T09:00:00+08:00",
        planType: "pro",
      },
      {
        limitId: GENERAL_CLAUDE_RATE_LIMIT_ID,
        sampledAt: "2026-07-26T18:45:00+08:00",
        usedPercent: 12,
        windowMinutes: 10080,
        resetsAt: "2026-08-02T09:00:00+08:00",
        planType: "pro",
      },
    ],
  };
  private updateStatus: AppUpdateStatus = {
    revision: 0,
    job: null,
    launcher: { supported: true, protocol: 1, command: "start.bat", reason: "" },
    lastCheck: { checkedAt: "", ok: null, cached: false, error: "" },
    currentVersion: APP_VERSION,
    currentPackageKind: "installer",
    updateEnabled: true,
    updateChannel: "release",
    lastCheckedAt: "",
    latestVersion: APP_VERSION,
    updateAvailable: false,
    latestReleaseUrl: MOCK_RELEASE_URL,
    latestNotes: "Bugfixes",
    pendingUpdateVersion: "",
    pendingUpdatePath: "",
    pendingUpdateNotes: "",
    pendingUpdatePlatform: "",
    pendingUpdatePackageKind: "",
    lastError: "",
  };
  private plugins: PluginSummary[] = [
    {
      id: "hdl-workbench", schemaVersion: 2, name: "HDL Workbench", version: "0.1.0",
      description: "浏览 Verilog/SystemVerilog 模块、静态实例、端口、参数与时钟/复位候选，刷新项目并跳转到源码。", enabled: true,
      config: { topModule: "", ignoreDirectories: ".git,.hg,.svn,.tcb,.codegraph,.tmp,.venv,venv,__pycache__,node_modules,vendor,site-packages,build,dist,out,target", includeDirectories: "", maxFiles: 1000, maxFileBytes: 4194304, maxTotalBytes: 67108864 },
      configSchema: {
        title: "HDL 项目设置",
        sections: [{ id: "scan", fields: [
          { key: "topModule", label: "顶层模块", type: "string", default: "" },
          { key: "ignoreDirectories", label: "忽略目录", type: "string", default: ".git,.hg,.svn,.tcb,.codegraph,.tmp,.venv,venv,__pycache__,node_modules,vendor,site-packages,build,dist,out,target" },
          { key: "includeDirectories", label: "Include 目录", type: "string", default: "" },
          { key: "maxFiles", label: "最大扫描文件数", type: "integer", default: 1000, minimum: 1 },
          { key: "maxFileBytes", label: "单文件字节上限", type: "integer", default: 4194304, minimum: 1 },
          { key: "maxTotalBytes", label: "总源码字节上限", type: "integer", default: 67108864, minimum: 1 },
        ] }],
      },
      views: [
        { id: "module-tree", title: "HDL 层级", renderer: "tree", viewMode: "session", dataProfile: "light" },
        { id: "module-details", title: "模块详情", renderer: "table", viewMode: "session", dataProfile: "heavy" },
      ],
      fileHandlers: [],
      catalogActions: [{
        id: "open-hdl-project", label: "选择 HDL 项目", target: "host", location: "catalog", variant: "primary",
        payload: { folderPicker: true, folderInputKey: "path", folderTitle: "选择 HDL 项目目录" },
        hostAction: { type: "open_plugin_view", pluginId: "hdl-workbench", viewId: "module-tree", title: "HDL 层级", input: {} },
      }],
      runtime: { type: "python", entry: "backend/main.py", protocol: "jsonrpc-stdio", permissions: buildPluginPermissions({ workspaceRead: true, workspaceList: true }) },
    },
    {
      id: "vivado-waveform",
      schemaVersion: 2,
      name: "Vivado Waveform",
      version: "0.1.0",
      description: "Vivado/HDL 波形预览，V1 支持 VCD。",
      enabled: true,
      config: { lodEnabled: true },
      configSchema: {
        title: "Waveform Settings",
        sections: [
          {
            id: "display",
            fields: [
              {
                key: "lodEnabled",
                label: "启用 LOD",
                type: "boolean",
                default: true,
                description: "缩放较大时自动降采样。",
              },
            ],
          },
        ],
      },
      views: [{ id: "waveform", title: "波形预览", renderer: "waveform", viewMode: "session", dataProfile: "heavy" }],
      fileHandlers: [{ id: "wave-vcd", label: "VCD 波形预览", extensions: [".vcd"], viewId: "waveform" }],
      catalogActions: [],
      runtime: {
        type: "python",
        entry: "backend/main.py",
        protocol: "jsonrpc-stdio",
        permissions: buildPluginPermissions(),
      },
    },
    {
      id: "timing-report",
      schemaVersion: 2,
      name: "Timing Report",
      version: "0.2.0",
      description: "结构化 timing 表格视图。",
      enabled: true,
      config: { defaultPageSize: 2 },
      configSchema: {
        title: "Timing Settings",
        sections: [
          {
            id: "display",
            fields: [
              {
                key: "defaultPageSize",
                label: "默认页大小",
                type: "integer",
                default: 2,
                minimum: 1,
              },
            ],
          },
        ],
      },
      views: [{ id: "timing-table", title: "Timing Paths", renderer: "table", viewMode: "session", dataProfile: "heavy" }],
      fileHandlers: [{ id: "timing-rpt", label: "Timing 报告", extensions: [".rpt"], viewId: "timing-table" }],
      catalogActions: [{ id: "export-all", label: "导出 CSV", target: "plugin", location: "catalog", variant: "primary" }],
      runtime: {
        type: "python",
        entry: "backend/main.py",
        protocol: "jsonrpc-stdio",
        permissions: buildPluginPermissions({ workspaceRead: true, tempArtifacts: true }),
      },
    },
    {
      id: "repo-outline",
      schemaVersion: 2,
      name: "Repo Outline",
      version: "0.1.0",
      description: "浏览仓库目录、文件和符号。",
      enabled: true,
      config: {
        includeHidden: false,
        maxFiles: 2000,
        maxSymbolsPerFile: 200,
        codeExtensions: ".py,.ts,.tsx,.js,.jsx,.go,.rs,.java,.kt,.md",
      },
      configSchema: {
        title: "仓库大纲设置",
        sections: [
          {
            id: "scan",
            fields: [
              { key: "includeHidden", label: "包含隐藏目录", type: "boolean", default: false },
              { key: "maxFiles", label: "最大扫描文件数", type: "integer", default: 2000, minimum: 200, maximum: 20000 },
              { key: "maxSymbolsPerFile", label: "单文件最大符号数", type: "integer", default: 200, minimum: 20, maximum: 1000 },
              { key: "codeExtensions", label: "代码扩展名", type: "string", default: ".py,.ts,.tsx,.js,.jsx,.go,.rs,.java,.kt,.md" },
            ],
          },
        ],
      },
      views: [{ id: "repo-tree", title: "文件夹大纲", renderer: "tree", viewMode: "session", dataProfile: "light" }],
      fileHandlers: [],
      catalogActions: [
        {
          id: "open-outline",
          label: "选择文件夹大纲",
          target: "host",
          location: "catalog",
          variant: "primary",
          payload: {
            folderPicker: true,
            folderInputKey: "path",
            folderTitle: "选择要生成大纲的文件夹",
          },
          hostAction: {
            type: "open_plugin_view",
            pluginId: "repo-outline",
            viewId: "repo-tree",
            title: "文件夹大纲",
            input: {},
          },
        },
      ],
      runtime: {
        type: "python",
        entry: "backend/main.py",
        protocol: "jsonrpc-stdio",
        permissions: buildPluginPermissions({ workspaceRead: true, workspaceList: true }),
      },
    },
    {
      id: "rtl-hierarchy",
      schemaVersion: 2,
      name: "RTL Hierarchy",
      version: "0.2.0",
      description: "模块层级树视图。",
      enabled: true,
      config: {},
      views: [{ id: "module-tree", title: "Hierarchy", renderer: "tree", viewMode: "session", dataProfile: "light" }],
      fileHandlers: [{ id: "rtl-hier", label: "层级视图", extensions: [".hier"], viewId: "module-tree" }],
      catalogActions: [
        {
          id: "open-timing",
          label: "打开 Timing",
          target: "host",
          location: "catalog",
          hostAction: {
            type: "open_plugin_view",
            pluginId: "timing-report",
            viewId: "timing-table",
            title: "timing.rpt",
            input: { path: "reports/timing.rpt" },
          },
        },
      ],
      runtime: {
        type: "python",
        entry: "backend/main.py",
        protocol: "jsonrpc-stdio",
        permissions: buildPluginPermissions({ workspaceRead: true }),
      },
    },
  ];
  private pluginMarketSources = new Map<string, PluginMarketInstalledSource>([
    ["vivado-waveform", "market"],
    ["timing-report", "market"],
  ]);
  private pluginMarketFetchedAt = 1797580800;
  private pluginMarketOperation: PluginMarketOperation | null = null;
  private pluginMarketOperationSeq = 0;
  private installablePlugins: InstallablePluginSummary[] = [
    {
      id: "document-renderer",
      pluginId: "document-renderer",
      name: "Document Renderer",
      version: "0.1.0",
      description: "快速预览 docx 等文档内容。",
      installed: false,
    },
  ];
  private fileContents = new Map<string, string>();
  private fileVersions = new Map<string, number>();
  private registerCodes: RegisterCodeItem[] = [
    {
      codeId: "invite-demo-1",
      codePreview: "INV***001",
      disabled: false,
      maxUses: 3,
      usedCount: 1,
      remainingUses: 2,
      createdAt: "2026-04-22T01:00:00Z",
      createdBy: "127.0.0.1",
      lastUsedAt: "2026-04-22T02:00:00Z",
      usage: [{ usedAt: "2026-04-22T02:00:00Z", usedBy: "alice" }],
      grant: {
        capabilities: [...REGISTER_CODE_BASE_CAPABILITIES, "chat_send"],
        allowedBots: ["main"],
      },
    },
    {
      codeId: "invite-demo-legacy",
      codePreview: "INV***000",
      disabled: false,
      maxUses: 1,
      usedCount: 0,
      remainingUses: 1,
      createdAt: "2026-04-20T01:00:00Z",
      createdBy: "127.0.0.1",
      lastUsedAt: "",
      usage: [],
      grant: null,
    },
  ];
  // Plaintext codes stay in the mock only so that register() can find the code's grant.
  private registerCodePlaintext = new Map<string, string>([
    ["invite-demo-1", "INV-001"],
    ["invite-demo-legacy", "INV-000"],
  ]);
  private scheduledTasks = seedMockScheduledTasks();
  private scheduledTaskSeq = 0;
  private announcements: AnnouncementItem[] = [];
  private announcementLastSeenId = "";
  private chatReadState: ChatReadState = { initialized: false, reads: {} };
  private adminUsers = new Map<string, Omit<AdminUser, "ownedBots" | "ownedBotCount">>([
    ["demo", {
      accountId: "demo",
      username: "demo",
      role: "member",
      disabled: false,
      capabilities: [...MEMBER_CAPABILITIES],
      createdAt: "2026-05-01T09:00:00+08:00",
      allowedBots: ["main", "team2"],
      botCreateLimit: MEMBER_BOT_LIMIT,
    }],
    ["alice", {
      accountId: "alice",
      username: "alice",
      role: "member",
      disabled: false,
      capabilities: [...MEMBER_CAPABILITIES],
      createdAt: "2026-05-02T09:00:00+08:00",
      allowedBots: ["main"],
      botCreateLimit: MEMBER_BOT_LIMIT,
    }],
  ]);
  private envItems: EnvConfigItem[] = createMockEnvItems();
  private weixinSetup: WeixinSetup | null = null;
  private weixinStatus: WeixinGatewayStatus = {
    enabled: false,
    configured: false,
    accountId: "",
    allowedUserCount: 0,
    connectionStatus: "disabled",
    setup: null,
  };
  private botOwners = new Map<string, string>([
    ["team2", "demo"],
  ]);
  private offlineUpdatePackages: OfflineUpdatePackageList = {
    artifactsDir: ".release-local/artifacts",
    items: [
      {
        name: "orbit-safe-claw-windows-x64-installer-1.2.3.zip",
        path: ".release-local/artifacts/orbit-safe-claw-windows-x64-installer-1.2.3.zip",
        version: "1.2.3",
        packageKind: "installer",
        sizeBytes: 2_048,
        valid: true,
        error: "",
      },
      {
        name: "orbit-safe-claw-macos-universal-1.2.3.tar.gz",
        path: ".release-local/artifacts/orbit-safe-claw-macos-universal-1.2.3.tar.gz",
        version: "1.2.3",
        packageKind: "macos",
        sizeBytes: 2_560,
        valid: true,
        error: "",
      },
      {
        name: "broken-package.zip",
        path: ".release-local/artifacts/broken-package.zip",
        version: "",
        packageKind: "unknown",
        sizeBytes: 512,
        valid: false,
        error: "包校验失败",
      },
    ],
  };
  private session: SessionState = {
    currentBotAlias: "main",
    currentPath: "/",
    isLoggedIn: true,
    token: "mock-session-member",
    userId: 1001,
    accountId: "demo",
    username: "demo",
    role: "member",
    capabilities: [...MEMBER_CAPABILITIES],
    isLocalAdmin: false,
  };
  private lanChatConfig: LanChatConfig = {
    mode: "host",
    roomName: "工作室",
    instanceId: "inst_mock",
    instanceName: "演示机",
    hostUrl: "",
    roomKey: "tcbr_mock_demo",
    roomKeyPreview: "tcbr...demo",
    lanOnly: true,
    autoConnect: true,
  };
  private lanChatUsers: LanChatParticipant[] = [
    {
      roomUserId: "inst_b:member_bob",
      accountId: "member_bob",
      username: "bob",
      displayName: "Bob",
      instanceId: "inst_b",
      instanceName: "设计机",
      online: true,
      lastSeenAt: "2026-05-18T12:00:00+08:00",
    },
  ];
  private lanChatConversations = new Map<string, LanChatConversation>([
    ["group:default", {
      id: "group:default",
      kind: "group",
      title: "工作室",
      participantIds: [],
      lastMessage: null,
      unreadCount: 0,
      updatedAt: "2026-05-18T12:00:00+08:00",
    }],
  ]);
  private lanChatMessages: LanChatMessage[] = [];
  private lanChatReadSeq = new Map<string, number>();
  private lanChatSocketListeners = new Set<(event: LanChatEvent) => void>();

  private normalizeEnvValue(item: EnvConfigItem, patchValue: EnvConfigPatchValue): EnvConfigItem["value"] {
    if (patchValue && typeof patchValue === "object" && !Array.isArray(patchValue)) {
      if (patchValue.masked) {
        return item.value;
      }
      if (patchValue.action === "clear") {
        return item.type === "csv" ? [] : item.type === "boolean" ? false : item.type === "number" ? 0 : "";
      }
      if (patchValue.action === "regenerate") {
        return `mock_${Math.random().toString(36).slice(2, 14)}`;
      }
      return this.normalizeEnvValue(item, patchValue.value ?? "");
    }
    if (item.type === "boolean") {
      return patchValue === true || patchValue === "true" || patchValue === "1";
    }
    if (item.type === "number") {
      return Number(patchValue || 0);
    }
    if (item.type === "csv") {
      return Array.isArray(patchValue)
        ? patchValue.map(String)
        : String(patchValue || "").split(",").map((value) => value.trim()).filter(Boolean);
    }
    return String(patchValue ?? "");
  }

  private buildEnvPatchResult(input: EnvConfigPatchInput, apply: boolean): EnvConfigPatchResult {
    const changedKeys: string[] = [];
    const restartRequiredKeys: string[] = [];
    const rebuildRequiredKeys: string[] = [];
    const nextItems = this.envItems.map((item) => {
      if (!Object.prototype.hasOwnProperty.call(input.values, item.key)) {
        return item;
      }
      const nextValue = this.normalizeEnvValue(item, input.values[item.key]);
      const currentText = Array.isArray(item.value) ? item.value.join(",") : String(item.value);
      const nextText = Array.isArray(nextValue) ? nextValue.join(",") : String(nextValue);
      if (currentText === nextText) {
        return item;
      }
      changedKeys.push(item.key);
      if (item.restartRequired) {
        restartRequiredKeys.push(item.key);
      }
      if (item.rebuildRequired) {
        rebuildRequiredKeys.push(item.key);
      }
      return {
        ...item,
        value: nextValue,
        source: "env",
        masked: item.sensitive && nextText.length > 0,
      };
    });
    if (apply) {
      this.envItems = nextItems;
    }
    return {
      changedKeys,
      restartRequiredKeys,
      rebuildRequiredKeys,
      backupPath: "",
    };
  }

  private moveKey<T>(map: Map<string, T>, oldKey: string, newKey: string) {
    if (!map.has(oldKey)) {
      return;
    }
    const value = map.get(oldKey) as T;
    map.delete(oldKey);
    map.set(newKey, value);
  }

  private moveAgentScopedKeys<T>(map: Map<string, T>, oldAlias: string, newAlias: string) {
    for (const [key, value] of Array.from(map.entries())) {
      if (key !== oldAlias && !key.startsWith(`${oldAlias}:`)) {
        continue;
      }
      map.delete(key);
      map.set(`${newAlias}${key.slice(oldAlias.length)}`, value);
    }
  }

  private currentAccountId() {
    return String(this.session.accountId || this.session.username || "").trim();
  }

  private lanChatSelf(): LanChatParticipant {
    const accountId = this.currentAccountId() || "member_demo";
    const username = this.session.username || "demo";
    return {
      roomUserId: `${this.lanChatConfig.instanceId}:${accountId}`,
      accountId,
      username,
      displayName: username,
      instanceId: this.lanChatConfig.instanceId,
      instanceName: this.lanChatConfig.instanceName,
      online: true,
      lastSeenAt: new Date().toISOString(),
    };
  }

  private lanChatNow() {
    return new Date().toISOString();
  }

  private cloneLanChatMessage(message: LanChatMessage): LanChatMessage {
    return {
      ...message,
      sender: { ...message.sender },
    };
  }

  private cloneLanChatConversation(conversation: LanChatConversation): LanChatConversation {
    return {
      ...conversation,
      participantIds: [...conversation.participantIds],
      lastMessage: conversation.lastMessage ? this.cloneLanChatMessage(conversation.lastMessage) : null,
    };
  }

  private lanChatConversationWithUnread(conversation: LanChatConversation): LanChatConversation {
    const lastReadSeq = this.lanChatReadSeq.get(conversation.id) || 0;
    const unreadCount = this.lanChatMessages
      .filter((message) => message.conversationId === conversation.id && message.seq > lastReadSeq)
      .length;
    return {
      ...this.cloneLanChatConversation(conversation),
      unreadCount,
    };
  }

  private buildLanChatStatus(): LanChatStatus {
    const self = this.lanChatSelf();
    return {
      mode: this.lanChatConfig.mode,
      connected: this.lanChatConfig.mode !== "off",
      roomName: this.lanChatConfig.roomName,
      self,
      onlineUsers: [self, ...this.lanChatUsers.map((user) => ({ ...user }))],
      onlineNodes: [
        { instanceId: this.lanChatConfig.instanceId, connected: this.lanChatConfig.mode !== "off" },
        ...this.lanChatUsers.map((user) => ({ instanceId: user.instanceId, connected: user.online })),
      ],
      lastError: "",
    };
  }

  private emitLanChatEvent(event: LanChatEvent) {
    for (const listener of this.lanChatSocketListeners) {
      listener(event);
    }
  }

  private isLocalAdminSession() {
    return this.session.username.trim() === "127.0.0.1"
      || this.session.role === "admin"
      || this.session.capabilities.includes("manage_register_codes");
  }

  private hasAdminOps() {
    return this.isLocalAdminSession() || this.session.capabilities.includes("admin_ops");
  }

  private ensureAdminUser(accountId: string, username = accountId) {
    const normalizedId = accountId.trim();
    if (!normalizedId || this.adminUsers.has(normalizedId) || this.isLocalAdminSession()) {
      return;
    }
    this.adminUsers.set(normalizedId, {
      accountId: normalizedId,
      username: username.trim() || normalizedId,
      role: "member",
      disabled: false,
      capabilities: resolveMemberCapabilities(username),
      createdAt: new Date().toISOString(),
      allowedBots: Array.from(this.bots.keys()),
      botCreateLimit: MEMBER_BOT_LIMIT,
    });
  }

  private normalizeAllowedBots(allowedBots: string[]) {
    return Array.from(new Set(
      allowedBots
        .map((item) => item.trim())
        .filter(Boolean),
    )).sort((left, right) => left.localeCompare(right, "zh-CN", { numeric: true, sensitivity: "base" }));
  }

  private getAllowedBotsForAccount(accountId: string) {
    const user = this.adminUsers.get(accountId);
    return user ? [...user.allowedBots] : [];
  }

  private setAllowedBotsForAccount(accountId: string, allowedBots: string[]) {
    const user = this.adminUsers.get(accountId);
    if (!user) {
      return [];
    }
    const nextAllowedBots = this.normalizeAllowedBots(allowedBots);
    this.adminUsers.set(accountId, {
      ...user,
      allowedBots: nextAllowedBots,
    });
    return nextAllowedBots;
  }

  private getOwnedBotsForAccount(accountId: string) {
    return Array.from(this.botOwners.entries())
      .filter(([, ownerAccountId]) => ownerAccountId === accountId)
      .map(([alias]) => alias)
      .sort((left, right) => left.localeCompare(right, "zh-CN", { numeric: true, sensitivity: "base" }));
  }

  private canOperateBot(alias: string) {
    if (this.isLocalAdminSession()) {
      return true;
    }
    if (this.session.role === "guest") {
      return alias === "main";
    }
    if (this.session.role !== "member" && this.session.role !== "admin") {
      return false;
    }
    return this.getAllowedBotsForAccount(this.currentAccountId()).includes(alias);
  }

  private effectiveCapabilitiesForBot(alias: string) {
    if (this.canOperateBot(alias)) {
      return [...this.session.capabilities];
    }
    return [...GUEST_CAPABILITIES];
  }

  private buildAdminUser(accountId: string): AdminUser | null {
    const current = this.adminUsers.get(accountId);
    if (!current) {
      return null;
    }
    const ownedBots = this.getOwnedBotsForAccount(accountId);
    return {
      ...current,
      allowedBots: [...current.allowedBots],
      ownedBots,
      ownedBotCount: ownedBots.length,
    };
  }

  private sortedAnnouncements() {
    return [...this.announcements].sort((left, right) => (
      `${right.publishedAt}|${right.id}`.localeCompare(`${left.publishedAt}|${left.id}`)
    ));
  }

  private cloneAnnouncement(item: AnnouncementItem): AnnouncementItem {
    return {
      ...item,
      sections: item.sections.map((section) => ({
        label: section.label,
        items: [...section.items],
      })),
    };
  }

  private formatAnnouncementTimestamp(date: Date) {
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Shanghai",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).formatToParts(date);
    const value = (type: Intl.DateTimeFormatPartTypes) => parts.find((part) => part.type === type)?.value || "";
    const datePart = `${value("year")}-${value("month")}-${value("day")}`;
    const timePart = `${value("hour")}:${value("minute")}`;
    return {
      idBase: `ann-${datePart}-${value("hour")}-${value("minute")}`,
      publishedAt: `${datePart}T${timePart}:00+08:00`,
    };
  }

  private nextAnnouncementId(baseId: string) {
    const existingIds = new Set(this.announcements.map((item) => item.id));
    if (!existingIds.has(baseId)) {
      return baseId;
    }
    let index = 2;
    while (true) {
      const candidate = `${baseId}-${String(index).padStart(2, "0")}`;
      if (!existingIds.has(candidate)) {
        return candidate;
      }
      index += 1;
    }
  }

  private normalizeAnnouncementInput(input: CreateAnnouncementInput): AnnouncementItem {
    const { idBase, publishedAt } = this.formatAnnouncementTimestamp(new Date());
    return this.cloneAnnouncement({
      ...input,
      id: this.nextAnnouncementId(idBase),
      publishedAt,
    });
  }

  private buildAnnouncementList(): AnnouncementListResult {
    const items = this.sortedAnnouncements();
    const latestId = items[0]?.id || "";
    const lastSeenId = this.announcementLastSeenId;
    return {
      items: items.map((item) => this.cloneAnnouncement(item)),
      latestId,
      lastSeenId,
      hasUnseen: Boolean(latestId && latestId !== lastSeenId),
    };
  }

  private getBotSummary(botAlias: string): BotSummary {
    const fallback = this.bots.get("main") || Array.from(this.bots.values())[0];
    const base = this.bots.get(botAlias) || fallback;
    if (!base) {
      return {
        alias: botAlias,
        cliType: "codex",
        status: "running",
        workingDir: DEMO_MAIN_WORKDIR,
        lastActiveText: "运行中",
        cliPath: "codex",
        enabled: true,
        isMain: false,
        promptPresets: [],
        cluster: {
          ...DEFAULT_CLUSTER,
          modelTiers: { ...DEFAULT_CLUSTER.modelTiers },
          reasoningEfforts: { ...DEFAULT_CLUSTER.reasoningEfforts },
          tierConfigs: cloneClusterTierConfigs(),
        },
      };
    }
    const workingDir = this.workdirOverrides.get(base.alias) || base.workingDir;
    const serviceStatus = base.serviceStatus || (base.status === "offline" ? "offline" : "online");
    const activityStatus = base.activityStatus || (base.status === "busy" ? "busy" : "idle");
    const busyAgentIds = base.busyAgentIds || [];
    const busyAgentNames = base.busyAgentNames || [];
    const busyAgentCount = base.busyAgentCount ?? busyAgentIds.length;
    const ownerAccountId = this.botOwners.get(base.alias) || base.ownerAccountId || "";
    return {
      ...base,
      ...(base.cliType === "deepseek" || base.cliType === "opencode" ? {
        executionMode: "cli" as const,
        voice: { enabled: false, reason: "unsupported_cli" },
      } : {}),
      serviceStatus,
      activityStatus,
      busyAgentIds,
      busyAgentNames,
      busyAgentCount,
      workingDir,
      canOperate: typeof base.canOperate === "boolean" ? base.canOperate : this.canOperateBot(base.alias),
      effectiveCapabilities: base.effectiveCapabilities || this.effectiveCapabilitiesForBot(base.alias),
      ownerAccountId,
      ownerUsername: base.ownerUsername || this.adminUsers.get(ownerAccountId)?.username || "",
      isOwnedByCurrentUser: ownerAccountId !== "" && ownerAccountId === this.currentAccountId(),
      promptPresets: clonePromptPresets(base.promptPresets),
      globalPromptPresets: clonePromptPresets(this.globalPromptPresets),
      cluster: base.cluster
        ? {
            ...base.cluster,
            modelTiers: { ...base.cluster.modelTiers },
            reasoningEfforts: { ...base.cluster.reasoningEfforts },
            tierConfigs: cloneClusterTierConfigs(base.cluster.tierConfigs),
          }
        : {
            ...DEFAULT_CLUSTER,
            modelTiers: { ...DEFAULT_CLUSTER.modelTiers },
            reasoningEfforts: { ...DEFAULT_CLUSTER.reasoningEfforts },
            tierConfigs: cloneClusterTierConfigs(),
          },
    };
  }

  private clonePluginSummary(plugin: PluginSummary): PluginSummary {
    return {
      ...plugin,
      config: { ...(plugin.config || {}) },
      configSchema: plugin.configSchema
        ? {
            title: plugin.configSchema.title,
            sections: plugin.configSchema.sections.map((section) => ({
              ...section,
              fields: section.fields.map((field) => ({
                ...field,
                options: "options" in field && field.options
                  ? field.options.map((option) => ({ ...option }))
                  : undefined,
              })),
            })),
          }
        : undefined,
      catalogActions: clonePluginActions(plugin.catalogActions),
      views: plugin.views.map((view) => ({ ...view })),
      fileHandlers: plugin.fileHandlers.map((handler) => ({ ...handler, extensions: [...handler.extensions] })),
      runtime: {
        ...plugin.runtime,
        permissions: { ...plugin.runtime.permissions },
      },
    };
  }

  private cloneInstallablePlugin(plugin: InstallablePluginSummary): InstallablePluginSummary {
    return { ...plugin };
  }

  private getPathTail(path: string): string {
    const parts = path.trim().split(/[\\/]+/).filter(Boolean);
    return parts[parts.length - 1] || "custom-plugin";
  }

  private buildInstalledPluginFromInstallable(plugin: InstallablePluginSummary): PluginSummary {
    return {
      id: plugin.pluginId || plugin.id,
      schemaVersion: 2,
      name: plugin.name,
      version: plugin.version || "0.1.0",
      description: plugin.description,
      enabled: true,
      config: {},
      views: [{ id: "document-view", title: "文档预览", renderer: "document", viewMode: "snapshot", dataProfile: "light" }],
      fileHandlers: [{ id: "docx-preview", label: "文档预览", extensions: [".docx"], viewId: "document-view" }],
      catalogActions: [],
      runtime: {
        type: "python",
        entry: "backend/main.py",
        protocol: "jsonrpc-stdio",
        permissions: buildPluginPermissions({ workspaceRead: true }),
      },
    };
  }

  private buildInstalledPluginFromSourcePath(sourcePath: string): PluginSummary {
    const folderName = this.getPathTail(sourcePath);
    const pluginId = folderName.toLowerCase();
    const title = folderName
      .split(/[-_]+/)
      .filter(Boolean)
      .map((part) => part[0]?.toUpperCase() + part.slice(1))
      .join(" ") || "Custom Plugin";
    return {
      id: pluginId,
      schemaVersion: 2,
      name: title,
      version: "0.1.0",
      description: `${sourcePath} 安装的插件`,
      enabled: true,
      config: {},
      views: [],
      fileHandlers: [],
      catalogActions: [],
      runtime: {
        type: "python",
        entry: "backend/main.py",
        protocol: "jsonrpc-stdio",
        permissions: buildPluginPermissions(),
      },
    };
  }

  private getBrowserPath(botAlias: string): string {
    return this.currentPaths.get(botAlias) || this.getBotSummary(botAlias).workingDir;
  }

  private getFileDirectory(botAlias: string, options: FileReadOptions): string {
    const directory = this.getBrowserPath(botAlias);
    if (options.expectedDirectory !== undefined && this.normalizeMockPath(options.expectedDirectory) !== this.normalizeMockPath(directory)) {
      throw new WebApiClientError("浏览目录已改变，请重新打开文件", { status: 409, code: "browse_directory_changed" });
    }
    return options.workspaceRelative ? this.getBotSummary(botAlias).workingDir : directory;
  }

  private resolveTargetDir(botAlias: string, parentPath?: string): string {
    const candidate = parentPath?.trim();
    return candidate && candidate.length > 0 ? candidate : this.getBrowserPath(botAlias);
  }

  private normalizeMockPath(path: string): string {
    return path.trim().replace(/\\/g, "/").replace(/\/+$/g, "") || "/";
  }

  private resolveFileTreePath(botAlias: string, path: string): string {
    const candidate = this.normalizeMockPath(path);
    if (candidate.startsWith("/")) {
      return candidate;
    }
    const root = this.normalizeMockPath(this.getBrowserPath(botAlias));
    return root === "/" ? `/${candidate}` : `${root}/${candidate}`;
  }

  private splitMockFilePath(fullPath: string) {
    const normalized = this.normalizeMockPath(fullPath);
    const lastSlash = normalized.lastIndexOf("/");
    if (lastSlash <= 0) {
      return { dir: "/", name: normalized.replace(/^\/+/, "") };
    }
    return {
      dir: normalized.slice(0, lastSlash),
      name: normalized.slice(lastSlash + 1),
    };
  }

  private relativeMockPath(botAlias: string, fullPath: string): string {
    const root = this.normalizeMockPath(this.getBrowserPath(botAlias));
    const normalized = this.normalizeMockPath(fullPath);
    if (normalized === root) {
      return "";
    }
    if (normalized.startsWith(`${root}/`)) {
      return normalized.slice(root.length + 1);
    }
    return normalized.replace(/^\/+/, "");
  }

  private buildCopyName(botFiles: Record<string, FileEntry[]>, dir: string, sourceName: string) {
    const dotIndex = sourceName.lastIndexOf(".");
    const hasExtension = dotIndex > 0 && dotIndex < sourceName.length - 1;
    const stem = hasExtension ? sourceName.slice(0, dotIndex) : sourceName;
    const suffix = hasExtension ? sourceName.slice(dotIndex) : "";
    const existing = new Set((botFiles[dir] || []).map((entry) => entry.name));
    let candidate = `${stem} 副本${suffix}`;
    let counter = 2;
    while (existing.has(candidate)) {
      candidate = `${stem} 副本 ${counter}${suffix}`;
      counter += 1;
    }
    return candidate;
  }

  private sortFileEntries(entries: Array<{ name: string; isDir: boolean }>) {
    entries.sort((left, right) => {
      if (left.isDir !== right.isDir) {
        return left.isDir ? -1 : 1;
      }
      return left.name.localeCompare(right.name, "zh-CN");
    });
  }

  private appendChatMessage(botAlias: string, message: ChatMessage) {
    this.appendAgentChatMessage(botAlias, "main", message);
  }

  // Like the host, a named chat reads its child agents' conversations but writes only to its own.
  private checkChatAgent(agentId = "main") {
    if (this.chatSessionId !== "main" && agentId !== "main") {
      throw new WebApiClientError("独立 Agent 仅支持主代理", { code: "invalid_agent_id", status: 400 });
    }
  }

  private agentKey(botAlias: string, agentId = "main") {
    return `${botAlias}:${agentId || "main"}`;
  }

  private getAgentMessages(botAlias: string, agentId = "main") {
    if (agentId === "main") {
      return this.chatMessages[botAlias] || [];
    }
    const key = this.agentKey(botAlias, agentId);
    if (!this.chatMessages[key]) {
      this.chatMessages[key] = [];
    }
    return this.chatMessages[key];
  }

  private appendAgentChatMessage(botAlias: string, agentId: string, message: ChatMessage) {
    this.checkChatAgent(agentId);
    const key = agentId === "main" ? botAlias : this.agentKey(botAlias, agentId);
    if (!this.chatMessages[key]) {
      this.chatMessages[key] = [];
    }
    this.chatMessages[key].push(message);
  }

  private getConversationKey(botAlias: string, agentId = "main") {
    return agentId === "main" ? botAlias : this.agentKey(botAlias, agentId);
  }

  private getFavoriteKey(botAlias: string, agentId = "main", executionMode?: string) {
    return `${this.getConversationKey(botAlias, agentId)}:${"cli"}`;
  }

  private getMessageKeyForFavorite(message: ChatMessage) {
    const provider = message.meta?.nativeSource?.provider || "";
    const sessionId = message.meta?.nativeSource?.sessionId || "";
    if (message.role === "assistant" && (provider || sessionId) && message.createdAt) {
      return [message.role, provider, sessionId, message.createdAt].join("|");
    }
    return `${message.role}|${message.id}`;
  }

  private getFavoriteId(input: FavoriteAnswerInput, botAlias: string, agentId: string, executionMode?: string) {
    const source = [
      botAlias,
      agentId || "main",
      "cli",
      input.conversationId,
      input.messageId,
      input.messageKey,
    ].join("|");
    let hash = 0;
    for (let index = 0; index < source.length; index += 1) {
      hash = ((hash << 5) - hash + source.charCodeAt(index)) | 0;
    }
    return `fav-${Math.abs(hash).toString(36)}`;
  }

  private ensureAgents(botAlias: string) {
    const existing = this.agentsByBot.get(botAlias);
    if (existing) {
      return existing;
    }
    const items = fallbackAgents().map((agent) => ({
      ...agent,
      cluster: { ...DEFAULT_AGENT_CLUSTER },
    }));
    this.agentsByBot.set(botAlias, items);
    return items;
  }

  private cloneAgent(agent: AgentSummary): AgentSummary {
    return { ...agent, cluster: agent.cluster ? { ...agent.cluster } : { ...DEFAULT_AGENT_CLUSTER } };
  }

  private filePath(browserPath: string, filename: string): string {
    return this.normalizeMockPath(/^(?:\/|[A-Za-z]:[\\/])/.test(filename) ? filename : `${browserPath.replace(/[\\/]+$/, "")}/${filename}`);
  }

  private fileKey(botAlias: string, browserPath: string, filename: string): string {
    const absolutePath = this.filePath(browserPath, filename);
    if (this.hdlSourcePaths.has(`${botAlias}:${absolutePath}`)) {
      return `${botAlias}:hdl:${absolutePath}`;
    }
    return `${botAlias}:${absolutePath}`;
  }

  private getFileContent(botAlias: string, browserPath: string, filename: string): string {
    const key = this.fileKey(botAlias, browserPath, filename);
    if (this.fileContents.has(key)) {
      return this.fileContents.get(key) || "";
    }
    return `Mock full content for ${filename}\n\nThis is the full file content.`;
  }

  private getFileVersion(botAlias: string, browserPath: string, filename: string): number {
    const key = this.fileKey(botAlias, browserPath, filename);
    if (!this.fileVersions.has(key)) {
      this.fileVersions.set(key, Date.now() * 1_000_000);
    }
    return this.fileVersions.get(key) || Date.now() * 1_000_000;
  }

  private setFileState(botAlias: string, browserPath: string, filename: string, content: string): number {
    const key = this.fileKey(botAlias, browserPath, filename);
    const version = Date.now() * 1_000_000 + Math.floor(Math.random() * 1_000);
    this.fileContents.set(key, content);
    this.fileVersions.set(key, version);
    return version;
  }

  async getPublicHostInfo(): Promise<PublicHostInfo> {
    return {
      username: "demo",
      operatingSystem: "Windows 11",
      hardwarePlatform: "AMD64",
      hardwareSpec: "16 逻辑核心 · 32 GB 内存",
    };
  }

  async login(_input: { username: string; password: string } | string): Promise<SessionState> {
    const legacyToken = typeof _input === "string"
      ? _input
      : !_input.password
        ? _input.username.trim()
        : "";
    const username = typeof _input === "string"
      ? _input.trim() || "alice"
      : _input.username.trim() || "alice";
    this.session = {
      currentBotAlias: "main",
      currentPath: "/",
      isLoggedIn: true,
      token: legacyToken || "mock-session-member",
      userId: 1001,
      accountId: username,
      username,
      role: "member",
      capabilities: resolveMemberCapabilities(username),
      isLocalAdmin: username === "127.0.0.1",
    };
    this.ensureAdminUser(this.currentAccountId(), username);
    return { ...this.session };
  }

  async register(input: { username: string; password: string; registerCode: string }): Promise<SessionState> {
    this.session = {
      currentBotAlias: "main",
      currentPath: "/",
      isLoggedIn: true,
      token: "mock-session-member",
      userId: 1001,
      accountId: input.username,
      username: input.username,
      role: "member",
      capabilities: resolveMemberCapabilities(input.username),
      isLocalAdmin: input.username === "127.0.0.1",
    };
    this.ensureAdminUser(this.currentAccountId(), input.username);
    const grant = this.findRegisterCodeGrant(input.registerCode);
    const accountId = this.currentAccountId();
    const user = this.adminUsers.get(accountId);
    if (grant !== undefined && user) {
      // Mirrors the host: a legacy code (no grant) yields the read-only base set and no Bot.
      const capabilities = grant ? [...grant.capabilities] : [...REGISTER_CODE_BASE_CAPABILITIES];
      this.session = { ...this.session, capabilities };
      this.adminUsers.set(accountId, {
        ...user,
        capabilities: [...capabilities],
        allowedBots: this.normalizeAllowedBots(grant ? grant.allowedBots : []),
      });
    }
    return { ...this.session };
  }

  /** `undefined` when no stored code matches, `null` for a legacy code without a grant. */
  private findRegisterCodeGrant(code: string): RegisterCodeGrant | null | undefined {
    const normalized = code.trim();
    for (const [codeId, plaintext] of this.registerCodePlaintext) {
      if (plaintext !== normalized) continue;
      const item = this.registerCodes.find((entry) => entry.codeId === codeId);
      if (!item) return undefined;
      return item.grant ? cloneRegisterCodeGrant(item.grant) : null;
    }
    return undefined;
  }

  async loginGuest(): Promise<SessionState> {
    this.session = {
      currentBotAlias: "main",
      currentPath: "/",
      isLoggedIn: true,
      token: "mock-session-guest",
      userId: 0,
      accountId: "guest",
      username: "guest",
      role: "guest",
      capabilities: [...GUEST_CAPABILITIES],
      isLocalAdmin: false,
    };
    return { ...this.session };
  }

  async restoreSession(): Promise<SessionState> {
    this.ensureAdminUser(this.currentAccountId(), this.session.username);
    return { ...this.session };
  }

  async logout(): Promise<void> {
    this.session = {
      currentBotAlias: "",
      currentPath: "",
      isLoggedIn: false,
      token: "",
      userId: undefined,
      accountId: "",
      username: "",
      role: "guest",
      capabilities: [],
      isLocalAdmin: false,
    };
  }

  private builtinUiThemes(): ThemeLibrary {
    return structuredClone(themePresets as unknown as ThemeLibrary);
  }

  private readUiThemeState(): Partial<MockThemeLibraryState> {
    try {
      const raw = localStorage.getItem("web-mock-ui-themes:global:v1");
      const parsed = raw ? JSON.parse(raw) : {};
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) return parsed;
    } catch {
      // Fall back to the in-memory mock state when storage is unavailable.
    }
    return MockWebBotClient.uiThemeMemory || {};
  }

  private uiThemeLibrary(requireAuth = true): ThemeLibrary {
    if (requireAuth && !this.session.isLoggedIn) {
      throw new WebApiClientError("请先登录", { status: 401, code: "unauthorized" });
    }
    const state = this.readUiThemeState();
    const library = this.builtinUiThemes();
    const accountSelection = requireAuth ? state.selectedThemeIds?.[this.currentAccountId()] : undefined;
    const selectedThemeId = typeof accountSelection === "string"
      && library.themes.some((theme) => theme.id === accountSelection)
      ? accountSelection
      : typeof state.selectedThemeId === "string"
        && library.themes.some((theme) => theme.id === state.selectedThemeId)
        ? state.selectedThemeId
      : library.selectedThemeId;
    const revision = Number.isSafeInteger(state.revision) && (state.revision as number) >= 0
      ? state.revision as number
      : library.revision;
    if ((state.scope !== undefined && state.scope !== "global")
      || (state.schemaVersion !== undefined && state.schemaVersion !== 1)) {
      throw new WebApiClientError("主题库格式不受支持", { status: 400, code: "unsupported_theme_schema" });
    }
    return structuredClone({
      ...library,
      revision,
      selectedThemeId,
      themes: library.themes.map((theme) => ({
        ...theme,
        appearance: this.uiThemeAppearance(theme.appearance),
      })),
    });
  }

  private mutateUiThemes(expectedRevision: number, change: (library: ThemeLibrary) => void): ThemeLibrary {
    const library = this.uiThemeLibrary();
    if (this.session.role === "guest" || this.currentAccountId() === "guest") {
      throw new WebApiClientError("请登录正式账户后管理主题", { status: 403, code: "theme_readonly" });
    }
    if (!Number.isSafeInteger(expectedRevision) || expectedRevision < 0) {
      throw new WebApiClientError("主题库版本必须是非负安全整数", { status: 400, code: "invalid_theme" });
    }
    if (expectedRevision !== library.revision) {
      throw new WebApiClientError("主题库已在其他页面更新，请重新加载后再保存", {
        status: 409, code: "theme_revision_conflict", data: { revision: library.revision },
      });
    }
    change(library);
    library.revision += 1;
    const state = this.readUiThemeState();
    const selectedThemeIds = {
      ...(state.selectedThemeIds || {}),
      [this.currentAccountId()]: library.selectedThemeId,
    };
    const persisted: MockThemeLibraryState = {
      ...library,
      selectedThemeId: typeof state.selectedThemeId === "string" ? state.selectedThemeId : this.builtinUiThemes().selectedThemeId,
      selectedThemeIds,
    };
    MockWebBotClient.uiThemeMemory = structuredClone(persisted);
    try { localStorage.setItem("web-mock-ui-themes:global:v1", JSON.stringify(persisted)); } catch { /* Keep the shared in-memory library available. */ }
    return library;
  }

  private findUiTheme(library: ThemeLibrary, id: string, writable = false): UiTheme {
    const theme = library.themes.find((item) => item.id === id);
    if (!theme) throw new WebApiClientError("主题不存在", { status: 404, code: "theme_not_found" });
    if (writable && theme.readonly) {
      throw new WebApiClientError("该主题是只读主题，请复制后编辑", { status: 403, code: "theme_readonly" });
    }
    return theme;
  }

  private uiThemeName(name: string): string {
    if (typeof name !== "string" || !name.trim() || name.trim().length > 80 || /[\u0000-\u001f]/.test(name)) {
      throw new WebApiClientError("主题名称须为 1 到 80 个字符且不含控制字符", { status: 400, code: "invalid_theme" });
    }
    return name.trim();
  }

  private uiThemeInput(input: ThemeCreateInput | ThemeUpdateInput, create: boolean): void {
    if (input.schemaVersion !== 1) {
      throw new WebApiClientError("不支持此主题数据版本，请更新应用后重试", { status: 400, code: "unsupported_theme_schema" });
    }
    const allowed = ["schemaVersion", "expectedRevision", "name", "appearance", "activate", ...(create ? ["sourceId"] : [])];
    if (Object.keys(input).some((key) => !allowed.includes(key)) || ("activate" in input && typeof input.activate !== "boolean")) {
      throw new WebApiClientError("主题请求包含不支持的字段或值", { status: 400, code: "invalid_theme" });
    }
  }

  private uiThemeAppearance(appearance: ThemeAppearance): ThemeAppearance {
    const invalid = () => new WebApiClientError("主题配色包含不支持的字段、颜色或透明度", { status: 400, code: "invalid_theme" });
    if (!appearance || Object.keys(appearance).some((key) => key !== "colors" && key !== "typography" && key !== "material" && key !== "illustrations") || !appearance.colors) throw invalid();
    const { colors } = appearance;
    if (Object.keys(colors).some((key) => key !== "scheme" && key !== "overrides")
      || !["light", "dark"].includes(colors.scheme) || !colors.overrides
      || typeof colors.overrides !== "object" || Array.isArray(colors.overrides)) throw invalid();
    const overrides: Record<string, string> = {};
    for (const [key, value] of Object.entries(colors.overrides)) {
      const token = themeCatalog.tokens.find((item) => item.key === key);
      if (!token || typeof value !== "string" || !/^#(?:[\da-f]{3}|[\da-f]{4}|[\da-f]{6}|[\da-f]{8})$/i.test(value.trim())) throw invalid();
      let hex = value.trim().slice(1).toUpperCase();
      if (hex.length <= 4) hex = [...hex].map((char) => char + char).join("");
      if (hex.length === 6) hex += "FF";
      if (!token.allowAlpha && hex.slice(-2) !== "FF") throw invalid();
      overrides[key] = `#${hex}`;
    }
    if (appearance.typography !== undefined && !isChatTypography(appearance.typography)) throw invalid();
    if (appearance.material !== undefined && !isThemeMaterial(appearance.material)) throw invalid();
    let illustrations: ReturnType<typeof normalizeIllustrations>;
    try { illustrations = normalizeIllustrations(appearance.illustrations); }
    catch { throw invalid(); }
    return {
      colors: { scheme: colors.scheme, overrides },
      typography: normalizeChatTypography(appearance.typography || DEFAULT_CHAT_TYPOGRAPHY),
      ...(appearance.material === undefined ? {} : { material: normalizeThemeMaterial(appearance.material) }),
      illustrations,
    };
  }

  async listPublicUiThemes(): Promise<ThemeLibrary> {
    return this.uiThemeLibrary(false);
  }

  async listUiThemes(): Promise<ThemeLibrary> {
    return this.uiThemeLibrary();
  }

  async uploadThemeAsset(file: File): Promise<ThemeIllustrationAsset> {
    if (this.session.role === "guest" || this.currentAccountId() === "guest") {
      throw new WebApiClientError("请登录正式账户后管理主题", { status: 403, code: "theme_readonly" });
    }
    throw new WebApiClientError("预置主题由应用发布，不能修改", { status: 403, code: "theme_readonly" });
  }

  async createUiTheme(input: ThemeCreateInput): Promise<ThemeLibrary> {
    throw new WebApiClientError("预置主题由应用发布，不能修改", { status: 403, code: "theme_readonly" });
  }

  async importUiThemes(input: ThemeImportInput): Promise<ThemeLibrary> {
    throw new WebApiClientError("预置主题由应用发布，不能修改", { status: 403, code: "theme_readonly" });
  }

  async updateUiTheme(id: string, input: ThemeUpdateInput): Promise<ThemeLibrary> {
    throw new WebApiClientError("预置主题由应用发布，不能修改", { status: 403, code: "theme_readonly" });
  }

  async deleteUiTheme(id: string, expectedRevision: number): Promise<ThemeLibrary> {
    throw new WebApiClientError("预置主题由应用发布，不能修改", { status: 403, code: "theme_readonly" });
  }

  async selectUiTheme(id: string, expectedRevision: number): Promise<ThemeLibrary> {
    return this.mutateUiThemes(expectedRevision, (library) => {
      this.findUiTheme(library, id);
      library.selectedThemeId = id;
    });
  }

  private assertChatReadStateAvailable() {
    if (this.session.role === "guest" || this.currentAccountId() === "guest") {
      throw new WebApiClientError("访客的未读状态只保存在当前浏览器", { status: 403, code: "chat_read_state_unavailable" });
    }
  }

  async setCurrentBot(alias: string): Promise<void> {
    if (this.session.role !== "guest") this.session = { ...this.session, currentBotAlias: alias };
  }

  async getChatReadState(): Promise<ChatReadState> {
    this.assertChatReadStateAvailable();
    return { initialized: this.chatReadState.initialized, reads: { ...this.chatReadState.reads } };
  }

  async markChatRead(reads: Record<string, string>): Promise<ChatReadState> {
    this.assertChatReadStateAvailable();
    const next = { ...this.chatReadState.reads };
    for (const [alias, value] of Object.entries(reads)) {
      const previous = next[alias] || "";
      if (value && (!previous || Date.parse(value) > Date.parse(previous))) {
        next[alias] = value;
      }
    }
    this.chatReadState = { initialized: true, reads: next };
    return { initialized: true, reads: { ...next } };
  }

  async listAnnouncements(): Promise<AnnouncementListResult> {
    return this.buildAnnouncementList();
  }

  async markAnnouncementsSeen(latestId: string): Promise<AnnouncementListResult> {
    if (latestId && !this.announcements.some((item) => item.id === latestId)) {
      throw new WebApiClientError("公告不存在", { status: 400, code: "invalid_announcement" });
    }
    const items = this.sortedAnnouncements();
    const currentIndex = items.findIndex((item) => item.id === this.announcementLastSeenId);
    const nextIndex = items.findIndex((item) => item.id === latestId);
    if (currentIndex < 0 || (nextIndex >= 0 && nextIndex < currentIndex)) {
      this.announcementLastSeenId = latestId;
    }
    return this.buildAnnouncementList();
  }

  async upsertAnnouncement(input: CreateAnnouncementInput): Promise<AnnouncementItem> {
    if (!this.isLocalAdminSession()) {
      throw new WebApiClientError("无权发布公告", { status: 403, code: "forbidden" });
    }
    const normalized = this.normalizeAnnouncementInput(input);
    this.announcements = [
      normalized,
      ...this.announcements.filter((item) => item.id !== normalized.id),
    ];
    return this.cloneAnnouncement(normalized);
  }

  async deleteAnnouncement(id: string): Promise<{ deleted: boolean }> {
    if (!this.isLocalAdminSession()) {
      throw new WebApiClientError("无权删除公告", { status: 403, code: "forbidden" });
    }
    const before = this.announcements.length;
    this.announcements = this.announcements.filter((item) => item.id !== id);
    return { deleted: this.announcements.length !== before };
  }

  private requireScheduleAdmin() {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权管理定时任务", { status: 403, code: "forbidden" });
    }
  }

  private canAllowUnsafeScheduledCli() {
    return this.isLocalAdminSession() || this.session.capabilities.includes("run_unsafe_cli");
  }

  private findScheduledTask(id: string) {
    const item = this.scheduledTasks.items.find((candidate) => candidate.id === id);
    if (!item) throw new WebApiClientError("定时任务不存在", { status: 404, code: "schedule_not_found" });
    return item;
  }

  private validateScheduledTask(input: ScheduledTaskInput) {
    const invalid = (message: string) => new WebApiClientError(message, { status: 400, code: "invalid_schedule" });
    if (!input.name.trim()) throw invalid("请填写任务名称");
    if (!this.bots.has(input.botAlias)) throw invalid("目标 Bot 不存在");
    if (!input.prompt.trim()) throw invalid("请填写指令内容");
    if (input.prompt.length > MOCK_SCHEDULE_LIMITS.maxPromptChars) throw invalid("指令内容过长");
    if (input.trigger.type === "daily" && !input.trigger.weekdays.length) throw invalid("至少选择一天");
    if (input.trigger.type === "interval" && input.trigger.minutes < MOCK_SCHEDULE_LIMITS.minIntervalMinutes) {
      throw invalid(`间隔不能少于 ${MOCK_SCHEDULE_LIMITS.minIntervalMinutes} 分钟`);
    }
    if (input.allowUnsafeCli && !this.canAllowUnsafeScheduledCli()) {
      throw new WebApiClientError("当前账号无权为定时任务启用高风险 CLI", { status: 403, code: "schedule_unsafe_forbidden" });
    }
  }

  async listScheduledTasks(): Promise<ScheduledTaskListResult> {
    this.requireScheduleAdmin();
    return {
      items: this.scheduledTasks.items.map((item) => cloneScheduledTask(item)),
      defaultTimezone: "Asia/Shanghai",
      canAllowUnsafeCli: this.canAllowUnsafeScheduledCli(),
      targets: Array.from(this.bots.values())
        .filter((bot) => !bot.archived)
        .map((bot) => ({ alias: bot.alias, cliType: bot.cliType })),
      limits: { ...MOCK_SCHEDULE_LIMITS },
    };
  }

  async createScheduledTask(input: ScheduledTaskInput): Promise<ScheduledTask> {
    this.requireScheduleAdmin();
    this.validateScheduledTask(input);
    const now = new Date().toISOString();
    this.scheduledTaskSeq += 1;
    const trigger: ScheduledTaskTrigger = input.trigger.type === "interval" && !input.trigger.anchor
      ? { ...input.trigger, anchor: now }
      : input.trigger;
    const item: ScheduledTask = {
      ...input,
      trigger,
      id: `sch_mock_${Date.now().toString(36)}_${this.scheduledTaskSeq}`,
      revision: 1,
      agentId: "main",
      nextRunAt: mockScheduleNextRunAt(trigger, input.enabled),
      disabledReason: "",
      createdBy: { accountId: this.session.accountId, username: this.session.username },
      createdAt: now,
      updatedAt: now,
      activeRunId: "",
      lastRun: null,
    };
    this.scheduledTasks.items = [...this.scheduledTasks.items, item];
    this.scheduledTasks.runs.set(item.id, []);
    return cloneScheduledTask(item);
  }

  async updateScheduledTask(id: string, input: ScheduledTaskPatchInput): Promise<ScheduledTask> {
    this.requireScheduleAdmin();
    const current = this.findScheduledTask(id);
    if (input.revision !== current.revision) {
      throw new WebApiClientError("定时任务已被其他人修改", { status: 409, code: "schedule_conflict" });
    }
    const { revision: _revision, ...fields } = input;
    const merged: ScheduledTaskInput = {
      name: current.name,
      botAlias: current.botAlias,
      prompt: current.prompt,
      trigger: current.trigger,
      timezone: current.timezone,
      busyPolicy: current.busyPolicy,
      maxWaitMinutes: current.maxWaitMinutes,
      misfireGraceMinutes: current.misfireGraceMinutes,
      allowUnsafeCli: current.allowUnsafeCli,
      enabled: current.enabled,
      ...fields,
    };
    this.validateScheduledTask({ ...merged, allowUnsafeCli: fields.allowUnsafeCli === true && merged.allowUnsafeCli });
    const next: ScheduledTask = {
      ...current,
      ...merged,
      revision: current.revision + 1,
      nextRunAt: mockScheduleNextRunAt(merged.trigger, merged.enabled),
      disabledReason: merged.enabled ? "" : current.disabledReason,
      updatedAt: new Date().toISOString(),
    };
    this.scheduledTasks.items = this.scheduledTasks.items.map((item) => (item.id === id ? next : item));
    return cloneScheduledTask(next);
  }

  async deleteScheduledTask(id: string): Promise<{ deleted: boolean; id: string }> {
    this.requireScheduleAdmin();
    this.findScheduledTask(id);
    this.scheduledTasks.items = this.scheduledTasks.items.filter((item) => item.id !== id);
    this.scheduledTasks.runs.delete(id);
    return { deleted: true, id };
  }

  private recordScheduledTaskRun(id: string, run: ScheduledTaskRun) {
    const runs = this.scheduledTasks.runs.get(id) || [];
    this.scheduledTasks.runs.set(id, [run, ...runs.filter((item) => item.id !== run.id)].slice(0, 50));
    this.scheduledTasks.items = this.scheduledTasks.items.map((item) => (item.id === id
      ? {
        ...item,
        lastRun: run,
        activeRunId: ["pending", "waiting", "running"].includes(run.status) ? run.id : "",
      }
      : item));
  }

  async runScheduledTaskNow(id: string): Promise<ScheduledTaskRun> {
    this.requireScheduleAdmin();
    const item = this.findScheduledTask(id);
    if (item.activeRunId) {
      throw new WebApiClientError("该定时任务已有运行中的记录", { status: 409, code: "schedule_run_active" });
    }
    const now = new Date().toISOString();
    this.scheduledTaskSeq += 1;
    const run: ScheduledTaskRun = {
      id: `run_mock_${Date.now().toString(36)}_${this.scheduledTaskSeq}`,
      scheduleId: id,
      plannedAt: now,
      trigger: "manual",
      status: "running",
      reasonCode: "",
      reasonMessage: "",
      botAlias: item.botAlias,
      conversationId: `conv_mock_${this.scheduledTaskSeq}`,
      turnId: "",
      assistantMessageId: "",
      preview: "",
      unsafeDowngraded: false,
      createdAt: now,
      startedAt: now,
      finishedAt: "",
    };
    this.recordScheduledTaskRun(id, run);
    globalThis.setTimeout(() => {
      const latest = this.scheduledTasks.runs.get(id)?.find((candidate) => candidate.id === run.id);
      if (!latest || latest.status !== "running") return;
      this.recordScheduledTaskRun(id, {
        ...latest,
        status: "completed",
        preview: "（演示）已按指令完成本次运行。",
        finishedAt: new Date().toISOString(),
      });
    }, 4000);
    return cloneScheduledTaskRun(run);
  }

  async listScheduledTaskRuns(id: string, limit = 20): Promise<ScheduledTaskRun[]> {
    this.requireScheduleAdmin();
    this.findScheduledTask(id);
    return (this.scheduledTasks.runs.get(id) || []).slice(0, Math.max(1, limit)).map(cloneScheduledTaskRun);
  }

  async cancelScheduledTaskRun(id: string, runId: string): Promise<ScheduledTaskRun> {
    this.requireScheduleAdmin();
    this.findScheduledTask(id);
    const run = this.scheduledTasks.runs.get(id)?.find((candidate) => candidate.id === runId);
    if (!run) throw new WebApiClientError("运行记录不存在", { status: 404, code: "schedule_run_not_found" });
    if (!["pending", "waiting", "running"].includes(run.status)) return cloneScheduledTaskRun(run);
    const cancelled: ScheduledTaskRun = {
      ...run,
      status: "cancelled",
      reasonCode: "cancelled",
      reasonMessage: "已由管理员取消",
      finishedAt: new Date().toISOString(),
    };
    this.recordScheduledTaskRun(id, cancelled);
    return cloneScheduledTaskRun(cancelled);
  }

  async listRegisterCodes(): Promise<RegisterCodeItem[]> {
    return this.registerCodes.map((item) => cloneRegisterCodeItem(item));
  }

  async createRegisterCode(input: { maxUses: number; grant: RegisterCodeGrant }): Promise<RegisterCodeCreateResult> {
    const maxUses = input.maxUses;
    this.assertRegisterCodeGrant(input.grant);
    const code = `INV-${String(this.registerCodes.length + 1).padStart(3, "0")}`;
    const created: RegisterCodeCreateResult = {
      codeId: `invite-${Date.now()}`,
      code,
      codePreview: `INV***${String(this.registerCodes.length + 1).padStart(3, "0")}`,
      disabled: false,
      maxUses,
      usedCount: 0,
      remainingUses: maxUses,
      createdAt: new Date().toISOString(),
      createdBy: "127.0.0.1",
      lastUsedAt: "",
      usage: [],
      grant: cloneRegisterCodeGrant(input.grant),
    };
    this.registerCodes = [created, ...this.registerCodes];
    this.registerCodePlaintext.set(created.codeId, code);
    return { ...cloneRegisterCodeItem(created), code };
  }

  private assertRegisterCodeGrant(grant: RegisterCodeGrant) {
    if (grant.capabilities.includes("manage_register_codes")) {
      throw new WebApiClientError("邀请码不能授予邀请码/用户管理能力", { status: 400, code: "invalid_register_code_grant" });
    }
    const unknown = grant.allowedBots.filter((alias) => !this.bots.has(alias));
    if (unknown.length) {
      throw new WebApiClientError(`未知 Bot: ${unknown.join(", ")}`, { status: 400, code: "unknown_bot_alias" });
    }
  }

  async updateRegisterCode(
    codeId: string,
    input: { maxUsesDelta?: number; disabled?: boolean; grant?: RegisterCodeGrant },
  ): Promise<RegisterCodeItem> {
    const index = this.registerCodes.findIndex((item) => item.codeId === codeId);
    if (index < 0) {
      throw new WebApiClientError("邀请码不存在", { status: 404, code: "register_code_not_found" });
    }
    const current = this.registerCodes[index];
    const nextMaxUses = typeof input.maxUsesDelta === "number" ? current.maxUses + input.maxUsesDelta : current.maxUses;
    if (nextMaxUses < current.usedCount || nextMaxUses <= 0) {
      throw new WebApiClientError("使用次数无效", { status: 400, code: "invalid_register_code_max_uses" });
    }
    const updated: RegisterCodeItem = {
      ...current,
      maxUses: nextMaxUses,
      remainingUses: nextMaxUses - current.usedCount,
      disabled: typeof input.disabled === "boolean" ? input.disabled : current.disabled,
    };
    if (input.grant) {
      this.assertRegisterCodeGrant(input.grant);
      updated.grant = cloneRegisterCodeGrant(input.grant);
    }
    this.registerCodes[index] = updated;
    return cloneRegisterCodeItem(updated);
  }

  async deleteRegisterCode(codeId: string): Promise<void> {
    this.registerCodes = this.registerCodes.filter((item) => item.codeId !== codeId);
    this.registerCodePlaintext.delete(codeId);
  }

  async listAdminUsers(): Promise<AdminUser[]> {
    if (!this.isLocalAdminSession()) {
      throw new WebApiClientError("无权查看用户权限", { status: 403, code: "forbidden" });
    }
    return Array.from(this.adminUsers.keys())
      .sort((left, right) => left.localeCompare(right))
      .map((accountId) => this.buildAdminUser(accountId));
  }

  async updateUser(accountId: string, input: AdminUserUpdateInput): Promise<AdminUser> {
    if (!this.isLocalAdminSession()) {
      throw new WebApiClientError("无权修改用户", { status: 403, code: "forbidden" });
    }
    const current = this.adminUsers.get(accountId);
    if (!current) {
      throw new WebApiClientError("用户不存在", { status: 404, code: "user_not_found" });
    }
    const nextRole = input.role || current.role;
    if (nextRole === "admin" && current.role !== "admin") {
      const existingAdmin = Array.from(this.adminUsers.values()).find((user) => user.role === "admin");
      if (existingAdmin && existingAdmin.accountId !== accountId) {
        throw new WebApiClientError("管理员账号已存在，最多只能指定一个管理员", { status: 409, code: "admin_exists" });
      }
    }
    const nextCapabilities = nextRole === "admin"
      ? [...SUPER_ADMIN_CAPABILITIES]
      : (Array.isArray(input.capabilities)
        ? [...input.capabilities]
        : (current.role === "admin" ? [...MEMBER_CAPABILITIES] : current.capabilities));
    this.adminUsers.set(accountId, {
      ...current,
      role: nextRole,
      disabled: typeof input.disabled === "boolean" ? input.disabled : current.disabled,
      capabilities: nextCapabilities,
    });
    if (this.currentAccountId() === accountId) {
      this.session = {
        ...this.session,
        role: nextRole,
        capabilities: [...nextCapabilities],
        isLocalAdmin: nextRole === "admin",
      };
    }
    return this.buildAdminUser(accountId);
  }

  async updateUserBotPermissions(accountId: string, allowedBots: string[]): Promise<UserBotPermissions> {
    if (!this.isLocalAdminSession()) {
      throw new WebApiClientError("无权修改权限", { status: 403, code: "forbidden" });
    }
    if (!this.adminUsers.has(accountId)) {
      throw new WebApiClientError("用户不存在", { status: 404, code: "user_not_found" });
    }
    const normalized = this.normalizeAllowedBots(allowedBots);
    this.setAllowedBotsForAccount(accountId, normalized);
    return {
      accountId,
      allowedBots: [...normalized],
    };
  }

  private botChatTranslationEnabled = new Map<string, boolean>();

  async getBotChatTranslationConfig(botAlias: string): Promise<BotChatTranslationConfig> {
    return {
      enabled: this.botChatTranslationEnabled.get(botAlias) ?? true,
      global_translate_user_enabled: this.chatTranslationConfig.translate_user_enabled,
      global_translate_assistant_enabled: this.chatTranslationConfig.translate_assistant_enabled,
      can_edit: this.hasAdminOps() || this.session.role === "member",
    };
  }

  async updateBotChatTranslationConfig(botAlias: string, enabled: boolean): Promise<BotChatTranslationConfig> {
    const config = await this.getBotChatTranslationConfig(botAlias);
    if (!config.can_edit) throw new WebApiClientError("无权修改 Bot 聊天翻译设置", { status: 403, code: "forbidden" });
    this.botChatTranslationEnabled.set(botAlias, enabled);
    return { ...config, enabled };
  }

  async getChatTranslationConfig(): Promise<ChatTranslationConfig> {
    if (!this.hasAdminOps()) throw new WebApiClientError("无权查看聊天翻译配置", { status: 403, code: "forbidden" });
    return { ...this.chatTranslationConfig };
  }

  async updateChatTranslationConfig(input: ChatTranslationConfigInput): Promise<ChatTranslationConfig> {
    if (!this.hasAdminOps()) throw new WebApiClientError("无权修改聊天翻译配置", { status: 403, code: "forbidden" });
    const { api_key, clear_api_key, cli_params, ...config } = input;
    const next: ChatTranslationConfig = {
      ...this.chatTranslationConfig,
      ...config,
      api_key_configured: clear_api_key ? false : Boolean(api_key?.trim() || this.chatTranslationConfig.api_key_configured),
    };
    // A request carries the selected CLI's parameters; each CLI keeps its own block.
    const selected = next.cli_options[next.cli_type];
    if (selected && cli_params) {
      next.cli_options = {
        ...next.cli_options,
        [next.cli_type]: { ...selected, params: { ...selected.params, ...cli_params } },
      };
    }
    next.cli_params = { ...(next.cli_options[next.cli_type]?.params || {}) };
    this.chatTranslationConfig = next;
    return this.getChatTranslationConfig();
  }

  async getInlineCompletionConfig(): Promise<InlineCompletionConfig> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权查看 AI inline 补全配置", { status: 403, code: "forbidden" });
    }
    return { ...this.inlineCompletionConfig, denyGlobs: [...this.inlineCompletionConfig.denyGlobs] };
  }

  async updateInlineCompletionConfig(input: InlineCompletionConfigInput): Promise<InlineCompletionConfig> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权修改 AI inline 补全配置", { status: 403, code: "forbidden" });
    }
    const apiKeySet = input.clearApiKey
      ? false
      : input.apiKey
        ? true
        : this.inlineCompletionConfig.apiKeySet;
    const next: InlineCompletionConfig = {
      ...this.inlineCompletionConfig,
      enabled: input.enabled ?? this.inlineCompletionConfig.enabled,
      providerType: input.providerType ?? this.inlineCompletionConfig.providerType,
      baseUrl: input.baseUrl ?? this.inlineCompletionConfig.baseUrl,
      apiKeySet,
      model: input.model ?? this.inlineCompletionConfig.model,
      temperature: input.temperature ?? this.inlineCompletionConfig.temperature,
      maxOutputTokens: input.maxOutputTokens ?? this.inlineCompletionConfig.maxOutputTokens,
      requestTimeoutSeconds: input.requestTimeoutSeconds ?? this.inlineCompletionConfig.requestTimeoutSeconds,
      autoTriggerEnabled: input.autoTriggerEnabled ?? this.inlineCompletionConfig.autoTriggerEnabled,
      autoTriggerDelayMs: input.autoTriggerDelayMs ?? this.inlineCompletionConfig.autoTriggerDelayMs,
      manualTriggerEnabled: input.manualTriggerEnabled ?? this.inlineCompletionConfig.manualTriggerEnabled,
      maxPrefixChars: input.maxPrefixChars ?? this.inlineCompletionConfig.maxPrefixChars,
      maxSuffixChars: input.maxSuffixChars ?? this.inlineCompletionConfig.maxSuffixChars,
      maxRelatedFiles: input.maxRelatedFiles ?? this.inlineCompletionConfig.maxRelatedFiles,
      maxRelatedFileBytes: input.maxRelatedFileBytes ?? this.inlineCompletionConfig.maxRelatedFileBytes,
      denyGlobs: input.denyGlobs ? [...input.denyGlobs] : [...this.inlineCompletionConfig.denyGlobs],
      configured: false,
    };
    next.configured = Boolean(next.enabled && next.baseUrl && next.model && next.apiKeySet);
    this.inlineCompletionConfig = next;
    return this.getInlineCompletionConfig();
  }

  async getInlineCompletionRuntimeConfig(_botAlias: string): Promise<InlineCompletionConfig> {
    return { ...this.inlineCompletionConfig, denyGlobs: [...this.inlineCompletionConfig.denyGlobs] };
  }

  async requestInlineCompletion(
    _botAlias: string,
    input: InlineCompletionRequest,
    signal?: AbortSignal,
  ): Promise<InlineCompletionResult> {
    signal?.throwIfAborted?.();
    if (!this.inlineCompletionConfig.configured) {
      return {
        requestId: input.requestId,
        model: this.inlineCompletionConfig.model,
        items: [],
        latencyMs: 0,
        context: { relatedFiles: [], truncated: false },
      };
    }
    return {
      requestId: input.requestId,
      model: this.inlineCompletionConfig.model,
      items: [{ insertText: "console.log(value)", displayText: "console.log(value)" }],
      usage: { inputTokens: 12, outputTokens: 4 },
      latencyMs: 12,
      context: { relatedFiles: [], truncated: false },
    };
  }

  async getLanguageServerCatalog(
    _botAlias: string,
    _provider?: LanguageServerProviderId,
  ): Promise<LanguageServerCatalog> {
    const catalog = {
      canRefresh: this.languageServerCatalog.canRefresh,
      providers: this.languageServerCatalog.providers.map((item) => ({ ...item })),
    };
    if (this.restartingLanguageServers.size > 0) {
      const restartedProviders = new Set(this.restartingLanguageServers);
      this.restartingLanguageServers.clear();
      this.languageServerCatalog = {
        ...this.languageServerCatalog,
        providers: this.languageServerCatalog.providers.map((item) => restartedProviders.has(item.provider)
          ? {
              ...item,
              runtimeState: "ready",
              runtimeMessage: "语言服务已就绪",
              message: item.status === "available" ? "语言服务已就绪" : item.message,
            }
          : item),
      };
    }
    return catalog;
  }

  async restartLanguageServer(
    _botAlias: string,
    provider: LanguageServerProviderId,
  ): Promise<LanguageServerRestartResult> {
    const current = this.languageServerCatalog.providers.find((item) => item.provider === provider);
    if (!current || current.status !== "available") {
      throw new WebApiClientError("当前语言服务不可重启", { status: 409, code: "language_server_unavailable" });
    }
    this.languageServerCatalog = {
      ...this.languageServerCatalog,
      providers: this.languageServerCatalog.providers.map((item) => item.provider === provider
        ? {
            ...item,
            runtimeState: "restarting",
            runtimeMessage: "正在重启语言服务",
            message: "正在重启语言服务",
            error: "",
          }
        : item),
    };
    this.restartingLanguageServers.add(provider);
    return {
      provider,
      restarted: true,
      runtimeState: "restarting",
      runtimeMessage: "正在重启语言服务",
    };
  }

  async refreshLanguageServerCatalog(): Promise<LanguageServerCatalog> {
    return this.getLanguageServerCatalog("");
  }

  async installLanguageServer(
    provider: LanguageServerProviderId,
    options: LanguageServerInstallOptions = {},
  ): Promise<LanguageServerCatalog> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权安装或更新语言服务", { status: 403, code: "forbidden" });
    }
    this.languageServerCatalog = {
      ...this.languageServerCatalog,
      providers: this.languageServerCatalog.providers.map((item) => item.provider === provider
        ? {
            ...item,
            status: "available",
            source: "managed",
            version: options.update ? "mock-1.0.1" : "mock-1.0.0",
            commandSummary: item.commandSummary || `${provider} --stdio`,
            canInstall: false,
            canUpdate: true,
            message: "使用托管版本",
            error: "",
          }
        : item),
    };
    return this.getLanguageServerCatalog("");
  }

  async getNotificationSettings(): Promise<NotificationSettingsStatus> {
    const value = (key: string) => this.envItems.find((item) => item.key === key);
    const token = value("PUSHPLUS_TOKEN");
    return {
      pushPlusEnabled: value("PUSHPLUS_ENABLED")?.value === true,
      pushPlusConfigured: Boolean(token?.masked || token?.value),
      pushPlusTopicConfigured: Boolean(value("PUSHPLUS_TOPIC")?.value),
    };
  }

  async sendPushPlusTest(): Promise<NotificationTestResult> {
    return { sent: true };
  }

  async getEnvConfig(): Promise<EnvConfigSnapshot> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权查看环境配置", { status: 403, code: "forbidden" });
    }
    return {
      envPath: ".env",
      examplePath: ".env.example",
      items: this.envItems.map(cloneEnvItem),
    };
  }

  async previewEnvConfig(input: EnvConfigPatchInput): Promise<EnvConfigPatchResult> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权预览环境配置", { status: 403, code: "forbidden" });
    }
    return this.buildEnvPatchResult(input, false);
  }

  async updateEnvConfig(input: EnvConfigPatchInput): Promise<EnvConfigPatchResult> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权保存环境配置", { status: 403, code: "forbidden" });
    }
    return this.buildEnvPatchResult(input, true);
  }

  async reloadEnvConfig(_keys?: string[]): Promise<EnvConfigPatchResult> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权重新加载环境配置", { status: 403, code: "forbidden" });
    }
    return {
      changedKeys: [],
      reloadedKeys: [],
      restartRequiredKeys: [],
      rebuildRequiredKeys: [],
      backupPath: "",
      projectEnvReloaded: true,
      systemEnvironmentReloaded: false,
    };
  }

  async reloadSystemEnvConfig(): Promise<EnvConfigPatchResult> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权重新加载系统环境变量", { status: 403, code: "forbidden" });
    }
    return {
      changedKeys: [],
      reloadedKeys: [],
      restartRequiredKeys: [],
      rebuildRequiredKeys: [],
      backupPath: "",
      projectEnvReloaded: true,
      systemEnvironmentReloaded: true,
      systemEnvironmentSupported: true,
    };
  }

  async getWeixinStatus(): Promise<WeixinGatewayStatus> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权查看消息网关状态", { status: 403, code: "forbidden" });
    }
    return { ...this.weixinStatus, setup: this.weixinSetup ? { ...this.weixinSetup } : null };
  }

  async startWeixinSetup(): Promise<WeixinSetup> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权开始微信扫码", { status: 403, code: "forbidden" });
    }
    if (this.weixinSetup && ["waiting_scan", "scanned"].includes(this.weixinSetup.status)) {
      throw new WebApiClientError("已有一个微信扫码任务正在进行中", { status: 409, code: "weixin_setup_active" });
    }
    this.weixinSetup = {
      setupId: `mock-weixin-${Date.now()}`,
      status: "waiting_scan",
      accountId: "",
      enabled: false,
      configured: false,
      needsRestart: false,
      expiresAt: Date.now() / 1000 + 300,
      errorCode: "",
      errorMessage: "",
      qrCodeUrl: "https://weixin.example.invalid/qr",
      qrCodeContent: "https://weixin.example.invalid/qr",
      qrCodeImage: "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' width='160' height='160'><rect width='160' height='160' fill='white'/><text x='12' y='80'>微信二维码</text></svg>",
    };
    this.weixinStatus = { ...this.weixinStatus, setup: { ...this.weixinSetup } };
    return { ...this.weixinSetup };
  }

  async getWeixinSetup(setupId: string): Promise<WeixinSetup> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权查看微信扫码", { status: 403, code: "forbidden" });
    }
    if (!this.weixinSetup || this.weixinSetup.setupId !== setupId) {
      throw new WebApiClientError("微信扫码任务不存在", { status: 404, code: "weixin_setup_not_found" });
    }
    return { ...this.weixinSetup };
  }

  async cancelWeixinSetup(setupId: string): Promise<WeixinSetup> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权取消微信扫码", { status: 403, code: "forbidden" });
    }
    const setup = await this.getWeixinSetup(setupId);
    this.weixinSetup = { ...setup, status: "cancelled", errorCode: "weixin_setup_cancelled" };
    this.weixinStatus = { ...this.weixinStatus, setup: { ...this.weixinSetup } };
    return { ...this.weixinSetup };
  }

  private botActivitySummary(alias: string): BotSummary {
    const bot = this.getBotSummary(alias);
    const busy = this.chatSessionSummaries(bot).filter((chat) => chat.isProcessing);
    if (bot.canOperate && bot.effectiveCapabilities?.includes("view_bot_status")) bot.busyChatSessions = busy;
    if (busy.length) {
      bot.status = "busy";
      bot.activityStatus = "busy";
      if (!bot.busyAgentIds?.includes("main")) {
        bot.busyAgentIds = ["main", ...(bot.busyAgentIds || [])];
        bot.busyAgentNames = ["主 agent", ...(bot.busyAgentNames || [])];
        bot.busyAgentCount = bot.busyAgentIds.length;
      }
    }
    return bot;
  }

  /** Only a scripted team tells what it is doing. */
  async getActivity(): Promise<ActivitySnapshot | null> {
    const { clusterTasks = [], clusterTraces } = readMockChatScript() ?? {};
    if (!clusterTraces) return null;
    const tasks = clusterTasks.filter((task) => task.status === "running").map((task) => ({
      taskId: task.taskId,
      name: task.agentId,
      chatId: "main",
      status: task.status,
      modelTier: task.modelTier,
      cliType: task.cliType ?? "",
      startedAt: task.startedAt,
      trace: clusterTraces[task.taskId] ?? [],
    }));
    return { now: new Date().toISOString(), items: [{ alias: "main", chats: [], tasks }] };
  }

  async listBots(options?: { includeArchived?: boolean }): Promise<BotSummary[]> {
    const aliases = Array.from(this.bots.keys());
    const visibleAliases = this.session.role === "guest"
      ? aliases.filter((alias) => alias === "main")
      : aliases;
    return visibleAliases.map((alias) => this.botActivitySummary(alias))
      .filter((bot) => options?.includeArchived || !bot.archived);
  }

  async listPlugins(_refresh = false): Promise<PluginSummary[]> {
    return this.plugins.map((plugin) => this.clonePluginSummary(plugin));
  }

  async listInstallablePlugins(): Promise<InstallablePluginSummary[]> {
    return this.installablePlugins.map((plugin) => this.cloneInstallablePlugin(plugin));
  }

  async installPlugin(input: string | {
    pluginId?: string;
    sourcePath?: string;
    force?: boolean;
    allowDevSourcePath?: boolean;
  }): Promise<PluginSummary> {
    const pluginId = typeof input === "string" ? input : (input.pluginId || "").trim();
    const sourcePath = typeof input === "string" ? "" : (input.sourcePath || "").trim();
    const force = typeof input === "string" ? false : Boolean(input.force);
    const sourceTail = sourcePath ? this.getPathTail(sourcePath) : "";
    const index = this.installablePlugins.findIndex((plugin) =>
      plugin.id === pluginId
      || plugin.pluginId === pluginId
      || (sourceTail && (plugin.id === sourceTail || plugin.pluginId === sourceTail)),
    );

    let installed: PluginSummary;
    if (index >= 0) {
      const current = this.installablePlugins[index];
      if (current.installed && !force) {
        throw new WebApiClientError("插件已安装", { status: 409, code: "plugin_already_installed" });
      }
      installed = this.buildInstalledPluginFromInstallable({ ...current, installed: true });
      this.installablePlugins[index] = { ...current, installed: true };
    } else if (pluginId && force) {
      const existing = this.plugins.find((plugin) => plugin.id === pluginId);
      if (!existing) {
        throw new WebApiClientError("插件不存在", { status: 404, code: "plugin_not_found" });
      }
      installed = this.clonePluginSummary(existing);
    } else if (sourcePath) {
      installed = this.buildInstalledPluginFromSourcePath(sourcePath);
    } else {
      throw new WebApiClientError("插件不存在", { status: 404, code: "plugin_not_found" });
    }

    const existingIndex = this.plugins.findIndex((plugin) => plugin.id === installed.id);
    if (existingIndex >= 0 && !force) {
      throw new WebApiClientError("插件已安装", { status: 409, code: "plugin_already_installed" });
    }
    if (existingIndex >= 0) {
      this.plugins = this.plugins.map((plugin, itemIndex) => (itemIndex === existingIndex ? installed : plugin));
    } else {
      this.plugins = [...this.plugins, installed];
    }
    return this.clonePluginSummary(installed);
  }

  async installPluginsFromPath(sourcePath: string, options: {
    force?: boolean;
    allowDevSourcePath?: boolean;
  } = {}): Promise<PluginInstallBatchResult> {
    const force = Boolean(options.force);
    const discovered = this.installablePlugins.length;
    const installed: PluginInstallBatchResult["installed"] = [];
    for (const plugin of this.installablePlugins) {
      if (plugin.installed && !force) {
        continue;
      }
      const previousVersion = this.plugins.find((item) => item.id === (plugin.pluginId || plugin.id))?.version ?? null;
      const summary = await this.installPlugin({ pluginId: plugin.id, force });
      installed.push({
        ...summary,
        installOutcome: previousVersion === null
          ? "installed"
          : previousVersion === summary.version ? "reinstalled" : "upgraded",
        previousVersion,
      });
    }
    return { sourcePath, discovered, installed };
  }

  async uninstallPlugin(pluginId: string): Promise<void> {
    const existing = this.plugins.find((plugin) => plugin.id === pluginId);
    if (!existing) {
      throw new WebApiClientError("插件不存在", { status: 404, code: "plugin_not_found" });
    }
    this.plugins = this.plugins.filter((plugin) => plugin.id !== pluginId);
    this.installablePlugins = this.installablePlugins.map((plugin) => (
      plugin.id === pluginId || plugin.pluginId === pluginId
        ? { ...plugin, installed: false }
        : plugin
    ));
  }

  async updatePlugin(pluginId: string, input: PluginUpdateInput): Promise<PluginSummary> {
    const index = this.plugins.findIndex((plugin) => plugin.id === pluginId);
    if (index < 0) {
      throw new WebApiClientError("插件不存在", { status: 404, code: "plugin_not_found" });
    }
    const current = this.plugins[index];
    const updated: PluginSummary = {
      ...current,
      enabled: typeof input.enabled === "boolean" ? input.enabled : current.enabled,
      config: input.config ? { ...(current.config || {}), ...input.config } : { ...(current.config || {}) },
      views: current.views.map((view) => ({ ...view })),
      fileHandlers: current.fileHandlers.map((handler) => ({ ...handler, extensions: [...handler.extensions] })),
      configSchema: current.configSchema,
      catalogActions: clonePluginActions(current.catalogActions),
      runtime: {
        ...current.runtime,
        permissions: { ...current.runtime.permissions },
      },
    };
    this.plugins[index] = updated;
    return this.clonePluginSummary(updated);
  }

  private mockMarketPlugin(entry: MockPluginMarketEntry): PluginMarketPlugin {
    const installedPlugin = this.plugins.find((plugin) => plugin.id === entry.id);
    const latest = entry.versions.find((version) => version.channel === "stable" && version.compatible && !version.yanked);
    const installed = installedPlugin
      ? {
          version: installedPlugin.version,
          source: this.pluginMarketSources.get(entry.id) || "local",
          enabled: installedPlugin.enabled !== false,
          dependenciesStale: false,
        }
      : null;
    return {
      ...entry,
      categories: [...entry.categories],
      fileExtensions: [...entry.fileExtensions],
      versions: entry.versions.map((version) => ({ ...version, permissions: { ...version.permissions } })),
      latestVersion: latest?.version ?? null,
      installed,
      updateAvailable: Boolean(installed && latest && compareMockVersions(latest.version, installed.version) > 0),
    };
  }

  async getPluginMarket(options: { refresh?: boolean } = {}): Promise<PluginMarketCatalog> {
    if (options.refresh) {
      this.pluginMarketFetchedAt = Math.floor(Date.now() / 1000);
    }
    const plugins = MOCK_PLUGIN_MARKET_ENTRIES.map((entry) => this.mockMarketPlugin(entry));
    const capabilities = this.session.capabilities || [];
    return {
      enabled: true,
      url: "https://www.rnncode.cn/plugin-market/v1/index.json",
      name: "Orbit 官方插件市场",
      generatedAt: "2026-12-18T08:00:00Z",
      fetchedAt: this.pluginMarketFetchedAt,
      lastError: null,
      host: { version: "3.2.4", platform: "linux-x86_64", python: "3.12.3" },
      canInstall: capabilities.includes("run_plugins"),
      canUpload: capabilities.includes("admin_ops"),
      updatesAvailable: plugins.filter((plugin) => plugin.updateAvailable).length,
      plugins,
      activeOperation: this.pluginMarketOperation ? cloneMockMarketOperation(this.pluginMarketOperation) : null,
    };
  }

  private beginMockMarketOperation(kind: PluginMarketOperation["kind"], items: PluginMarketOperationItem[]): PluginMarketOperation {
    if (this.pluginMarketOperation?.status === "running") {
      throw new WebApiClientError("已有插件市场任务正在运行", { status: 409, code: "plugin_market_operation_running" });
    }
    this.pluginMarketOperationSeq += 1;
    this.pluginMarketOperation = {
      operationId: `pmo_mock_${this.pluginMarketOperationSeq}`,
      kind,
      status: "running",
      stage: "queued",
      startedAt: Math.floor(Date.now() / 1000),
      finishedAt: null,
      progress: null,
      items,
      log: [],
      error: null,
    };
    return cloneMockMarketOperation(this.pluginMarketOperation);
  }

  async startPluginMarketOperation(items: PluginMarketInstallItem[]): Promise<PluginMarketOperation> {
    const resolved = items.map((item) => {
      const entry = MOCK_PLUGIN_MARKET_ENTRIES.find((candidate) => candidate.id === item.pluginId);
      if (!entry) {
        throw new WebApiClientError("插件不存在", { status: 404, code: "plugin_market_plugin_not_found" });
      }
      const plugin = this.mockMarketPlugin(entry);
      const version = item.version
        ? entry.versions.find((candidate) => candidate.version === item.version)
        : entry.versions.find((candidate) => candidate.version === plugin.latestVersion);
      if (!version) {
        throw new WebApiClientError("插件版本不存在", { status: 404, code: "plugin_market_version_not_found" });
      }
      if (!version.compatible) {
        throw new WebApiClientError(version.incompatibleReason || "插件与当前主机不兼容", { status: 409, code: "plugin_market_incompatible" });
      }
      return { pluginId: entry.id, name: entry.name, version: version.version, status: "pending", installOutcome: null, previousVersion: null, error: null } satisfies PluginMarketOperationItem;
    });
    return this.beginMockMarketOperation("install", resolved);
  }

  /** Each read advances the mock operation by one stage, so polling walks through every stage. */
  async getPluginMarketOperation(operationId: string): Promise<PluginMarketOperation> {
    const operation = this.pluginMarketOperation;
    if (!operation || operation.operationId !== operationId) {
      throw new WebApiClientError("插件市场任务不存在", { status: 404, code: "plugin_market_operation_not_found" });
    }
    if (operation.status === "running") {
      this.advanceMockMarketOperation(operation);
    }
    return cloneMockMarketOperation(operation);
  }

  async getActivePluginMarketOperation(): Promise<PluginMarketOperation | null> {
    return this.pluginMarketOperation ? cloneMockMarketOperation(this.pluginMarketOperation) : null;
  }

  async uploadPluginMarketPackage(file: File): Promise<PluginMarketOperation> {
    if (!/\.ocp$/i.test(file.name)) {
      throw new WebApiClientError("插件包格式不支持", { status: 400, code: "plugin_market_package_invalid" });
    }
    const stem = file.name.replace(/\.ocp$/i, "");
    const entry = MOCK_PLUGIN_MARKET_ENTRIES.find((candidate) => stem === candidate.id || stem.startsWith(`${candidate.id}-`));
    const pluginId = entry?.id || stem.replace(/-\d+(\.\d+)*$/, "").toLowerCase() || "custom-plugin";
    const version = entry ? (this.mockMarketPlugin(entry).latestVersion || entry.versions[0].version) : (/-(\d+(?:\.\d+)*)$/.exec(stem)?.[1] || "0.1.0");
    return this.beginMockMarketOperation("upload", [{
      pluginId,
      name: entry?.name || pluginId,
      version,
      status: "pending",
      installOutcome: null,
      previousVersion: null,
      error: null,
    }]);
  }

  private advanceMockMarketOperation(operation: PluginMarketOperation) {
    const item = operation.items.find((candidate) => candidate.status === "pending" || candidate.status === "running");
    if (!item) {
      return;
    }
    if (item.status === "pending") {
      item.status = "running";
      operation.stage = "downloading";
      operation.progress = { downloadedBytes: 0, totalBytes: 262_144 };
      return;
    }
    const nextStage = MOCK_PLUGIN_MARKET_STAGES[MOCK_PLUGIN_MARKET_STAGES.indexOf(operation.stage) + 1];
    if (nextStage) {
      operation.stage = nextStage;
      operation.progress = nextStage === "verifying" && operation.progress
        ? { ...operation.progress, downloadedBytes: operation.progress.totalBytes }
        : operation.progress;
      if (nextStage === "dependencies") {
        operation.log = [...operation.log, `Installing dependencies for ${item.pluginId}`, "Successfully installed"];
      }
      return;
    }
    this.applyMockMarketItem(operation.kind, item);
    if (operation.items.every((candidate) => candidate.status === "succeeded" || candidate.status === "failed")) {
      operation.stage = "done";
      operation.progress = null;
      operation.finishedAt = Math.floor(Date.now() / 1000);
      operation.status = operation.items.some((candidate) => candidate.status === "failed") ? "failed" : "succeeded";
      operation.error = operation.items.find((candidate) => candidate.error)?.error ?? null;
    } else {
      operation.stage = "queued";
    }
  }

  private applyMockMarketItem(kind: PluginMarketOperation["kind"], item: PluginMarketOperationItem) {
    const index = this.plugins.findIndex((plugin) => plugin.id === item.pluginId);
    const previousVersion = index >= 0 ? this.plugins[index].version : null;
    if (index >= 0) {
      this.plugins[index] = { ...this.plugins[index], version: item.version };
    } else {
      const entry = MOCK_PLUGIN_MARKET_ENTRIES.find((candidate) => candidate.id === item.pluginId);
      const base = this.buildInstalledPluginFromSourcePath(item.pluginId);
      this.plugins = [...this.plugins, {
        ...base,
        name: item.name || base.name,
        version: item.version,
        description: entry?.summary || base.description,
        fileHandlers: entry
          ? [{ id: `${entry.id}-files`, label: entry.name, extensions: [...entry.fileExtensions], viewId: `${entry.id}-view` }]
          : base.fileHandlers,
        views: entry
          ? [{ id: `${entry.id}-view`, title: entry.name, renderer: "table", viewMode: "snapshot", dataProfile: "light" }]
          : base.views,
      }];
    }
    this.pluginMarketSources.set(item.pluginId, kind === "upload" && !MOCK_PLUGIN_MARKET_ENTRIES.some((entry) => entry.id === item.pluginId) ? "local" : "market");
    item.status = "succeeded";
    item.previousVersion = previousVersion;
    item.installOutcome = previousVersion === null
      ? "installed"
      : compareMockVersions(item.version, previousVersion) > 0
        ? "upgraded"
        : compareMockVersions(item.version, previousVersion) < 0 ? "downgraded" : "reinstalled";
  }

  async listAgents(botAlias: string): Promise<AgentListResult> {
    this.getBotSummary(botAlias);
    return { items: this.ensureAgents(botAlias).map((agent) => this.cloneAgent(agent)) };
  }

  setClusterStatus(botAlias: string, input: Partial<ClusterStatus>): void {
    const current = this.getBotSummary(botAlias);
    this.bots.set(botAlias, {
      ...current,
      cluster: {
        ...(current.cluster || DEFAULT_CLUSTER),
        enabled: typeof input.enabled === "boolean" ? input.enabled : current.cluster?.enabled ?? false,
        modelTiers: input.modelTiers
          ? { ...input.modelTiers }
          : { ...(current.cluster?.modelTiers || DEFAULT_CLUSTER.modelTiers) },
        reasoningEfforts: input.reasoningEfforts
          ? { ...input.reasoningEfforts }
          : { ...(current.cluster?.reasoningEfforts || DEFAULT_CLUSTER.reasoningEfforts) },
        tierConfigs: input.tierConfigs
          ? cloneClusterTierConfigs(input.tierConfigs)
          : cloneClusterTierConfigs(current.cluster?.tierConfigs),
      },
    });
  }

  async getClusterStatus(botAlias: string): Promise<ClusterStatus> {
    const bot = this.getBotSummary(botAlias);
    const cluster = bot.cluster || DEFAULT_CLUSTER;
    const activeCliType = bot.cliType;
    const configuredCliTypes = Array.from(new Set([
      activeCliType,
      ...Object.values(cluster.tierConfigs || {})
        .map((config) => String(config.cliType || "").trim() || activeCliType)
        .filter(Boolean),
    ]));
    const targetStatus = (cliType: string): ClusterMcpTargetStatus => {
      if (cliType === "deepseek" || cliType === "opencode") return { state: "runtime_ready", message: "集群轮次自动注入 MCP" };
      if (cliType === "antigravity") return {
        state: "installed",
        message: "Antigravity 工作区 MCP 已配置",
        configPath: "C:\\workspace\\.agents\\mcp_config.json",
        scope: "workspace",
        allowedTools: [...CLUSTER_MCP_TOOLS],
      };
      return { state: "runtime_ready", message: "运行态可用" };
    };
    const targets = Object.fromEntries(configuredCliTypes.map((cliType) => [cliType, targetStatus(cliType)]));
    return {
      enabled: Boolean(cluster.enabled),
      modelTiers: { ...cluster.modelTiers },
      reasoningEfforts: { ...cluster.reasoningEfforts },
      tierConfigs: cloneClusterTierConfigs(cluster.tierConfigs),
      mcp: {
        serverName: "tcb-cluster",
        activeCliType,
        tools: [...CLUSTER_MCP_TOOLS],
        runtime: { state: "runtime_ready", message: "运行态可用" },
        codex: targets.codex || { state: "not_checked", message: "未使用" },
        claude: targets.claude || { state: "not_checked", message: "未使用" },
        deepseek: targets.deepseek || { state: "not_checked", message: "未使用" },
        opencode: targets.opencode || { state: "not_checked", message: "未使用" },
        antigravity: targets.antigravity || { state: "not_checked", message: "未使用" },
        targets,
        byCliType: targets,
      },
      agents: this.ensureAgents(botAlias)
        .filter((agent) => !agent.isMain)
        .map((agent) => ({
          id: agent.id,
          name: agent.name,
          enabled: agent.enabled,
          allowCluster: agent.cluster?.allowCluster !== false,
          allowWrite: Boolean(agent.cluster?.allowWrite),
          sessionPolicy: agent.cluster?.sessionPolicy || "persistent",
          timeoutSeconds: agent.cluster?.timeoutSeconds || 600,
        })),
    };
  }

  async getClusterTaskStatus(
    _botAlias: string,
    _runId: string,
    _options?: { includeOutput?: boolean },
  ): Promise<ClusterTaskStatus> {
    return this.mockClusterTaskStatus();
  }

  private mockClusterTaskStatus(): ClusterTaskStatus {
    const tasks = readMockChatScript()?.clusterTasks || [];
    const count = (status: string) => tasks.filter((task) => task.status === status).length;
    return {
      tasks,
      queuedCount: count("queued"),
      runningCount: count("running"),
      completedCount: count("completed"),
      failedCount: count("failed"),
      pendingCount: count("queued") + count("running"),
    };
  }

  async prepareClusterSetup(botAlias: string): Promise<ClusterSetupPrepareResult> {
    const bot = this.getBotSummary(botAlias);
    const cliPath = bot.cliPath || defaultCliPathForType(bot.cliType);
    const cliType = bot.cliType;
    const launcherPath = "C:\\Users\\demo\\.tcb\\bin\\tcb-cluster-mcp.cmd";
    const configPath = "C:\\Users\\demo\\.tcb\\cluster-mcp\\config.json";
    const activeCliType = bot.cliType;
    if (activeCliType === "deepseek" || activeCliType === "opencode") {
      const label = activeCliType === "opencode" ? "OpenCode" : "DeepSeek Harness";
      return {
        serverName: "tcb-cluster",
        launcherPath,
        configPath,
        tokenPath: "C:\\Users\\demo\\.tcb\\cluster-mcp\\token",
        installCommand: [],
        verifyCommand: [],
        removeCommand: [],
        mcpSetupState: "runtime",
        mcpSetupSnippet: `${label} 集群轮次会自动注入 tcb-cluster MCP，无需修改全局配置。`,
        message: `${label} 集群 MCP 已准备。`,
      };
    }
    if (activeCliType === "antigravity") {
      return {
        serverName: "tcb-cluster",
        launcherPath,
        configPath,
        tokenPath: "C:\\Users\\demo\\.tcb\\cluster-mcp\\token",
        installCommand: [],
        verifyCommand: [cliPath, "mcp", "list"],
        removeCommand: [],
        workspaceMcpConfigPath: "C:\\workspace\\.agents\\mcp_config.json",
        workspaceMcpScope: "workspace",
        mcpAllowedTools: [...CLUSTER_MCP_TOOLS],
        mcpSetupState: "installed",
        statuslineCommand: ["python", "bot\\antigravity_statusline.py"],
        message: "Antigravity 工作区 MCP 已配置",
      };
    }
    return {
      serverName: "tcb-cluster",
      launcherPath,
      configPath,
      tokenPath: "C:\\Users\\demo\\.tcb\\cluster-mcp\\token",
      installCommand: [cliPath, "mcp", "add", "tcb-cluster", "--", launcherPath],
      verifyCommand: [cliPath, "mcp", "get", "tcb-cluster"],
      removeCommand: [cliPath, "mcp", "remove", "tcb-cluster"],
    };
  }

  async updateClusterConfig(botAlias: string, input: ClusterConfigUpdateInput): Promise<ClusterConfigUpdateResult> {
    const current = this.getBotSummary(botAlias);
    const cluster = {
      ...(current.cluster || DEFAULT_CLUSTER),
      ...(typeof input.enabled === "boolean" ? { enabled: input.enabled } : {}),
      ...(input.writePolicy ? { writePolicy: input.writePolicy } : {}),
      ...(typeof input.maxParallelAgents === "number" ? { maxParallelAgents: input.maxParallelAgents } : {}),
      ...(typeof input.defaultTimeoutSeconds === "number" ? { defaultTimeoutSeconds: input.defaultTimeoutSeconds } : {}),
      modelTiers: input.modelTiers
        ? { ...input.modelTiers }
        : { ...(current.cluster?.modelTiers || DEFAULT_CLUSTER.modelTiers) },
      reasoningEfforts: input.reasoningEfforts
        ? { ...input.reasoningEfforts }
        : { ...(current.cluster?.reasoningEfforts || DEFAULT_CLUSTER.reasoningEfforts) },
      tierConfigs: input.tierConfigs
        ? cloneClusterTierConfigs(input.tierConfigs)
        : cloneClusterTierConfigs(current.cluster?.tierConfigs),
    };
    this.bots.set(botAlias, { ...current, cluster });
    return { cluster, status: await this.getClusterStatus(botAlias) };
  }

  private getChatBotSummary(botAlias: string) {
    const bot = this.botActivitySummary(botAlias);
    if (this.chatSessionId !== "main") {
      bot.cliType = this.selectedCliType ?? bot.cliType;
      delete bot.cliPath;
    }
    return bot;
  }

  async getBotOverview(botAlias: string, options: AgentScopedOptions = {}): Promise<BotOverview> {
    const bot = this.getChatBotSummary(botAlias);
    const agentId = options.agentId || "main";
    const messages = this.getAgentMessages(bot.alias, agentId);
    const script = readMockChatScript();
    return {
      ...bot,
      ...(agentId === "main" && script?.clusterTeam && script.clusterTasks ? {
        activeClusterRun: { runId: "clr_mock", status: "running", team: script.clusterTeam, tasks: this.mockClusterTaskStatus() },
      } : {}),
      enabled: bot.enabled,
      isMain: bot.isMain,
      messageCount: messages.length,
      historyCount: messages.length,
      isProcessing: this.chatRuns.get(botAlias)?.has(this.chatRunKey(agentId)) || false,
      ...(this.chatSessionId !== "main" ? {
        activeConversationId: this.activeConversationByBot.get(this.getConversationKey(botAlias, agentId)) || "",
      } : {}),
      agents: this.ensureAgents(botAlias)
        .filter((agent) => this.chatSessionId === "main" || agent.id === "main")
        .map((agent) => this.cloneAgent(agent)),
      activeAgentId: agentId,
      executionMode: options.executionMode || bot.executionMode || "cli",
      globalPromptPresets: clonePromptPresets(this.globalPromptPresets),
      voice: { enabled: false, reason: this.chatSessionId !== "main" || bot.cliType === "deepseek" || bot.cliType === "opencode" ? "unsupported_cli" : "disabled" },
      chatQueue: this.mockChatQueue(botAlias),
    };
  }

  private mockChatQueueKey(botAlias: string) {
    return JSON.stringify([botAlias, this.chatRunKey()]);
  }

  private mockChatQueue(botAlias: string): ChatQueueState {
    const state = this.chatQueues.get(this.mockChatQueueKey(botAlias)) ?? { revision: 0, message: null };
    return { revision: state.revision, message: state.message ? { ...state.message, attachments: [...state.message.attachments] } : null };
  }

  private setMockChatQueue(botAlias: string, message: ChatQueueMessage | null) {
    const key = this.mockChatQueueKey(botAlias);
    this.chatQueues.set(key, { revision: (this.chatQueues.get(key)?.revision ?? 0) + 1, message });
    this.publishChatActivity(botAlias, "main", "conversation");
  }

  /** Mirrors the host: a waiting message starts as an ordinary turn once the chat is free. */
  private drainMockChatQueue(botAlias: string) {
    const message = this.mockChatQueue(botAlias).message;
    if (!message || message.status !== "queued" || this.chatRuns.get(botAlias)?.has(this.chatRunKey())) return;
    this.setMockChatQueue(botAlias, null);
    const text = [message.text.trim(), message.attachments.map((item) => `Attachment path: ${item.savedPath}`).join("\n")]
      .filter(Boolean)
      .join("\n\n");
    void this.sendMessage(botAlias, text, () => undefined, undefined, undefined, message.taskMode === "plan" ? { taskMode: "plan" } : undefined)
      .catch(() => undefined);
  }

  async enqueueChatMessage(botAlias: string, input: ChatQueueInput): Promise<ChatQueueState> {
    const current = this.mockChatQueue(botAlias).message;
    if (current?.status === "failed") {
      throw new WebApiClientError("排队消息发送失败，请先重试或取消它", { code: "chat_queue_failed", status: 409 });
    }
    const now = new Date().toISOString();
    const text = [current?.text.trim(), input.text.trim()].filter(Boolean).join("\n\n");
    this.setMockChatQueue(botAlias, {
      id: current?.id || `cq_mock_${Date.now()}`,
      text,
      attachments: [...(current?.attachments || []), ...input.attachments],
      taskMode: input.taskMode || current?.taskMode || "standard",
      status: "queued",
      errorCode: "",
      errorMessage: "",
      createdAt: current?.createdAt || now,
      updatedAt: now,
      authorName: "demo",
    });
    this.drainMockChatQueue(botAlias);
    return this.mockChatQueue(botAlias);
  }

  async cancelQueuedChatMessage(botAlias: string, id?: string): Promise<ChatQueueCancelResult> {
    const current = this.mockChatQueue(botAlias).message;
    if (!current || (id && current.id !== id)) {
      return { removed: null, chatQueue: this.mockChatQueue(botAlias) };
    }
    this.setMockChatQueue(botAlias, null);
    return { removed: current, chatQueue: this.mockChatQueue(botAlias) };
  }

  async retryQueuedChatMessage(botAlias: string, id?: string): Promise<ChatQueueState> {
    const current = this.mockChatQueue(botAlias).message;
    if (!current || (id && current.id !== id)) {
      throw new WebApiClientError("排队消息已变化，请刷新后重试", { code: "chat_queue_changed", status: 409 });
    }
    this.setMockChatQueue(botAlias, { ...current, status: "queued", errorCode: "", errorMessage: "" });
    this.drainMockChatQueue(botAlias);
    return this.mockChatQueue(botAlias);
  }

  connectCodexVoice(_botAlias: string, _options: CodexVoiceConnectionOptions): CodexVoiceConnection {
    throw new WebApiClientError("演示模式不提供语音连接", { code: "voice_disabled", status: 403 });
  }

  private ensureConversations(botAlias: string, agentId = "main", executionMode?: string): ConversationSummary[] {
    const key = this.getConversationKey(botAlias, agentId);
    const existing = this.conversationsByBot.get(key);
    if (existing) {
      return existing;
    }
    const messages = this.getAgentMessages(botAlias, agentId);
    const now = new Date().toISOString();
    const conversation: ConversationSummary = {
      id: `mock-conv-${key}`,
      title: messages.find((item) => item.role === "user")?.text.slice(0, 32) || "当前会话",
      lastMessagePreview: [...messages].reverse().find((item) => item.text.trim())?.text || "",
      messageCount: messages.length,
      pinned: false,
      active: true,
      status: "active",
      botAlias,
      agentId,
      cliType: this.getChatBotSummary(botAlias).cliType,
      workingDir: this.getBotSummary(botAlias).workingDir,
      ...(agentId === "main" && this.chatSessionId === "main" ? {
        clusterTeam: readMockChatScript()?.clusterTeam ?? { version: 1, assignments: [] },
        clusterTeamRevision: 0,
      } : {}),
      createdAt: messages[0]?.createdAt || now,
      updatedAt: messages[messages.length - 1]?.createdAt || now,
    };
    const items = [conversation];
    this.conversationsByBot.set(key, items);
    this.activeConversationByBot.set(key, conversation.id);
    return items;
  }

  private getConversationMessagesForSearch(botAlias: string, agentId: string, conversationId: string): ChatMessage[] {
    const key = this.getConversationKey(botAlias, agentId);
    const activeId = this.activeConversationByBot.get(key)
      || (this.conversationsByBot.get(key) || []).find((item) => item.active)?.id
      || "";
    if (!activeId || activeId === conversationId) {
      return this.getAgentMessages(botAlias, agentId).filter(
        (msg) => !msg.conversationId || msg.conversationId === conversationId,
      );
    }
    return this.namedConversationMessages?.get(conversationId) || [];
  }

  async listConversations(botAlias: string, query = "", options: AgentScopedOptions = {}): Promise<ConversationListResult> {
    const agentId = options.agentId || "main";
    const key = this.getConversationKey(botAlias, agentId);
    const allItems = this.conversationsByBot.get(key) || [];
    const activeConversationId = this.activeConversationByBot.get(key) || allItems.find((item) => item.active)?.id || "";
    const tokens = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    if (tokens.length === 0) {
      return { items: allItems, activeConversationId };
    }
    const items = allItems.filter((conv) => {
      const messages = this.getConversationMessagesForSearch(botAlias, agentId, conv.id);
      const haystack = [
        conv.title,
        conv.lastMessagePreview,
        ...messages
          .filter((msg) => msg.role === "user" || msg.role === "assistant")
          .flatMap((msg) => [
            msg.text,
            msg.translation?.status === "completed" ? msg.translation.text || "" : "",
          ]),
      ].join("\n").toLowerCase();
      return tokens.every((tok) => haystack.includes(tok));
    });
    return { items, activeConversationId };
  }

  async searchConversations(
    botAlias: string,
    query: string,
    options: ConversationSearchOptions = {},
  ): Promise<ConversationSearchResult> {
    const normalizedQuery = query.trim().replace(/\s+/g, " ");
    const tokens = normalizedQuery.toLowerCase().split(" ").filter(Boolean);
    if (tokens.length === 0) {
      return { query: "", items: [] };
    }
    if (!this.bots.has(botAlias)) {
      throw new WebApiClientError("Bot 不存在", { status: 404, code: "bot_not_found" });
    }
    const namedList = this.chatSessionsEnabled(botAlias) ? (this.namedSessions.get(botAlias) || []) : [];
    const requestedSession = (options.sessionId || "").trim();
    if (requestedSession && requestedSession !== "all" && requestedSession !== "main") {
      if (!namedList.some((item) => item.id === requestedSession)) {
        throw new WebApiClientError("Agent 不存在", { status: 404, code: "session_not_found" });
      }
    }
    const receivers: Array<{ sessionId: string; sessionTitle: string; agentId: string; receiver: MockWebBotClient }> = [];
    if (!requestedSession || requestedSession === "all" || requestedSession === "main") {
      receivers.push({ sessionId: "main", sessionTitle: "主 Agent", agentId: "main", receiver: this });
    }
    for (const named of namedList) {
      if (requestedSession && requestedSession !== "all" && requestedSession !== named.id) {
        continue;
      }
      this.forChatSession(botAlias, named.id);
      const receiver = this.chatSessionReceivers.get(JSON.stringify([botAlias, named.id]));
      if (receiver) {
        receivers.push({
          sessionId: named.id,
          sessionTitle: named.title,
          agentId: `@${named.id}`,
          receiver,
        });
      }
    }

    const hits: ConversationSearchHit[] = [];
    const maxLimit = Math.max(1, Math.min(100, options.limit ?? 50));
    for (const target of receivers) {
      const key = target.receiver.getConversationKey(botAlias, "main");
      const conversations = target.receiver.ensureConversations(botAlias, "main");
      const activeId = target.receiver.activeConversationByBot.get(key)
        || conversations.find((c) => c.active)?.id
        || "";
      for (const conv of conversations) {
        const titleLower = (conv.title || "").toLowerCase();
        const titleMatched = Boolean(titleLower) && tokens.every((tok) => titleLower.includes(tok));
        const messages = target.receiver
          .getConversationMessagesForSearch(botAlias, "main", conv.id)
          .filter((msg) => msg.role === "user" || msg.role === "assistant");
        const convHits: ConversationSearchHit[] = [];
        for (let i = messages.length - 1; i >= 0; i -= 1) {
          const msg = messages[i];
          const contentLower = (msg.text || "").toLowerCase();
          const transText = msg.translation?.status === "completed" ? (msg.translation.text || "") : "";
          const transLower = transText.toLowerCase();
          const contentAll = Boolean(contentLower) && tokens.every((tok) => contentLower.includes(tok));
          const transAll = Boolean(transLower) && tokens.every((tok) => transLower.includes(tok));
          if (!contentAll && !transAll) {
            continue;
          }
          const matchSource = contentAll ? "content" : "translation";
          const body = (contentAll ? msg.text : transText).replace(/\s+/g, " ").trim();
          convHits.push({
            sessionId: target.sessionId,
            sessionTitle: target.sessionTitle,
            agentId: target.agentId,
            conversationId: conv.id,
            conversationTitle: conv.title || "",
            conversationActive: conv.id === activeId,
            pinned: Boolean(conv.pinned),
            messageId: msg.id,
            turnId: msg.turnId || "",
            role: msg.role === "user" ? "user" : "assistant",
            matchSource,
            titleMatched,
            snippet: body.slice(0, 160),
            conversationMatchCount: 1,
            createdAt: msg.createdAt || conv.updatedAt,
            updatedAt: conv.updatedAt,
          });
        }
        if (convHits.length > 0) {
          for (const hit of convHits.slice(0, 3)) {
            hits.push({ ...hit, conversationMatchCount: convHits.length });
          }
        } else if (titleMatched) {
          hits.push({
            sessionId: target.sessionId,
            sessionTitle: target.sessionTitle,
            agentId: target.agentId,
            conversationId: conv.id,
            conversationTitle: conv.title || "",
            conversationActive: conv.id === activeId,
            pinned: Boolean(conv.pinned),
            messageId: "",
            turnId: "",
            role: "",
            matchSource: "title",
            titleMatched: true,
            snippet: (conv.lastMessagePreview || conv.title || "").slice(0, 160),
            conversationMatchCount: 1,
            createdAt: conv.updatedAt,
            updatedAt: conv.updatedAt,
          });
        }
        if (hits.length >= maxLimit) {
          return { query: normalizedQuery, items: hits.slice(0, maxLimit) };
        }
      }
    }
    return { query: normalizedQuery, items: hits.slice(0, maxLimit) };
  }

  async createConversation(botAlias: string, title = "", options: AgentScopedOptions = {}): Promise<ConversationSelectResult> {
    const agentId = options.agentId || "main";
    const key = this.getConversationKey(botAlias, agentId);
    const now = new Date().toISOString();
    const bot = this.getChatBotSummary(botAlias);
    const conversation: ConversationSummary = {
      id: this.namedConversationMessages ? mockChatId() : `mock-conv-${Date.now()}`,
      title: title.trim() || "新会话",
      lastMessagePreview: "",
      messageCount: 0,
      pinned: false,
      active: true,
      status: "active",
      botAlias,
      agentId,
      cliType: bot.cliType,
      workingDir: bot.workingDir,
      ...(agentId === "main" && this.chatSessionId === "main" ? {
        clusterTeam: readMockChatScript()?.clusterTeam ?? { version: 1, assignments: [] },
        clusterTeamRevision: 0,
      } : {}),
      createdAt: now,
      updatedAt: now,
    };
    const conversations = this.namedConversationMessages
      ? this.conversationsByBot.get(key) || []
      : this.ensureConversations(botAlias, agentId, options.executionMode);
    const previous = conversations.map((item) => ({ ...item, active: false }));
    const current = this.activeConversationByBot.get(key);
    if (current) this.namedConversationMessages?.set(current, this.getAgentMessages(botAlias, agentId));
    this.conversationsByBot.set(key, [conversation, ...previous]);
    this.activeConversationByBot.set(key, conversation.id);
    this.chatMessages[key] = [];
    return { conversation, messages: [] };
  }

  async executePlan(botAlias: string, input: PlanExecuteInput): Promise<PlanExecuteResult> {
    const conversationResult = await this.createConversation(botAlias, input.title || "执行方案", {
      agentId: input.agentId,
      executionMode: input.executionMode,
    });
    const planPath = MOCK_PLAN_PATH;
    return {
      planPath,
      conversation: conversationResult.conversation,
      messages: conversationResult.messages,
      executionMessage: buildMockPlanExecutionMessage(planPath),
    };
  }

  async selectConversation(botAlias: string, conversationId: string, options: AgentScopedOptions = {}): Promise<ConversationSelectResult> {
    const agentId = options.agentId || "main";
    const key = this.getConversationKey(botAlias, agentId);
    const items = this.ensureConversations(botAlias, agentId).map((item) => ({
      ...item,
      active: item.id === conversationId,
    }));
    const conversation = items.find((item) => item.id === conversationId);
    if (!conversation) {
      throw new WebApiClientError("未找到会话", { status: 404, code: "conversation_not_found" });
    }
    this.conversationsByBot.set(key, items);
    const current = this.activeConversationByBot.get(key);
    if (this.namedConversationMessages && current !== conversationId) {
      if (current) this.namedConversationMessages.set(current, this.getAgentMessages(botAlias, agentId));
      this.chatMessages[key] = this.namedConversationMessages.get(conversationId) || [];
    }
    this.activeConversationByBot.set(key, conversationId);
    return { conversation, messages: this.getAgentMessages(botAlias, agentId) };
  }

  async exportConversation(botAlias: string, conversationId: string, options: AgentScopedOptions = {}): Promise<ConversationExport> {
    const agentId = options.agentId || "main";
    const conversation = this.ensureConversations(botAlias, agentId).find((item) => item.id === conversationId);
    if (!conversation) {
      throw new WebApiClientError("未找到会话", { status: 404, code: "conversation_not_found" });
    }
    return {
      conversation: {
        id: conversation.id,
        title: conversation.title,
        createdAt: conversation.createdAt,
        updatedAt: conversation.updatedAt,
      },
      items: this.getConversationMessagesForSearch(botAlias, agentId, conversationId)
        .map(({ meta, ...item }) => (meta?.completionState ? { ...item, meta: { completionState: meta.completionState } } : item)),
    };
  }

  async listFavoriteAnswers(botAlias: string, query = "", options: AgentScopedOptions = {}): Promise<FavoriteAnswerListResult> {
    const agentId = options.agentId || "main";
    const executionMode = "cli";
    const key = this.getFavoriteKey(botAlias, agentId, executionMode);
    const normalizedQuery = query.trim().toLowerCase();
    const items = (this.favoriteAnswersByBot.get(key) || [])
      .filter((item) => !normalizedQuery || `${item.title} ${item.preview} ${item.answerText}`.toLowerCase().includes(normalizedQuery))
      .sort((a, b) => b.favoritedAt.localeCompare(a.favoritedAt));
    return { items, executionMode };
  }

  async favoriteAnswer(botAlias: string, input: FavoriteAnswerInput, options: AgentScopedOptions = {}): Promise<FavoriteAnswerItem> {
    const agentId = options.agentId || "main";
    const executionMode = "cli";
    const key = this.getFavoriteKey(botAlias, agentId, executionMode);
    const conversation = this.ensureConversations(botAlias, agentId, executionMode).find((item) => item.id === input.conversationId);
    if (!conversation) {
      throw new WebApiClientError("未找到会话", { status: 404, code: "conversation_not_found" });
    }
    const message = this.getAgentMessages(botAlias, agentId).find((item) => item.id === input.messageId);
    if (!message || (message.conversationId && message.conversationId !== input.conversationId)) {
      throw new WebApiClientError("未找到回答", { status: 404, code: "message_not_found" });
    }
    if (message.role !== "assistant") {
      throw new WebApiClientError("只能收藏 assistant 回答", { status: 409, code: "favorite_message_not_assistant" });
    }
    const now = new Date().toISOString();
    const id = this.getFavoriteId(input, botAlias, agentId, executionMode);
    const existing = (this.favoriteAnswersByBot.get(key) || []).find((item) => item.id === id);
    const favorite: FavoriteAnswerItem = {
      id,
      botId: 1,
      botAlias,
      userId: 1,
      agentId,
      executionMode,
      conversationId: input.conversationId,
      messageId: input.messageId,
      messageKey: input.messageKey || this.getMessageKeyForFavorite(message),
      turnId: input.turnId || message.turnId || "",
      title: input.title || conversation.title || "新会话",
      preview: input.preview || message.text.slice(0, 240),
      answerText: message.text || input.answerText || "",
      createdAt: message.createdAt,
      favoritedAt: existing?.favoritedAt || now,
    };
    this.favoriteAnswersByBot.set(key, [
      favorite,
      ...(this.favoriteAnswersByBot.get(key) || []).filter((item) => item.id !== id),
    ]);
    return favorite;
  }

  async deleteFavoriteAnswer(botAlias: string, favoriteId: string, options: AgentScopedOptions = {}): Promise<{ deleted: boolean; favoriteId: string }> {
    const agentId = options.agentId || "main";
    const executionMode = "cli";
    const key = this.getFavoriteKey(botAlias, agentId, executionMode);
    const previous = this.favoriteAnswersByBot.get(key) || [];
    const next = previous.filter((item) => item.id !== favoriteId);
    this.favoriteAnswersByBot.set(key, next);
    return { deleted: next.length !== previous.length, favoriteId };
  }

  async deleteConversation(
    botAlias: string,
    conversationId: string,
    options: AgentScopedOptions & { deleteNativeSession?: boolean } = {},
  ): Promise<ConversationDeleteResult> {
    const agentId = options.agentId || "main";
    const key = this.getConversationKey(botAlias, agentId);
    const items = this.ensureConversations(botAlias, agentId);
    const activeConversationId = this.activeConversationByBot.get(key) || "";
    const conversation = items.find((item) => item.id === conversationId);
    if (!conversation) {
      throw new WebApiClientError("未找到会话", { status: 404, code: "conversation_not_found" });
    }
    const wasActive = activeConversationId === conversationId || conversation.active;
    const nextItems = items.filter((item) => item.id !== conversationId);
    this.namedConversationMessages?.delete(conversationId);
    this.conversationsByBot.set(key, nextItems);
    if (wasActive) {
      this.activeConversationByBot.set(key, "");
      this.chatMessages[key] = [];
    }
    return {
      deletedConversationId: conversationId,
      deletedFavoriteCount: 0,
      activeConversationId: this.activeConversationByBot.get(key) || "",
      nativeSessionCleared: Boolean(options.deleteNativeSession),
      items: nextItems,
      ...(wasActive ? { messages: [] } : {}),
    };
  }

  async archiveConversation(
    botAlias: string,
    conversationId: string,
    options: AgentScopedOptions = {},
  ): Promise<ConversationArchiveResult> {
    const agentId = options.agentId || "main";
    const key = this.getConversationKey(botAlias, agentId);
    const items = this.ensureConversations(botAlias, agentId);
    const conversation = items.find((item) => item.id === conversationId);
    if (!conversation) {
      throw new WebApiClientError("未找到会话", { status: 404, code: "conversation_not_found" });
    }
    const wasActive = (this.activeConversationByBot.get(key) || "") === conversationId || conversation.active;
    const nextItems = items.filter((item) => item.id !== conversationId);
    this.namedConversationMessages?.delete(conversationId);
    this.conversationsByBot.set(key, nextItems);
    if (wasActive) {
      this.activeConversationByBot.set(key, "");
      this.chatMessages[key] = [];
    }
    return {
      archivedConversationId: conversationId,
      activeConversationId: this.activeConversationByBot.get(key) || "",
      items: nextItems,
      ...(wasActive ? { messages: [] } : {}),
    };
  }

  async deleteAllConversations(
    botAlias: string,
    options: AgentScopedOptions & { deleteNativeSession?: boolean } = {},
  ): Promise<ConversationBulkDeleteResult> {
    const agentId = options.agentId || "main";
    const key = this.getConversationKey(botAlias, agentId);
    const items = this.ensureConversations(botAlias, agentId);
    const deletedCount = items.length;
    this.namedConversationMessages?.clear();
    this.conversationsByBot.set(key, []);
    this.activeConversationByBot.set(key, "");
    this.chatMessages[key] = [];
    return {
      deletedCount,
      deletedFavoriteCount: 0,
      activeConversationId: "",
      nativeSessionCleared: Boolean(options.deleteNativeSession),
      items: [],
      messages: [],
    };
  }

  async listMessages(botAlias: string, options: AgentScopedOptions = {}): Promise<HistorySnapshotResult> {
    return { items: this.getAgentMessages(botAlias, options.agentId || "main") };
  }

  async steerMessage(
    botAlias: string,
    text: string,
    turnId: string,
    options?: ChatSendOptions,
  ): Promise<ChatMessage> {
    const agentId = options?.agentId || "main";
    const messages = this.getAgentMessages(botAlias, agentId);
    const message: ChatMessage = {
      id: `user-steer-${Date.now()}-${messages.length}`,
      turnId,
      role: "user",
      text: options?.visibleText || text,
      createdAt: new Date().toISOString(),
      state: "done",
    };
    this.appendAgentChatMessage(botAlias, agentId, message);
    return message;
  }

  async listMessageDelta(botAlias: string, afterId: string, limit = 50, options: AgentScopedOptions = {}): Promise<HistoryDeltaResult> {
    const messages = this.getAgentMessages(botAlias, options.agentId || "main");
    if (!afterId) {
      return { items: messages.slice(-limit), deletedIds: [], nextCursor: "", hasMore: false, reset: false, reason: "" };
    }
    const index = messages.findIndex((message) => message.id === afterId);
    if (index < 0) {
      return { items: messages.slice(-limit), deletedIds: [], nextCursor: "", hasMore: false, reset: true, reason: "" };
    }
    return {
      items: messages.slice(index + 1, index + 1 + limit),
      deletedIds: [],
      nextCursor: "",
      hasMore: false,
      reset: false,
      reason: "",
    };
  }

  async retryAnswerTranslation(botAlias: string, messageId: string, options: AgentScopedOptions = {}): Promise<ChatTranslation> {
    const item = this.getAgentMessages(botAlias, options.agentId || "main").find((message) => message.id === messageId);
    if (item?.role !== "assistant" || item.translation?.status !== "failed") {
      throw new WebApiClientError("仅可重试翻译失败的最终回答", { status: 409, code: "translation_not_failed" });
    }
    const pending: ChatTranslation = { ...item.translation, status: "pending", text: undefined, error: undefined };
    item.translation = pending;
    return pending;
  }

  async skipInputTranslation(botAlias: string, messageId: string, options: AgentScopedOptions = {}): Promise<{ skipped: boolean }> {
    const item = this.getAgentMessages(botAlias, options.agentId || "main").find((message) => message.id === messageId);
    if (item?.role !== "user" || item.translation?.status !== "pending") {
      return { skipped: false };
    }
    item.translation = { ...item.translation, status: "failed", text: undefined, error: "user_skipped" };
    return { skipped: true };
  }

  async retryInputTranslation(botAlias: string, messageId: string, options: AgentScopedOptions = {}): Promise<{ retrying: boolean }> {
    const item = this.getAgentMessages(botAlias, options.agentId || "main").find((message) => message.id === messageId);
    const translation = item?.translation;
    if (item?.role !== "user" || !translation?.awaiting_decision) {
      return { retrying: false };
    }
    item.translation = { status: "pending", target_language: translation.target_language, source_digest: translation.source_digest };
    return { retrying: true };
  }

  async getMessageTrace(botAlias: string, messageId: string, options: AgentScopedOptions = {}): Promise<ChatTraceDetails> {
    // Only scripted turns (mocks/chatScript.ts) store a trace; every other message has none.
    const meta = this.getAgentMessages(botAlias, options.agentId).find((message) => message.id === messageId)?.meta;
    const trace = meta?.trace ?? [];
    return {
      traceCount: trace.length,
      toolCallCount: meta?.toolCallCount ?? 0,
      processCount: meta?.processCount ?? 0,
      trace,
    };
  }

  async getMessageTraceEvent(
    botAlias: string,
    messageId: string,
    ref: ChatTraceEventRef,
    options: AgentScopedOptions = {},
  ): Promise<ChatTraceEvent | null> {
    const { trace } = await this.getMessageTrace(botAlias, messageId, options);
    return trace.find((event) => ref.id
      ? event.id === ref.id
      : ref.kind && ref.callId && event.kind === ref.kind && event.callId === ref.callId) || null;
  }

  async getDebugProfile(_botAlias: string): Promise<DebugProfile | null> {
    return {
      specVersion: 3,
      providerId: "cpp-gdb",
      providerLabel: "C++ GDB",
      language: "cpp",
      configName: "(gdb) Remote Debug",
      target: {
        program: "H:\\Resources\\RTLinux\\Demos\\MB_DDF\\build\\aarch64\\Debug\\MB_DDF",
        cwd: "H:\\Resources\\RTLinux\\Demos\\MB_DDF",
      },
      capabilities: {
        continue: true,
        pause: true,
        next: true,
        stepIn: true,
        stepOut: true,
        variables: true,
        evaluate: true,
      },
      launchSchema: {
        fields: [
          { key: "prepareCommand", label: "准备命令", type: "string" },
          { key: "remoteHost", label: "host", type: "string" },
          { key: "remoteUser", label: "user", type: "string" },
          { key: "remoteDir", label: "remoteDir", type: "string" },
          { key: "remotePort", label: "port", type: "number" },
          { key: "password", label: "password", type: "string", secret: true },
          { key: "stopAtEntry", label: "入口暂停", type: "boolean" },
        ],
      },
      launchDefaults: {
        prepareCommand: ".\\debug.bat",
        remoteHost: "192.168.1.29",
        remoteUser: "root",
        remoteDir: "/home/sast8/tmp",
        remotePort: 1234,
        stopAtEntry: true,
      },
      program: "H:\\Resources\\RTLinux\\Demos\\MB_DDF\\build\\aarch64\\Debug\\MB_DDF",
      cwd: "H:\\Resources\\RTLinux\\Demos\\MB_DDF",
      miDebuggerPath: "D:\\Toolchain\\aarch64-none-linux-gnu-gdb.exe",
      compileCommands: "H:\\Resources\\RTLinux\\Demos\\MB_DDF\\.vscode\\compile_commands.json",
      prepareCommand: ".\\debug.bat",
      stopAtEntry: true,
      setupCommands: [
        "-enable-pretty-printing",
        "set print thread-events off",
        "set pagination off",
        "set sysroot H:/Resources/RTLinux/Demos/MB_DDF/build/aarch64/sysroot",
      ],
      remoteHost: "192.168.1.29",
      remoteUser: "root",
      remoteDir: "/home/sast8/tmp",
      remotePort: 1234,
      providerConfig: {
        gdb: {
          path: "D:\\Toolchain\\aarch64-none-linux-gnu-gdb.exe",
        },
      },
    };
  }

  async getDebugState(_botAlias: string): Promise<DebugState> {
    return {
      phase: "idle",
      detailPhase: "",
      message: "",
      breakpoints: [],
      frames: [],
      currentFrameId: "",
      scopes: [],
      variables: {},
    };
  }

  async getTerminalSession(ownerId: string): Promise<PersistentTerminalSnapshot> {
    return readMockPersistentTerminalSnapshot(ownerId);
  }

  async connectRemote(_input: import("./types").RemoteConnectionInput, _botAlias?: string): Promise<import("./types").RemoteWorkspace> {
    throw new Error("SSH 连接需要连接真实服务");
  }

  async getRemoteCredentialStatus(_botAlias: string): Promise<{ passwordSaved: boolean }> {
    return { passwordSaved: false };
  }

  async disconnectRemote(_botAlias: string): Promise<void> {
    throw new Error("SSH 断开需要连接真实服务");
  }

  async listRemoteDirectories(_connectionId: string, _path: string): Promise<DirectoryListing> {
    throw new Error("SSH 目录浏览需要连接真实服务");
  }

  async createTerminalSession(ownerId: string, cwd: string, _shell = "auto", _botAlias?: string): Promise<PersistentTerminalSnapshot> {
    const snapshot: PersistentTerminalSnapshot = {
      started: true,
      closed: false,
      cwd,
      ptyMode: true,
      connectionText: "运行中",
      lastSeq: 0,
    };
    writeMockPersistentTerminalSnapshot(snapshot, ownerId);
    return snapshot;
  }

  async rebuildTerminalSession(ownerId: string, cwd: string, shell = "auto"): Promise<PersistentTerminalSnapshot> {
    return this.createTerminalSession(ownerId, cwd, shell);
  }

  async closeTerminalSession(ownerId: string): Promise<PersistentTerminalSnapshot> {
    const current = readMockPersistentTerminalSnapshot(ownerId);
    const snapshot: PersistentTerminalSnapshot = {
      ...current,
      started: false,
      closed: true,
      connectionText: "终端已关闭",
    };
    writeMockPersistentTerminalSnapshot(snapshot, ownerId);
    return snapshot;
  }

  async getTerminalActionsConfig(_botAlias: string): Promise<TerminalActionsConfig> {
    return {
      ...this.terminalActionsConfig,
      actions: this.terminalActionsConfig.actions.map((action) => ({ ...action })),
      errors: [...this.terminalActionsConfig.errors],
    };
  }

  async saveTerminalActionsConfig(
    _botAlias: string,
    config: TerminalActionsEditableConfig,
    _expectedMtimeNs: string,
  ): Promise<TerminalActionsConfig> {
    this.terminalActionsConfig = {
      ...this.terminalActionsConfig,
      ...config,
      exists: true,
      mtimeNs: String(Number(this.terminalActionsConfig.mtimeNs || "0") + 1),
      actions: config.actions.map((action) => ({ ...action })),
      errors: [],
    };
    return this.getTerminalActionsConfig(_botAlias);
  }

  async runTerminalAction(
    _botAlias: string,
    actionId: string,
    input: TerminalActionRunInput,
  ): Promise<TerminalActionRunResult> {
    const action = this.terminalActionsConfig.actions.find((item) => item.id === actionId);
    if (!action) {
      throw new Error("快捷命令不存在");
    }
    const current = readMockPersistentTerminalSnapshot(input.ownerId);
    const snapshot: PersistentTerminalSnapshot = {
      ...current,
      started: true,
      closed: false,
      cwd: current.cwd || DEMO_MAIN_WORKDIR,
      ptyMode: current.ptyMode ?? true,
      connectionText: "运行中",
    };
    writeMockPersistentTerminalSnapshot(snapshot, input.ownerId);
    const command = resolveMockTerminalActionCommand(action, this.terminalActionsConfig.runtimePlatform);
    return {
      actionId,
      command,
      cwd: snapshot.cwd,
      startedTerminal: !current.started,
      snapshot,
    };
  }

  private chatRunKey(agentId = "main") {
    this.checkChatAgent(agentId);
    return JSON.stringify([this.chatSessionId, agentId]);
  }

  subscribeChatSync(listener: (event: ChatSyncEvent) => void) {
    this.chatSyncListeners.add(listener);
    return () => { this.chatSyncListeners.delete(listener); };
  }

  private publishChatActivity(botAlias: string, agentId: string, reason: string) {
    for (const listener of this.chatSyncListeners) listener({ type: "change", botAlias, agentId, reason });
  }

  async sendMessage(
    botAlias: string,
    text: string,
    onChunk: (chunk: string) => void,
    onStatus?: (status: ChatStatusUpdate) => void,
    onTrace?: (trace: ChatTraceEvent) => void,
    options?: ChatSendOptions,
    _onEndlessError?: (message: ChatMessage, attempt: number, nextDelayMs?: number, retryAtMs?: number) => void,
    _onEndlessContinue?: (attempt: number) => void,
  ): Promise<ChatMessage> {
    const key = this.chatRunKey(options?.agentId);
    const runs = this.chatRuns.get(botAlias) || new Map<string, AbortController>();
    if (runs.has(key)) {
      throw new WebApiClientError("会话正在执行任务", { code: "session_busy", status: 409 });
    }
    const bot = this.getBotSummary(botAlias);
    const limit = bot.cluster?.maxParallelAgents ?? DEFAULT_CLUSTER.maxParallelAgents;
    if (!bot.remoteWorkspace && runs.size >= limit) {
      throw new WebApiClientError("已达到 Bot 的并行会话上限", { code: "bot_chat_capacity", status: 409 });
    }
    const controller = new AbortController();
    this.chatRuns.set(botAlias, runs);
    runs.set(key, controller);
    try {
      this.publishChatActivity(botAlias, options?.agentId || "main", "turn_started");
      return await this.streamMockMessage(botAlias, text, onChunk, onStatus, onTrace, options, controller.signal);
    } finally {
      runs.delete(key);
      if (runs.size === 0) this.chatRuns.delete(botAlias);
      this.publishChatActivity(botAlias, options?.agentId || "main", "turn_finished");
      if ((options?.agentId || "main") === "main") {
        queueMicrotask(() => this.drainMockChatQueue(botAlias));
      }
    }
  }

  private async streamMockMessage(
    botAlias: string,
    text: string,
    onChunk: (chunk: string) => void,
    onStatus: ((status: ChatStatusUpdate) => void) | undefined,
    onTrace: ((trace: ChatTraceEvent) => void) | undefined,
    options: ChatSendOptions | undefined,
    signal: AbortSignal,
  ): Promise<ChatMessage> {
    options?.signal?.throwIfAborted();
    const agentId = options?.agentId || "main";
    const createdAt = new Date().toISOString();
    const userText = options?.visibleText || text;
    if (this.namedConversationMessages && !this.activeConversationByBot.get(this.getConversationKey(botAlias, agentId))) {
      await this.createConversation(botAlias, userText.split(/\r?\n/)[0].slice(0, 32), options);
    }
    this.appendAgentChatMessage(botAlias, agentId, {
      id: `user-${Date.now()}`,
      role: "user",
      text: userText,
      createdAt,
      state: "done",
    });

    if (options?.taskMode === "plan" && !signal.aborted) {
      const summary = [
        "<PLAN_TITLE>",
        text.trim().split(/\r?\n/)[0].slice(0, 48) || "当前任务",
        "</PLAN_TITLE>",
        "<PLAN_DRAFT>",
        "# 执行方案",
        "",
        "## 目标",
        `- 处理：${text.trim() || "当前任务"}`,
        "",
        "## 步骤",
        "- 梳理相关代码和状态",
        "- 实施最小改动",
        "- 跑必要验证",
        "</PLAN_DRAFT>",
      ].join("\n");
      onChunk(summary);
      onStatus?.({ elapsedSeconds: 1 });
      const assistantMessage: ChatMessage = {
        id: `assistant-${Date.now()}`,
        role: "assistant",
        text: summary,
        createdAt: new Date().toISOString(),
        elapsedSeconds: 1,
        state: "done",
      };
      this.appendAgentChatMessage(botAlias, agentId, assistantMessage);
      return assistantMessage;
    }

    // Opt-in scripted turn (see mocks/chatScript.ts); without it the stock reply below is unchanged.
    const script = readMockChatScript();
    const trace: ChatTraceEvent[] = [];
    for (const event of script?.trace ?? []) {
      await new Promise((resolve) => setTimeout(resolve, 120));
      if (signal.aborted) break;
      trace.push(event);
      onTrace?.(event);
    }
    let streamed = "";
    const emitChunk = (chunk: string) => {
      streamed += chunk;
      onChunk(chunk);
      onStatus?.({
        elapsedSeconds: streamed.length > 0 ? 1 : 0,
        ...(script?.contextUsage ? { contextUsage: script.contextUsage } : {}),
      });
    };
    if (!signal.aborted) {
      await streamAssistantReply(emitChunk, script?.chunks, signal);
    }
    const assistantMessage: ChatMessage = {
      id: Date.now().toString(),
      role: "assistant",
      text: streamed || (signal.aborted ? "" : "Mock response"),
      createdAt: new Date().toISOString(),
      elapsedSeconds: 1,
      state: signal.aborted ? "error" : "done",
      ...(script || signal.aborted ? {
        meta: {
          ...(signal.aborted ? { completionState: "cancelled" } : {}),
          trace,
          traceCount: trace.length,
          toolCallCount: trace.filter((event) => event.kind === "tool_call").length,
          processCount: trace.filter((event) => ["commentary", "reasoning", "status"].includes(event.kind)).length,
          ...(script?.contextUsage ? { contextUsage: script.contextUsage } : {}),
        },
      } : {}),
    };
    this.appendAgentChatMessage(botAlias, agentId, assistantMessage);
    return assistantMessage;
  }

  async getCurrentPath(botAlias: string): Promise<string> {
    return this.getBotSummary(botAlias).workingDir;
  }

  async resolveFileOpenTarget(_botAlias: string, path: string): Promise<FileOpenTarget> {
    const lower = path.toLowerCase();
    if (lower.endsWith(".vcd")) {
      return {
        kind: "plugin_view",
        pluginId: "vivado-waveform",
        viewId: "waveform",
        title: path.split(/[\\/]/).pop() || path,
        input: { path },
      };
    }
    if (lower.endsWith(".rpt")) {
      return {
        kind: "plugin_view",
        pluginId: "timing-report",
        viewId: "timing-table",
        title: path.split(/[\\/]/).pop() || path,
        input: { path },
      };
    }
    if (lower.endsWith(".hier")) {
      return {
        kind: "plugin_view",
        pluginId: "rtl-hierarchy",
        viewId: "module-tree",
        title: path.split(/[\\/]/).pop() || path,
        input: { path },
      };
    }
    if (lower.endsWith(".docx") || lower.endsWith(".doc")) {
      return {
        kind: "plugin_view",
        pluginId: "docx-preview",
        viewId: "document",
        title: path.split(/[\\/]/).pop() || path,
        input: { path },
      };
    }
    if (lower.endsWith(".pdf")) {
      return {
        kind: "plugin_view",
        pluginId: "pdf-preview",
        viewId: "document",
        title: path.split(/[\\/]/).pop() || path,
        input: { path },
      };
    }
    if ([".zip", ".rar", ".7z", ".gz", ".tgz", ".tar", ".bz2", ".tbz", ".tbz2", ".xz", ".txz"]
      .some((extension) => lower.endsWith(extension))) {
      return {
        kind: "plugin_view",
        pluginId: "zip-preview",
        viewId: "archive-tree",
        title: path.split(/[\\/]/).pop() || path,
        input: { path },
      };
    }
    if (lower.endsWith(".bin")) {
      return {
        kind: "plugin_view",
        pluginId: "hex-preview",
        viewId: "hex",
        title: path.split(/[\\/]/).pop() || path,
        input: { path },
      };
    }
    if (lower.endsWith(".xlsx")) {
      return {
        kind: "plugin_view",
        pluginId: "xlsx-preview",
        viewId: "document",
        title: path.split(/[\\/]/).pop() || path,
        input: { path },
      };
    }
    return { kind: "file" };
  }

  async listFiles(botAlias: string, path?: string, options?: DirectoryListingOptions): Promise<DirectoryListing> {
    const currentPath = this.normalizeMockPath(path?.trim() || this.getBrowserPath(botAlias));
    const botFiles = this.mockFilesWithHdl(botAlias);
    return {
      workingDir: currentPath,
      supportsWorkspaceFileBase: true,
      entries: (botFiles[currentPath] || []).map((entry) => {
        if (!entry.isDir || !options?.includeChildCounts) {
          return entry;
        }
        const childPath = currentPath === "/" ? `/${entry.name}` : `${currentPath}/${entry.name}`;
        const children = botFiles[childPath];
        const compactChain: FileEntryChainLink[] = [];
        let chainPath = childPath;
        let chainChildren = children;
        while (chainChildren?.length === 1 && chainChildren[0].isDir && compactChain.length < 12) {
          chainPath = `${chainPath}/${chainChildren[0].name}`;
          const name = chainChildren[0].name;
          chainChildren = botFiles[chainPath];
          compactChain.push({ name, ...(chainChildren ? { childCount: chainChildren.length } : {}) });
        }
        return {
          ...entry,
          ...(children ? { childCount: children.length } : {}),
          ...(compactChain.length > 0 ? { compactChain } : {}),
        };
      }),
    };
  }

  async openBotWorkdir(botAlias: string): Promise<BotWorkdirOpenResult> {
    return {
      opened: true,
      path: this.getBotSummary(botAlias).workingDir,
      platform: "windows",
    };
  }

  async revealFileTreePath(botAlias: string, path: string): Promise<FileTreeRevealResult> {
    const botFiles = this.mockFilesWithHdl(botAlias);
    const root = this.normalizeMockPath(this.getBrowserPath(botAlias));
    const target = this.resolveFileTreePath(botAlias, path);
    const split = this.splitMockFilePath(target);
    const targetIsDir = Object.prototype.hasOwnProperty.call(botFiles, target);
    const targetIsFile = (botFiles[split.dir] || []).some((entry) => !entry.isDir && entry.name === split.name);
    if (!targetIsDir && !targetIsFile) {
      throw new Error("文件或文件夹不存在");
    }

    const branchTarget = targetIsDir ? target : split.dir;
    const branchPaths = [""];
    const relativeBranchTarget = this.relativeMockPath(botAlias, branchTarget);
    if (relativeBranchTarget) {
      const parts = relativeBranchTarget.split("/");
      for (let index = 1; index <= parts.length; index += 1) {
        branchPaths.push(parts.slice(0, index).join("/"));
      }
    }

    const branches = Object.fromEntries(branchPaths.map((branchPath) => {
      const absolutePath = branchPath ? `${root}/${branchPath}` : root;
      return [branchPath, botFiles[this.normalizeMockPath(absolutePath)] || []];
    }));

    return {
      rootPath: root,
      highlightPath: this.relativeMockPath(botAlias, target),
      expandedPaths: branchPaths.filter(Boolean),
      branches,
    };
  }

  async changeDirectory(botAlias: string, path: string): Promise<string> {
    const currentPath = this.getBrowserPath(botAlias);
    let nextPath = currentPath;
    if (path === "..") {
      if (currentPath !== "/") {
        const parts = currentPath.split("/").filter(Boolean);
        parts.pop();
        nextPath = parts.length ? `/${parts.join("/")}` : "/";
      }
    } else if (path.startsWith("/")) {
      nextPath = path;
    } else {
      nextPath = currentPath === "/" ? `/${path}` : `${currentPath}/${path}`;
    }
    this.currentPaths.set(botAlias, nextPath);
    return nextPath;
  }

  async createDirectory(botAlias: string, name: string, parentPath?: string): Promise<void> {
    const folderName = name.trim();
    if (!folderName) {
      throw new Error("文件夹名称不能为空");
    }

    const currentPath = this.resolveTargetDir(botAlias, parentPath);
    const botFiles = (mockFiles[botAlias] ||= {});
    const currentEntries = [...(botFiles[currentPath] || [])];
    if (currentEntries.some((entry) => entry.name === folderName)) {
      throw new Error("目标已存在");
    }

    currentEntries.push({ name: folderName, isDir: true });
    currentEntries.sort((left, right) => {
      if (left.isDir !== right.isDir) {
        return left.isDir ? -1 : 1;
      }
      return left.name.localeCompare(right.name, "zh-CN");
    });
    botFiles[currentPath] = currentEntries;

    const separator = currentPath.endsWith("/") ? "" : "/";
    const childPath = currentPath === "/" ? `/${folderName}` : `${currentPath}${separator}${folderName}`;
    botFiles[childPath] = botFiles[childPath] || [];
  }

  async createWorkdirDirectory(botAlias: string, parentPath: string, name: string): Promise<void> {
    await this.createDirectory(botAlias, name, parentPath);
  }

  async deletePath(botAlias: string, path: string): Promise<void> {
    const targetName = path.trim();
    if (!targetName) {
      throw new Error("路径不能为空");
    }

    const currentPath = this.getBrowserPath(botAlias);
    const botFiles = (mockFiles[botAlias] ||= {});
    const currentEntries = [...(botFiles[currentPath] || [])];
    const target = currentEntries.find((entry) => entry.name === targetName);
    if (!target) {
      throw new Error("文件或文件夹不存在");
    }

    botFiles[currentPath] = currentEntries.filter((entry) => entry.name !== targetName);
    if (!target.isDir) {
      return;
    }

    const separator = currentPath.endsWith("/") ? "" : "/";
    const targetPath = currentPath === "/" ? `/${targetName}` : `${currentPath}${separator}${targetName}`;
    for (const candidate of Object.keys(botFiles)) {
      if (candidate === targetPath || candidate.startsWith(`${targetPath}/`)) {
        delete botFiles[candidate];
      }
    }
  }

  async createHtmlPreview(botAlias: string, filename: string, options: AgentScopedOptions & FileReadOptions = {}): Promise<HtmlPreviewSession> {
    if ((await this.getBotOverview(botAlias)).remoteWorkspace) throw new Error("远程工作区不支持交互预览");
    this.getFileDirectory(botAlias, options);
    const sessionId = crypto.randomUUID();
    return {
      sessionId,
      entryUrl: new URL(`/api/file-previews/${sessionId}/${filename.split(/[\\/]/).map(encodeURIComponent).join("/")}`, window.location.origin).href,
      entryPath: filename,
      expiresAt: new Date(Date.now() + 15 * 60 * 1000).toISOString(),
    };
  }

  async closeHtmlPreview(_botAlias: string, _sessionId: string): Promise<void> {}

  async readFile(botAlias: string, filename: string, options: FileReadOptions = {}): Promise<FileReadResult> {
    const browserPath = this.getFileDirectory(botAlias, options);
    const content = this.getFileContent(botAlias, browserPath, filename);
    return {
      content,
      mode: "head" as const,
      fileSizeBytes: new TextEncoder().encode(content).length,
      isFullContent: true,
      lastModifiedNs: String(this.getFileVersion(botAlias, browserPath, filename)),
    };
  }

  async readFileFull(botAlias: string, filename: string, options: FileReadOptions = {}): Promise<FileReadResult> {
    const browserPath = this.getFileDirectory(botAlias, options);
    const content = this.getFileContent(botAlias, browserPath, filename);
    return {
      content,
      mode: "cat" as const,
      fileSizeBytes: new TextEncoder().encode(content).length,
      isFullContent: true,
      lastModifiedNs: String(this.getFileVersion(botAlias, browserPath, filename)),
    };
  }

  async readExternalSource(_botAlias: string, sourceId: string): Promise<ExternalSourceReadResult> {
    const normalizedSourceId = String(sourceId || "").trim();
    if (!normalizedSourceId) {
      throw new WebApiClientError("外部源码令牌为空", { status: 400, code: "external_source_invalid" });
    }
    if (normalizedSourceId === "expired" || normalizedSourceId.includes("expired")) {
      throw new WebApiClientError("外部源码令牌已过期", { status: 410, code: "external_source_expired" });
    }
    if (normalizedSourceId === "unsupported-uri") {
      throw new WebApiClientError("不支持的外部源码 URI", { status: 400, code: "external_source_unsupported_uri" });
    }
    if (normalizedSourceId === "policy-denied") {
      throw new WebApiClientError("外部源码被策略拒绝", { status: 403, code: "external_source_policy_denied" });
    }
    const displayPath = normalizedSourceId === "mock-external-source"
      ? "依赖 / stdlib / example.py"
      : `依赖 / ${normalizedSourceId}`;
    return {
      sourceId: normalizedSourceId,
      displayPath,
      content: "def external_example():\n    return True\n",
      encoding: "utf-8",
      languageId: "python",
      lastModifiedNs: "1",
      scheme: "file",
    };
  }

  async openPluginView(
    botAlias: string,
    pluginId: string,
    viewId: string,
    input: Record<string, unknown>,
  ): Promise<PluginRenderResult> {
    if (pluginId === "hdl-workbench") {
      this.pluginSessionCounter += 1;
      const sessionId = `hdl-session-${this.pluginSessionCounter}`;
      if (viewId === "module-tree") {
        const path = this.normalizeMockPath(String(input.path || this.getBrowserPath(botAlias)));
        const topModule = String(this.plugins.find((plugin) => plugin.id === pluginId)?.config?.topModule || "");
        const sources: Record<string, string> = {};
        const fingerprints = new Map<string, string>();
        for (const [relativePath, content] of Object.entries(MOCK_HDL_SOURCES)) {
          const sourcePath = `${path}/${relativePath}`;
          this.hdlSourcePaths.add(`${botAlias}:${sourcePath}`);
          const browserPath = this.getBrowserPath(botAlias);
          if (!this.fileContents.has(this.fileKey(botAlias, browserPath, sourcePath))) {
            this.setFileState(botAlias, browserPath, sourcePath, content);
          }
          fingerprints.set(sourcePath, this.hdlSourceFingerprint(botAlias, sourcePath));
          sources[relativePath] = this.getFileContent(botAlias, browserPath, sourcePath);
        }
        const project = buildMockHdlProject(path, topModule, sources);
        const roots = structuredClone(project.children.get(null)!);
        const summary: TreeViewSummary = { roots, searchable: true, searchPlaceholder: "搜索模块或实例", statsText: "4 模块 · 2 实例 · 条件分支未展开", emptySearchText: "未找到模块或实例",
          actions: [{ id: "refresh-project", label: "刷新项目", location: "toolbar", target: "plugin" }] };
        this.hdlSessions.set(sessionId, { botAlias, accountId: this.currentAccountId(), viewId, project, fingerprints });
        return { pluginId, viewId, title: "HDL 层级", renderer: "tree", mode: "session", sessionId, summary, initialWindow: { op: "children", nodeId: null, nodes: structuredClone(roots) } };
      }
      if (viewId !== "module-details") throw new Error("HDL 视图不存在");
      const parent = this.getHdlSession(botAlias, String(input.parentSessionId || ""));
      if (parent.viewId !== "module-tree" || input.path !== parent.project.path) throw new Error("HDL 项目会话不匹配");
      const definition = parent.project.definitions.get(String(input.definitionId || ""));
      if (!definition) throw new Error("HDL 模块不存在");
      const reference = input.referenceId ? parent.project.references.get(String(input.referenceId)) : undefined;
      if (input.referenceId && reference?.definitionId !== definition.id) throw new Error("HDL 实例不存在");
      const rows = structuredClone(definition.rows);
      if (reference?.name === "u_core") rows.find((row) => row.cells.name === "WIDTH")!.cells.override = "8";
      if (reference?.conditional) rows.forEach((row) => { row.cells.context = reference.conditional!; });
      this.hdlSessions.set(sessionId, { botAlias, accountId: this.currentAccountId(), viewId, project: parent.project, fingerprints: new Map(parent.fingerprints), rows, definitionId: definition.id });
      return {
        pluginId, viewId, title: `${definition.name}${reference ? ` (${reference.name})` : ""} · 端口/参数`, renderer: "table", mode: "session", sessionId,
        summary: { columns: structuredClone(HDL_COLUMNS), totalRows: rows.length, defaultPageSize: 2,
          actions: [{ id: "open-definition", label: "打开定义", target: "plugin", location: "toolbar" }] },
        initialWindow: buildMockHdlWindow(rows, { offset: 0, limit: 2 }),
      };
    }
    if (pluginId === "docx-preview") {
      const sourcePath = typeof input.path === "string" ? input.path : "docs/roadmap.docx";
      const windows = buildMockWordSections();
      const sessionId = `word-session-${++this.pluginSessionCounter}`;
      this.pluginSessions.set(sessionId, { pluginId, renderer: "document", windows });
      return {
        pluginId,
        viewId,
        title: sourcePath.split(/[\\/]/).pop() || "roadmap.docx",
        renderer: "document",
        mode: "session",
        sessionId,
        summary: {
          path: sourcePath, title: windows[0].title, formatting: "document", statsText: "5 段 · 1 表格 · 1 图片",
          sections: windows.map(({ sectionId, title, headingLevel }) => ({ id: sectionId, title, headingLevel })),
        },
        initialWindow: windows[0],
      };
    }
    if (pluginId === "pdf-preview") {
      const sourcePath = typeof input.path === "string" ? input.path : "docs/roadmap.pdf";
      return {
        pluginId,
        viewId,
        title: sourcePath.split(/[\\/]/).pop() || "roadmap.pdf",
        renderer: "document",
        mode: "snapshot",
        payload: buildMockPdfDocumentPayload(sourcePath),
      };
    }
    if (pluginId === "zip-preview") {
      const sourcePath = typeof input.path === "string" ? input.path : "docs/sample.zip";
      const childrenByNodeId = buildMockZipTreeIndex();
      const summary = {
        path: sourcePath,
        roots: cloneTreeNodes(childrenByNodeId.get(null) || []),
        statsText: "5 文件 · 3 文件夹 · ZIP",
        density: "compact" as const,
        searchable: false,
        emptySearchText: "压缩包为空",
        actions: [{
          id: "extract-here",
          label: "解压到所在文件夹",
          target: "plugin" as const,
          location: "toolbar" as const,
          variant: "primary" as const,
          confirm: { title: "解压压缩包", message: "将内容解压到当前文件所在文件夹。" },
        }],
      };
      const initialWindow: TreeWindowPayload = {
        op: "children",
        nodeId: null,
        nodes: cloneTreeNodes(summary.roots),
      };
      this.pluginSessionCounter += 1;
      const sessionId = `zip-session-${this.pluginSessionCounter}`;
      this.pluginSessions.set(sessionId, { pluginId, renderer: "tree", summary, window: initialWindow, childrenByNodeId });
      return {
        pluginId,
        viewId,
        title: sourcePath.split(/[\\/]/).pop() || "sample.zip",
        renderer: "tree",
        mode: "session",
        sessionId,
        summary,
        initialWindow,
      };
    }
    if (pluginId === "hex-preview") {
      const sourcePath = typeof input.path === "string" ? input.path : "reports/firmware.bin";
      return {
        pluginId,
        viewId,
        title: sourcePath.split(/[\\/]/).pop() || "firmware.bin",
        renderer: "hex",
        mode: "snapshot",
        payload: buildMockHexPayload(sourcePath),
      };
    }
    if (pluginId === "xlsx-preview") {
      const sourcePath = typeof input.path === "string" ? input.path : "docs/roadmap.xlsx";
      const initialWindow = buildMockXlsxWindow({ offset: 0 }, 100);
      const summary: TableViewSummary = {
        columns: initialWindow.columns || [],
        totalRows: initialWindow.totalRows,
        defaultPageSize: 100,
        actions: [],
        sheets: MOCK_XLSX_SHEETS.map(({ id, title }) => ({ id, title })),
        activeSheetId: initialWindow.sheetId,
      };
      this.pluginSessionCounter += 1;
      const sessionId = `xlsx-session-${this.pluginSessionCounter}`;
      this.pluginSessions.set(sessionId, { pluginId, renderer: "table", summary, window: initialWindow });
      return {
        pluginId,
        viewId,
        title: sourcePath.split(/[\\/]/).pop() || "roadmap.xlsx",
        renderer: "table",
        mode: "session",
        sessionId,
        summary,
        initialWindow,
      };
    }
    if (pluginId === "timing-report") {
      const sourcePath = typeof input.path === "string" ? input.path : "reports/timing.rpt";
      const title = sourcePath.split(/[\\/]/).pop() || "timing.rpt";
      const pageSize = Number(this.plugins.find((plugin) => plugin.id === "timing-report")?.config?.defaultPageSize || 2);
      const summary = buildMockTimingSummary(pageSize);
      const initialWindow: TableWindowPayload = {
        offset: 0,
        limit: pageSize,
        totalRows: TIMING_ROWS.length,
        rows: buildMockTimingRows(0, pageSize),
      };
      this.pluginSessionCounter += 1;
      const sessionId = `timing-session-${this.pluginSessionCounter}`;
      this.pluginSessions.set(sessionId, { pluginId, renderer: "table", summary, window: initialWindow });
      return {
        pluginId,
        viewId,
        title,
        renderer: "table",
        mode: "session",
        sessionId,
        summary,
        initialWindow,
      };
    }
    if (pluginId === "rtl-hierarchy") {
      const sourcePath = typeof input.path === "string" ? input.path : "reports/design.hier";
      const title = sourcePath.split(/[\\/]/).pop() || "design.hier";
      const summary = buildMockTreeSummary();
      const initialWindow: TreeWindowPayload = {
        op: "children",
        nodeId: null,
        nodes: cloneTreeNodes(summary.roots || []),
      };
      this.pluginSessionCounter += 1;
      const sessionId = `tree-session-${this.pluginSessionCounter}`;
      this.pluginSessions.set(sessionId, { pluginId, renderer: "tree", summary, window: initialWindow });
      return {
        pluginId,
        viewId,
        title,
        renderer: "tree",
        mode: "session",
        sessionId,
        summary,
        initialWindow,
      };
    }
    if (pluginId === "repo-outline") {
      const rootPath = typeof input.path === "string" ? input.path : "";
      const summary = buildRepoOutlineSummary(rootPath);
      const initialWindow: TreeWindowPayload = {
        op: "children",
        nodeId: null,
        nodes: cloneTreeNodes(summary.roots || []),
        statsText: summary.statsText,
      };
      this.pluginSessionCounter += 1;
      const sessionId = `repo-tree-session-${this.pluginSessionCounter}`;
      this.pluginSessions.set(sessionId, { pluginId, renderer: "tree", summary, window: initialWindow, rootPath });
      return {
        pluginId,
        viewId,
        title: "文件夹大纲",
        renderer: "tree",
        mode: "session",
        sessionId,
        summary,
        initialWindow,
      };
    }

    const sourcePath = typeof input.path === "string" ? input.path : "waves/simple_counter.vcd";
    const title = sourcePath.split(/[\\/]/).pop() || "simple_counter.vcd";
    const summary = buildMockWaveformSummary(sourcePath);
    const window: WaveformWindowPayload = {
      startTime: summary.startTime,
      endTime: summary.endTime,
      tracks: buildMockWaveformTracks(),
    };
    this.pluginSessionCounter += 1;
    const sessionId = `session-${this.pluginSessionCounter}`;
    this.pluginSessions.set(sessionId, { pluginId, renderer: "waveform", summary, window });
    return {
      pluginId,
      viewId,
      title,
      renderer: "waveform",
      mode: "session",
      sessionId,
      summary,
      initialWindow: window,
    };
  }

  private ensurePluginSession(sessionId: string, pluginId: string) {
    if (pluginId === "hdl-workbench" || sessionId.startsWith("hdl-session-")) return null;
    const existing = this.pluginSessions.get(sessionId);
    if (existing) {
      return existing.pluginId === pluginId ? existing : null;
    }
    if (pluginId === "zip-preview" || pluginId === "docx-preview" || sessionId.startsWith("zip-session-")) {
      return null;
    }
    if (!/^session-\d+$/.test(sessionId)) {
      if (/^timing-session-\d+$/.test(sessionId)) {
        const summary = buildMockTimingSummary(2);
        const session = {
          pluginId,
          renderer: "table" as const,
          summary,
          window: {
            offset: 0,
            limit: 2,
            totalRows: TIMING_ROWS.length,
            rows: buildMockTimingRows(0, 2),
          },
        };
        this.pluginSessions.set(sessionId, session);
        return session;
      }
      if (/^tree-session-\d+$/.test(sessionId)) {
        const summary = buildMockTreeSummary();
        const session = {
          pluginId,
          renderer: "tree" as const,
          summary,
          window: { op: "children" as const, nodeId: null, nodes: cloneTreeNodes(summary.roots || []) },
        };
        this.pluginSessions.set(sessionId, session);
        return session;
      }
      if (/^repo-tree-session-\d+$/.test(sessionId)) {
        const summary = buildRepoOutlineSummary();
        const session = {
          pluginId,
          renderer: "tree" as const,
          summary,
          window: {
            op: "children" as const,
            nodeId: null,
            nodes: cloneTreeNodes(summary.roots || []),
            statsText: summary.statsText,
          },
        };
        this.pluginSessions.set(sessionId, session);
        return session;
      }
      return null;
    }
    const summary = buildMockWaveformSummary("waves/simple_counter.vcd");
    const session = {
      pluginId,
      renderer: "waveform" as const,
      summary,
      window: {
        startTime: summary.startTime,
        endTime: summary.endTime,
        tracks: buildMockWaveformTracks(),
      },
    };
    this.pluginSessions.set(sessionId, session);
    return session;
  }

  async queryPluginViewWindow(
    botAlias: string,
    pluginId: string,
    sessionId: string,
    request: PluginViewWindowRequest,
    signal?: AbortSignal,
  ): Promise<PluginViewWindowPayload> {
    signal?.throwIfAborted?.();
    if (pluginId === "hdl-workbench") {
      const session = this.getHdlSession(botAlias, sessionId);
      if (session.viewId === "module-details") return buildMockHdlWindow(session.rows!, request);
      if (request.op === "search") {
        const query = String(request.query || "").trim().toLocaleLowerCase();
        const nodes = [...session.project.nodes.values()].filter((node) => node.payload?.definitionId && node.label.toLocaleLowerCase().includes(query));
        const unique = [...new Map(nodes.map((node) => [node.payload?.referenceId || node.payload?.definitionId, node])).values()];
        return { op: "search", nodes: structuredClone(unique) };
      }
      if (request.op !== "children") throw new Error("HDL 树仅支持 children/search 请求");
      const requestedNodeId = request.nodeId ?? null;
      if (requestedNodeId !== null && typeof requestedNodeId !== "string") throw new Error("HDL 节点不存在");
      const nodeId = typeof requestedNodeId === "string" ? requestedNodeId : null;
      const nodes = session.project.children.get(nodeId) || (session.project.nodes.has(nodeId) ? [] : undefined);
      if (!nodes) throw new Error("HDL 节点不存在");
      return { op: "children", nodeId, nodes: structuredClone(nodes) };
    }
    const session = this.ensurePluginSession(sessionId, pluginId);
    if (!session) {
      throw new Error("插件会话不存在");
    }
    if (session.renderer === "document") {
      const section = session.windows.find((item) => item.sectionId === request.sectionId);
      if (!section) throw new Error("文档章节不存在");
      return structuredClone(section);
    }
    if (session.renderer === "table" && session.pluginId === "xlsx-preview") {
      return buildMockXlsxWindow(request, session.summary.defaultPageSize);
    }
    if (session.renderer === "table") {
      const offset = Number(request.offset || 0);
      const limit = Number(request.limit || session.summary.defaultPageSize || 2);
      const query = typeof request.query === "string" ? request.query : "";
      const sort = request.sort as { columnId?: string; direction?: string } | undefined;
      return {
        offset,
        limit,
        totalRows: query.trim()
          ? TIMING_ROWS.filter((row) => String(row.cells.endpoint || "").toLowerCase().includes(query.trim().toLowerCase())).length
          : TIMING_ROWS.length,
        rows: buildMockTimingRows(offset, limit, query, sort),
        appliedSort: sort,
      };
    }
    if (session.renderer === "tree") {
      if (session.pluginId === "zip-preview") {
        if (request.op !== "children") {
          throw new Error("ZIP 视图仅支持 children 请求");
        }
        const requestedNodeId = request.nodeId ?? null;
        if (requestedNodeId !== null && typeof requestedNodeId !== "string") {
          throw new Error("ZIP 目录不存在");
        }
        const nodeId = typeof requestedNodeId === "string" ? requestedNodeId : null;
        const nodes = "childrenByNodeId" in session ? session.childrenByNodeId?.get(nodeId) : undefined;
        if (!nodes) {
          throw new Error("ZIP 目录不存在");
        }
        return { op: "children", nodeId, nodes: cloneTreeNodes(nodes) };
      }
      const op = String((request as { op?: string; kind?: string }).op || (request as { op?: string; kind?: string }).kind || "children");
      if (session.pluginId === "repo-outline") {
        const repoRootPath = "rootPath" in session && typeof session.rootPath === "string" ? session.rootPath : "";
        if (op === "search") {
          return buildRepoOutlineSearch(String(request.query || ""), repoRootPath);
        }
        if (!request.nodeId) {
          return {
            op: "children",
            nodeId: null,
            nodes: cloneTreeNodes(buildRepoOutlineRoots(repoRootPath)),
            statsText: repoOutlineStatsText(repoRootPath),
          };
        }
        return {
          op: "children",
          nodeId: String(request.nodeId || ""),
          nodes: cloneTreeNodes(buildRepoOutlineChildren(String(request.nodeId || ""))),
          statsText: repoOutlineStatsText(repoRootPath),
        };
      }
      if (op === "search") {
        const query = String(request.query || "").trim().toLowerCase();
        const roots = buildMockTreeRoots().filter((node) =>
          !query
            || node.label.toLowerCase().includes(query)
            || String(node.secondaryText || node.description || "").toLowerCase().includes(query),
        );
        return { op: "search", nodes: cloneTreeNodes(roots) };
      }
      return {
        op: "children",
        nodeId: String(request.nodeId || ""),
        nodes: cloneTreeNodes(buildMockTreeChildren(String(request.nodeId || ""))),
      };
    }
    const waveformRequest = request as {
      op?: string;
      startTime: number;
      endTime: number;
      signalIds: string[];
    };
    if (waveformRequest.op === "inspect") {
      const inspectTime = Number((request as { time?: number }).time || 0);
      const signalIds = Array.isArray(waveformRequest.signalIds) ? waveformRequest.signalIds : [];
      return {
        time: inspectTime,
        values: signalIds.map((signalId) => {
          const track = session.window.tracks.find((candidate) => candidate.signalId === signalId);
          const segment = track?.segments.find((candidate) => inspectTime >= candidate.start && inspectTime < candidate.end)
            || (track?.segments.at(-1)?.end === inspectTime ? track.segments.at(-1) : undefined);
          return {
            signalId,
            value: segment?.value || null,
            recorded: Boolean(track?.segments.length),
            exact: true as const,
          };
        }),
      };
    }
    return {
      startTime: waveformRequest.startTime,
      endTime: waveformRequest.endTime,
      tracks: session.window.tracks.filter((track) => waveformRequest.signalIds.includes(track.signalId)),
    };
  }

  async disposePluginViewSession(botAlias: string, pluginId: string, sessionId: string): Promise<void> {
    if (pluginId === "hdl-workbench") {
      const session = this.hdlSessions.get(sessionId);
      if (session?.botAlias === botAlias && session.accountId === this.currentAccountId()) this.hdlSessions.delete(sessionId);
      return;
    }
    const session = this.ensurePluginSession(sessionId, pluginId);
    if (!session) {
      return;
    }
    this.pluginSessions.delete(sessionId);
  }

  async invokePluginAction(
    botAlias: string,
    pluginId: string,
    input: PluginActionInvokeInput,
  ): Promise<PluginActionResult> {
    if (pluginId === "hdl-workbench") {
      const session = this.getHdlSession(botAlias, String(input.sessionId || ""));
      if (input.viewId !== session.viewId) throw new Error("HDL 视图不匹配");
      if (input.actionId === "refresh-project" && session.viewId === "module-tree") {
        this.hdlSessions.delete(input.sessionId!);
        return { refresh: "view", message: "已刷新 HDL 项目" };
      }
      if (session.viewId === "module-details") {
        if (input.actionId === "open-definition") {
          const definition = session.project.definitions.get(session.definitionId!);
          if (!definition) throw new Error("HDL 模块不存在");
          return this.openHdlSource(botAlias, session, definition.path, definition.line);
        }
        if (input.actionId !== "open-declaration") throw new Error("HDL 动作不存在");
        const row = session.rows!.find((item) => item.id === input.payload?.rowId);
        if (!row) throw new Error("HDL 声明不存在");
        const source = String(row.cells.source);
        const separator = source.lastIndexOf(":");
        return this.openHdlSource(botAlias, session, source.slice(0, separator), Number(source.slice(separator + 1)));
      }
      const node = session.project.nodes.get(String(input.payload?.nodeId || ""));
      const definition = session.project.definitions.get(String(node?.payload?.definitionId || ""));
      if (!definition) throw new Error("HDL 模块不存在");
      const reference = session.project.references.get(String(node?.payload?.referenceId || ""));
      if (input.actionId === "open-details") {
        return { hostEffects: [{ type: "open_plugin_view", pluginId, viewId: "module-details", title: `${definition.name}${reference ? ` (${reference.name})` : ""} · 端口/参数`, input: {
          path: session.project.path, parentSessionId: input.sessionId, definitionId: definition.id,
          ...(reference ? { referenceId: reference.id } : {}),
        } }] };
      }
      if (input.actionId === "open-definition" && !reference) return this.openHdlSource(botAlias, session, definition.path, definition.line);
      if (input.actionId === "open-instance" && reference) return this.openHdlSource(botAlias, session, reference.path, reference.line);
      throw new Error("HDL 动作不存在");
    }
    if (pluginId === "timing-report") {
      this.pluginArtifactCounter += 1;
      const artifactId = `artifact-${this.pluginArtifactCounter}`;
      const content = input.payload?.rowId
        ? `endpoint,slack\n${String(input.payload.rowId)},-0.132\n`
        : "endpoint,slack\nrx_data,-0.132\ntx_data,-0.081\n";
      this.pluginArtifacts.set(artifactId, { filename: "timing.csv", content, contentType: "text/csv" });
      return {
        message: "已导出",
        refresh: "session",
        hostEffects: [{ type: "download_artifact", artifactId, filename: "timing.csv" }],
      };
    }
    if (pluginId === "zip-preview") {
      if (input.actionId !== "extract-here") {
        throw new Error("压缩包操作不存在");
      }
      const sourcePath = "docs/sample.zip";
      const parent = sourcePath.includes("/") ? sourcePath.slice(0, sourcePath.lastIndexOf("/")) : ".";
      return {
        message: "已解压 5 个文件到所在文件夹",
        refresh: "session",
        hostEffects: [{ type: "reveal_in_files", path: parent }],
      };
    }
    if (pluginId === "rtl-hierarchy") {
      if (input.actionId === "open-source") {
        return {
          message: "已打开源码",
          hostEffects: [{ type: "open_file", path: "src/index.ts", line: 12 }],
        };
      }
      return {
        hostEffects: [{ type: "copy_text", text: String(input.payload?.nodeId || "") }],
      };
    }
    if (pluginId === "repo-outline") {
      if (input.actionId === "refresh-tree") {
        return { message: "已刷新", refresh: "session" };
      }
      return { message: "已折叠" };
    }
    return { message: "已执行" };
  }

  private getHdlSession(botAlias: string, sessionId: string): MockHdlSession {
    const session = this.hdlSessions.get(sessionId);
    if (!session || session.botAlias !== botAlias || session.accountId !== this.currentAccountId()) throw new Error("插件会话不存在");
    return session;
  }

  private openHdlSource(botAlias: string, session: MockHdlSession, path: string, line: number): PluginActionResult {
    if (session.fingerprints.get(path) !== this.hdlSourceFingerprint(botAlias, path)) {
      return { message: "源码已变化，请重新打开 HDL 项目", hostEffects: [] };
    }
    return { hostEffects: [{ type: "open_file", path, line }] };
  }

  private hdlSourceFingerprint(botAlias: string, path: string): string {
    const browserPath = this.getBrowserPath(botAlias);
    return `${this.getFileVersion(botAlias, browserPath, path)}:${this.getFileContent(botAlias, browserPath, path)}`;
  }

  private mockFilesWithHdl(botAlias: string): Record<string, FileEntry[]> {
    const files = { ...(mockFiles[botAlias] || {}) };
    const add = (directory: string, entry: FileEntry) => {
      if (!(files[directory] || []).some((item) => item.name === entry.name)) files[directory] = [...(files[directory] || []), entry];
    };
    for (const key of this.hdlSourcePaths) {
      if (!key.startsWith(`${botAlias}:`)) continue;
      const path = key.slice(botAlias.length + 1);
      const { dir, name } = this.splitMockFilePath(path);
      add(dir, { name, isDir: false, size: new TextEncoder().encode(this.getFileContent(botAlias, this.getBrowserPath(botAlias), path)).length });
      const parent = this.splitMockFilePath(dir);
      add(parent.dir, { name: parent.name, isDir: true });
    }
    return files;
  }

  async installPluginRuntime(_botAlias: string, pluginId: string): Promise<PluginRuntimeInstallResult> {
    if (pluginId !== "mermaid-visio") {
      throw new Error(`不支持的插件运行时: ${pluginId}`);
    }
    return {
      ok: true,
      runtimeId: "mermaid-visio/graphviz",
      version: "16.1.0",
      message: "Graphviz 运行时已安装",
    };
  }

  async downloadPluginArtifact(_botAlias: string, artifactId: string, filename: string): Promise<void> {
    const artifact = this.pluginArtifacts.get(artifactId);
    const blob = new Blob([artifact?.content || ""], { type: artifact?.contentType || "text/plain" });
    const downloadUrl = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = downloadUrl;
    link.download = artifact?.filename || filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(downloadUrl);
  }

  async getPluginArtifactBlob(_botAlias: string, artifactId: string): Promise<Blob> {
    const artifact = this.pluginArtifacts.get(artifactId);
    return new Blob([artifact?.content || ""], { type: artifact?.contentType || "application/octet-stream" });
  }

  async writeFile(botAlias: string, path: string, content: string, expectedMtimeNs?: string, encoding?: string, options: FileReadOptions = {}): Promise<FileWriteResult> {
    const browserPath = this.getFileDirectory(botAlias, options);
    if (options.workspaceRelative && (/^(?:[\\/]|[A-Za-z]:)/.test(path) || path.split(/[\\/]/).includes(".."))) {
      throw new WebApiClientError("文件路径不安全", { status: 400, code: "unsafe_write_path" });
    }
    const currentVersion = this.getFileVersion(botAlias, browserPath, path);
    if (expectedMtimeNs !== undefined && expectedMtimeNs !== String(currentVersion)) {
      throw new Error("文件已被修改，请重新打开后再试");
    }

    const nextVersion = this.setFileState(botAlias, browserPath, path, content);
    const botFiles = (mockFiles[botAlias] ||= {});
    const { dir, name } = this.splitMockFilePath(this.filePath(browserPath, path));
    botFiles[dir] = (botFiles[dir] || []).map((entry) =>
      entry.name === name
        ? {
            ...entry,
            size: new TextEncoder().encode(content).length,
            updatedAt: new Date().toISOString(),
          }
        : entry,
    );

    return {
      path,
      fileSizeBytes: new TextEncoder().encode(content).length,
      lastModifiedNs: String(nextVersion),
      encoding,
    };
  }

  async createTextFile(botAlias: string, filename: string, content = "", parentPath?: string): Promise<FileCreateResult> {
    const fileName = filename.trim();
    if (!fileName) {
      throw new Error("文件名不能为空");
    }

    const targetDir = this.resolveTargetDir(botAlias, parentPath);
    const botFiles = (mockFiles[botAlias] ||= {});
    const currentEntries = [...(botFiles[targetDir] || [])];
    if (currentEntries.some((entry) => entry.name === fileName)) {
      throw new Error("文件已存在");
    }

    currentEntries.push({
      name: fileName,
      isDir: false,
      size: new TextEncoder().encode(content).length,
      updatedAt: new Date().toISOString(),
    });
    currentEntries.sort((left, right) => {
      if (left.isDir !== right.isDir) {
        return left.isDir ? -1 : 1;
      }
      return left.name.localeCompare(right.name, "zh-CN");
    });
    botFiles[targetDir] = currentEntries;

    const nextVersion = this.setFileState(botAlias, targetDir, fileName, content);
    const browserPath = this.getBrowserPath(botAlias);
    const normalizedTargetDir = targetDir.replace(/\\/g, "/");
    const normalizedBrowserPath = browserPath.replace(/\\/g, "/");
    const relativeDir = normalizedTargetDir === normalizedBrowserPath
      ? ""
      : normalizedTargetDir.startsWith(`${normalizedBrowserPath}/`)
        ? normalizedTargetDir.slice(normalizedBrowserPath.length + 1)
        : "";
    return {
      path: relativeDir ? `${relativeDir}/${fileName}` : fileName,
      fileSizeBytes: new TextEncoder().encode(content).length,
      lastModifiedNs: String(nextVersion),
    };
  }

  async renamePath(botAlias: string, path: string, newName: string): Promise<FileRenameResult> {
    const browserPath = this.getBrowserPath(botAlias);
    const nextName = newName.trim();
    const botFiles = (mockFiles[botAlias] ||= {});
    const currentEntries = [...(botFiles[browserPath] || [])];
    if (currentEntries.some((entry) => entry.name === nextName)) {
      throw new Error("目标已存在");
    }

    const source = currentEntries.find((entry) => entry.name === path);
    if (!source) {
      throw new Error("文件或文件夹不存在");
    }

    botFiles[browserPath] = currentEntries.map((entry) =>
      entry.name === path
        ? {
            ...entry,
            name: nextName,
            updatedAt: new Date().toISOString(),
          }
        : entry,
    );

    if (source.isDir) {
      const normalizedBrowserPath = this.normalizeMockPath(browserPath);
      const sourcePath = normalizedBrowserPath === "/" ? `/${path}` : `${normalizedBrowserPath}/${path}`;
      const targetPath = normalizedBrowserPath === "/" ? `/${nextName}` : `${normalizedBrowserPath}/${nextName}`;
      const renamedDirectories = Object.entries(botFiles)
        .filter(([candidate]) => candidate === sourcePath || candidate.startsWith(`${sourcePath}/`))
        .map(([candidate, entries]) => [`${targetPath}${candidate.slice(sourcePath.length)}`, entries] as const);
      for (const candidate of Object.keys(botFiles)) {
        if (candidate === sourcePath || candidate.startsWith(`${sourcePath}/`)) {
          delete botFiles[candidate];
        }
      }
      for (const [candidate, entries] of renamedDirectories) {
        botFiles[candidate] = entries;
      }
    } else {
      const content = this.getFileContent(botAlias, browserPath, path);
      const version = this.getFileVersion(botAlias, browserPath, path);
      this.fileContents.delete(this.fileKey(botAlias, browserPath, path));
      this.fileVersions.delete(this.fileKey(botAlias, browserPath, path));
      this.fileContents.set(this.fileKey(botAlias, browserPath, nextName), content);
      this.fileVersions.set(this.fileKey(botAlias, browserPath, nextName), version);
    }

    return {
      oldPath: path,
      path: nextName,
    };
  }

  async copyPath(botAlias: string, path: string): Promise<FileCopyResult> {
    const sourceFullPath = this.resolveFileTreePath(botAlias, path);
    const { dir: sourceDir, name: sourceName } = this.splitMockFilePath(sourceFullPath);
    const botFiles = (mockFiles[botAlias] ||= {});
    const source = (botFiles[sourceDir] || []).find((entry) => entry.name === sourceName);
    if (!source || source.isDir) {
      throw new Error("文件不存在");
    }

    const copyName = this.buildCopyName(botFiles, sourceDir, sourceName);
    const content = this.getFileContent(botAlias, sourceDir, sourceName);
    const version = this.setFileState(botAlias, sourceDir, copyName, content);
    const nextEntry = {
      ...source,
      name: copyName,
      updatedAt: new Date().toISOString(),
    };
    const entries = [...(botFiles[sourceDir] || []), nextEntry];
    this.sortFileEntries(entries);
    botFiles[sourceDir] = entries;

    const targetFullPath = sourceDir === "/" ? `/${copyName}` : `${sourceDir}/${copyName}`;
    return {
      sourcePath: this.relativeMockPath(botAlias, sourceFullPath),
      path: this.relativeMockPath(botAlias, targetFullPath),
      fileSizeBytes: source.size || new TextEncoder().encode(content).length,
      lastModifiedNs: String(version),
    };
  }

  async compressDirectory(botAlias: string, path: string): Promise<FileCompressResult> {
    const sourceFullPath = this.resolveFileTreePath(botAlias, path);
    const { dir, name } = this.splitMockFilePath(sourceFullPath);
    const botFiles = (mockFiles[botAlias] ||= {});
    const entries = botFiles[dir] || [];
    if (!entries.some((entry) => entry.name === name && entry.isDir)) {
      throw new Error("请选择文件夹进行压缩");
    }
    const archiveName = `${name}.zip`;
    if (entries.some((entry) => entry.name === archiveName && entry.isDir)) {
      throw new Error("同名路径已被文件夹占用");
    }
    const version = this.setFileState(botAlias, dir, archiveName, "");
    const nextEntries = entries.filter((entry) => entry.name !== archiveName);
    nextEntries.push({ name: archiveName, isDir: false, size: 0, updatedAt: new Date().toISOString() });
    this.sortFileEntries(nextEntries);
    botFiles[dir] = nextEntries;
    return {
      sourcePath: this.relativeMockPath(botAlias, sourceFullPath),
      path: this.relativeMockPath(botAlias, `${sourceFullPath}.zip`),
      fileSizeBytes: 0,
      lastModifiedNs: String(version),
    };
  }

  async movePath(botAlias: string, path: string, targetParentPath: string): Promise<FileMoveResult> {
    const sourceFullPath = this.resolveFileTreePath(botAlias, path);
    const targetDir = this.resolveFileTreePath(botAlias, targetParentPath);
    const { dir: sourceDir, name: sourceName } = this.splitMockFilePath(sourceFullPath);
    const botFiles = (mockFiles[botAlias] ||= {});
    const sourceEntries = [...(botFiles[sourceDir] || [])];
    const source = sourceEntries.find((entry) => entry.name === sourceName);
    if (!source || source.isDir) {
      throw new Error("文件不存在");
    }
    if (sourceDir === targetDir) {
      throw new Error("文件已在目标文件夹中");
    }
    if (!(botFiles[targetDir] || []).some((entry) => entry.isDir) && !(targetDir in botFiles)) {
      throw new Error("目录不存在");
    }

    const targetEntries = [...(botFiles[targetDir] || [])];
    if (targetEntries.some((entry) => entry.name === sourceName)) {
      throw new Error("目标已存在");
    }

    botFiles[sourceDir] = sourceEntries.filter((entry) => entry.name !== sourceName);
    targetEntries.push({ ...source, updatedAt: new Date().toISOString() });
    this.sortFileEntries(targetEntries);
    botFiles[targetDir] = targetEntries;

    const content = this.getFileContent(botAlias, sourceDir, sourceName);
    const version = this.getFileVersion(botAlias, sourceDir, sourceName);
    this.fileContents.delete(this.fileKey(botAlias, sourceDir, sourceName));
    this.fileVersions.delete(this.fileKey(botAlias, sourceDir, sourceName));
    this.fileContents.set(this.fileKey(botAlias, targetDir, sourceName), content);
    this.fileVersions.set(this.fileKey(botAlias, targetDir, sourceName), version);

    const targetFullPath = targetDir === "/" ? `/${sourceName}` : `${targetDir}/${sourceName}`;
    return {
      oldPath: this.relativeMockPath(botAlias, sourceFullPath),
      path: this.relativeMockPath(botAlias, targetFullPath),
    };
  }

  async quickOpenWorkspace(botAlias: string, query: string, limit = 50): Promise<WorkspaceQuickOpenResult> {
    const q = query.trim().toLowerCase();
    const botFiles = mockFiles[botAlias] || {};
    const rootPath = this.getBrowserPath(botAlias).replace(/\\/g, "/");
    const items = Object.entries(botFiles)
      .flatMap(([directory, entries]) => entries
        .filter((entry) => !entry.isDir)
        .map((entry) => {
          const normalizedDir = directory.replace(/\\/g, "/");
          const relativeDir = normalizedDir === rootPath
            ? ""
            : normalizedDir.startsWith(`${rootPath}/`)
              ? normalizedDir.slice(rootPath.length + 1)
              : normalizedDir.replace(/^\/+/, "");
          const path = relativeDir ? `${relativeDir}/${entry.name}` : entry.name;
          const lowerPath = path.toLowerCase();
          const basename = entry.name.toLowerCase();
          const score = basename.includes(q) ? 1000 : lowerPath.includes(q) ? 300 : 0;
          return { path, score };
        }))
      .filter((item) => !q || item.path.toLowerCase().includes(q))
      .sort((left, right) => right.score - left.score || left.path.localeCompare(right.path, "zh-CN"))
      .slice(0, limit);
    return { items };
  }

  async searchWorkspace(
    botAlias: string,
    query: string,
    limit = 100,
    _signal?: AbortSignal,
  ): Promise<WorkspaceSearchResult> {
    const q = query.trim().toLowerCase();
    if (!q) {
      return { items: [] };
    }
    const quick = await this.quickOpenWorkspace(botAlias, "", 500);
    const root = this.getBrowserPath(botAlias);
    const items = quick.items.flatMap((item) => {
      const content = this.getFileContent(botAlias, root, item.path);
      const lines = content.split(/\r?\n/);
      return lines.flatMap((line, index) => {
        const column = line.toLowerCase().indexOf(q);
        return column >= 0
          ? [{
              path: item.path,
              line: index + 1,
              column: column + 1,
              preview: line,
            }]
          : [];
      });
    }).slice(0, limit);
    return { items };
  }

  async getWorkspaceOutline(botAlias: string, path: string): Promise<WorkspaceOutlineResult> {
    const content = this.getFileContent(botAlias, this.getBrowserPath(botAlias), path);
    const items: WorkspaceOutlineResult["items"] = [];
    content.split(/\r?\n/).forEach((line, index) => {
      const classMatch = line.match(/^\s*class\s+([A-Za-z_][\w]*)/);
      if (classMatch) {
        items.push({ name: classMatch[1], kind: "class", line: index + 1 });
        return;
      }
      const functionMatch = line.match(/^\s*(?:async\s+)?def\s+([A-Za-z_][\w]*)|^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)/);
      if (functionMatch) {
        items.push({ name: functionMatch[1] || functionMatch[2], kind: "function", line: index + 1 });
        return;
      }
      const headingMatch = line.match(/^#{1,6}\s+(.+)/);
      if (headingMatch) {
        items.push({ name: headingMatch[1].trim(), kind: "heading", line: index + 1 });
      }
    });
    return { items };
  }

  async resolveCodeNavigation(
    botAlias: string,
    input: CodeNavigationRequest,
    signal?: AbortSignal,
  ): Promise<CodeNavigationResult> {
    signal?.throwIfAborted?.();
    const lineText = input.document.content.split(/\r?\n/)[Math.max(0, input.position.line - 1)] || "";
    const cursorIndex = Math.min(Math.max(input.position.column - 1, 0), Math.max(0, lineText.length - 1));
    const symbol = Array.from(lineText.matchAll(/[A-Za-z_$][\w$]*/g)).find((match) => {
      const start = match.index;
      return typeof start === "number" && cursorIndex >= start && cursorIndex < start + match[0].length;
    })?.[0] || "";
    if (symbol === "run") {
      return {
        requestId: input.requestId,
        message: "",
        items: [
          {
            targetType: "workspace",
            path: "src/service.py",
            provider: "mock-semantic",
            range: {
              start: { line: 12, column: 1 },
              end: { line: 13, column: 16 },
            },
            selectionRange: {
              start: { line: 12, column: 5 },
              end: { line: 12, column: 8 },
            },
          },
        ],
      };
    }
    return {
      requestId: input.requestId,
      items: [],
      message: input.kind === "implementation" ? "未找到语义实现" : "未找到语义定义",
    };
  }

  async queryCodeIntelligence(
    _botAlias: string,
    input: CodeIntelligenceRequest,
    signal?: AbortSignal,
  ): Promise<CodeIntelligenceResult> {
    signal?.throwIfAborted?.();
    // The mock has no language server; it only derives an outline from simple declarations.
    if (input.kind !== "documentSymbols") {
      return emptyCodeIntelligenceResult(input.kind, input.requestId);
    }
    const lines = input.document.content.split(/\r?\n/);
    const symbols: CodeDocumentSymbol[] = [];
    const stack: Array<{ indent: number; symbol: CodeDocumentSymbol }> = [];
    lines.forEach((line, index) => {
      const match = line.match(/^(\s*)(?:export\s+)?(?:async\s+)?(class|def|function)\s+([A-Za-z_$][\w$]*)/);
      if (!match) return;
      const indent = match[1].length;
      const column = line.indexOf(match[3]) + 1;
      while (stack.length > 0 && stack[stack.length - 1].indent >= indent) stack.pop();
      const parent = stack[stack.length - 1]?.symbol;
      const symbol: CodeDocumentSymbol = {
        name: match[3],
        detail: "",
        kind: match[2] === "class" ? "class" : parent?.kind === "class" ? "method" : "function",
        range: { start: { line: index + 1, column: indent + 1 }, end: { line: index + 1, column: line.length + 1 } },
        selectionRange: {
          start: { line: index + 1, column },
          end: { line: index + 1, column: column + match[3].length },
        },
        children: [],
      };
      (parent ? parent.children : symbols).push(symbol);
      stack.push({ indent, symbol });
    });
    // A declaration lasts until the next one at the same depth, or the end of its parent.
    const closeRanges = (items: CodeDocumentSymbol[], endLine: number) => {
      items.forEach((item, index) => {
        const next = items[index + 1];
        const lastLine = next ? next.range.start.line - 1 : endLine;
        item.range.end = { line: lastLine, column: (lines[lastLine - 1] || "").length + 1 };
        closeRanges(item.children, lastLine);
      });
    };
    closeRanges(symbols, lines.length);
    return emptyCodeIntelligenceResult(input.kind, input.requestId, {
      provider: "mock-semantic",
      available: true,
      supported: true,
      symbols,
    });
  }

  async syncWorkspaceDocuments(
    _botAlias: string,
    input: WorkspaceDocumentSyncInput,
    signal?: AbortSignal,
  ): Promise<WorkspaceDocumentSyncResult> {
    signal?.throwIfAborted?.();
    return {
      accepted: input.documents.length,
      syncKind: "full",
      supportsIncrementalChanges: false,
      maxDocumentBytes: 512 * 1024,
      maxBatchBytes: 2 * 1024 * 1024,
    };
  }

  async closeWorkspaceDocuments(
    _botAlias: string,
    input: WorkspaceDocumentCloseInput,
    signal?: AbortSignal,
  ): Promise<WorkspaceDocumentCloseResult> {
    signal?.throwIfAborted?.();
    return { closed: input.documents.length };
  }

  async uploadChatAttachment(
    botAlias: string,
    file: File,
    onProgress?: (progress: FileUploadProgress) => void,
    signal?: AbortSignal,
  ): Promise<ChatAttachmentUploadResult> {
    signal?.throwIfAborted();
    emitMockUploadProgress(file, onProgress);
    const filename = file.name || "attachment.bin";
    const result = {
      filename,
      savedPath: `C:\\Users\\demo\\.tcb\\chat-attachments\\${botAlias}\\1001\\${filename}`,
      size: file.size,
    };
    await this.uploadedChatImages.remember(botAlias, result, file);
    return result;
  }

  async deleteChatAttachment(botAlias: string, savedPath: string): Promise<ChatAttachmentDeleteResult> {
    this.uploadedChatImages.forget(botAlias, savedPath);
    const segments = savedPath.split(/[\\/]+/).filter(Boolean);
    return {
      filename: segments[segments.length - 1] || savedPath,
      savedPath,
      existed: true,
      deleted: true,
    };
  }

  async getChatAttachmentImage(botAlias: string, savedPath: string, signal?: AbortSignal): Promise<Blob> {
    signal?.throwIfAborted();
    const uploaded = this.uploadedChatImages.get(botAlias, savedPath);
    if (uploaded) {
      return uploaded;
    }
    const filename = savedPath.split(/[\\/]+/).filter(Boolean).pop() || "image";
    const label = filename.replace(/[<>&"']/g, "");
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="640" height="400" viewBox="0 0 640 400">`
      + `<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#3b82f6"/><stop offset="1" stop-color="#a855f7"/></linearGradient></defs>`
      + `<rect width="640" height="400" fill="url(#g)"/>`
      + `<text x="320" y="210" font-family="sans-serif" font-size="28" fill="#fff" text-anchor="middle">${label}</text></svg>`;
    return new Blob([svg], { type: "image/svg+xml" });
  }

  async uploadFile(
    botAlias: string,
    file: File,
    onProgress?: (progress: FileUploadProgress) => void,
    signal?: AbortSignal,
    parentPath?: string,
  ): Promise<void> {
    signal?.throwIfAborted();
    emitMockUploadProgress(file, onProgress);
  }

  async downloadFile(
    botAlias: string,
    filename: string,
    signal?: AbortSignal,
    options: FileReadOptions = {},
  ): Promise<void> {
    signal?.throwIfAborted();
    this.getFileDirectory(botAlias, options);
  }

  async resetSession(botAlias: string): Promise<void> {
    return;
  }

  async killTask(botAlias: string, options: AgentScopedOptions = {}) {
    const run = this.chatRuns.get(botAlias)?.get(this.chatRunKey(options.agentId));
    run?.abort();
    return { killed: !!run, message: run ? "已请求停止" : "当前没有正在运行的任务" };
  }

  async restartService(): Promise<void> {
    return;
  }

  async rebuildFrontendAndRestart(): Promise<FrontendRebuildStatus> {
    return { status: "running", startedAt: new Date().toISOString(), finishedAt: "", error: "", restartRequested: false };
  }

  async getFrontendRebuildStatus(): Promise<FrontendRebuildStatus> {
    const now = new Date().toISOString();
    return { status: "succeeded", startedAt: now, finishedAt: now, error: "", restartRequested: true };
  }

  async getCliErrorStats(filters: CliErrorStatsFilters = {}): Promise<CliErrorStatsResult> {
    const items = this.cliErrorStats.items.filter((item) => {
      if (filters.alias && item.botAlias !== filters.alias) return false;
      if (filters.cliType && item.cliType !== filters.cliType) return false;
      if (filters.category && item.category !== filters.category) return false;
      return true;
    });
    const byCliType: Record<string, number> = {};
    const byBot: Record<string, number> = {};
    const byCategory: Record<string, number> = {};
    items.forEach((item) => {
      byCliType[item.cliType] = (byCliType[item.cliType] || 0) + 1;
      byBot[item.botAlias] = (byBot[item.botAlias] || 0) + 1;
      byCategory[item.category] = (byCategory[item.category] || 0) + 1;
    });
    return {
      summary: {
        total: items.length,
        byCliType,
        byBot,
        byCategory,
        latestAt: items[0]?.startedAt || "",
      },
      topErrors: this.cliErrorStats.topErrors.filter((item) => !filters.category || item.category === filters.category),
      items: items.slice(0, filters.limit || 200),
    };
  }

  async getTranslationErrorStats(filters: { hours?: number; limit?: number } = {}): Promise<TranslationErrorStatsResult> {
    const items = this.translationErrorItems;
    const count = (key: (item: TranslationErrorStatsItem) => string) => items.reduce<Record<string, number>>((acc, item) => {
      acc[key(item)] = (acc[key(item)] || 0) + 1;
      return acc;
    }, {});
    return {
      summary: {
        total: items.length,
        byError: count((item) => item.errorCode),
        byDirection: count((item) => item.direction),
        byBot: count((item) => item.botAlias),
        latestAt: items[0]?.occurredAt || "",
      },
      items: items.slice(0, filters.limit || 200).map((item) => ({ ...item })),
    };
  }

  async getCodexUsageConfig(): Promise<CodexUsageConfig> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权查看 Codex 额度", { status: 403, code: "forbidden" });
    }
    return cloneCodexUsageConfig(this.codexUsageConfig);
  }

  async updateCodexUsageConfig(input: { enabled: boolean }): Promise<CodexUsageConfig> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权修改 Codex 额度采集设置", { status: 403, code: "forbidden" });
    }
    this.codexUsageConfig = {
      ...this.codexUsageConfig,
      enabled: input.enabled,
    };
    this.codexUsageStats = {
      ...this.codexUsageStats,
      enabled: input.enabled,
    };
    return this.getCodexUsageConfig();
  }

  async getCodexUsageStats(query: CodexUsageStatsQuery = {}): Promise<CodexUsageStats> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权查看 Codex 额度", { status: 403, code: "forbidden" });
    }
    const result = cloneCodexUsageStats(this.codexUsageStats);
    result.enabled = this.codexUsageConfig.enabled;
    result.range = {
      startDate: query.startDate || result.range.startDate,
      endDate: query.endDate || result.range.endDate,
    };
    if (query.startDate || query.endDate) {
      const inRange = (date: string) => (
        (!query.startDate || date >= query.startDate)
        && (!query.endDate || date <= query.endDate)
      );
      result.rateLimitSamples = result.rateLimitSamples.filter((sample) => inRange(sample.sampledAt.slice(0, 10)));
    }
    return result;
  }

  async getClaudeUsageConfig(): Promise<ClaudeUsageConfig> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权查看 Claude 额度", { status: 403, code: "forbidden" });
    }
    return cloneCodexUsageConfig(this.claudeUsageConfig);
  }

  async updateClaudeUsageConfig(input: { enabled: boolean }): Promise<ClaudeUsageConfig> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权修改 Claude 额度采集设置", { status: 403, code: "forbidden" });
    }
    this.claudeUsageConfig = {
      ...this.claudeUsageConfig,
      enabled: input.enabled,
    };
    this.claudeUsageStats = {
      ...this.claudeUsageStats,
      enabled: input.enabled,
    };
    return this.getClaudeUsageConfig();
  }

  async getClaudeUsageStats(query: ClaudeUsageStatsQuery = {}): Promise<ClaudeUsageStats> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权查看 Claude 额度", { status: 403, code: "forbidden" });
    }
    const result = cloneCodexUsageStats(this.claudeUsageStats);
    result.enabled = this.claudeUsageConfig.enabled;
    result.range = {
      startDate: query.startDate || result.range.startDate,
      endDate: query.endDate || result.range.endDate,
    };
    if (query.startDate || query.endDate) {
      const inRange = (date: string) => (
        (!query.startDate || date >= query.startDate)
        && (!query.endDate || date <= query.endDate)
      );
      result.rateLimitSamples = result.rateLimitSamples.filter((sample) => inRange(sample.sampledAt.slice(0, 10)));
    }
    return result;
  }

  async exportUsageSamples(range: CodexUsageStatsRange): Promise<UsageSamplesExportResult> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权导出额度样本", { status: 403, code: "forbidden" });
    }
    const samples = [...this.codexUsageStats.rateLimitSamples, ...this.claudeUsageStats.rateLimitSamples];
    return {
      filename: "orbit-quota-samples-mock.json",
      sampleCount: samples.filter(({ sampledAt }) => {
        const day = sampledAt.slice(0, 10);
        return day >= range.startDate && day <= range.endDate;
      }).length,
    };
  }

  async importUsageSamples(file: File): Promise<UsageSamplesImportResult> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权导入额度样本", { status: 403, code: "forbidden" });
    }
    let parsed: unknown;
    try {
      parsed = JSON.parse(await file.text());
    } catch {
      throw new WebApiClientError("导入文件不是合法 JSON", { status: 400, code: "invalid_json" });
    }
    const payload = parsed as { format?: unknown; samples?: unknown } | null;
    if (!payload || payload.format !== "orbit-quota-samples" || !Array.isArray(payload.samples)) {
      throw new WebApiClientError("不是 Orbit 额度样本导出文件", { status: 400, code: "invalid_usage_samples" });
    }
    const insertedByProvider = { codex: 0, claude: 0 };
    for (const sample of payload.samples as { provider?: unknown }[]) {
      if (sample?.provider === "codex" || sample?.provider === "claude") insertedByProvider[sample.provider] += 1;
    }
    const inserted = insertedByProvider.codex + insertedByProvider.claude;
    return {
      total: payload.samples.length,
      inserted,
      duplicates: 0,
      invalid: payload.samples.length - inserted,
      insertedByProvider,
    };
  }

  async deleteImportedUsageSamples(): Promise<{ deleted: number }> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权移除额度样本", { status: 403, code: "forbidden" });
    }
    return { deleted: 0 };
  }

  async getCostStatsConfig(): Promise<CostStatsConfig> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权查看费用统计", { status: 403, code: "forbidden" });
    }
    return structuredClone(this.costStatsConfig);
  }

  async updateCostStatsConfig(input: { provider: CostStatsProvider; enabled: boolean }): Promise<CostStatsConfig> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权修改费用统计设置", { status: 403, code: "forbidden" });
    }
    this.costStatsConfig = {
      ...this.costStatsConfig,
      enabled: { ...this.costStatsConfig.enabled, [input.provider]: input.enabled },
    };
    return this.getCostStatsConfig();
  }

  async getCostStats(query: CostStatsQuery = {}): Promise<CostStats> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权查看费用统计", { status: 403, code: "forbidden" });
    }
    return buildMockCostStats(query, this.costStatsConfig);
  }

  async getUpdateStatus(): Promise<AppUpdateStatus> {
    return { ...this.updateStatus };
  }

  private advanceUpdate(phase: NonNullable<AppUpdateStatus["job"]>["phase"]): AppUpdateStatus {
    const revision = this.updateStatus.revision + 1;
    const oldJob = this.updateStatus.job;
    this.updateStatus = {
      ...this.updateStatus,
      revision,
      job: {
        jobId: oldJob?.jobId || `mock-update-${revision}`,
        revision, phase,
        currentVersion: this.updateStatus.currentVersion,
        targetVersion: this.updateStatus.pendingUpdateVersion || this.updateStatus.latestVersion,
        packageKind: this.updateStatus.pendingUpdatePackageKind,
        packageSha256: "mock-sha256",
        progress: { phase, downloadedBytes: 1024, totalBytes: 1024, percent: 100, message: "准备完成" },
        error: "", launcher: this.updateStatus.launcher, backupDir: "", jobDir: "mock-update",
        preparationLog: "", runnerLog: "", result: null,
      },
    };
    return { ...this.updateStatus };
  }

  async getCurrentUpdateJob(): Promise<AppUpdateStatus> {
    if (this.updateStatus.job?.phase === "waiting_restart") return this.advanceUpdate("awaiting_health");
    if (this.updateStatus.job?.phase === "awaiting_health") {
      this.updateStatus.currentVersion = this.updateStatus.job.targetVersion;
      return this.advanceUpdate("succeeded");
    }
    return this.getUpdateStatus();
  }

  private requireUpdateJob(jobId: string, revision: number) {
    if (this.updateStatus.job?.jobId !== jobId || this.updateStatus.job.revision !== revision) {
      throw new WebApiClientError("升级任务已变化，请刷新后重试", { status: 409 });
    }
  }

  async applyUpdateJob(jobId: string, revision: number): Promise<AppUpdateStatus> {
    this.requireUpdateJob(jobId, revision);
    return this.advanceUpdate("waiting_restart");
  }

  async cancelUpdateJob(jobId: string, revision: number): Promise<AppUpdateStatus> {
    this.requireUpdateJob(jobId, revision);
    return this.advanceUpdate("cancelled");
  }

  async retryUpdateJob(jobId: string, revision: number): Promise<AppUpdateStatus> {
    this.requireUpdateJob(jobId, revision);
    return this.advanceUpdate("ready");
  }

  async uploadOfflineUpdate(file: File): Promise<AppUpdateStatus> {
    if (!/\.(zip|tar\.gz)$/i.test(file.name)) throw new Error("升级包格式不支持");
    return this.downloadUpdate();
  }

  async setUpdateEnabled(enabled: boolean): Promise<AppUpdateStatus> {
    this.updateStatus = {
      ...this.updateStatus,
      updateEnabled: enabled,
    };
    this.updateStatus.revision += 1;
    if (this.updateStatus.job) this.updateStatus.job = { ...this.updateStatus.job, revision: this.updateStatus.revision };
    return { ...this.updateStatus };
  }

  async checkForUpdate(): Promise<AppUpdateStatus> {
    this.updateStatus = {
      ...this.updateStatus,
      lastCheckedAt: "2026-04-15T10:00:00+08:00",
      lastCheck: { checkedAt: "2026-04-15T10:00:00+08:00", ok: true, cached: false, error: "" },
      latestVersion: APP_VERSION,
      updateAvailable: false,
      latestReleaseUrl: MOCK_RELEASE_URL,
      latestNotes: "Bugfixes",
      lastError: "",
    };
    return { ...this.updateStatus };
  }

  async downloadUpdate(): Promise<AppUpdateStatus> {
    const packageKind = this.updateStatus.currentPackageKind || "installer";
    const pendingUpdatePath = getMockUpdatePath(packageKind);
    const pendingUpdatePlatform = getMockUpdatePlatform(packageKind);
    this.updateStatus = {
      ...this.updateStatus,
      pendingUpdateVersion: this.updateStatus.latestVersion || APP_VERSION,
      pendingUpdatePath,
      pendingUpdateNotes: this.updateStatus.latestNotes || "Bugfixes",
      pendingUpdatePlatform,
      pendingUpdatePackageKind: packageKind,
      lastError: "",
    };
    return this.advanceUpdate("ready");
  }

  async downloadUpdateStream(onProgress: (event: AppUpdateDownloadProgress) => void): Promise<AppUpdateStatus> {
    onProgress({
      phase: "log",
      downloadedBytes: 0,
      message: "开始下载更新包",
    });
    await new Promise((resolve) => setTimeout(resolve, 40));
    onProgress({
      phase: "log",
      downloadedBytes: 1024,
      totalBytes: 1024,
      percent: 100,
      message: "下载完成",
    });
    return this.downloadUpdate();
  }

  async listOfflineUpdatePackages(): Promise<OfflineUpdatePackageList> {
    return {
      artifactsDir: this.offlineUpdatePackages.artifactsDir,
      items: this.offlineUpdatePackages.items.map((item) => ({ ...item })),
    };
  }

  async prepareOfflineUpdate(path: string, version = ""): Promise<AppUpdateStatus> {
    const normalizedPath = path.trim();
    if (!normalizedPath) {
      throw new WebApiClientError("离线包路径不能为空", { status: 400, code: "offline_package_path_required" });
    }
    const selected = this.offlineUpdatePackages.items.find((item) => item.path === normalizedPath);
    if (!selected) {
      throw new WebApiClientError("离线包不存在", { status: 404, code: "offline_package_not_found" });
    }
    if (!selected.valid) {
      throw new WebApiClientError(selected.error || "离线包校验失败", { status: 400, code: "offline_package_invalid" });
    }
    this.updateStatus = {
      ...this.updateStatus,
      pendingUpdateVersion: version || selected.version || this.updateStatus.latestVersion || APP_VERSION,
      pendingUpdatePath: selected.path,
      pendingUpdateNotes: `已选择离线包 ${selected.name}`,
      pendingUpdatePlatform: getMockUpdatePlatform(selected.packageKind),
      pendingUpdatePackageKind: selected.packageKind,
      lastError: "",
    };
    return this.advanceUpdate("ready");
  }

  async prepareOfflineUpdateStream(
    path: string,
    version: string | undefined,
    onProgress: (event: AppUpdateDownloadProgress) => void,
  ): Promise<AppUpdateStatus> {
    const normalizedPath = path.trim();
    const selected = this.offlineUpdatePackages.items.find((item) => item.path === normalizedPath);
    onProgress({ phase: "log", downloadedBytes: 0, message: `已选择包: ${normalizedPath}` });
    onProgress({ phase: "log", downloadedBytes: 0, message: "校验中" });
    await new Promise((resolve) => setTimeout(resolve, 40));
    if (!selected) {
      onProgress({ phase: "log", downloadedBytes: 0, message: "失败原因: 离线包不存在" });
      throw new WebApiClientError("离线包不存在", { status: 404, code: "offline_package_not_found" });
    }
    if (!selected.valid) {
      const reason = selected.error || "离线包校验失败";
      onProgress({ phase: "log", downloadedBytes: 0, message: `失败原因: ${reason}` });
      throw new WebApiClientError(reason, { status: 400, code: "offline_package_invalid" });
    }
    const status = await this.prepareOfflineUpdate(normalizedPath, version);
    onProgress({ phase: "log", downloadedBytes: 0, message: "已设置待应用" });
    return status;
  }

  async getGitOverview(botAlias: string): Promise<GitOverview> {
    const workingDir = this.workdirOverrides.get(botAlias) || this.getBotSummary(botAlias).workingDir;
    const overview = this.gitOverviews.get(botAlias);
    if (!overview) {
      return {
        repoFound: false,
        canInit: true,
        workingDir,
        repoPath: "",
        repoName: "",
        currentBranch: "",
        isClean: true,
        aheadCount: 0,
        behindCount: 0,
        changedFiles: [],
        changedFilesTruncated: false,
        changedFilesTotalEstimate: 0,
        statusTruncated: false,
        untrackedFilesTruncated: false,
        countLowerBound: 0,
        countExact: true,
        truncationReason: "",
        recentCommits: [],
      };
    }
    return {
      ...overview,
      workingDir,
      repoPath: overview.repoPath || workingDir,
    };
  }

  async getGitCapabilities(_botAlias: string): Promise<GitCapabilities> {
    return {
      capabilities: Object.fromEntries(GIT_CAPABILITY_NAMES.map((name) => [name, {
        available: true,
        reason: "",
        requiresConfirmation: ["discard", "branch_mutation", "stash", "stash_create", "pull", "merge", "push", "publish"].includes(name),
      }])) as GitCapabilities["capabilities"],
    };
  }

  async getGitTreeStatus(botAlias: string): Promise<GitTreeStatus> {
    const overview = await this.getGitOverview(botAlias);
    const items: GitTreeStatus["items"] = {};

    for (const item of overview.changedFiles) {
      items[item.path] = item.untracked || item.status.startsWith("A")
        ? "added"
        : "modified";
    }

    for (const path of MOCK_GIT_IGNORED_ITEMS[botAlias] || []) {
      items[path] = "ignored";
    }

    return {
      repoFound: overview.repoFound,
      workingDir: overview.workingDir,
      repoPath: overview.repoPath,
      items,
    };
  }

  async getGitCommitGraph(botAlias: string, options: GitCommitGraphOptions = {}): Promise<GitCommitGraphPayload> {
    const overview = await this.getGitOverview(botAlias);
    const scope = options.scope || "all";
    if (!overview.repoFound) {
      return {
        repoFound: false,
        scope,
        nodes: [],
        hasMore: false,
        nextCursor: "",
      };
    }

    const allNodes = [
      {
        hash: "f03a9c6d1e2b4a7890f1234567890abcdef0001",
        shortHash: "f03a9c6",
        parents: ["c9d8e7f6a5b4c321001122334455667788990000", "91a7b6c5d4e3f2011223344556677889900aabb"],
        authorName: "Web Bot",
        authoredAt: "2026-05-28T09:18:00+08:00",
        subject: "merge: sync release graph",
        message: "merge: sync release graph\n\nMerge release graph updates into main.",
        refs: [
          { name: "HEAD", kind: "head" as const, current: true },
          { name: overview.currentBranch || "main", kind: "local_branch" as const, current: true },
          { name: "origin/main", kind: "remote_branch" as const, current: false },
        ],
        graph: { column: 0, width: 3, edges: [{ from: 0, to: 0 }, { from: 1, to: 0 }] },
        canReset: true,
      },
      {
        hash: "c9d8e7f6a5b4c321001122334455667788990000",
        shortHash: "c9d8e7f",
        parents: ["847b894000000000000000000000000000000000"],
        authorName: "Web Bot",
        authoredAt: "2026-05-27T21:40:00+08:00",
        subject: "feat: add git version tree",
        message: "feat: add git version tree\n\nRender refs, lanes, and reset actions.",
        refs: [
          { name: "feature/git-panel", kind: "local_branch" as const, current: false },
          { name: "v0.9.0", kind: "tag" as const, current: false },
        ],
        graph: { column: 0, width: 2, edges: [{ from: 0, to: 0 }] },
        canReset: true,
      },
      {
        hash: "91a7b6c5d4e3f2011223344556677889900aabb",
        shortHash: "91a7b6c",
        parents: ["847b894000000000000000000000000000000000"],
        authorName: "Reviewer",
        authoredAt: "2026-05-27T18:12:00+08:00",
        subject: "fix: keep graph lanes stable",
        message: "fix: keep graph lanes stable\n\nAvoid jitter when branches merge.",
        refs: [
          { name: "origin/release", kind: "remote_branch" as const, current: false },
        ],
        graph: { column: 1, width: 2, edges: [{ from: 1, to: 0 }] },
        canReset: true,
      },
      {
        hash: "847b894000000000000000000000000000000000",
        shortHash: "847b894",
        parents: [],
        authorName: "Web Bot",
        authoredAt: "2026-04-08T03:00:00+08:00",
        subject: "feat: 实现完整的Web前端与后端集成",
        message: "feat: 实现完整的Web前端与后端集成",
        refs: [],
        graph: { column: 0, width: 1, edges: [] },
        canReset: true,
      },
    ];
    const scopedNodes = scope === "current"
      ? allNodes.filter((node) => node.hash !== "91a7b6c5d4e3f2011223344556677889900aabb")
      : allNodes;
    const offset = Number(options.cursor || 0) || 0;
    const limit = Math.max(1, Math.min(Number(options.limit || 100), 300));
    const nodes = scopedNodes.slice(offset, offset + limit);
    const nextOffset = offset + nodes.length;
    return {
      repoFound: true,
      scope,
      nodes,
      hasMore: nextOffset < scopedNodes.length,
      nextCursor: nextOffset < scopedNodes.length ? String(nextOffset) : "",
    };
  }

  async initGitRepository(botAlias: string): Promise<GitOverview> {
    const workingDir = this.workdirOverrides.get(botAlias) || this.getBotSummary(botAlias).workingDir;
    const next: GitOverview = {
      repoFound: true,
      canInit: false,
      workingDir,
      repoPath: workingDir,
      repoName: workingDir.split(/[\\/]+/).filter(Boolean).pop() || "repo",
      currentBranch: "main",
      isClean: true,
      aheadCount: 0,
      behindCount: 0,
      changedFiles: [],
      changedFilesTruncated: false,
      changedFilesTotalEstimate: 0,
      statusTruncated: false,
      untrackedFilesTruncated: false,
      countLowerBound: 0,
      countExact: true,
      truncationReason: "",
      recentCommits: [],
    };
    this.gitOverviews.set(botAlias, next);
    return next;
  }

  async getGitDiff(_botAlias: string, path: string, staged = false): Promise<GitDiffPayload> {
    return {
      path,
      staged,
      diff: `diff --git a/${path} b/${path}\n@@ -1 +1 @@\n-old line\n+new line`,
      truncated: false,
    };
  }

  private async actionWithOverview(botAlias: string, message: string, mutator?: (overview: GitOverview) => GitOverview): Promise<GitActionResult> {
    const current = await this.getGitOverview(botAlias);
    const next = mutator ? mutator(current) : current;
    this.gitOverviews.set(botAlias, next);
    return {
      message,
      overview: next,
    };
  }

  private setGitSmartCommitJob(job: GitSmartCommitJob) {
    this.gitSmartCommitJobs.set(job.jobId, job);
    this.gitSmartCommitActiveJobs.set(job.alias, job.jobId);
    if (job.overview) {
      this.gitOverviews.set(job.alias, job.overview);
    }
  }

  private cloneGitSmartCommitJob(job: GitSmartCommitJob | null | undefined): GitSmartCommitJob | null {
    if (!job) {
      return null;
    }
    return {
      ...job,
      overview: job.overview ? {
        ...job.overview,
        changedFiles: job.overview.changedFiles.map((item) => ({ ...item })),
        recentCommits: job.overview.recentCommits.map((item) => ({ ...item })),
      } : null,
    };
  }

  async stageGitPaths(botAlias: string, paths: string[]): Promise<GitActionResult> {
    return this.actionWithOverview(botAlias, "已暂存所选文件", (overview) => ({
      ...overview,
      changedFiles: overview.changedFiles.map((item) =>
        paths.includes(item.path)
          ? { ...item, staged: true, untracked: false, status: item.unstaged ? "MM" : "M " }
          : item,
      ),
      isClean: false,
    }));
  }

  async unstageGitPaths(botAlias: string, paths: string[]): Promise<GitActionResult> {
    return this.actionWithOverview(botAlias, "已取消暂存所选文件", (overview) => ({
      ...overview,
      changedFiles: overview.changedFiles.map((item) =>
        paths.includes(item.path)
          ? { ...item, staged: false, status: item.untracked ? "??" : " M" }
          : item,
      ),
    }));
  }

  async discardGitPaths(botAlias: string, paths: string[]): Promise<GitActionResult> {
    return this.actionWithOverview(botAlias, "已丢弃所选文件改动", (overview) => {
      const changedFiles = overview.changedFiles.filter((item) => !paths.includes(item.path));
      return {
        ...overview,
        changedFiles,
        isClean: changedFiles.length === 0,
      };
    });
  }

  async discardAllGitChanges(botAlias: string): Promise<GitActionResult> {
    return this.actionWithOverview(botAlias, "已丢弃全部改动", (overview) => ({
      ...overview,
      isClean: true,
      changedFiles: [],
    }));
  }

  async commitGitChanges(botAlias: string, message: string): Promise<GitActionResult> {
    const subject = (message || "").trim() || "mock commit";
    return this.actionWithOverview(botAlias, "已创建提交", (overview) => ({
      ...overview,
      isClean: true,
      changedFiles: [],
      recentCommits: [
        {
          hash: `${Date.now()}`,
          shortHash: `${Date.now()}`.slice(-7),
          authorName: "Web Bot",
          authoredAt: new Date().toISOString(),
          subject,
        },
        ...overview.recentCommits,
      ],
    }));
  }

  async fetchGitRemote(botAlias: string): Promise<GitActionResult> {
    return this.actionWithOverview(botAlias, "已抓取远端更新");
  }

  async pullGitRemote(botAlias: string): Promise<GitActionResult> {
    return this.actionWithOverview(botAlias, "已拉取远端更新");
  }

  async mergeGitRemote(botAlias: string): Promise<GitActionResult> {
    return this.actionWithOverview(botAlias, "已合并远端更新");
  }

  async pushGitRemote(botAlias: string): Promise<GitActionResult> {
    return this.actionWithOverview(botAlias, "已推送本地提交");
  }

  // Mock operations finish before the start call returns.
  async startGitOperation(botAlias: string, kind: GitOperationKind, options: { message?: string } = {}): Promise<GitOperationJob> {
    const startedAt = Date.now();
    const job: GitOperationJob = {
      operationId: `git-op-${this.gitOperationSeq++}`,
      alias: botAlias,
      kind,
      status: "succeeded",
      startedAt,
      finishedAt: startedAt,
      notice: "",
      commitMessage: "",
      overview: null,
      error: null,
    };
    try {
      if (kind === "commit_message") {
        job.commitMessage = (await this.generateGitCommitMessage(botAlias)).message;
        job.notice = "已生成提交说明";
      } else {
        const actions: Record<Exclude<GitOperationKind, "commit_message">, () => Promise<GitActionResult>> = {
          fetch: () => this.fetchGitRemote(botAlias),
          pull: () => this.pullGitRemote(botAlias),
          merge: () => this.mergeGitRemote(botAlias),
          push: () => this.pushGitRemote(botAlias),
          commit: () => this.commitGitChanges(botAlias, options.message || ""),
        };
        const result = await actions[kind]();
        job.notice = result.message;
        job.overview = result.overview;
      }
    } catch (error) {
      job.status = "failed";
      job.error = {
        status: error instanceof WebApiClientError ? error.status || 0 : 0,
        code: error instanceof WebApiClientError ? error.code || "" : "",
        message: error instanceof Error ? error.message : "Git 操作失败",
        data: error instanceof WebApiClientError ? error.data ?? null : null,
      };
    }
    this.gitOperations.set(botAlias, job);
    return { ...job };
  }

  async getGitOperation(botAlias: string, operationId: string): Promise<GitOperationJob> {
    const job = this.gitOperations.get(botAlias);
    if (!job || job.operationId !== operationId) {
      throw new WebApiClientError("未找到 Git 操作", { status: 404, code: "git_operation_not_found" });
    }
    return { ...job };
  }

  async getActiveGitOperation(botAlias: string): Promise<GitOperationJob | null> {
    const job = this.gitOperations.get(botAlias);
    return job ? { ...job } : null;
  }

  private async mockGitRemoteList(botAlias: string): Promise<GitRemoteList> {
    const existing = this.gitRemoteLists.get(botAlias);
    if (existing) {
      return existing;
    }
    const overview = await this.getGitOverview(botAlias);
    const list: GitRemoteList = {
      repoFound: overview.repoFound,
      workingDir: overview.workingDir,
      repoPath: overview.repoPath,
      currentBranch: overview.currentBranch,
      upstream: "",
      hasCommits: overview.repoFound,
      remotes: [],
      githubAccountAuth: true,
    };
    this.gitRemoteLists.set(botAlias, list);
    return list;
  }

  private mockRemoteEntry(name: string, url: string): GitRemoteList["remotes"][number] {
    const match = url.match(/github\.com[/:]([^/]+)\/(.+?)(?:\.git)?$/i);
    return {
      name,
      fetchUrl: url,
      pushUrl: url,
      protocol: url.startsWith("https://") ? "https" : url.startsWith("http://") ? "http" : "ssh",
      hasEmbeddedCredentials: false,
      github: match
        ? { owner: match[1], repo: match[2], fullName: `${match[1]}/${match[2]}`, htmlUrl: `https://github.com/${match[1]}/${match[2]}`, protocol: url.startsWith("https://") ? "https" : "ssh" }
        : null,
    };
  }

  async listGitRemotes(botAlias: string): Promise<GitRemoteList> {
    const list = await this.mockGitRemoteList(botAlias);
    return { ...list, remotes: list.remotes.map((item) => ({ ...item })) };
  }

  async cloneGitRepository(botAlias: string, name: string, url: string): Promise<GitActionResult> {
    const list = await this.mockGitRemoteList(botAlias);
    const overview = await this.getGitOverview(botAlias);
    const nextOverview: GitOverview = {
      ...overview,
      repoFound: true,
      canInit: false,
      repoPath: overview.workingDir,
      repoName: overview.workingDir.split(/[\\/]+/).filter(Boolean).pop() || "repo",
      currentBranch: "main",
    };
    list.repoFound = true;
    list.repoPath = nextOverview.repoPath;
    list.currentBranch = nextOverview.currentBranch;
    list.hasCommits = true;
    list.remotes = [this.mockRemoteEntry(name, url)];
    list.upstream = `${name}/main`;
    this.gitRemoteLists.set(botAlias, list);
    this.gitOverviews.set(botAlias, nextOverview);
    return { message: "已绑定远端并拉取仓库", overview: nextOverview };
  }

  async addGitRemote(botAlias: string, name: string, url: string): Promise<GitRemoteList> {
    const list = await this.mockGitRemoteList(botAlias);
    if (list.remotes.some((item) => item.name === name)) {
      throw new WebApiClientError(`远端 ${name} 已存在`, { status: 409, code: "git_remote_exists" });
    }
    list.remotes = [...list.remotes, this.mockRemoteEntry(name, url)];
    return this.listGitRemotes(botAlias);
  }

  async updateGitRemote(botAlias: string, name: string, url: string): Promise<GitRemoteList> {
    const list = await this.mockGitRemoteList(botAlias);
    list.remotes = list.remotes.map((item) => (item.name === name ? this.mockRemoteEntry(name, url) : item));
    return this.listGitRemotes(botAlias);
  }

  async removeGitRemote(botAlias: string, name: string): Promise<GitRemoteList> {
    const list = await this.mockGitRemoteList(botAlias);
    list.remotes = list.remotes.filter((item) => item.name !== name);
    if (list.upstream.startsWith(`${name}/`)) {
      list.upstream = "";
    }
    return this.listGitRemotes(botAlias);
  }

  async publishGitBranch(botAlias: string, remote: string): Promise<GitActionResult> {
    const list = await this.mockGitRemoteList(botAlias);
    list.upstream = `${remote}/${list.currentBranch || "main"}`;
    return this.actionWithOverview(botAlias, "已发布当前分支并设置 upstream", (overview) => ({ ...overview, aheadCount: 0 }));
  }

  async getGitHubAccount(): Promise<GitHubAccountStatus> {
    return { ...this.githubAccount, scopes: [...this.githubAccount.scopes] };
  }

  private connectMockGitHub(authMethod: GitHubAccountStatus["authMethod"]): GitHubAccountStatus {
    this.githubAccount = {
      ...this.githubAccount,
      connected: true,
      login: "orbit-demo",
      name: "Orbit Demo",
      htmlUrl: "https://github.com/orbit-demo",
      authMethod,
      tokenKind: authMethod === "device" ? "oauth" : "classic",
      scopes: ["repo", "read:org"],
      connectedAt: new Date().toISOString(),
    };
    return this.getGitHubAccountSnapshot();
  }

  private getGitHubAccountSnapshot(): GitHubAccountStatus {
    return { ...this.githubAccount, scopes: [...this.githubAccount.scopes] };
  }

  async connectGitHubWithToken(token: string): Promise<GitHubAccountStatus> {
    if (token.trim().length < 20) {
      throw new WebApiClientError("GitHub 令牌格式不正确", { status: 400, code: "invalid_github_token" });
    }
    return this.connectMockGitHub("token");
  }

  async startGitHubDeviceLogin(): Promise<GitHubDeviceFlow> {
    const flowId = `mock-flow-${this.githubDevicePolls.size + 1}`;
    this.githubDevicePolls.set(flowId, 0);
    return { flowId, userCode: "ORBT-2026", verificationUri: "https://github.com/login/device", expiresIn: 900, interval: 1 };
  }

  async pollGitHubDeviceLogin(flowId: string): Promise<GitHubDevicePollResult> {
    const polls = (this.githubDevicePolls.get(flowId) || 0) + 1;
    this.githubDevicePolls.set(flowId, polls);
    if (polls < 2) {
      return { status: "pending", interval: 1, expiresIn: 900, account: null };
    }
    this.githubDevicePolls.delete(flowId);
    return { status: "connected", interval: 1, expiresIn: 0, account: this.connectMockGitHub("device") };
  }

  async disconnectGitHub(): Promise<GitHubAccountStatus> {
    this.githubAccount = { ...this.githubAccount, connected: false, login: "", name: "", htmlUrl: "", authMethod: "", tokenKind: "", scopes: [], connectedAt: "" };
    return this.getGitHubAccountSnapshot();
  }

  private requireMockGitHub() {
    if (!this.githubAccount.connected) {
      throw new WebApiClientError("请先连接 GitHub 账号", { status: 409, code: "github_not_connected" });
    }
  }

  async listGitHubOwners(): Promise<GitHubOwner[]> {
    this.requireMockGitHub();
    return [
      { login: this.githubAccount.login, type: "user", avatarUrl: "" },
      { login: "orbit-labs", type: "org", avatarUrl: "" },
    ];
  }

  async listGitHubRepositories(page = 1): Promise<GitHubRepositoryPage> {
    this.requireMockGitHub();
    return { items: page === 1 ? this.githubRepositories.map((item) => ({ ...item })) : [], page, hasMore: false };
  }

  async createGitHubRepository(input: GitHubCreateRepositoryInput): Promise<GitHubRepository> {
    this.requireMockGitHub();
    const owner = input.owner || this.githubAccount.login;
    if (this.githubRepositories.some((item) => item.fullName === `${owner}/${input.name}`)) {
      throw new WebApiClientError("该所有者下已存在同名仓库", { status: 409, code: "github_repo_exists" });
    }
    const repository: GitHubRepository = {
      id: this.githubRepositories.length + 1,
      name: input.name,
      fullName: `${owner}/${input.name}`,
      owner,
      private: input.private,
      archived: false,
      description: input.description,
      htmlUrl: `https://github.com/${owner}/${input.name}`,
      cloneUrl: `https://github.com/${owner}/${input.name}.git`,
      sshUrl: `git@github.com:${owner}/${input.name}.git`,
      defaultBranch: "",
      pushedAt: new Date().toISOString(),
      canPush: true,
    };
    this.githubRepositories = [repository, ...this.githubRepositories];
    return { ...repository };
  }

  async stashGitChanges(botAlias: string): Promise<GitActionResult> {
    return this.actionWithOverview(botAlias, "已暂存当前工作区", (overview) => ({
      ...overview,
      isClean: true,
      changedFiles: [],
    }));
  }

  async popGitStash(botAlias: string): Promise<GitActionResult> {
    return this.actionWithOverview(botAlias, "已恢复最近一次暂存", (overview) => ({
      ...overview,
      isClean: false,
      changedFiles: [
        {
          ...MOCK_GIT_FILE_STATS,
          path: "restored.txt",
          status: " M",
          staged: false,
          unstaged: true,
          untracked: false,
          additions: 3,
          deletions: 1,
          unstagedAdditions: 3,
          unstagedDeletions: 1,
        },
      ],
    }));
  }

  private async getGitBranchListState(botAlias: string): Promise<GitBranchList> {
    const cached = this.gitBranches.get(botAlias);
    if (cached) {
      return cached;
    }
    const overview = await this.getGitOverview(botAlias);
    const currentBranch = overview.currentBranch || "main";
    const branches: GitBranchList = {
      currentBranch,
      branches: [
        {
          name: currentBranch,
          current: true,
          upstream: "origin/main",
          shortHash: overview.recentCommits[0]?.shortHash || "abc1234",
          subject: overview.recentCommits[0]?.subject || "feat: initial commit",
        },
        {
          name: "feature/git-panel",
          current: false,
          upstream: "",
          shortHash: "def5678",
          subject: "wip: git panel",
        },
      ],
    };
    this.gitBranches.set(botAlias, branches);
    return branches;
  }

  async listGitBranches(botAlias: string): Promise<GitBranchList> {
    return this.getGitBranchListState(botAlias);
  }

  async createGitBranch(botAlias: string, name: string, startPoint = ""): Promise<GitBranchList> {
    const current = await this.getGitBranchListState(botAlias);
    const overview = await this.getGitOverview(botAlias);
    const sourceCommit = overview.recentCommits.find((item) => item.hash === startPoint || item.shortHash === startPoint);
    const next = {
      currentBranch: current.currentBranch,
      branches: [
        ...current.branches.filter((item) => item.name !== name),
        {
          name,
          current: false,
          upstream: "",
          shortHash: sourceCommit?.shortHash || overview.recentCommits[0]?.shortHash || "abc1234",
          subject: sourceCommit?.subject || overview.recentCommits[0]?.subject || "created from current branch",
        },
      ],
    };
    this.gitBranches.set(botAlias, next);
    return next;
  }

  async switchGitBranch(botAlias: string, name: string): Promise<GitBranchList> {
    const current = await this.getGitBranchListState(botAlias);
    const overview = await this.getGitOverview(botAlias);
    this.gitOverviews.set(botAlias, { ...overview, currentBranch: name });
    const knownBranches = current.branches.some((item) => item.name === name)
      ? current.branches
      : [...current.branches, { name, current: false, upstream: "", shortHash: "abc1234", subject: "" }];
    const next = {
      currentBranch: name,
      branches: knownBranches.map((item) => ({ ...item, current: item.name === name })),
    };
    this.gitBranches.set(botAlias, next);
    return next;
  }

  async resetGitBranch(botAlias: string, commit: string, mode: GitResetMode): Promise<GitBranchResetResult> {
    const overview = await this.getGitOverview(botAlias);
    const target = overview.recentCommits.find((item) => item.hash === commit || item.shortHash === commit);
    const fallbackCommit = target || {
      hash: commit,
      shortHash: commit.slice(0, 7),
      authorName: "Web Bot",
      authoredAt: new Date().toISOString(),
      subject: `reset --${mode}`,
      message: `reset --${mode}`,
    };
    const nextOverview = {
      ...overview,
      isClean: true,
      changedFiles: [],
      recentCommits: [
        fallbackCommit,
        ...overview.recentCommits.filter((item) => item.hash !== fallbackCommit.hash),
      ],
    };
    this.gitOverviews.set(botAlias, nextOverview);
    const current = await this.getGitBranchListState(botAlias);
    const nextBranches = {
      currentBranch: current.currentBranch,
      branches: current.branches.map((item) => item.current
        ? { ...item, shortHash: fallbackCommit.shortHash, subject: fallbackCommit.subject }
        : item),
    };
    this.gitBranches.set(botAlias, nextBranches);
    return {
      message: "分支已重置",
      overview: nextOverview,
      branches: nextBranches.branches,
      currentBranch: nextBranches.currentBranch,
      headCommit: fallbackCommit.hash,
    };
  }

  async listGitStashes(botAlias: string): Promise<GitStashList> {
    return this.gitStashes.get(botAlias) || { items: [] };
  }

  async applyGitStash(botAlias: string, ref: string): Promise<GitActionResult> {
    const result = await this.actionWithOverview(botAlias, "已应用 stash", (overview) => ({
      ...overview,
      isClean: false,
      changedFiles: [{
        ...MOCK_GIT_FILE_STATS,
        path: "restored.txt",
        status: " M",
        staged: false,
        unstaged: true,
        untracked: false,
        additions: 3,
        deletions: 1,
        unstagedAdditions: 3,
        unstagedDeletions: 1,
      }],
    }));
    this.gitStashes.set(botAlias, {
      items: (this.gitStashes.get(botAlias)?.items || []).filter((item) => item.ref !== ref),
    });
    return result;
  }

  async dropGitStash(botAlias: string, ref: string): Promise<GitActionResult> {
    this.gitStashes.set(botAlias, {
      items: (this.gitStashes.get(botAlias)?.items || []).filter((item) => item.ref !== ref),
    });
    return this.actionWithOverview(botAlias, "已删除 stash");
  }

  async getGitIdentityConfig(botAlias: string): Promise<GitIdentityConfig> {
    const overview = await this.getGitOverview(botAlias);
    const cached = this.gitIdentityConfigs.get(botAlias);
    return cached
      ? { ...cached, repoFound: overview.repoFound, repoPath: overview.repoPath }
      : {
        repoFound: overview.repoFound,
        repoPath: overview.repoPath,
        global: { name: "", email: "" },
        local: { name: "", email: "" },
      };
  }

  async updateGitIdentityConfig(
    botAlias: string,
    input: { scope: GitIdentityScope; name: string; email: string },
  ): Promise<GitIdentityConfig> {
    const current = await this.getGitIdentityConfig(botAlias);
    const next = {
      ...current,
      [input.scope]: {
        name: input.name.trim(),
        email: input.email.trim(),
      },
    };
    this.gitIdentityConfigs.set(botAlias, next);
    return next;
  }

  async getGitCommitMessageConfig(botAlias: string): Promise<GitCommitMessageCliConfig> {
    this.getBotSummary(botAlias);
    const cached = this.gitCommitMessageConfig;
    if (cached) {
      return {
        ...cached,
        params: { ...cached.params },
        defaults: { ...cached.defaults },
        schema: { ...cached.schema },
      };
    }
    const bot = this.getBotSummary("main");
    return buildMockGitCommitMessageConfig(bot.cliType, bot.cliPath);
  }

  async updateGitCommitMessageConfig(
    botAlias: string,
    input: GitCommitMessageCliConfigUpdateInput,
  ): Promise<GitCommitMessageCliConfig> {
    if (input.cliType === "deepseek") {
      throw new WebApiClientError("DeepSeek Harness 暂不支持生成提交信息", { status: 400 });
    }
    const current = await this.getGitCommitMessageConfig(botAlias);
    const nextCliType = input.cliType || current.cliType;
    this.gitCommitParamsByCli[current.cliType] = { ...current.params };
    const base = buildMockGitCommitMessageConfig(nextCliType, input.cliPath || current.cliPath);
    const next: GitCommitMessageCliConfig = {
      ...base,
      method: input.method || current.method,
      cliPath: input.cliPath !== undefined ? input.cliPath.trim() || defaultCliPathForType(nextCliType) : base.cliPath,
      timeoutSeconds: input.timeoutSeconds !== undefined ? input.timeoutSeconds : current.timeoutSeconds,
      params: {
        ...base.params,
        ...this.gitCommitParamsByCli[nextCliType],
        ...(input.params || {}),
      },
    };
    this.gitCommitMessageConfig = next;
    this.gitCommitParamsByCli[nextCliType] = { ...next.params };
    return {
      ...next,
      params: { ...next.params },
      defaults: { ...next.defaults },
      schema: { ...next.schema },
    };
  }

  async resetGitCommitMessageConfig(botAlias: string): Promise<GitCommitMessageCliConfig> {
    this.getBotSummary(botAlias);
    const bot = this.getBotSummary("main");
    const next = buildMockGitCommitMessageConfig(bot.cliType, bot.cliPath);
    this.gitCommitMessageConfig = next;
    this.gitCommitParamsByCli = {};
    return {
      ...next,
      params: { ...next.params },
      defaults: { ...next.defaults },
      schema: { ...next.schema },
    };
  }

  async generateGitCommitMessage(botAlias: string): Promise<GitCommitMessageGenerateResult> {
    if ((await this.getGitCommitMessageConfig(botAlias)).cliType === "deepseek") {
      throw new WebApiClientError("DeepSeek Harness 暂不支持生成提交信息", { status: 400 });
    }
    const overview = await this.getGitOverview(botAlias);
    const firstChanged = overview.changedFiles[0]?.path || "repo";
    const scope = firstChanged.includes("/")
      ? firstChanged.split("/")[0]
      : firstChanged.replace(/\.[^.]+$/, "") || "repo";
    return {
      message: `feat(${scope}): update changed files`,
    };
  }

  async startGitSmartCommit(botAlias: string): Promise<GitSmartCommitJob> {
    if ((await this.getGitCommitMessageConfig(botAlias)).cliType === "deepseek") {
      throw new WebApiClientError("DeepSeek Harness 暂不支持生成提交信息", { status: 400 });
    }
    const current = this.gitSmartCommitActiveJobs.get(botAlias);
    if (current) {
      const existing = this.gitSmartCommitJobs.get(current);
      if (existing && (existing.status === "queued" || existing.status === "running")) {
        return this.cloneGitSmartCommitJob(existing) as GitSmartCommitJob;
      }
    }
    const overview = await this.getGitOverview(botAlias);
    const firstChanged = overview.changedFiles[0]?.path || "repo";
    const scope = firstChanged.includes("/")
      ? firstChanged.split("/")[0]
      : firstChanged.replace(/\.[^.]+$/, "") || "repo";
    const message = `feat(${scope}): update changed files`;
    const committedOverview: GitOverview = {
      ...overview,
      isClean: true,
      changedFiles: [],
      recentCommits: [
        {
          hash: `${Date.now()}`,
          shortHash: `${Date.now()}`.slice(-7),
          authorName: "Web Bot",
          authoredAt: new Date().toISOString(),
          subject: message,
          message,
        },
        ...overview.recentCommits,
      ],
    };
    const jobId = `git-smart-${this.gitSmartCommitJobSeq++}`;
    const job: GitSmartCommitJob = {
      jobId,
      alias: botAlias,
      userId: 1001,
      status: "running",
      phase: "generating",
      message: "",
      error: "",
      overview: null,
    };
    this.setGitSmartCommitJob(job);
    window.setTimeout(() => {
      this.setGitSmartCommitJob({
        ...job,
        status: "running",
        phase: "staging",
        message,
      });
    }, 50);
    window.setTimeout(() => {
      this.setGitSmartCommitJob({
        ...job,
        status: "running",
        phase: "committing",
        message,
      });
    }, 100);
    window.setTimeout(() => {
      this.setGitSmartCommitJob({
        ...job,
        status: "succeeded",
        phase: "done",
        message,
        overview: committedOverview,
      });
    }, 150);
    return this.cloneGitSmartCommitJob(job) as GitSmartCommitJob;
  }

  async getActiveGitSmartCommit(botAlias: string): Promise<GitSmartCommitJob | null> {
    return this.cloneGitSmartCommitJob(this.gitSmartCommitJobs.get(this.gitSmartCommitActiveJobs.get(botAlias) || ""));
  }

  async getGitSmartCommitJob(_botAlias: string, jobId: string): Promise<GitSmartCommitJob> {
    const job = this.gitSmartCommitJobs.get(jobId);
    if (!job) {
      throw new WebApiClientError("智能提交任务不存在", { status: 404, code: "git_smart_commit_not_found" });
    }
    return this.cloneGitSmartCommitJob(job) as GitSmartCommitJob;
  }

  async getLanChatConfig(): Promise<LanChatConfig> {
    return { ...this.lanChatConfig };
  }

  async updateLanChatConfig(input: LanChatConfigInput): Promise<LanChatConfig> {
    this.lanChatConfig = {
      ...this.lanChatConfig,
      ...(input.mode ? { mode: input.mode } : {}),
      ...(input.roomName !== undefined ? { roomName: input.roomName } : {}),
      ...(input.instanceName !== undefined ? { instanceName: input.instanceName } : {}),
      ...(input.hostUrl !== undefined ? { hostUrl: input.hostUrl } : {}),
      ...(input.roomKey !== undefined ? {
        roomKey: input.roomKey,
        roomKeyPreview: input.roomKey ? `tcbr...${input.roomKey.slice(-4)}` : "",
      } : {}),
      ...(input.lanOnly !== undefined ? { lanOnly: input.lanOnly } : {}),
      ...(input.autoConnect !== undefined ? { autoConnect: input.autoConnect } : {}),
    };
    const group = this.lanChatConversations.get("group:default");
    if (group) {
      this.lanChatConversations.set("group:default", {
        ...group,
        title: this.lanChatConfig.roomName,
        updatedAt: this.lanChatNow(),
      });
    }
    this.emitLanChatEvent({ type: "config_updated", config: { ...this.lanChatConfig } });
    this.emitLanChatEvent({ type: "presence_updated", status: this.buildLanChatStatus() });
    return { ...this.lanChatConfig };
  }

  async getLanChatStatus(): Promise<LanChatStatus> {
    return this.buildLanChatStatus();
  }

  async listLanChatConversations(): Promise<LanChatConversation[]> {
    return Array.from(this.lanChatConversations.values())
      .map((conversation) => this.lanChatConversationWithUnread(conversation))
      .sort((left, right) => right.updatedAt.localeCompare(left.updatedAt));
  }

  async listLanChatMessages(conversationId: string, afterSeq = 0, limit = 50): Promise<LanChatMessage[]> {
    return this.lanChatMessages
      .filter((message) => message.conversationId === conversationId && message.seq > afterSeq)
      .slice(-limit)
      .map((message) => this.cloneLanChatMessage(message));
  }

  async createLanChatPrivateConversation(targetRoomUserId: string): Promise<LanChatConversation> {
    const self = this.lanChatSelf();
    const target = this.lanChatUsers.find((user) => user.roomUserId === targetRoomUserId);
    if (!target) {
      throw new WebApiClientError("联机聊天用户不存在", { status: 404, code: "lan_chat_user_not_found" });
    }
    const conversationId = `dm:${targetRoomUserId}`;
    const current = this.lanChatConversations.get(conversationId);
    if (current) {
      return this.lanChatConversationWithUnread(current);
    }
    const conversation: LanChatConversation = {
      id: conversationId,
      kind: "dm",
      title: target.displayName,
      participantIds: [self.roomUserId, target.roomUserId],
      lastMessage: null,
      unreadCount: 0,
      updatedAt: this.lanChatNow(),
    };
    this.lanChatConversations.set(conversation.id, conversation);
    this.emitLanChatEvent({ type: "conversation_updated", conversation: this.cloneLanChatConversation(conversation) });
    return this.cloneLanChatConversation(conversation);
  }

  async sendLanChatMessage(conversationId: string, text: string): Promise<LanChatMessage> {
    const conversation = this.lanChatConversations.get(conversationId);
    if (!conversation) {
      throw new WebApiClientError("联机聊天会话不存在", { status: 404, code: "lan_chat_conversation_not_found" });
    }
    const message: LanChatMessage = {
      id: `msg_${this.lanChatMessages.length + 1}`,
      seq: this.lanChatMessages.length + 1,
      conversationId,
      kind: conversation.kind,
      sender: this.lanChatSelf(),
      text: text.trim(),
      createdAt: this.lanChatNow(),
    };
    this.lanChatMessages = [...this.lanChatMessages, message];
    const updatedConversation = {
      ...conversation,
      lastMessage: message,
      updatedAt: message.createdAt,
    };
    this.lanChatConversations.set(conversationId, updatedConversation);
    this.emitLanChatEvent({ type: "message_created", message: this.cloneLanChatMessage(message) });
    this.emitLanChatEvent({
      type: "conversation_updated",
      conversation: this.lanChatConversationWithUnread(updatedConversation),
    });
    return this.cloneLanChatMessage(message);
  }

  async markLanChatRead(conversationId: string, seq: number): Promise<void> {
    this.lanChatReadSeq.set(conversationId, Math.max(seq, this.lanChatReadSeq.get(conversationId) || 0));
    this.emitLanChatEvent({
      type: "read_updated",
      conversationId,
      lastReadSeq: this.lanChatReadSeq.get(conversationId) || 0,
    });
  }

  openLanChatSocket(onEvent: (event: LanChatEvent) => void): () => void {
    this.lanChatSocketListeners.add(onEvent);
    const timer = window.setTimeout(() => {
      onEvent({ type: "snapshot", status: this.buildLanChatStatus() });
    }, 0);
    return () => {
      window.clearTimeout(timer);
      this.lanChatSocketListeners.delete(onEvent);
    };
  }

  async updateBotCli(botAlias: string, cliType: string, cliPath: string): Promise<BotSummary> {
    const current = this.getBotSummary(botAlias);
    const next = {
      ...current,
      cliType: cliType as BotSummary["cliType"],
      cliPath: cliType === "deepseek"
        ? cliPath.trim() || "dsh"
        : cliType === "opencode"
          ? cliPath.trim() || "opencode"
          : cliPath.trim(),
    };
    this.bots.set(botAlias, next);
    return this.getBotSummary(botAlias);
  }

  async updateBotWorkdir(
    botAlias: string,
    workingDir: string,
    options: UpdateBotWorkdirOptions = {},
  ): Promise<BotSummary> {
    const current = this.getBotSummary(botAlias);
    const nextDir = workingDir.trim();
    const historyCount = this.ensureAgents(botAlias)
      .reduce((count, agent) => count + this.getAgentMessages(botAlias, agent.id).length, 0);
    if (!options.forceReset && historyCount > 0) {
      throw new WebApiClientError("切换工作目录会丢失当前会话，确认后重试", {
        status: 409,
        code: "workdir_change_requires_reset",
        data: {
          currentWorkingDir: current.workingDir,
          requestedWorkingDir: nextDir,
          historyCount,
          messageCount: historyCount,
        },
      });
    }
    this.workdirOverrides.set(botAlias, nextDir);
    this.currentPaths.set(botAlias, nextDir);
    this.bots.set(botAlias, {
      ...current,
      workingDir: nextDir,
    });
    return this.getBotSummary(botAlias);
  }

  async updateBotPromptPresets(botAlias: string, presets: PromptPreset[]): Promise<BotSummary> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权保存提示词预设", { status: 403, code: "forbidden" });
    }
    const current = this.getBotSummary(botAlias);
    this.bots.set(botAlias, {
      ...current,
      promptPresets: clonePromptPresets(presets),
    });
    return this.getBotSummary(botAlias);
  }

  async updateBotDisplayName(botAlias: string, displayName: string): Promise<BotSummary> {
    const current = this.getBotSummary(botAlias);
    const name = displayName.trim().replace(/\s+/g, " ");
    if (name.length > 64) {
      throw new WebApiClientError("名称最长 64 个字符", { status: 400, code: "invalid_bot_display_name" });
    }
    const rest = { ...current };
    delete rest.displayName;
    this.bots.set(botAlias, name ? { ...rest, displayName: name } : rest);
    return this.getBotSummary(botAlias);
  }

  async updateGlobalPromptPresets(presets: PromptPreset[]): Promise<PromptPreset[]> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权保存提示词预设", { status: 403, code: "forbidden" });
    }
    this.globalPromptPresets = clonePromptPresets(presets);
    return clonePromptPresets(this.globalPromptPresets);
  }

  async addBot(input: CreateBotInput): Promise<BotSummary> {
    const alias = input.alias.trim().toLowerCase();
    if (!alias) {
      throw new WebApiClientError("Bot 别名不能为空", { status: 400, code: "bot_alias_required" });
    }
    if (this.bots.has(alias)) {
      throw new WebApiClientError("Bot 已存在", { status: 409, code: "bot_already_exists" });
    }
    const accountId = this.currentAccountId();
    if (!this.isLocalAdminSession()) {
      const ownedBots = this.getOwnedBotsForAccount(accountId);
      const limit = this.adminUsers.get(accountId)?.botCreateLimit || MEMBER_BOT_LIMIT;
      if (ownedBots.length >= limit) {
        throw new WebApiClientError(`普通用户最多只能创建 ${limit} 个 Bot`, { status: 403, code: "bot_quota_exceeded" });
      }
    }
    const bot: BotSummary = {
      alias,
      ...(input.displayName?.trim() ? { displayName: input.displayName.trim() } : {}),
      cliType: input.cliType,
      cliPath: input.cliPath.trim() || defaultCliPathForType(input.cliType),
      status: "running",
      workingDir: input.workingDir?.trim() || "",
      ...(input.remoteWorkspace ? {
        remoteWorkspaceMcp: {
          state: "missing" as const,
          serverName: "tcb-remote",
          configPath: `${input.workingDir?.trim() || ""}\\.agents\\mcp_config.json`,
          scope: "workspace",
          allowedTools: ["exec", "read", "write", "edit", "list"],
          askPolicy: "ask",
        },
      } : {}),
      lastActiveText: "运行中",
      enabled: true,
      archived: false,
      isMain: false,
      serviceStatus: "online",
      activityStatus: "idle",
      busyAgentIds: [],
      busyAgentNames: [],
      busyAgentCount: 0,
      cluster: {
        ...DEFAULT_CLUSTER,
        modelTiers: { ...DEFAULT_CLUSTER.modelTiers },
        reasoningEfforts: { ...DEFAULT_CLUSTER.reasoningEfforts },
        tierConfigs: cloneClusterTierConfigs(),
      },
    };
    this.bots.set(alias, bot);
    const cliParams = buildMockCliParams(bot.cliType);
    cliParams.params = {
      ...cliParams.params,
      yolo: Boolean(input.bypassApprovalAndSandbox),
    };
    this.cliParamsByBot.set(alias, { [bot.cliType]: cloneCliParamsPayload(cliParams) });
    if (!this.isLocalAdminSession()) {
      this.botOwners.set(alias, accountId);
      this.setAllowedBotsForAccount(accountId, [...this.getAllowedBotsForAccount(accountId), alias]);
    }
    this.currentPaths.set(alias, bot.workingDir);
    this.workdirOverrides.set(alias, bot.workingDir);
    return this.getBotSummary(alias);
  }

  async renameBot(botAlias: string, newAlias: string): Promise<BotSummary> {
    const current = this.getBotSummary(botAlias);
    const alias = newAlias.trim().toLowerCase();
    if (!alias) {
      throw new WebApiClientError("Bot 别名不能为空", { status: 400, code: "bot_alias_required" });
    }
    if (alias !== botAlias && this.bots.has(alias)) {
      throw new WebApiClientError("Bot 已存在", { status: 409, code: "bot_already_exists" });
    }
    const cliParams = this.cliParamsByBot.get(botAlias);
    this.bots.delete(botAlias);
    this.bots.set(alias, {
      ...current,
      alias,
    });
    if (cliParams) {
      this.cliParamsByBot.delete(botAlias);
      this.cliParamsByBot.set(alias, cliParams);
    }
    if (this.botOwners.has(botAlias)) {
      const owner = this.botOwners.get(botAlias) || "";
      this.botOwners.delete(botAlias);
      this.botOwners.set(alias, owner);
    }
    for (const [accountId, user] of Array.from(this.adminUsers.entries())) {
      const nextAllowedBots = user.allowedBots.map((item) => (item === botAlias ? alias : item));
      if (nextAllowedBots.some((item, index) => nextAllowedBots.indexOf(item) !== index)) {
        this.setAllowedBotsForAccount(accountId, nextAllowedBots.filter((item, index) => nextAllowedBots.indexOf(item) === index));
      } else if (nextAllowedBots.join("\u0000") !== user.allowedBots.join("\u0000")) {
        this.setAllowedBotsForAccount(accountId, nextAllowedBots);
      }
    }
    this.moveKey(this.currentPaths, botAlias, alias);
    this.moveKey(this.workdirOverrides, botAlias, alias);
    this.moveKey(this.agentsByBot, botAlias, alias);
    this.moveAgentScopedKeys(this.conversationsByBot, botAlias, alias);
    this.moveAgentScopedKeys(this.activeConversationByBot, botAlias, alias);
    this.moveKey(this.gitOverviews, botAlias, alias);
    this.moveKey(this.gitIdentityConfigs, botAlias, alias);
    if (this.gitSmartCommitActiveJobs.has(botAlias)) {
      const activeJobId = this.gitSmartCommitActiveJobs.get(botAlias) || "";
      this.gitSmartCommitActiveJobs.delete(botAlias);
      this.gitSmartCommitActiveJobs.set(alias, activeJobId);
      const activeJob = this.gitSmartCommitJobs.get(activeJobId);
      if (activeJob) {
        this.gitSmartCommitJobs.set(activeJobId, { ...activeJob, alias });
      }
    }
    for (const [jobId, job] of Array.from(this.gitSmartCommitJobs.entries())) {
      if (job.alias === botAlias) {
        this.gitSmartCommitJobs.set(jobId, { ...job, alias });
      }
    }
    return this.getBotSummary(alias);
  }

  async removeBot(botAlias: string, options: RemoveBotOptions = {}): Promise<RemoveBotResult> {
    if (botAlias === "main") {
      return {
        removed: false,
        alias: botAlias,
        historyDeleted: false,
        historyDeletedCount: 0,
        favoriteDeletedCount: 0,
        workspacePath: "",
        workspaceDeleted: false,
        workspaceMissing: false,
        errors: [],
      };
    }
    const workspacePath = this.bots.get(botAlias)?.workingDir || "";
    this.bots.delete(botAlias);
    this.cliParamsByBot.delete(botAlias);
    this.botOwners.delete(botAlias);
    for (const accountId of Array.from(this.adminUsers.keys())) {
      const filtered = this.getAllowedBotsForAccount(accountId).filter((item) => item !== botAlias);
      this.setAllowedBotsForAccount(accountId, filtered);
    }
    this.currentPaths.delete(botAlias);
    this.workdirOverrides.delete(botAlias);
    this.gitOverviews.delete(botAlias);
    this.gitIdentityConfigs.delete(botAlias);
    this.gitSmartCommitActiveJobs.delete(botAlias);
    this.gitOperations.delete(botAlias);
    for (const [jobId, job] of Array.from(this.gitSmartCommitJobs.entries())) {
      if (job.alias === botAlias) {
        this.gitSmartCommitJobs.delete(jobId);
      }
    }
    return {
      removed: true,
      alias: botAlias,
      historyDeleted: Boolean(options.deleteHistory || options.deleteWorkspace),
      historyDeletedCount: options.deleteHistory || options.deleteWorkspace ? 1 : 0,
      favoriteDeletedCount: options.deleteHistory || options.deleteWorkspace ? 1 : 0,
      workspacePath: options.deleteWorkspace ? workspacePath : "",
      workspaceDeleted: Boolean(options.deleteWorkspace && workspacePath),
      workspaceMissing: false,
      errors: [],
    };
  }

  async startBot(botAlias: string): Promise<BotSummary> {
    const current = this.getBotSummary(botAlias);
    this.bots.set(botAlias, {
      ...current,
      status: "running",
      lastActiveText: "运行中",
      enabled: true,
      serviceStatus: "online",
    });
    return this.getBotSummary(botAlias);
  }

  async stopBot(botAlias: string): Promise<BotSummary> {
    const current = this.getBotSummary(botAlias);
    this.bots.set(botAlias, {
      ...current,
      status: "offline",
      lastActiveText: "离线",
      enabled: false,
      serviceStatus: "offline",
      activityStatus: "idle",
      busyAgentIds: [],
      busyAgentNames: [],
      busyAgentCount: 0,
    });
    return this.getBotSummary(botAlias);
  }

  async archiveBot(botAlias: string): Promise<BotSummary> {
    const current = this.getBotSummary(botAlias);
    this.bots.set(botAlias, {
      ...current,
      archived: true,
      status: "offline",
      lastActiveText: "已归档",
      enabled: false,
      serviceStatus: "offline",
      activityStatus: "idle",
      busyAgentIds: [],
      busyAgentNames: [],
      busyAgentCount: 0,
    });
    return this.getBotSummary(botAlias);
  }

  async unarchiveBot(botAlias: string): Promise<BotSummary> {
    const current = this.getBotSummary(botAlias);
    this.bots.set(botAlias, {
      ...current,
      archived: false,
      status: "offline",
      lastActiveText: "离线",
      enabled: false,
      serviceStatus: "offline",
      activityStatus: "idle",
    });
    return this.getBotSummary(botAlias);
  }

  async getCliParams(botAlias: string, cliType?: CliType): Promise<CliParamsPayload> {
    return this.getCliParamsForType(botAlias, this.settingsCliType(botAlias, cliType));
  }

  private settingsCliType(botAlias: string, requested?: string): CliType {
    const effective = this.selectedCliType ?? this.getBotSummary(botAlias).cliType;
    if (this.chatSessionId !== "main") {
      if (!this.isLocalAdminSession() && this.session.role !== "member") {
        throw new WebApiClientError("权限不足", { status: 403, code: "forbidden" });
      }
      if (!this.canOperateBot(botAlias)) {
        throw new WebApiClientError("无权访问该 Bot", { status: 403, code: "bot_forbidden" });
      }
      if (requested && requested !== effective) {
        throw new WebApiClientError("此配置与该 Agent 的 AI 工具不匹配", { status: 409, code: "session_cli_mismatch" });
      }
    }
    return (requested || effective) as CliType;
  }

  private getCliParamsForType(botAlias: string, cliType: CliType): CliParamsPayload {
    const saved = this.cliParamsByBot.get(botAlias) || {};
    const stored = saved[cliType];
    if (stored) {
      return cloneCliParamsPayload(stored);
    }
    const payload = buildMockCliParams(cliType);
    this.cliParamsByBot.set(botAlias, { ...saved, [cliType]: cloneCliParamsPayload(payload) });
    return cloneCliParamsPayload(payload);
  }

  async updateCliParam(botAlias: string, key: string, value: unknown, cliType?: string): Promise<CliParamsPayload> {
    const kind = this.settingsCliType(botAlias, cliType);
    if (this.chatSessionId !== "main" && (kind === "deepseek" || kind === "opencode")) {
      throw new WebApiClientError("请使用该聊天工具的模型和思考深度设置", { status: 400, code: "invalid_chat_cli_param" });
    }
    const payload = this.getCliParamsForType(botAlias, kind);
    // Like the host: "none" and an empty model or thinking depth both clear the choice.
    const clearsChoice = (key === "model" && value === "none")
      || ((key === "model" || key.endsWith("effort")) && value === "");
    const nextValue = clearsChoice ? null : value;
    const next = {
      ...payload,
      params: {
        ...payload.params,
        [key]: nextValue,
      },
      ...((payload.cliType === "deepseek" || payload.cliType === "opencode") && key === "provider"
        ? { selectedProvider: String(nextValue || payload.selectedProvider || "").trim() || undefined }
        : {}),
    };
    this.cliParamsByBot.set(botAlias, { ...this.cliParamsByBot.get(botAlias), [payload.cliType]: cloneCliParamsPayload(next) });
    return cloneCliParamsPayload(next);
  }

  async updateCliSelection(botAlias: string, selection: CliSelectionRequest): Promise<CliParamsPayload> {
    this.checkChatAgent(selection.agentId);
    const targetCliType = selection.cliType;
    const payload = this.getCliParamsForType(botAlias, this.settingsCliType(botAlias, targetCliType));
    const currentProvider = String(payload.selectedProvider || payload.params.provider || "").trim();
    const nextProvider = String(selection.provider || "").trim();
    const effectiveNextProvider = nextProvider || currentProvider;
    const nextModel = !selection.model || selection.model === "none" ? null : selection.model;
    const next = {
      ...payload,
      params: {
        ...payload.params,
        provider: nextProvider || null,
        model: nextModel,
        reasoning_effort: selection.reasoningEffort || null,
      },
      selectedProvider: effectiveNextProvider || payload.selectedProvider,
      schema: {
        ...payload.schema,
        model: {
          ...payload.schema.model,
          enum: [
            "none",
            ...(payload.modelOptionsByProvider?.[effectiveNextProvider || payload.selectedProvider || ""] || []).map((model) => model.id),
          ].filter((value, index, values) => values.indexOf(value) === index),
        },
      },
    };
    this.cliParamsByBot.set(botAlias, { ...this.cliParamsByBot.get(botAlias), [targetCliType]: cloneCliParamsPayload(next) });
    return cloneCliParamsPayload(next);
  }

  readonly agentProviders = new MockAgentProviders();

  readonly benchmarks = new MockBenchmarks(buildMockCliParams);

  async getAgentProviders(): Promise<AgentProviderOverview> {
    return this.agentProviders.overview();
  }

  async checkAgentProvider(input: AgentProviderCheckInput): Promise<AgentProviderOffer> {
    return this.agentProviders.check(input);
  }

  async createAgentProvider(input: AgentProviderInput): Promise<AgentProviderChange> {
    return this.agentProviders.create(input);
  }

  async updateAgentProvider(providerId: string, input: AgentProviderInput): Promise<AgentProviderChange> {
    return this.agentProviders.update(providerId, input);
  }

  async deleteAgentProvider(providerId: string): Promise<AgentProviderChange> {
    return this.agentProviders.remove(providerId);
  }

  async setAgentProviderAgents(providerId: string, agentIds: string[]): Promise<AgentProviderChange> {
    return this.agentProviders.setAgents(providerId, agentIds);
  }

  async testAgentProvider(providerId: string, agentId: string): Promise<AgentProviderOverview> {
    return this.agentProviders.startTest(providerId, agentId);
  }

  async setAgentDefaultProvider(agentId: string, providerId: string): Promise<AgentProviderChange> {
    return this.agentProviders.setDefault(agentId, providerId);
  }

  async startAgentSignIn(agentId: string, _terminalOwnerId?: string): Promise<AgentProviderOverview> {
    return this.agentProviders.startSignIn(agentId);
  }

  async cancelAgentSignIn(agentId: string): Promise<AgentProviderOverview> {
    return this.agentProviders.cancelSignIn(agentId);
  }

  async checkAgentSource(agentId: string, source: string): Promise<AgentSourceOffer> {
    await new Promise((resolve) => window.setTimeout(resolve, source === "official" ? 600 : 300));
    return this.agentProviders.checkSource(agentId, source);
  }

  async startAgentInstall(agentId: string, source: string): Promise<AgentProviderOverview> {
    return this.agentProviders.startInstall(agentId, source);
  }

  async cancelAgentInstall(agentId: string): Promise<AgentProviderOverview> {
    return this.agentProviders.cancelInstall(agentId);
  }

  async resetCliParams(botAlias: string, cliType?: string): Promise<CliParamsPayload> {
    const selectedType = (cliType || this.getBotSummary(botAlias).cliType) as CliType;
    const saved = this.cliParamsByBot.get(botAlias);
    if (saved) delete saved[selectedType];
    return this.getCliParamsForType(botAlias, selectedType);
  }

  async getTunnelStatus(): Promise<TunnelSnapshot> {
    return {
      mode: "cloudflare_quick",
      status: "running",
      source: "quick_tunnel",
      publicUrl: "https://demo.trycloudflare.com",
      localUrl: "http://127.0.0.1:8765",
      lastError: "",
      verified: true,
      pid: 1234,
      fixedPublicForwardEnabled: false,
      nodeId: "demo-node",
      basePath: "",
      frpcStatus: "",
      frpcPid: null,
      frpcLastError: "",
      heartbeatStatus: "",
      heartbeatLastAt: "",
      heartbeatLastError: "",
    };
  }

  async startTunnel(): Promise<TunnelSnapshot> {
    return this.getTunnelStatus();
  }

  async stopTunnel(): Promise<TunnelSnapshot> {
    return {
      mode: "cloudflare_quick",
      status: "stopped",
      source: "quick_tunnel",
      publicUrl: "",
      localUrl: "http://127.0.0.1:8765",
      lastError: "",
      verified: false,
      pid: null,
      fixedPublicForwardEnabled: false,
      nodeId: "demo-node",
      basePath: "",
      frpcStatus: "",
      frpcPid: null,
      frpcLastError: "",
      heartbeatStatus: "",
      heartbeatLastAt: "",
      heartbeatLastError: "",
    };
  }

  async restartTunnel(): Promise<TunnelSnapshot> {
    return this.getTunnelStatus();
  }

  async getStorageMigrationSnapshot(): Promise<StorageMigrationSnapshot> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权查看存储迁移", { status: 403, code: "forbidden" });
    }
    if (this.storageMigrationPreviewJobId && !this.storageMigration.planId) {
      this.storageMigrationPreviewPolls += 1;
      if (this.storageMigrationPreviewPolls >= 1) {
        this.storageMigration = {
          ...this.storageMigration,
          state: "preparing",
          phase: "preparing",
          previewReady: true,
          planId: "mock-storage-plan",
          progress: 0.4,
          completedBytes: Math.round(this.storageMigration.totalBytes * 0.4),
          totalFiles: 170,
          completedFiles: 68,
          currentItem: "chat-history/workspaces/demo/chat.sqlite",
          speedBytesPerSecond: 4 * 1024 * 1024,
          etaSeconds: 12,
          message: "预览完成，可确认迁移。",
        };
      }
    }
    return {
      ...this.storageMigration,
      sources: this.storageMigration.sources.map((item) => ({ ...item })),
    };
  }

  async previewStorageMigration(targetRoot: string): Promise<StorageMigrationPreview> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权预览存储迁移", { status: 403, code: "forbidden" });
    }
    const jobId = "mock-storage-job";
    this.storageMigrationPlanTarget = targetRoot.trim();
    this.storageMigrationPreviewJobId = jobId;
    this.storageMigrationPreviewPolls = 0;
    this.storageMigration = {
      ...this.storageMigration,
      state: "preparing",
      phase: "preparing",
      maintenance: false,
      planId: undefined,
      jobId,
      targetRoot: targetRoot.trim(),
      progress: 0,
      completedBytes: 0,
      totalFiles: 170,
      completedFiles: 0,
      currentItem: "正在扫描源目录",
      speedBytesPerSecond: 0,
      etaSeconds: null,
      message: "正在扫描源目录。",
    };
    return {
      ...this.storageMigration,
      sources: this.storageMigration.sources.map((item) => ({ ...item })),
      jobId,
      planId: "",
      targetRoot: targetRoot.trim(),
      warnings: ["迁移前会停止全部智能体进程。"],
    };
  }

  async startStorageMigration(planId: string, confirmStopAllAgents: boolean): Promise<StorageMigrationStatus> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权执行存储迁移", { status: 403, code: "forbidden" });
    }
    if (planId !== "mock-storage-plan" || !confirmStopAllAgents) {
      throw new WebApiClientError("请确认停止全部智能体", { status: 409, code: "confirm_stop_all_agents_required" });
    }
    this.storageMigration = {
      ...this.storageMigration,
      state: "awaiting_restart",
      phase: "awaiting_restart",
      maintenance: true,
      planId,
      progress: 1,
      completedBytes: this.storageMigration.totalBytes,
      completedFiles: this.storageMigration.totalFiles,
      currentItem: "",
      etaSeconds: 0,
      targetRoot: this.storageMigrationPlanTarget,
      restartRequired: true,
      message: "迁移已完成校验，重启服务后继续清理原始数据。",
    };
    return this.getStorageMigrationSnapshot();
  }

  async retryStorageMigrationCleanup(): Promise<StorageMigrationStatus> {
    if (!this.hasAdminOps()) {
      throw new WebApiClientError("无权重试存储清理", { status: 403, code: "forbidden" });
    }
    this.storageMigration = {
      ...this.storageMigration,
      state: "completed",
      phase: "completed",
      maintenance: false,
      cleanupPending: false,
      restartRequired: false,
      message: "原始数据清理已完成。",
    };
    return this.getStorageMigrationSnapshot();
  }
}

export async function streamAssistantReply(
  onChunk: (chunk: string) => void,
  chunks = ["我先看一下问题。", "已经定位到可能原因。", "建议先检查 session 与工作目录。"],
  signal?: AbortSignal,
) {
  for (const chunk of chunks) {
    await new Promise((resolve) => setTimeout(resolve, 250));
    if (signal?.aborted) break;
    onChunk(chunk);
  }
}
