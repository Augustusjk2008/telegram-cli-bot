import { forwardRef, useImperativeHandle, useRef } from "react";
import { ChevronDown, ChevronUp, FolderSearch, Search, X } from "lucide-react";
import { toolbarButtonClass } from "./ToolbarButton";
import type { InSessionMatchedLayer } from "../utils/chatSearch";

export type ChatInSessionSearchBarHandle = {
  focusInput: (selectAll?: boolean) => void;
};

type Props = {
  open: boolean;
  query: string;
  activeIndex: number;
  totalMatches: number;
  activeLayer?: InSessionMatchedLayer;
  canGlobalSearch?: boolean;
  mobileLayout?: boolean;
  onQueryChange: (query: string) => void;
  onPrev: () => void;
  onNext: () => void;
  onOpenGlobalSearch?: (query: string) => void;
  onClose: () => void;
};

export const ChatInSessionSearchBar = forwardRef<ChatInSessionSearchBarHandle, Props>(function ChatInSessionSearchBar(
  {
    open,
    query,
    activeIndex,
    totalMatches,
    activeLayer,
    canGlobalSearch = false,
    mobileLayout = false,
    onQueryChange,
    onPrev,
    onNext,
    onOpenGlobalSearch,
    onClose,
  },
  ref,
) {
  const inputRef = useRef<HTMLInputElement | null>(null);

  useImperativeHandle(ref, () => ({
    focusInput: (selectAll = false) => {
      const input = inputRef.current;
      if (!input) {
        return;
      }
      input.focus();
      if (selectAll && input.value) {
        input.select();
      }
    },
  }), []);

  if (!open) {
    return null;
  }

  const hasQuery = Boolean(query.trim());
  const hasMatches = totalMatches > 0;
  const displayIndex = hasMatches ? Math.min(totalMatches, Math.max(1, activeIndex + 1)) : 0;
  const layerHint = activeLayer === "original"
    ? "命中原文"
    : activeLayer === "translation"
      ? "命中译文"
      : "";

  return (
    <section
      role="search"
      aria-label="会话内搜索"
      data-testid="chat-in-session-search-bar"
      className="z-10 flex shrink-0 flex-wrap items-center gap-1.5 border-b border-[var(--workbench-hairline)] bg-[var(--workbench-panel-elevated-bg)] px-2.5 py-1.5"
    >
      <div className="flex min-w-[140px] flex-1 items-center gap-1.5 rounded-md border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-bg)] px-2 focus-within:border-[var(--accent-outline)]">
        <Search className="h-3.5 w-3.5 shrink-0 text-[var(--muted)]" aria-hidden="true" />
        <input
          ref={inputRef}
          type="text"
          aria-label="在当前会话中搜索"
          value={query}
          placeholder="在当前会话中搜索…"
          onChange={(event) => onQueryChange(event.target.value)}
          onKeyDown={(event) => {
            if (event.nativeEvent.isComposing) {
              return;
            }
            if (event.key === "Escape") {
              event.preventDefault();
              event.stopPropagation();
              onClose();
              return;
            }
            if (event.key === "Enter") {
              event.preventDefault();
              if (event.shiftKey) {
                onPrev();
              } else {
                onNext();
              }
            }
          }}
          className="h-7 min-w-0 flex-1 bg-transparent text-xs text-[var(--text)] outline-none placeholder:text-[var(--muted)]"
        />
        {query ? (
          <button
            type="button"
            aria-label="清空会话内搜索词"
            onClick={() => {
              onQueryChange("");
              inputRef.current?.focus();
            }}
            className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded text-[var(--muted)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)]"
          >
            <X className="h-3 w-3" />
          </button>
        ) : null}
      </div>

      {hasQuery ? (
        <div className="inline-flex shrink-0 items-center gap-1 text-xs tabular-nums">
          <span
            data-testid="chat-in-session-search-count"
            className={hasMatches ? "px-1 text-[var(--muted)]" : "px-1 text-[var(--feedback-warning-text-strong)]"}
          >
            {hasMatches ? `${displayIndex} / ${totalMatches}` : "无匹配"}
          </span>
          {layerHint ? (
            <span className="rounded bg-[var(--workbench-active-bg)] px-1.5 py-0.5 text-[11px] font-medium text-[var(--accent)]">
              {layerHint}
            </span>
          ) : null}
        </div>
      ) : null}

      <div className="inline-flex shrink-0 items-center gap-0.5">
        <button
          type="button"
          aria-label="上一处匹配"
          title="上一处匹配 (Shift+Enter)"
          disabled={!hasMatches}
          onClick={onPrev}
          className={toolbarButtonClass("ghost", "icon", "h-7 w-7")}
        >
          <ChevronUp className="h-4 w-4" />
        </button>
        <button
          type="button"
          aria-label="下一处匹配"
          title="下一处匹配 (Enter)"
          disabled={!hasMatches}
          onClick={onNext}
          className={toolbarButtonClass("ghost", "icon", "h-7 w-7")}
        >
          <ChevronDown className="h-4 w-4" />
        </button>
        {canGlobalSearch && onOpenGlobalSearch ? (
          <button
            type="button"
            aria-label="跨会话搜索"
            title="在当前 Bot 全部会话中搜索 (Ctrl+K)"
            onClick={() => onOpenGlobalSearch(query)}
            className={toolbarButtonClass("plain", "sm", "h-7 px-2 text-xs")}
          >
            <FolderSearch className="h-3.5 w-3.5" />
            <span>{mobileLayout ? "全局搜" : "跨会话搜"}</span>
          </button>
        ) : null}
        <button
          type="button"
          aria-label="关闭会话内搜索"
          title="关闭会话内搜索 (Esc)"
          onClick={onClose}
          className={toolbarButtonClass("ghost", "icon", "h-7 w-7")}
        >
          <X className="h-4 w-4" />
        </button>
      </div>
    </section>
  );
});
