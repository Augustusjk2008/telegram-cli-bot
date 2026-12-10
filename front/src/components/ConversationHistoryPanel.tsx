import { useEffect, useRef, useState, type ReactNode } from "react";
import { FolderSearch, History, LoaderCircle, MessageSquarePlus, Pin, Search, Star, Trash2, X } from "lucide-react";
import { toolbarButtonClass } from "./ToolbarButton";
import type { ChatSessionSummary, ConversationSearchHit, ConversationSummary, FavoriteAnswerItem } from "../services/types";
import { chatSessionTitle as formatChatSessionOptionTitle } from "./ChatSessionSelector";
import { highlightTextParts } from "../utils/chatSearch";

export type ConversationHistoryPanelTab = "history" | "search" | "favorites";

type Props = {
  translationSettings?: ReactNode;
  chatSessionTitle?: string;
  open: boolean;
  activeTab?: ConversationHistoryPanelTab;
  loading: boolean;
  favoritesLoading?: boolean;
  searchLoading?: boolean;
  conversations: ConversationSummary[];
  favorites?: FavoriteAnswerItem[];
  searchHits?: ConversationSearchHit[];
  query: string;
  disabled?: boolean;
  deletingConversationId?: string;
  deletingFavoriteId?: string;
  favoriteError?: string;
  searchError?: string;
  canGlobalSearch?: boolean;
  sessionOptions?: ChatSessionSummary[];
  currentSessionId?: string;
  searchSessionFilter?: string;
  onSearchSessionFilterChange?: (sessionId: string) => void;
  onTabChange?: (tab: ConversationHistoryPanelTab) => void;
  onQueryChange: (query: string) => void;
  onClose: () => void;
  onNewConversation: () => void;
  onSelectConversation: (conversationId: string) => void;
  onSelectSearchHit?: (hit: ConversationSearchHit) => void;
  onSelectFavorite?: (favorite: FavoriteAnswerItem) => void;
  onDeleteFavorite?: (favorite: FavoriteAnswerItem) => void;
  onDeleteConversation: (conversation: ConversationSummary, deleteNativeSession: boolean) => void;
  onDeleteAllConversations: (deleteNativeSession: boolean) => void;
};

function formatConversationTime(value: string) {
  const parsed = Date.parse(value || "");
  if (Number.isNaN(parsed)) {
    return "";
  }
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(parsed));
}

function HighlightedText({ text, query }: { text: string; query: string }) {
  const parts = highlightTextParts(text, query);
  return (
    <>
      {parts.map((part, idx) => (
        part.matched ? (
          <mark
            key={`${idx}-${part.text}`}
            className="chat-search-snippet-mark rounded px-0.5 font-medium"
          >
            {part.text}
          </mark>
        ) : (
          <span key={`${idx}-${part.text.slice(0, 12)}`}>{part.text}</span>
        )
      ))}
    </>
  );
}

function searchMatchSourceLabel(hit: ConversationSearchHit) {
  if (hit.matchSource === "title") {
    return "标题命中";
  }
  const roleLabel = hit.role === "user" ? "提问" : "回答";
  if (hit.matchSource === "translation") {
    return `${roleLabel} · 译文`;
  }
  return roleLabel;
}

