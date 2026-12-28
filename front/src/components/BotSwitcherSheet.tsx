import { workspaceLabel } from "../services/remoteWorkspace";
import { BotSummary } from "../services/types";
import { clsx } from "clsx";
import { ClipboardCheck, Settings2, ShieldCheck, X } from "lucide-react";
import { BotActivitySummary } from "./BotActivitySummary";
import { BotSwitcherCounts } from "./BotSwitcherCounts";
import { RemoteWorkspaceStatusPill } from "./RemoteWorkspaceStatusPill";
import { StatusPill } from "./StatusPill";
import { getBotRuntimeLabel } from "./botRuntimeLabel";
import { getBotIdentityTextStyle } from "../utils/botVisual";

import { botDisplayName } from "../utils/botDisplayName";
type Props = {
  bots: BotSummary[];
  allBots: BotSummary[];
  currentAlias: string | null;
  onSelect: (alias: string) => boolean | Promise<boolean>;
  onManage: () => void;
  showManageButton?: boolean;
  showInviteManager?: boolean;
  inviteManagerActive?: boolean;
  onOpenInviteManager?: () => void;
  /** Missing without the right to run evaluations. */
  onOpenBenchmark?: () => void;
  onClose: () => void;
};

export function BotSwitcherSheet({
  bots,
  allBots,
  currentAlias,
  onSelect,
  onManage,
  showManageButton = true,
  showInviteManager = false,
  inviteManagerActive = false,
  onOpenInviteManager,
  onOpenBenchmark,
  onClose,
}: Props) {
  const actions = [showManageButton, showInviteManager, onOpenBenchmark].filter(Boolean).length;
  return (
    <div className="fixed inset-0 z-50 flex flex-col justify-end">
      <div className="absolute inset-0 bg-[var(--overlay-backdrop-40)]" onClick={onClose} />
      <div
        role="dialog"
        aria-modal="true"
        aria-label="智能体切换"
        data-testid="mobile-bot-switcher-sheet"
        className="relative flex max-h-[82dvh] flex-col rounded-t-xl bg-[var(--bg)] shadow-lg animate-in slide-in-from-bottom-full duration-200"
      >
        <div className="flex min-h-12 items-center justify-between border-b border-[var(--border)] px-3 py-1.5">
          <div className="flex min-w-0 flex-wrap items-baseline gap-x-2 gap-y-0.5">
            <h2 className="text-base font-semibold">智能体切换</h2>
            <BotSwitcherCounts bots={allBots} />
          </div>
          <button
            type="button"
            aria-label="关闭智能体切换"
            onClick={onClose}
            className="-mr-1 flex h-10 w-10 shrink-0 items-center justify-center rounded-lg hover:bg-[var(--surface-strong)]"
          >
            <X className="h-5 w-5" />
          </button>
        </div>
        {actions ? (
          <div
            className={clsx(
              "grid gap-2 border-b border-[var(--border)] px-3 py-2",
              ["grid-cols-1", "grid-cols-2", "grid-cols-3"][actions - 1],
            )}
          >
            {showManageButton ? (
              <button
                type="button"
                onClick={onManage}
                className="flex min-h-10 min-w-0 items-center justify-center gap-2 rounded-lg border border-[var(--border)] px-3 text-sm font-medium hover:bg-[var(--surface-strong)]"
              >
                <Settings2 className="h-4 w-4 shrink-0" />
                <span className="truncate">智能体管理</span>
              </button>
            ) : null}
            {showInviteManager ? (
              <button
                type="button"
                onClick={() => {
                  onOpenInviteManager?.();
                  onClose();
                }}
                className={clsx(
                  "flex min-h-10 min-w-0 items-center justify-center gap-2 rounded-lg border px-3 text-sm font-medium",
                  inviteManagerActive
                    ? "border-transparent tcb-selected-accent"
                    : "border-[var(--border)] hover:bg-[var(--surface-strong)]",
                )}
              >
                <ShieldCheck className="h-4 w-4 shrink-0" />
                <span className="truncate">管理中心</span>
              </button>
            ) : null}
            {onOpenBenchmark ? (
              <button
                type="button"
                onClick={onOpenBenchmark}
                className="flex min-h-10 min-w-0 items-center justify-center gap-2 rounded-lg border border-[var(--border)] px-3 text-sm font-medium hover:bg-[var(--surface-strong)]"
              >
                <ClipboardCheck className="h-4 w-4 shrink-0" />
                <span className="truncate">模型评测</span>
              </button>
            ) : null}
          </div>
        ) : null}
        <div className="space-y-1.5 overflow-y-auto overscroll-contain px-3 py-2 pb-[calc(env(safe-area-inset-bottom)+0.5rem)]">
          {bots.length === 0 ? (
            <div className="py-8 text-center text-sm text-[var(--muted)]">暂无可用智能体</div>
          ) : null}
          {bots.map((bot) => {
            const isOffline = bot.serviceStatus === "offline" || bot.status === "offline";
            const noAccess = bot.canOperate === false;
            return (
              <button
                key={bot.alias}
                disabled={isOffline}
                onClick={async () => {
                  if (isOffline) {
                    return;
                  }
                  const shouldClose = await onSelect(bot.alias);
                  if (shouldClose !== false) {
                    onClose();
                  }
                }}
                className={clsx(
                  "relative min-h-16 w-full overflow-hidden rounded-lg border py-2.5 pl-4 pr-3 text-left transition active:scale-[0.99]",
                  isOffline
                    ? "cursor-not-allowed border-[var(--feedback-error-border-light)] bg-[var(--feedback-error-background-subtle-alpha80)] opacity-95"
                    : currentAlias === bot.alias
                      ? "tcb-soft-selected"
                      : "border-[var(--border)] hover:bg-[var(--surface-strong)]",
                  noAccess
                    ? "border-[var(--access-restricted-border)] bg-[var(--access-restricted-background-soft)] text-[var(--access-restricted-text-highest)] shadow-inner grayscale saturate-0 contrast-125 blur-[0.2px]"
                    : "",
                )}
              >
                <div className="flex min-w-0 items-center justify-between gap-2">
                  <span className="flex min-w-0 flex-1 items-center gap-1.5 overflow-hidden">
                    <span className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5 overflow-hidden">
                      <span className="min-w-0 truncate text-sm font-semibold text-[var(--text)]" title={bot.displayName ? bot.alias : undefined}>{botDisplayName(bot)}</span>
                      {bot.isMain || bot.alias === "main" ? (
                        <span className="shrink-0 rounded border border-[var(--border)] px-1.5 py-0.5 text-[10px] leading-none text-[var(--muted)]">
                          主
                        </span>
                      ) : null}
                      {bot.remoteWorkspace ? (
                        <RemoteWorkspaceStatusPill status={bot.remoteWorkspaceStatus || "connected"} />
                      ) : null}
                      {currentAlias === bot.alias ? (
                        <span className="shrink-0 rounded border border-transparent px-1.5 py-0.5 text-[10px] leading-none tcb-selected-accent">
                          当前
                        </span>
                      ) : null}
                      {noAccess ? (
                        <span className="shrink-0 rounded border border-[var(--access-restricted-border)] bg-[var(--access-badge-background)] px-1.5 py-0.5 text-[10px] font-semibold leading-none text-[var(--access-restricted-text-emphasis)]">
                          无权限 · 只读
                        </span>
                      ) : null}
                    </span>
                  </span>
                  <span className="flex shrink-0 items-center gap-1">
                    {bot.status === "unread" ? <StatusPill status="unread" className="px-1.5 text-[10px] leading-4" /> : null}
                    <StatusPill status={isOffline ? "offline" : "online"} className="px-1.5 text-[10px] leading-4" />
                  </span>
                </div>
                <div className="mt-1 flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs text-[var(--muted)]">
                  <span
                    className={clsx(
                      "shrink-0 font-medium",
                      currentAlias === bot.alias ? "text-[var(--text)]" : "text-[var(--muted)]",
                    )}
                    title={getBotRuntimeLabel(bot)}
                    style={getBotIdentityTextStyle(bot.cliType)}
                  >
                    {getBotRuntimeLabel(bot)}
                  </span>
                  <span aria-hidden="true" className="shrink-0 text-[var(--border)]">·</span>
                  <span
                    className="min-w-0 flex-1 truncate"
                    title={workspaceLabel(bot)}
                  >
                    {workspaceLabel(bot) || "未设置"}
                  </span>
                  {!isOffline ? <BotActivitySummary bot={bot} className={bot.activityStatus === "busy" ? "basis-full" : "min-h-0"} showLatestAnswerTime /> : null}
                </div>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}
