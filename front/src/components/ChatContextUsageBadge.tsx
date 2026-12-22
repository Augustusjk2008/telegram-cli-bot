import { ChevronsDownUp } from "lucide-react";
import type { ChatMessageContextUsage } from "../services/types";
import { mapEstimatedCost } from "../utils/contextUsage";
import { TouchHint } from "./TouchHint";

function normalizedCompactionCount(count?: number) {
  const value = Math.floor(Number(count || 0));
  return Number.isFinite(value) && value > 0 ? value : 0;
}

function formatCompactionCount(count?: number) {
  const value = normalizedCompactionCount(count);
  if (value <= 0) {
    return "";
  }
  if (value === 1) {
    return "compacted once";
  }
  if (value === 2) {
    return "compacted twice";
  }
  return `compacted ${value} times`;
}

function normalizedEndlessContinueCount(count?: number) {
  const value = Math.floor(Number(count || 0));
  return Number.isFinite(value) && value > 0 ? value : 0;
}

function formatTokenNumber(value?: number) {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    return "";
  }
  return Math.max(0, Math.floor(value)).toLocaleString("en-US");
}

function formatTokenUsage(value?: ChatMessageContextUsage["currentUsage"]) {
  if (!value) {
    return "";
  }
  const parts = [
    typeof value.inputTokens === "number" ? `input ${formatTokenNumber(value.inputTokens)}` : "",
    typeof value.outputTokens === "number" ? `output ${formatTokenNumber(value.outputTokens)}` : "",
    typeof value.thinkingTokens === "number" ? `thinking ${formatTokenNumber(value.thinkingTokens)}` : "",
    typeof value.cacheReadTokens === "number" ? `cache ${formatTokenNumber(value.cacheReadTokens)}` : "",
    typeof value.totalTokens === "number" ? `total ${formatTokenNumber(value.totalTokens)}` : "",
  ].filter(Boolean);
  return parts.join(", ");
}

function clampPercent(value: number) {
  if (!Number.isFinite(value)) {
    return 0;
  }
  return Math.max(0, Math.min(100, value));
}

function formatPercent(value: number) {
  const rounded = Math.round(clampPercent(value) * 10) / 10;
  return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(1);
}

export function contextLeftPercent(contextUsage?: ChatMessageContextUsage) {
  if (!contextUsage) {
    return undefined;
  }
  if (typeof contextUsage.contextLeftPercent === "number") {
    return clampPercent(contextUsage.contextLeftPercent);
  }
  if (typeof contextUsage.contextUsedPercent === "number") {
    return clampPercent(100 - contextUsage.contextUsedPercent);
  }
  const contextUsed = typeof contextUsage.contextUsed === "number"
    ? contextUsage.contextUsed
    : contextUsage.usedTokens;
  if (
    typeof contextUsed === "number"
    && typeof contextUsage.contextWindow === "number"
    && contextUsage.contextWindow > 0
  ) {
    return clampPercent(100 - (contextUsed / contextUsage.contextWindow) * 100);
  }
  return undefined;
}

