import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { CheckCheck, ChevronDown, CircleStop, ClipboardList, Copy, FastForward, Gauge, MoreHorizontal, Play, Star } from "lucide-react";
import type { ChatMessageContextUsage } from "../services/types";
import { copyDeferredText, copyText } from "../utils/clipboard";
import { ChatContextUsageBadge, formatContextUsageDetails } from "./ChatContextUsageBadge";
import { ChatReadAloudButton } from "./ChatReadAloudButton";
import { TouchHint } from "./TouchHint";

type Props = {
  translationControl?: ReactNode;
  canContinue?: boolean;
  manuallyStopped?: boolean;
  contextUsage?: ChatMessageContextUsage;
  endlessContinueCount?: number;
  favorite?: boolean;
  fullAnswerText?: string;
  /** Displayed final answer only; fullAnswerText may include execution details. */
  readAloudText?: string;
  /** May resolve later when parts of the transcript have to be read from the server first. */
  buildFullAnswerText?: () => string | Promise<string>;
  /**
   * An answer that is no longer the latest: its actions stay out of sight until the message is hovered or
   * focused, or, on touch screens, opened with the "more" button. State indicators stay visible.
   */
  quiet?: boolean;
  onContinue?: () => void;
  onFastForward?: () => void;
  onCopyFinalAnswer?: () => boolean | void | Promise<boolean | void>;
  onToggleFavorite?: () => void;
};

/*
 * `chat-answer-action` sizes the icon buttons for touch; `chat-answer-quietable` is what a quiet row hides
 * (see global.css). `data-keep` exempts a control that is showing state, such as a "copied" tick.
 */
const actionButtonClass = "chat-answer-action chat-answer-quietable inline-flex h-6 w-6 items-center justify-center rounded-md border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-bg)] text-[var(--muted)] hover:border-[var(--workbench-hover-border)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)]";
const copiedButtonClass = "chat-answer-action chat-answer-quietable inline-flex h-6 w-6 items-center justify-center rounded-md border border-[var(--accent-outline)] bg-[var(--accent-soft)] text-[var(--accent)] disabled:cursor-not-allowed";
const favoriteButtonClass = "chat-answer-action chat-answer-quietable inline-flex h-6 w-6 items-center justify-center rounded-md border border-[var(--feedback-warning-border-visible)] bg-[var(--feedback-warning-background-subtle)] text-[var(--feedback-warning-text-strong)] hover:bg-[var(--feedback-warning-background-soft)]";
const menuItemClass = "flex w-full items-center gap-2 rounded-md px-3 py-2 text-left text-sm text-[var(--text)] hover:bg-[var(--surface-strong)] focus-visible:bg-[var(--surface-strong)] focus-visible:outline-none";

const COPY_FEEDBACK_MS = 2000;

type CopyKind = "final" | "full" | "context";

const COPIED_LABEL: Record<CopyKind, string> = {
  final: "已复制最终回答",
  full: "已复制完整回答",
  context: "已复制上下文详情",
};

/** Places the portalled copy menu beside its trigger, above it in the lower half of the viewport. */
function copyMenuPosition(anchor: HTMLElement | null): CSSProperties {
  if (!anchor || typeof window === "undefined") {
    return { right: 8, top: 8 };
  }
  const rect = anchor.getBoundingClientRect();
  const viewportWidth = window.innerWidth || 1024;
  const viewportHeight = window.innerHeight || 768;
  const right = Math.max(8, viewportWidth - rect.right);
  return rect.top > viewportHeight / 2
    ? { right, bottom: Math.max(8, viewportHeight - rect.top + 6) }
    : { right, top: rect.bottom + 6 };
}

