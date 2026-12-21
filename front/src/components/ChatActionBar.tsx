import { useEffect, useRef, useState } from "react";
import { ChevronDown, ClipboardList, Columns2, FileDown, History, LoaderCircle, Maximize2, Minimize2, Network, RotateCcw, Search, X, ZoomIn, ZoomOut } from "lucide-react";
import type { ChatComposerModelOption } from "./ChatComposer";
import { ChatSessionSelector, chatSessionTitle, type ChatSessionSelectorProps } from "./ChatSessionSelector";
import { cliTypeLabel } from "../utils/cliType";
import { toolbarButtonClass } from "./ToolbarButton";
import { CustomOptionSelect } from "./CustomOptionSelect";
import type {  DeepSeekProviderOption } from "../services/types";

type Props = {
  planMode: boolean;
  planDisabled?: boolean;
  onTogglePlanMode: () => void;
  clusterEnabled: boolean;
  clusterDisabled?: boolean;
  clusterDisabledReason?: string;
  clusterSaving?: boolean;
  onToggleClusterMode?: () => void;
  sessionSelector?: ChatSessionSelectorProps;
  embedded?: boolean;
  focused?: boolean;
  onToggleFocus?: () => void;
  /** Standalone (portrait) chat: hides the surrounding chrome. Leaving it is the floating button's job. */
  onEnterImmersive?: () => void;
  splitViewAvailable?: boolean;
  splitView?: boolean;
  onToggleSplitView?: () => void;
  inSessionSearchOpen?: boolean;
  onToggleInSessionSearch?: () => void;
  onOpenHistoryPanel: () => void;
  /** Downloads the whole conversation (questions and final answers) as a Markdown file. */
  onDownloadConversation?: () => void;
  downloadConversationDisabled?: boolean;
  conversationDownloading?: boolean;
  chatZoomPercent?: number;
  onChatZoomChange?: (percent: number) => void;
  onResetChatZoom?: () => void;
  mobileLayout?: boolean;
  modelDescription?: string;
  providerOptions?: DeepSeekProviderOption[];
  selectedProvider?: string;
  providerDescription?: string;
  providerDisabled?: boolean;
  onProviderChange?: (provider: string) => void;
  modelOptions?: ChatComposerModelOption[];
  selectedModel?: string;
  modelEditable?: boolean;
  modelDisabled?: boolean;
  onModelChange?: (model: string) => void;
  reasoningEffortOptions?: string[];
  selectedReasoningEffort?: string;
  reasoningEffortDisabled?: boolean;
  onReasoningEffortChange?: (effort: string) => void;
};

const groupClassName = "inline-flex shrink-0 items-center gap-1";
const mobileOptionControlClassName = "h-8 w-full rounded-md border border-[var(--border)] bg-[var(--workbench-panel-bg)] px-2 text-xs text-[var(--text)] disabled:opacity-60";
const iconButtonClassName = toolbarButtonClass("ghost", "icon", "h-8 w-8 rounded-md border-transparent bg-transparent");
const activePlanButtonClassName = "inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-[var(--accent-outline)] bg-[var(--workbench-active-bg)] px-2 text-xs font-medium text-[var(--accent)] transition-colors hover:bg-[var(--workbench-hover-bg)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--workbench-focus-ring)] disabled:opacity-60";
const activePlanIconButtonClassName = "inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-[var(--accent-outline)] bg-[var(--workbench-active-bg)] text-[var(--accent)] transition-colors hover:bg-[var(--workbench-hover-bg)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--workbench-focus-ring)] disabled:opacity-60";

type ChatZoomControlProps = {
  percent: number;
  onChange?: (percent: number) => void;
  onReset?: () => void;
  buttonClassName?: string;
};

