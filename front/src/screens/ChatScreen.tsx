import { useFilePreviewLoader } from "../hooks/useFilePreviewLoader";
import type { MobileFilePreviewRequest } from "../hooks/useMobileFilePreview";
import type { HtmlPreviewHandle } from "../utils/filePreview";
import { ChatTranslationControl } from "../components/ChatTranslationControl";
import { buildDisplayContextUsage } from "../chat/displayContextUsage";
import { applyUserTranslationUpdate, mergeMessageTranslation, translatedMessageText } from "../utils/chatTranslation";
import { parseUserMessageDisplay } from "../utils/chatUserMessage";
import {
  forwardRef,
  memo,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type MouseEvent as ReactMouseEvent,
  type CSSProperties,
  type ReactNode,
  type RefObject,
  type TouchEvent as ReactTouchEvent,
  type WheelEvent as ReactWheelEvent,
} from "react";
import { clsx } from "clsx";
import { CheckCheck, ChevronDown, ChevronUp, CircleAlert, Copy, LoaderCircle, Paperclip, Trash2, X } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import { ChatActionBar } from "../components/ChatActionBar";
import { isLegacyDefaultOption, normalizeCustomValue } from "../components/CustomOptionSelect";
import { CodexVoiceBar } from "../components/CodexVoiceBar";
import { ChatComposer, type ChatComposerHandle, type ChatComposerModelOption, type ChatComposerUploadProgress } from "../components/ChatComposer";
import { ChatSplitColumns, revealSplitChatRow } from "../components/ChatSplitColumns";
import { ChatConfirmDialog } from "../components/ChatConfirmDialog";
import { ChatFinalAnswerActions } from "../components/ChatFinalAnswerActions";
import { ReadAloudContext } from "../components/ChatReadAloudButton";
import { ChatMessageMeta } from "../components/ChatMessageMeta";
import { ChatMarkdownMessage, preloadChatMarkdown } from "../components/ChatMarkdownMessage";
import { ChatPlainTextMessage } from "../components/ChatPlainTextMessage";
import { ClusterTeamPanel } from "../components/ClusterTeamPanel";
import { ChatInSessionSearchBar, type ChatInSessionSearchBarHandle } from "../components/ChatInSessionSearchBar";
import { ConversationHistoryPanel, type ConversationHistoryPanelTab } from "../components/ConversationHistoryPanel";
import { BotChatTranslationSettings } from "../components/BotChatTranslationSettings";
import { FilePreviewDialog } from "../components/FilePreviewDialog";
import { EndlessTypingLabel, CliTranscript } from "../components/CliTranscript";
import { ImmersiveToggleButton } from "../components/ImmersiveToggleButton";
import { PlanDraftCard } from "../components/PlanDraftCard";
import { ChatAttachmentImageContext, ChatAttachmentImageTile, type ChatAttachmentImageLoader } from "../components/ChatAttachmentImage";
import { isChatAttachmentImagePath } from "../services/chatAttachmentImages";
import { isChatStreamIncompleteError } from "../services/chatStreamError";
import { WebApiClientError } from "../services/types";
import type {
  AgentSummary,
  BotOverview,
  ChatAttachmentUploadResult,
  ChatQueueInput,
  ChatQueueMessage,
  ChatQueueState,
  ChatSessionSummary,
  ChatSessionList,
  ClusterAgentTask,
  ClusterSlotStatus,
  ClusterTeam,
  ClusterTaskStatus,
  ChatMessage,
  ChatMessageContextUsage,
  ChatExecutionMode,
  ChatSendOptions,
  ChatStatusUpdate,
  CliParamsPayload,
  DeepSeekProviderOption,
  ChatTraceEvent,
  ConversationSearchHit,
  ConversationSelectResult,
  ConversationSummary,
  FavoriteAnswerItem,
  FileReadResult,
  HistorySnapshotResult,
  CliType,
  PromptPreset,
  SteerMessageResult,
  VoiceTaskBinding,
} from "../services/types";
import type { WebBotClient } from "../services/webBotClient";
import { delightMotion, resolveMotionProps } from "../motion/premiumMotion";
import { resolvePreviewFilePath } from "../utils/fileLinks";
import { copyText } from "../utils/clipboard";
import { botDisplayName } from "../utils/botDisplayName";
import { buildConversationMarkdown, conversationExportFilename, downloadTextFile } from "../utils/conversationExport";
import { CONVERSATION_CREATED_EVENT, isConversationCreatedEvent, type ConversationCreatedDetail } from "../utils/conversationEvents";
import { isAbortError } from "../utils/errorMessage";
import { confirmLargeFileUploads } from "../utils/fileUploadConfirmation";
import {
  getFilePreviewStatusText,
  isFilePreviewFullyLoaded,
  isFilePreviewTooLarge,
} from "../utils/filePreview";
import type { BotActivityChange } from "../app/botActivity";
import { watchChatActivity } from "../services/watchChatActivity";
import type { ChatWorkbenchStatus } from "../workbench/workbenchTypes";
import { extractPlanDraft, extractPlanTitle, stripPlanDraftTags } from "../utils/planDraft";
import {
  buildCliTranscriptEntries,
  traceDetailKey,
} from "../utils/cliTranscript";
import { fallbackAgents } from "../utils/defaultAgents";
import { compactCompletedMessageMeta, mergeMessageMeta } from "../utils/chatMessageMeta";
import { useChatHistorySync } from "../hooks/useChatHistorySync";
import { useCodexVoiceSession } from "../workbench/useCodexVoiceSession";
import { useChatStreamBatcher } from "../hooks/useChatStreamBatcher";
import { FRONTEND_FEATURE_FLAGS } from "../app/featureFlags";
import { DynamicVirtualList, type DynamicVirtualListHandle } from "../components/virtual/DynamicVirtualList";
import {
  reduceChatStreamBatch,
  type ChatStreamInputEvent,
  type ChatStreamRenderEvent,
} from "../stream/chatStreamBatch";
import { ChatMarksContext, type ChatTranscript } from "../chat/chatHost";
import { HistoryRevisionState } from "../chat/historyDeltaState";
import { resolveMessageVirtualKey } from "../chat/messageVirtualKey";
import {
  applyChatDomHighlights,
  buildInSessionSearchMatches,
  clearChatDomHighlights,
  type InSessionSearchMatch,
} from "../utils/chatSearch";
import { ThemeIllustrationLayer } from "../theme/ThemeIllustrationLayer";
import {
  findActiveAssistantIndex,
  upsertActiveAssistantMessage,
  updateActiveAssistantMessage,
  type ActiveAssistantTarget,
} from "../chat/activeChatTurn";

type Props = {
  botAlias: string;
  accountId?: string;
  client: WebBotClient;
  readOnly?: boolean;
  readOnlyReason?: string;
  disabledReason?: string;
  allowTrace?: boolean;
  isVisible?: boolean;
  isImmersive?: boolean;
  embedded?: boolean;
  enterToSend?: boolean;
  focused?: boolean;
  onToggleFocus?: () => void;
  onToggleImmersive?: () => void;
  onUnreadResult?: (botAlias: string, completedAt?: string, unread?: boolean) => void;
  onBotActivityChange?: (botAlias: string, activity: BotActivityChange) => void;
  onWorkbenchStatusChange?: (status: ChatWorkbenchStatus) => void;
  onInitialLoadSettled?: () => void;
  /** Follows the visible chat's messages, including the execution details of a running turn. */
  onTranscriptChange?: (transcript: ChatTranscript) => void;
  onRequestDesktopPreview?: (path: string) => void;
  /** Opens a file the way the workbench file tree does; chat attachments use it. */
  onRequestDesktopOpenFile?: (path: string) => void;
  mobilePreviewOpen?: boolean;
  onRequestMobilePreview?: (request: MobileFilePreviewRequest) => void;
  onDraftTargetChange?: (target: ChatComposerHandle | null) => void;
  onOpenGlobalPromptSettings?: () => void;
  onOpenBotSettings?: () => void;
  mobileLayout?: boolean;
};

type ClusterTeamViewSnapshot = {
  team: ClusterTeam;
  capacity: number;
  tasks?: ClusterAgentTask[];
  slots?: ClusterSlotStatus[];
};

type PendingChatAttachment = ChatAttachmentUploadResult & {
  id: string;
};

// The host starts a waiting message as soon as the current turn ends; look for that turn soon.
const QUEUED_TURN_FOLLOW_UP_DELAY_MS = 400;

/** Refusals of a direct send before its turn exists; the message is queued on the host instead. */
function isAdmissionRejection(code: unknown) {
  return code === "bot_chat_capacity" || code === "session_busy" || code === "chat_catalog_busy";
}

type LegacyQueuedChatMessage = {
  text: string;
  attachments: PendingChatAttachment[];
};

function hasWaitingQueuedMessage(queue?: ChatQueueState | null) {
  return queue?.message?.status === "queued";
}

type ActiveTurnBinding = {
  localAssistantId: string;
  turnId: string;
  assistantMessageId: string;
  codexServer: boolean;
  streamStartedAtMs: number;
};

type TraceLoadEntry = { loading: boolean; error?: string };

type ChatMessageRowModel = {
  item: ChatMessage;
  displayContextUsage?: ChatMessageContextUsage;
  messageClientStateKey: string;
  planDraft: string;
  favorite: boolean;
  canContinue: boolean;
  /** The last answer in the transcript; earlier answers keep their action rows quiet. */
  latestAnswer: boolean;
  searchMatched?: boolean;
  searchActive?: boolean;
  deletedAttachmentKeys: Record<string, boolean>;
  deletingAttachmentKeys: Record<string, boolean>;
};

const EMPTY_ATTACHMENT_STATE: Record<string, boolean> = {};

const ACTIVE_CHAT_POLL_INTERVAL_MS = 1000;
const INITIAL_IDLE_CHAT_POLL_DELAY_MS = 5000;
const IDLE_CHAT_POLL_INTERVAL_MS = 10_000;
const CLUSTER_TASK_POLL_INTERVAL_MS = 1200;
const SSE_STALL_RECOVERY_DELAY_MS = 2500;
// Repeated stalls back off, so a slow or buffered link is not loaded with recovery requests.
const SSE_STALL_RECOVERY_MAX_DELAY_MS = 10_000;
// While the server pushes `chat_sync` hints, timers are only the fallback for a missed hint.
const SSE_STALL_RECOVERY_PUSH_MAX_DELAY_MS = 30_000;
const ACTIVE_CHAT_POLL_PUSH_FALLBACK_MS = 5000;
const IDLE_CHAT_POLL_PUSH_FALLBACK_MS = 60_000;
const CLUSTER_TASK_POLL_PUSH_FALLBACK_MS = 5000;
// The page that streamed a turn already holds its result; skip the hint about that turn ending.
const LOCAL_TURN_SYNC_HINT_QUIET_MS = 2000;
// A sync that has not answered for this long no longer holds back the next one.
const CHAT_SYNC_IN_FLIGHT_LIMIT_MS = 10_000;
// State fetched this recently is not fetched again just because the hint socket connected.
const CHAT_SYNC_CATCH_UP_MIN_AGE_MS = 5000;
const TRACE_EVENT_DETAIL_RETRIES = 2;
const TRACE_EVENT_DETAIL_RETRY_DELAY_MS = 700;
const TRACE_EVENT_DETAIL_CACHE_MAX_ENTRIES = 40;
const TRACE_EVENT_DETAIL_CACHE_MAX_CHARS = 8_000_000;
const MODEL_OPTION_NONE = "none";
const REVEAL_SCROLL_MAX_FRAMES = 6;
const REVEAL_SCROLL_BOTTOM_THRESHOLD_PX = 8;
const CHAT_INITIAL_VISIBLE_TURNS = 2;
const CHAT_HISTORY_TOP_THRESHOLD_PX = 24;
const CHAT_VIRTUALIZATION_THRESHOLD = 40;
const CHAT_LONG_USER_MESSAGE_THRESHOLD = 4_000;
const CHAT_LONG_USER_MESSAGE_PREVIEW_LENGTH = 2_000;
// The embedded transcript is capped at max-w-5xl (1024px); leave room for gutters before offering two columns.
const CHAT_SPLIT_MIN_WIDTH_PX = 1100;
const USER_SCROLL_KEYS = new Set(["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End", " ", "Spacebar"]);

function useDocumentVisible() {
  const [visible, setVisible] = useState(() => (
    typeof document === "undefined" || document.visibilityState !== "hidden"
  ));
  useEffect(() => {
    const handleVisibilityChange = () => setVisible(document.visibilityState !== "hidden");
    document.addEventListener("visibilitychange", handleVisibilityChange);
    handleVisibilityChange();
    return () => document.removeEventListener("visibilitychange", handleVisibilityChange);
  }, []);
  return visible;
}

function storageScopePrefix(accountId?: string) {
  const normalized = accountId?.trim();
  return normalized ? `${normalized}.` : "";
}

function activeAgentStorageKey(botAlias: string, accountId?: string) {
  return `tcb.activeAgent.${storageScopePrefix(accountId)}${botAlias}`;
}

function planModeStorageKey(botAlias: string, accountId: string, sessionId: string) {
  if (sessionId !== "main") return `tcb.webChatPlanMode.${JSON.stringify([accountId, botAlias, sessionId])}`;
  return `tcb.planMode.${storageScopePrefix(accountId)}${botAlias}`;
}

function immersiveButtonPositionStorageKey(botAlias: string, accountId?: string) {
  return `tcb.chatImmersiveButton.${storageScopePrefix(accountId)}${botAlias}`;
}

function favoriteAnswersStorageKey(botAlias: string, accountId?: string) {
  return `tcb.favoriteAnswers.${storageScopePrefix(accountId)}${botAlias}`;
}

function isPlanExecutionPrompt(text: string) {
  const value = text.trimStart();
  return value.startsWith("Please execute the plan. Plan file:") || value.startsWith("请按方案执行。方案文件：");
}

function queuedMessageStorageKey(botAlias: string, agentId: string, accountId: string, sessionId: string) {
  if (sessionId !== "main") return `tcb.webChatQueue.${JSON.stringify([accountId, botAlias, sessionId, agentId])}`;
  return `tcb.queuedMessage.${storageScopePrefix(accountId)}${botAlias}.${agentId || "main"}`;
}

function readStoredPlanMode(key: string) {
  if (typeof window === "undefined") {
    return false;
  }
  return window.localStorage.getItem(key) === "1";
}

function writeStoredPlanMode(key: string, enabled: boolean) {
  if (typeof window === "undefined") {
    return;
  }
  if (enabled) {
    window.localStorage.setItem(key, "1");
    return;
  }
  window.localStorage.removeItem(key);
}

/** Pages used to keep the queue in localStorage; hand a leftover entry back to the composer once. */
function takeLegacyQueuedMessage(key: string): LegacyQueuedChatMessage | null {
  if (typeof window === "undefined") {
    return null;
  }
  const rawValue = window.localStorage.getItem(key);
  if (!rawValue) {
    return null;
  }
  window.localStorage.removeItem(key);
  try {
    const parsed = JSON.parse(rawValue) as { text?: unknown; attachments?: unknown };
    const text = typeof parsed.text === "string" ? parsed.text : "";
    const attachments = Array.isArray(parsed.attachments)
      ? parsed.attachments.filter((attachment): attachment is PendingChatAttachment => (
        attachment
        && typeof attachment.id === "string"
        && typeof attachment.filename === "string"
        && typeof attachment.savedPath === "string"
        && typeof attachment.size === "number"
      ))
      : [];
    return buildComposedMessageText(text, attachments) ? { text, attachments } : null;
  } catch {
    return null;
  }
}

function agentOptions(agentId?: string, executionMode?: ChatExecutionMode): { agentId?: string; executionMode?: ChatExecutionMode } | undefined {
  const options = {
    ...(agentId && agentId !== "main" ? { agentId } : {}),
  };
  return Object.keys(options).length > 0 ? options : undefined;
}

function getScopedOverview(client: WebBotClient, botAlias: string, agentId: string, executionMode?: ChatExecutionMode) {
  const options = agentOptions(agentId, executionMode);
  return options ? client.getBotOverview(botAlias, options) : client.getBotOverview(botAlias);
}

function listScopedMessages(client: WebBotClient, botAlias: string, agentId: string, executionMode?: ChatExecutionMode) {
  const options = agentOptions(agentId, executionMode);
  return options ? client.listMessages(botAlias, options) : client.listMessages(botAlias);
}

function listScopedMessageDelta(
  client: WebBotClient,
  botAlias: string,
  afterId: string,
  limit: number,
  agentId: string,
  executionMode?: ChatExecutionMode,
  revision?: number,
  cursor?: string,
) {
  const options = {
    ...(agentOptions(agentId, executionMode) || {}),
    ...(typeof revision === "number" && Number.isFinite(revision) && revision >= 0 ? { revision } : {}),
    ...(cursor ? { cursor } : {}),
  };
  return Object.keys(options).length > 0
    ? client.listMessageDelta(botAlias, afterId, limit, options)
    : client.listMessageDelta(botAlias, afterId, limit);
}

function getScopedMessageTrace(client: WebBotClient, botAlias: string, messageId: string, agentId: string, executionMode?: ChatExecutionMode) {
  const options = agentOptions(agentId, executionMode);
  return options
    ? client.getMessageTrace(botAlias, messageId, options)
    : client.getMessageTrace(botAlias, messageId);
}

function listScopedConversations(client: WebBotClient, botAlias: string, query: string, agentId: string, executionMode?: ChatExecutionMode) {
  const options = agentOptions(agentId, executionMode);
  return options
    ? client.listConversations(botAlias, query, options)
    : client.listConversations(botAlias, query);
}

function isMissingClusterRunError(err: unknown) {
  return (
    (err instanceof WebApiClientError && (err.status === 404 || err.code === "cluster_run_not_found"))
    || (err instanceof Error && err.message.includes("未找到集群任务"))
  );
}

function isRetryableNetworkError(err: unknown) {
  if (isAbortError(err)) {
    return false;
  }
  if (err instanceof TypeError) {
    return true;
  }
  return err instanceof Error && (err.name === "TypeError" || err.name === "NetworkError");
}

function selectScopedConversation(client: WebBotClient, botAlias: string, conversationId: string, agentId: string, executionMode?: ChatExecutionMode) {
  const options = agentOptions(agentId, executionMode);
  return options
    ? client.selectConversation(botAlias, conversationId, options)
    : client.selectConversation(botAlias, conversationId);
}

function createScopedConversation(client: WebBotClient, botAlias: string, agentId: string, executionMode?: ChatExecutionMode) {
  const options = agentOptions(agentId, executionMode);
  return options ? client.createConversation(botAlias, "", options) : client.createConversation(botAlias);
}

function deleteScopedConversation(
  client: WebBotClient,
  botAlias: string,
  conversationId: string,
  agentId: string,
  deleteNativeSession: boolean,
  executionMode?: ChatExecutionMode,
) {
  const options = agentOptions(agentId, executionMode);
  return client.deleteConversation(botAlias, conversationId, {
    ...(options || {}),
    deleteNativeSession,
  });
}

function deleteAllScopedConversations(
  client: WebBotClient,
  botAlias: string,
  agentId: string,
  deleteNativeSession: boolean,
  executionMode?: ChatExecutionMode,
) {
  const options = agentOptions(agentId, executionMode);
  return client.deleteAllConversations(botAlias, {
    ...(options || {}),
    deleteNativeSession,
  });
}

/** The model the chat shows: empty means no explicit choice, so the CLI picks its own. */
function toModelOptionValue(value: unknown) {
  return normalizeCustomValue(value);
}

function inferAntigravityModelEffort(model: string, options: string[]) {
  const match = String(model || "").trim().toLowerCase().match(/-(xhigh|max|high|medium|low)$/);
  const effort = match?.[1] || "";
  return options.includes(effort) ? effort : "";
}

function hasPersistedStreamingAssistant(items: ChatMessage[]) {
  return items.some((item) => (
    item.role === "assistant"
    && item.state === "streaming"
  ));
}

function normalizeInactiveStreamingRows(items: ChatMessage[], runtimeActive: boolean) {
  if (runtimeActive) {
    return items;
  }
  return items
    .filter((item) => !(item.role === "assistant" && item.state === "streaming" && !item.text.trim()))
    .map((item) => {
      if (item.role !== "assistant" || item.state !== "streaming") {
        return item;
      }
      return {
        ...item,
        state: "done" as const,
      };
    });
}