export function ChatFinalAnswerActions({
  translationControl,
  canContinue = false,
  manuallyStopped = false,
  contextUsage,
  endlessContinueCount,
  favorite = false,
  fullAnswerText,
  readAloudText,
  buildFullAnswerText,
  quiet = false,
  onContinue,
  onFastForward,
  onCopyFinalAnswer,
  onToggleFavorite,
}: Props) {
  const [copied, setCopied] = useState<CopyKind | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [menuStyle, setMenuStyle] = useState<CSSProperties>({});
  const copyFeedbackTimerRef = useRef<number | null>(null);
  const fullAnswerCopyPendingRef = useRef(false);
  const menuTriggerRef = useRef<HTMLButtonElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const contextDetails = formatContextUsageDetails(contextUsage, { endlessContinueCount });
  const fullAnswer = (fullAnswerText || "").trim();
  const canBuildFullAnswer = typeof buildFullAnswerText === "function";
  const canCopyFull = Boolean(fullAnswer) || canBuildFullAnswer;

  useEffect(() => () => {
    if (copyFeedbackTimerRef.current !== null) {
      window.clearTimeout(copyFeedbackTimerRef.current);
    }
  }, []);

  useEffect(() => {
    if (!menuOpen) {
      return;
    }
    const closeOnPointerDown = (event: PointerEvent) => {
      const target = event.target as Node | null;
      if (menuRef.current?.contains(target) || menuTriggerRef.current?.contains(target)) {
        return;
      }
      setMenuOpen(false);
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setMenuOpen(false);
        menuTriggerRef.current?.focus();
      }
    };
    const closeOnMove = (event: Event) => {
      if (menuRef.current?.contains(event.target as Node)) {
        return;
      }
      setMenuOpen(false);
    };
    window.addEventListener("pointerdown", closeOnPointerDown, true);
    window.addEventListener("keydown", closeOnEscape);
    window.addEventListener("scroll", closeOnMove, true);
    window.addEventListener("resize", closeOnMove);
    menuRef.current?.querySelector<HTMLElement>('[role="menuitem"]')?.focus();
    return () => {
      window.removeEventListener("pointerdown", closeOnPointerDown, true);
      window.removeEventListener("keydown", closeOnEscape);
      window.removeEventListener("scroll", closeOnMove, true);
      window.removeEventListener("resize", closeOnMove);
    };
  }, [menuOpen]);

  if (!manuallyStopped && !readAloudText && !translationControl && !onCopyFinalAnswer && !contextDetails && !canCopyFull && !onToggleFavorite && !(canContinue && (onContinue || onFastForward))) {
    return null;
  }

  const showCopied = (kind: CopyKind) => {
    setCopied(kind);
    if (copyFeedbackTimerRef.current !== null) {
      window.clearTimeout(copyFeedbackTimerRef.current);
    }
    copyFeedbackTimerRef.current = window.setTimeout(() => {
      setCopied(null);
      copyFeedbackTimerRef.current = null;
    }, COPY_FEEDBACK_MS);
  };

  const copyFinalAnswer = async () => {
    if (!onCopyFinalAnswer || copied === "final") {
      return;
    }
    const result = await onCopyFinalAnswer();
    if (result === false) {
      return;
    }
    showCopied("final");
  };

  const copyContextUsage = async () => {
    if (!contextDetails || copied === "context") {
      return;
    }
    if (await copyText(contextDetails)) {
      showCopied("context");
    }
  };

  const copyFullAnswer = async () => {
    if (copied === "full" || fullAnswerCopyPendingRef.current) {
      return;
    }
    let ok = false;
    try {
      const built = fullAnswer || buildFullAnswerText?.() || "";
      if (typeof built === "string") {
        const value = built.trim();
        if (!value) {
          return;
        }
        ok = await copyText(value);
      } else {
        // The transcript is still being completed from the server; repeated clicks wait for it.
        fullAnswerCopyPendingRef.current = true;
        ok = await copyDeferredText(built.then((text) => text.trim()));
      }
    } catch {
      ok = false;
    } finally {
      fullAnswerCopyPendingRef.current = false;
    }
    if (ok) {
      showCopied("full");
    }
  };

  // The final answer is the one-click copy; the rarer variants sit in its menu under text labels.
  const menuItems: Array<{ kind: CopyKind; label: string; Icon: typeof Copy; run: () => Promise<void> }> = [];
  if (canCopyFull) {
    menuItems.push({ kind: "full", label: "复制完整回答", Icon: ClipboardList, run: copyFullAnswer });
  }
  if (contextDetails) {
    menuItems.push({ kind: "context", label: "复制上下文详情", Icon: Gauge, run: copyContextUsage });
  }
  const splitCopy = Boolean(onCopyFinalAnswer) && menuItems.length > 0;
  const menuCopied = copied !== null && copied !== "final" ? copied : null;

  const moveMenuFocus = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") {
      return;
    }
    const items = Array.from(event.currentTarget.querySelectorAll<HTMLElement>('[role="menuitem"]'));
    if (items.length === 0) {
      return;
    }
    event.preventDefault();
    const index = items.indexOf(document.activeElement as HTMLElement);
    const next = event.key === "ArrowDown" ? index + 1 : index - 1;
    items[(next + items.length) % items.length]?.focus();
  };

  // A quiet row opens up while its menu or a "copied" tick needs to be seen.
  const quietNow = quiet && !expanded && !menuOpen;

  return (
    <div
      className="chat-answer-actions mt-2 flex flex-wrap items-center justify-end gap-1.5"
      data-quiet={quietNow ? "true" : undefined}
    >
      {manuallyStopped && (
        <TouchHint content="已手动停止">
          <button
            type="button"
            aria-label="已手动停止"
            className="inline-flex h-6 w-5 cursor-help items-center justify-center rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--workbench-focus-ring)]"
          >
            <CircleStop aria-hidden="true" className="h-4 w-4 text-[var(--status-warning)]" />
          </button>
        </TouchHint>
      )}
      <ChatContextUsageBadge
        contextUsage={contextUsage}
        endlessContinueCount={endlessContinueCount}
        compact
        preferLeft
        testId="chat-message-context-usage-bottom"
        className="chat-answer-quietable max-w-full truncate text-[11px]"
      />
      {translationControl}
      {readAloudText ? <ChatReadAloudButton text={readAloudText} /> : null}
      {onToggleFavorite ? (
        <button
          type="button"
          aria-label={favorite ? "取消收藏回答" : "收藏回答"}
          title={favorite ? "取消收藏回答" : "收藏回答"}
          aria-pressed={favorite}
          data-keep={favorite ? "true" : undefined}
          onClick={onToggleFavorite}
          className={favorite ? favoriteButtonClass : actionButtonClass}
        >
          <Star className={favorite ? "h-3.5 w-3.5 fill-current" : "h-3.5 w-3.5"} />
        </button>
      ) : null}
      {canContinue && onContinue ? (
        <button
          type="button"
          aria-label="继续"
          title="继续"
          onClick={onContinue}
          className={actionButtonClass}
        >
          <Play className="h-3.5 w-3.5" />
        </button>
      ) : null}
      {canContinue && onFastForward ? (
        <button
          type="button"
          aria-label="无尽模式"
          title="无尽模式"
          onClick={onFastForward}
          className={actionButtonClass}
        >
          <FastForward className="h-3.5 w-3.5" />
        </button>
      ) : null}
      {!splitCopy ? menuItems.map(({ kind, label, Icon, run }) => (
        <button
          key={kind}
          type="button"
          aria-label={copied === kind ? COPIED_LABEL[kind] : label}
          title={copied === kind ? COPIED_LABEL[kind] : label}
          disabled={copied === kind}
          data-keep={copied === kind ? "true" : undefined}
          onClick={() => void run()}
          className={copied === kind ? copiedButtonClass : actionButtonClass}
        >
          {copied === kind ? <CheckCheck className="h-3.5 w-3.5" /> : <Icon className="h-3.5 w-3.5" />}
        </button>
      )) : null}
      {onCopyFinalAnswer ? (
        <span className={splitCopy ? "chat-answer-copy chat-answer-quietable inline-flex" : "contents"} data-keep={splitCopy && copied !== null ? "true" : undefined}>
          <button
            type="button"
            aria-label={copied === "final" ? COPIED_LABEL.final : "复制最终回答"}
            title={copied === "final" ? COPIED_LABEL.final : "复制最终回答"}
            disabled={copied === "final"}
            data-keep={copied === "final" ? "true" : undefined}
            onClick={() => void copyFinalAnswer()}
            className={copied === "final" ? copiedButtonClass : actionButtonClass}
          >
            {copied === "final" ? <CheckCheck className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
          </button>
          {splitCopy ? (
            <button
              ref={menuTriggerRef}
              type="button"
              aria-label={menuCopied ? COPIED_LABEL[menuCopied] : "更多复制选项"}
              title={menuCopied ? COPIED_LABEL[menuCopied] : "更多复制选项"}
              aria-haspopup="menu"
              aria-expanded={menuOpen}
              disabled={Boolean(menuCopied)}
              data-keep={menuCopied ? "true" : undefined}
              onClick={() => {
                setMenuStyle(copyMenuPosition(menuTriggerRef.current));
                setMenuOpen((open) => !open);
              }}
              className={`${menuCopied ? copiedButtonClass : actionButtonClass} chat-answer-action-caret`}
            >
              {menuCopied ? <CheckCheck className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
            </button>
          ) : null}
        </span>
      ) : null}
      {quiet ? (
        <button
          type="button"
          aria-label={expanded ? "收起回答操作" : "更多回答操作"}
          title={expanded ? "收起回答操作" : "更多回答操作"}
          aria-expanded={expanded}
          onClick={() => setExpanded((value) => !value)}
          className="chat-answer-actions-more chat-answer-action inline-flex h-6 w-6 items-center justify-center rounded-md border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-bg)] text-[var(--muted)]"
        >
          <MoreHorizontal className="h-3.5 w-3.5" />
        </button>
      ) : null}
      {/* Portalled: a glass pane would otherwise become the containing block of this fixed menu. */}
      {menuOpen && typeof document !== "undefined" ? createPortal(
        <div
          ref={menuRef}
          role="menu"
          aria-label="复制选项"
          className="desktop-workbench-menu desktop-workbench-popover fixed z-[60] min-w-44 rounded-md border border-[var(--border)] bg-[var(--surface)] p-1 shadow-[var(--shadow-card)]"
          style={menuStyle}
          onKeyDown={moveMenuFocus}
        >
          {menuItems.map(({ kind, label, Icon, run }) => (
            <button
              key={kind}
              type="button"
              role="menuitem"
              onClick={() => {
                setMenuOpen(false);
                void run();
              }}
              className={menuItemClass}
            >
              <Icon aria-hidden="true" className="h-4 w-4 shrink-0 text-[var(--muted)]" />
              {label}
            </button>
          ))}
        </div>,
        document.body,
      ) : null}
    </div>
  );
}