function ChatZoomControl({ percent, onChange, onReset, buttonClassName = iconButtonClassName }: ChatZoomControlProps) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const closeOnPointerDown = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setOpen(false);
        buttonRef.current?.focus();
      }
    };
    document.addEventListener("pointerdown", closeOnPointerDown);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOnPointerDown);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [open]);
  const hasAdjustment = percent !== 100;
  return (
    <div ref={rootRef} className={`inline-flex h-8 shrink-0 items-center rounded-md transition-colors ${open ? "border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-elevated-bg)]" : ""}`}>
      <button
        ref={buttonRef}
        type="button"
        aria-label="调整聊天缩放"
        title="调整聊天缩放"
        aria-haspopup="true"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
        className={`${buttonClassName} ${open || hasAdjustment ? "text-[var(--accent)]" : ""}`}
      >
        <ZoomIn className="h-4 w-4" />
      </button>
      {open ? (
        <div role="group" aria-label="聊天缩放调节" className="flex min-w-[174px] items-center gap-2 px-2">
          <ZoomOut className="h-3.5 w-3.5 shrink-0 text-[var(--muted)]" aria-hidden="true" />
          <input
            type="range"
            min={75}
            max={125}
            step={5}
            value={percent}
            aria-label="聊天缩放比例"
            aria-valuetext={`${percent}%`}
            onChange={(event) => onChange?.(Number(event.target.value))}
            className="h-1.5 min-w-0 flex-1 cursor-pointer accent-[var(--accent)]"
          />
          <ZoomIn className="h-3.5 w-3.5 shrink-0 text-[var(--muted)]" aria-hidden="true" />
          <span className="min-w-9 text-right text-[11px] font-medium tabular-nums text-[var(--muted)]">{percent}%</span>
          <button
            type="button"
            aria-label="恢复聊天缩放"
            title="恢复聊天缩放"
            onClick={() => onReset?.()}
            disabled={!hasAdjustment}
            className={toolbarButtonClass("ghost", "icon", "h-6 w-6 rounded-md border-transparent bg-transparent")}
          >
            <RotateCcw className="h-3 w-3" />
          </button>
        </div>
      ) : null}
    </div>
  );
}