export function formatContextUsageDetails(
  contextUsage?: ChatMessageContextUsage,
  options: { endlessContinueCount?: number } = {},
) {
  const endlessContinueCount = normalizedEndlessContinueCount(options.endlessContinueCount);
  if (!contextUsage && endlessContinueCount <= 0) {
    return "";
  }
  const contextUsed = typeof contextUsage?.contextUsed === "number"
    ? contextUsage.contextUsed
    : contextUsage?.usedTokens;
  const leftPercent = contextLeftPercent(contextUsage);
  const cost = mapEstimatedCost(contextUsage?.estimatedCost);
  const model = contextUsage?.model || cost?.model;
  const rows = [
    typeof leftPercent === "number" ? `context left: ${formatPercent(leftPercent)}%` : "",
    typeof contextUsage?.contextWindow === "number" ? `context window: ${formatTokenNumber(contextUsage.contextWindow)}` : "",
    typeof contextUsed === "number" ? `context used: ${formatTokenNumber(contextUsed)}` : "",
    typeof contextUsage?.inputTokens === "number" ? `input: ${formatTokenNumber(contextUsage.inputTokens)}` : "",
    typeof contextUsage?.cacheReadTokens === "number" ? `cache read: ${formatTokenNumber(contextUsage.cacheReadTokens)}` : "",
    typeof contextUsage?.cacheWriteTokens === "number" ? `cache write: ${formatTokenNumber(contextUsage.cacheWriteTokens)}` : "",
    typeof contextUsage?.outputTokens === "number" ? `output: ${formatTokenNumber(contextUsage.outputTokens)}` : "",
    typeof contextUsage?.reasoningTokens === "number" ? `reasoning: ${formatTokenNumber(contextUsage.reasoningTokens)}` : "",
    typeof contextUsage?.totalTokens === "number" ? `total: ${formatTokenNumber(contextUsage.totalTokens)}` : "",
    contextUsage?.usedDisplay && contextUsage.windowDisplay ? `display: ${contextUsage.usedDisplay} / ${contextUsage.windowDisplay}` : "",
    contextUsage?.usageScope ? `usage scope: ${contextUsage.usageScope}` : "",
    contextUsage?.source ? `source: ${contextUsage.source}` : "",
    formatTokenUsage(contextUsage?.currentUsage) ? `current usage: ${formatTokenUsage(contextUsage.currentUsage)}` : "",
    formatTokenUsage(contextUsage?.turnUsage) ? `turn usage: ${formatTokenUsage(contextUsage.turnUsage)}` : "",
    model ? `model: ${model}` : "",
    contextUsage?.provider ? `provider: ${contextUsage.provider}` : "",
    contextUsage?.sessionId ? `session: ${contextUsage.sessionId}` : "",
    formatCompactionCount(contextUsage?.compactionCount),
    endlessContinueCount > 0 ? `endless Continue: ${endlessContinueCount}` : "",
  ].filter(Boolean);
  if (cost) {
    const amount = cost.total.toLocaleString("en-US", {
      useGrouping: false,
      maximumSignificantDigits: 15,
    });
    rows.push(`${cost.isPartial ? "estimated cost" : "cost"}: ${cost.currency} ${amount}`);
  }
  return rows.join("\n");
}

export function formatTextContextUsage(
  contextUsage?: ChatMessageContextUsage,
  options: { compact?: boolean; preferLeft?: boolean; endlessContinueCount?: number } = {},
) {
  const endlessContinueCount = normalizedEndlessContinueCount(options.endlessContinueCount);
  if (!contextUsage && endlessContinueCount <= 0) {
    return null;
  }
  const leftPercent = contextLeftPercent(contextUsage);
  const percent = typeof leftPercent === "number"
    ? options.compact ? `ctx ${formatPercent(leftPercent)}%` : `${formatPercent(leftPercent)}% left`
    : "";
  const cost = mapEstimatedCost(contextUsage?.estimatedCost);
  const costText = cost ? cost.isPartial ? "estimated cost" : "cost" : "";
  const statusText = (contextUsage?.statusText || "").replace(/\bcontext left\b/gi, "left");
  const endlessText = endlessContinueCount > 0 ? `Continue ×${endlessContinueCount}` : "";
  if (options.compact) {
    const baseText = percent || statusText || costText || endlessText;
    if (!baseText) {
      return null;
    }
    const details = formatContextUsageDetails(contextUsage, { endlessContinueCount });
    return {
      text: baseText,
      title: details || baseText,
      isLow: typeof leftPercent === "number" && leftPercent < 25,
    };
  }
  const usage = contextUsage?.usedDisplay && contextUsage.windowDisplay
    ? `${contextUsage.usedDisplay} / ${contextUsage.windowDisplay}`
    : "";
  const baseText = options.preferLeft
    ? [percent, usage].filter(Boolean).join(" · ") || statusText || costText || endlessText
    : statusText || [percent, usage].filter(Boolean).join(" · ") || costText || endlessText;
  if (!baseText) {
    return null;
  }
  const compactionText = formatCompactionCount(contextUsage?.compactionCount);
  const text = [baseText, compactionText ? `(${compactionText})` : ""].filter(Boolean).join(" ");
  if (!text) {
    return null;
  }
  const details = formatContextUsageDetails(contextUsage, { endlessContinueCount });
  const title = details || baseText;
  return {
    text,
    title,
    isLow: typeof leftPercent === "number" && leftPercent < 25,
  };
}

