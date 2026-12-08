import { useState } from "react";
import { Languages, LoaderCircle, RotateCcw, SkipForward } from "lucide-react";
import type { ChatMessage } from "../services/types";
import { TRANSLATION_FAILURE_REASONS } from "../utils/chatTranslation";

const ACTION_CLASS = "chat-answer-action chat-answer-quietable inline-flex h-6 w-6 items-center justify-center rounded-md border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--workbench-focus-ring)] disabled:pointer-events-none disabled:cursor-not-allowed disabled:opacity-50";
const DECISION_CLASS = "chat-answer-action inline-flex h-6 items-center gap-1 rounded-md border border-[var(--accent-outline)] bg-[var(--accent-soft)] px-2 text-xs text-[var(--accent)] hover:bg-[var(--workbench-hover-bg)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--workbench-focus-ring)] disabled:pointer-events-none disabled:opacity-50";
const IDLE_ACTION_CLASS = "border-[var(--workbench-hairline)] bg-[var(--workbench-panel-bg)] text-[var(--muted)] hover:border-[var(--workbench-hover-border)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)]";

export function ChatTranslationControl({ item, onChange, onRetry, onSkip }: {
  item: ChatMessage;
  onChange: (view: "original" | "translated") => void;
  onRetry?: () => Promise<void>;
  /**
   * Offered while a sent question's turn waits on its translation, or on the user's choice after the
   * translation failed: the turn then runs with the original text.
   */
  onSkip?: () => Promise<void>;
}) {
  const [retrying, setRetrying] = useState(false);
  const [skipping, setSkipping] = useState(false);
  const translation = item.translation;
  if (!translation) return null;
  const available = translation.status === "completed" && Boolean(translation.text?.trim());
  const canRetry = item.role === "assistant" && translation.status === "failed" && Boolean(onRetry);
  const translated = available && item.translationView !== "original";
  const label = available
    ? translated ? "显示原文" : "显示译文"
    : translation.status === "pending" ? "译文待更新，当前为原文" : "翻译未完成，显示原文";
  const reason = translation.status === "pending"
    ? "翻译正在进行中"
    : TRANSLATION_FAILURE_REASONS[translation.error ?? ""]
      ?? (translation.status === "completed" ? "翻译服务未返回译文" : "未提供具体原因");
  const tooltip = canRetry ? `重试翻译：${reason}` : available ? label : `${label}：${reason}`;
  const awaitingDecision = translation.status === "failed" && translation.awaiting_decision === true;
  const canSkip = item.role === "user" && (translation.status === "pending" || awaitingDecision) && Boolean(onSkip);
  const control = (
    <span title={tooltip} className={`inline-flex ${available || canRetry ? "" : "cursor-not-allowed"}`}>
      <button
        type="button"
        aria-label={tooltip}
        title={tooltip}
        aria-pressed={translated}
        disabled={(!available && !canRetry) || retrying}
        // A translation in use or under way is state, so it stays in sight on a quiet message row.
        data-keep={translated || translation.status === "pending" || awaitingDecision || retrying ? "true" : undefined}
        onClick={() => {
          if (canRetry && onRetry) {
            setRetrying(true);
            void onRetry().finally(() => setRetrying(false));
          } else {
            onChange(translated ? "original" : "translated");
          }
        }}
        className={`${ACTION_CLASS} ${translated
          ? "border-[var(--accent-outline)] bg-[var(--accent-soft)] text-[var(--accent)] hover:bg-[var(--workbench-hover-bg)]"
          : IDLE_ACTION_CLASS}`}
      >
        {translation.status === "pending" || retrying
          ? <LoaderCircle aria-hidden="true" className="h-3.5 w-3.5 animate-spin" />
          : canRetry ? <RotateCcw aria-hidden="true" className="h-3.5 w-3.5" />
          : <Languages aria-hidden="true" className="h-3.5 w-3.5" />}
      </button>
    </span>
  );
  if (!canSkip || !onSkip) return control;
  const skip = () => {
    setSkipping(true);
    void onSkip().finally(() => setSkipping(false));
  };
  if (awaitingDecision) {
    const hint = `翻译失败：${reason}。按原文发送，或用终止按钮取消本次提问`;
    return (
      <>
        {control}
        <button type="button" title={hint} disabled={skipping} data-keep="true" onClick={skip} className={DECISION_CLASS}>
          <SkipForward aria-hidden="true" className="h-3.5 w-3.5" />
          按原文发送
        </button>
      </>
    );
  }
  return (
    <>
      {control}
      <button
        type="button"
        aria-label="跳过翻译，按原文发送"
        title="跳过翻译，按原文发送"
        disabled={skipping}
        data-keep="true"
        onClick={skip}
        className={`${ACTION_CLASS} ${IDLE_ACTION_CLASS}`}
      >
        <SkipForward aria-hidden="true" className="h-3.5 w-3.5" />
      </button>
    </>
  );
}