export function ChatActionBar({
  planMode,
  planDisabled = false,
  onTogglePlanMode,
  clusterEnabled,
  clusterDisabled = false,
  clusterDisabledReason,
  clusterSaving = false,
  onToggleClusterMode,
  sessionSelector,
  embedded = false,
  focused = false,
  onToggleFocus,
  onEnterImmersive,
  splitViewAvailable = false,
  splitView = false,
  onToggleSplitView,
  inSessionSearchOpen = false,
  onToggleInSessionSearch,
  onOpenHistoryPanel,
  onDownloadConversation,
  downloadConversationDisabled = false,
  conversationDownloading = false,
  chatZoomPercent = 100,
  onChatZoomChange,
  onResetChatZoom,
  mobileLayout = false,
  modelDescription,
  providerOptions = [],
  selectedProvider = "",
  providerDescription,
  providerDisabled = false,
  onProviderChange,
  modelOptions = [],
  selectedModel = "",
  modelEditable = false,
  modelDisabled = false,
  onModelChange,
  reasoningEffortOptions = [],
  selectedReasoningEffort = "",
  reasoningEffortDisabled = false,
  onReasoningEffortChange,
}: Props) {
  const [mobileOptionsOpen, setMobileOptionsOpen] = useState(false);
  const optionsRootRef = useRef<HTMLElement>(null);
  const optionsTriggerRef = useRef<HTMLButtonElement>(null);
  const optionsPanelRef = useRef<HTMLDivElement>(null);
  const clusterButtonLabel = clusterEnabled ? "关闭集群模式" : "开启集群模式";
  const clusterButtonTitle = clusterDisabledReason
    ? `${clusterButtonLabel}：${clusterDisabledReason}`
    : clusterButtonLabel;
  const clusterButton = onToggleClusterMode ? (
    <button
      type="button"
      aria-pressed={clusterEnabled}
      aria-label={clusterButtonLabel}
      title={clusterButtonTitle}
      onClick={onToggleClusterMode}
      disabled={clusterDisabled}
      className={clusterEnabled ? activePlanIconButtonClassName : iconButtonClassName}
    >
      {clusterSaving ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Network className="h-4 w-4" />}
    </button>
  ) : null;
  const downloadLabel = conversationDownloading ? "正在准备对话文件" : "下载对话";
  const downloadTitle = conversationDownloading ? "正在准备对话文件…" : "下载对话（提问与最终回答，Markdown）";
  const downloadIcon = conversationDownloading
    ? <LoaderCircle aria-hidden="true" className="h-4 w-4 animate-spin" />
    : <FileDown aria-hidden="true" className="h-4 w-4" />;
  function closeOptions() {
    setMobileOptionsOpen(false);
    optionsTriggerRef.current?.focus();
  }
  useEffect(() => {
    if (!mobileOptionsOpen || !mobileLayout) return;
    optionsPanelRef.current?.focus();
    const closeOnPointerDown = (event: PointerEvent) => {
      if (!optionsRootRef.current?.contains(event.target as Node)) setMobileOptionsOpen(false);
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !optionsPanelRef.current?.querySelector("dialog[open]")) {
        event.preventDefault();
        closeOptions();
      }
    };
    document.addEventListener("pointerdown", closeOnPointerDown);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOnPointerDown);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [mobileLayout, mobileOptionsOpen]);
  if (mobileLayout) {
    const chats = sessionSelector?.items || [];
    const chat = chats.find((item) => item.id === sessionSelector?.selectedId);
    const namedTitle = chat && chat.id !== "main"
      ? chatSessionTitle(chat, chats.some((other) => other.id !== chat.id && other.title === chat.title))
      : "";
    const tool = sessionSelector?.activeCliType || chat?.effectiveCliType;
    const selectedModelLabel = modelDescription || modelOptions.find((option) => option.value === selectedModel)?.label || selectedModel || "模型";
    const selectedProviderLabel = providerOptions.find((option) => option.id === selectedProvider)?.label || selectedProvider || "默认 Provider";
    const optionsSummary = [
      namedTitle,
      tool === "unknown" ? "未知工具" : cliTypeLabel(tool || "CLI"),
      providerOptions.length > 0 ? selectedProviderLabel : "",
      selectedModelLabel,
      selectedReasoningEffort,
    ].filter(Boolean).join(" · ");
    return (
      <section ref={optionsRootRef} className="relative z-10 h-10 shrink-0 border-b border-[var(--workbench-hairline)] bg-[var(--workbench-titlebar-bg)] px-2">
        <div data-testid="chat-action-bar" className="flex h-full min-w-0 items-center gap-1">
          <button
            ref={optionsTriggerRef}
            autoFocus={sessionSelector?.focusOnMount}
            type="button"
            aria-label="聊天选项"
            aria-haspopup="dialog"
            aria-expanded={mobileOptionsOpen}
            title={`聊天选项：${optionsSummary}`}
            onClick={() => setMobileOptionsOpen((value) => !value)}
            className="inline-flex h-8 min-w-0 flex-1 items-center gap-1 rounded-md px-1 text-left text-xs text-[var(--text)] hover:bg-[var(--workbench-hover-bg)]"
          >
            <span className="min-w-0 truncate">{optionsSummary}</span>
            {clusterEnabled ? <span className="shrink-0 text-[10px] text-[var(--accent)]">集群</span> : null}
            <ChevronDown className={`h-3.5 w-3.5 shrink-0 text-[var(--muted)] transition-transform ${mobileOptionsOpen ? "rotate-180" : ""}`} />
          </button>
          <button
            type="button"
            aria-label="计划模式"
            title="计划模式"
            aria-pressed={planMode}
            onClick={onTogglePlanMode}
            disabled={planDisabled}
            className={planMode ? activePlanIconButtonClassName : iconButtonClassName}
          ><ClipboardList className="h-4 w-4" /></button>
          {onToggleInSessionSearch ? (
            <button
              type="button"
              aria-label="会话内搜索"
              aria-pressed={inSessionSearchOpen}
              title="会话内搜索 (Ctrl+F) · 跨会话搜索 (Ctrl+K)"
              onClick={onToggleInSessionSearch}
              className={inSessionSearchOpen ? activePlanIconButtonClassName : iconButtonClassName}
            >
              <Search className="h-4 w-4" />
            </button>
          ) : null}
          <button type="button" aria-label="历史会话" title="历史会话" onClick={onOpenHistoryPanel} className={iconButtonClassName}><History className="h-4 w-4" /></button>
          {onChatZoomChange && onResetChatZoom ? <ChatZoomControl percent={chatZoomPercent} onChange={onChatZoomChange} onReset={onResetChatZoom} /> : null}
          {embedded && onToggleFocus ? (
            <button
              type="button"
              aria-label={focused ? "退出聚焦聊天" : "聚焦聊天"}
              title={focused ? "退出聚焦聊天" : "聚焦聊天"}
              onClick={onToggleFocus}
              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--workbench-hover-bg)]"
            >
              {focused ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />}
            </button>
          ) : null}
          {onEnterImmersive ? (
            <button type="button" aria-label="进入沉浸模式" title="进入沉浸模式" onClick={onEnterImmersive} className={iconButtonClassName}>
              <Maximize2 className="h-4 w-4" />
            </button>
          ) : null}
        </div>
        {mobileOptionsOpen ? (
          <div
            ref={optionsPanelRef}
            role="dialog"
            aria-label="聊天选项"
            tabIndex={-1}
            className="absolute left-2 right-2 top-10 z-50 max-h-[min(70dvh,24rem)] overflow-y-auto rounded-md border border-[var(--border)] bg-[var(--workbench-panel-bg)] p-2 shadow-[var(--shadow-card)]"
          >
            <div className="mb-2 flex items-center justify-between text-sm font-medium">
              聊天选项
              <button type="button" aria-label="关闭聊天选项" onClick={closeOptions} className={iconButtonClassName}><X className="h-4 w-4" /></button>
            </div>
            {sessionSelector && <ChatSessionSelector {...sessionSelector} inOptionsPanel />}
            {providerOptions.length > 1 ? (
              <label className="mb-2 block text-xs text-[var(--muted)]">
                Provider
                <select
                  aria-label="Provider"
                  value={selectedProvider}
                  disabled={providerDisabled || !onProviderChange}
                  onChange={(event) => onProviderChange?.(event.target.value)}
                  className="mt-1 h-8 w-full rounded-md border border-[var(--border)] bg-[var(--workbench-panel-bg)] px-2 text-xs text-[var(--text)]"
                >
                  {!selectedProvider ? <option value="">默认 Provider</option> : null}
                  {providerOptions.map((provider) => <option key={provider.id} value={provider.id}>{provider.label}</option>)}
                </select>
                {providerDescription ? <span className="mt-1 block text-[11px]">{providerDescription}</span> : null}
              </label>
            ) : providerOptions.length === 1 ? (
              <p className="mb-2 text-xs text-[var(--muted)]" aria-label="Provider">
                Provider：{providerOptions[0].label}
                {providerDescription ? <span className="ml-1">· {providerDescription}</span> : null}
              </p>
            ) : null}
            {modelDescription ? <p className="mb-2 text-xs text-[var(--muted)]">{modelDescription}</p> : null}
            {modelOptions.length > 0 || modelEditable ? (
              <div className="mb-2 block text-xs text-[var(--muted)]">
                模型
                <div className="mt-1 grid gap-1">
                  <CustomOptionSelect
                    label="模型"
                    value={selectedModel}
                    options={modelOptions.map((option) => ({ value: option.value, label: option.title || option.label }))}
                    disabled={modelDisabled || !onModelChange}
                    onCommit={(model) => onModelChange?.(model)}
                    selectClassName={mobileOptionControlClassName}
                    inputClassName={mobileOptionControlClassName}
                  />
                </div>
              </div>
            ) : null}
            {reasoningEffortOptions.length > 0 ? (
              <div className="mb-2 block text-xs text-[var(--muted)]">
                思考深度
                <div className="mt-1 grid gap-1">
                  <CustomOptionSelect
                    label="思考深度"
                    value={selectedReasoningEffort}
                    options={reasoningEffortOptions.map((effort) => ({ value: effort }))}
                    disabled={reasoningEffortDisabled || !onReasoningEffortChange}
                    onCommit={(effort) => onReasoningEffortChange?.(effort)}
                    selectClassName={mobileOptionControlClassName}
                    inputClassName={mobileOptionControlClassName}
                  />
                </div>
              </div>
            ) : null}
            {onDownloadConversation ? (
              <button
                type="button"
                title={downloadTitle}
                onClick={() => {
                  closeOptions();
                  onDownloadConversation();
                }}
                disabled={downloadConversationDisabled || conversationDownloading}
                className="mb-2 flex h-8 w-full items-center gap-2 rounded-md border border-[var(--border)] px-2 text-xs text-[var(--text)] hover:bg-[var(--workbench-hover-bg)] disabled:opacity-60"
              >
                {downloadIcon}
                {downloadLabel}
              </button>
            ) : null}
            {clusterButton}
          </div>
        ) : null}
      </section>
    );
  }
  return (
    <section className="chat-action-header border-b border-[var(--workbench-hairline)] bg-[var(--workbench-titlebar-bg)] px-2 py-1.5">
      <div
        data-testid="chat-action-bar"
        className="flex max-w-full gap-1.5 overflow-x-auto"
      >
        <div className={groupClassName} role="group" aria-label="聊天模式">
          <button
            type="button"
            aria-pressed={planMode}
            aria-label="计划模式"
            title="计划模式"
            onClick={onTogglePlanMode}
            disabled={planDisabled}
            className={planMode
              ? activePlanIconButtonClassName
              : iconButtonClassName}
          >
            <ClipboardList className="h-4 w-4" />
          </button>
          {clusterButton}
        </div>
        <div className={groupClassName} role="group" aria-label="Agent">
          {sessionSelector && <ChatSessionSelector {...sessionSelector} />}
          {onToggleInSessionSearch ? (
            <button
              type="button"
              aria-label="会话内搜索"
              aria-pressed={inSessionSearchOpen}
              title="会话内搜索 (Ctrl+F) · 跨会话搜索 (Ctrl+K)"
              onClick={onToggleInSessionSearch}
              className={inSessionSearchOpen ? activePlanIconButtonClassName : iconButtonClassName}
            >
              <Search className="h-4 w-4" />
            </button>
          ) : null}
          <button
            type="button"
            aria-label="历史会话"
            title="历史会话"
            onClick={onOpenHistoryPanel}
            className={iconButtonClassName}
          >
            <History className="h-4 w-4" />
          </button>
          {onDownloadConversation ? (
            <button
              type="button"
              aria-label={downloadLabel}
              title={downloadTitle}
              onClick={onDownloadConversation}
              disabled={downloadConversationDisabled || conversationDownloading}
              className={iconButtonClassName}
            >
              {downloadIcon}
            </button>
          ) : null}
          {onChatZoomChange && onResetChatZoom ? <ChatZoomControl percent={chatZoomPercent} onChange={onChatZoomChange} onReset={onResetChatZoom} /> : null}
          {embedded && onToggleFocus ? (
            <button
              type="button"
              aria-label={focused ? "退出聚焦聊天" : "聚焦聊天"}
              title={focused ? "退出聚焦聊天" : "聚焦聊天"}
              onClick={onToggleFocus}
              className={iconButtonClassName}
            >
              {focused ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />}
            </button>
          ) : null}
          {onEnterImmersive ? (
            <button type="button" aria-label="进入沉浸模式" title="进入沉浸模式" onClick={onEnterImmersive} className={iconButtonClassName}>
              <Maximize2 className="h-4 w-4" />
            </button>
          ) : null}
        </div>
        {splitViewAvailable && onToggleSplitView ? (
          <button
            type="button"
            aria-label={splitView ? "关闭聊天分栏" : "开启聊天分栏"}
            aria-pressed={splitView}
            title={splitView ? "关闭聊天分栏" : "开启聊天分栏"}
            onClick={onToggleSplitView}
            className={`${splitView ? activePlanButtonClassName : iconButtonClassName} ml-auto`}
          >
            <Columns2 className="h-4 w-4" />
          </button>
        ) : null}
      </div>
    </section>
  );
}