const RING_RADIUS = 6;
const RING_LENGTH = 2 * Math.PI * RING_RADIUS;

/** The part of the context that is left; it runs out clockwise from the top. */
function ContextRing({ leftPercent }: { leftPercent: number }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="2.5" className="h-3.5 w-3.5 shrink-0">
      <circle cx="8" cy="8" r={RING_RADIUS} opacity="0.25" />
      <circle
        cx="8"
        cy="8"
        r={RING_RADIUS}
        transform="matrix(0 -1 -1 0 16 16)"
        strokeDasharray={RING_LENGTH}
        strokeDashoffset={RING_LENGTH * (1 - leftPercent / 100)}
        className="motion-safe:transition-[stroke-dashoffset] motion-safe:duration-500"
      />
    </svg>
  );
}

type Props = {
  contextUsage?: ChatMessageContextUsage;
  endlessContinueCount?: number;
  className?: string;
  compact?: boolean;
  testId?: string;
  preferLeft?: boolean;
};

/** The context that is left, as a ring; what the CLI reports instead of a share stays text. */
export function ChatContextUsageBadge({ contextUsage, endlessContinueCount, className = "", compact = false, testId, preferLeft = false }: Props) {
  const textContext = formatTextContextUsage(contextUsage, { compact, preferLeft, endlessContinueCount });
  if (!textContext) {
    return null;
  }
  const leftPercent = contextLeftPercent(contextUsage);
  const hasRing = typeof leftPercent === "number";
  const compactionCount = compact || hasRing ? normalizedCompactionCount(contextUsage?.compactionCount) : 0;
  const shapeClassName = `inline-flex min-w-0 items-center rounded-md border ${hasRing ? "p-1" : "px-1.5 py-0.5"}`;
  const baseClassName = textContext.isLow
    ? `${shapeClassName} border-[var(--feedback-error-border-light)] bg-[var(--feedback-error-background-subtle)]`
    : `${shapeClassName} border-[var(--workbench-hairline)] bg-[var(--workbench-panel-elevated-bg)]`;
  const textClassName = textContext.isLow ? "font-medium text-[var(--feedback-error-text-strong)]" : "text-[var(--muted)]";
  const content = hasRing
    ? <ContextRing leftPercent={leftPercent} />
    : compactionCount > 0 ? <span className="min-w-0 truncate">{textContext.text}</span> : textContext.text;
  return (
    <TouchHint content={textContext.title}>
      <button
        type="button"
        aria-label={`View context details: ${textContext.text}`}
        data-testid={testId}
        className={[baseClassName, className, "cursor-help text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--workbench-focus-ring)]"].filter(Boolean).join(" ")}
      >
        {/* Buttons outside the workbench reset their own font size. */}
        <span className={["inline-flex min-w-0 items-center", compact ? "text-[11px]" : "", textClassName].filter(Boolean).join(" ")}>
          {content}
          {compactionCount > 0 ? (
            <span
              aria-label={formatCompactionCount(compactionCount)}
              className="ml-1 inline-flex shrink-0 items-center gap-0.5 border-l border-current/20 pl-1 text-[11px] leading-none"
              data-testid={testId ? `${testId}-compaction` : undefined}
            >
              <ChevronsDownUp aria-hidden="true" className="h-3 w-3" />
              <span aria-hidden="true">×{compactionCount}</span>
            </span>
          ) : null}
        </span>
      </button>
    </TouchHint>
  );
}