function normalizeActiveEndlessRows(items: ChatMessage[]) {
  const targetIndex = [...items].reverse().findIndex((item) => item.role === "assistant");
  if (targetIndex < 0) {
    return items;
  }
  const index = items.length - 1 - targetIndex;
  const item = items[index];
  const nextItem: ChatMessage = {
    ...item,
    text: item.state === "streaming" ? item.text : "",
    state: "streaming",
    ...(item.meta
      ? { meta: { ...item.meta, completionState: "streaming" } }
      : {}),
  };
  if (areMessageValuesEqual(item, nextItem)) {
    return items;
  }
  const nextItems = items.slice();
  nextItems[index] = nextItem;
  return nextItems;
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

function isCancelledChatCompletion(message: ChatMessage) {
  const completionState = String(message.meta?.completionState || "").trim().toLowerCase();
  return completionState === "cancelled" || completionState === "canceled";
}

function findNewNotifiableTerminalMessage(previousItems: ChatMessage[], nextItems: ChatMessage[]) {
  const previousById = new Map(previousItems.map((item) => [item.id, item]));
  return [...nextItems].reverse().find((item) => {
    if (
      item.role !== "assistant"
      || item.state === "streaming"
      || item.state === "error"
      || isCancelledChatCompletion(item)
      || String(item.meta?.completionState || "").trim().toLowerCase() === "streaming"
    ) {
      return false;
    }
    const previous = previousById.get(item.id);
    return !previous || previous.state === "streaming";
  });
}

function countPersistedHistoryItems(items: ChatMessage[]) {
  return items.length;
}

function chatMessageDisplayTime(item: ChatMessage) {
  if (item.role === "assistant" && item.state !== "streaming" && item.updatedAt) {
    return item.updatedAt;
  }
  return item.createdAt;
}

function resolveStreamStartMs(items: ChatMessage[], elapsedSeconds?: number) {
  const streamingItem = [...items].reverse().find((item) => item.role === "assistant" && item.state === "streaming");
  if (streamingItem?.createdAt) {
    const parsed = Date.parse(streamingItem.createdAt);
    if (!Number.isNaN(parsed)) {
      return parsed;
    }
  }
  if (typeof elapsedSeconds === "number") {
    return Date.now() - elapsedSeconds * 1000;
  }
  return Date.now();
}

function buildComposedMessageText(text: string, attachments: PendingChatAttachment[]) {
  const trimmedText = text.trim();
  const attachmentBlock = attachments
    .map((attachment) => `Attachment path: ${attachment.savedPath}`)
    .join("\n");

  if (trimmedText && attachmentBlock) {
    return `${trimmedText}\n\n${attachmentBlock}`;
  }
  return trimmedText || attachmentBlock;
}

function previewLongUserMessage(text: string) {
  if (text.length <= CHAT_LONG_USER_MESSAGE_PREVIEW_LENGTH) {
    return text;
  }
  const preferredBreak = text.lastIndexOf("\n", CHAT_LONG_USER_MESSAGE_PREVIEW_LENGTH);
  const end = preferredBreak >= CHAT_LONG_USER_MESSAGE_PREVIEW_LENGTH * 0.65
    ? preferredBreak
    : CHAT_LONG_USER_MESSAGE_PREVIEW_LENGTH;
  return `${text.slice(0, end).trimEnd()}\n\n…`;
}

function getRenderedAttachmentStateKey(messageId: string, savedPath: string) {
  return `${messageId}|${savedPath}`;
}

function getMessageClientStateKey(item: ChatMessage) {
  const renderKey = item.meta?.renderKey || "";
  if (item.state === "streaming" && renderKey) {
    return `render|${renderKey}`;
  }
  const provider = item.meta?.nativeSource?.provider || "";
  const sessionId = item.meta?.nativeSource?.sessionId || "";
  if (item.role === "assistant" && (provider || sessionId) && item.createdAt) {
    return [
      item.role,
      provider,
      sessionId,
      item.createdAt,
    ].join("|");
  }
  return `${item.role}|${item.id}`;
}

function getMessageTurnRoleKey(item: ChatMessage) {
  if (item.role === "user") {
    return "";
  }
  const turnId = String(item.turnId || "").trim();
  return turnId ? `${item.role}|${turnId}` : "";
}

function getMessageIdKey(item: ChatMessage) {
  const id = String(item.id || "").trim();
  return id ? `${item.role}|${id}` : "";
}

function getMessageContentKey(item: ChatMessage) {
  if (item.role === "system" || item.role === "user" || item.state === "streaming") {
    return "";
  }

  const createdAt = String(item.createdAt || "").trim();
  const text = String(item.text || "").trim();
  return createdAt && text ? `${item.role}|${createdAt}|${text}` : "";
}

function getMessageDedupeKeys(item: ChatMessage) {
  return [
    getMessageTurnRoleKey(item) ? `turn:${getMessageTurnRoleKey(item)}` : "",
    getMessageIdKey(item) ? `id:${getMessageIdKey(item)}` : "",
    getMessageClientStateKey(item) ? `client:${getMessageClientStateKey(item)}` : "",
    getMessageContentKey(item) ? `content:${getMessageContentKey(item)}` : "",
  ].filter(Boolean);
}

function addMessageIndexEntry(index: Map<string, ChatMessage>, key: string, item: ChatMessage) {
  if (key && !index.has(key)) {
    index.set(key, item);
  }
}

function mergeDuplicateMessage(previousItem: ChatMessage, item: ChatMessage) {
  const mergedMeta = mergeMessageMeta(previousItem.meta, item.meta);
  const nextElapsedSeconds = typeof item.elapsedSeconds === "number" ? item.elapsedSeconds : previousItem.elapsedSeconds;
  const nextState = item.state ?? previousItem.state;
  const mergedItem = {
    ...previousItem,
    ...item,
    ...mergeMessageTranslation(previousItem, item),
    ...(typeof nextState !== "undefined" ? { state: nextState } : {}),
    ...(typeof nextElapsedSeconds === "number" ? { elapsedSeconds: nextElapsedSeconds } : {}),
    ...(mergedMeta ? { meta: mergedMeta } : {}),
  };
  return areMessageValuesEqual(previousItem, mergedItem) ? previousItem : mergedItem;
}

function favoriteItemsByMessageKey(items: FavoriteAnswerItem[]) {
  const next = new Map<string, FavoriteAnswerItem>();
  for (const item of items) {
    if (item.messageKey) {
      next.set(item.messageKey, item);
    }
  }
  return next;
}

function readLegacyFavoriteAnswerKeys(botAlias: string, accountId?: string) {
  if (typeof window === "undefined") {
    return [];
  }
  const storageKey = favoriteAnswersStorageKey(botAlias, accountId);
  try {
    const rawValue = window.localStorage.getItem(storageKey);
    const parsed = rawValue ? JSON.parse(rawValue) : [];
    return Array.isArray(parsed)
      ? parsed.filter((item): item is string => typeof item === "string" && item.length > 0)
      : [];
  } catch {
    window.localStorage.removeItem(storageKey);
    return [];
  }
}

function removeLegacyFavoriteAnswerKeys(botAlias: string, accountId?: string) {
  if (typeof window === "undefined") {
    return;
  }
  window.localStorage.removeItem(favoriteAnswersStorageKey(botAlias, accountId));
}

function favoriteAnswerInputForMessage(
  item: ChatMessage,
  messageKey: string,
  conversations: ConversationSummary[],
) {
  const conversationId = item.conversationId || resolveActiveConversationId(conversations, [item]);
  const conversation = conversations.find((entry) => entry.id === conversationId);
  return {
    conversationId,
    messageId: item.id,
    messageKey,
    turnId: item.turnId || "",
    title: conversation?.title || "",
    preview: item.text,
    answerText: item.text,
  };
}

function resolveActiveConversationId(conversations: ConversationSummary[], items: ChatMessage[]) {
  return (
    conversations.find((conversation) => conversation.active)?.id
    || conversations[0]?.id
    || items.find((item) => item.conversationId)?.conversationId
    || ""
  );
}

function latestVoiceTaskBinding(items: ChatMessage[], runningReply?: BotOverview["runningReply"] | null) {
  const fromHistory = [...items].reverse().find((item) => item.role === "assistant")?.meta?.voice;
  return fromHistory || runningReply?.voice || null;
}

function voiceTaskTurnId(binding: VoiceTaskBinding | null, activeTurn?: ActiveTurnBinding | null) {
  return binding?.tcbTurnId || activeTurn?.turnId || "";
}

function steerResultMessage(result: ChatMessage | SteerMessageResult, fallbackTurnId: string): ChatMessage | null {
  if ("role" in result && "id" in result && "text" in result) {
    return result.turnId || !fallbackTurnId ? result : { ...result, turnId: fallbackTurnId };
  }
  const message = (result as SteerMessageResult).message;
  if (!message) {
    return null;
  }
  return message.turnId || !fallbackTurnId ? message : { ...message, turnId: fallbackTurnId };
}

function createVoiceRequestId() {
  return typeof crypto?.randomUUID === "function"
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function historyScopeForSnapshot(
  botAlias: string,
  agentId: string,
  executionMode: ChatExecutionMode,
  snapshot: HistorySnapshotResult,
  overview: BotOverview | null,
  conversations: ConversationSummary[] = [],
) {
  return {
    botAlias,
    agentId,
    executionMode,
    conversationId: overview?.agents?.find((agent) => agent.id === agentId)?.activeConversationId
      || resolveActiveConversationId(conversations, snapshot.items),
  };
}

function chatTurnStartIndexes(items: readonly ChatMessage[]) {
  if (items.length === 0) {
    return [];
  }
  const starts = [0];
  let currentKey = "";
  let fallbackTurn = 0;

  for (let index = 0; index < items.length; index += 1) {
    const item = items[index];
    const turnId = String(item.turnId || "").trim();
    let nextKey = currentKey;
    if (turnId) {
      nextKey = `turn:${turnId}`;
    } else if (item.role === "user") {
      fallbackTurn += 1;
      nextKey = `fallback:${fallbackTurn}`;
    } else if (!nextKey) {
      nextKey = "leading";
    }

    if (!currentKey) {
      currentKey = nextKey;
      continue;
    }
    if (currentKey === "leading" && nextKey !== "leading") {
      currentKey = nextKey;
      continue;
    }
    if (item.role !== "user" && turnId && currentKey.startsWith("fallback:")) {
      currentKey = nextKey;
      continue;
    }
    if (nextKey !== currentKey) {
      starts.push(index);
      currentKey = nextKey;
    }
  }
  return starts;
}

function resolveChatTurnWindow(items: readonly ChatMessage[], requestedVisibleTurns: number) {
  const starts = chatTurnStartIndexes(items);
  const totalTurns = starts.length;
  if (totalTurns === 0) {
    return { startIndex: 0, totalTurns: 0, visibleTurns: 0, hiddenTurns: 0 };
  }
  const visibleTurns = Math.min(totalTurns, Math.max(1, Math.floor(requestedVisibleTurns)));
  const hiddenTurns = totalTurns - visibleTurns;
  return {
    startIndex: starts[hiddenTurns] ?? 0,
    totalTurns,
    visibleTurns,
    hiddenTurns,
  };
}

function visibleTurnCountForMessage(items: readonly ChatMessage[], messageIndex: number) {
  const starts = chatTurnStartIndexes(items);
  if (starts.length === 0 || messageIndex < 0) {
    return CHAT_INITIAL_VISIBLE_TURNS;
  }
  let targetTurnIndex = 0;
  for (let index = 1; index < starts.length; index += 1) {
    if (starts[index] > messageIndex) {
      break;
    }
    targetTurnIndex = index;
  }
  return Math.max(CHAT_INITIAL_VISIBLE_TURNS, starts.length - targetTurnIndex);
}

type TraceEventDetailCache = Map<string, { event: ChatTraceEvent; chars: number }>;

/** Keeps recently opened full trace events so reopening an entry does not download it again. */
function rememberTraceEventDetail(cache: TraceEventDetailCache, key: string, event: ChatTraceEvent, chars: number) {
  cache.delete(key);
  cache.set(key, { event, chars });
  let total = 0;
  for (const entry of cache.values()) {
    total += entry.chars;
  }
  for (const [oldestKey, entry] of cache) {
    if (cache.size <= 1 || (cache.size <= TRACE_EVENT_DETAIL_CACHE_MAX_ENTRIES && total <= TRACE_EVENT_DETAIL_CACHE_MAX_CHARS)) {
      break;
    }
    cache.delete(oldestKey);
    total -= entry.chars;
  }
}

function appendTraceToMessage(item: ChatMessage, traceEvent: ChatTraceEvent): ChatMessage {
  const meta = mergeMessageMeta(item.meta, { trace: [traceEvent], traceVersion: 1 });
  // A repeated event leaves the trace array as it was; keep the row as it was too.
  if (item.meta?.trace && meta?.trace === item.meta.trace && areMessageValuesEqual(item.meta, meta)) {
    return item;
  }
  return {
    ...item,
    meta,
  };
}

function updateMessageById(
  items: ChatMessage[],
  messageId: string,
  updater: (item: ChatMessage) => ChatMessage,
) {
  const index = items.findIndex((item) => item.id === messageId);
  if (index < 0) {
    return items;
  }

  const current = items[index];
  const next = updater(current);
  if (next === current) {
    return items;
  }

  const nextItems = items.slice();
  nextItems[index] = next;
  return nextItems;
}

function updateMessageByClientStateKey(
  items: ChatMessage[],
  messageClientStateKey: string,
  updater: (item: ChatMessage) => ChatMessage,
) {
  const index = items.findIndex((item) => getMessageClientStateKey(item) === messageClientStateKey);
  if (index < 0) {
    return items;
  }

  const current = items[index];
  const next = updater(current);
  if (next === current) {
    return items;
  }

  const nextItems = items.slice();
  nextItems[index] = next;
  return nextItems;
}

function updateMessageByIdOrClientStateKey(
  items: ChatMessage[],
  messageId: string,
  messageClientStateKey: string,
  updater: (item: ChatMessage) => ChatMessage,
) {
  const updatedById = updateMessageById(items, messageId, updater);
  if (updatedById !== items) {
    return updatedById;
  }
  return updateMessageByClientStateKey(items, messageClientStateKey, updater);
}

export function applyChatStreamEvents(
  items: ChatMessage[],
  events: readonly ChatStreamRenderEvent[],
  activeSendVersion: number,
) {
  let nextItems = items;
  let copied = false;
  const assistantIndexes = new Map<string, number>();
  const pendingTextByIndex = new Map<number, string[]>();

  const updateAtIndex = (index: number, updater: (item: ChatMessage) => ChatMessage) => {
    if (index < 0) {
      return;
    }
    const current = nextItems[index];
    const next = updater(current);
    if (next === current) {
      return;
    }
    if (!copied) {
      nextItems = nextItems.slice();
      copied = true;
    }
    nextItems[index] = next;
  };

  const assistantIndexFor = (event: ChatStreamRenderEvent) => {
    const cacheKey = `${event.turnId || ""}:${event.assistantMessageId || ""}:${event.assistantId}:${event.streamStartedAtMs}`;
    let index = assistantIndexes.get(cacheKey);
    if (typeof index !== "number") {
      index = findActiveAssistantIndex(nextItems, {
        localAssistantId: event.assistantId,
        assistantMessageId: event.assistantMessageId,
        turnId: event.turnId,
        streamStartedAtMs: event.streamStartedAtMs,
      });
      assistantIndexes.set(cacheKey, index);
    }
    return index;
  };

  const updateAssistant = (
    event: ChatStreamRenderEvent,
    updater: (item: ChatMessage) => ChatMessage,
  ) => {
    updateAtIndex(assistantIndexFor(event), updater);
  };

  const materializePendingText = (index: number) => {
    const pending = pendingTextByIndex.get(index);
    if (!pending || pending.length === 0) {
      return;
    }
    pendingTextByIndex.delete(index);
    const appendedText = pending.join("");
    if (!appendedText) {
      return;
    }
    updateAtIndex(index, (item) => ({
      ...item,
      text: item.text + appendedText,
    }));
  };

  for (const event of events) {
    if (event.sendVersion !== activeSendVersion) {
      continue;
    }
    if (event.kind === "chunk") {
      const index = assistantIndexFor(event);
      if (index >= 0) {
        const pending = pendingTextByIndex.get(index) || [];
        pending.push(event.chunk);
        pendingTextByIndex.set(index, pending);
        updateAtIndex(index, (item) => item.state === "streaming"
          ? item
          : { ...item, state: "streaming" });
      }
      continue;
    }
    if (event.kind === "status") {
      const { status } = event;
      nextItems = applyUserTranslationUpdate(nextItems, event.userMessageId, status);
      if (status.turnId || status.assistantMessageId) {
        updateAssistant(event, (item) => ({
          ...item,
          ...(status.assistantMessageId ? { id: status.assistantMessageId } : {}),
          ...(status.turnId ? { turnId: status.turnId } : {}),
        }));
      }
      if (status.contextUsage) {
        updateAssistant(event, (item) => ({
          ...item,
          state: "streaming",
          meta: mergeMessageMeta(item.meta, { contextUsage: status.contextUsage }),
        }));
      }
      if (typeof status.replaceText === "string") {
        const index = assistantIndexFor(event);
        materializePendingText(index);
        updateAtIndex(index, (item) => ({
          ...item,
          text: status.replaceText || "",
          state: "streaming",
        }));
      } else if (typeof status.previewText === "string" && status.previewText.trim()) {
        const index = assistantIndexFor(event);
        materializePendingText(index);
        updateAtIndex(index, (item) => (
          item.text.trim()
            ? item
            : { ...item, text: status.previewText || "", state: "streaming" }
        ));
      }
      continue;
    }
    if (event.kind === "trace") {
      const index = assistantIndexFor(event);
      const canUseTracePreview = event.trace.kind === "commentary"
        && Boolean(event.trace.summary.trim())
        && !event.usingPreviewReplace;
      if (canUseTracePreview) {
        materializePendingText(index);
      }
      updateAtIndex(index, (item) => {
        const nextItem = appendTraceToMessage(item, event.trace);
        const canUsePreview = canUseTracePreview
          && !item.text.trim();
        return canUsePreview
          ? { ...nextItem, text: event.trace.summary, state: "streaming" }
          : nextItem;
      });
      continue;
    }
  }

  for (const index of pendingTextByIndex.keys()) {
    materializePendingText(index);
  }

  return nextItems;
}

function comparableObjectKeys(value: Record<string, unknown>) {
  return Object.keys(value)
    .filter((key) => typeof value[key] !== "undefined")
    .sort();
}

function areMessageValuesEqual(left: unknown, right: unknown): boolean {
  if (Object.is(left, right)) {
    return true;
  }
  if (left === null || right === null || typeof left !== "object" || typeof right !== "object") {
    return false;
  }
  if (Array.isArray(left) || Array.isArray(right)) {
    if (!Array.isArray(left) || !Array.isArray(right) || left.length !== right.length) {
      return false;
    }
    return left.every((item, index) => areMessageValuesEqual(item, right[index]));
  }

  const leftRecord = left as Record<string, unknown>;
  const rightRecord = right as Record<string, unknown>;
  const leftKeys = comparableObjectKeys(leftRecord);
  const rightKeys = comparableObjectKeys(rightRecord);
  if (leftKeys.length !== rightKeys.length) {
    return false;
  }
  return leftKeys.every((key, index) => key === rightKeys[index] && areMessageValuesEqual(leftRecord[key], rightRecord[key]));
}

function persistedMessageRevision(item: ChatMessage): number | undefined {
  const revision = item.revision;
  return typeof revision === "number" && Number.isSafeInteger(revision) && revision > 0
    ? revision
    : undefined;
}

function canReusePersistedMessage(
  previousItem: ChatMessage,
  incomingItem: ChatMessage,
  preserveStreaming: boolean,
): boolean {
  if (previousItem.id !== incomingItem.id || previousItem.role !== incomingItem.role) {
    return false;
  }
  const previousRevision = persistedMessageRevision(previousItem);
  const incomingRevision = persistedMessageRevision(incomingItem);
  if (previousRevision === undefined || previousRevision !== incomingRevision) {
    return false;
  }
  return !preserveStreaming || previousItem.state === incomingItem.state;
}

export function mergeMessagesPreservingClientState(previousItems: ChatMessage[], nextItems: ChatMessage[], preserveStreaming = false) {
  if (preserveStreaming) {
    const incomingIds = new Set(nextItems.map((item) => item.id));
    const incomingTurns = new Set(nextItems.map(getMessageTurnRoleKey).filter(Boolean));
    const streamingTurns = new Set(previousItems.filter((item) => item.state === "streaming").map((item) => item.turnId).filter(Boolean));
    nextItems = [...nextItems, ...previousItems.filter((item) => (
      (item.state === "streaming" || (item.turnId && streamingTurns.has(item.turnId)) || /^user-\d+$/.test(item.id))
      && !incomingIds.has(item.id) && !(item.turnId && incomingTurns.has(getMessageTurnRoleKey(item)))
    ))];
  }
  if (previousItems.length === 0 || nextItems.length === 0) {
    return nextItems;
  }

  const previousById = new Map<string, ChatMessage>();
  const previousByClientStateKey = new Map<string, ChatMessage>();
  const previousByTurnRoleKey = new Map<string, ChatMessage>();
  for (const item of previousItems) {
    addMessageIndexEntry(previousById, item.id, item);
    addMessageIndexEntry(previousByClientStateKey, getMessageClientStateKey(item), item);
    addMessageIndexEntry(previousByTurnRoleKey, getMessageTurnRoleKey(item), item);
  }

  const mergedItems = nextItems.map((item) => {
    const previousItem = previousById.get(item.id)
      || previousByClientStateKey.get(getMessageClientStateKey(item))
      || previousByTurnRoleKey.get(getMessageTurnRoleKey(item));
    if (!previousItem) {
      return item;
    }

    if (canReusePersistedMessage(previousItem, item, preserveStreaming)) {
      return previousItem;
    }

    const mergedMeta = mergeMessageMeta(previousItem.meta, item.meta);
    const nextElapsedSeconds = typeof item.elapsedSeconds === "number" ? item.elapsedSeconds : previousItem.elapsedSeconds;
    const nextState = item.state ?? previousItem.state;

    const mergedItem = {
      ...item,
      ...mergeMessageTranslation(previousItem, item),
      ...(typeof nextState !== "undefined" ? { state: nextState } : {}),
      ...(typeof nextElapsedSeconds === "number" ? { elapsedSeconds: nextElapsedSeconds } : {}),
      ...(mergedMeta ? { meta: mergedMeta } : {}),
    };
    if (preserveStreaming && (previousItem.state === "streaming" || item.state === "streaming")) {
      return previousItem.state === "streaming"
        ? { ...mergedItem, text: previousItem.text, state: "streaming" as const, ...(mergedMeta ? { meta: mergedMeta } : {}) }
        : { ...mergedItem, text: item.text, state: "streaming" as const, ...(mergedMeta ? { meta: mergedMeta } : {}) };
    }
    return areMessageValuesEqual(previousItem, mergedItem) ? previousItem : mergedItem;
  });

  const seenKeys = new Map<string, number>();
  const dedupedItems: ChatMessage[] = [];
  for (const item of mergedItems) {
    const dedupeKeys = getMessageDedupeKeys(item);
    const existingIndex = dedupeKeys
      .map((key) => seenKeys.get(key))
      .find((index): index is number => typeof index === "number");
    if (typeof existingIndex !== "number") {
      for (const key of dedupeKeys) {
        seenKeys.set(key, dedupedItems.length);
      }
      dedupedItems.push(item);
      continue;
    }

    const previousItem = dedupedItems[existingIndex];
    const mergedItem = mergeDuplicateMessage(previousItem, item);
    dedupedItems[existingIndex] = mergedItem;
    for (const key of [...dedupeKeys, ...getMessageDedupeKeys(mergedItem)]) {
      seenKeys.set(key, existingIndex);
    }
  }

  if (dedupedItems.length === previousItems.length && dedupedItems.every((item, index) => item === previousItems[index])) {
    return previousItems;
  }

  return dedupedItems;
}

type ChatMessageRowProps = {
  item: ChatMessage;
  displayContextUsage?: ChatMessageContextUsage;
  endlessModeActive: boolean;
  endlessRetryAtMs: number | null;
  assistantName: string;
  allowTrace: boolean;
  /** This row's own trace-load state; the whole map would re-render every row on any change. */
  traceLoad?: TraceLoadEntry;
  onLoadMessageTrace: (messageId: string) => void;
  onLoadMessageTraceEvent: (messageId: string, trace: ChatTraceEvent) => Promise<ChatTraceEvent | null>;
  onLoadFullMessageTrace: (messageId: string) => Promise<ChatTraceEvent[] | null>;
  deletedAttachmentKeys: Record<string, boolean>;
  deletingAttachmentKeys: Record<string, boolean>;
  onDeleteAttachment: (messageId: string, savedPath: string) => void;
  onFileLinkClick: (href: string) => void;
  onOpenAttachment: (savedPath: string) => void;
  onTranslationViewChange: (id: string, view: "original" | "translated") => void;
  onRetryAnswerTranslation: (id: string) => Promise<void>;
  onSkipInputTranslation?: (id: string) => Promise<void>;
  onRetryInputTranslation?: (id: string) => Promise<void>;
  onCopyFinalAnswer: (text: string) => boolean | void | Promise<boolean | void>;
  onContinueFinalAnswer?: () => void;
  onFastForward?: (message: ChatMessage) => void;
  onToggleFavoriteAnswer?: (messageKey: string, item: ChatMessage) => void;
  messageClientStateKey: string;
  favorite: boolean;
  canContinue: boolean;
  latestAnswer: boolean;
  searchMatched?: boolean;
  searchActive?: boolean;
  wideMessages: boolean;
  mobileLayout: boolean;
};

const ChatMessageRow = memo(function ChatMessageRow({
  item,
  displayContextUsage,
  endlessModeActive,
  endlessRetryAtMs,
  assistantName,
  allowTrace,
  traceLoad,
  onLoadMessageTrace,
  onLoadMessageTraceEvent,
  onLoadFullMessageTrace,
  deletedAttachmentKeys,
  deletingAttachmentKeys,
  onDeleteAttachment,
  onFileLinkClick,
  onOpenAttachment,
  onCopyFinalAnswer,
  onTranslationViewChange,
  onRetryAnswerTranslation,
  onSkipInputTranslation,
  onRetryInputTranslation,
  onContinueFinalAnswer,
  onFastForward,
  onToggleFavoriteAnswer,
  messageClientStateKey,
  favorite,
  canContinue,
  latestAnswer,
  searchMatched = false,
  searchActive = false,
  wideMessages,
  mobileLayout,
}: ChatMessageRowProps) {
  const reduceMotion = useReducedMotion();
  const marks = useContext(ChatMarksContext);
  const displayText = translatedMessageText(item);
  const [copiedQuestion, setCopiedQuestion] = useState(false);
  const [userMessageExpanded, setUserMessageExpanded] = useState(false);
  const questionCopyFeedbackTimerRef = useRef<number | null>(null);
  useEffect(() => () => {
    if (questionCopyFeedbackTimerRef.current !== null) {
      window.clearTimeout(questionCopyFeedbackTimerRef.current);
    }
  }, []);
  const copyQuestion = async () => {
    if (copiedQuestion) return;
    const result = await onCopyFinalAnswer(displayText);
    if (result === false) return;
    setCopiedQuestion(true);
    if (questionCopyFeedbackTimerRef.current !== null) {
      window.clearTimeout(questionCopyFeedbackTimerRef.current);
    }
    questionCopyFeedbackTimerRef.current = window.setTimeout(() => {
      setCopiedQuestion(false);
      questionCopyFeedbackTimerRef.current = null;
    }, 2000);
  };
  const translationControl = <ChatTranslationControl item={item} onChange={(view) => onTranslationViewChange(item.id, view)} onRetry={() => onRetryAnswerTranslation(item.id)} onSkip={onSkipInputTranslation ? () => onSkipInputTranslation(item.id) : undefined} onRetryInput={onRetryInputTranslation ? () => onRetryInputTranslation(item.id) : undefined} />;
  const handleLoadMessageTrace = useCallback(() => {
    onLoadMessageTrace(item.id);
  }, [item.id, onLoadMessageTrace]);
  const handleLoadTraceEventDetail = useCallback(
    (trace: ChatTraceEvent) => onLoadMessageTraceEvent(item.id, trace),
    [item.id, onLoadMessageTraceEvent],
  );
  const handleLoadFullTrace = useCallback(
    () => onLoadFullMessageTrace(item.id),
    [item.id, onLoadFullMessageTrace],
  );
  const trace = item.meta?.trace;
  const endlessEvents = item.meta?.endlessEvents;
  // Rebuilt only when the trace changes, so text-only stream batches reuse the entries.
  const transcriptEntries = useMemo(
    () => buildCliTranscriptEntries({ trace, endlessEvents }),
    [endlessEvents, trace],
  );

  if (item.role === "system") {
    return (
      <div className="flex justify-center">
        <div className="rounded-lg border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-elevated-bg)] px-4 py-2 text-sm text-[var(--muted)] whitespace-pre-wrap break-all">
          {item.text}
        </div>
      </div>
    );
  }

  const isUser = item.role === "user";
  const isCurrentUserMessage = !isUser || item.author?.isCurrentUser !== false;
  const messageName = isUser ? item.author?.username || "你" : assistantName;
  const messageAlign = isUser && isCurrentUserMessage ? "right" : "left";
  const parsedUserMessage = isUser ? parseUserMessageDisplay(item.text) : null;
  const fullVisibleUserText = isUser ? parseUserMessageDisplay(displayText).visibleText : "";
  const isLongUserMessage = isUser && fullVisibleUserText.length > CHAT_LONG_USER_MESSAGE_THRESHOLD;
  const visibleUserText = isLongUserMessage && !(userMessageExpanded || searchMatched || searchActive)
    ? previewLongUserMessage(fullVisibleUserText)
    : fullVisibleUserText;
  const userAttachments = parsedUserMessage?.attachments || [];
  const isStreamingAssistant = item.role === "assistant" && item.state === "streaming";
  const isAssistant = item.role === "assistant";
  const manuallyStopped = isAssistant && !isStreamingAssistant && isCancelledChatCompletion(item);
  const endlessContinueCount = item.meta?.endlessContinueCount;
  const traceCount = typeof item.meta?.traceCount === "number" ? item.meta.traceCount : trace?.length ?? 0;
  const messageTraceLoadState = traceLoad;
  const traceLoadedCount = typeof item.meta?.traceLoadedCount === "number"
    ? item.meta.traceLoadedCount
    : trace?.length ?? 0;
  const traceLoaded = traceCount <= 0 || traceLoadedCount >= traceCount;
  const hasTrace = allowTrace && isAssistant && traceCount > 0;
  const hasCliTraceTranscript = hasTrace && item.meta?.tracePresentation !== "generic";
  const isEndlessStreamingAssistant = isStreamingAssistant && (endlessModeActive || Boolean(endlessEvents?.length));
  const hasTranscript = isAssistant && (hasCliTraceTranscript || Boolean(endlessEvents?.length) || isEndlessStreamingAssistant);
  const hasFinalAnswerText = item.role === "assistant" && item.state !== "streaming" && Boolean(item.text.trim());
  const usesAssistantAnswerLayout = hasTranscript || (manuallyStopped && !hasFinalAnswerText) || (
    isAssistant
    && item.state !== "streaming"
    && item.state !== "error"
    && Boolean(item.text.trim())
  );
  const canCopyFinalAnswer = hasFinalAnswerText && (item.state === "done" || item.state === "error");
  const canFavoriteFinalAnswer = item.role === "assistant" && item.state === "done" && Boolean(item.text.trim());
  const canStartEndlessMode = canContinue && item.state === "error";
  return (
    <motion.div
      data-message-id={item.id}
      data-message-key={messageClientStateKey}
      className={messageAlign === "right" ? "flex justify-end" : "flex justify-start"}
      {...resolveMotionProps(delightMotion.messagePop, reduceMotion)}
    >
      <div className={wideMessages ? "min-w-0 w-full" : "min-w-0 max-w-[96%] sm:max-w-[90%]"}>
        <ChatMessageMeta
          name={messageName}
          createdAt={chatMessageDisplayTime(item)}
          align={messageAlign}
          contextUsage={isStreamingAssistant ? displayContextUsage : undefined}
          endlessContinueCount={endlessContinueCount}
          mobileLayout={mobileLayout}
        />
        <div>
          <div
            data-streaming={isStreamingAssistant ? "true" : "false"}
            className={usesAssistantAnswerLayout
              ? "min-w-0 overflow-hidden text-[var(--text)]"
              : [
                  "chat-message-bubble-delight",
                  isUser && isCurrentUserMessage
                    ? "chat-user-message min-w-0 overflow-hidden rounded-lg bg-[var(--accent)] px-3 py-1.5 text-[var(--accent-foreground)] shadow-[var(--shadow-surface)]"
                    : isStreamingAssistant
                      ? "min-w-0 overflow-hidden rounded-lg border border-[var(--accent)]/45 bg-transparent px-3 py-2 text-[var(--text)] shadow-[var(--shadow-surface)]"
                    : item.state === "error"
                      ? "rounded-lg border border-[var(--status-danger-border)] bg-[var(--status-danger-bg)] px-3 py-2 text-[var(--status-danger)] shadow-[var(--shadow-surface)]"
                      : "min-w-0 overflow-hidden rounded-lg border border-[var(--workbench-hairline)] bg-transparent px-3 py-2 text-[var(--text)] shadow-[var(--shadow-surface)]",
                ].join(" ")}
          >
            {isUser ? marks.userMessage?.(item) : null}
            {hasTranscript ? (
              <CliTranscript
                key={mobileLayout ? messageClientStateKey : `${messageClientStateKey}:${item.state || ""}`}
                entries={transcriptEntries}
                resultText={displayText}
                originalResultText={item.text}
                translationControl={translationControl}
                state={item.state}
                manuallyStopped={manuallyStopped}
                traceCount={traceCount}
                toolCallCount={item.meta?.toolCallCount}
                processCount={item.meta?.processCount}
                traceLoaded={traceLoaded}
                isTraceLoading={Boolean(messageTraceLoadState?.loading)}
                traceLoadError={messageTraceLoadState?.error}
                onLoadTrace={handleLoadMessageTrace}
                onLoadTraceEventDetail={handleLoadTraceEventDetail}
                onLoadFullTrace={handleLoadFullTrace}
                onFileLinkClick={onFileLinkClick}
                onCopyFinalAnswer={canCopyFinalAnswer ? () => onCopyFinalAnswer(displayText) : undefined}
                onContinue={canContinue ? onContinueFinalAnswer : undefined}
                onFastForward={canStartEndlessMode ? () => onFastForward?.(item) : undefined}
                onToggleFavorite={canFavoriteFinalAnswer ? () => onToggleFavoriteAnswer?.(messageClientStateKey, item) : undefined}
                favorite={favorite}
                canContinue={canContinue}
                quietActions={!latestAnswer}
                contextUsage={displayContextUsage}
                endlessContinueCount={endlessContinueCount}
                endlessActive={isEndlessStreamingAssistant}
                endlessRetryAtMs={isEndlessStreamingAssistant ? endlessRetryAtMs : null}
                mobileLayout={mobileLayout}
              />
            ) : item.role === "assistant" && item.state !== "streaming" ? (
              <>
                {item.state === "error" ? (
                  <ChatPlainTextMessage content={displayText} className="chat-final-answer-compact text-[var(--status-danger)]" />
                ) : (
                  <ChatMarkdownMessage content={displayText} className="chat-final-answer-compact" onFileLinkClick={onFileLinkClick} />
                )}
              </>
            ) : isUser ? (
              <div className={userAttachments.length > 0 && visibleUserText ? "space-y-2" : undefined}>
                {visibleUserText ? (
                  <ChatMarkdownMessage
                    content={visibleUserText}
                    role="user"
                    className={isCurrentUserMessage ? "chat-final-answer-compact chat-markdown-on-accent" : "chat-final-answer-compact"}
                    onFileLinkClick={onFileLinkClick}
                  />
                ) : null}
                {userAttachments.length > 0 ? (
                  <div className="flex flex-wrap items-center gap-2">
                    {userAttachments.map((attachment) => {
                      const attachmentStateKey = getRenderedAttachmentStateKey(item.id, attachment.savedPath);
                      const isDeleted = Boolean(deletedAttachmentKeys[attachmentStateKey]);
                      const isDeleting = Boolean(deletingAttachmentKeys[attachmentStateKey]);

                      const chip = (
                        <span
                          key={attachment.savedPath}
                          title={attachment.savedPath}
                          className={!isCurrentUserMessage
                            ? "inline-flex max-w-full items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--bg)] px-3 py-1 text-xs text-[var(--muted)]"
                            : isDeleted
                            ? "inline-flex max-w-full items-center gap-1.5 rounded-full border border-[var(--accent-foreground)]/20 bg-[var(--accent-foreground)]/10 px-3 py-1 text-xs text-[var(--accent-foreground)]/70"
                            : "inline-flex max-w-full items-center gap-1.5 rounded-full border border-[var(--accent-foreground)]/25 bg-[var(--accent-foreground)]/10 px-3 py-1 text-xs text-[var(--accent-foreground)]"}
                        >
                          {isDeleted ? (
                            <>
                              <Paperclip className="h-3.5 w-3.5 shrink-0" />
                              <span className="truncate">{attachment.filename}</span>
                            </>
                          ) : (
                            <button
                              type="button"
                              aria-label={`打开附件 ${attachment.filename}`}
                              onClick={() => onOpenAttachment(attachment.savedPath)}
                              className="inline-flex min-w-0 items-center gap-1.5 hover:underline focus-visible:underline focus-visible:outline-none"
                            >
                              <Paperclip className="h-3.5 w-3.5 shrink-0" />
                              <span className="truncate">{attachment.filename}</span>
                            </button>
                          )}
                          {isDeleted ? (
                            <span className="rounded-full bg-[var(--accent-foreground)]/10 px-1.5 py-0.5 text-[10px] text-[var(--accent-foreground)]/80">已删除</span>
                          ) : (
                            <button
                              type="button"
                              aria-label={`删除附件文件 ${attachment.filename}`}
                              disabled={isDeleting}
                              onClick={() => onDeleteAttachment(item.id, attachment.savedPath)}
                              className="inline-flex h-4 w-4 items-center justify-center rounded-full text-[var(--accent-foreground)]/80 hover:bg-[var(--accent-foreground)]/15 disabled:opacity-60"
                            >
                              {isDeleting ? (
                                <LoaderCircle className="h-3 w-3 animate-spin" />
                              ) : (
                                <Trash2 className="h-3 w-3" />
                              )}
                            </button>
                          )}
                        </span>
                      );
                      if (isDeleted || !isChatAttachmentImagePath(attachment.savedPath)) return chip;
                      return (
                        <ChatAttachmentImageTile
                          key={attachment.savedPath}
                          savedPath={attachment.savedPath}
                          filename={attachment.filename}
                          variant="bubble"
                          fallback={chip}
                          action={(
                            <button
                              type="button"
                              aria-label={`删除附件文件 ${attachment.filename}`}
                              disabled={isDeleting}
                              onClick={() => onDeleteAttachment(item.id, attachment.savedPath)}
                              className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-black/60 text-white opacity-90 hover:bg-black/80 disabled:opacity-60"
                            >
                              {isDeleting ? (
                                <LoaderCircle className="h-3.5 w-3.5 animate-spin" />
                              ) : (
                                <Trash2 className="h-3.5 w-3.5" />
                              )}
                            </button>
                          )}
                        />
                      );
                    })}
                  </div>
                ) : null}
              </div>
            ) : isStreamingAssistant ? (
              <div className="inline-flex items-center gap-2 text-sm text-[var(--muted)]">
                {isEndlessStreamingAssistant ? <EndlessTypingLabel retryAtMs={endlessRetryAtMs} /> : (
                  <>
                    <LoaderCircle className="h-4 w-4 animate-spin text-[var(--accent)]" />
                    <span>正在输出...</span>
                  </>
                )}
              </div>
            ) : (
              <ChatPlainTextMessage
                content={displayText}
                className={isUser ? "text-[var(--accent-foreground)]" : item.state === "error" ? "text-[var(--feedback-error-text-deep)]" : "text-[var(--text)]"}
              />
            )}
          </div>
        </div>
        {isUser ? (
          <div data-quiet="hover" className={`chat-answer-actions mt-2 flex flex-wrap items-center gap-1.5 ${messageAlign === "right" ? "justify-end" : "justify-start"}`}>
            {translationControl}
            {isLongUserMessage ? (
              <button
                type="button"
                aria-expanded={userMessageExpanded}
                aria-label={userMessageExpanded ? "收起完整消息" : "展开完整消息"}
                onClick={() => setUserMessageExpanded((expanded) => !expanded)}
                className="chat-answer-action inline-flex h-6 w-6 items-center justify-center rounded-md border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-bg)] text-[var(--muted)] hover:border-[var(--workbench-hover-border)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--workbench-focus-ring)]"
              >
                {userMessageExpanded
                  ? <ChevronUp aria-hidden="true" className="h-3.5 w-3.5" />
                  : <ChevronDown aria-hidden="true" className="h-3.5 w-3.5" />}
              </button>
            ) : null}
            <button
              type="button"
              aria-label={copiedQuestion ? "已复制当前提问" : "复制当前提问"}
              title={copiedQuestion ? "已复制当前提问" : "复制当前提问"}
              disabled={copiedQuestion}
              data-keep={copiedQuestion ? "true" : undefined}
              className={copiedQuestion
                ? "chat-answer-action chat-answer-quietable inline-flex h-6 w-6 items-center justify-center rounded-md border border-[var(--accent-outline)] bg-[var(--accent-soft)] text-[var(--accent)] disabled:cursor-not-allowed"
                : "chat-answer-action chat-answer-quietable inline-flex h-6 w-6 items-center justify-center rounded-md border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-bg)] text-[var(--muted)] hover:border-[var(--workbench-hover-border)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--workbench-focus-ring)]"}
              onClick={() => void copyQuestion()}
            >
              {copiedQuestion ? <CheckCheck aria-hidden="true" className="h-3.5 w-3.5" /> : <Copy aria-hidden="true" className="h-3.5 w-3.5" />}
            </button>
          </div>
        ) : !hasTranscript && !isStreamingAssistant ? (
          <ChatFinalAnswerActions
            manuallyStopped={manuallyStopped}
            readAloudText={item.state === "done" ? displayText : undefined}
            translationControl={translationControl}
            canContinue={canContinue}
            contextUsage={displayContextUsage}
            favorite={favorite}
            quiet={!latestAnswer}
            fullAnswerText={displayText}
            onContinue={canContinue ? onContinueFinalAnswer : undefined}
            onFastForward={canStartEndlessMode ? () => onFastForward?.(item) : undefined}
            endlessContinueCount={endlessContinueCount}
            onCopyFinalAnswer={canCopyFinalAnswer ? () => onCopyFinalAnswer(displayText) : undefined}
            onToggleFavorite={canFavoriteFinalAnswer ? () => onToggleFavoriteAnswer?.(messageClientStateKey, item) : undefined}
          />
        ) : null}
      </div>
    </motion.div>
  );
});

type ChatMessageListHandle = {
  scrollToKey: (key: string) => boolean;
};

const ChatMessageList = memo(forwardRef<ChatMessageListHandle, {
  rows: ChatMessageRowModel[];
  scrollContainerRef: RefObject<HTMLElement | null>;
  endlessModeActive: boolean;
  endlessRetryAtMs: number | null;
  assistantName: string;
  allowTrace: boolean;
  traceLoadState: Record<string, { loading: boolean; error?: string }>;
  handleLoadMessageTrace: (messageId: string) => void;
  handleLoadMessageTraceEvent: (messageId: string, trace: ChatTraceEvent) => Promise<ChatTraceEvent | null>;
  handleLoadFullMessageTrace: (messageId: string) => Promise<ChatTraceEvent[] | null>;
  handleDeleteAttachment: (messageId: string, savedPath: string) => void;
  handleFileLinkClick: (href: string) => void;
  handleOpenAttachment: (savedPath: string) => void;
  handleTranslationViewChange: (id: string, view: "original" | "translated") => void;
  handleRetryAnswerTranslation: (id: string) => Promise<void>;
  handleSkipInputTranslation?: (id: string) => Promise<void>;
  handleRetryInputTranslation?: (id: string) => Promise<void>;
  handleCopyFinalAnswer: (text: string) => boolean | void | Promise<boolean | void>;
  handleContinueFinalAnswer: () => void;
  handleFastForward: (message: ChatMessage) => void;
  handleToggleFavoriteAnswer: (messageKey: string, item: ChatMessage) => void;
  executingPlanMessageId: string;
  planExecuteError: string;
  handleExecutePlan: (messageId: string, content: string) => void;
  wideMessages: boolean;
  splitView: boolean;
  stickToBottom?: boolean;
  mobileLayout: boolean;
}>(function ChatMessageList({
  rows,
  scrollContainerRef,
  endlessModeActive,
  endlessRetryAtMs,
  assistantName,
  allowTrace,
  traceLoadState,
  handleLoadMessageTrace,
  handleLoadMessageTraceEvent,
  handleLoadFullMessageTrace,
  handleDeleteAttachment,
  handleFileLinkClick,
  handleOpenAttachment,
  handleCopyFinalAnswer,
  handleTranslationViewChange,
  handleRetryAnswerTranslation,
  handleSkipInputTranslation,
  handleRetryInputTranslation,
  handleContinueFinalAnswer,
  handleFastForward,
  handleToggleFavoriteAnswer,
  executingPlanMessageId,
  planExecuteError,
  handleExecutePlan,
  wideMessages,
  splitView,
  stickToBottom = true,
  mobileLayout,
}, forwardedRef) {
  const virtualListRef = useRef<DynamicVirtualListHandle | null>(null);
  const renderRow = useCallback((row: ChatMessageRowModel) => (
    <div
      key={row.messageClientStateKey}
      data-testid="chat-message-row"
      data-search-match={row.searchMatched ? "true" : undefined}
      data-search-active={row.searchActive ? "true" : undefined}
      className={mobileLayout ? "chat-message-row space-y-0.5" : "chat-message-row space-y-1"}
    >
      <ChatMessageRow
        item={row.item}
        displayContextUsage={row.displayContextUsage}
        endlessModeActive={endlessModeActive}
        endlessRetryAtMs={endlessRetryAtMs}
        assistantName={assistantName}
        allowTrace={allowTrace}
        traceLoad={traceLoadState[row.messageClientStateKey]}
        onLoadMessageTrace={handleLoadMessageTrace}
        onLoadMessageTraceEvent={handleLoadMessageTraceEvent}
        onLoadFullMessageTrace={handleLoadFullMessageTrace}
        deletedAttachmentKeys={row.deletedAttachmentKeys}
        deletingAttachmentKeys={row.deletingAttachmentKeys}
        onDeleteAttachment={handleDeleteAttachment}
        onFileLinkClick={handleFileLinkClick}
        onOpenAttachment={handleOpenAttachment}
        onCopyFinalAnswer={handleCopyFinalAnswer}
        onTranslationViewChange={handleTranslationViewChange}
        onRetryAnswerTranslation={handleRetryAnswerTranslation}
        onSkipInputTranslation={handleSkipInputTranslation}
        onRetryInputTranslation={handleRetryInputTranslation}
        onContinueFinalAnswer={handleContinueFinalAnswer}
        onFastForward={handleFastForward}
        onToggleFavoriteAnswer={handleToggleFavoriteAnswer}
        messageClientStateKey={row.messageClientStateKey}
        favorite={row.favorite}
        canContinue={row.canContinue}
        latestAnswer={row.latestAnswer}
        searchMatched={row.searchMatched}
        searchActive={row.searchActive}
        wideMessages={wideMessages}
        mobileLayout={mobileLayout}
      />
      {row.planDraft ? (
        <div className="flex justify-start">
          <div className={wideMessages ? "min-w-0 w-full" : "min-w-0 max-w-[96%] sm:max-w-[90%]"}>
            <PlanDraftCard
              content={row.planDraft}
              executing={executingPlanMessageId === row.item.id}
              error={executingPlanMessageId === row.item.id ? "" : planExecuteError}
              onExecute={(content) => void handleExecutePlan(row.item.id, content)}
            />
          </div>
        </div>
      ) : null}
    </div>
  ), [
    allowTrace,
    assistantName,
    endlessModeActive,
    endlessRetryAtMs,
    executingPlanMessageId,
    handleContinueFinalAnswer,
    handleFastForward,
    handleCopyFinalAnswer,
    handleTranslationViewChange,
    handleRetryAnswerTranslation,
    handleSkipInputTranslation,
    handleRetryInputTranslation,
    handleDeleteAttachment,
    handleExecutePlan,
    handleFileLinkClick,
    handleOpenAttachment,
    handleLoadFullMessageTrace,
    handleLoadMessageTrace,
    handleLoadMessageTraceEvent,
    handleToggleFavoriteAnswer,
    planExecuteError,
    traceLoadState,
    wideMessages,
    mobileLayout,
  ]);

  useImperativeHandle(forwardedRef, () => ({
    scrollToKey: (key) => {
      if (virtualListRef.current) {
        return virtualListRef.current.scrollToKey(key, { align: "center" });
      }
      const index = rows.findIndex((row) => row.messageClientStateKey === key || row.item.id === key);
      const scrollElement = scrollContainerRef.current;
      if (index < 0 || !scrollElement) {
        return false;
      }
      if (splitView) {
        const row = scrollElement.querySelectorAll<HTMLElement>("[data-testid='chat-message-row']")[index];
        return row ? revealSplitChatRow(scrollElement, row) : false;
      }
      const row = scrollElement.querySelectorAll<HTMLElement>("[data-testid='chat-message-row']")[index];
      if (row && scrollElement.clientHeight > 0 && row.offsetHeight > 0) {
        scrollElement.scrollTop = Math.max(0, row.offsetTop - Math.max(0, (scrollElement.clientHeight - row.offsetHeight) / 2));
        return true;
      }
      scrollElement.scrollTop = Math.max(0, index * 160 - scrollElement.clientHeight / 2);
      return true;
    },
  }), [rows, scrollContainerRef, splitView]);

  if (
    splitView
    || !FRONTEND_FEATURE_FLAGS.dynamicChatVirtualization
    || rows.length <= CHAT_VIRTUALIZATION_THRESHOLD
  ) {
    return <>{rows.map(renderRow)}</>;
  }

  return (
    <DynamicVirtualList
      ref={virtualListRef}
      items={rows}
      getKey={(row) => row.messageClientStateKey}
      renderItem={renderRow}
      estimateHeight={160}
      overscan={6}
      scrollElementRef={scrollContainerRef}
      preserveScrollOnPrepend
      stickToBottom={stickToBottom}
      dataTestId="virtualized-chat-message-list"
      className="relative"
    />
  );
}));

type ChatDraft = { text: string; attachments: PendingChatAttachment[] };

type PendingSearchJump = {
  id: number;
  sessionId: string;
  sessionTitle?: string;
  conversationId: string;
  messageId: string;
  query: string;
};

type ChatRuntimeProps = Props & {
  client: WebBotClient;
  sessionId: string;
  sessionOptions: ChatSessionSummary[];
  cliOptions?: ChatSessionList["cliOptions"];
  catalogNotice?: ReactNode;
  draft?: ChatDraft;
  pendingSearchJump?: PendingSearchJump | null;
  onConsumeSearchJump?: (id: number) => void;
  onJumpToSessionConversation?: (
    target: Omit<PendingSearchJump, "id">,
    draft?: ChatDraft,
  ) => void;
  focusSessionSelector: boolean;
  onSelectSession: (item: ChatSessionSummary, draft?: ChatDraft) => void;
  onCreateSession?: (title: string, cliType?: CliType) => Promise<ChatSessionSummary>;
  onDeleteSession?: (item: ChatSessionSummary) => Promise<void>;
};

function ChatScreenView({
  botAlias,
  accountId,
  client,
  sessionId,
  sessionOptions,
  cliOptions,
  catalogNotice,
  draft,
  pendingSearchJump,
  onConsumeSearchJump,
  onJumpToSessionConversation,
  focusSessionSelector,
  onSelectSession,
  onCreateSession,
  onDeleteSession,
  readOnly = false,
  readOnlyReason,
  disabledReason,
  allowTrace = true,
  isVisible = true,
  isImmersive = false,
  embedded = false,
  enterToSend = true,
  focused = false,
  onToggleFocus,
  onToggleImmersive,
  onUnreadResult,
  onBotActivityChange,
  onWorkbenchStatusChange,
  onInitialLoadSettled,
  onTranscriptChange,
  onRequestDesktopPreview,
  onRequestDesktopOpenFile,
  onRequestMobilePreview,
  mobilePreviewOpen = false,
  onDraftTargetChange,
  onOpenGlobalPromptSettings,
  onOpenBotSettings,
  mobileLayout = false,
}: ChatRuntimeProps) {
  const isMainSession = sessionId === "main";
  const inheritsBotCli = !sessionOptions.find((item) => item.id === sessionId)?.selectedCliType;
  const storageScope = accountId?.trim() || "";
  const planModeKey = planModeStorageKey(botAlias, storageScope, sessionId);
  const documentVisible = useDocumentVisible();
  const isForeground = isVisible && documentVisible;
  const [items, setItems] = useState<ChatMessage[]>([]);
  const [visibleTurnCount, setVisibleTurnCount] = useState(CHAT_INITIAL_VISIBLE_TURNS);
  const [isStreaming, setIsStreaming] = useState(false);
  const [streamMode, setStreamMode] = useState<"" | "sse" | "poll">("");
  const [streamStartedAtMs, setStreamStartedAtMs] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [chatWidth, setChatWidth] = useState(0);
  const [chatZoomPercent, setChatZoomPercent] = useState(100);
  const [splitView, setSplitView] = useState(false);
  const [error, setError] = useState("");
  const [selectionNotice, setSelectionNotice] = useState("");
  const [endlessModeConfirmOpen, setEndlessModeConfirmOpen] = useState(false);
  const [killConfirmOpen, setKillConfirmOpen] = useState(false);
  const [queueRestoreTargetId, setQueueRestoreTargetId] = useState("");
  const composerRef = useRef<ChatComposerHandle | null>(null);
  const [endlessModeActive, setEndlessModeActive] = useState(false);
  const [endlessRetryDeadlineMs, setEndlessRetryDeadlineMs] = useState<number | null>(null);
  const [workingDir, setWorkingDir] = useState("");
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [actionLoading, setActionLoading] = useState<"" | "kill">("");
  const [cliParams, setCliParams] = useState<CliParamsPayload | null>(null);
  const [modelSaving, setModelSaving] = useState(false);
  const [clusterSaving, setClusterSaving] = useState(false);
  const [pendingAttachments, setPendingAttachments] = useState<PendingChatAttachment[]>(() => draft?.attachments ?? []);
  const [queuedMessage, setQueuedMessage] = useState<ChatQueueMessage | null>(null);
  const [attachmentUploadProgress, setAttachmentUploadProgress] = useState<ChatComposerUploadProgress | null>(null);
  const attachmentUploadAbortControllerRef = useRef<AbortController | null>(null);
  const uploadingAttachments = attachmentUploadProgress !== null;
  const [previewName, setPreviewName] = useState("");
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewResult, setPreviewResult] = useState<FileReadResult | null>(null);
  const [htmlPreview, setHtmlPreview] = useState<HtmlPreviewHandle | null>(null);
  const [previewError, setPreviewError] = useState("");
  const previewDownloadAbortControllerRef = useRef<AbortController | null>(null);
  const previewRequestSeqRef = useRef(0);
  const [botOverview, setBotOverview] = useState<BotOverview | null>(null);
  const [deletedAttachmentKeys, setDeletedAttachmentKeys] = useState<Record<string, boolean>>({});
  const [deletingAttachmentKeys, setDeletingAttachmentKeys] = useState<Record<string, boolean>>({});
  const [traceLoadState, setTraceLoadState] = useState<Record<string, { loading: boolean; error?: string }>>({});
  const [chatSyncPushActive, setChatSyncPushActive] = useState(false);
  const [favoriteItems, setFavoriteItems] = useState<FavoriteAnswerItem[]>([]);
  const [favoriteLoading, setFavoriteLoading] = useState(false);
  const [favoriteError, setFavoriteError] = useState("");
  const [deletingFavoriteId, setDeletingFavoriteId] = useState("");
  const migratedFavoriteScopeRef = useRef("");
  const cliParamsLoadRef = useRef<{
    client: WebBotClient;
    botAlias: string;
    cliType?: CliType;
  } | null>(null);
  const [historyPanelOpen, setHistoryPanelOpen] = useState(false);
  const [historyPanelTab, setHistoryPanelTab] = useState<ConversationHistoryPanelTab>("history");
  const [conversationQuery, setConversationQuery] = useState("");
  const [conversationLoading, setConversationLoading] = useState(false);
  const [deletingConversationId, setDeletingConversationId] = useState("");
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [globalSearchHits, setGlobalSearchHits] = useState<ConversationSearchHit[]>([]);
  const [globalSearchLoading, setGlobalSearchLoading] = useState(false);
  const [globalSearchError, setGlobalSearchError] = useState("");
  const [searchSessionFilter, setSearchSessionFilter] = useState("all");
  const globalSearchReqSeqRef = useRef(0);
  const globalSearchDebounceRef = useRef<number | null>(null);
  const inSessionSearchBarRef = useRef<ChatInSessionSearchBarHandle | null>(null);
  const [inSessionSearchOpen, setInSessionSearchOpen] = useState(false);
  const [inSessionSearchQuery, setInSessionSearchQuery] = useState("");
  const [inSessionSearchActiveIndex, setInSessionSearchActiveIndex] = useState(0);
  const consumedSearchJumpIdRef = useRef(0);
  const [agents, setAgents] = useState<AgentSummary[]>(fallbackAgents());
  const [activeAgentId, setActiveAgentId] = useState("main");
  const previewLoader = useFilePreviewLoader(client, botAlias, `${storageScope}\n${activeAgentId}\n${workingDir}\n${isVisible}\n${JSON.stringify(botOverview?.remoteWorkspace || null)}`);
  useEffect(() => {
    previewRequestSeqRef.current += 1;
    setPreviewName("");
    setPreviewResult(null);
    setHtmlPreview(null);
    setPreviewLoading(false);
  }, [previewLoader]);
  const closePreview = () => {
    previewRequestSeqRef.current += 1;
    previewLoader.clear();
    setPreviewName("");
    setPreviewResult(null);
    setHtmlPreview(null);
    setPreviewLoading(false);
  };
  const [clusterRunId, setClusterRunId] = useState("");
  const [clusterTaskStatus, setClusterTaskStatus] = useState<ClusterTaskStatus | null>(null);
  const [clusterTaskError, setClusterTaskError] = useState("");
  const [clusterTeamSnapshot, setClusterTeamSnapshot] = useState<ClusterTeamViewSnapshot | null>(null);
  const [planMode, setPlanModeState] = useState(() => readStoredPlanMode(planModeKey));
  const executionMode: ChatExecutionMode = "cli";
  const favoriteScopeKey = JSON.stringify([botAlias, storageScope, activeAgentId, executionMode]);
  const favoriteAutoLoadRef = useRef<{
    client: WebBotClient;
    scopeKey: string;
    state: "loading" | "loaded";
  } | null>(null);
  const favoriteScopeKeyRef = useRef(favoriteScopeKey);
  favoriteScopeKeyRef.current = favoriteScopeKey;
  const favoriteClientRef = useRef(client);
  favoriteClientRef.current = client;
  const [executingPlanMessageId, setExecutingPlanMessageId] = useState("");
  const [planExecuteError, setPlanExecuteError] = useState("");
  const [composerPulseKey, setComposerPulseKey] = useState(0);
  const bottomAnchorRef = useRef<HTMLDivElement | null>(null);
  const scrollContainerRef = useRef<HTMLElement | null>(null);
  const scrollContentRef = useRef<HTMLDivElement | null>(null);
  const previewScrollTop = useRef<number | null>(null);
  const messageListRef = useRef<ChatMessageListHandle | null>(null);
  const chatRootRef = useRef<HTMLElement | null>(null);
  useEffect(() => {
    setChatZoomPercent(100);
  }, [accountId, botAlias]);
  useEffect(() => {
    if (isVisible) {
      preloadChatMarkdown();
    }
  }, [isVisible]);
  useEffect(() => {
    if (mobileLayout || !isVisible || typeof window === "undefined" || typeof window.ResizeObserver !== "function") {
      setChatWidth((current) => current === 0 ? current : 0);
      setSplitView((current) => current ? false : current);
      return;
    }
    const root = chatRootRef.current;
    if (!root) {
      return;
    }
    const updateWidth = () => {
      const visualWidth = root.getBoundingClientRect().width;
      setChatWidth(visualWidth || root.clientWidth);
    };
    updateWidth();
    const observer = new window.ResizeObserver(updateWidth);
    observer.observe(root);
    return () => observer.disconnect();
  }, [chatZoomPercent, isVisible, mobileLayout]);
  const shouldStickToBottomRef = useRef(true);
  const forceAutoScrollRef = useRef(true);
  const isVisibleRef = useRef(isVisible);
  const isForegroundRef = useRef(isForeground);
  useLayoutEffect(() => {
    isVisibleRef.current = isVisible;
    isForegroundRef.current = isForeground;
    return () => {
      isVisibleRef.current = false;
      isForegroundRef.current = false;
    };
  }, [isForeground, isVisible]);
  const loadingRef = useRef(loading);
  const isStreamingRef = useRef(isStreaming);
  const streamModeRef = useRef(streamMode);
  const itemsRef = useRef<ChatMessage[]>([]);
  const traceLoadStateRef = useRef<Record<string, { loading: boolean; error?: string }>>({});
  const traceEventDetailCacheRef = useRef<TraceEventDetailCache>(new Map());
  const workingDirRef = useRef("");
  const botOverviewRef = useRef<BotOverview | null>(null);
  const clusterSaveScopeRef = useRef({ botAlias, client });
  clusterSaveScopeRef.current = { botAlias, client };
  const queuedMessageRef = useRef<ChatQueueMessage | null>(null);
  const queueRevisionRef = useRef(0);
  const agentsRef = useRef<AgentSummary[]>(fallbackAgents());
  const activeAgentIdRef = useRef(activeAgentId);
  const executionModeRef = useRef(executionMode);
  const assistantPollTimerRef = useRef<number | null>(null);
  const sseRecoveryTimerRef = useRef<number | null>(null);
  const sseLastActivityAtRef = useRef<number | null>(null);
  // Stall recoveries since the last real SSE event; drives the watchdog backoff.
  const sseStallCountRef = useRef(0);
  const sseRecoveryRunningRef = useRef(false);
  const sseRecoveryStartedAtRef = useRef(0);
  const sseRecoveryQueuedRef = useRef(false);
  const runSseRecoveryRef = useRef<((fromHint?: boolean) => void) | null>(null);
  // Time of the last event that really arrived on the stream (recoveries do not count).
  const sseLastEventAtRef = useRef(0);
  const chatSyncPushActiveRef = useRef(false);
  const chatSyncStateSyncRunningRef = useRef(false);
  const chatSyncStateSyncStartedAtRef = useRef(0);
  const chatSyncStateSyncQueuedRef = useRef(false);
  const lastStateSyncAtRef = useRef(0);
  const localStreamEndedAtRef = useRef(0);
  const detachSseReaderRef = useRef<(() => void) | null>(null);
  const endlessModeRef = useRef(false);
  const endlessModeTargetRef = useRef<ChatMessage | null>(null);
  const pollAssistantStateRef = useRef<((options?: { allowDuringSse?: boolean; forceHistory?: boolean }) => Promise<boolean>) | null>(null);
  const voiceTaskBindingRef = useRef<VoiceTaskBinding | null>(null);
  const clusterTaskPollTimerRef = useRef<number | null>(null);
  const revealScrollFrameRef = useRef<number | null>(null);
  const revealScrollAttemptsRef = useRef(0);
  const userScrollIntentRef = useRef(false);
  const traceInspectionAutoScrollPausedRef = useRef(false);
  const historyUpwardIntentRef = useRef(false);
  const historyRevealPendingRef = useRef(false);
  const historyPrependAnchorRef = useRef<{ scrollHeight: number; scrollTop: number } | null>(null);
  const touchStartYRef = useRef<number | null>(null);
  const clusterRunIdRef = useRef("");
  // The run a child view's team dock was opened from; the child's own overview names none.
  const clusterTeamRunIdRef = useRef("");
  const assistantSendVersionRef = useRef(0);
  const activeTurnBindingRef = useRef<ActiveTurnBinding | null>(null);
  const hasActivatedRef = useRef(false);
  const previousForegroundRef = useRef(isForeground);
  const previousVisibleRef = useRef(isVisible);
  const activationTargetRef = useRef<{ botAlias: string; client: WebBotClient; storageScope: string } | null>(null);
  const historyRevisionStateRef = useRef(new HistoryRevisionState());
  const isSseStreaming = () => streamModeRef.current === "sse";
  const streamBatcher = useChatStreamBatcher(useCallback((events: readonly ChatStreamInputEvent[]) => {
    const batch = reduceChatStreamBatch(events);
    setItems((current) => applyChatStreamEvents(
      current,
      batch.events,
      assistantSendVersionRef.current,
    ));
  }, []));

  const setPlanMode = useCallback((value: boolean | ((current: boolean) => boolean)) => {
    setPlanModeState((current) => {
      const next = typeof value === "function" ? value(current) : value;
      writeStoredPlanMode(planModeKey, next);
      return next;
    });
  }, [planModeKey]);

  // The host owns the queue and starts its message without this page. Reads may finish out
  // of order, so a state only replaces one with a lower revision.
  const applyChatQueue = useCallback((state: ChatQueueState | undefined) => {
    if (!state || state.revision < queueRevisionRef.current) {
      return;
    }
    queueRevisionRef.current = state.revision;
    queuedMessageRef.current = state.message;
    setQueuedMessage(state.message);
  }, []);

  const resetChatQueue = useCallback(() => {
    queueRevisionRef.current = 0;
    queuedMessageRef.current = null;
    setQueuedMessage(null);
    setQueueRestoreTargetId("");
  }, []);

  const stopEndlessMode = useCallback(() => {
    endlessModeRef.current = false;
    endlessModeTargetRef.current = null;
    setEndlessModeActive(false);
    setEndlessRetryDeadlineMs(null);
    setEndlessModeConfirmOpen(false);
  }, []);

  const stopAssistantPoll = useCallback(() => {
    if (assistantPollTimerRef.current !== null) {
      window.clearTimeout(assistantPollTimerRef.current);
      assistantPollTimerRef.current = null;
    }
  }, []);

  const stopSseRecoveryWatch = useCallback(() => {
    if (sseRecoveryTimerRef.current !== null) {
      window.clearTimeout(sseRecoveryTimerRef.current);
      sseRecoveryTimerRef.current = null;
    }
  }, []);

  const detachActiveSseReader = useCallback(() => {
    const detach = detachSseReaderRef.current;
    detachSseReaderRef.current = null;
    detach?.();
  }, []);

  const stopClusterTaskPoll = useCallback(() => {
    if (clusterTaskPollTimerRef.current !== null) {
      window.clearTimeout(clusterTaskPollTimerRef.current);
      clusterTaskPollTimerRef.current = null;
    }
  }, []);

  const clearClusterTaskState = useCallback(() => {
    stopClusterTaskPoll();
    clusterRunIdRef.current = "";
    setClusterRunId("");
    setClusterTaskStatus(null);
    setClusterTaskError("");
  }, [stopClusterTaskPoll]);

  const cancelInactiveChatTransport = useCallback(() => {
    stopEndlessMode();
    detachActiveSseReader();
    stopAssistantPoll();
    stopSseRecoveryWatch();
    stopClusterTaskPoll();
    assistantSendVersionRef.current += 1;
    streamBatcher.cancel();
    activeTurnBindingRef.current = null;
    sseLastActivityAtRef.current = null;
    clearClusterTaskState();
  }, [
    detachActiveSseReader,
    clearClusterTaskState,
    stopEndlessMode,
    stopAssistantPoll,
    stopClusterTaskPoll,
    stopSseRecoveryWatch,
    streamBatcher,
  ]);

  useLayoutEffect(() => () => {
    cancelInactiveChatTransport();
  }, [cancelInactiveChatTransport]);

  useEffect(() => {
    setClusterSaving(false);
  }, [botAlias, client]);

  useEffect(() => {
    setHistoryPanelOpen(false);
    setConversationQuery("");
    setConversations([]);
    if (clusterTaskPollTimerRef.current !== null) {
      window.clearTimeout(clusterTaskPollTimerRef.current);
      clusterTaskPollTimerRef.current = null;
    }
    setClusterRunId("");
    setClusterTaskStatus(null);
    setClusterTaskError("");
    clusterRunIdRef.current = "";
    clusterTeamRunIdRef.current = "";
    queueRevisionRef.current = 0;
    setQueuedMessage(null);
    queuedMessageRef.current = null;
    setClusterTeamSnapshot(null);
    setActiveAgentId("main");
    activeAgentIdRef.current = "main";
    if (isMainSession) window.localStorage.setItem(activeAgentStorageKey(botAlias, storageScope), "main");
  }, [botAlias, isMainSession, storageScope]);

  useEffect(() => {
    loadingRef.current = loading;
  }, [loading]);

  useEffect(() => {
    isStreamingRef.current = isStreaming;
  }, [isStreaming]);

  useEffect(() => {
    streamModeRef.current = streamMode;
  }, [streamMode]);

  const cancelRevealScroll = useCallback(() => {
    if (revealScrollFrameRef.current !== null) {
      window.cancelAnimationFrame(revealScrollFrameRef.current);
      revealScrollFrameRef.current = null;
    }
  }, []);

  const resumeTerminalAutoScroll = useCallback(() => {
    cancelRevealScroll();
    traceInspectionAutoScrollPausedRef.current = false;
    shouldStickToBottomRef.current = true;
    forceAutoScrollRef.current = true;
    revealScrollAttemptsRef.current = 0;
  }, [cancelRevealScroll]);

  useEffect(() => () => {
    cancelRevealScroll();
    if (clusterTaskPollTimerRef.current !== null) {
      window.clearTimeout(clusterTaskPollTimerRef.current);
      clusterTaskPollTimerRef.current = null;
    }
  }, [cancelRevealScroll]);

  useEffect(() => {
    itemsRef.current = items;
  }, [items]);

  useEffect(() => {
    traceLoadStateRef.current = traceLoadState;
  }, [traceLoadState]);

  useEffect(() => {
    workingDirRef.current = workingDir;
  }, [workingDir]);

  useEffect(() => {
    botOverviewRef.current = botOverview;
  }, [botOverview]);

  useEffect(() => {
    if (botOverview?.endlessMode === true && botOverview.isProcessing) {
      endlessModeRef.current = true;
      setEndlessModeActive(true);
      const retryAtMs = Number(botOverview.endlessRetryAtMs || 0);
      setEndlessRetryDeadlineMs(retryAtMs > Date.now() ? retryAtMs : null);
      const endlessAttempt = Math.max(0, botOverview.endlessAttempt || 0);
      if (endlessAttempt > 0) {
        setItems((current) => {
          const index = [...current].reverse().findIndex((item) => item.role === "assistant");
          if (index < 0) {
            return current;
          }
          const targetIndex = current.length - 1 - index;
          const item = current[targetIndex];
          const next = {
            ...item,
            meta: {
              ...(item.meta || {}),
              endlessContinueCount: Math.max(item.meta?.endlessContinueCount || 0, endlessAttempt),
            },
          };
          if (next.meta.endlessContinueCount === item.meta?.endlessContinueCount) {
            return current;
          }
          const nextItems = current.slice();
          nextItems[targetIndex] = next;
          return nextItems;
        });
      }
      return;
    }
    if (botOverview?.endlessMode === false && !botOverview.isProcessing) {
      endlessModeRef.current = false;
      setEndlessModeActive(false);
      setEndlessRetryDeadlineMs(null);
      setEndlessModeConfirmOpen(false);
    }
  }, [botOverview?.endlessAttempt, botOverview?.endlessMode, botOverview?.endlessRetryAtMs, botOverview?.isProcessing]);

  useEffect(() => {
    applyChatQueue(botOverview?.chatQueue);
  }, [applyChatQueue, botOverview?.chatQueue]);

  useEffect(() => {
    agentsRef.current = agents;
  }, [agents]);

  useEffect(() => {
    activeAgentIdRef.current = activeAgentId;
  }, [activeAgentId]);

  useEffect(() => {
    executionModeRef.current = executionMode;
  }, [executionMode]);

  useEffect(() => {
    clusterRunIdRef.current = clusterRunId;
  }, [clusterRunId]);

  const loadCliParams = useCallback((requestedCliType?: CliType) => {
    const request: NonNullable<typeof cliParamsLoadRef.current> = {
      client,
      botAlias,
      cliType: requestedCliType,
    };
    cliParamsLoadRef.current = request;
    setCliParams(null);
    const pending = requestedCliType
      ? client.getCliParams(botAlias, requestedCliType)
      : client.getCliParams(botAlias);
    return pending
      .then((payload) => {
        if (cliParamsLoadRef.current !== request) {
          return;
        }
        setCliParams(payload);
      })
      .catch(() => {
        if (cliParamsLoadRef.current !== request) {
          return;
        }
        cliParamsLoadRef.current = null;
        setCliParams(null);
      });
  }, [botAlias, client]);

  const namedCliType = !isMainSession ? botOverview?.cliType : undefined;
  useEffect(() => {
    const current = cliParamsLoadRef.current;
    const matchesScope = current?.client === client && current.botAlias === botAlias
      && (isMainSession || current.cliType === namedCliType);
    if (!matchesScope) {
      cliParamsLoadRef.current = null;
      setCliParams(null);
    }
    if (!isForeground || matchesScope || (!isMainSession && !namedCliType)) {
      return;
    }
    void loadCliParams(namedCliType);
  }, [botAlias, client, isForeground, isMainSession, namedCliType, loadCliParams]);

  const applyHistoryView = useCallback((
    messages: ChatMessage[],
    overview: BotOverview,
    options: { keepStreamingRowsActive?: boolean } = {},
  ) => {
    const wasStreaming = isStreamingRef.current;
    const hasStreamingMessage = hasPersistedStreamingAssistant(messages);
    const endlessRuntimeActive = Boolean(
      endlessModeRef.current
      || (overview.endlessMode === true && overview.isProcessing),
    );
    const runtimeActive = Boolean(
      overview.isProcessing
      || endlessRuntimeActive
      || (options.keepStreamingRowsActive && hasStreamingMessage),
    );
    const nextItems = endlessRuntimeActive
      ? normalizeActiveEndlessRows(messages)
      : normalizeInactiveStreamingRows(messages, runtimeActive);
    const hasStreamingRow = nextItems.some((item) => item.role === "assistant" && item.state === "streaming");
    const shouldPoll = Boolean(overview.isProcessing || hasStreamingRow);

    const activeAssistant = [...nextItems].reverse().find((item) => item.role === "assistant" && item.state === "streaming");
    activeTurnBindingRef.current = shouldPoll && activeAssistant
      ? {
        localAssistantId: activeAssistant.id,
        turnId: activeAssistant.turnId || "",
        assistantMessageId: activeAssistant.id,
        codexServer: overview.cliType === "codex_server",
        streamStartedAtMs: resolveStreamStartMs(nextItems),
      }
      : null;

    setItems((prev) => mergeMessagesPreservingClientState(prev, nextItems, endlessRuntimeActive));
    isStreamingRef.current = shouldPoll;
    streamModeRef.current = shouldPoll ? "poll" : "";
    setIsStreaming(shouldPoll);
    setStreamMode(shouldPoll ? "poll" : "");
    if (shouldPoll) {
      setStreamStartedAtMs((prev) => prev ?? resolveStreamStartMs(nextItems));
    } else {
      if (wasStreaming) {
        resumeTerminalAutoScroll();
      }
      setStreamStartedAtMs(null);
    }

    return { nextItems, shouldPoll };
  }, [resumeTerminalAutoScroll]);

  const pollClusterTasks = useCallback(async () => {
    const runId = clusterRunIdRef.current;
    if (!runId || !isForegroundRef.current) {
      return;
    }
    try {
      const status = await client.getClusterTaskStatus(botAlias, runId, { includeOutput: false });
      if (clusterRunIdRef.current !== runId || !isForegroundRef.current) {
        return;
      }
      setClusterTaskStatus(status);
      setClusterTaskError("");
      if (status.pendingCount > 0 || isSseStreaming()) {
        stopClusterTaskPoll();
        clusterTaskPollTimerRef.current = window.setTimeout(() => {
          clusterTaskPollTimerRef.current = null;
          void pollClusterTasks();
        }, chatSyncPushActiveRef.current ? CLUSTER_TASK_POLL_PUSH_FALLBACK_MS : CLUSTER_TASK_POLL_INTERVAL_MS);
      }
    } catch (err) {
      if (clusterRunIdRef.current !== runId || !isForegroundRef.current) {
        return;
      }
      if (isMissingClusterRunError(err)) {
        clearClusterTaskState();
        clusterTeamRunIdRef.current = "";
        setClusterTeamSnapshot((current) => current && { ...current, tasks: [] });
        return;
      }
      setClusterTaskError(err instanceof Error ? err.message : "集群任务状态获取失败");
      if (isRetryableNetworkError(err)) {
        stopClusterTaskPoll();
        clusterTaskPollTimerRef.current = window.setTimeout(() => {
          clusterTaskPollTimerRef.current = null;
          void pollClusterTasks();
        }, chatSyncPushActiveRef.current ? CLUSTER_TASK_POLL_PUSH_FALLBACK_MS : CLUSTER_TASK_POLL_INTERVAL_MS);
      }
    }
  }, [botAlias, clearClusterTaskState, client, stopClusterTaskPoll]);

  const restoreClusterRunFromOverview = useCallback((overview: BotOverview) => {
    const activeRun = activeAgentIdRef.current === "main" ? overview.activeClusterRun : undefined;
    const runId = activeAgentIdRef.current === "main" ? activeRun?.runId : clusterTeamRunIdRef.current;
    if (!runId) {
      return;
    }
    if (clusterRunIdRef.current !== runId) {
      clusterRunIdRef.current = runId;
      setClusterRunId(runId);
    }
    if (activeRun?.tasks) {
      setClusterTaskStatus(activeRun.tasks);
    }
    if (activeRun?.team) {
      setConversations((current) => current.map((conversation) => (
        conversation.active
          ? { ...conversation, clusterTeam: activeRun.team, clusterTeamRevision: activeRun.teamRevision }
          : conversation
      )));
    }
    setClusterTaskError("");
    void pollClusterTasks();
  }, [pollClusterTasks]);

  const scheduleAssistantPoll = useCallback((delayMs = ACTIVE_CHAT_POLL_INTERVAL_MS) => {
    stopAssistantPoll();
    if (!isForegroundRef.current) {
      return;
    }
    // A watched turn is refreshed by `chat_sync` hints; the timer only covers a missed hint.
    const effectiveDelayMs = chatSyncPushActiveRef.current && delayMs === ACTIVE_CHAT_POLL_INTERVAL_MS
      ? ACTIVE_CHAT_POLL_PUSH_FALLBACK_MS
      : delayMs;
    assistantPollTimerRef.current = window.setTimeout(() => {
      assistantPollTimerRef.current = null;
      if (!isForegroundRef.current) {
        return;
      }
      void pollAssistantStateRef.current?.();
    }, effectiveDelayMs);
  }, [stopAssistantPoll]);

  const scheduleSseRecoveryWatch = useCallback(() => {
    stopSseRecoveryWatch();
    if (!isSseStreaming() || !isForegroundRef.current) {
      return;
    }

    const lastActivityAt = sseLastActivityAtRef.current ?? Date.now();
    const stallDelayMs = Math.min(
      SSE_STALL_RECOVERY_DELAY_MS * 2 ** sseStallCountRef.current,
      chatSyncPushActiveRef.current ? SSE_STALL_RECOVERY_PUSH_MAX_DELAY_MS : SSE_STALL_RECOVERY_MAX_DELAY_MS,
    );
    const delayMs = Math.max(200, stallDelayMs - (Date.now() - lastActivityAt));
    // `fromHint`: asked for by a `chat_sync` hint instead of the timer; such a check must not
    // count as another stall, or a few hints would push the timer fallback to its cap.
    const runRecovery = (fromHint = false) => {
      if (
        sseRecoveryRunningRef.current
        && Date.now() - sseRecoveryStartedAtRef.current < CHAT_SYNC_IN_FLIGHT_LIMIT_MS
      ) {
        // A hint that arrives mid-recovery may describe a newer state; check once more afterwards.
        sseRecoveryQueuedRef.current = true;
        return;
      }
      stopSseRecoveryWatch();
      sseRecoveryRunningRef.current = true;
      sseRecoveryStartedAtRef.current = Date.now();
      const sendVersion = assistantSendVersionRef.current;

      void (async () => {
        if (!isSseStreaming() || !isForegroundRef.current) {
          return;
        }

        try {
          const agentId = activeAgentIdRef.current;
          const currentExecutionMode = executionModeRef.current;
          const overview = await getScopedOverview(client, botAlias, agentId, currentExecutionMode);
          if (
            sendVersion !== assistantSendVersionRef.current
            || !isSseStreaming()
            || !isForegroundRef.current
          ) {
            return;
          }

          setBotOverview(overview);
          setWorkingDir(overview.remoteWorkspace?.root || overview.workingDir || "");
          restoreClusterRunFromOverview(overview);

          const previousItems = itemsRef.current;
          const historyScope = {
            botAlias,
            agentId,
            executionMode: currentExecutionMode,
            conversationId: resolveActiveConversationId(conversations, previousItems),
          };
          const recovered = await historyRevisionStateRef.current.sync(
            historyScope,
            previousItems,
            (query) => listScopedMessageDelta(
              client,
              botAlias,
              query.afterId,
              50,
              agentId,
              currentExecutionMode,
              query.revision,
              query.cursor,
            ),
            {
              isCurrent: () => (
                sendVersion === assistantSendVersionRef.current
                && isSseStreaming()
                && isForegroundRef.current
              ),
            },
          );
          const messages = recovered.items;
          if (
            sendVersion !== assistantSendVersionRef.current
            || !isSseStreaming()
            || !isForegroundRef.current
          ) {
            return;
          }

          streamBatcher.flush();
          const recoveredMessages = messages.length > 0 ? messages : itemsRef.current;
          if (overview.isProcessing) {
            const activeMessages = normalizeInactiveStreamingRows(recoveredMessages, true);
            setItems((prev) => mergeMessagesPreservingClientState(prev, activeMessages));
            isStreamingRef.current = true;
            streamModeRef.current = "sse";
            setIsStreaming(true);
            setStreamMode("sse");
            setStreamStartedAtMs((prev) => prev ?? resolveStreamStartMs(activeMessages));
            if (!fromHint) {
              sseStallCountRef.current += 1;
            }
            sseLastActivityAtRef.current = Date.now();
            scheduleSseRecoveryWatch();
            return;
          }

          assistantSendVersionRef.current += 1;
          detachActiveSseReader();
          const keepStreamingRowsActive = overview.isProcessing || hasPersistedStreamingAssistant(messages);
          const { shouldPoll } = applyHistoryView(recoveredMessages, overview, { keepStreamingRowsActive });
          if (shouldPoll) {
            scheduleAssistantPoll(ACTIVE_CHAT_POLL_INTERVAL_MS);
          } else if (hasWaitingQueuedMessage(overview.chatQueue)) {
            scheduleAssistantPoll(QUEUED_TURN_FOLLOW_UP_DELAY_MS);
          }
        } catch {
          if (!fromHint) {
            sseStallCountRef.current += 1;
          }
          sseLastActivityAtRef.current = Date.now();
          scheduleSseRecoveryWatch();
        }
      })().finally(() => {
        sseRecoveryRunningRef.current = false;
        if (sseRecoveryQueuedRef.current) {
          sseRecoveryQueuedRef.current = false;
          if (isSseStreaming() && isForegroundRef.current) {
            runSseRecoveryRef.current?.(true);
          }
        }
      });
    };
    runSseRecoveryRef.current = runRecovery;
    sseRecoveryTimerRef.current = window.setTimeout(() => {
      sseRecoveryTimerRef.current = null;
      runRecovery();
    }, delayMs);
  }, [detachActiveSseReader, applyHistoryView, botAlias, client, restoreClusterRunFromOverview, scheduleAssistantPoll, stopSseRecoveryWatch, streamBatcher]);

  const markSseActivity = useCallback(() => {
    sseStallCountRef.current = 0;
    sseLastEventAtRef.current = Date.now();
    sseLastActivityAtRef.current = Date.now();
    if (isSseStreaming()) {
      scheduleSseRecoveryWatch();
    }
  }, [scheduleSseRecoveryWatch]);

  pollAssistantStateRef.current = async (options = {}) => {
    const sendVersion = assistantSendVersionRef.current;
    const allowDuringSse = options.allowDuringSse === true;
    const forceHistory = options.forceHistory === true;
    if (!isForegroundRef.current || (isSseStreaming() && !allowDuringSse)) {
      return true;
    }

    let succeeded = true;
    try {
      const agentId = activeAgentIdRef.current;
      const currentExecutionMode = executionModeRef.current;
      const overview = await getScopedOverview(client, botAlias, agentId, currentExecutionMode);
      if (
        sendVersion !== assistantSendVersionRef.current
        || !isForegroundRef.current
        || (isSseStreaming() && !allowDuringSse)
      ) {
        return;
      }

      lastStateSyncAtRef.current = Date.now();
      setBotOverview(overview);
      applyChatQueue(overview.chatQueue);
      setWorkingDir(overview.remoteWorkspace?.root || overview.workingDir || "");
      restoreClusterRunFromOverview(overview);
      const previousItems = itemsRef.current;
      const previousCount = countPersistedHistoryItems(itemsRef.current);
      const hasStreamingAssistant = hasPersistedStreamingAssistant(previousItems);

      const shouldRefreshMessages = Boolean(
        forceHistory
        || FRONTEND_FEATURE_FLAGS.historyRevisionSync
        || overview.isProcessing
        || overview.runningReply
        || endlessModeRef.current
        || hasStreamingAssistant
        || (typeof overview.historyCount === "number" && overview.historyCount !== previousCount),
      );

      let messages = previousItems;
      if (shouldRefreshMessages) {
        const historyScope = {
          botAlias,
          agentId,
          executionMode: currentExecutionMode,
          conversationId: resolveActiveConversationId(conversations, previousItems),
        };
        const applied = await historyRevisionStateRef.current.sync(
          historyScope,
          previousItems,
          (query) => listScopedMessageDelta(
            client,
            botAlias,
            query.afterId,
            50,
            agentId,
            currentExecutionMode,
            query.revision,
            query.cursor,
          ),
          {
            isCurrent: () => (
              sendVersion === assistantSendVersionRef.current
              && isForegroundRef.current
              && (allowDuringSse || !isSseStreaming())
            ),
          },
        );
        messages = applied.items;
      }
      if (
        sendVersion !== assistantSendVersionRef.current
        || !isForegroundRef.current
        || (isSseStreaming() && !allowDuringSse)
      ) {
        return;
      }

      if (allowDuringSse && isSseStreaming()) {
        const endlessRuntimeActive = Boolean(
          endlessModeRef.current
          || (overview.endlessMode === true && overview.isProcessing),
        );
        const activeMessages = endlessRuntimeActive
          ? normalizeActiveEndlessRows(messages)
          : normalizeInactiveStreamingRows(messages, true);
        setItems((prev) => mergeMessagesPreservingClientState(prev, activeMessages, endlessRuntimeActive));
        return true;
      }

      const { nextItems, shouldPoll } = applyHistoryView(messages, overview, { keepStreamingRowsActive: overview.isProcessing });
      const newTerminalMessage = findNewNotifiableTerminalMessage(previousItems, nextItems);
      if (!isVisibleRef.current && !shouldPoll && newTerminalMessage) {
        onUnreadResult?.(botAlias, newTerminalMessage.updatedAt || "", true);
      }
      if (!shouldPoll) {
        emitBotActivityForActiveAgent("idle");
      }
    } catch (err) {
      succeeded = false;
      if (isForegroundRef.current) {
        setError(err instanceof Error ? err.message : "恢复任务状态失败");
        setIsStreaming(false);
        setStreamMode("");
        setStreamStartedAtMs(null);
      }
    } finally {
      const shouldContinue = isForegroundRef.current && !loadingRef.current;
      // A waiting queued message is about to become a turn on the host; keep looking for it.
      const runtimeActive = streamModeRef.current === "poll" || botOverviewRef.current?.isProcessing
        || queuedMessageRef.current?.status === "queued";
      if (shouldContinue && allowDuringSse && isSseStreaming()) {
        scheduleSseRecoveryWatch();
      } else if (shouldContinue && runtimeActive) {
        scheduleAssistantPoll(ACTIVE_CHAT_POLL_INTERVAL_MS);
      } else {
        stopAssistantPoll();
      }
    }
    return succeeded;
  };

  function appendSystemMessage(text: string) {
    setItems((prev) => [
      ...prev,
      {
        id: `system-${Date.now()}-${Math.random().toString(16).slice(2)}`,
        role: "system",
        text,
        createdAt: new Date().toISOString(),
        state: "done",
      },
    ]);
  }

  useEffect(() => {
    const activatedTarget = activationTargetRef.current;
    if (
      !activatedTarget
      || activatedTarget.botAlias !== botAlias
      || activatedTarget.client !== client
      || activatedTarget.storageScope !== storageScope
    ) {
      activationTargetRef.current = { botAlias, client, storageScope };
      hasActivatedRef.current = false;
    }
    if (!isVisible && !hasActivatedRef.current) {
      return;
    }
    if (hasActivatedRef.current) {
      return;
    }
    hasActivatedRef.current = true;

    let cancelled = false;
    let initialLoadSettled = false;
    loadingRef.current = true;
    setLoading(true);
    setError("");
    setSelectionNotice("");
    setItems([]);
    setVisibleTurnCount(CHAT_INITIAL_VISIBLE_TURNS);
    setWorkingDir("");
    isStreamingRef.current = false;
    streamModeRef.current = "";
    setIsStreaming(false);
    setStreamMode("");
    setStreamStartedAtMs(null);
    setPreviewName("");
    setPreviewResult(null);
    setBotOverview(null);
    attachmentUploadAbortControllerRef.current?.abort();
    attachmentUploadAbortControllerRef.current = null;
    setAttachmentUploadProgress(null);
    setDeletedAttachmentKeys({});
    setDeletingAttachmentKeys({});
    setTraceLoadState({});
    sseLastActivityAtRef.current = null;
    stopSseRecoveryWatch();
    shouldStickToBottomRef.current = true;
    forceAutoScrollRef.current = true;
    traceInspectionAutoScrollPausedRef.current = false;

    const requestedExecutionMode: ChatExecutionMode = "cli";
    const requestedAgentId = "main";
    Promise.all([
      listScopedMessages(client, botAlias, requestedAgentId, requestedExecutionMode),
      getScopedOverview(client, botAlias, requestedAgentId, requestedExecutionMode),
      listScopedConversations(client, botAlias, "", requestedAgentId, requestedExecutionMode),
    ])
      .then(async ([initialSnapshot, initialOverview, initialConversationData]) => {
        if (cancelled) return;
        const nextAgents = initialOverview.agents?.length ? initialOverview.agents : fallbackAgents();
        const nextExecutionMode: ChatExecutionMode = "cli";
        const nextAgentId = "main";
        const snapshot = initialSnapshot;
        const overview = initialOverview;
        const conversationData = initialConversationData;
        if (cancelled || activeAgentIdRef.current !== nextAgentId) return;
        historyRevisionStateRef.current.seed(
          historyScopeForSnapshot(botAlias, nextAgentId, nextExecutionMode, snapshot, overview),
          snapshot,
        );
        lastStateSyncAtRef.current = Date.now();
        setAgents(nextAgents);
        setConversations(conversationData.items);
        setBotOverview(overview);
        setWorkingDir(overview.remoteWorkspace?.root || overview.workingDir || "");
        restoreClusterRunFromOverview(overview);
        applyChatQueue(overview.chatQueue);
        applyHistoryView(snapshot.items, overview);
        initialLoadSettled = true;
        loadingRef.current = false;
        setLoading(false);
        if (isForegroundRef.current && (overview.isProcessing || hasWaitingQueuedMessage(overview.chatQueue))) {
          scheduleAssistantPoll(ACTIVE_CHAT_POLL_INTERVAL_MS);
        } else {
          stopAssistantPoll();
        }
      })
      .catch((err: Error) => {
        if (cancelled) return;
        initialLoadSettled = true;
        setError(err.message || "加载历史失败");
        loadingRef.current = false;
        setLoading(false);
      });

    return () => {
      cancelled = true;
      if (!initialLoadSettled) {
        hasActivatedRef.current = false;
      }
      stopAssistantPoll();
      stopSseRecoveryWatch();
    };
  }, [
    applyHistoryView,
    botAlias,
    client,
    isVisible,
    restoreClusterRunFromOverview,
    scheduleAssistantPoll,
    applyChatQueue,
    stopAssistantPoll,
    stopSseRecoveryWatch,
    storageScope,
  ]);

  useEffect(() => {
    if (!isStreaming || !streamStartedAtMs) {
      setElapsedSeconds(0);
      return;
    }

    const updateElapsed = () => {
      setElapsedSeconds(Math.max(0, Math.floor((Date.now() - streamStartedAtMs) / 1000)));
    };
    updateElapsed();
    const timer = window.setInterval(() => {
      updateElapsed();
    }, 1000);

    return () => {
      window.clearInterval(timer);
    };
  }, [isStreaming, streamStartedAtMs]);

  useEffect(() => {
    if (isVisible && !loadingRef.current) onInitialLoadSettled?.();
  }, [isVisible, loading, onInitialLoadSettled]);

  useEffect(() => {
    if (!isVisible) return;
    onTranscriptChange?.({ client, sessionId, agentId: activeAgentId, messages: items, streaming: isStreaming, loading });
  }, [activeAgentId, client, isStreaming, isVisible, items, loading, onTranscriptChange, sessionId]);

  useEffect(() => {
    onWorkbenchStatusChange?.({
      agentId: activeAgentId,
      workingDir,
      state: error ? "error" : isStreaming ? "running" : loading ? "waiting" : "idle",
      processing: isStreaming,
      elapsedSeconds: isStreaming ? elapsedSeconds : undefined,
      lastError: error || undefined,
    });
  }, [activeAgentId, workingDir, elapsedSeconds, error, isStreaming, loading, onWorkbenchStatusChange]);

  useLayoutEffect(() => {
    const wasForeground = previousForegroundRef.current;
    previousForegroundRef.current = isForeground;
    const wasVisible = previousVisibleRef.current;
    previousVisibleRef.current = isVisible;

    if (wasVisible && !isVisible && !mobilePreviewOpen) {
      cancelInactiveChatTransport();
    }

    if (!isForeground) {
      stopAssistantPoll();
      stopSseRecoveryWatch();
      stopClusterTaskPoll();
      return;
    }

    if (!wasForeground) {
      stopAssistantPoll();
      stopSseRecoveryWatch();
      stopClusterTaskPoll();
      if (hasActivatedRef.current && !loading) {
        void pollAssistantStateRef.current?.({ allowDuringSse: true });
      }
      return;
    }

    if (streamMode === "sse") {
      stopAssistantPoll();
      scheduleSseRecoveryWatch();
      return;
    }

    stopSseRecoveryWatch();
    if (!loading && streamMode === "poll" && assistantPollTimerRef.current === null) {
      scheduleAssistantPoll(ACTIVE_CHAT_POLL_INTERVAL_MS);
      return;
    }
    if (streamMode !== "poll") {
      stopAssistantPoll();
    }
  }, [
    cancelInactiveChatTransport,
    mobilePreviewOpen,
    isForeground,
    isVisible,
    loading,
    scheduleAssistantPoll,
    scheduleSseRecoveryWatch,
    stopAssistantPoll,
    stopClusterTaskPoll,
    stopSseRecoveryWatch,
    streamMode,
  ]);

  const syncTranslations = async () => {
    const sendVersion = assistantSendVersionRef.current;
    const wasStreaming = isStreamingRef.current;
    const agentId = activeAgentIdRef.current;
    const currentExecutionMode = executionModeRef.current;
    const previousItems = itemsRef.current;
    const isCurrent = () => sendVersion === assistantSendVersionRef.current
      && activeAgentIdRef.current === agentId && executionModeRef.current === currentExecutionMode
      && isForegroundRef.current;
    const applied = await historyRevisionStateRef.current.sync(
      { botAlias, agentId, executionMode: currentExecutionMode, conversationId: resolveActiveConversationId(conversations, previousItems) },
      previousItems,
      (query) => listScopedMessageDelta(client, botAlias, query.afterId, 50, agentId, currentExecutionMode, query.revision, query.cursor),
      { isCurrent },
    );
    if (!isCurrent() || applied.stale) return true;
    setItems((current) => mergeMessagesPreservingClientState(current, applied.items, wasStreaming || isStreamingRef.current));
    return true;
  };

  // `chat_sync` hints from the notifications socket replace most polling: a hint for this
  // session triggers the same sync the timers run, and the timers stretch to a fallback.
  useEffect(() => {
    const applyPushActive = (active: boolean) => {
      chatSyncPushActiveRef.current = active;
      setChatSyncPushActive(active);
    };
    if (typeof client.subscribeChatSync !== "function") {
      applyPushActive(false);
      return;
    }
    applyPushActive(client.isChatSyncActive?.() ?? false);
    const normalizedAlias = botAlias.trim().toLowerCase();
    const canSync = () => isForegroundRef.current && !loadingRef.current && hasActivatedRef.current;
    const syncState = () => {
      if (
        chatSyncStateSyncRunningRef.current
        && Date.now() - chatSyncStateSyncStartedAtRef.current < CHAT_SYNC_IN_FLIGHT_LIMIT_MS
      ) {
        chatSyncStateSyncQueuedRef.current = true;
        return;
      }
      chatSyncStateSyncRunningRef.current = true;
      chatSyncStateSyncStartedAtRef.current = Date.now();
      // This sync takes the place of the pending timer; it schedules the next one itself.
      stopAssistantPoll();
      void Promise.resolve(pollAssistantStateRef.current?.()).catch(() => undefined).finally(() => {
        chatSyncStateSyncRunningRef.current = false;
        if (chatSyncStateSyncQueuedRef.current) {
          chatSyncStateSyncQueuedRef.current = false;
          if (canSync() && !isSseStreaming()) {
            syncState();
          }
        }
      });
    };
    const unsubscribe = client.subscribeChatSync((event) => {
      if (event.type === "status") {
        applyPushActive(event.active);
        if (!canSync()) {
          return;
        }
        if (event.active) {
          // Hints sent while the socket was down are lost, so catch up once.
          if (!isSseStreaming() && Date.now() - lastStateSyncAtRef.current >= CHAT_SYNC_CATCH_UP_MIN_AGE_MS) {
            syncState();
          }
        } else if (streamModeRef.current === "poll") {
          scheduleAssistantPoll(ACTIVE_CHAT_POLL_INTERVAL_MS);
        }
        return;
      }
      if (event.botAlias.trim().toLowerCase() !== normalizedAlias || !canSync()) {
        return;
      }
      const agentId = (activeAgentIdRef.current || "main").toLowerCase();
      if (event.reason === "cluster") {
        // Child task state is shown in the team dock of this Bot's conversations.
        if (clusterRunIdRef.current) {
          void pollClusterTasks();
        }
        if (agentId === "main" && !isSseStreaming()) {
          syncState();
        }
        return;
      }
      if (event.agentId.toLowerCase() !== agentId) {
        return;
      }
      if (isSseStreaming()) {
        // A live stream already carries these changes; only a stalled one needs the hint.
        const now = Date.now();
        if (now - sseLastEventAtRef.current < SSE_STALL_RECOVERY_DELAY_MS) {
          return;
        }
        // The end of the turn is checked at once; progress no more often than the watchdog did.
        if (
          event.reason !== "progress"
          || now - sseRecoveryStartedAtRef.current >= SSE_STALL_RECOVERY_DELAY_MS
        ) {
          runSseRecoveryRef.current?.(true);
        }
        return;
      }
      if (
        (event.reason === "turn_finished" || event.reason === "progress")
        && Date.now() - localStreamEndedAtRef.current < LOCAL_TURN_SYNC_HINT_QUIET_MS
      ) {
        return;
      }
      syncState();
    });
    return () => {
      unsubscribe();
    };
  }, [botAlias, client, pollClusterTasks, scheduleAssistantPoll, stopAssistantPoll]);

  useChatHistorySync({
    enabled: isForeground && !loading,
    isStreaming,
    isSseHealthy: () => (
      streamModeRef.current === "sse"
      && Date.now() - (sseLastActivityAtRef.current || 0) < SSE_STALL_RECOVERY_DELAY_MS
    ),
    sync: (translationsOnly) => translationsOnly ? syncTranslations() : pollAssistantStateRef.current?.() ?? true,
    pendingTranslationKeys: items.filter((item) => item.translation?.status === "pending").map((item) => (
      JSON.stringify([botAlias, storageScope, activeAgentId, executionMode, item.id, item.translation?.source_digest])
    )),
    initialDelayMs: INITIAL_IDLE_CHAT_POLL_DELAY_MS,
    idleIntervalMs: chatSyncPushActive ? IDLE_CHAT_POLL_PUSH_FALLBACK_MS : IDLE_CHAT_POLL_INTERVAL_MS,
  });

  const lastItem = items[items.length - 1];

  const scrollToBottom = useCallback(() => {
    if (previewScrollTop.current !== null || traceInspectionAutoScrollPausedRef.current) {
      return;
    }
    userScrollIntentRef.current = false;
    if (scrollContainerRef.current) {
      try {
        scrollContainerRef.current.scrollTop = scrollContainerRef.current.scrollHeight;
      } catch {
        // Tests may replace scrollTop with a getter-only descriptor; browsers keep this writable.
      }
    }
    // Keep streaming auto-scroll scoped to the chat container so transcript growth cannot move the outer page.
    userScrollIntentRef.current = false;
  }, []);

  const isNearScrollBottom = useCallback(() => {
    const container = scrollContainerRef.current;
    if (!container) {
      return true;
    }
    return container.scrollHeight - container.scrollTop - container.clientHeight <= REVEAL_SCROLL_BOTTOM_THRESHOLD_PX;
  }, []);

  useLayoutEffect(() => {
    const container = scrollContainerRef.current;
    if (!container) return;
    if (mobilePreviewOpen) {
      previewScrollTop.current = container.scrollTop;
      cancelRevealScroll();
    } else if (previewScrollTop.current !== null) {
      container.scrollTop = previewScrollTop.current;
      previewScrollTop.current = null;
      forceAutoScrollRef.current = false;
      shouldStickToBottomRef.current = isNearScrollBottom();
    }
  }, [mobilePreviewOpen, cancelRevealScroll, isNearScrollBottom]);

  const scheduleRevealScroll = useCallback(() => {
    if (!isVisibleRef.current || previewScrollTop.current !== null || traceInspectionAutoScrollPausedRef.current) {
      return;
    }
    if (!forceAutoScrollRef.current && !shouldStickToBottomRef.current) {
      return;
    }
    if (revealScrollFrameRef.current !== null) {
      return;
    }

    revealScrollFrameRef.current = window.requestAnimationFrame(() => {
      revealScrollFrameRef.current = null;
      if (!isVisibleRef.current || loadingRef.current || traceInspectionAutoScrollPausedRef.current) {
        return;
      }
      if (!forceAutoScrollRef.current && !shouldStickToBottomRef.current) {
        return;
      }

      scrollToBottom();
      if (isNearScrollBottom() || revealScrollAttemptsRef.current >= REVEAL_SCROLL_MAX_FRAMES - 1) {
        forceAutoScrollRef.current = false;
        revealScrollAttemptsRef.current = 0;
        return;
      }

      revealScrollAttemptsRef.current += 1;
      scheduleRevealScroll();
    });
  }, [isNearScrollBottom, scrollToBottom]);

  useEffect(() => {
    if (!isVisible || previewScrollTop.current !== null) {
      cancelRevealScroll();
      return;
    }
    shouldStickToBottomRef.current = true;
    forceAutoScrollRef.current = true;
    traceInspectionAutoScrollPausedRef.current = false;
    revealScrollAttemptsRef.current = 0;
    scheduleRevealScroll();
  }, [cancelRevealScroll, isVisible, scheduleRevealScroll]);

  useEffect(() => {
    if (!isVisible || loading) {
      return;
    }
    if (!forceAutoScrollRef.current && !shouldStickToBottomRef.current) {
      return;
    }
    scrollToBottom();
    scheduleRevealScroll();
  }, [isVisible, isStreaming, lastItem?.id, lastItem?.state, lastItem?.text, loading, items.length, scheduleRevealScroll, scrollToBottom]);

  // Switching layouts replaces the scroll content; a view that was following the newest message keeps following it.
  useLayoutEffect(() => {
    if (!forceAutoScrollRef.current && !shouldStickToBottomRef.current) {
      return;
    }
    forceAutoScrollRef.current = true;
    scrollToBottom();
    scheduleRevealScroll();
  }, [scheduleRevealScroll, scrollToBottom, splitView]);

  useEffect(() => {
    if (!isVisible || loading || typeof window.ResizeObserver !== "function") {
      return;
    }
    const content = scrollContentRef.current;
    if (!content) {
      return;
    }

    const observer = new window.ResizeObserver(() => {
      if (traceInspectionAutoScrollPausedRef.current) {
        return;
      }
      if (!forceAutoScrollRef.current && !shouldStickToBottomRef.current) {
        return;
      }
      scrollToBottom();
      scheduleRevealScroll();
    });
    observer.observe(content);
    return () => {
      observer.disconnect();
    };
    // splitView swaps the scroll content element, so the observer has to move with it.
  }, [isVisible, loading, scheduleRevealScroll, scrollToBottom, splitView]);

  function updateAutoScrollStickiness() {
    const container = scrollContainerRef.current;
    if (!container) {
      return;
    }
    const distanceFromBottom = container.scrollHeight - container.scrollTop - container.clientHeight;
    shouldStickToBottomRef.current = distanceFromBottom <= 96;
    if (shouldStickToBottomRef.current) {
      if (userScrollIntentRef.current) {
        traceInspectionAutoScrollPausedRef.current = false;
      }
      userScrollIntentRef.current = false;
      return;
    }
    if (userScrollIntentRef.current) {
      forceAutoScrollRef.current = false;
      revealScrollAttemptsRef.current = 0;
      cancelRevealScroll();
      userScrollIntentRef.current = false;
    }
  }

  function handleChatClickCapture(event: ReactMouseEvent<HTMLElement>) {
    const target = event.target instanceof Element ? event.target : null;
    const expandTrigger = target?.closest<HTMLElement>("[data-chat-scroll-lock-on-expand='true']");
    if (!expandTrigger) {
      return;
    }
    const ariaExpanded = expandTrigger.getAttribute("aria-expanded");
    const details = expandTrigger.closest("details");
    const willExpand = ariaExpanded === "false" || (ariaExpanded === null && Boolean(details && !details.open));
    if (!willExpand) {
      return;
    }
    shouldStickToBottomRef.current = false;
    forceAutoScrollRef.current = false;
    traceInspectionAutoScrollPausedRef.current = true;
    userScrollIntentRef.current = false;
    revealScrollAttemptsRef.current = 0;
    cancelRevealScroll();
  }

  function isAtHistoryTop() {
    return (scrollContainerRef.current?.scrollTop || 0) <= CHAT_HISTORY_TOP_THRESHOLD_PX;
  }

  function revealOneOlderTurn() {
    if (historyRevealPendingRef.current || chatTurnWindow.hiddenTurns <= 0) {
      return;
    }
    const container = scrollContainerRef.current;
    const virtualListOwnsPrepend = Boolean(
      FRONTEND_FEATURE_FLAGS.dynamicChatVirtualization
      && !splitView
      && visibleItems.length > CHAT_VIRTUALIZATION_THRESHOLD
    );
    historyRevealPendingRef.current = true;
    historyPrependAnchorRef.current = container && !virtualListOwnsPrepend
      ? { scrollHeight: container.scrollHeight, scrollTop: container.scrollTop }
      : null;
    shouldStickToBottomRef.current = false;
    forceAutoScrollRef.current = false;
    userScrollIntentRef.current = false;
    historyUpwardIntentRef.current = false;
    revealScrollAttemptsRef.current = 0;
    cancelRevealScroll();
    setVisibleTurnCount((current) => Math.min(chatTurnWindow.totalTurns, current + 1));
  }

  function handleChatScroll() {
    const revealHistory = userScrollIntentRef.current && historyUpwardIntentRef.current;
    historyUpwardIntentRef.current = false;
    updateAutoScrollStickiness();
    if (revealHistory && isAtHistoryTop()) {
      revealOneOlderTurn();
    }
  }

  function markUserScrollIntent() {
    userScrollIntentRef.current = true;
  }

  function clearUserScrollIntent() {
    userScrollIntentRef.current = false;
    historyUpwardIntentRef.current = false;
    touchStartYRef.current = null;
  }

  function handleChatWheel(event: ReactWheelEvent<HTMLElement>) {
    const movesUp = event.deltaY < 0;
    markUserScrollIntent();
    historyUpwardIntentRef.current = movesUp;
    if (movesUp && isAtHistoryTop()) {
      revealOneOlderTurn();
    }
  }

  function handleChatTouchStart(event: ReactTouchEvent<HTMLElement>) {
    markUserScrollIntent();
    historyUpwardIntentRef.current = false;
    touchStartYRef.current = event.touches[0]?.clientY ?? null;
  }

  function handleChatTouchMove(event: ReactTouchEvent<HTMLElement>) {
    markUserScrollIntent();
    const previousY = touchStartYRef.current;
    const currentY = event.touches[0]?.clientY;
    const movesUp = typeof previousY === "number" && typeof currentY === "number" && currentY > previousY;
    historyUpwardIntentRef.current = movesUp;
    if (movesUp && isAtHistoryTop()) {
      revealOneOlderTurn();
    }
    if (typeof currentY === "number") {
      touchStartYRef.current = currentY;
    }
  }

  function handleScrollKeyDown(event: KeyboardEvent<HTMLElement>) {
    const movesUp = event.key === "ArrowUp"
      || event.key === "PageUp"
      || event.key === "Home"
      || ((event.key === " " || event.key === "Spacebar") && event.shiftKey);
    if (USER_SCROLL_KEYS.has(event.key)) {
      markUserScrollIntent();
      historyUpwardIntentRef.current = movesUp;
    }
    if (movesUp && isAtHistoryTop()) {
      revealOneOlderTurn();
    }
  }

  const loadPreview = useCallback(async (name: string, mode: "preview" | "full") => {
    const requestSeq = previewRequestSeqRef.current + 1;
    previewRequestSeqRef.current = requestSeq;
    previewLoader.clear();
    setPreviewName(name);
    setPreviewResult(null);
    setHtmlPreview(null);
    setPreviewLoading(true);
    setPreviewError("");
    setError("");
    try {
      const data = await previewLoader.load(name, { mode, agentId: activeAgentIdRef.current, remote: botOverviewRef.current ? Boolean(botOverviewRef.current.remoteWorkspace) : undefined });
      if (!data || requestSeq !== previewRequestSeqRef.current) { data?.htmlPreview?.dispose(); return; }
      setPreviewResult(data.result);
      setHtmlPreview(data.htmlPreview);
    } catch (err) {
      if (requestSeq === previewRequestSeqRef.current) {
        setPreviewError(err instanceof Error ? err.message : "预览文件失败");
        setError(err instanceof Error ? err.message : mode === "full" ? "读取全文失败" : "预览文件失败");
      }
    } finally {
      if (requestSeq === previewRequestSeqRef.current) {
        setPreviewLoading(false);
      }
    }
  }, [previewLoader]);

  // Closing the preview drops a download whose check has not handed it to the browser yet.
  const cancelPreviewDownload = useCallback(() => {
    previewDownloadAbortControllerRef.current?.abort();
    previewDownloadAbortControllerRef.current = null;
  }, []);

  useEffect(() => {
    return () => {
      previewDownloadAbortControllerRef.current?.abort();
      previewDownloadAbortControllerRef.current = null;
    };
  }, [botAlias, client]);

  const downloadPreview = useCallback(async () => {
    if (!previewName) {
      return;
    }
    const controller = new AbortController();
    previewDownloadAbortControllerRef.current?.abort();
    previewDownloadAbortControllerRef.current = controller;
    setError("");
    try {
      await client.downloadFile(botAlias, previewName, controller.signal);
    } catch (err) {
      if (!isAbortError(err) && previewDownloadAbortControllerRef.current === controller) {
        setError(err instanceof Error ? err.message : "下载文件失败");
      }
    } finally {
      if (previewDownloadAbortControllerRef.current === controller) {
        previewDownloadAbortControllerRef.current = null;
      }
    }
  }, [botAlias, client, previewName]);

  const previewStatusText = getFilePreviewStatusText(previewResult);
  const canLoadFull = !htmlPreview && !isFilePreviewFullyLoaded(previewResult) && !isFilePreviewTooLarge(previewResult);

  // Parents pass fresh preview callbacks on every render (the desktop workbench re-renders each
  // second while a turn runs). Read them through refs so this handler, and with it every memoized
  // message body, stays stable and does not rebuild its DOM under an active text selection.
  const requestDesktopPreviewRef = useRef(onRequestDesktopPreview);
  const requestDesktopOpenFileRef = useRef(onRequestDesktopOpenFile);
  const requestMobilePreviewRef = useRef(onRequestMobilePreview);
  useLayoutEffect(() => {
    requestDesktopPreviewRef.current = onRequestDesktopPreview;
    requestDesktopOpenFileRef.current = onRequestDesktopOpenFile;
    requestMobilePreviewRef.current = onRequestMobilePreview;
  }, [onRequestDesktopOpenFile, onRequestDesktopPreview, onRequestMobilePreview]);
  const openChatFile = useCallback((href: string, source: "link" | "attachment") => {
    const onRequestDesktopPreview = source === "attachment"
      ? requestDesktopOpenFileRef.current ?? requestDesktopPreviewRef.current
      : requestDesktopPreviewRef.current;
    const onRequestMobilePreview = requestMobilePreviewRef.current;
    const overview = botOverviewRef.current;
    const remote = overview?.remoteWorkspace;
    const directory = workingDirRef.current;
    let hostAttachmentPath: string | null = null;
    if (remote && overview.workingDir) {
      const localPath = resolvePreviewFilePath(href, "");
      const attachmentRoot = resolvePreviewFilePath(`${overview.workingDir}/attachments`, "");
      const normalizeCase = (path: string) => /^[A-Za-z]:\//.test(path) ? path.toLowerCase() : path;
      if (localPath && attachmentRoot && normalizeCase(localPath).startsWith(`${normalizeCase(attachmentRoot)}/`)) {
        // Keep control-directory attachments out of remote path normalization.
        hostAttachmentPath = localPath;
      }
    }
    const nextPath = hostAttachmentPath ?? resolvePreviewFilePath(href, directory, remote ? remote.platform || "posix" : undefined);
    if (!nextPath) {
      setError("暂不支持预览该文件链接");
      return;
    }
    if (onRequestMobilePreview) {
      onRequestMobilePreview({
        origin: "chat", botAlias, client, directory, path: nextPath,
        agentId: activeAgentIdRef.current, sessionId, hostAttachment: Boolean(hostAttachmentPath),
        chatAttachment: source === "attachment" && !remote,
      });
      return;
    }
    if (embedded && onRequestDesktopPreview && !hostAttachmentPath) {
      onRequestDesktopPreview(nextPath);
      return;
    }
    void loadPreview(nextPath, "preview");
  }, [botAlias, client, embedded, loadPreview, sessionId]);
  const handleFileLinkClick = useCallback((href: string) => openChatFile(href, "link"), [openChatFile]);
  const handleOpenAttachment = useCallback((savedPath: string) => openChatFile(savedPath, "attachment"), [openChatFile]);

  const handleTranslationViewChange = useCallback((id: string, view: "original" | "translated") => {
    setItems((current) => updateMessageById(current, id, (item) => ({ ...item, translationView: view })));
  }, []);

  const handleRetryAnswerTranslation = useCallback(async (id: string) => {
    try {
      const translation = await client.retryAnswerTranslation(botAlias, id, {
        agentId: activeAgentId,
        executionMode,
      });
      setItems((current) => updateMessageById(current, id, (item) => (
        item.translation?.status === "failed" ? { ...item, translation } : item
      )));
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "重试翻译失败");
    }
  }, [client, botAlias, activeAgentId, executionMode]);

  const handleSkipInputTranslation = useCallback(async (id: string) => {
    try {
      const { skipped } = await client.skipInputTranslation(botAlias, id, {
        agentId: activeAgentId,
        executionMode,
      });
      if (skipped) {
        setItems((current) => updateMessageById(current, id, (item) => {
          const translation = item.translation;
          if (translation?.status === "pending") {
            return { ...item, translation: { ...translation, status: "failed", text: undefined, error: "user_skipped" } };
          }
          if (translation?.awaiting_decision) {
            // The failure reason stays; the turn no longer waits.
            const { awaiting_decision: _awaiting, ...rest } = translation;
            return { ...item, translation: rest };
          }
          return item;
        }));
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "跳过翻译失败");
    }
  }, [client, botAlias, activeAgentId, executionMode]);

  const handleRetryInputTranslation = useCallback(async (id: string) => {
    try {
      const { retrying } = await client.retryInputTranslation(botAlias, id, {
        agentId: activeAgentId,
        executionMode,
      });
      if (retrying) {
        setItems((current) => updateMessageById(current, id, (item) => {
          const translation = item.translation;
          return translation?.awaiting_decision
            ? { ...item, translation: { status: "pending", target_language: translation.target_language, source_digest: translation.source_digest } }
            : item;
        }));
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "重新翻译失败");
    }
  }, [client, botAlias, activeAgentId, executionMode]);

  const handleCopyFinalAnswer = useCallback(async (text: string) => {
    try {
      const ok = await copyText(text);
      if (!ok) {
        setError("复制最终回答失败，请检查浏览器剪贴板权限");
        return false;
      }
      return true;
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "复制最终回答失败");
      return false;
    }
  }, []);

  const handleToggleFavoriteAnswer = useCallback((messageKey: string, item: ChatMessage) => {
    if (!messageKey || item.role !== "assistant" || item.state !== "done") {
      return;
    }
    const currentFavorite = favoriteItemsByMessageKey(favoriteItems).get(messageKey);
    if (currentFavorite) {
      const previous = favoriteItems;
      setFavoriteItems((current) => current.filter((entry) => entry.id !== currentFavorite.id));
      void client.deleteFavoriteAnswer(botAlias, currentFavorite.id, {
        agentId: activeAgentIdRef.current || "main",
        executionMode: executionModeRef.current,
      }).catch((err) => {
        setFavoriteItems(previous);
        setError(err instanceof Error ? err.message : "取消收藏失败");
      });
      return;
    }
    const input = favoriteAnswerInputForMessage(item, messageKey, conversations);
    if (!input.conversationId) {
      setError("缺少会话 ID，无法收藏");
      return;
    }
    const optimistic: FavoriteAnswerItem = {
      id: `pending-${messageKey}`,
      botId: 0,
      botAlias,
      userId: 0,
      agentId: activeAgentIdRef.current || "main",
      executionMode: executionModeRef.current,
      conversationId: input.conversationId,
      messageId: input.messageId,
      messageKey,
      turnId: input.turnId || "",
      title: input.title || "新会话",
      preview: input.preview || item.text,
      answerText: item.text,
      createdAt: item.createdAt,
      favoritedAt: new Date().toISOString(),
    };
    const previous = favoriteItems;
    setFavoriteItems((current) => [optimistic, ...current.filter((entry) => entry.messageKey !== messageKey)]);
    void client.favoriteAnswer(botAlias, input, {
      agentId: activeAgentIdRef.current || "main",
      executionMode: executionModeRef.current,
    }).then((saved) => {
      setFavoriteItems((current) => [
        saved,
        ...current.filter((entry) => entry.id !== optimistic.id && entry.id !== saved.id && entry.messageKey !== saved.messageKey),
      ]);
    }).catch((err) => {
      setFavoriteItems(previous);
      setError(err instanceof Error ? err.message : "收藏失败");
    });
  }, [botAlias, client, conversations, favoriteItems]);

  const loadMessageTrace = useCallback(async (messageId: string) => {
    const currentMessage = itemsRef.current.find((item) => item.id === messageId);
    if (!currentMessage || currentMessage.role !== "assistant") {
      return;
    }
    const messageClientStateKey = getMessageClientStateKey(currentMessage);
    const expectedTraceCount = currentMessage.meta?.traceCount || 0;
    const embeddedTraceCount = (currentMessage.meta?.trace || []).length;
    const loadedTraceCount = typeof currentMessage.meta?.traceLoadedCount === "number"
      ? currentMessage.meta.traceLoadedCount
      : Math.min(embeddedTraceCount, expectedTraceCount);
    if (expectedTraceCount > 0 && loadedTraceCount >= expectedTraceCount) {
      return;
    }
    if ((traceLoadStateRef.current[messageClientStateKey]?.loading)) {
      return;
    }
    if (!(currentMessage.meta?.traceCount || 0)) {
      return;
    }

    setTraceLoadState((prev) => ({
      ...prev,
      [messageClientStateKey]: {
        loading: true,
      },
    }));

    try {
      const traceDetails = await getScopedMessageTrace(client, botAlias, messageId, activeAgentIdRef.current, executionModeRef.current);
      setItems((prev) => updateMessageByIdOrClientStateKey(prev, messageId, messageClientStateKey, (item) => ({
        ...item,
        meta: mergeMessageMeta(item.meta, {
          trace: traceDetails.trace,
          traceCount: traceDetails.traceCount,
          traceLoadedCount: traceDetails.traceCount,
          toolCallCount: traceDetails.toolCallCount,
          processCount: traceDetails.processCount,
          traceVersion: 1,
        }, undefined, { reconcileTraceSnapshots: true }),
      })));
      setTraceLoadState((prev) => ({
        ...prev,
        [messageClientStateKey]: {
          loading: false,
        },
      }));
    } catch (err) {
      setTraceLoadState((prev) => ({
        ...prev,
        [messageClientStateKey]: {
          loading: false,
          error: err instanceof Error ? err.message : "加载过程详情失败",
        },
      }));
    }
  }, [botAlias, client]);

  const loadMessageTraceEvent = useCallback(async (messageId: string, trace: ChatTraceEvent) => {
    if (typeof client.getMessageTraceEvent !== "function") {
      return null;
    }
    const cache = traceEventDetailCacheRef.current;
    const cacheKey = `${botAlias}|${messageId}|${traceDetailKey(trace)}`;
    const cached = cache.get(cacheKey);
    if (cached) {
      return cached.event;
    }
    const options = agentOptions(activeAgentIdRef.current, executionModeRef.current);
    const ref = { id: trace.id, kind: trace.kind, callId: trace.callId };
    for (let attempt = 0; ; attempt += 1) {
      try {
        const detail = await client.getMessageTraceEvent(botAlias, messageId, ref, options);
        if (detail) {
          rememberTraceEventDetail(cache, cacheKey, detail, (trace.payloadChars || 0) + (trace.summaryChars || 0));
        }
        return detail;
      } catch (err) {
        // An event that was just streamed reaches the history store a moment later.
        const notStoredYet = (err as { code?: string } | null)?.code === "trace_event_not_found";
        if (!notStoredYet || attempt >= TRACE_EVENT_DETAIL_RETRIES) {
          throw err;
        }
        await new Promise<void>((resolve) => {
          window.setTimeout(resolve, TRACE_EVENT_DETAIL_RETRY_DELAY_MS);
        });
      }
    }
  }, [botAlias, client]);

  const loadFullMessageTrace = useCallback(async (messageId: string) => {
    const details = await client.getMessageTrace(botAlias, messageId, {
      ...(agentOptions(activeAgentIdRef.current, executionModeRef.current) || {}),
      fullPayload: true,
    });
    return details.trace;
  }, [botAlias, client]);

  const loadConversations = useCallback(async (query = "") => {
    setConversationLoading(true);
    setError("");
    try {
      const data = await listScopedConversations(client, botAlias, query, activeAgentIdRef.current, executionModeRef.current);
      setConversations(data.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载历史会话失败");
    } finally {
      setConversationLoading(false);
    }
  }, [botAlias, client]);

  const loadFavorites = useCallback(async (query = "") => {
    const requestClient = client;
    const requestScopeKey = favoriteScopeKey;
    setFavoriteLoading(true);
    setFavoriteError("");
    try {
      const data = await client.listFavoriteAnswers(botAlias, query, {
        agentId: activeAgentId || "main",
        executionMode,
      });
      if (favoriteClientRef.current !== requestClient || favoriteScopeKeyRef.current !== requestScopeKey) {
        return null;
      }
      setFavoriteItems(data.items);
      return data.items;
    } catch (err) {
      if (favoriteClientRef.current !== requestClient || favoriteScopeKeyRef.current !== requestScopeKey) {
        return null;
      }
      const message = err instanceof Error ? err.message : "加载收藏失败";
      setFavoriteError(message);
      return null;
    } finally {
      if (favoriteClientRef.current === requestClient && favoriteScopeKeyRef.current === requestScopeKey) {
        setFavoriteLoading(false);
      }
    }
  }, [activeAgentId, botAlias, client, executionMode, favoriteScopeKey]);

  useEffect(() => {
    const current = favoriteAutoLoadRef.current;
    const matchesScope = current?.client === client && current.scopeKey === favoriteScopeKey;
    if (!matchesScope) {
      favoriteAutoLoadRef.current = null;
      setFavoriteItems([]);
      setFavoriteError("");
      migratedFavoriteScopeRef.current = "";
    }
    if (!isForeground || matchesScope) {
      return;
    }

    const request: NonNullable<typeof favoriteAutoLoadRef.current> = {
      client,
      scopeKey: favoriteScopeKey,
      state: "loading",
    };
    favoriteAutoLoadRef.current = request;
    void loadFavorites("").then((loaded) => {
      if (favoriteAutoLoadRef.current !== request) {
        return;
      }
      if (loaded === null) {
        favoriteAutoLoadRef.current = null;
        return;
      }
      request.state = "loaded";
    });
  }, [client, favoriteScopeKey, isForeground, loadFavorites]);

  useEffect(() => {
    const autoLoad = favoriteAutoLoadRef.current;
    if (
      !isMainSession
      || !isForeground
      || favoriteLoading
      || autoLoad?.client !== client
      || autoLoad.scopeKey !== favoriteScopeKey
      || autoLoad.state !== "loaded"
    ) {
      return;
    }
    if (migratedFavoriteScopeRef.current === favoriteScopeKey) {
      return;
    }
    migratedFavoriteScopeRef.current = favoriteScopeKey;
    const legacyKeys = readLegacyFavoriteAnswerKeys(botAlias, storageScope);
    if (legacyKeys.length === 0) {
      return;
    }
    const favoriteMap = favoriteItemsByMessageKey(favoriteItems);
    const messagesByKey = new Map<string, ChatMessage>();
    for (const item of itemsRef.current) {
      if (item.role === "assistant" && item.state === "done" && item.text.trim()) {
        messagesByKey.set(getMessageClientStateKey(item), item);
      }
    }
    const migratable = legacyKeys
      .filter((key) => !favoriteMap.has(key) && messagesByKey.has(key))
      .map((key) => ({ key, message: messagesByKey.get(key) as ChatMessage }));
    if (migratable.length === 0) {
      removeLegacyFavoriteAnswerKeys(botAlias, storageScope);
      return;
    }
    void (async () => {
      try {
        const created: FavoriteAnswerItem[] = [];
        for (const entry of migratable) {
          const input = favoriteAnswerInputForMessage(entry.message, entry.key, conversations);
          if (!input.conversationId) {
            continue;
          }
          created.push(await client.favoriteAnswer(botAlias, input, {
            agentId: activeAgentIdRef.current || "main",
            executionMode: executionModeRef.current,
          }));
        }
        if (created.length > 0) {
          setFavoriteItems((current) => {
            const byId = new Map(current.map((item) => [item.id, item]));
            for (const item of created) {
              byId.set(item.id, item);
            }
            return [...byId.values()].sort((a, b) => b.favoritedAt.localeCompare(a.favoritedAt));
          });
        }
        removeLegacyFavoriteAnswerKeys(botAlias, storageScope);
      } catch (err) {
        setFavoriteError(err instanceof Error ? err.message : "迁移旧收藏失败");
      }
    })();
  }, [
    activeAgentId,
    botAlias,
    client,
    conversations,
    executionMode,
    favoriteScopeKey,
    favoriteItems,
    favoriteLoading,
    isForeground,
    isMainSession,
    storageScope,
  ]);

  const canGlobalSearch = typeof client.searchConversations === "function";

  const runGlobalSearch = useCallback(async (rawQuery: string, sessionFilter = searchSessionFilter) => {
    if (globalSearchDebounceRef.current !== null) {
      window.clearTimeout(globalSearchDebounceRef.current);
      globalSearchDebounceRef.current = null;
    }
    const trimmed = rawQuery.trim();
    if (!client.searchConversations || !trimmed) {
      globalSearchReqSeqRef.current += 1;
      setGlobalSearchHits([]);
      setGlobalSearchLoading(false);
      setGlobalSearchError("");
      return;
    }
    const reqId = ++globalSearchReqSeqRef.current;
    setGlobalSearchLoading(true);
    setGlobalSearchError("");
    try {
      const result = await client.searchConversations(botAlias, trimmed, {
        sessionId: sessionFilter && sessionFilter !== "all" ? sessionFilter : "",
        limit: 50,
      });
      if (globalSearchReqSeqRef.current !== reqId) {
        return;
      }
      setGlobalSearchHits(result.items);
    } catch (err) {
      if (globalSearchReqSeqRef.current !== reqId) {
        return;
      }
      setGlobalSearchHits([]);
      setGlobalSearchError(err instanceof Error ? err.message : "搜索会话失败");
    } finally {
      if (globalSearchReqSeqRef.current === reqId) {
        setGlobalSearchLoading(false);
      }
    }
  }, [botAlias, client, searchSessionFilter]);

  const scheduleGlobalSearch = useCallback((rawQuery: string, sessionFilter = searchSessionFilter) => {
    if (globalSearchDebounceRef.current !== null) {
      window.clearTimeout(globalSearchDebounceRef.current);
      globalSearchDebounceRef.current = null;
    }
    if (!rawQuery.trim() || !client.searchConversations) {
      globalSearchReqSeqRef.current += 1;
      setGlobalSearchHits([]);
      setGlobalSearchLoading(false);
      setGlobalSearchError("");
      return;
    }
    setGlobalSearchLoading(true);
    globalSearchDebounceRef.current = window.setTimeout(() => {
      globalSearchDebounceRef.current = null;
      void runGlobalSearch(rawQuery, sessionFilter);
    }, 140);
  }, [client, runGlobalSearch, searchSessionFilter]);

  useEffect(() => () => {
    if (globalSearchDebounceRef.current !== null) {
      window.clearTimeout(globalSearchDebounceRef.current);
    }
    clearChatDomHighlights();
  }, []);

  const revealInSessionMatch = useCallback((
    match: InSessionSearchMatch,
    queryForHighlight: string,
    messagesSnapshot?: readonly ChatMessage[],
  ) => {
    cancelRevealScroll();
    forceAutoScrollRef.current = false;
    shouldStickToBottomRef.current = false;
    const msgs = messagesSnapshot ?? itemsRef.current;
    const neededTurns = visibleTurnCountForMessage(msgs, match.messageIndex);
    setVisibleTurnCount((prev) => Math.max(prev, neededTurns));
    window.setTimeout(() => {
      window.requestAnimationFrame(() => {
        messageListRef.current?.scrollToKey(match.messageClientStateKey);
        window.requestAnimationFrame(() => {
          const container = scrollContainerRef.current;
          const activeRange = applyChatDomHighlights(
            container,
            queryForHighlight,
            match.messageClientStateKey,
            match.occurrenceInMessage,
          );
          if (activeRange && container && !splitView && container.clientHeight > 0) {
            const rangeRect = activeRange.getBoundingClientRect();
            const containerRect = container.getBoundingClientRect();
            if (
              rangeRect.height > 0
              && (rangeRect.top < containerRect.top + 36 || rangeRect.bottom > containerRect.bottom - 36)
            ) {
              const delta = (rangeRect.top + rangeRect.height / 2) - (containerRect.top + containerRect.height / 2);
              container.scrollTop = Math.max(0, container.scrollTop + delta);
            }
          }
        });
      });
    }, 0);
  }, [cancelRevealScroll, splitView]);

  const activateInSessionSearchForTarget = useCallback((
    rawQuery: string,
    targetMessageId: string,
    messagesSnapshot: readonly ChatMessage[],
  ) => {
    const trimmed = rawQuery.trim();
    if (!trimmed) {
      if (targetMessageId) {
        scrollToFavoriteMessage(targetMessageId, "");
      }
      return;
    }
    setInSessionSearchOpen(true);
    setInSessionSearchQuery(trimmed);
    const built = buildInSessionSearchMatches(messagesSnapshot, trimmed, getMessageClientStateKey);
    if (built.matches.length === 0) {
      setInSessionSearchActiveIndex(0);
      if (targetMessageId) {
        scrollToFavoriteMessage(targetMessageId, "");
      }
      return;
    }
    const foundIndex = targetMessageId
      ? built.matches.findIndex((entry) => entry.messageId === targetMessageId)
      : -1;
    const chosenIndex = foundIndex >= 0 ? foundIndex : built.matches.length - 1;
    setInSessionSearchActiveIndex(chosenIndex);
    revealInSessionMatch(built.matches[chosenIndex], built.query, messagesSnapshot);
  }, [revealInSessionMatch]);

  async function handleOpenHistoryPanel(defaultTab: ConversationHistoryPanelTab = "history") {
    setHistoryPanelTab(defaultTab);
    setHistoryPanelOpen(true);
    if (defaultTab === "favorites") {
      await loadFavorites(conversationQuery);
      return;
    }
    if (defaultTab === "search") {
      await runGlobalSearch(conversationQuery, searchSessionFilter);
      return;
    }
    await loadConversations(conversationQuery);
  }

  function handleOpenGlobalSearch(initialQuery?: string) {
    if (!canGlobalSearch) {
      void handleOpenHistoryPanel("history");
      return;
    }
    const seedQuery = initialQuery !== undefined
      ? initialQuery
      : (inSessionSearchOpen && inSessionSearchQuery.trim() ? inSessionSearchQuery : conversationQuery);
    setConversationQuery(seedQuery);
    setHistoryPanelTab("search");
    setHistoryPanelOpen(true);
    void runGlobalSearch(seedQuery, searchSessionFilter);
  }

  async function handleSelectConversation(conversationId: string, jumpQuery = "", jumpMessageId = "") {
    if (isStreaming || voiceInputLocked) {
      setError("当前任务运行中，先终止或等待完成");
      return;
    }
    stopEndlessMode();
    setConversationLoading(true);
    setError("");
    try {
      const data = await selectScopedConversation(client, botAlias, conversationId, activeAgentIdRef.current, executionModeRef.current);
      stopAssistantPoll();
      stopSseRecoveryWatch();
      stopClusterTaskPoll();
      setClusterRunId("");
      setClusterTaskStatus(null);
      setClusterTaskError("");
      clusterRunIdRef.current = "";
      setTraceLoadState({});
      setItems(data.messages);
      itemsRef.current = data.messages;
      setVisibleTurnCount(CHAT_INITIAL_VISIBLE_TURNS);
      setConversations((prev) => prev.map((item) => (
        item.id === conversationId
          ? { ...item, ...data.conversation, active: true }
          : { ...item, active: false }
      )));
      setHistoryPanelOpen(false);
      const effectiveJumpQuery = jumpQuery.trim() || conversationQuery.trim();
      if (effectiveJumpQuery || jumpMessageId) {
        activateInSessionSearchForTarget(effectiveJumpQuery, jumpMessageId, data.messages);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "切换会话失败");
    } finally {
      setConversationLoading(false);
    }
  }

  function scrollToFavoriteMessage(messageId: string, messageKey: string) {
    window.setTimeout(() => {
      const messages = itemsRef.current;
      const index = messages.findIndex((item) => item.id === messageId || getMessageClientStateKey(item) === messageKey);
      if (index < 0) {
        setError("原回答已不在当前会话历史中");
        return;
      }
      const virtualKey = resolveMessageVirtualKey(messages, messageId, messageKey, getMessageClientStateKey);
      setVisibleTurnCount(visibleTurnCountForMessage(messages, index));
      window.requestAnimationFrame(() => {
        messageListRef.current?.scrollToKey(virtualKey);
      });
    }, 0);
  }

  async function handleSelectFavorite(favorite: FavoriteAnswerItem) {
    if (isStreaming) {
      setError("当前任务运行中，先终止或等待完成");
      return;
    }
    stopEndlessMode();
    setConversationLoading(true);
    setError("");
    try {
      const data = await selectScopedConversation(client, botAlias, favorite.conversationId, activeAgentIdRef.current, executionModeRef.current);
      stopAssistantPoll();
      stopSseRecoveryWatch();
      stopClusterTaskPoll();
      setClusterRunId("");
      setClusterTaskStatus(null);
      setClusterTaskError("");
      clusterRunIdRef.current = "";
      setTraceLoadState({});
      setItems(data.messages);
      setVisibleTurnCount(CHAT_INITIAL_VISIBLE_TURNS);
      itemsRef.current = data.messages;
      setConversations((prev) => prev.map((item) => (
        item.id === favorite.conversationId
          ? { ...item, ...data.conversation, active: true }
          : { ...item, active: false }
      )));
      setHistoryPanelOpen(false);
      scrollToFavoriteMessage(favorite.messageId, favorite.messageKey);
    } catch (err) {
      setError(err instanceof Error ? err.message : "打开收藏失败");
    } finally {
      setConversationLoading(false);
    }
  }

  async function handleDeleteFavorite(favorite: FavoriteAnswerItem) {
    setDeletingFavoriteId(favorite.id);
    setFavoriteError("");
    const previous = favoriteItems;
    setFavoriteItems((current) => current.filter((item) => item.id !== favorite.id));
    try {
      await client.deleteFavoriteAnswer(botAlias, favorite.id, {
        agentId: activeAgentIdRef.current || "main",
        executionMode: executionModeRef.current,
      });
    } catch (err) {
      setFavoriteItems(previous);
      setFavoriteError(err instanceof Error ? err.message : "取消收藏失败");
    } finally {
      setDeletingFavoriteId("");
    }
  }

  async function handleNewConversation() {
    if (isStreaming) {
      setError("当前任务运行中，先终止或等待完成");
      return;
    }
    // The current session is still empty, so it already is the new session.
    const activeSummary = conversations.find((conversation) => conversation.active);
    if (
      !loading
      && !itemsRef.current.some((item) => item.role !== "system")
      && !(activeSummary && activeSummary.messageCount > 0)
    ) {
      return;
    }
    stopEndlessMode();
    setConversationLoading(true);
    setError("");
    try {
      const data = await createScopedConversation(client, botAlias, activeAgentIdRef.current, executionModeRef.current);
      showCreatedConversation(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "创建会话失败");
    } finally {
      setConversationLoading(false);
    }
  }

  function showCreatedConversation(data: ConversationSelectResult) {
    stopAssistantPoll();
    stopSseRecoveryWatch();
    stopClusterTaskPoll();
    setClusterRunId("");
    setClusterTaskStatus(null);
    setClusterTaskError("");
    clusterRunIdRef.current = "";
    setTraceLoadState({});
    setItems(data.messages);
    setVisibleTurnCount(CHAT_INITIAL_VISIBLE_TURNS);
    setConversations((prev) => [
      data.conversation,
      ...prev.filter((item) => item.id !== data.conversation.id).map((item) => ({ ...item, active: false })),
    ]);
    setHistoryPanelOpen(false);
  }

  // Saving a CLI switch selects or creates the main CLI conversation elsewhere; follow it when this chat shows that scope.
  const followCreatedConversationRef = useRef<(detail: ConversationCreatedDetail) => void>(() => undefined);
  followCreatedConversationRef.current = (detail) => {
    if (
      detail.botAlias !== botAlias
      || !hasActivatedRef.current
      || isStreamingRef.current
      || (activeAgentIdRef.current || "main") !== "main"
    ) {
      return;
    }
    stopEndlessMode();
    setError("");
    showCreatedConversation(detail.result);
  };

  useEffect(() => {
    const handleConversationCreated = (event: Event) => {
      if (isConversationCreatedEvent(event)) {
        if (!isMainSession) {
          if (inheritsBotCli && event.detail.botAlias === botAlias) void pollAssistantStateRef.current?.();
          return;
        }
        const followsMainChat = (
          event.detail.botAlias === botAlias
          && hasActivatedRef.current
          && !isStreamingRef.current
          && (activeAgentIdRef.current || "main") === "main"
        );
        if (followsMainChat) {
          const nextCliType = String(event.detail.result.conversation.cliType || "").trim();
          if (nextCliType) {
            void loadCliParams(nextCliType as CliType);
            setBotOverview((current) => {
              if (!current) {
                return current;
              }
              const next = {
                ...current,
                cliType: nextCliType as CliType,
                activeConversationId: event.detail.result.conversation.id,
              };
              botOverviewRef.current = next;
              return next;
            });
          }
        }
        followCreatedConversationRef.current(event.detail);
      }
    };
    window.addEventListener(CONVERSATION_CREATED_EVENT, handleConversationCreated);
    return () => window.removeEventListener(CONVERSATION_CREATED_EVENT, handleConversationCreated);
  }, [botAlias, inheritsBotCli, isMainSession, loadCliParams]);

  async function handleDeleteConversation(conversation: ConversationSummary, deleteNativeSession: boolean) {
    if (isStreamingRef.current) {
      setError("当前任务运行中，先终止或等待完成");
      return;
    }
    stopEndlessMode();
    setDeletingConversationId(conversation.id);
    setConversationLoading(true);
    setError("");
    try {
      const data = await deleteScopedConversation(
        client,
        botAlias,
        conversation.id,
        activeAgentIdRef.current,
        deleteNativeSession,
        executionModeRef.current,
      );
      setConversations(data.items);
      setFavoriteItems((current) => current.filter((favorite) => favorite.conversationId !== conversation.id));
      if (conversation.active || data.messages) {
        const nextMessages = data.messages || [];
        stopAssistantPoll();
        stopSseRecoveryWatch();
        stopClusterTaskPoll();
        setClusterRunId("");
        setClusterTaskStatus(null);
        setClusterTaskError("");
        clusterRunIdRef.current = "";
        setTraceLoadState({});
        setItems(nextMessages);
        setVisibleTurnCount(CHAT_INITIAL_VISIBLE_TURNS);
        itemsRef.current = nextMessages;
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "删除会话失败");
    } finally {
      setConversationLoading(false);
      setDeletingConversationId("");
    }
  }

  async function handleDeleteAllConversations(deleteNativeSession: boolean) {
    if (isStreamingRef.current) {
      setError("当前任务运行中，先终止或等待完成");
      return;
    }
    stopEndlessMode();
    setDeletingConversationId("__all__");
    setConversationLoading(true);
    setError("");
    try {
      const data = await deleteAllScopedConversations(
        client,
        botAlias,
        activeAgentIdRef.current,
        deleteNativeSession,
        executionModeRef.current,
      );
      stopAssistantPoll();
      stopSseRecoveryWatch();
      stopClusterTaskPoll();
      setClusterRunId("");
      setClusterTaskStatus(null);
      setClusterTaskError("");
      clusterRunIdRef.current = "";
      setTraceLoadState({});
      setConversations(data.items);
      setFavoriteItems([]);
      setItems(data.messages);
      setVisibleTurnCount(CHAT_INITIAL_VISIBLE_TURNS);
      itemsRef.current = data.messages;
      setHistoryPanelOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "删除全部会话失败");
    } finally {
      setConversationLoading(false);
      setDeletingConversationId("");
    }
  }

  const handleSelectAgent = useCallback((agentId: string) => {
    const normalized = agentId || "main";
    resetChatQueue();
    activeAgentIdRef.current = normalized;
    setActiveAgentId(normalized);
    window.localStorage.setItem(activeAgentStorageKey(botAlias, storageScope), normalized);
    clusterTeamRunIdRef.current = normalized === "main" ? "" : clusterRunIdRef.current || clusterTeamRunIdRef.current;
    cancelInactiveChatTransport();
    loadingRef.current = true;
    setLoading(true);
    setError("");
    setItems([]);
    setVisibleTurnCount(CHAT_INITIAL_VISIBLE_TURNS);
    setConversations([]);
    setTraceLoadState({});
    setPendingAttachments([]);
    setHistoryPanelOpen(false);
    isStreamingRef.current = false;
    streamModeRef.current = "";
    setIsStreaming(false);
    setStreamMode("");
    setStreamStartedAtMs(null);
    const requestedExecutionMode = executionModeRef.current;

    Promise.all([
      listScopedMessages(client, botAlias, normalized, requestedExecutionMode),
      getScopedOverview(client, botAlias, normalized, requestedExecutionMode),
      listScopedConversations(client, botAlias, "", normalized, requestedExecutionMode),
    ])
      .then(([snapshot, overview, conversationData]) => {
        if (activeAgentIdRef.current !== normalized || executionModeRef.current !== requestedExecutionMode) {
          return;
        }
        historyRevisionStateRef.current.seed(
          historyScopeForSnapshot(botAlias, normalized, requestedExecutionMode, snapshot, overview),
          snapshot,
        );
        setBotOverview(overview);
        setConversations(conversationData.items);
        setWorkingDir(overview.remoteWorkspace?.root || overview.workingDir || "");
        restoreClusterRunFromOverview(overview);
        if (overview.agents && overview.agents.length > 0) {
          setAgents(overview.agents);
        }
        applyChatQueue(overview.chatQueue);
        const { shouldPoll } = applyHistoryView(snapshot.items, overview);
        if (normalized === "main") {
          setClusterTeamSnapshot(null);
        }
        loadingRef.current = false;
        setLoading(false);
        if (!shouldPoll && hasWaitingQueuedMessage(overview.chatQueue)) {
          scheduleAssistantPoll(QUEUED_TURN_FOLLOW_UP_DELAY_MS);
        }
      })
      .catch((err: Error) => {
        if (activeAgentIdRef.current !== normalized || executionModeRef.current !== requestedExecutionMode) {
          return;
        }
        setError(err.message || "切换 agent 失败");
        loadingRef.current = false;
        setLoading(false);
      });
  }, [applyChatQueue, applyHistoryView, botAlias, cancelInactiveChatTransport, client, resetChatQueue, restoreClusterRunFromOverview, scheduleAssistantPoll, storageScope]);

  useEffect(() => {
    if (botOverview?.cluster?.enabled === false) {
      setClusterTeamSnapshot(null);
      clearClusterTaskState();
    }
    if (botOverview?.cluster?.enabled === false && activeAgentId !== "main") {
      handleSelectAgent("main");
    }
  }, [activeAgentId, botOverview?.cluster?.enabled, clearClusterTaskState, handleSelectAgent]);

  const handleAttachFiles = useCallback(async (files: File[]) => {
    if (files.length === 0) {
      return;
    }

    if (botOverviewRef.current?.cliType === "deepseek" && files.some((file) => (
      /^(image|audio)\//i.test(file.type) || /\.(png|jpe?g|gif|webp|bmp|svg|heic|avif|ico|tiff?|mp3|wav|ogg|m4a|aac|flac|opus|weba)$/i.test(file.name)
    ))) {
      setError("DeepSeek Harness 暂不支持图片或语音附件");
      return;
    }
    if (attachmentUploadAbortControllerRef.current) {
      return;
    }
    if (!confirmLargeFileUploads(files)) {
      return;
    }
    setError("");
    const controller = new AbortController();
    attachmentUploadAbortControllerRef.current = controller;
    const isTracked = () => attachmentUploadAbortControllerRef.current === controller;
    try {
      for (const [index, file] of files.entries()) {
        const batch = { filename: file.name, fileIndex: index + 1, fileCount: files.length };
        setAttachmentUploadProgress({ ...batch, uploadedBytes: 0, totalBytes: file.size, percent: 0 });
        const uploaded = await client.uploadChatAttachment(botAlias, file, (progress) => {
          if (isTracked() && !controller.signal.aborted) {
            setAttachmentUploadProgress({ ...batch, ...progress });
          }
        }, controller.signal);
        if (!isTracked()) {
          return;
        }
        // Keep finished files attached so a later failure or cancellation does not orphan them.
        const attachment: PendingChatAttachment = {
          ...uploaded,
          id: `${uploaded.savedPath}-${Date.now()}-${Math.random().toString(16).slice(2)}`,
        };
        setPendingAttachments((prev) => [...prev, attachment]);
      }
    } catch (err) {
      if (isTracked() && !isAbortError(err)) {
        setError(err instanceof Error ? err.message : "上传附件失败");
      }
    } finally {
      if (isTracked()) {
        attachmentUploadAbortControllerRef.current = null;
        setAttachmentUploadProgress(null);
      }
    }
  }, [botAlias, client]);

  const handleCancelAttachmentUpload = useCallback(() => {
    attachmentUploadAbortControllerRef.current?.abort();
  }, []);

  useEffect(() => () => {
    attachmentUploadAbortControllerRef.current?.abort();
    attachmentUploadAbortControllerRef.current = null;
  }, []);

  const handleRemoveAttachment = useCallback((attachmentId: string) => {
    const removedAttachment = pendingAttachments.find((attachment) => attachment.id === attachmentId);
    if (!removedAttachment) {
      return;
    }

    setPendingAttachments((prev) => prev.filter((attachment) => attachment.id !== attachmentId));
    setError("");
    void client.deleteChatAttachment(botAlias, removedAttachment.savedPath).catch((err) => {
      setError(err instanceof Error ? err.message : "删除附件失败");
      setPendingAttachments((prev) => (
        prev.some((attachment) => attachment.id === removedAttachment.id)
          ? prev
          : [...prev, removedAttachment]
      ));
    });
  }, [botAlias, client, pendingAttachments]);

  const handleDeleteAttachment = useCallback(async (messageId: string, savedPath: string) => {
    const attachmentStateKey = getRenderedAttachmentStateKey(messageId, savedPath);

    setDeletingAttachmentKeys((prev) => ({
      ...prev,
      [attachmentStateKey]: true,
    }));
    setError("");

    try {
      await client.deleteChatAttachment(botAlias, savedPath);
      setDeletedAttachmentKeys((prev) => ({
        ...prev,
        [attachmentStateKey]: true,
      }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "删除附件失败");
    } finally {
      setDeletingAttachmentKeys((prev) => {
        if (!prev[attachmentStateKey]) {
          return prev;
        }
        const nextState = { ...prev };
        delete nextState[attachmentStateKey];
        return nextState;
      });
    }
  }, [botAlias, client]);

  // Puts text back in the composer without losing anything typed there since.
  const restoreDraftToComposer = useCallback((draft: { text: string; attachments: PendingChatAttachment[] }) => {
    if (draft.attachments.length > 0) {
      setPendingAttachments((prev) => [
        ...prev,
        ...draft.attachments.filter((attachment) => !prev.some((item) => item.id === attachment.id)),
      ]);
    }
    const current = composerRef.current?.getDraft() || "";
    composerRef.current?.setDraft(current.trim() ? `${draft.text}\n\n${current}` : draft.text);
  }, []);

  // An older page kept the queue in this browser, where the host never saw it; hand it back once.
  useEffect(() => {
    if (loading || readOnly || activeAgentId !== "main") {
      return;
    }
    const legacy = takeLegacyQueuedMessage(queuedMessageStorageKey(botAlias, "main", storageScope, sessionId));
    if (legacy) {
      restoreDraftToComposer(legacy);
    }
  }, [activeAgentId, botAlias, loading, readOnly, restoreDraftToComposer, sessionId, storageScope]);

  const sendMessageInternal = useCallback(async (
    text: string,
    options: {
      attachments?: PendingChatAttachment[];
      clearPendingAttachments?: boolean;
      /** A direct send the host refuses before its turn starts waits in the host queue instead. */
      queueOnBusy?: ChatQueueInput;
      background?: boolean;
      reuseAssistant?: ChatMessage;
      sendOptions?: ChatSendOptions;
      onSuccess?: (message: ChatMessage) => void;
      onError?: (message: string) => void;
      onEndlessError?: (message: ChatMessage, attempt: number, nextDelayMs?: number, retryAtMs?: number) => void;
    } = {},
  ) => {
    const sendBotAlias = botAlias;
    const sendAgentId = activeAgentIdRef.current || "main";
    if (sendAgentId !== "main") {
      options.onError?.("不能直接给子 Agent 发消息");
      return;
    }
    const composedText = buildComposedMessageText(text, options.attachments || []);
    if (!composedText) {
      return;
    }

    const localStartedAtMs = Date.now();
    const sseAbortController = typeof AbortController !== "undefined" ? new AbortController() : null;
    const detachReader = () => sseAbortController?.abort();
    detachSseReaderRef.current = detachReader;
    assistantSendVersionRef.current += 1;
    const sendVersion = assistantSendVersionRef.current;
    const displayUserText = options.sendOptions?.visibleText || composedText;
    const backgroundSend = options.background === true;
    const reuseAssistant = options.reuseAssistant;
    const userMessage: ChatMessage | null = backgroundSend ? null : {
      id: `user-${Date.now()}`,
      role: "user",
      text: displayUserText,
      createdAt: new Date().toISOString(),
      state: "done",
    };
    const assistantId = reuseAssistant?.meta?.renderKey || `assistant-${Date.now()}`;
    const assistantMessage: ChatMessage = {
      id: reuseAssistant?.id || assistantId,
      role: "assistant",
      text: "",
      createdAt: reuseAssistant?.createdAt || new Date().toISOString(),
      state: "streaming",
      ...(reuseAssistant
        ? {}
        : {
            meta: { renderKey: assistantId },
          }),
    };
    activeTurnBindingRef.current = {
      localAssistantId: assistantId,
      turnId: reuseAssistant?.turnId || "",
      assistantMessageId: reuseAssistant?.id || "",
      codexServer: botOverviewRef.current?.cliType === "codex_server",
      streamStartedAtMs: localStartedAtMs,
    };

    setError("");
    setEndlessRetryDeadlineMs(null);
    if (options.clearPendingAttachments) {
      setPendingAttachments([]);
    }
    stopAssistantPoll();
    stopSseRecoveryWatch();
    stopClusterTaskPoll();
    setClusterRunId("");
    setClusterTaskStatus(null);
    setClusterTaskError("");
    clusterRunIdRef.current = "";
    forceAutoScrollRef.current = true;
    shouldStickToBottomRef.current = true;
    traceInspectionAutoScrollPausedRef.current = false;
    streamBatcher.cancel();
    setItems((prev) => {
      if (reuseAssistant) {
        const target: ActiveAssistantTarget = {
          localAssistantId: assistantId,
          assistantMessageId: reuseAssistant.id,
          turnId: reuseAssistant.turnId,
          streamStartedAtMs: localStartedAtMs,
        };
        return updateActiveAssistantMessage(prev, target, (item) => {
          let nextItem: ChatMessage = {
            ...item,
            ...assistantMessage,
            meta: mergeMessageMeta(item.meta, assistantMessage.meta),
          };
          if (item.state === "error") {
            nextItem = {
              ...nextItem,
              text: "",
              state: "streaming",
            };
          }
          return nextItem;
        });
      }
      return backgroundSend
        ? [...prev, assistantMessage]
        : [...prev, userMessage as ChatMessage, assistantMessage];
    });
    isStreamingRef.current = true;
    streamModeRef.current = "sse";
    setIsStreaming(true);
    setStreamMode("sse");
    setStreamStartedAtMs(localStartedAtMs);
    // A check still in flight belongs to the previous stream and must not hold this one back.
    sseStallCountRef.current = 0;
    sseRecoveryRunningRef.current = false;
    sseRecoveryQueuedRef.current = false;
    sseLastEventAtRef.current = localStartedAtMs;
    sseLastActivityAtRef.current = localStartedAtMs;
    emitBotActivityForActiveAgent("busy");
    let streamTurnId = "";
    let streamAssistantMessageId = "";
    let streamUserMessageId = userMessage?.id || "";
    const captureStreamStatus = (status: ChatStatusUpdate) => {
      if (status.turnId) streamTurnId = status.turnId;
      if (status.assistantMessageId) streamAssistantMessageId = status.assistantMessageId;
      const previousUserMessageId = streamUserMessageId;
      if (status.userMessageId) streamUserMessageId = status.userMessageId;
      setItems((current) => applyUserTranslationUpdate(current, previousUserMessageId, status));
      const activeBinding = activeTurnBindingRef.current;
      if (activeBinding?.localAssistantId === assistantId) {
        if (streamTurnId) activeBinding.turnId = streamTurnId;
        if (streamAssistantMessageId) activeBinding.assistantMessageId = streamAssistantMessageId;
      }
    };
    const streamEventBinding = () => ({
      ...(streamTurnId ? { turnId: streamTurnId } : {}),
      ...(streamAssistantMessageId ? { assistantMessageId: streamAssistantMessageId } : {}),
    });
    const activeAssistantTarget = (message?: ChatMessage): ActiveAssistantTarget => ({
      localAssistantId: assistantId,
      assistantMessageId: message?.id || streamAssistantMessageId || undefined,
      turnId: message?.turnId || streamTurnId || undefined,
      streamStartedAtMs: localStartedAtMs,
    });
    const acceptStreamEvent = () => sendVersion === assistantSendVersionRef.current;
    let recoverIncompleteStream = false;
    try {
      let usingPreviewReplace = false;
      const handleEndlessError = (message: ChatMessage, attempt: number, nextDelayMs = 0, retryAtMs?: number) => {
        if (!acceptStreamEvent()) {
          return;
        }
        const previousTarget = activeAssistantTarget();
        streamBatcher.flush();
        streamTurnId = "";
        streamAssistantMessageId = "";
        usingPreviewReplace = false;
        const visibleError: ChatMessage = { ...message, state: "error" };
        const receivedAtMs = Date.now();
        const receivedAt = new Date(receivedAtMs).toISOString();
        markSseActivity();
        setItems((current) => updateActiveAssistantMessage(
          current,
          previousTarget,
          (item) => {
            const sequence = Math.max(
              0,
              ...(item.meta?.endlessEvents || []).map((event) => Number(event.sequence) || 0),
            ) + 1;
            const meta = mergeMessageMeta(item.meta, {
              completionState: "streaming",
              endlessEvents: [{
                kind: "error",
                sequence,
                attempt: Math.max(0, Math.floor(attempt || 0)),
                text: visibleError.text || "Continue 执行失败",
                createdAt: receivedAt,
              }],
            });
            return { ...item, text: "", state: "streaming", ...(meta ? { meta } : {}) };
          },
        ));
        setEndlessModeActive(true);
        endlessModeRef.current = true;
        const serverRetryAtMs = typeof retryAtMs === "number" && Number.isFinite(retryAtMs) && retryAtMs > receivedAtMs
          ? retryAtMs
          : null;
        setEndlessRetryDeadlineMs(serverRetryAtMs || receivedAtMs + Math.max(0, nextDelayMs));
        const activeBinding = activeTurnBindingRef.current;
        if (activeBinding?.localAssistantId === assistantId) {
          activeBinding.turnId = "";
          activeBinding.assistantMessageId = "";
        }
        options.onEndlessError?.(visibleError, attempt, nextDelayMs, retryAtMs);
      };
      const handleEndlessContinue = (attempt: number) => {
        if (!acceptStreamEvent()) {
          return;
        }
        markSseActivity();
        setEndlessRetryDeadlineMs(null);
        setItems((current) => updateActiveAssistantMessage(
          current,
          activeAssistantTarget(),
          (item) => {
            const sequence = Math.max(
              0,
              ...(item.meta?.endlessEvents || []).map((event) => Number(event.sequence) || 0),
            ) + 1;
            const meta = mergeMessageMeta(item.meta, {
              completionState: "streaming",
              endlessEvents: [{
                kind: "continue",
                sequence,
                attempt: Math.max(0, Math.floor(attempt || 0)),
                text: "Continue",
                createdAt: new Date().toISOString(),
              }],
            });
            return { ...item, text: "", state: "streaming", ...(meta ? { meta } : {}) };
          },
        ));
      };
      const requestSendOptions: ChatSendOptions | undefined = (() => {
        const baseOptions = options.sendOptions
          ? (
            activeAgentIdRef.current === "main"
              ? options.sendOptions
              : { ...options.sendOptions, agentId: activeAgentIdRef.current }
          )
          : (
            activeAgentIdRef.current === "main"
              ? undefined
              : { agentId: activeAgentIdRef.current }
          );
        return sseAbortController
          ? { ...(baseOptions || {}), signal: sseAbortController.signal }
          : baseOptions;
      })();
      const onChunk = (chunk: string) => {
        if (!acceptStreamEvent()) {
          return;
        }
        markSseActivity();
        streamBatcher.enqueue({
          kind: "chunk",
          sendVersion,
          assistantId,
          ...streamEventBinding(),
          streamStartedAtMs: localStartedAtMs,
          chunk,
        });
      };
      const onStatus = (status: ChatStatusUpdate) => {
        if (!acceptStreamEvent()) {
          return;
        }
        markSseActivity();
        captureStreamStatus(status);
        if (typeof status.elapsedSeconds === "number") {
          setStreamStartedAtMs(resolveStreamStartMs(itemsRef.current, status.elapsedSeconds));
        }
        if (status.clusterRunId && status.clusterRunId !== clusterRunIdRef.current) {
          clusterRunIdRef.current = status.clusterRunId;
          setClusterRunId(status.clusterRunId);
          setClusterTaskStatus(null);
          setClusterTaskError("");
          void pollClusterTasks();
        }
        if (typeof status.replaceText === "string") {
          usingPreviewReplace = true;
        }
        streamBatcher.enqueue({
          kind: "status",
          sendVersion,
          assistantId,
          ...streamEventBinding(),
          streamStartedAtMs: localStartedAtMs,
          userMessageId: streamUserMessageId,
          status,
        });
      };
      const onTrace = (traceEvent: ChatTraceEvent) => {
        if (!acceptStreamEvent()) {
          return;
        }
        markSseActivity();
        streamBatcher.enqueue({
          kind: "trace",
          sendVersion,
          assistantId,
          ...streamEventBinding(),
          streamStartedAtMs: localStartedAtMs,
          trace: traceEvent,
          usingPreviewReplace,
        });
      };
      const finalMessage = await client.sendMessage(
        botAlias,
        composedText,
        onChunk,
        onStatus,
        onTrace,
        requestSendOptions,
        handleEndlessError,
        handleEndlessContinue,
      );

      streamBatcher.flush();
      if (sendVersion !== assistantSendVersionRef.current) {
        return;
      }

      const elapsedSeconds = typeof finalMessage.elapsedSeconds === "number"
        ? finalMessage.elapsedSeconds
        : Math.max(0, Math.floor((Date.now() - localStartedAtMs) / 1000));
      const finalizedMessage: ChatMessage = normalizeResolvedFinalMessage({
        ...finalMessage,
        elapsedSeconds,
      });
      setEndlessRetryDeadlineMs(null);
      const activeBinding = activeTurnBindingRef.current;
      if (activeBinding?.localAssistantId === assistantId) {
        activeBinding.turnId = finalizedMessage.turnId || streamTurnId;
        activeBinding.assistantMessageId = finalizedMessage.id || streamAssistantMessageId;
      }
      const callbackMessage = finalizedMessage.state === "done"
        ? { ...finalizedMessage, meta: compactCompletedMessageMeta(finalizedMessage.meta, finalizedMessage.text) }
        : finalizedMessage;

      const mergeFinalMessage = (item: ChatMessage, final: ChatMessage) => {
        const mergedMeta = mergeMessageMeta(
          item.meta,
          final.meta,
          undefined,
          { traceMode: "replace" },
        );
        return {
          ...final,
          ...mergeMessageTranslation(item, final),
          meta: final.state === "done" ? compactCompletedMessageMeta(mergedMeta, final.text) : mergedMeta,
        };
      };
      setItems((prev) => {
        if (reuseAssistant) {
          return updateActiveAssistantMessage(
            prev,
            { localAssistantId: assistantId, streamStartedAtMs: localStartedAtMs },
            (item) => mergeFinalMessage(item, finalizedMessage),
          );
        }
        return upsertActiveAssistantMessage(
          prev,
          activeAssistantTarget(finalizedMessage),
          finalizedMessage,
          mergeFinalMessage,
        );
      });
      options.onSuccess?.(callbackMessage);
      if (finalizedMessage.state !== "error" && !isCancelledChatCompletion(finalizedMessage)) {
        onUnreadResult?.(
          botAlias,
          finalizedMessage.updatedAt || "",
          !isVisibleRef.current || document.visibilityState === "hidden",
        );
      }
      if (clusterRunIdRef.current) {
        void pollClusterTasks();
      }
    } catch (err) {
      streamBatcher.flush();
      const refused = err instanceof WebApiClientError && isAdmissionRejection(err.code) && !streamTurnId;
      if (options.queueOnBusy && refused) {
        // Another page or channel took the chat first: wait on the host behind that turn.
        if (sendVersion === assistantSendVersionRef.current) {
          setItems((items) => items.filter((item) => item.id !== userMessage?.id && item.id !== assistantId));
        }
        try {
          applyChatQueue(await client.enqueueChatMessage(sendBotAlias, options.queueOnBusy));
        } catch (queueErr) {
          restoreDraftToComposer(options.queueOnBusy);
          setError(queueErr instanceof Error ? queueErr.message : "排队失败");
        }
        return;
      }
      if (sendVersion !== assistantSendVersionRef.current) {
        return;
      }
      if (isChatStreamIncompleteError(err)) {
        recoverIncompleteStream = true;
        streamTurnId = err.turnId || err.partialMessage.turnId || streamTurnId;
        streamAssistantMessageId = err.assistantMessageId || err.partialMessage.id || streamAssistantMessageId;
        const partialMessage: ChatMessage = {
          ...err.partialMessage,
          state: "streaming",
        };
        setItems((prev) => {
          const mergePartialMessage = (item: ChatMessage) => {
            const meta = mergeMessageMeta(item.meta, partialMessage.meta);
            return {
              ...partialMessage,
              text: partialMessage.text || item.text,
              ...(meta ? { meta } : {}),
            };
          };
          if (reuseAssistant) {
            return updateActiveAssistantMessage(
              prev,
              { localAssistantId: assistantId, streamStartedAtMs: localStartedAtMs },
              mergePartialMessage,
            );
          }
          return upsertActiveAssistantMessage(
            prev,
            activeAssistantTarget(partialMessage),
            partialMessage,
            (item) => mergePartialMessage(item),
          );
        });
      } else {
        const message = err instanceof Error ? err.message : "发送失败";
        const cancelled = err instanceof WebApiClientError && (err.code === "cancelled" || err.code === "canceled");
        if (cancelled || findActiveAssistantIndex(itemsRef.current, activeAssistantTarget()) >= 0) {
          setItems((prev) => updateActiveAssistantMessage(prev, activeAssistantTarget(), (item) => ({
            ...item,
            ...(cancelled ? { meta: { ...item.meta, completionState: "cancelled" } } : { text: message }),
            state: "error",
          })));
        } else {
          setError(message);
        }
        options.onError?.(message);
      }
    } finally {
      if (detachSseReaderRef.current === detachReader) detachSseReaderRef.current = null;
      if (sendVersion !== assistantSendVersionRef.current) {
        return;
      }
      stopSseRecoveryWatch();
      sseLastActivityAtRef.current = null;
      if (recoverIncompleteStream) {
        isStreamingRef.current = true;
        streamModeRef.current = "poll";
        setIsStreaming(true);
        setStreamMode("poll");
        scheduleAssistantPoll(0);
      } else {
        if (activeTurnBindingRef.current?.localAssistantId === assistantId) {
          activeTurnBindingRef.current = null;
        }
        resumeTerminalAutoScroll();
        isStreamingRef.current = false;
        streamModeRef.current = "";
        setIsStreaming(false);
        setStreamMode("");
        setStreamStartedAtMs(null);
        localStreamEndedAtRef.current = Date.now();
        emitBotActivityForActiveAgent("idle");
        if (queuedMessageRef.current?.status === "queued") {
          scheduleAssistantPoll(QUEUED_TURN_FOLLOW_UP_DELAY_MS);
        }
      }
    }
  }, [applyChatQueue, botAlias, client, markSseActivity, onUnreadResult, pollClusterTasks, restoreDraftToComposer, resumeTerminalAutoScroll, scheduleAssistantPoll, stopAssistantPoll, stopClusterTaskPoll, stopSseRecoveryWatch, streamBatcher]);

  const handleExecutePlan = useCallback(async (messageId: string, content: string) => {
    if (activeAgentIdRef.current !== "main") {
      return;
    }
    const planContent = content.trim();
    if (!planContent) {
      return;
    }
    const planTitle = extractPlanTitle(itemsRef.current.find((item) => item.id === messageId)?.text || "");
    setPlanMode(false);
    setExecutingPlanMessageId(messageId);
    setPlanExecuteError("");
    setConversationLoading(true);
    setError("");
    try {
      const result = await client.executePlan(botAlias, {
        content: planContent,
        title: planTitle,
        agentId: activeAgentIdRef.current !== "main" ? activeAgentIdRef.current : undefined,
      });
      stopAssistantPoll();
      stopSseRecoveryWatch();
      stopClusterTaskPoll();
      setClusterRunId("");
      setClusterTaskStatus(null);
      setClusterTaskError("");
      clusterRunIdRef.current = "";
      setTraceLoadState({});
      setItems(result.messages);
      setVisibleTurnCount(CHAT_INITIAL_VISIBLE_TURNS);
      setConversations((prev) => [result.conversation, ...prev.map((item) => ({ ...item, active: false }))]);
      setHistoryPanelOpen(false);
      await sendMessageInternal(result.executionMessage, {
        sendOptions: { taskMode: "standard" },
      });
    } catch (err) {
      const message = err instanceof Error ? err.message : "执行方案失败";
      setPlanExecuteError(message);
      setError(message);
    } finally {
      setExecutingPlanMessageId("");
      setConversationLoading(false);
    }
  }, [botAlias, botOverview, client, sendMessageInternal, setPlanMode, stopAssistantPoll, stopClusterTaskPoll, stopSseRecoveryWatch]);

  const handleSend = useCallback(async (text: string) => {
    if (activeAgentIdRef.current !== "main") {
      return;
    }
    stopEndlessMode();
    const isExecutingPlanPrompt = isPlanExecutionPrompt(text);
    if (planMode && isExecutingPlanPrompt) {
      setPlanMode(false);
    }
    const shouldSendPlanMode = planMode && !isExecutingPlanPrompt;
    const sendOptions = isExecutingPlanPrompt
      ? {
        taskMode: "standard" as const,
      }
      : shouldSendPlanMode
      ? {
        taskMode: "plan" as const,
      }
      : undefined;
    const voiceTaskBinding = voiceTaskBindingRef.current;
    if (voiceTaskBinding?.state === "active") {
      const composedText = buildComposedMessageText(text, pendingAttachments);
      if (!composedText) {
        return true;
      }
      const turnId = voiceTaskTurnId(voiceTaskBinding, activeTurnBindingRef.current);
      if (!turnId) {
        setError("当前语音任务尚未建立可追加的本地 turn");
        return false;
      }
      const requestId = createVoiceRequestId();
      setError("");
      try {
        const result = await client.steerMessage(
          botAlias,
          composedText,
          turnId,
          {
            taskMode: "standard",
            agentId: activeAgentIdRef.current || "main",
            executionMode: "cli",
            ...(voiceTaskBinding.conversationId
              ? { conversationId: voiceTaskBinding.conversationId }
              : { conversationId: resolveActiveConversationId(conversations, itemsRef.current) }),
            ...(typeof voiceTaskBinding.sessionEpoch === "number" ? { sessionEpoch: voiceTaskBinding.sessionEpoch } : {}),
            ...(voiceTaskBinding.codexTurnId ? { codexTurnId: voiceTaskBinding.codexTurnId } : {}),
            requestId,
          },
        );
        const resultStatus = "status" in result ? result.status : "accepted";
        if (resultStatus === "unknown") {
          setError("文字补充结果待确认，请通过历史检查是否已保存");
        }
        if (pendingAttachments.length > 0) {
          setPendingAttachments([]);
        }
        setComposerPulseKey((value) => value + 1);
        void pollAssistantStateRef.current?.({ allowDuringSse: true, forceHistory: true });
        return true;
      } catch (err) {
        setError(err instanceof Error ? err.message : "发送文字补充失败");
        return false;
      }
    }
    if (isStreamingRef.current) {
      const activeTurnBinding = activeTurnBindingRef.current;
      if (activeTurnBinding?.codexServer) {
        const composedText = buildComposedMessageText(text, pendingAttachments);
        if (!composedText) {
          return true;
        }
        if (!activeTurnBinding.turnId) {
          const message = "当前任务尚未建立可追加的 Codex turn";
          setError(message);
          return false;
        }
        setError("");
        try {
          const steeredMessage = await client.steerMessage(
            botAlias,
            composedText,
            activeTurnBinding.turnId,
            sendOptions,
          );
          const resolvedSteeredMessage = steerResultMessage(steeredMessage, activeTurnBinding.turnId);
          if (!resolvedSteeredMessage) {
            throw new Error("转向消息响应无效");
          }
          const userMessage: ChatMessage = {
            ...resolvedSteeredMessage,
            role: "user",
            turnId: resolvedSteeredMessage.turnId || activeTurnBinding.turnId,
            state: "done",
          };
          setItems((current) => {
            const assistantIndex = findActiveAssistantIndex(current, {
              localAssistantId: activeTurnBinding.localAssistantId,
              assistantMessageId: activeTurnBinding.assistantMessageId || undefined,
              turnId: activeTurnBinding.turnId,
              streamStartedAtMs: activeTurnBinding.streamStartedAtMs,
            });
            const nextItems = current.slice();
            nextItems.splice(assistantIndex >= 0 ? assistantIndex : nextItems.length, 0, userMessage);
            return nextItems;
          });
          if (pendingAttachments.length > 0) {
            setPendingAttachments([]);
          }
          setComposerPulseKey((value) => value + 1);
          return true;
        } catch (err) {
          setError(err instanceof Error ? err.message : "发送转向消息失败");
          return false;
        }
      }
    }
    const queueInput: ChatQueueInput = {
      text: text.trim(),
      attachments: pendingAttachments,
      ...(sendOptions?.taskMode ? { taskMode: sendOptions.taskMode } : {}),
    };
    // A busy chat, or one whose earlier message still waits, queues on the host; the host
    // starts it after the current turn even when no page is open.
    if (isStreamingRef.current || queuedMessageRef.current?.status === "queued") {
      if (!buildComposedMessageText(queueInput.text, queueInput.attachments)) {
        return;
      }
      setError("");
      try {
        applyChatQueue(await client.enqueueChatMessage(botAlias, queueInput));
      } catch (err) {
        setError(err instanceof Error ? err.message : "排队失败");
        return false;
      }
      const queuedAttachments = queueInput.attachments;
      if (queuedAttachments.length > 0) {
        setPendingAttachments((prev) => prev.filter((item) => !queuedAttachments.some((sent) => sent.id === item.id)));
      }
      setComposerPulseKey((value) => value + 1);
      return true;
    }
    setComposerPulseKey((value) => value + 1);
    void sendMessageInternal(text, {
      attachments: pendingAttachments,
      clearPendingAttachments: true,
      sendOptions,
      queueOnBusy: queueInput,
    });
    return true;
  }, [applyChatQueue, botAlias, client, pendingAttachments, planMode, sendMessageInternal, setPlanMode, stopEndlessMode]);

  // Cancelling hands the queued message back to the composer instead of discarding it.
  const restoreQueuedMessageToComposer = useCallback(async () => {
    const queued = queuedMessageRef.current;
    setQueueRestoreTargetId("");
    if (!queued) {
      return;
    }
    try {
      const result = await client.cancelQueuedChatMessage(botAlias, queued.id);
      applyChatQueue(result.chatQueue);
      const removed = result.removed;
      if (!removed) {
        setError("排队消息已开始发送，无法取消");
        return;
      }
      if (removed.attachments.length > 0) {
        setPendingAttachments((prev) => [
          ...prev,
          ...removed.attachments.filter((attachment) => !prev.some((item) => item.id === attachment.id)),
        ]);
      }
      composerRef.current?.setDraft(removed.text);
    } catch (err) {
      setError(err instanceof Error ? err.message : "取消排队消息失败");
    }
  }, [applyChatQueue, botAlias, client]);

  const handleCancelQueuedMessage = useCallback(() => {
    const queued = queuedMessageRef.current;
    if (!queued) {
      return;
    }
    if (composerRef.current?.getDraft().trim()) {
      setQueueRestoreTargetId(queued.id);
      return;
    }
    void restoreQueuedMessageToComposer();
  }, [restoreQueuedMessageToComposer]);

  const handleRetryQueuedMessage = useCallback(async () => {
    const queued = queuedMessageRef.current;
    if (!queued) {
      return;
    }
    setError("");
    try {
      const state = await client.retryQueuedChatMessage(botAlias, queued.id);
      applyChatQueue(state);
      if (hasWaitingQueuedMessage(state)) {
        scheduleAssistantPoll(QUEUED_TURN_FOLLOW_UP_DELAY_MS);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "重试排队消息失败");
    }
  }, [applyChatQueue, botAlias, client, scheduleAssistantPoll]);

  const handleContinueFinalAnswer = useCallback((options: { background?: boolean; reuseAssistant?: ChatMessage } = {}) => {
    if (activeAgentIdRef.current !== "main") {
      return;
    }
    const endlessMode = endlessModeRef.current;
    void sendMessageInternal("Continue", {
      background: options.background ?? endlessMode,
      reuseAssistant: options.reuseAssistant,
      sendOptions: {
        taskMode: "standard",
        skipInputTranslation: true,
        ...(endlessMode ? { endlessMode: true } : {}),
        ...(endlessMode && options.reuseAssistant?.meta?.endlessGroupId
          ? { endlessGroupId: options.reuseAssistant.meta.endlessGroupId }
          : {}),
        ...(endlessMode && options.reuseAssistant?.id
          ? { endlessParentMessageId: options.reuseAssistant.id }
          : {}),
      },
      onSuccess: endlessMode ? (message) => {
        if (!endlessModeRef.current) {
          return;
        }
        if (message.state !== "error") {
          stopEndlessMode();
        }
      } : undefined,
      onError: endlessMode ? () => {
        if (!endlessModeRef.current) {
          return;
        }
        stopEndlessMode();
      } : undefined,
    });
  }, [sendMessageInternal, stopEndlessMode]);

  const handleOpenEndlessMode = useCallback((message: ChatMessage) => {
    if (endlessModeRef.current || loadingRef.current || isStreamingRef.current) {
      return;
    }
    endlessModeTargetRef.current = message;
    setEndlessModeConfirmOpen(true);
  }, []);

  const handleConfirmEndlessMode = useCallback(() => {
    if (endlessModeRef.current) {
      return;
    }
    setEndlessModeConfirmOpen(false);
    endlessModeRef.current = true;
    setEndlessModeActive(true);
    const target = endlessModeTargetRef.current;
    endlessModeTargetRef.current = null;
    handleContinueFinalAnswer({
      background: true,
      ...(target ? { reuseAssistant: target } : {}),
    });
  }, [handleContinueFinalAnswer]);

  async function handleKillTask() {
    stopEndlessMode();
    if (!isStreamingRef.current) {
      return;
    }
    streamBatcher.flush();
    setActionLoading("kill");
    setError("");
    try {
      const result = await client.killTask(botAlias, {
        ...(activeAgentIdRef.current !== "main" ? { agentId: activeAgentIdRef.current } : {}),
      });
      if (result.killed === false && result.message) {
        appendSystemMessage(result.message);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "终止任务失败");
    } finally {
      setActionLoading("");
    }
  }

  async function handleToggleClusterMode() {
    const overview = botOverviewRef.current;
    const config = overview?.cluster;
    if (!config || clusterSaving || overview.canOperate === false) {
      return;
    }

    const requestScope = { botAlias, client };
    setClusterSaving(true);
    setError("");
    try {
      const result = await client.updateClusterConfig(botAlias, {
        enabled: !config.enabled,
        writePolicy: config.writePolicy,
        maxParallelAgents: config.maxParallelAgents,
        defaultTimeoutSeconds: config.defaultTimeoutSeconds,
        modelTiers: config.modelTiers,
        reasoningEfforts: config.reasoningEfforts,
      });
      if (
        clusterSaveScopeRef.current.botAlias !== requestScope.botAlias
        || clusterSaveScopeRef.current.client !== requestScope.client
      ) {
        return;
      }
      const current = botOverviewRef.current;
      if (current) {
        const next = { ...current, cluster: result.cluster };
        botOverviewRef.current = next;
        setBotOverview(next);
      }
    } catch (err) {
      if (
        clusterSaveScopeRef.current.botAlias === requestScope.botAlias
        && clusterSaveScopeRef.current.client === requestScope.client
      ) {
        setError(err instanceof Error ? err.message : "切换集群模式失败");
      }
    } finally {
      if (
        clusterSaveScopeRef.current.botAlias === requestScope.botAlias
        && clusterSaveScopeRef.current.client === requestScope.client
      ) {
        setClusterSaving(false);
      }
    }
  }

  async function handleDeepSeekSelectionChange(input: { provider?: string; model?: string; reasoningEffort?: string }) {
    if (cliParams?.cliType !== "deepseek" && cliParams?.cliType !== "opencode") {
      return;
    }
    const targetCliType = cliParams.cliType;
    const nextProvider = input.provider ?? selectedDeepSeekProvider;
    const providerChanged = nextProvider !== selectedDeepSeekProvider;
    const providerOption = deepSeekProviderOptions.find((provider) => provider.id === nextProvider);
    const providerModels = cliParams.modelOptionsByProvider?.[nextProvider] || [];
    const defaultModel = providerOption?.defaultModel || providerModels[0]?.id || selectedModel;
    const nextModel = input.model !== undefined
      ? input.model
      : providerChanged
      ? defaultModel
      : selectedModel;
    const selectedNextModel = providerModels.find((model) => model.id === nextModel);
    const defaultReasoningEffort = providerOption?.defaultReasoningEffort
      || selectedNextModel?.defaultReasoningEffort
      || selectedNextModel?.reasoningEfforts?.[0]
      || providerOption?.reasoningEfforts?.[0]
      || selectedReasoningEffort;
    const nextReasoningEffort = input.reasoningEffort !== undefined
      ? input.reasoningEffort
      : providerChanged
      ? defaultReasoningEffort
      : selectedReasoningEffort;
    const next = await client.updateDeepSeekSelection(botAlias, {
      ...(targetCliType === "opencode" ? { cliType: "opencode" } : {}),
      provider: nextProvider || null,
      model: nextModel && nextModel !== MODEL_OPTION_NONE ? nextModel : null,
      reasoningEffort: nextReasoningEffort || null,
      ...(activeAgentId !== "main" ? { agentId: activeAgentId } : {}),
    });
    setCliParams(next);
    const requiresSessionReset = targetCliType === "deepseek" && (next.selectionNotice || next.sessionReset || next.providerChanged || providerChanged);
    if (requiresSessionReset) {
      const notice = next.selectionNotice || "已切换 DeepSeek Provider，下一轮将建立新会话。";
      setSelectionNotice(notice);
      if (providerChanged) {
        appendSystemMessage(notice);
      }
    }
    if (requiresSessionReset) {
      try {
        const refreshedOverview = await getScopedOverview(client, botAlias, activeAgentIdRef.current, executionModeRef.current);
        botOverviewRef.current = refreshedOverview;
        setBotOverview(refreshedOverview);
      } catch {
        // The atomic selection has already been saved; keep the notice if overview refresh is unavailable.
      }
    }
  }

  async function handleProviderChange(nextProvider: string) {
    if (nextProvider === selectedDeepSeekProvider) {
      return;
    }

    setModelSaving(true);
    setError("");
    try {
      await handleDeepSeekSelectionChange({ provider: nextProvider });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Provider 切换失败");
    } finally {
      setModelSaving(false);
    }
  }

  async function handleModelChange(nextModel: string) {
    if (nextModel === selectedModel) {
      return;
    }

    setModelSaving(true);
    setError("");
    try {
      if (cliParams?.cliType === "deepseek" || cliParams?.cliType === "opencode") {
        await handleDeepSeekSelectionChange({ model: nextModel });
      } else if (cliParams) {
        let next = await client.updateCliParam(botAlias, "model", nextModel, cliParams.cliType);
        if (cliParams.cliType === "antigravity") {
          const effortOptions = next.schema.effort?.enum || [];
          const inferredEffort = inferAntigravityModelEffort(nextModel, effortOptions);
          if (inferredEffort && String(next.params.effort || "") !== inferredEffort) {
            next = await client.updateCliParam(botAlias, "effort", inferredEffort, next.cliType);
          }
        }
        setCliParams(next);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "模型切换失败");
    } finally {
      setModelSaving(false);
    }
  }

  async function handleReasoningEffortChange(nextReasoningEffort: string) {
    if (nextReasoningEffort === selectedReasoningEffort) {
      return;
    }

    setModelSaving(true);
    setError("");
    try {
      if (cliParams?.cliType === "deepseek" || cliParams?.cliType === "opencode") {
        await handleDeepSeekSelectionChange({ reasoningEffort: nextReasoningEffort });
      } else if (cliParams) {
        const next = await client.updateCliParam(botAlias, cliReasoningParamKey, nextReasoningEffort, cliParams.cliType);
        setCliParams(next);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "推理强度切换失败");
    } finally {
      setModelSaving(false);
    }
  }

  const handleSaveGlobalPromptPresets = useCallback(async (presets: PromptPreset[]) => {
    const nextPresets = await client.updateGlobalPromptPresets(presets);
    setBotOverview((prev) => {
      if (!prev || prev.alias !== botAlias) {
        return prev;
      }
      const next = { ...prev, globalPromptPresets: nextPresets };
      botOverviewRef.current = next;
      return next;
    });
  }, [botAlias, client]);

  const handleSaveBotPromptPresets = useCallback(async (presets: PromptPreset[]) => {
    const updated = await client.updateBotPromptPresets(botAlias, presets);
    const nextPresets = updated.promptPresets || [];
    setBotOverview((prev) => {
      if (!prev || prev.alias !== botAlias) {
        return prev;
      }
      const next = { ...prev, promptPresets: nextPresets };
      botOverviewRef.current = next;
      return next;
    });
  }, [botAlias, client]);

  const queueStatus = queuedMessage?.status === "failed"
    ? `发送失败 · ${queuedMessage.errorMessage || queuedMessage.errorCode || "未知原因"}`
    : "排队中";
  const queueHint = queuedMessage?.status === "failed" ? "" : "当前任务结束后由宿主自动发送，可以关闭页面";
  const terminateVisible = isStreaming || endlessModeActive || actionLoading === "kill";
  useEffect(() => {
    if (!isStreaming && !endlessModeActive) {
      setKillConfirmOpen(false);
    }
  }, [endlessModeActive, isStreaming]);
  const activeAgent = agents.find((agent) => agent.id === activeAgentId) || agents[0] || fallbackAgents()[0];
  const deepseekCli = botOverview?.cliType === "deepseek";
  const clusterMode = Boolean(botOverview?.cluster?.enabled);
  const activeConversation = conversations.find((conversation) => conversation.active);
  const liveClusterTeam = botOverview?.activeClusterRun?.team || activeConversation?.clusterTeam;
  const liveClusterTeamView: ClusterTeamViewSnapshot | null = liveClusterTeam?.assignments.length ? {
    team: liveClusterTeam,
    capacity: botOverview?.activeClusterRun?.capacity ?? botOverview?.cluster?.maxParallelAgents ?? 0,
    tasks: clusterTaskStatus?.tasks || botOverview?.activeClusterRun?.tasks?.tasks,
    slots: botOverview?.activeClusterRun?.slots,
  } : null;
  // The snapshot stands in while a child agent is shown and until the main chat has reloaded after it.
  const clusterTeamView = liveClusterTeamView
    || (activeAgentId !== "main" || loading ? clusterTeamSnapshot : null);
  const activeClusterAssignment = clusterTeamView?.team.assignments.find(
    (assignment) => assignment.agentId === activeAgentId,
  );
  const assistantName = activeAgentId === "main"
    ? botAlias
    : activeClusterAssignment?.name || activeAgent.name || botAlias;
  const childAgentReadOnly = activeAgentId !== "main";
  const chatMutationsDisabled = readOnly || childAgentReadOnly;
  const canCreateChatSession = !chatMutationsDisabled && botOverview && botOverview.canOperate !== false
    && (!botOverview.effectiveCapabilities || botOverview.effectiveCapabilities.includes("chat_send"));
  const chatDisabledReason = disabledReason || readOnlyReason || (readOnly ? "主机已关闭聊天，当前无法发送消息" : "");
  const killTaskDisabled = readOnly || (!isStreaming && !endlessModeActive) || actionLoading === "kill";
  const voiceEnabled = isMainSession && botOverview?.alias === botAlias
    && botOverview?.cliType === "codex_server"
    && botOverview.voice?.enabled === true
    && botOverview.effectiveCapabilities?.includes("chat_send") === true
    && !readOnly
    && !childAgentReadOnly;
  const voiceConversationId = resolveActiveConversationId(conversations, items)
    || botOverview?.activeConversationId
    || botOverview?.agents?.find((agent) => agent.id === activeAgentId)?.activeConversationId
    || "";
  const restoredVoiceTask = useMemo(
    () => isMainSession ? latestVoiceTaskBinding(items, botOverview?.runningReply) : null,
    [botOverview?.runningReply, isMainSession, items],
  );
  const voiceSession = useCodexVoiceSession({
    client,
    botAlias,
    agentId: activeAgentId,
    conversationId: voiceConversationId,
    sessionEpoch: botOverview?.sessionEpoch,
    taskBinding: restoredVoiceTask,
    scopeKey: JSON.stringify([accountId, executionMode, voiceConversationId, botOverview?.sessionEpoch]),
    enabled: voiceEnabled && isVisible,
    busy: isStreaming,
  });
  voiceTaskBindingRef.current = voiceSession.connected
    ? voiceSession.taskBinding
    : (voiceSession.taskBinding || restoredVoiceTask);
  const voiceTaskRevision = voiceSession.taskBinding
    ? JSON.stringify([
      voiceSession.taskBinding.seq,
      voiceSession.taskBinding.tcbTurnId,
      voiceSession.taskBinding.assistantMessageId,
      voiceSession.taskBinding.codexTurnId,
      voiceSession.taskBinding.realtimeSessionId,
      voiceSession.taskBinding.conversationId,
      voiceSession.taskBinding.state,
      voiceSession.taskBinding.transcriptState,
      voiceSession.taskBinding.sessionEpoch,
    ])
    : "";
  useEffect(() => {
    if (!voiceTaskRevision) {
      return;
    }
    void pollAssistantStateRef.current?.({ allowDuringSse: true, forceHistory: true });
  }, [voiceTaskRevision]);
  const voiceForegroundActive = voiceEnabled && isVisible && (
    voiceSession.connected
    || voiceSession.task === "running"
    || voiceSession.taskBinding?.state === "active"
    || voiceSession.continuity === "interrupted"
    || voiceSession.continuity === "recovering"
  );
  const voiceInputLocked = voiceForegroundActive;
  const composerDisabled = chatMutationsDisabled || loading || voiceInputLocked;
  useLayoutEffect(() => {
    if (!onDraftTargetChange || composerDisabled || chatDisabledReason || uploadingAttachments || !composerRef.current) return;
    onDraftTargetChange(composerRef.current);
    return () => onDraftTargetChange(null);
  }, [onDraftTargetChange, botAlias, composerDisabled, chatDisabledReason, uploadingAttachments, composerPulseKey]);
  const readAloudContext = useMemo(() => ({
    scope: JSON.stringify([botAlias, storageScope, sessionId, activeAgentId, voiceConversationId, botOverview?.sessionEpoch]),
    enabled: isVisible && !voiceForegroundActive && !loading && !conversationLoading,
  }), [botAlias, storageScope, sessionId, activeAgentId, voiceConversationId, botOverview?.sessionEpoch, isVisible, voiceForegroundActive, loading, conversationLoading]);
  const attachmentImageLoader = useMemo<ChatAttachmentImageLoader | null>(() => (
    typeof client.getChatAttachmentImage === "function"
      ? (savedPath, signal) => client.getChatAttachmentImage(botAlias, savedPath, signal)
      : null
  ), [client, botAlias]);
  const showImmersiveButton = !embedded && isVisible && Boolean(onToggleImmersive);
  const showActionBar = !isImmersive && !voiceForegroundActive;
  const splitViewAvailable = !mobileLayout && chatWidth >= CHAT_SPLIT_MIN_WIDTH_PX;
  useEffect(() => {
    if (!splitViewAvailable) {
      setSplitView(false);
    }
  }, [splitViewAvailable]);
  const immersiveButtonStorageKey = immersiveButtonPositionStorageKey(botAlias, storageScope);
  const canManagePromptPresets = !readOnly && (botOverview?.effectiveCapabilities
    ? botOverview.effectiveCapabilities.includes("admin_ops")
    : true);
  const isProviderCatalogCli = cliParams?.cliType === "deepseek" || cliParams?.cliType === "opencode";
  const deepSeekProviderOptions: DeepSeekProviderOption[] = isProviderCatalogCli
    ? cliParams?.providerOptions || []
    : [];
  const selectedDeepSeekProvider = isProviderCatalogCli
    ? String(cliParams?.selectedProvider || cliParams?.params.provider || (deepSeekProviderOptions.length === 1 ? deepSeekProviderOptions[0].id : ""))
    : "";
  const selectedDeepSeekProviderOption = deepSeekProviderOptions.find((provider) => provider.id === selectedDeepSeekProvider);
  const hasDeepSeekProviderModelCatalog = isProviderCatalogCli
    && Boolean(selectedDeepSeekProvider)
    && Boolean(cliParams?.modelOptionsByProvider && Object.prototype.hasOwnProperty.call(cliParams.modelOptionsByProvider, selectedDeepSeekProvider));
  const selectedDeepSeekModelOptions = hasDeepSeekProviderModelCatalog
    ? cliParams?.modelOptionsByProvider?.[selectedDeepSeekProvider] || []
    : [];
  const deepSeekModelEditable = isProviderCatalogCli
    && hasDeepSeekProviderModelCatalog
    && selectedDeepSeekModelOptions.length === 0;
  const cliModelOptions = isProviderCatalogCli && hasDeepSeekProviderModelCatalog
    ? selectedDeepSeekModelOptions.map((model) => model.id)
    : cliParams?.schema.model?.enum ?? [];
  const selectedModel = deepSeekModelEditable
    ? toModelOptionValue(cliParams?.params.model ?? cliParams?.defaults.model)
    : toModelOptionValue(cliParams?.params.model);
  const cliReasoningParamKey = cliParams?.cliType === "claude" || cliParams?.cliType === "antigravity"
    ? "effort"
    : "reasoning_effort";
  const cliReasoningEffortOptions = isProviderCatalogCli
    ? selectedDeepSeekModelOptions.find((model) => model.id === selectedModel)?.reasoningEfforts
      || selectedDeepSeekProviderOption?.reasoningEfforts
      || cliParams?.schema[cliReasoningParamKey]?.enum
      || []
    : cliParams?.schema[cliReasoningParamKey]?.enum ?? [];
  // A cleared value (null) is kept: it means the CLI's own default, not the schema default.
  const cliSelectedReasoningEffort = normalizeCustomValue(
    cliParams && cliReasoningParamKey in cliParams.params
      ? cliParams.params[cliReasoningParamKey]
      : cliParams?.defaults[cliReasoningParamKey],
  );
  const antigravityExplicitModel = cliParams?.cliType === "antigravity"
    && selectedModel
    && selectedModel !== MODEL_OPTION_NONE;
  const visibleCliReasoningEffortOptions = antigravityExplicitModel
    ? []
    : cliReasoningEffortOptions;
  const visibleReasoningEffortOptions = visibleCliReasoningEffortOptions;
  const selectedReasoningEffort = cliSelectedReasoningEffort;
  const clusterTasks = clusterTaskStatus?.tasks.length
    ? clusterTaskStatus.tasks
    : clusterTeamView?.tasks || [];
  const activeClusterTask = [...clusterTasks].reverse().find((task) => (
    task.agentId === activeAgentId
    && (
      typeof task.assignmentRevision !== "number"
      || task.assignmentRevision === activeClusterAssignment?.assignmentRevision
    )
  ));
  const activeTaskModelTier = activeClusterTask?.modelTier;
  const childModelTier = activeTaskModelTier === "low" || activeTaskModelTier === "high" || activeTaskModelTier === "professional"
    ? activeTaskModelTier
    : "medium";
  const childSessionModel = botOverview?.cluster?.modelTiers[childModelTier] || selectedModel;
  const childSessionProvider = isProviderCatalogCli
    ? selectedDeepSeekProviderOption?.label || selectedDeepSeekProvider || "默认"
    : "";
  const childSessionReasoningEffort = botOverview?.cluster?.reasoningEfforts[childModelTier] || selectedReasoningEffort;
  const childReadOnlyStatus = [
    "会话只读",
    childSessionProvider ? `Provider：${childSessionProvider}` : "",
    `模型：${childSessionModel && childSessionModel !== MODEL_OPTION_NONE ? childSessionModel : "默认"}`,
    `思考深度：${childSessionReasoningEffort || "默认"}`,
  ].filter(Boolean).join(" · ");
  // Without listed models (no catalog, or only the host's "none" placeholder) the model is a plain text box.
  const listedModelOptions = useMemo<ChatComposerModelOption[]>(() => cliModelOptions
    .filter((model) => !isLegacyDefaultOption(model))
    .map((model) => {
      const rich = selectedDeepSeekModelOptions.find((entry) => entry.id === model);
      return {
        value: model,
        label: cliParams?.cliType === "opencode" ? (rich?.label || model) : model,
        ...(rich?.label && rich.label !== model ? { title: rich.label } : {}),
      };
    }), [cliModelOptions, cliParams?.cliType, selectedDeepSeekModelOptions]);
  const modelFreeText = Boolean(cliParams?.schema.model)
    && (deepSeekModelEditable || listedModelOptions.length === 0);
  const visibleModelOptions = modelFreeText ? [] : listedModelOptions;
  const deepSeekProviderDescription = isProviderCatalogCli
    ? cliParams?.catalogDiagnostic || (cliParams?.catalogStatus ? `catalog：${cliParams.catalogStatus}` : "")
    : "";
  const messageContentWidthClass = embedded
    ? `mx-auto w-full max-w-5xl ${mobileLayout ? "space-y-2" : "space-y-3"}`
    : `w-full ${mobileLayout ? "space-y-2" : "space-y-3"}`;
  const composerPlaceholder = chatDisabledReason
    || (activeAgentId !== "main" ? `发给 ${assistantName}...` : "输入消息");
  const deletedAttachmentKeysByMessage = useMemo(() => {
    const next: Record<string, Record<string, boolean>> = {};
    for (const [key, value] of Object.entries(deletedAttachmentKeys)) {
      const separatorIndex = key.indexOf("|");
      if (separatorIndex <= 0) {
        continue;
      }
      const messageId = key.slice(0, separatorIndex);
      next[messageId] = next[messageId] || {};
      next[messageId][key] = value;
    }
    return next;
  }, [deletedAttachmentKeys]);
  const deletingAttachmentKeysByMessage = useMemo(() => {
    const next: Record<string, Record<string, boolean>> = {};
    for (const [key, value] of Object.entries(deletingAttachmentKeys)) {
      const separatorIndex = key.indexOf("|");
      if (separatorIndex <= 0) {
        continue;
      }
      const messageId = key.slice(0, separatorIndex);
      next[messageId] = next[messageId] || {};
      next[messageId][key] = value;
    }
    return next;
  }, [deletingAttachmentKeys]);
  const chatTurnWindow = useMemo(
    () => resolveChatTurnWindow(items, visibleTurnCount),
    [items, visibleTurnCount],
  );
  const visibleItems = useMemo(
    () => (chatTurnWindow.startIndex > 0 ? items.slice(chatTurnWindow.startIndex) : items),
    [chatTurnWindow.startIndex, items],
  );
  useLayoutEffect(() => {
    if (!historyRevealPendingRef.current) {
      return;
    }
    historyRevealPendingRef.current = false;
    const anchor = historyPrependAnchorRef.current;
    historyPrependAnchorRef.current = null;
    const container = scrollContainerRef.current;
    if (!anchor || !container) {
      return;
    }
    const insertedHeight = Math.max(0, container.scrollHeight - anchor.scrollHeight);
    container.scrollTop = anchor.scrollTop + insertedHeight;
  }, [visibleItems.length, visibleTurnCount]);
  const latestContinuableAssistantKey = useMemo(() => {
    if (loading || isStreaming || chatMutationsDisabled) {
      return "";
    }
    for (let index = visibleItems.length - 1; index >= 0; index -= 1) {
      const item = visibleItems[index];
      if (
        item.role === "assistant"
        && (item.state === "done" || item.state === "error")
        // A turn stopped before its first reply keeps an empty body and can still be continued.
        && (item.text.trim() || isCancelledChatCompletion(item))
      ) {
        return getMessageClientStateKey(item);
      }
    }
    return "";
  }, [chatMutationsDisabled, isStreaming, loading, visibleItems]);
  const latestAnswerKey = useMemo(() => {
    for (let index = visibleItems.length - 1; index >= 0; index -= 1) {
      if (visibleItems[index].role === "assistant") {
        return getMessageClientStateKey(visibleItems[index]);
      }
    }
    return "";
  }, [visibleItems]);
  const favoriteAnswerByMessageKey = useMemo(() => favoriteItemsByMessageKey(favoriteItems), [favoriteItems]);
  const displayContextUsage = useMemo(() => buildDisplayContextUsage(items), [items]);
  const currentActiveConversationId = voiceConversationId;
  const inSessionSearchIndex = useMemo(
    () => (
      inSessionSearchOpen
        ? buildInSessionSearchMatches(items, inSessionSearchQuery, getMessageClientStateKey)
        : { query: "", tokens: [], matches: [], matchedMessageKeys: new Set<string>() }
    ),
    [inSessionSearchOpen, inSessionSearchQuery, items],
  );
  const clampedInSessionSearchIndex = inSessionSearchIndex.matches.length > 0
    ? Math.min(Math.max(0, inSessionSearchActiveIndex), inSessionSearchIndex.matches.length - 1)
    : 0;
  const activeInSessionMatch = inSessionSearchOpen && inSessionSearchIndex.matches.length > 0
    ? inSessionSearchIndex.matches[clampedInSessionSearchIndex]
    : null;

  useEffect(() => {
    if (!inSessionSearchOpen || !inSessionSearchIndex.query) {
      clearChatDomHighlights();
      return;
    }
    const frame = window.requestAnimationFrame(() => {
      applyChatDomHighlights(
        scrollContainerRef.current,
        inSessionSearchIndex.query,
        activeInSessionMatch?.messageClientStateKey || "",
        activeInSessionMatch?.occurrenceInMessage ?? 0,
      );
    });
    return () => {
      window.cancelAnimationFrame(frame);
    };
  }, [
    activeInSessionMatch?.messageClientStateKey,
    activeInSessionMatch?.occurrenceInMessage,
    inSessionSearchIndex.query,
    inSessionSearchOpen,
    splitView,
    visibleItems,
  ]);

  const [conversationExporting, setConversationExporting] = useState(false);
  const canDownloadConversation = typeof client.exportConversation === "function";
  // The chat shows only the latest history window, so the download reads the whole conversation from the host.
  const handleDownloadConversation = useCallback(async () => {
    if (!client.exportConversation) return;
    const shown = itemsRef.current;
    setConversationExporting(true);
    try {
      let conversationId = shown.find((item) => item.conversationId)?.conversationId
        || resolveActiveConversationId(conversations, shown);
      if (!conversationId) {
        // A first turn sent from this page creates its conversation after the list was loaded.
        const listed = await listScopedConversations(client, botAlias, "", activeAgentIdRef.current, executionModeRef.current);
        conversationId = listed.activeConversationId || listed.items.find((item) => item.active)?.id || "";
      }
      if (!conversationId) {
        throw new Error("当前没有可下载的对话");
      }
      const options = agentOptions(activeAgentIdRef.current, executionModeRef.current);
      const result = options
        ? await client.exportConversation(botAlias, conversationId, options)
        : await client.exportConversation(botAlias, conversationId);
      const exportedAt = new Date();
      const title = result.conversation.title || conversations.find((item) => item.id === conversationId)?.title || "";
      downloadTextFile(conversationExportFilename(title, exportedAt), buildConversationMarkdown({
        title,
        botName: botDisplayName(botOverview, botAlias),
        assistantName,
        items: result.items,
        exportedAt,
      }));
    } catch (err: unknown) {
      setError(err instanceof Error ? `下载对话失败：${err.message}` : "下载对话失败");
    } finally {
      setConversationExporting(false);
    }
  }, [assistantName, botAlias, botOverview, client, conversations]);

  const handleToggleInSessionSearch = useCallback(() => {
    setInSessionSearchOpen((prev) => {
      const next = !prev;
      if (next) {
        window.setTimeout(() => {
          inSessionSearchBarRef.current?.focusInput(true);
        }, 0);
      } else {
        clearChatDomHighlights();
      }
      return next;
    });
  }, []);

  const handleCloseInSessionSearch = useCallback(() => {
    setInSessionSearchOpen(false);
    clearChatDomHighlights();
  }, []);

  const handleInSessionQueryChange = useCallback((nextQuery: string) => {
    setInSessionSearchQuery(nextQuery);
    const built = buildInSessionSearchMatches(itemsRef.current, nextQuery, getMessageClientStateKey);
    if (built.matches.length === 0) {
      setInSessionSearchActiveIndex(0);
      return;
    }
    const latestIdx = built.matches.length - 1;
    setInSessionSearchActiveIndex(latestIdx);
    revealInSessionMatch(built.matches[latestIdx], built.query, itemsRef.current);
  }, [revealInSessionMatch]);

  const handleInSessionPrev = useCallback(() => {
    const total = inSessionSearchIndex.matches.length;
    if (total <= 0) {
      return;
    }
    const nextIdx = (clampedInSessionSearchIndex - 1 + total) % total;
    setInSessionSearchActiveIndex(nextIdx);
    revealInSessionMatch(inSessionSearchIndex.matches[nextIdx], inSessionSearchIndex.query, itemsRef.current);
  }, [clampedInSessionSearchIndex, inSessionSearchIndex, revealInSessionMatch]);

  const handleInSessionNext = useCallback(() => {
    const total = inSessionSearchIndex.matches.length;
    if (total <= 0) {
      return;
    }
    const nextIdx = (clampedInSessionSearchIndex + 1) % total;
    setInSessionSearchActiveIndex(nextIdx);
    revealInSessionMatch(inSessionSearchIndex.matches[nextIdx], inSessionSearchIndex.query, itemsRef.current);
  }, [clampedInSessionSearchIndex, inSessionSearchIndex, revealInSessionMatch]);

  async function handleSelectSearchHit(hit: ConversationSearchHit) {
    const targetQuery = conversationQuery.trim();
    if (hit.sessionId && hit.sessionId !== sessionId && onJumpToSessionConversation) {
      setHistoryPanelOpen(false);
      onJumpToSessionConversation(
        {
          sessionId: hit.sessionId,
          sessionTitle: hit.sessionTitle,
          conversationId: hit.conversationId,
          messageId: hit.messageId,
          query: targetQuery,
        },
        childAgentReadOnly ? undefined : {
          text: composerRef.current?.getDraft() || "",
          attachments: pendingAttachments,
        },
      );
      return;
    }

    if (hit.conversationId && hit.conversationId === currentActiveConversationId) {
      setHistoryPanelOpen(false);
      activateInSessionSearchForTarget(targetQuery, hit.messageId, itemsRef.current);
      return;
    }

    if (isStreaming || voiceInputLocked) {
      const busyMsg = "当前任务运行中，先终止或等待完成";
      setGlobalSearchError(busyMsg);
      setError(busyMsg);
      return;
    }

    await handleSelectConversation(hit.conversationId, targetQuery, hit.messageId);
  }

  useEffect(() => {
    if (!pendingSearchJump || pendingSearchJump.sessionId !== sessionId || loading) {
      return;
    }
    if (consumedSearchJumpIdRef.current === pendingSearchJump.id) {
      return;
    }
    consumedSearchJumpIdRef.current = pendingSearchJump.id;
    onConsumeSearchJump?.(pendingSearchJump.id);
    if (pendingSearchJump.conversationId && pendingSearchJump.conversationId === currentActiveConversationId) {
      activateInSessionSearchForTarget(pendingSearchJump.query, pendingSearchJump.messageId, itemsRef.current);
      return;
    }
    void handleSelectConversation(
      pendingSearchJump.conversationId,
      pendingSearchJump.query,
      pendingSearchJump.messageId,
    );
  });

  useEffect(() => {
    if (!isVisible) {
      return;
    }
    const onWindowKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.defaultPrevented || event.altKey || event.shiftKey || !(event.ctrlKey || event.metaKey)) {
        return;
      }
      if (document.querySelector("[data-testid='tutorial-overlay'], dialog[open], [role='dialog'][aria-modal='true']")) {
        return;
      }
      const key = event.key.toLowerCase();
      if (key === "k" && canGlobalSearch) {
        event.preventDefault();
        handleOpenGlobalSearch();
        return;
      }
      if (key === "f" && !historyPanelOpen) {
        const root = chatRootRef.current;
        const targetNode = event.target instanceof Node ? event.target : null;
        const focusInsideChat = !embedded
          || Boolean(root && ((targetNode && root.contains(targetNode)) || (document.activeElement && root.contains(document.activeElement))));
        if (!focusInsideChat) {
          return;
        }
        event.preventDefault();
        setInSessionSearchOpen(true);
        window.setTimeout(() => {
          inSessionSearchBarRef.current?.focusInput(true);
        }, 0);
      }
    };
    window.addEventListener("keydown", onWindowKeyDown);
    return () => window.removeEventListener("keydown", onWindowKeyDown);
  });

  const activeInSessionMessageKey = activeInSessionMatch?.messageClientStateKey || "";
  const messageRowModels = useMemo<ChatMessageRowModel[]>(() => visibleItems.map((item) => {
    const messageClientStateKey = getMessageClientStateKey(item);
    const planDraft = item.role === "assistant" && item.state === "done"
      ? extractPlanDraft(item.text)
      : "";
    const displayItem = planDraft ? { ...item, text: stripPlanDraftTags(item.text) } : item;
    return {
      item: displayItem,
      displayContextUsage: displayContextUsage.get(item.id),
      messageClientStateKey,
      planDraft,
      favorite: favoriteAnswerByMessageKey.has(messageClientStateKey),
      canContinue: messageClientStateKey === latestContinuableAssistantKey,
      latestAnswer: messageClientStateKey === latestAnswerKey,
      searchMatched: inSessionSearchIndex.matchedMessageKeys.has(messageClientStateKey),
      searchActive: Boolean(activeInSessionMessageKey) && messageClientStateKey === activeInSessionMessageKey,
      deletedAttachmentKeys: deletedAttachmentKeysByMessage[item.id] || EMPTY_ATTACHMENT_STATE,
      deletingAttachmentKeys: deletingAttachmentKeysByMessage[item.id] || EMPTY_ATTACHMENT_STATE,
    };
  }), [
    activeInSessionMessageKey,
    deletedAttachmentKeysByMessage,
    deletingAttachmentKeysByMessage,
    displayContextUsage,
    favoriteAnswerByMessageKey,
    inSessionSearchIndex.matchedMessageKeys,
    latestAnswerKey,
    latestContinuableAssistantKey,
    visibleItems,
  ]);

  function emitBotActivityForActiveAgent(activityStatus: "idle" | "busy") {
    const agentId = activeAgentIdRef.current || "main";
    const agent = agentsRef.current.find((item) => item.id === agentId) || activeAgent;
    const agentName = activeClusterAssignment?.name || agent.name || agentId;
    if (!isMainSession) return;
    onBotActivityChange?.(botAlias, {
      activityStatus,
      agentId,
      agentName,
      busyAgentIds: activityStatus === "busy" ? [agentId] : [],
      busyAgentNames: activityStatus === "busy" ? [agentName] : [],
      busyAgentCount: activityStatus === "busy" ? 1 : 0,
    });
  }

  const endlessModeDialog = endlessModeConfirmOpen ? (
    <ChatConfirmDialog
      label="确认开启无尽模式"
      title="开启无尽模式"
      description="将自动发送“Continue”。如果回答出错，会按环境配置的等待间隔后继续，直到获得正常回答。"
      confirmLabel="确认开启"
      onCancel={() => {
        endlessModeTargetRef.current = null;
        setEndlessModeConfirmOpen(false);
      }}
      onConfirm={handleConfirmEndlessMode}
    />
  ) : null;
  const chatMessageList = (
    <ChatMessageList
      ref={messageListRef}
      rows={messageRowModels}
      scrollContainerRef={scrollContainerRef}
      endlessModeActive={endlessModeActive}
      endlessRetryAtMs={endlessRetryDeadlineMs}
      assistantName={assistantName}
      allowTrace={allowTrace}
      traceLoadState={traceLoadState}
      handleLoadMessageTrace={loadMessageTrace}
      handleLoadMessageTraceEvent={loadMessageTraceEvent}
      handleLoadFullMessageTrace={loadFullMessageTrace}
      handleDeleteAttachment={handleDeleteAttachment}
      handleFileLinkClick={handleFileLinkClick}
      handleOpenAttachment={handleOpenAttachment}
      handleCopyFinalAnswer={handleCopyFinalAnswer}
      handleTranslationViewChange={handleTranslationViewChange}
      handleRetryAnswerTranslation={handleRetryAnswerTranslation}
      handleSkipInputTranslation={isStreaming && !readOnly ? handleSkipInputTranslation : undefined}
      handleRetryInputTranslation={isStreaming && !readOnly ? handleRetryInputTranslation : undefined}
      handleContinueFinalAnswer={handleContinueFinalAnswer}
      handleFastForward={handleOpenEndlessMode}
      handleToggleFavoriteAnswer={handleToggleFavoriteAnswer}
      executingPlanMessageId={executingPlanMessageId}
      planExecuteError={planExecuteError}
      handleExecutePlan={handleExecutePlan}
      wideMessages={!embedded || splitView}
      splitView={splitView}
      stickToBottom={!inSessionSearchOpen || !inSessionSearchIndex.query}
      mobileLayout={mobileLayout}
    />
  );

  const transcriptNotices = (
    <>
      {loading ? (
        <div className="mt-10 rounded-lg border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-elevated-bg)] px-4 py-8 text-center text-sm text-[var(--muted)] shadow-[var(--shadow-surface)]">加载中...</div>
      ) : null}
      {selectionNotice ? (
        <div data-testid="deepseek-selection-notice" className="rounded-lg border border-[var(--status-info-border)] bg-[var(--status-info-bg)] px-3 py-2 text-sm text-[var(--status-info)] shadow-[var(--shadow-surface)]">
          {selectionNotice}
        </div>
      ) : null}
      {items.length === 0 && !isStreaming && !loading ? (
        <div className="mt-10 rounded-lg border border-dashed border-[var(--workbench-hairline)] bg-[var(--workbench-panel-elevated-bg)] px-4 py-10 text-center text-sm text-[var(--muted)]">
          暂无消息，开始聊天吧
        </div>
      ) : null}
    </>
  );
  const transcriptTrailingNotice = clusterTaskError ? (
    <div className="rounded-lg border border-[var(--status-danger-border)] bg-[var(--status-danger-bg)] px-3 py-2 text-sm text-[var(--status-danger)] shadow-[var(--shadow-surface)]">
      {clusterTaskError}
    </div>
  ) : null;

  return (
    <ReadAloudContext.Provider value={readAloudContext}>
    <ChatAttachmentImageContext.Provider value={attachmentImageLoader}>
    <main
      ref={chatRootRef}
      className={clsx("relative flex h-full flex-col", embedded ? "bg-transparent" : "bg-[var(--workbench-panel-bg)]")}
      style={{ zoom: chatZoomPercent / 100 } as CSSProperties}
    >
      {showActionBar ? (
        <ChatActionBar
          planMode={planMode}
          planDisabled={loading || isStreaming || chatMutationsDisabled}
          onTogglePlanMode={() => setPlanMode((value) => !value)}
          clusterEnabled={clusterMode}
          clusterDisabled={loading || clusterSaving || !botOverview?.cluster || botOverview?.canOperate === false}
          clusterSaving={clusterSaving}
          onToggleClusterMode={isMainSession || botOverview?.cluster ? () => void handleToggleClusterMode() : undefined}
          sessionSelector={isVisible && sessionOptions.length > 0 && !botOverview?.remoteWorkspace ? {
            items: sessionOptions,
            cliOptions,
            selectedId: sessionId,
            activeCliType: botOverview?.cliType,
            activeTurnRunning: activeAgentId === "main" && isStreaming,
            focusOnMount: focusSessionSelector,
            onSelect: (item) => onSelectSession(item, childAgentReadOnly ? undefined : {
              text: composerRef.current?.getDraft() || "",
              attachments: pendingAttachments,
            }),
            onCreate: canCreateChatSession ? onCreateSession : undefined,
            onDelete: canCreateChatSession ? onDeleteSession : undefined,
          } : undefined}
          embedded={embedded}
          focused={focused}
          onToggleFocus={onToggleFocus}
          onEnterImmersive={showImmersiveButton ? onToggleImmersive : undefined}
          splitViewAvailable={splitViewAvailable}
          splitView={splitView}
          onToggleSplitView={() => setSplitView((current) => !current)}
          inSessionSearchOpen={inSessionSearchOpen}
          onToggleInSessionSearch={handleToggleInSessionSearch}
          onOpenHistoryPanel={() => void handleOpenHistoryPanel("history")}
          onDownloadConversation={canDownloadConversation ? () => void handleDownloadConversation() : undefined}
          downloadConversationDisabled={loading || conversationLoading || items.length === 0}
          conversationDownloading={conversationExporting}
          chatZoomPercent={chatZoomPercent}
          onChatZoomChange={setChatZoomPercent}
          onResetChatZoom={() => setChatZoomPercent(100)}
          mobileLayout={mobileLayout}
          providerOptions={(isMainSession || cliParams?.cliType === "opencode") ? deepSeekProviderOptions : []}
          selectedProvider={selectedDeepSeekProvider}
          providerDescription={deepSeekProviderDescription}
          providerDisabled={loading || uploadingAttachments || chatMutationsDisabled || modelSaving || readOnly || !cliParams}
          onProviderChange={isProviderCatalogCli ? (provider) => void handleProviderChange(provider) : undefined}
          modelOptions={visibleModelOptions}
          selectedModel={selectedModel}
          modelEditable={modelFreeText}
          modelDisabled={loading || uploadingAttachments || chatMutationsDisabled || modelSaving || readOnly || (visibleModelOptions.length === 0 && !modelFreeText) || !cliParams}
          onModelChange={(model) => void handleModelChange(model)}
          reasoningEffortOptions={visibleReasoningEffortOptions}
          selectedReasoningEffort={selectedReasoningEffort}
          reasoningEffortDisabled={loading || uploadingAttachments || chatMutationsDisabled || modelSaving || readOnly || visibleReasoningEffortOptions.length === 0 || !cliParams}
          onReasoningEffortChange={(effort) => void handleReasoningEffortChange(effort)}
        />
      ) : null}
      {catalogNotice}
      <ChatInSessionSearchBar
        ref={inSessionSearchBarRef}
        open={inSessionSearchOpen}
        query={inSessionSearchQuery}
        activeIndex={clampedInSessionSearchIndex}
        totalMatches={inSessionSearchIndex.matches.length}
        activeLayer={activeInSessionMatch?.matchedLayer}
        canGlobalSearch={canGlobalSearch}
        mobileLayout={mobileLayout}
        onQueryChange={handleInSessionQueryChange}
        onPrev={handleInSessionPrev}
        onNext={handleInSessionNext}
        onOpenGlobalSearch={(q) => handleOpenGlobalSearch(q)}
        onClose={handleCloseInSessionSearch}
      />
      {voiceEnabled && isVisible ? (
        <section
          data-testid="codex-voice-foreground"
          className={voiceForegroundActive
            ? "border-b border-[var(--workbench-hairline)] bg-[var(--workbench-titlebar-bg)]"
            : ""}
        >
          <CodexVoiceBar session={voiceSession} disabled={loading || conversationLoading} busy={isStreaming} />
          {voiceForegroundActive ? (
            <div className="flex items-center gap-2 border-t border-[var(--workbench-hairline)] px-3 py-1.5 text-xs text-[var(--muted)]">
              <span>文字输入已暂停，查看会话历史不会结束当前语音</span>
              <button
                type="button"
                aria-label="查看会话历史"
                onClick={() => void handleOpenHistoryPanel("history")}
                className="ml-auto rounded-md border border-[var(--workbench-hairline)] px-2 py-1 font-medium text-[var(--accent)] hover:bg-[var(--workbench-hover-bg)]"
              >
                查看会话历史
              </button>
              <button
                type="button"
                aria-label="结束语音并切换到文字"
                onClick={voiceSession.end}
                className="rounded-md border border-[var(--workbench-hairline)] px-2 py-1 font-medium text-[var(--text)] hover:bg-[var(--workbench-hover-bg)]"
              >
                结束语音并切换到文字
              </button>
            </div>
          ) : null}
        </section>
      ) : null}
      {chatDisabledReason && !childAgentReadOnly ? (
        <section className="border-b border-[var(--status-warning-border)] bg-[var(--status-warning-bg)] px-3 py-2 text-sm font-medium text-[var(--status-warning)] shadow-[var(--shadow-surface)]">
          {chatDisabledReason}
        </section>
      ) : null}
      <div
        data-testid="chat-illustration-viewport"
        className="theme-illustration-host relative min-h-0 flex-1"
      >
        {!embedded ? <ThemeIllustrationLayer surface="workbench" region="chat" /> : null}
        <section
          ref={scrollContainerRef}
          data-testid="chat-scroll-container"
          onClickCapture={handleChatClickCapture}
          onScroll={handleChatScroll}
          onPointerDown={markUserScrollIntent}
          onPointerUp={clearUserScrollIntent}
          onPointerCancel={clearUserScrollIntent}
          onWheel={handleChatWheel}
          onTouchStart={handleChatTouchStart}
          onTouchMove={handleChatTouchMove}
          onTouchEnd={clearUserScrollIntent}
          onTouchCancel={clearUserScrollIntent}
          onKeyDown={handleScrollKeyDown}
          className={isImmersive
            ? `theme-illustration-content chat-illustration-scroll relative h-full overflow-y-auto ${mobileLayout ? "px-2 pb-24 pt-2" : "px-3 pb-24 pt-3"}`
            : `theme-illustration-content chat-illustration-scroll relative h-full overflow-y-auto ${mobileLayout ? "p-2" : "p-3"}`}
        >
        {splitView ? (
          <ChatSplitColumns
            scrollContainerRef={scrollContainerRef}
            contentRef={scrollContentRef}
            before={transcriptNotices}
            after={transcriptTrailingNotice}
          >
            {chatMessageList}
          </ChatSplitColumns>
        ) : (
          <div ref={scrollContentRef} data-testid="chat-scroll-content" className={messageContentWidthClass}>
            {transcriptNotices}
            {chatMessageList}
            {transcriptTrailingNotice}
            <div ref={bottomAnchorRef} aria-hidden="true" />
          </div>
        )}
        </section>
      </div>
      {clusterMode && clusterTeamView ? (
        <div
          data-testid="cluster-team-dock"
          className="shrink-0 border-t border-[var(--workbench-hairline)] bg-[var(--workbench-panel-elevated-bg)]"
        >
          <div className={embedded ? "mx-auto w-full max-w-5xl" : "w-full"}>
            <ClusterTeamPanel
              team={clusterTeamView.team}
              capacity={clusterTeamView.capacity}
              tasks={clusterTaskStatus?.tasks || clusterTeamView.tasks}
              slots={clusterTeamView.slots}
              activeAgentId={activeAgentId}
              mainWorking={activeAgentId === "main" && isStreaming}
              navigationDisabled={loading}
              visible={isVisible && !mobilePreviewOpen}
              onSelectAgent={(agentId) => {
                setClusterTeamSnapshot({
                  ...clusterTeamView,
                  tasks: clusterTaskStatus?.tasks || clusterTeamView.tasks,
                });
                handleSelectAgent(agentId);
              }}
              mobileLayout={mobileLayout}
            />
          </div>
        </div>
      ) : null}
      <ConversationHistoryPanel
        chatSessionTitle={isMainSession ? undefined : sessionOptions.find((session) => session.id === sessionId)?.title}
        translationSettings={historyPanelOpen ? <BotChatTranslationSettings key={botAlias} client={client} botAlias={botAlias} /> : null}
        open={historyPanelOpen}
        activeTab={historyPanelTab}
        loading={conversationLoading}
        favoritesLoading={favoriteLoading}
        searchLoading={globalSearchLoading}
        conversations={conversations}
        favorites={favoriteItems}
        searchHits={globalSearchHits}
        query={conversationQuery}
        disabled={isStreaming || voiceInputLocked || (!isMainSession && childAgentReadOnly)}
        deletingConversationId={deletingConversationId}
        deletingFavoriteId={deletingFavoriteId}
        favoriteError={favoriteError}
        searchError={globalSearchError}
        canGlobalSearch={canGlobalSearch}
        sessionOptions={sessionOptions}
        currentSessionId={sessionId}
        searchSessionFilter={searchSessionFilter}
        onSearchSessionFilterChange={(nextFilter) => {
          setSearchSessionFilter(nextFilter);
          void runGlobalSearch(conversationQuery, nextFilter);
        }}
        onTabChange={(tab) => {
          setHistoryPanelTab(tab);
          if (tab === "favorites") {
            void loadFavorites(conversationQuery);
          } else if (tab === "search") {
            void runGlobalSearch(conversationQuery, searchSessionFilter);
          } else {
            void loadConversations(conversationQuery);
          }
        }}
        onQueryChange={(nextQuery) => {
          setConversationQuery(nextQuery);
          if (historyPanelTab === "favorites") {
            void loadFavorites(nextQuery);
          } else if (historyPanelTab === "search") {
            scheduleGlobalSearch(nextQuery, searchSessionFilter);
          } else {
            void loadConversations(nextQuery);
          }
        }}
        onClose={() => setHistoryPanelOpen(false)}
        onNewConversation={() => void handleNewConversation()}
        onSelectConversation={(conversationId) => void handleSelectConversation(conversationId)}
        onSelectSearchHit={(hit) => void handleSelectSearchHit(hit)}
        onSelectFavorite={(favorite) => void handleSelectFavorite(favorite)}
        onDeleteFavorite={(favorite) => void handleDeleteFavorite(favorite)}
        onDeleteConversation={(conversation, deleteNativeSession) => void handleDeleteConversation(conversation, deleteNativeSession)}
        onDeleteAllConversations={(deleteNativeSession) => void handleDeleteAllConversations(deleteNativeSession)}
      />
      {/* The header carries the entry; the floating button is the way out once the header is hidden. */}
      {showImmersiveButton && !showActionBar ? (
        <ImmersiveToggleButton
          containerRef={chatRootRef}
          isImmersive={isImmersive}
          storageKey={immersiveButtonStorageKey}
          onToggle={onToggleImmersive as () => void}
          zoom={chatZoomPercent / 100}
        />
      ) : null}
      <div className="border-t border-[var(--workbench-hairline)] bg-[var(--workbench-titlebar-bg)]">
        {/* Pinned above the composer so a failure stays in view however far the transcript is scrolled. */}
        {error ? (
          <div
            data-testid="chat-error-banner"
            role="alert"
            className={`chat-error-notice flex items-start gap-2 rounded-lg border border-[var(--status-danger-border)] bg-[var(--status-danger-bg)] text-sm text-[var(--status-danger)] shadow-[var(--shadow-surface)] ${mobileLayout ? "mx-2 mt-1 py-1.5 pl-2 pr-1" : "mx-3 mt-2 py-2 pl-3 pr-1.5"}`}
          >
            <CircleAlert aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0" />
            <p className={`m-0 min-w-0 flex-1 overflow-y-auto whitespace-pre-wrap break-words [overflow-wrap:anywhere] ${mobileLayout ? "max-h-16" : "max-h-24"}`}>
              {error}
            </p>
            <button
              type="button"
              aria-label="关闭错误提示"
              title="关闭错误提示"
              onClick={() => setError("")}
              className={`inline-flex shrink-0 items-center justify-center rounded-md text-[var(--status-danger)] hover:bg-[var(--status-danger)]/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--workbench-focus-ring)] ${mobileLayout ? "-my-1 h-8 w-8" : "h-6 w-6"}`}
            >
              <X aria-hidden="true" className="h-3.5 w-3.5" />
            </button>
          </div>
        ) : null}
        {childAgentReadOnly ? (
          <p className="px-4 py-3 text-xs font-medium text-[var(--muted)]">{childReadOnlyStatus}</p>
        ) : chatMutationsDisabled ? (
          <p className="px-4 pt-3 text-xs font-medium text-[var(--status-warning)]">{chatDisabledReason || "只读模式"}</p>
        ) : null}
        {queuedMessage ? (
          <div className={`relative rounded-lg border border-[var(--status-warning-border)] bg-[var(--status-warning-bg)] pr-20 text-xs text-[var(--status-warning)] shadow-[var(--shadow-surface)] ${mobileLayout ? "mx-2 mt-1 px-2 py-2" : "mx-3 mt-2 px-3 py-2"}`}>
            {mobileLayout ? (
              <details>
                <summary aria-label="排队消息" className="cursor-pointer truncate">
                  {queueStatus} · {queuedMessage.text || queuedMessage.attachments.map((attachment) => attachment.filename).join("、")}
                </summary>
                {queueHint ? <div className="mt-1 opacity-80">{queueHint}</div> : null}
                <div className="mt-1 max-h-24 overflow-auto whitespace-pre-wrap break-words">
                  {buildComposedMessageText(queuedMessage.text, queuedMessage.attachments)}
                </div>
              </details>
            ) : (
              <>
                <div className="font-medium">
                  {queueStatus}
                  {queueHint ? <span className="font-normal opacity-80"> · {queueHint}</span> : null}
                </div>
                <div className="mt-1 max-h-24 overflow-auto whitespace-pre-wrap break-words">
                  {buildComposedMessageText(queuedMessage.text, queuedMessage.attachments)}
                </div>
              </>
            )}
            {queuedMessage.status === "failed" && !chatMutationsDisabled ? (
              <button
                type="button"
                className="mt-1 rounded px-1 py-1 font-medium underline"
                disabled={loading}
                onClick={() => void handleRetryQueuedMessage()}
              >重试发送</button>
            ) : null}
            <button
              type="button"
              aria-label="取消排队消息"
              title="取消排队消息，放回输入框"
              disabled={chatMutationsDisabled}
              onClick={handleCancelQueuedMessage}
              className="absolute right-2 top-1.5 rounded-md border border-[var(--status-warning-border)] px-2 py-1 font-medium transition-colors hover:bg-[var(--workbench-hover-bg)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--workbench-focus-ring)]"
            >
              取消
            </button>
          </div>
        ) : null}
        {!childAgentReadOnly ? (
          <ChatComposer
            key={`composer-${composerPulseKey}`}
            initialDraft={composerPulseKey === 0 ? draft?.text : undefined}
            onSend={handleSend}
            ref={composerRef}
            onStop={terminateVisible ? () => setKillConfirmOpen(true) : undefined}
            stopDisabled={killTaskDisabled}
            stopBusy={actionLoading === "kill"}
            onAttachFiles={handleAttachFiles}
            onRemoveAttachment={handleRemoveAttachment}
            attachments={pendingAttachments}
            pulse={composerPulseKey > 0}
            disabled={composerDisabled}
            compact={isImmersive || embedded}
            mobileLayout={mobileLayout}
            enterToSend={enterToSend}
            uploadingAttachments={uploadingAttachments}
            attachmentUploadProgress={attachmentUploadProgress}
            onCancelAttachmentUpload={handleCancelAttachmentUpload}
            placeholder={voiceInputLocked ? "请先结束语音再发送文字，混合输入将在 M2 支持" : composerPlaceholder}
            providerOptions={(isMainSession || cliParams?.cliType === "opencode") ? deepSeekProviderOptions : []}
            selectedProvider={selectedDeepSeekProvider}
            providerDescription={deepSeekProviderDescription}
            providerDisabled={modelSaving || readOnly || !cliParams}
            onProviderChange={isProviderCatalogCli ? (provider) => void handleProviderChange(provider) : undefined}
            modelOptions={mobileLayout ? [] : visibleModelOptions}
            selectedModel={selectedModel}
            modelEditable={!mobileLayout && modelFreeText}
            modelDisabled={modelSaving || readOnly || (visibleModelOptions.length === 0 && !modelFreeText) || !cliParams}
            onModelChange={(model) => void handleModelChange(model)}
            reasoningEffortOptions={mobileLayout ? [] : visibleReasoningEffortOptions}
            selectedReasoningEffort={selectedReasoningEffort}
            reasoningEffortDisabled={modelSaving || readOnly || visibleReasoningEffortOptions.length === 0 || !cliParams}
            onReasoningEffortChange={(effort) => void handleReasoningEffortChange(effort)}
            globalPromptPresets={botOverview?.globalPromptPresets || []}
            botPromptPresets={botOverview?.promptPresets || []}
            canManagePromptPresets={canManagePromptPresets}
            onSaveGlobalPromptPresets={handleSaveGlobalPromptPresets}
            onSaveBotPromptPresets={handleSaveBotPromptPresets}
            onOpenGlobalPromptSettings={onOpenGlobalPromptSettings}
            onOpenBotPromptSettings={onOpenBotSettings}
          />
        ) : null}
      </div>

      {endlessModeDialog}

      {killConfirmOpen && terminateVisible ? (
        <ChatConfirmDialog
          label="确认终止任务"
          title="终止任务"
          description={endlessModeActive ? "将终止当前任务并停止无尽模式，确定继续吗？" : "将终止当前正在运行的任务，确定继续吗？"}
          confirmLabel="确认终止"
          tone="danger"
          onCancel={() => setKillConfirmOpen(false)}
          onConfirm={() => {
            setKillConfirmOpen(false);
            void handleKillTask();
          }}
        />
      ) : null}

      {queueRestoreTargetId && queueRestoreTargetId === queuedMessage?.id ? (
        <ChatConfirmDialog
          label="确认覆盖输入框内容"
          title="覆盖输入框内容"
          description="输入框中已有内容。取消排队后，排队消息会放回输入框并覆盖当前内容。"
          confirmLabel="覆盖并取消排队"
          cancelLabel="保留排队"
          onCancel={() => setQueueRestoreTargetId("")}
          onConfirm={() => void restoreQueuedMessageToComposer()}
        />
      ) : null}

      {!onRequestMobilePreview && previewName ? (
        <FilePreviewDialog
          remotePlatform={botOverview?.remoteWorkspace ? botOverview?.remoteWorkspace.platform || "posix" : undefined}
          title={previewName}
          result={previewResult}
          htmlPreview={htmlPreview}
          error={previewError}
          onRetry={() => void loadPreview(previewName, "preview")}
          botAlias={botAlias}
          loading={previewLoading}
          statusText={previewStatusText}
          onClose={() => {
            cancelPreviewDownload();
            closePreview();
          }}
          onLoadFull={canLoadFull ? () => void loadPreview(previewName, "full") : undefined}
          onDownload={() => void downloadPreview()}
        />
      ) : null}
    </main>
    </ChatAttachmentImageContext.Provider>
    </ReadAloudContext.Provider>
  );
}

