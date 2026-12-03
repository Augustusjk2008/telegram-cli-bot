import { useState } from "react";
import { Languages, LoaderCircle, RotateCcw } from "lucide-react";
import type { ChatMessage } from "../services/types";
import { TRANSLATION_FAILURE_REASONS } from "../utils/chatTranslation";

export function ChatTranslationControl({ item, onChange, onRetry }: {
  item: ChatMessage;
  onChange: (view: "original" | "translated") => void;
  onRetry?: () => Promise<void>;
}) {
  const [retrying, setRetrying] = useState(false);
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
  return (
    <span title={tooltip} className={`inline-flex ${available || canRetry ? "" : "cursor-not-allowed"}`}>
      <button
        type="button"
        aria-label={tooltip}
        title={tooltip}
        aria-pressed={translated}
        disabled={(!available && !canRetry) || retrying}
        // A translation in use or under way is state, so it stays in sight on a quiet message row.
        data-keep={translated || translation.status === "pending" || retrying ? "true" : undefined}
        onClick={() => {
          if (canRetry && onRetry) {
            setRetrying(true);
            void onRetry().finally(() => setRetrying(false));
          } else {
            onChange(translated ? "original" : "translated");
          }
        }}
        className={`chat-answer-action chat-answer-quietable inline-flex h-6 w-6 items-center justify-center rounded-md border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--workbench-focus-ring)] disabled:pointer-events-none disabled:cursor-not-allowed disabled:opacity-50 ${translated
          ? "border-[var(--accent-outline)] bg-[var(--accent-soft)] text-[var(--accent)] hover:bg-[var(--workbench-hover-bg)]"
          : "border-[var(--workbench-hairline)] bg-[var(--workbench-panel-bg)] text-[var(--muted)] hover:border-[var(--workbench-hover-border)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)]"}`}
      >
        {translation.status === "pending" || retrying
          ? <LoaderCircle aria-hidden="true" className="h-3.5 w-3.5 animate-spin" />
          : canRetry ? <RotateCcw aria-hidden="true" className="h-3.5 w-3.5" />
          : <Languages aria-hidden="true" className="h-3.5 w-3.5" />}
      </button>
    </span>
  );
}