export function ConversationHistoryPanel({
  translationSettings,
  chatSessionTitle,
  open,
  activeTab = "history",
  loading,
  favoritesLoading = false,
  searchLoading = false,
  conversations,
  favorites = [],
  searchHits = [],
  query,
  disabled = false,
  deletingConversationId = "",
  deletingFavoriteId = "",
  favoriteError = "",
  searchError = "",
  canGlobalSearch = false,
  sessionOptions = [],
  currentSessionId = "main",
  searchSessionFilter = "all",
  onSearchSessionFilterChange,
  onTabChange,
  onQueryChange,
  onClose,
  onNewConversation,
  onSelectConversation,
  onSelectSearchHit,
  onSelectFavorite,
  onDeleteFavorite,
  onDeleteConversation,
  onDeleteAllConversations,
}: Props) {
  const [pendingDelete, setPendingDelete] = useState<ConversationSummary | null>(null);
  const [pendingDeleteAll, setPendingDeleteAll] = useState(false);
  const [deleteNativeSession, setDeleteNativeSession] = useState(true);
  const searchInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) {
      setPendingDelete(null);
      setPendingDeleteAll(false);
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  useEffect(() => {
    if (open && activeTab === "search") {
      const timer = window.setTimeout(() => {
        searchInputRef.current?.focus();
      }, 0);
      return () => window.clearTimeout(timer);
    }
  }, [activeTab, open]);

  useEffect(() => {
    if (!pendingDelete) {
      return;
    }
    if (!conversations.some((item) => item.id === pendingDelete.id)) {
      setPendingDelete(null);
    }
  }, [conversations, pendingDelete]);

  if (!open) {
    return null;
  }

  const deleting = Boolean(deletingConversationId);
  const favoriteDeleting = Boolean(deletingFavoriteId);
  const deleteDialogTitle = pendingDeleteAll ? "删除全部会话" : "删除会话";
  const deleteAllWarning = chatSessionTitle
    ? `将清空「${chatSessionTitle}」的全部聊天历史。所有有权访问此 Agent 的用户都将失去这些记录。`
    : "将删除本 bot 当前工作区全部历史会话，影响所有可访问该 bot 的用户。";
  const trimmedQuery = query.trim();
  const panelLoading = activeTab === "favorites"
    ? favoritesLoading
    : activeTab === "search"
      ? searchLoading
      : loading;
  const emptyText = activeTab === "favorites"
    ? "暂无收藏"
    : activeTab === "search"
      ? (trimmedQuery ? "未找到匹配的会话或消息" : "输入关键词，跨当前 Bot 全部会话搜索标题、正文与译文")
      : "暂无历史";
  const searchLabel = activeTab === "favorites"
    ? "搜索收藏"
    : activeTab === "search"
      ? "跨会话搜索"
      : "搜索会话";
  const searchPlaceholder = activeTab === "search"
    ? "搜索当前 Bot 全部会话标题、正文与译文…"
    : searchLabel;

  const repeatedSessionTitles = new Set<string>();
  const seenSessionTitles = new Set<string>();
  for (const session of sessionOptions) {
    if (seenSessionTitles.has(session.title)) {
      repeatedSessionTitles.add(session.title);
    }
    seenSessionTitles.add(session.title);
  }

  return (
    <div className="workbench-dialog-backdrop absolute inset-0 z-30 flex items-end bg-[var(--overlay-backdrop-20)] sm:items-stretch sm:bg-[var(--overlay-backdrop-10)]">
      <aside className="workbench-sheet-panel flex max-h-[85%] w-full flex-col rounded-t-lg border-t border-[var(--workbench-hairline)] bg-[var(--workbench-panel-bg)] shadow-[var(--shadow-card)] sm:h-full sm:max-h-none sm:w-[390px] sm:rounded-none sm:border-r sm:border-t-0">
        <header className="border-b border-[var(--workbench-hairline)] bg-[var(--workbench-titlebar-bg)] p-3">
          <div className="flex items-center justify-between gap-2">
            <div className="inline-flex items-center gap-2 text-sm font-semibold text-[var(--text)]">
              <History className="h-4 w-4" />
              <span>历史会话</span>
            </div>
            <div className="ml-auto flex items-center gap-1.5">
              {activeTab === "history" ? (
                <>
                  <button
                    type="button"
                    disabled={disabled}
                    onClick={() => {
                      setDeleteNativeSession(true);
                      setPendingDeleteAll(true);
                    }}
                    className={toolbarButtonClass("danger", "sm", "h-8")}
                  >
                    <Trash2 className="h-4 w-4" />
                    清空
                  </button>
                  <button
                    type="button"
                    disabled={disabled}
                    onClick={onNewConversation}
                    className={toolbarButtonClass("primary", "sm", "h-8")}
                  >
                    <MessageSquarePlus className="h-4 w-4" />
                    新会话
                  </button>
                </>
              ) : null}
              <button
                type="button"
                aria-label="关闭历史会话"
                onClick={onClose}
                className={toolbarButtonClass("ghost", "icon", "h-8 w-8")}
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>
          {translationSettings}
          <div className="mt-3 inline-flex rounded-md border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-bg)] p-0.5">
            <button
              type="button"
              aria-pressed={activeTab === "history"}
              onClick={() => onTabChange?.("history")}
              className={activeTab === "history"
                ? "h-7 rounded px-3 text-xs font-medium text-[var(--accent)] bg-[var(--workbench-active-bg)]"
                : "h-7 rounded px-3 text-xs font-medium text-[var(--muted)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)]"}
            >
              历史
            </button>
            {canGlobalSearch ? (
              <button
                type="button"
                aria-pressed={activeTab === "search"}
                onClick={() => onTabChange?.("search")}
                className={activeTab === "search"
                  ? "h-7 rounded px-3 text-xs font-medium text-[var(--accent)] bg-[var(--workbench-active-bg)]"
                  : "h-7 rounded px-3 text-xs font-medium text-[var(--muted)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)]"}
              >
                全局搜索
              </button>
            ) : null}
            <button
              type="button"
              aria-pressed={activeTab === "favorites"}
              onClick={() => onTabChange?.("favorites")}
              className={activeTab === "favorites"
                ? "h-7 rounded px-3 text-xs font-medium text-[var(--accent)] bg-[var(--workbench-active-bg)]"
                : "h-7 rounded px-3 text-xs font-medium text-[var(--muted)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)]"}
            >
              收藏
            </button>
          </div>
          <div className="mt-3 flex items-center gap-2 rounded-md border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-bg)] px-2 focus-within:border-[var(--accent-outline)]">
            <Search className="h-4 w-4 shrink-0 text-[var(--muted)]" />
            <input
              ref={searchInputRef}
              aria-label={searchLabel}
              value={query}
              onChange={(event) => onQueryChange(event.target.value)}
              placeholder={searchPlaceholder}
              className="h-9 min-w-0 flex-1 bg-transparent text-sm text-[var(--text)] outline-none placeholder:text-[var(--muted)]"
            />
            {query ? (
              <button
                type="button"
                aria-label="清空搜索词"
                onClick={() => {
                  onQueryChange("");
                  searchInputRef.current?.focus();
                }}
                className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded text-[var(--muted)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            ) : null}
          </div>
          {activeTab === "search" && sessionOptions.length > 1 && onSearchSessionFilterChange ? (
            <div role="group" aria-label="Agent 筛选" className="mt-2 flex flex-wrap gap-1">
              <button
                type="button"
                aria-pressed={!searchSessionFilter || searchSessionFilter === "all"}
                onClick={() => onSearchSessionFilterChange("all")}
                className={!searchSessionFilter || searchSessionFilter === "all"
                  ? "rounded-md border border-[var(--accent-outline)] bg-[var(--workbench-active-bg)] px-2 py-0.5 text-[11px] font-medium text-[var(--accent)]"
                  : "rounded-md border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-bg)] px-2 py-0.5 text-[11px] text-[var(--muted)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)]"}
              >
                全部 Agent
              </button>
              {sessionOptions.map((session) => {
                const label = formatChatSessionOptionTitle(session, repeatedSessionTitles.has(session.title));
                const active = searchSessionFilter === session.id;
                return (
                  <button
                    key={session.id}
                    type="button"
                    aria-pressed={active}
                    onClick={() => onSearchSessionFilterChange(session.id)}
                    className={active
                      ? "max-w-[140px] truncate rounded-md border border-[var(--accent-outline)] bg-[var(--workbench-active-bg)] px-2 py-0.5 text-[11px] font-medium text-[var(--accent)]"
                      : "max-w-[140px] truncate rounded-md border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-bg)] px-2 py-0.5 text-[11px] text-[var(--muted)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)]"}
                  >
                    {label}
                  </button>
                );
              })}
            </div>
          ) : null}
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto p-2">
          {activeTab === "history" && canGlobalSearch && trimmedQuery ? (
            <button
              type="button"
              onClick={() => onTabChange?.("search")}
              className="mb-2 flex w-full items-center gap-2 rounded-lg border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-elevated-bg)] px-3 py-2 text-left text-xs text-[var(--accent)] hover:bg-[var(--workbench-hover-bg)]"
            >
              <FolderSearch className="h-3.5 w-3.5 shrink-0" />
              <span className="min-w-0 flex-1 truncate">在全部 Agent 会话中搜索「{trimmedQuery}」并定位消息</span>
            </button>
          ) : null}
          {panelLoading ? (
            <div role="status" className="mt-10 flex justify-center text-[var(--muted)]">
              <LoaderCircle className="h-5 w-5 animate-spin" />
              <span className="sr-only">
                {activeTab === "favorites" ? "加载收藏中" : activeTab === "search" ? "搜索会话中" : "加载历史会话中"}
              </span>
            </div>
          ) : null}
          {activeTab === "favorites" && favoriteError ? (
            <div className="mb-2 rounded-md border border-[var(--feedback-warning-border-light)] bg-[var(--feedback-warning-background-subtle)] px-3 py-2 text-xs text-[var(--feedback-warning-text-stronger)]">{favoriteError}</div>
          ) : null}
          {activeTab === "search" && searchError ? (
            <div className="mb-2 rounded-md border border-[var(--feedback-warning-border-light)] bg-[var(--feedback-warning-background-subtle)] px-3 py-2 text-xs text-[var(--feedback-warning-text-stronger)]">{searchError}</div>
          ) : null}
          {!panelLoading && (
            activeTab === "favorites"
              ? favorites.length === 0
              : activeTab === "search"
                ? searchHits.length === 0
                : conversations.length === 0
          ) ? (
            <div className="mt-10 px-4 text-center text-sm text-[var(--muted)]">{emptyText}</div>
          ) : null}
          {activeTab === "history" ? (
            <div className="space-y-1">
              {conversations.map((item) => {
              const title = item.title || "新会话";
              const itemDeleting = deletingConversationId === item.id;
              return (
                <div
                  key={item.id}
                  aria-current={item.active ? "true" : undefined}
                  className={item.active
                    ? "flex rounded-lg border border-[var(--workbench-hover-border)] bg-[var(--workbench-active-bg)] shadow-[var(--shadow-surface)] disabled:opacity-60"
                    : "flex rounded-lg border border-transparent hover:border-[var(--workbench-hairline)] hover:bg-[var(--workbench-hover-bg)] disabled:opacity-60"}
                >
                  <button
                    type="button"
                    aria-label={`${title} ${item.lastMessagePreview || ""}`.trim()}
                    disabled={disabled || deleting}
                    onClick={() => onSelectConversation(item.id)}
                    className="min-w-0 flex-1 p-3 text-left disabled:opacity-60"
                  >
                    <div className="flex min-w-0 items-center gap-2">
                      {item.pinned ? <Pin className="h-3.5 w-3.5 shrink-0 text-[var(--accent)]" /> : null}
                      <span className="truncate text-sm font-medium text-[var(--text)]">{title}</span>
                      <span className="ml-auto shrink-0 text-[11px] text-[var(--muted)]">{formatConversationTime(item.updatedAt)}</span>
                    </div>
                    <div className="mt-1 line-clamp-2 text-xs leading-5 text-[var(--muted)]">
                      {item.lastMessagePreview || "尚无消息"}
                    </div>
                    <div className="mt-2 flex items-center gap-2 text-[11px] text-[var(--muted)]">
                      <span>{item.messageCount} 条</span>
                      {item.nativeSource?.provider ? <span>{item.nativeSource.provider}</span> : null}
                    </div>
                  </button>
                  <button
                    type="button"
                    aria-label={`删除会话 ${title}`}
                    disabled={disabled || deleting}
                    onClick={() => {
                      setDeleteNativeSession(true);
                      setPendingDelete(item);
                    }}
                    className="m-2 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--feedback-error-text-strong)] disabled:opacity-60"
                  >
                    {itemDeleting ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Trash2 className="h-4 w-4" />}
                  </button>
                </div>
              );
              })}
            </div>
          ) : activeTab === "search" ? (
            <div className="space-y-1.5">
              {searchHits.map((hit, index) => {
                const title = hit.conversationTitle || "新会话";
                const isSameSession = hit.sessionId === currentSessionId;
                const isCurrentActiveConv = isSameSession && hit.conversationActive;
                const hitDisabled = disabled && isSameSession && !hit.conversationActive;
                const hitKey = `${hit.sessionId}:${hit.conversationId}:${hit.messageId || "title"}:${index}`;
                const sourceLabel = searchMatchSourceLabel(hit);
                return (
                  <button
                    key={hitKey}
                    type="button"
                    data-testid="conversation-global-search-hit"
                    aria-label={`跳转搜索结果 ${hit.sessionTitle} ${title} ${hit.snippet}`.trim()}
                    disabled={hitDisabled}
                    title={hitDisabled ? "当前任务运行中，先终止或等待完成" : undefined}
                    onClick={() => onSelectSearchHit?.(hit)}
                    className={isCurrentActiveConv
                      ? "block w-full rounded-lg border border-[var(--workbench-hover-border)] bg-[var(--workbench-active-bg)] p-3 text-left shadow-[var(--shadow-surface)] disabled:opacity-60"
                      : "block w-full rounded-lg border border-transparent p-3 text-left hover:border-[var(--workbench-hairline)] hover:bg-[var(--workbench-hover-bg)] disabled:opacity-60"}
                  >
                    <div className="flex min-w-0 items-center gap-1.5">
                      {hit.pinned ? <Pin className="h-3.5 w-3.5 shrink-0 text-[var(--accent)]" /> : null}
                      <span className="truncate text-sm font-medium text-[var(--text)]">
                        <HighlightedText text={title} query={trimmedQuery} />
                      </span>
                      <span className="ml-auto shrink-0 text-[11px] text-[var(--muted)]">
                        {formatConversationTime(hit.createdAt || hit.updatedAt)}
                      </span>
                    </div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[11px]">
                      <span
                        className={isSameSession
                          ? "max-w-[140px] truncate rounded bg-[var(--workbench-panel-elevated-bg)] px-1.5 py-0.5 text-[var(--muted)]"
                          : "max-w-[140px] truncate rounded border border-[var(--accent-outline)] bg-[var(--workbench-active-bg)] px-1.5 py-0.5 font-medium text-[var(--accent)]"}
                      >
                        {hit.sessionTitle}
                      </span>
                      <span className="rounded bg-[var(--workbench-panel-elevated-bg)] px-1.5 py-0.5 text-[var(--muted)]">
                        {sourceLabel}
                      </span>
                      {isCurrentActiveConv ? (
                        <span className="rounded bg-[var(--workbench-active-bg)] px-1.5 py-0.5 text-[var(--accent)]">
                          当前会话
                        </span>
                      ) : null}
                      {hit.conversationMatchCount > 1 ? (
                        <span className="text-[var(--muted)]">共 {hit.conversationMatchCount} 处</span>
                      ) : null}
                    </div>
                    {hit.snippet ? (
                      <div className="mt-1.5 line-clamp-3 whitespace-pre-wrap break-all text-xs leading-5 text-[var(--muted)]">
                        <HighlightedText text={hit.snippet} query={trimmedQuery} />
                      </div>
                    ) : null}
                  </button>
                );
              })}
            </div>
          ) : (
            <div className="space-y-1">
              {favorites.map((item) => {
                const title = item.title || "新会话";
                const itemDeleting = deletingFavoriteId === item.id;
                return (
                  <div
                    key={item.id}
                    className="flex rounded-lg border border-transparent hover:border-[var(--workbench-hairline)] hover:bg-[var(--workbench-hover-bg)]"
                  >
                    <button
                      type="button"
                      aria-label={`打开收藏 ${title} ${item.preview}`.trim()}
                      disabled={disabled || favoriteDeleting}
                      onClick={() => onSelectFavorite?.(item)}
                      className="min-w-0 flex-1 p-3 text-left disabled:opacity-60"
                    >
                      <div className="flex min-w-0 items-center gap-2">
                        <Star className="h-3.5 w-3.5 shrink-0 fill-current text-[var(--feedback-warning-text)]" />
                        <span className="truncate text-sm font-medium text-[var(--text)]">{title}</span>
                        <span className="ml-auto shrink-0 text-[11px] text-[var(--muted)]">{formatConversationTime(item.favoritedAt)}</span>
                      </div>
                      <div className="mt-1 line-clamp-3 whitespace-pre-wrap text-xs leading-5 text-[var(--muted)]">
                        {item.preview || item.answerText || "收藏回答"}
                      </div>
                      <div className="mt-2 flex items-center gap-2 text-[11px] text-[var(--muted)]">
                        <span>{item.agentId || "main"}</span>
                        <span>CLI</span>
                      </div>
                    </button>
                    <button
                      type="button"
                      aria-label={`取消收藏 ${title}`}
                      disabled={disabled || favoriteDeleting}
                      onClick={() => onDeleteFavorite?.(item)}
                      className="m-2 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-[var(--feedback-warning-text-strong)] hover:bg-[var(--feedback-warning-background-subtle)] disabled:opacity-60"
                    >
                      {itemDeleting ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Star className="h-4 w-4 fill-current" />}
                    </button>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </aside>
      <button type="button" aria-label="关闭历史会话" className="hidden flex-1 sm:block" onClick={onClose} />
      {pendingDelete || pendingDeleteAll ? (
        <div className="absolute inset-0 z-40 flex items-center justify-center bg-[var(--overlay-backdrop-30)] px-4">
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-conversation-title"
            className="w-full max-w-sm rounded-lg border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-bg)] p-4 shadow-[var(--shadow-card)]"
          >
            <h2 id="delete-conversation-title" className="text-sm font-semibold text-[var(--text)]">{deleteDialogTitle}</h2>
            <p className="mt-2 text-sm leading-6 text-[var(--muted)]">
              {pendingDeleteAll
                ? deleteAllWarning
                : "共享会话，删除会影响所有可访问该 bot 的用户。"}
            </p>
            <label className="mt-3 flex items-center gap-2 text-sm text-[var(--text)]">
              <input
                type="checkbox"
                checked={deleteNativeSession}
                onChange={(event) => setDeleteNativeSession(event.target.checked)}
                className="h-4 w-4 rounded border-[var(--border)]"
              />
              <span>同时清除关联会话 session 存储</span>
            </label>
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                disabled={deleting}
                onClick={() => {
                  setPendingDelete(null);
                  setPendingDeleteAll(false);
                }}
                className={toolbarButtonClass("plain", "md")}
              >
                取消
              </button>
              <button
                type="button"
                disabled={deleting}
                onClick={() => {
                  if (pendingDeleteAll) {
                    onDeleteAllConversations(deleteNativeSession);
                    return;
                  }
                  if (pendingDelete) {
                    onDeleteConversation(pendingDelete, deleteNativeSession);
                  }
                }}
                className={toolbarButtonClass("danger", "md")}
              >
                删除
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