function areChatScreenPropsEqual(previous: Props, next: Props): boolean {
  if (previous.isVisible !== false || next.isVisible !== false) {
    return false;
  }
  return previous.botAlias === next.botAlias
    && previous.accountId === next.accountId
    && previous.client === next.client
    && previous.mobileLayout === next.mobileLayout
    && previous.embedded === next.embedded
    && previous.mobilePreviewOpen === next.mobilePreviewOpen;
}

function BotChatSessions(props: Props) {
  const { botAlias, accountId, isVisible = true } = props;
  const { client } = props;
  const selectionKey = `tcb.webChatSelection.${JSON.stringify([accountId?.trim() || "", botAlias])}`;
  const supportsSessions = Boolean(client.listChatSessions && client.forChatSession);
  const wantedId = useRef<string>("main");
  const [selectedId, setSelectedId] = useState<string | null>(() => {
    wantedId.current = window.localStorage.getItem(selectionKey) || "main";
    // Load a saved named session only after the server confirms it is accessible.
    return supportsSessions && wantedId.current !== "main" ? null : "main";
  });
  const [catalog, setCatalog] = useState<ChatSessionList>({ enabled: false, items: [] });
  const [catalogIssue, setCatalogIssue] = useState<{ message: string; defaultOnly?: boolean } | null>(null);
  const [catalogAttempt, setCatalogAttempt] = useState(0);
  const drafts = useRef(new Map<string, ChatDraft>());
  const selectionVersion = useRef(0);
  const searchJumpSeqRef = useRef(0);
  const [pendingSearchJump, setPendingSearchJump] = useState<PendingSearchJump | null>(null);

  useEffect(() => {
    if (!isVisible || !client.listChatSessions || !client.forChatSession) return;
    let sequence = 0;
    function showDefaultOnly() {
      setCatalog({ enabled: false, items: [] });
      if (wantedId.current === "main") {
        setCatalogIssue(null);
        setSelectedId("main");
      } else {
        setSelectedId(null);
        setCatalogIssue({ message: "当前 Bot 仅支持主 Agent。", defaultOnly: true });
      }
    }
    function refresh() {
      const request = ++sequence;
      const selection = selectionVersion.current;
      const isCurrent = () => request === sequence && selection === selectionVersion.current;
      return client.listChatSessions!(botAlias).then((result) => {
        if (!isCurrent()) return;
        if (!result.enabled) {
          showDefaultOnly();
          return;
        }
        const items = result.items;
        const id = items.some((item) => item.id === wantedId.current) ? wantedId.current : "main";
        if (id !== wantedId.current) window.localStorage.removeItem(selectionKey);
        wantedId.current = id;
        setCatalog(result);
        setSelectedId(id);
        setCatalogIssue(null);
      }).catch((error: unknown) => {
        if (!isCurrent()) return;
        if (error instanceof WebApiClientError && error.status === 404 && error.code !== "bot_not_found") {
          showDefaultOnly();
        } else {
          setCatalogIssue({ message: error instanceof Error ? error.message : "无法读取 Agent 列表" });
        }
      });
    }
    const stop = watchChatActivity(client, refresh, { botAlias });
    function refreshAfterCliSwitch(event: Event) {
      if (isConversationCreatedEvent(event) && event.detail.botAlias === botAlias) refresh();
    }
    window.addEventListener(CONVERSATION_CREATED_EVENT, refreshAfterCliSwitch);
    return () => {
      sequence++;
      stop();
      window.removeEventListener(CONVERSATION_CREATED_EVENT, refreshAfterCliSwitch);
    };
  }, [botAlias, client, isVisible, selectionKey, catalogAttempt]);

  const scopedClient = useMemo(() => {
    if (selectedId === "main" || !supportsSessions) return client;
    return selectedId ? client.forChatSession!(botAlias, selectedId) : null;
  }, [botAlias, client, selectedId, supportsSessions]);

  useEffect(() => {
    if (isVisible && !scopedClient && catalogIssue) props.onInitialLoadSettled?.();
  }, [isVisible, scopedClient, catalogIssue, props.onInitialLoadSettled]);

  const createSession = useCallback((title: string, cliType?: CliType) => (
    cliType === undefined ? client.createChatSession!(botAlias, title) : client.createChatSession!(botAlias, title, cliType)
  ), [botAlias, client]);
  const deleteSession = useCallback(async (item: ChatSessionSummary) => {
    await client.deleteChatSession!(botAlias, item.id);
    drafts.current.delete(item.id);
    setCatalog((current) => ({ ...current, items: current.items.filter((option) => option.id !== item.id) }));
    if (wantedId.current === item.id) {
      selectionVersion.current++;
      wantedId.current = "main";
      window.localStorage.removeItem(selectionKey);
      setSelectedId("main");
    }
  }, [botAlias, client, selectionKey]);
  const catalogNotice = catalogIssue && isVisible ? (
    <div role="status" className="flex shrink-0 flex-wrap items-center gap-x-2 border-b border-[var(--workbench-hairline)] px-3 py-1 text-xs text-[var(--text)]">
      {catalogIssue.defaultOnly ? null : <span>Agent 列表加载失败</span>}
      <span>{catalogIssue.message}</span>
      {catalogIssue.defaultOnly ? (
        <button type="button" className="py-1 underline" onClick={() => {
          selectionVersion.current++;
          wantedId.current = "main";
          window.localStorage.removeItem(selectionKey);
          setSelectedId("main");
          setCatalogIssue(null);
        }}>打开主 Agent</button>
      ) : (
        <button type="button" className="py-1 underline" onClick={() => {
          setCatalogIssue(null);
          setCatalogAttempt((attempt) => attempt + 1);
        }}>重试</button>
      )}
    </div>
  ) : null;
  if (!scopedClient) return catalogNotice || <div role="status" className="p-4 text-sm text-[var(--muted)]">加载中...</div>;
  const sessionId = supportsSessions ? selectedId ?? "main" : "main";
  return (
    <ChatScreenView
      key={sessionId}
      {...props}
      client={scopedClient}
      sessionId={sessionId}
      sessionOptions={supportsSessions ? catalog.items : []}
      cliOptions={catalog.cliOptions}
      catalogNotice={catalogNotice}
      draft={drafts.current.get(sessionId)}
      pendingSearchJump={pendingSearchJump}
      onConsumeSearchJump={(id) => {
        setPendingSearchJump((current) => (current?.id === id ? null : current));
      }}
      onJumpToSessionConversation={supportsSessions ? (target, draft) => {
        if (draft) drafts.current.set(sessionId, draft);
        selectionVersion.current++;
        wantedId.current = target.sessionId;
        window.localStorage.setItem(selectionKey, target.sessionId);
        setCatalog((current) => current.items.some((option) => option.id === target.sessionId)
          ? current
          : {
              ...current,
              items: [
                ...current.items,
                { id: target.sessionId, title: target.sessionTitle || target.sessionId },
              ],
            });
        setPendingSearchJump({
          id: ++searchJumpSeqRef.current,
          ...target,
        });
        setSelectedId(target.sessionId);
      } : undefined}
      focusSessionSelector={selectionVersion.current > 0}
      onSelectSession={(item, draft) => {
        if (draft) drafts.current.set(sessionId, draft);
        selectionVersion.current++;
        wantedId.current = item.id;
        window.localStorage.setItem(selectionKey, item.id);
        setCatalog((current) => current.items.some((option) => option.id === item.id)
          ? current : { ...current, items: [...current.items, item] });
        setSelectedId(item.id);
      }}
      onCreateSession={client.createChatSession ? createSession : undefined}
      onDeleteSession={client.deleteChatSession ? deleteSession : undefined}
    />
  );
}

function ChatScreenScope(props: Props) {
  return <BotChatSessions key={JSON.stringify([props.accountId, props.botAlias])} {...props} />;
}

export const ChatScreen = memo(ChatScreenScope, areChatScreenPropsEqual);
