import { clsx } from "clsx";
import type { ReactNode } from "react";
import type { PluginAction } from "../../services/types";

type Props = {
  actions?: PluginAction[];
  onRunAction?: (action: PluginAction) => void;
  /** Shown at the end of the bar, e.g. a compact view's statistics. */
  trailing?: ReactNode;
};

function variantClass(variant: PluginAction["variant"]) {
  if (variant === "primary") {
    return "border-[var(--accent)] bg-[var(--accent)]/10 text-[var(--accent)]";
  }
  if (variant === "danger") {
    return "border-[var(--feedback-error-border-visible)] bg-[var(--feedback-error-background-subtle)] text-[var(--feedback-error-text-deep)]";
  }
  return "border-[var(--border)] text-[var(--text)]";
}

export function PluginActionBar({ actions = [], onRunAction, trailing }: Props) {
  if (actions.length === 0 && !trailing) {
    return null;
  }
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-1.5 border-b border-[var(--border)] px-2 py-1.5">
      {actions.map((action) => (
        <button
          key={action.id}
          type="button"
          disabled={action.disabled || !onRunAction}
          title={action.tooltip || action.label}
          onClick={() => onRunAction?.(action)}
          className={clsx(
            "inline-flex h-7 max-w-full items-center justify-center rounded border px-2 text-xs font-medium transition hover:bg-[var(--surface-strong)] disabled:cursor-not-allowed disabled:opacity-60",
            variantClass(action.variant),
          )}
        >
          <span className="truncate">{action.label}</span>
        </button>
      ))}
      {trailing ? <div className="ml-auto min-w-0 truncate text-xs text-[var(--muted)]">{trailing}</div> : null}
    </div>
  );
}
