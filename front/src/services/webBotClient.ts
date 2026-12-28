import type {
  AgentProviderChange,
  AgentProviderCheckInput,
  AgentProviderInput,
  AgentProviderOffer,
  AgentProviderOverview,
  AgentSourceOffer,
} from "./agentProviders";
import type { BenchmarkClient } from "./benchmarks";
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
  AdminUser,
  AdminUserUpdateInput,
  AnnouncementItem,
  AnnouncementListResult,
  ChatReadState,
  CreateAnnouncementInput,
  ScheduledTask,
  ScheduledTaskInput,
  ScheduledTaskListResult,
  ScheduledTaskPatchInput,
  ScheduledTaskRun,
  BotOverview,
  CodexVoiceConnection,
  CodexVoiceConnectionOptions,
  BotWorkdirOpenResult,
  BotSummary,
  AgentListResult,
  AgentScopedOptions,
  ChatSessionList,
  ChatSessionSummary,
  ChatMessage,
  ChatQueueCancelResult,
  ChatQueueInput,
  ChatQueueState,
  ChatTranslation,
  ChatStatusUpdate,
  ChatSyncEvent,
  ChatTraceDetails,
  ChatTraceEvent,
  ChatTraceEventRef,
  ChatTraceRequestOptions,
  CliErrorStatsFilters,
  CliErrorStatsResult,
  TranslationErrorStatsResult,
  CodexUsageConfig,
  CodexUsageStats,
  CodexUsageStatsQuery,
  CodexUsageStatsRange,
  ClaudeUsageConfig,
  ClaudeUsageStats,
  ClaudeUsageStatsQuery,
  CostStats,
  CostStatsConfig,
  CostStatsProvider,
  CostStatsQuery,
  UsageSamplesExportResult,
  UsageSamplesImportResult,
  CliParamsPayload,
  CliType,
  CliSelectionRequest,
  CreateBotInput,
  DebugProfile,
  DebugState,
  DirectoryListing,
  DirectoryListingOptions,
  EnvConfigPatchInput,
  EnvConfigPatchResult,
  EnvConfigSnapshot,
  WeixinGatewayStatus,
  WeixinSetup,
  FileOpenTarget,
  FileTreeRevealResult,
  ExternalSourceReadResult,
  FileCopyResult,
  FileCompressResult,
  FileCreateResult,
  FileDeleteOptions,
  FileUploadProgress,
  FileMoveResult,
  FileReadOptions,
  FileReadResult,
  HtmlPreviewSession,
  FileRenameResult,
  FileWriteResult,
  AppUpdateDownloadProgress,
  AppUpdateStatus,
  FrontendRebuildStatus,
  OfflineUpdatePackageList,
  GitActionResult,
  GitBranchResetResult,
  GitBranchList,
  GitCommitGraphOptions,
  GitCommitGraphPayload,
  GitCommitMessageCliConfig,
  GitCommitMessageCliConfigUpdateInput,
  GitCommitMessageGenerateResult,
  GitCapabilities,
  GitSmartCommitJob,
  GitOperationJob,
  GitOperationKind,
  GitDiffPayload,
  GitIdentityConfig,
  GitIdentityScope,
  GitRemoteList,
  GitResetMode,
  GitOverview,
  GitStashList,
  GitTreeStatus,
  GitHubAccountStatus,
  GitHubCreateRepositoryInput,
  GitHubDeviceFlow,
  GitHubDevicePollResult,
  GitHubOwner,
  GitHubRepository,
  GitHubRepositoryPage,
  LanChatConfig,
  LanChatConfigInput,
  LanChatConversation,
  LanChatEvent,
  LanChatMessage,
  LanChatStatus,
  NotificationSettingsStatus,
  NotificationTestResult,
  NotificationSubscription,
  NotificationSubscriptionOptions,
  NotificationPresenceUpdate,
  StorageMigrationPreview,
  StorageMigrationSnapshot,
  StorageMigrationStatus,
  WebNotificationEvent,
  ChatAttachmentUploadResult,
  ChatAttachmentDeleteResult,
  ChatSendOptions,
  ClusterConfigUpdateInput,
  ClusterConfigUpdateResult,
  ClusterSetupPrepareResult,
  ClusterStatus,
  ClusterTaskStatus,
  ConversationListResult,
  ConversationSearchOptions,
  ConversationSearchResult,
  ConversationBulkDeleteResult,
  ConversationDeleteResult,
  ConversationArchiveResult,
  FavoriteAnswerInput,
  FavoriteAnswerItem,
  FavoriteAnswerListResult,
  PlanExecuteInput,
  PlanExecuteResult,
  ConversationSelectResult,
  ConversationExport,
  HistoryDeltaOptions,
  HistoryDeltaResult,
  HistorySnapshotResult,
  SteerMessageResult,
  PublicHostInfo,
  PluginViewWindowRequest,
  PluginViewWindowPayload,
  RemoveBotOptions,
  RemoveBotResult,
  InstallablePluginSummary,
  PluginInstallBatchResult,
  PluginMarketCatalog,
  PluginMarketInstallItem,
  PluginMarketOperation,
  PluginRenderResult,
  PluginSummary,
  PluginUpdateInput,
  PluginActionInvokeInput,
  PluginActionResult,
  PluginRuntimeInstallResult,
  PromptPreset,
  RegisterCodeCreateResult,
  RegisterCodeGrant,
  RegisterCodeItem,
  SessionState,
  PersistentTerminalSnapshot,
  TerminalActionRunInput,
  TerminalActionRunResult,
  TerminalActionsConfig,
  TerminalActionsEditableConfig,
  InlineCompletionConfig,
  InlineCompletionConfigInput,
  InlineCompletionRequest,
  InlineCompletionResult,
  LanguageServerCatalog,
  LanguageServerInstallOptions,
  LanguageServerProviderId,
  LanguageServerRestartResult,
  TunnelSnapshot,
  UpdateBotWorkdirOptions,
  UserBotPermissions,
  CodeNavigationRequest,
  CodeIntelligenceRequest,
  CodeIntelligenceResult,
  CodeNavigationResult,
  WorkspaceDocumentSyncInput,
  WorkspaceDocumentSyncResult,
  WorkspaceDocumentCloseInput,
  WorkspaceDocumentCloseResult,
  WorkspaceOutlineResult,
  WorkspaceQuickOpenResult,
  WorkspaceSearchResult,
} from "./types";

export interface WebBotClient {
  readonly benchmarks: BenchmarkClient;
  getPublicHostInfo(): Promise<PublicHostInfo>;
  login(input: { username: string; password: string } | string): Promise<SessionState>;
  register(input: { username: string; password: string; registerCode: string }): Promise<SessionState>;
  loginGuest(): Promise<SessionState>;
  restoreSession(token?: string): Promise<SessionState>;
  logout(): Promise<void>;
  /** `known` is the library already held; its themes are reused when the server reports them unchanged. */
  listPublicUiThemes(known?: ThemeLibrary): Promise<ThemeLibrary>;
  listUiThemes(known?: ThemeLibrary): Promise<ThemeLibrary>;
  createUiTheme(input: ThemeCreateInput): Promise<ThemeLibrary>;
  importUiThemes(input: ThemeImportInput): Promise<ThemeLibrary>;
  uploadThemeAsset(file: File): Promise<ThemeIllustrationAsset>;
  updateUiTheme(id: string, input: ThemeUpdateInput): Promise<ThemeLibrary>;
  deleteUiTheme(id: string, expectedRevision: number): Promise<ThemeLibrary>;
  selectUiTheme(id: string, expectedRevision: number, known?: ThemeLibrary): Promise<ThemeLibrary>;
  /** Records the Bot this account opened; the session's `currentBotAlias` reopens it after a reload or sign-in. */
  setCurrentBot?(alias: string): Promise<void>;
  /** Absent on clients without host-side read state; the browser then keeps it locally. */
  getChatReadState?(): Promise<ChatReadState>;
  /** Advances the account's Bot read watermarks; older values never move them back. */
  markChatRead?(reads: Record<string, string>): Promise<ChatReadState>;
  listAnnouncements(): Promise<AnnouncementListResult>;
  markAnnouncementsSeen(latestId: string): Promise<AnnouncementListResult>;
  upsertAnnouncement(input: CreateAnnouncementInput): Promise<AnnouncementItem>;
  deleteAnnouncement(id: string): Promise<{ deleted: boolean }>;
  listScheduledTasks(): Promise<ScheduledTaskListResult>;
  createScheduledTask(input: ScheduledTaskInput): Promise<ScheduledTask>;
  updateScheduledTask(id: string, input: ScheduledTaskPatchInput): Promise<ScheduledTask>;
  deleteScheduledTask(id: string): Promise<{ deleted: boolean; id: string }>;
  runScheduledTaskNow(id: string): Promise<ScheduledTaskRun>;
  listScheduledTaskRuns(id: string, limit?: number): Promise<ScheduledTaskRun[]>;
  cancelScheduledTaskRun(id: string, runId: string): Promise<ScheduledTaskRun>;
  listRegisterCodes(): Promise<RegisterCodeItem[]>;
  createRegisterCode(input: { maxUses: number; grant: RegisterCodeGrant }): Promise<RegisterCodeCreateResult>;
  updateRegisterCode(
    codeId: string,
    input: { maxUsesDelta?: number; disabled?: boolean; grant?: RegisterCodeGrant },
  ): Promise<RegisterCodeItem>;
  deleteRegisterCode(codeId: string): Promise<void>;
  listAdminUsers(): Promise<AdminUser[]>;
  updateUser(accountId: string, input: AdminUserUpdateInput): Promise<AdminUser>;
  updateUserBotPermissions(accountId: string, allowedBots: string[]): Promise<UserBotPermissions>;
  getChatTranslationConfig(): Promise<ChatTranslationConfig>;
  getBotChatTranslationConfig(botAlias: string): Promise<BotChatTranslationConfig>;
  updateBotChatTranslationConfig(botAlias: string, enabled: boolean): Promise<BotChatTranslationConfig>;
  updateChatTranslationConfig(input: ChatTranslationConfigInput): Promise<ChatTranslationConfig>;
  getInlineCompletionConfig(): Promise<InlineCompletionConfig>;
  updateInlineCompletionConfig(input: InlineCompletionConfigInput): Promise<InlineCompletionConfig>;
  getInlineCompletionRuntimeConfig(botAlias: string): Promise<InlineCompletionConfig>;
  requestInlineCompletion(botAlias: string, input: InlineCompletionRequest, signal?: AbortSignal): Promise<InlineCompletionResult>;
  getLanguageServerCatalog(botAlias: string, provider?: LanguageServerProviderId): Promise<LanguageServerCatalog>;
  restartLanguageServer(botAlias: string, provider: LanguageServerProviderId): Promise<LanguageServerRestartResult>;
  refreshLanguageServerCatalog(): Promise<LanguageServerCatalog>;
  installLanguageServer(provider: LanguageServerProviderId, options?: LanguageServerInstallOptions): Promise<LanguageServerCatalog>;
  getEnvConfig(): Promise<EnvConfigSnapshot>;
  previewEnvConfig(input: EnvConfigPatchInput): Promise<EnvConfigPatchResult>;
  updateEnvConfig(input: EnvConfigPatchInput): Promise<EnvConfigPatchResult>;
  /** Reload the project .env into the running host; `keys` limits the reload to those schema keys. */
  reloadEnvConfig(keys?: string[]): Promise<EnvConfigPatchResult>;
  reloadSystemEnvConfig(): Promise<EnvConfigPatchResult>;
  getWeixinStatus(): Promise<WeixinGatewayStatus>;
  startWeixinSetup(): Promise<WeixinSetup>;
  getWeixinSetup(setupId: string): Promise<WeixinSetup>;
  cancelWeixinSetup(setupId: string): Promise<WeixinSetup>;
  getCliErrorStats(filters?: CliErrorStatsFilters): Promise<CliErrorStatsResult>;
  /** Provider-side chat translation failures (skips and setup problems are not recorded). */
  getTranslationErrorStats(filters?: { hours?: number; limit?: number }): Promise<TranslationErrorStatsResult>;
  getCodexUsageConfig(): Promise<CodexUsageConfig>;
  updateCodexUsageConfig(input: { enabled: boolean }): Promise<CodexUsageConfig>;
  getCodexUsageStats(query?: CodexUsageStatsQuery): Promise<CodexUsageStats>;
  getClaudeUsageConfig(): Promise<ClaudeUsageConfig>;
  updateClaudeUsageConfig(input: { enabled: boolean }): Promise<ClaudeUsageConfig>;
  getClaudeUsageStats(query?: ClaudeUsageStatsQuery): Promise<ClaudeUsageStats>;
  /** Downloads the Codex and Claude quota samples of a queried date range as one portable file. */
  exportUsageSamples(range: CodexUsageStatsRange): Promise<UsageSamplesExportResult>;
  importUsageSamples(file: File): Promise<UsageSamplesImportResult>;
  deleteImportedUsageSamples(): Promise<{ deleted: number }>;
  getCostStatsConfig(): Promise<CostStatsConfig>;
  updateCostStatsConfig(input: { provider: CostStatsProvider; enabled: boolean }): Promise<CostStatsConfig>;
  /** One aggregated cube for both providers; the panel pivots it locally. */
  getCostStats(query?: CostStatsQuery): Promise<CostStats>;
  listBots(options?: { includeArchived?: boolean }): Promise<BotSummary[]>;
  /** What the busy agents are doing now; `null` on a host that does not report it. */
  getActivity?(): Promise<ActivitySnapshot | null>;
  listPlugins(refresh?: boolean): Promise<PluginSummary[]>;
  listInstallablePlugins(): Promise<InstallablePluginSummary[]>;
  installPlugin(input: string | {
    pluginId?: string;
    sourcePath?: string;
    force?: boolean;
    allowDevSourcePath?: boolean;
  }): Promise<PluginSummary>;
  installPluginsFromPath(sourcePath: string, options?: {
    force?: boolean;
    allowDevSourcePath?: boolean;
  }): Promise<PluginInstallBatchResult>;
  uninstallPlugin(pluginId: string): Promise<void>;
  updatePlugin(pluginId: string, input: PluginUpdateInput): Promise<PluginSummary>;
  /** Official plugin market; a network failure is reported in `lastError`, never thrown. */
  getPluginMarket(options?: { refresh?: boolean }): Promise<PluginMarketCatalog>;
  /** Starts one host operation that installs the items in order (`version` omitted = latest installable). */
  startPluginMarketOperation(items: PluginMarketInstallItem[]): Promise<PluginMarketOperation>;
  getPluginMarketOperation(operationId: string): Promise<PluginMarketOperation>;
  /** Latest market operation, running or finished; null when none. */
  getActivePluginMarketOperation(): Promise<PluginMarketOperation | null>;
  /** Installs an offline `.ocp` package (admin only). */
  uploadPluginMarketPackage(file: File): Promise<PluginMarketOperation>;
  listAgents(botAlias: string): Promise<AgentListResult>;
  getClusterStatus(botAlias: string): Promise<ClusterStatus>;
  getClusterTaskStatus(
    botAlias: string,
    runId: string,
    options?: { includeOutput?: boolean },
  ): Promise<ClusterTaskStatus>;
  prepareClusterSetup(botAlias: string): Promise<ClusterSetupPrepareResult>;
  updateClusterConfig(botAlias: string, input: ClusterConfigUpdateInput): Promise<ClusterConfigUpdateResult>;
  updateBotPromptPresets(botAlias: string, presets: PromptPreset[]): Promise<BotSummary>;
  updateBotDisplayName(botAlias: string, displayName: string): Promise<BotSummary>;
  updateGlobalPromptPresets(presets: PromptPreset[]): Promise<PromptPreset[]>;
  listChatSessions?(botAlias: string): Promise<ChatSessionList>;
  createChatSession?(botAlias: string, title: string, cliType?: CliType): Promise<ChatSessionSummary>;
  deleteChatSession?(botAlias: string, sessionId: string): Promise<void>;
  forChatSession?(botAlias: string, sessionId: string): WebBotClient;
  getBotOverview(botAlias: string, options?: AgentScopedOptions): Promise<BotOverview>;
  connectCodexVoice(botAlias: string, options: CodexVoiceConnectionOptions): CodexVoiceConnection;
  listConversations(botAlias: string, query?: string, options?: AgentScopedOptions): Promise<ConversationListResult>;
  searchConversations?(botAlias: string, query: string, options?: ConversationSearchOptions): Promise<ConversationSearchResult>;
  createConversation(botAlias: string, title?: string, options?: AgentScopedOptions): Promise<ConversationSelectResult>;
  selectConversation(botAlias: string, conversationId: string, options?: AgentScopedOptions): Promise<ConversationSelectResult>;
  /** The whole conversation, beyond the latest-messages window that the chat history loads. */
  exportConversation?(botAlias: string, conversationId: string, options?: AgentScopedOptions): Promise<ConversationExport>;
  listFavoriteAnswers(botAlias: string, query?: string, options?: AgentScopedOptions): Promise<FavoriteAnswerListResult>;
  favoriteAnswer(botAlias: string, input: FavoriteAnswerInput, options?: AgentScopedOptions): Promise<FavoriteAnswerItem>;
  deleteFavoriteAnswer(botAlias: string, favoriteId: string, options?: AgentScopedOptions): Promise<{ deleted: boolean; favoriteId: string }>;
  deleteConversation(
    botAlias: string,
    conversationId: string,
    options?: AgentScopedOptions & { deleteNativeSession?: boolean },
  ): Promise<ConversationDeleteResult>;
  archiveConversation(
    botAlias: string,
    conversationId: string,
    options?: AgentScopedOptions,
  ): Promise<ConversationArchiveResult>;
  deleteAllConversations(
    botAlias: string,
    options?: AgentScopedOptions & { deleteNativeSession?: boolean },
  ): Promise<ConversationBulkDeleteResult>;
  executePlan(botAlias: string, input: PlanExecuteInput): Promise<PlanExecuteResult>;
  listMessages(botAlias: string, options?: AgentScopedOptions): Promise<HistorySnapshotResult>;
  listMessageDelta(botAlias: string, afterId: string, limit?: number, options?: HistoryDeltaOptions): Promise<HistoryDeltaResult>;
  retryAnswerTranslation(botAlias: string, messageId: string, options?: AgentScopedOptions): Promise<ChatTranslation>;
  /** Stops waiting for the pending prompt translation of `messageId` so the turn runs with the original text. */
  skipInputTranslation(botAlias: string, messageId: string, options?: AgentScopedOptions): Promise<{ skipped: boolean }>;
  /** Translates `messageId` again while its turn waits after a failed translation. */
  retryInputTranslation(botAlias: string, messageId: string, options?: AgentScopedOptions): Promise<{ retrying: boolean }>;
  getMessageTrace(botAlias: string, messageId: string, options?: ChatTraceRequestOptions): Promise<ChatTraceDetails>;
  /** Reads one full trace event whose summary or payload arrived as a capped preview. */
  getMessageTraceEvent?(
    botAlias: string,
    messageId: string,
    ref: ChatTraceEventRef,
    options?: AgentScopedOptions,
  ): Promise<ChatTraceEvent | null>;
  sendMessage(
    botAlias: string,
    text: string,
    onChunk: (chunk: string) => void,
    onStatus?: (status: ChatStatusUpdate) => void,
    onTrace?: (trace: ChatTraceEvent) => void,
    options?: ChatSendOptions,
    onEndlessError?: (message: ChatMessage, attempt: number, nextDelayMs?: number, retryAtMs?: number) => void,
    onEndlessContinue?: (attempt: number) => void,
  ): Promise<ChatMessage>;
  steerMessage(
    botAlias: string,
    text: string,
    turnId: string,
    options?: ChatSendOptions,
  ): Promise<ChatMessage | SteerMessageResult>;
  /** Queues a message the host starts once the chat is free; appends to this account's waiting one. */
  enqueueChatMessage(botAlias: string, input: ChatQueueInput): Promise<ChatQueueState>;
  /** Removes the waiting message (only `id` when given) and returns it for the composer. */
  cancelQueuedChatMessage(botAlias: string, id?: string): Promise<ChatQueueCancelResult>;
  retryQueuedChatMessage(botAlias: string, id?: string): Promise<ChatQueueState>;
  getDebugProfile(botAlias: string): Promise<DebugProfile | null>;
  getDebugState(botAlias: string): Promise<DebugState>;
  getTerminalSession(ownerId: string): Promise<PersistentTerminalSnapshot>;
  createTerminalSession(ownerId: string, cwd: string, shell?: string, botAlias?: string): Promise<PersistentTerminalSnapshot>;
  connectRemote(input: import("./types").RemoteConnectionInput, botAlias?: string): Promise<import("./types").RemoteWorkspace>;
  getRemoteCredentialStatus(botAlias: string): Promise<{ passwordSaved: boolean }>;
  disconnectRemote(botAlias: string): Promise<void>;
  listRemoteDirectories(connectionId: string, path: string): Promise<DirectoryListing>;
  rebuildTerminalSession(ownerId: string, cwd: string, shell?: string): Promise<PersistentTerminalSnapshot>;
  closeTerminalSession(ownerId: string): Promise<PersistentTerminalSnapshot>;
  getTerminalActionsConfig(botAlias: string): Promise<TerminalActionsConfig>;
  saveTerminalActionsConfig(botAlias: string, config: TerminalActionsEditableConfig, expectedMtimeNs: string): Promise<TerminalActionsConfig>;
  runTerminalAction(botAlias: string, actionId: string, input: TerminalActionRunInput): Promise<TerminalActionRunResult>;
  getCurrentPath(botAlias: string): Promise<string>;
  listFiles(botAlias: string, path?: string, options?: DirectoryListingOptions): Promise<DirectoryListing>;
  openBotWorkdir(botAlias: string): Promise<BotWorkdirOpenResult>;
  revealFileTreePath(botAlias: string, path: string): Promise<FileTreeRevealResult>;
  changeDirectory(botAlias: string, path: string): Promise<string>;
  createDirectory(botAlias: string, name: string, parentPath?: string): Promise<void>;
  createWorkdirDirectory(botAlias: string, parentPath: string, name: string): Promise<void>;
  deletePath(botAlias: string, path: string, options?: FileDeleteOptions): Promise<void>;
  resolveFileOpenTarget(botAlias: string, path: string): Promise<FileOpenTarget>;
  createHtmlPreview(botAlias: string, filename: string, options?: AgentScopedOptions & FileReadOptions): Promise<HtmlPreviewSession>;
  closeHtmlPreview(botAlias: string, sessionId: string, options?: AgentScopedOptions): Promise<void>;
  readFile(botAlias: string, filename: string, options?: FileReadOptions): Promise<FileReadResult>;
  readFileFull(botAlias: string, filename: string, options?: FileReadOptions): Promise<FileReadResult>;
  readExternalSource(botAlias: string, sourceId: string): Promise<ExternalSourceReadResult>;
  openPluginView(
    botAlias: string,
    pluginId: string,
    viewId: string,
    input: Record<string, unknown>,
    options?: { isolatedSession?: boolean },
  ): Promise<PluginRenderResult>;
  queryPluginViewWindow(
    botAlias: string,
    pluginId: string,
    sessionId: string,
    request: PluginViewWindowRequest,
    signal?: AbortSignal,
  ): Promise<PluginViewWindowPayload>;
  disposePluginViewSession(botAlias: string, pluginId: string, sessionId: string): Promise<void>;
  invokePluginAction(botAlias: string, pluginId: string, input: PluginActionInvokeInput): Promise<PluginActionResult>;
  installPluginRuntime(botAlias: string, pluginId: string): Promise<PluginRuntimeInstallResult>;
  getPluginArtifactBlob(botAlias: string, artifactId: string): Promise<Blob>;
  downloadPluginArtifact(botAlias: string, artifactId: string, filename: string): Promise<void>;
  writeFile(botAlias: string, path: string, content: string, expectedMtimeNs?: string, encoding?: string, options?: FileReadOptions): Promise<FileWriteResult>;
  createTextFile(botAlias: string, filename: string, content?: string, parentPath?: string): Promise<FileCreateResult>;
  renamePath(botAlias: string, path: string, newName: string): Promise<FileRenameResult>;
  copyPath(botAlias: string, path: string): Promise<FileCopyResult>;
  compressDirectory(botAlias: string, path: string): Promise<FileCompressResult>;
  movePath(botAlias: string, path: string, targetParentPath: string): Promise<FileMoveResult>;
  quickOpenWorkspace(botAlias: string, query: string, limit?: number): Promise<WorkspaceQuickOpenResult>;
  searchWorkspace(botAlias: string, query: string, limit?: number, signal?: AbortSignal): Promise<WorkspaceSearchResult>;
  getWorkspaceOutline(botAlias: string, path: string): Promise<WorkspaceOutlineResult>;
  resolveCodeNavigation(
    botAlias: string,
    input: CodeNavigationRequest,
    signal?: AbortSignal,
  ): Promise<CodeNavigationResult>;
  queryCodeIntelligence(
    botAlias: string,
    input: CodeIntelligenceRequest,
    signal?: AbortSignal,
  ): Promise<CodeIntelligenceResult>;
  syncWorkspaceDocuments(
    botAlias: string,
    input: WorkspaceDocumentSyncInput,
    signal?: AbortSignal,
  ): Promise<WorkspaceDocumentSyncResult>;
  closeWorkspaceDocuments(
    botAlias: string,
    input: WorkspaceDocumentCloseInput,
    signal?: AbortSignal,
  ): Promise<WorkspaceDocumentCloseResult>;
  uploadChatAttachment(
    botAlias: string,
    file: File,
    onProgress?: (progress: FileUploadProgress) => void,
    signal?: AbortSignal,
  ): Promise<ChatAttachmentUploadResult>;
  deleteChatAttachment(botAlias: string, savedPath: string): Promise<ChatAttachmentDeleteResult>;
  /**
   * Reads an uploaded raster image attachment for thumbnails and the enlarged view.
   * Images this client uploaded come from its own copy, without downloading them from the host.
   */
  getChatAttachmentImage(botAlias: string, savedPath: string, signal?: AbortSignal): Promise<Blob>;
  uploadFile(
    botAlias: string,
    file: File,
    onProgress?: (progress: FileUploadProgress) => void,
    signal?: AbortSignal,
    parentPath?: string,
  ): Promise<void>;
  /** Resolves once the browser's download manager has taken the file over; it owns progress and resume. */
  downloadFile(
    botAlias: string,
    filename: string,
    signal?: AbortSignal,
    options?: FileReadOptions,
  ): Promise<void>;
  resetSession(botAlias: string): Promise<void>;
  killTask(botAlias: string, options?: AgentScopedOptions): Promise<{ killed: boolean; message: string }>;
  restartService(): Promise<void>;
  /** Start rebuilding the frontend; the host restarts itself once the build succeeds. */
  rebuildFrontendAndRestart(): Promise<FrontendRebuildStatus>;
  getFrontendRebuildStatus(): Promise<FrontendRebuildStatus>;
  getUpdateStatus(): Promise<AppUpdateStatus>;
  getCurrentUpdateJob(): Promise<AppUpdateStatus>;
  applyUpdateJob(jobId: string, revision: number): Promise<AppUpdateStatus>;
  cancelUpdateJob(jobId: string, revision: number): Promise<AppUpdateStatus>;
  retryUpdateJob(jobId: string, revision: number): Promise<AppUpdateStatus>;
  uploadOfflineUpdate(file: File): Promise<AppUpdateStatus>;
  setUpdateEnabled(enabled: boolean): Promise<AppUpdateStatus>;
  checkForUpdate(): Promise<AppUpdateStatus>;
  downloadUpdateStream(onProgress: (event: AppUpdateDownloadProgress) => void): Promise<AppUpdateStatus>;
  downloadUpdate(): Promise<AppUpdateStatus>;
  listOfflineUpdatePackages(): Promise<OfflineUpdatePackageList>;
  prepareOfflineUpdate(path: string, version?: string): Promise<AppUpdateStatus>;
  prepareOfflineUpdateStream(
    path: string,
    version: string | undefined,
    onProgress: (event: AppUpdateDownloadProgress) => void,
  ): Promise<AppUpdateStatus>;
  getGitOverview(botAlias: string): Promise<GitOverview>;
  getGitCapabilities(botAlias: string): Promise<GitCapabilities>;
  getGitTreeStatus(botAlias: string): Promise<GitTreeStatus>;
  getGitCommitGraph(botAlias: string, options?: GitCommitGraphOptions): Promise<GitCommitGraphPayload>;
  initGitRepository(botAlias: string): Promise<GitOverview>;
  getGitDiff(botAlias: string, path: string, staged?: boolean): Promise<GitDiffPayload>;
  stageGitPaths(botAlias: string, paths: string[]): Promise<GitActionResult>;
  unstageGitPaths(botAlias: string, paths: string[]): Promise<GitActionResult>;
  discardGitPaths(botAlias: string, paths: string[]): Promise<GitActionResult>;
  discardAllGitChanges(botAlias: string): Promise<GitActionResult>;
  commitGitChanges(botAlias: string, message: string): Promise<GitActionResult>;
  fetchGitRemote(botAlias: string): Promise<GitActionResult>;
  pullGitRemote(botAlias: string): Promise<GitActionResult>;
  mergeGitRemote(botAlias: string): Promise<GitActionResult>;
  pushGitRemote(botAlias: string): Promise<GitActionResult>;
  /** Starts a long Git action as a server job and returns before it finishes. */
  startGitOperation(botAlias: string, kind: GitOperationKind, options?: { message?: string }): Promise<GitOperationJob>;
  getGitOperation(botAlias: string, operationId: string): Promise<GitOperationJob>;
  getActiveGitOperation(botAlias: string): Promise<GitOperationJob | null>;
  listGitRemotes(botAlias: string): Promise<GitRemoteList>;
  cloneGitRepository(botAlias: string, name: string, url: string): Promise<GitActionResult>;
  addGitRemote(botAlias: string, name: string, url: string): Promise<GitRemoteList>;
  updateGitRemote(botAlias: string, name: string, url: string): Promise<GitRemoteList>;
  removeGitRemote(botAlias: string, name: string): Promise<GitRemoteList>;
  publishGitBranch(botAlias: string, remote: string): Promise<GitActionResult>;
  getGitHubAccount(): Promise<GitHubAccountStatus>;
  connectGitHubWithToken(token: string): Promise<GitHubAccountStatus>;
  startGitHubDeviceLogin(): Promise<GitHubDeviceFlow>;
  pollGitHubDeviceLogin(flowId: string): Promise<GitHubDevicePollResult>;
  disconnectGitHub(): Promise<GitHubAccountStatus>;
  listGitHubOwners(): Promise<GitHubOwner[]>;
  listGitHubRepositories(page?: number): Promise<GitHubRepositoryPage>;
  createGitHubRepository(input: GitHubCreateRepositoryInput): Promise<GitHubRepository>;
  stashGitChanges(botAlias: string): Promise<GitActionResult>;
  popGitStash(botAlias: string): Promise<GitActionResult>;
  listGitBranches(botAlias: string): Promise<GitBranchList>;
  createGitBranch(botAlias: string, name: string, startPoint?: string): Promise<GitBranchList>;
  switchGitBranch(botAlias: string, name: string): Promise<GitBranchList>;
  resetGitBranch(botAlias: string, commit: string, mode: GitResetMode): Promise<GitBranchResetResult>;
  listGitStashes(botAlias: string): Promise<GitStashList>;
  applyGitStash(botAlias: string, ref: string): Promise<GitActionResult>;
  dropGitStash(botAlias: string, ref: string): Promise<GitActionResult>;
  getGitIdentityConfig(botAlias: string): Promise<GitIdentityConfig>;
  updateGitIdentityConfig(botAlias: string, input: { scope: GitIdentityScope; name: string; email: string }): Promise<GitIdentityConfig>;
  getGitCommitMessageConfig(botAlias: string): Promise<GitCommitMessageCliConfig>;
  updateGitCommitMessageConfig(botAlias: string, input: GitCommitMessageCliConfigUpdateInput): Promise<GitCommitMessageCliConfig>;
  resetGitCommitMessageConfig(botAlias: string): Promise<GitCommitMessageCliConfig>;
  generateGitCommitMessage(botAlias: string): Promise<GitCommitMessageGenerateResult>;
  startGitSmartCommit(botAlias: string): Promise<GitSmartCommitJob>;
  getActiveGitSmartCommit(botAlias: string): Promise<GitSmartCommitJob | null>;
  getGitSmartCommitJob(botAlias: string, jobId: string): Promise<GitSmartCommitJob>;
  getLanChatConfig(): Promise<LanChatConfig>;
  updateLanChatConfig(input: LanChatConfigInput): Promise<LanChatConfig>;
  getLanChatStatus(): Promise<LanChatStatus>;
  listLanChatConversations(): Promise<LanChatConversation[]>;
  listLanChatMessages(conversationId: string, afterSeq?: number, limit?: number): Promise<LanChatMessage[]>;
  createLanChatPrivateConversation(targetRoomUserId: string): Promise<LanChatConversation>;
  sendLanChatMessage(conversationId: string, text: string): Promise<LanChatMessage>;
  markLanChatRead(conversationId: string, seq: number): Promise<void>;
  openLanChatSocket?(onEvent: (event: LanChatEvent) => void): () => void;
  getNotificationSettings?(): Promise<NotificationSettingsStatus>;
  sendPushPlusTest?(): Promise<NotificationTestResult>;
  subscribeNotifications?(
    onEvent: (event: WebNotificationEvent) => void,
    options?: NotificationSubscriptionOptions,
  ): NotificationSubscription;
  sendNotificationPresenceUpdate?(presence: NotificationPresenceUpdate): void;
  /** Receives `chat_sync` hints carried by the notifications socket; returns an unsubscribe function. */
  subscribeChatSync?(listener: (event: ChatSyncEvent) => void): () => void;
  /** True while a notifications socket is open on a host that pushes `chat_sync` hints. */
  isChatSyncActive?(): boolean;
  updateBotCli(botAlias: string, cliType: string, cliPath: string): Promise<BotSummary>;
  updateBotWorkdir(botAlias: string, workingDir: string, options?: UpdateBotWorkdirOptions): Promise<BotSummary>;
  addBot(input: CreateBotInput): Promise<BotSummary>;
  renameBot(botAlias: string, newAlias: string): Promise<BotSummary>;
  removeBot(botAlias: string, options?: RemoveBotOptions): Promise<RemoveBotResult>;
  startBot(botAlias: string): Promise<BotSummary>;
  stopBot(botAlias: string): Promise<BotSummary>;
  archiveBot(botAlias: string): Promise<BotSummary>;
  unarchiveBot(botAlias: string): Promise<BotSummary>;
  getCliParams(botAlias: string, cliType?: CliType): Promise<CliParamsPayload>;
  updateCliParam(botAlias: string, key: string, value: unknown, cliType?: string): Promise<CliParamsPayload>;
  updateCliSelection(botAlias: string, selection: CliSelectionRequest): Promise<CliParamsPayload>;
  /** Services and official accounts of the local agents; administrators only. `fresh` asks the agents again. */
  getAgentProviders(fresh?: boolean): Promise<AgentProviderOverview>;
  checkAgentProvider(input: AgentProviderCheckInput): Promise<AgentProviderOffer>;
  createAgentProvider(input: AgentProviderInput): Promise<AgentProviderChange>;
  updateAgentProvider(providerId: string, input: AgentProviderInput): Promise<AgentProviderChange>;
  deleteAgentProvider(providerId: string): Promise<AgentProviderChange>;
  setAgentProviderAgents(providerId: string, agentIds: string[]): Promise<AgentProviderChange>;
  testAgentProvider(providerId: string, agentId: string): Promise<AgentProviderOverview>;
  setAgentDefaultProvider(agentId: string, providerId: string): Promise<AgentProviderChange>;
  /** Every agent but Codex asks its questions in the terminal `terminalOwnerId`. */
  startAgentSignIn(agentId: string, terminalOwnerId?: string): Promise<AgentProviderOverview>;
  cancelAgentSignIn(agentId: string): Promise<AgentProviderOverview>;
  /** Asks one source what it has of a missing agent and how fast the host gets it, which takes a few seconds. */
  checkAgentSource(agentId: string, source: string): Promise<AgentSourceOffer>;
  startAgentInstall(agentId: string, source: string): Promise<AgentProviderOverview>;
  /** Also forgets an install that failed. */
  cancelAgentInstall(agentId: string): Promise<AgentProviderOverview>;
  resetCliParams(botAlias: string, cliType?: string): Promise<CliParamsPayload>;
  getTunnelStatus(): Promise<TunnelSnapshot>;
  startTunnel(): Promise<TunnelSnapshot>;
  stopTunnel(): Promise<TunnelSnapshot>;
  restartTunnel(): Promise<TunnelSnapshot>;
  getStorageMigrationSnapshot(): Promise<StorageMigrationSnapshot>;
  previewStorageMigration(targetRoot: string): Promise<StorageMigrationPreview>;
  startStorageMigration(planId: string, confirmStopAllAgents: boolean): Promise<StorageMigrationStatus>;
  retryStorageMigrationCleanup(): Promise<StorageMigrationStatus>;
}
