import { clsx } from "clsx";
import { ArrowLeft, ArrowRight, ChevronDown, ChevronRight, Columns2, Code2, Eye, Maximize2, Minimize2, MousePointer2, X } from "lucide-react";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore, type HTMLAttributes, type SyntheticEvent } from "react";
import { createPortal } from "react-dom";
import { FileEditorSurface } from "../components/FileEditorSurface";
import { FilePreviewPane } from "../components/FilePreviewPane";
import { GitDiffViewer } from "../components/GitDiffViewer";
import { PluginViewSurface } from "../components/plugin-renderers/PluginViewSurface";
import { SettingsSwitch } from "../components/SettingsSection";
import type {
  CodeNavigationIntent,
  CodeNavigationIntentKind,
  CodePosition,
  HostEffect,
  InlineCompletionConfig,
  PluginOpenTarget,
  RemoteWorkspace,
} from "../services/types";
import type { WebBotClient } from "../services/webBotClient";
import type { Feed } from "../utils/feed";
import { inferFileEditorLanguageId } from "../utils/fileEditorLanguage";
import type { FileEditorLanguageFeatureQuery } from "../utils/fileEditorLanguageFeatures";
import { pruneFileEditorDocuments } from "../utils/fileEditorSession";
import { isFilePreviewFullyLoaded, isFilePreviewTooLarge } from "../utils/filePreview";
import { DocumentSymbolIcon, documentSymbolKindLabel } from "./documentSymbolKinds";
import type { FollowedPlace } from "./follow/followPlayer";
import { findDocumentSymbolPath, useDocumentSymbols } from "./useDocumentSymbols";
import type { EditorRevealLocation, EditorTab } from "./workbenchTypes";

/** The agent of the chat, for a pane that can go along with it. */
export type EditorFollow = {
  name: string;
  /** This pane goes along. */
  on: boolean;
  /** The agent is at work right now. */
  live: boolean;
  /** Where it was last. The active tab shows that file. */
  place: FollowedPlace | null;
  /** The active tab is none of the user's own and goes when the agent leaves the file. */
  standIn: boolean;
  /** What the agent does while it works at no file. */
  doing: Feed<string>;
  onStart: () => void;
  /** The user goes on with the file, or simply without the agent. */
  onTakeOver: () => void;
  /** The user looks around in the file, or only points at something. */
  onLook: (pointing?: boolean) => void;
};

type Props = {
  sessionKey?: object;
  viewId?: string;
  active?: boolean;
  documentPaths?: readonly string[];
  onOpenToRight?: (path: string) => void;
  onCloseGroup?: () => void;
  previewVisible?: boolean;
  onQuoteDiff?: (quote: string) => void;
  botAlias: string;
  remotePlatform?: RemoteWorkspace["platform"];
  client: WebBotClient;
  tabs: EditorTab[];
  activeTab: EditorTab | null;
  activeTabPath: string;
  breakpointLines?: number[];
  currentLine?: number | null;
  editorReveal?: EditorRevealLocation | null;
  navigationCommand?: { kind: CodeNavigationIntentKind; requestId: string } | null;
  canNavigateBack?: boolean;
  canNavigateForward?: boolean;
  allowCodeJump?: boolean;
  canNavigateImplementation?: boolean;
  /** Whether a language server can serve the active document (hover, colours, symbols, references). */
  languageFeaturesEnabled?: boolean;
  /** Changes when language results should be refetched, e.g. once indexing finishes. */
  languageFeatureRefreshKey?: string;
  canUseInlineCompletion?: boolean;
  onToggleBreakpoint?: (line: number) => void;
  onResolveCodeNavigation?: (input: CodeNavigationIntent) => void;
  onNavigateBack?: () => void | Promise<void>;
  onNavigateForward?: () => void | Promise<void>;
  onActivateTab: (path: string) => void | Promise<void>;
  onCloseTab: (path: string) => boolean;
  onChangeActiveContent: (content: string) => void;
  onSaveActiveTab: () => void;
  onCloseAll: () => void;
  onCloseOthers: (path: string) => void;
  onCloseTabsToRight: (path: string) => void;
  onReopenLastClosed: () => void | Promise<void>;
  /** Recently closed files offered by the empty state, newest first. */
  recentlyClosedPaths?: string[];
  onReopenClosed?: (path: string) => void;
  onQuickOpen?: () => void;
  onOpenSearch?: () => void;
  onRevealInTree: (path: string) => void | Promise<void>;
  onSwitchFileView?: (path: string, view: "preview" | "edit") => void | Promise<void>;
  onApplyHostEffects?: (effects: HostEffect[], pluginId?: string) => Promise<void> | void;
  onClosePluginTab?: (path: string) => void | Promise<void>;
  onReopenPluginView?: (target: PluginOpenTarget) => Promise<void> | void;
  onLoadFullPreview?: (path: string) => void | Promise<void>;
  onNotice?: (message: string) => void;
  focused: boolean;
  onToggleFocus: () => void;
  follow?: EditorFollow;
  /** Whether an empty editor follows the agent by itself. */
  autoFollow?: { on: boolean; onChange: (on: boolean) => void };
};

const CURSOR_BREADCRUMB_DELAY_MS = 120;

function pluginTargetLabel(target: PluginOpenTarget) {
  return target.title.trim() || "Mermaid 转 Visio";
}

function splitBreadcrumbPath(path: string) {
  return path.split(/[\\/]+/).map((part) => part.trim()).filter(Boolean);
}

export function buildEditorBreadcrumb(tab: EditorTab) {
  if (tab.kind === "plugin-view") {
    return tab.sourcePath
      ? [...splitBreadcrumbPath(tab.sourcePath), tab.basename]
      : ["插件", tab.basename];
  }
  if (tab.kind === "git-diff") {
    return splitBreadcrumbPath(tab.sourcePath || tab.path);
  }
  if (tab.kind === "external-source") {
    return ["外部依赖 · 只读", ...splitBreadcrumbPath(tab.displayPath || tab.basename)];
  }
  if (tab.kind === "file-preview") {
    return [...splitBreadcrumbPath(tab.sourcePath || tab.basename), "预览"];
  }
  return splitBreadcrumbPath(tab.path);
}

/** One row of the empty-editor card: a button when the workbench can run it, a plain hint otherwise. */
function EmptyStateAction({ label, shortcut, onRun }: { label: string; shortcut: string; onRun?: () => void }) {
  const content = (
    <>
      <span>{label}</span>
      <kbd className="orbit-kbd ml-auto">{shortcut}</kbd>
    </>
  );
  if (!onRun) {
    return <p className="editor-empty-action text-[13px]">{content}</p>;
  }
  return (
    <button type="button" onClick={onRun} className="editor-empty-action text-[13px]">
      {content}
    </button>
  );
}

/** What the followed agent does, next to the path of the file. */
function FollowActivity({ doing, note }: { doing: Feed<string>; note: string }) {
  const text = useSyncExternalStore(doing.subscribe, doing.read) || note;
  return <span data-testid="editor-follow-activity" title={text} className="editor-follow-activity">{text}</span>;
}

function PluginViewLoading() {
  const [elapsedSeconds, setElapsedSeconds] = useState(0);

  useEffect(() => {
    const timer = window.setInterval(() => {
      setElapsedSeconds((current) => current + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, []);

  return (
    <div className="space-y-2 text-center text-sm text-[var(--muted)]">
      <p>正在加载插件视图</p>
      {elapsedSeconds > 0 ? (
        <p>已等待 {elapsedSeconds} 秒，首次启动插件或目录较大时可能更久。</p>
      ) : null}
    </div>
  );
}

export function EditorPane({
  sessionKey,
  viewId,
  active = true,
  documentPaths,
  onOpenToRight,
  onCloseGroup,
  previewVisible = true,
  onQuoteDiff,
  botAlias,
  remotePlatform,
  client,
  tabs,
  activeTab,
  activeTabPath,
  breakpointLines = [],
  currentLine = null,
  editorReveal = null,
  navigationCommand = null,
  canNavigateBack = false,
  canNavigateForward = false,
  allowCodeJump = true,
  canNavigateImplementation = true,
  languageFeaturesEnabled = false,
  languageFeatureRefreshKey = "",
  canUseInlineCompletion = false,
  onToggleBreakpoint,
  onResolveCodeNavigation,
  onNavigateBack,
  onNavigateForward,
  onActivateTab,
  onCloseTab,
  onChangeActiveContent,
  onSaveActiveTab,
  onCloseAll,
  onCloseOthers,
  onCloseTabsToRight,
  onReopenLastClosed,
  recentlyClosedPaths = [],
  onReopenClosed,
  onQuickOpen,
  onOpenSearch,
  onRevealInTree,
  onSwitchFileView,
  onApplyHostEffects,
  onClosePluginTab,
  onReopenPluginView,
  onLoadFullPreview,
  onNotice,
  focused,
  onToggleFocus,
  follow,
  autoFollow,
}: Props) {
  const [inlineCompletionConfig, setInlineCompletionConfig] = useState<InlineCompletionConfig | null>(null);
  const codeNavigationHoverRequestSeqRef = useRef(0);
  const languageFeatureRequestSeqRef = useRef(0);
  const [cursor, setCursor] = useState<{ path: string; position: CodePosition } | null>(null);
  const [symbolReveal, setSymbolReveal] = useState<EditorRevealLocation | null>(null);
  const symbolRevealSeqRef = useRef(0);
  const cursorTimerRef = useRef<number | null>(null);
  const pendingCursorRef = useRef<{ path: string; position: CodePosition } | null>(null);
  const activeTabRef = useRef(activeTab);
  activeTabRef.current = activeTab;

  useEffect(() => {
    if (sessionKey && documentPaths) pruneFileEditorDocuments(sessionKey, documentPaths);
  }, [sessionKey, documentPaths]);

  useEffect(() => {
    let cancelled = false;
    if (!canUseInlineCompletion) {
      setInlineCompletionConfig(null);
      return () => {
        cancelled = true;
      };
    }
    void client.getInlineCompletionRuntimeConfig(botAlias)
      .then((config) => {
        if (!cancelled) {
          setInlineCompletionConfig(config);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setInlineCompletionConfig(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [botAlias, canUseInlineCompletion, client]);

  const inlineCompletion = useMemo(() => {
    if (!activeTab || !canUseInlineCompletion || activeTab.kind !== "file" || !inlineCompletionConfig?.configured) {
      return undefined;
    }
    return {
      editorId: `workbench:${botAlias}:${activeTab.path}`,
      path: activeTab.path,
      languageId: inferFileEditorLanguageId(activeTab.path),
      lastModifiedNs: activeTab.lastModifiedNs,
      disabled: !active || activeTab.loading || activeTab.saving || Boolean(activeTab.readOnly),
      autoTriggerEnabled: inlineCompletionConfig.autoTriggerEnabled,
      manualTriggerEnabled: inlineCompletionConfig.manualTriggerEnabled,
      autoTriggerDelayMs: Math.max(700, inlineCompletionConfig.autoTriggerDelayMs),
      request: (input, signal) => client.requestInlineCompletion(botAlias, input, signal),
    };
  }, [active, activeTab, botAlias, canUseInlineCompletion, client, inlineCompletionConfig]);

  const codeNavigationHoverContextKey = useMemo(() => {
    if (!activeTab) {
      return null;
    }
    return {
      botAlias,
      client,
      kind: activeTab.kind,
      path: activeTab.path,
      sourceId: activeTab.sourceId,
      displayPath: activeTab.displayPath,
      documentVersion: activeTab.documentVersion,
      content: activeTab.content,
    };
  }, [
    activeTab?.content,
    activeTab?.displayPath,
    activeTab?.documentVersion,
    activeTab?.kind,
    activeTab?.path,
    activeTab?.sourceId,
    botAlias,
    client,
  ]);

  const codeNavigationHover = useMemo(() => {
    if (
      !allowCodeJump
      || !onResolveCodeNavigation
      || !activeTab
      || (activeTab.kind !== "file" && activeTab.kind !== "external-source")
    ) {
      return undefined;
    }
    return {
      contextKey: codeNavigationHoverContextKey,
      request: async (input: CodeNavigationIntent, signal: AbortSignal) => {
        if (input.path !== activeTab.path) {
          return false;
        }
        const requestId = `code-navigation-hover-${Date.now()}-${++codeNavigationHoverRequestSeqRef.current}`;
        const result = await client.resolveCodeNavigation(botAlias, {
          kind: "definition",
          requestId,
          document: {
            ...(activeTab.kind === "external-source" && activeTab.sourceId
              ? { sourceId: activeTab.sourceId }
              : { path: activeTab.path }),
            languageId: inferFileEditorLanguageId(activeTab.displayPath || activeTab.path),
            version: Math.max(1, Math.trunc(activeTab.documentVersion || 1)),
            content: activeTab.content,
          },
          position: { line: input.line, column: input.column },
        }, signal);
        return !signal.aborted && result.items.some((item) => (
          (item.targetType === "workspace" && Boolean(item.path))
          || (item.targetType === "external" && Boolean(item.sourceId))
        ));
      },
    };
  }, [activeTab, allowCodeJump, botAlias, client, codeNavigationHoverContextKey, onResolveCodeNavigation]);

  const canUseLanguageFeatures = Boolean(
    languageFeaturesEnabled
    && allowCodeJump
    && activeTab
    && (activeTab.kind === "file" || activeTab.kind === "external-source"),
  );
  const languageFeaturePath = canUseLanguageFeatures && activeTab ? activeTab.path : "";
  const languageFeatureReadOnly = Boolean(activeTab?.readOnly || activeTab?.kind === "external-source");
  const languageFeatures = useMemo(() => {
    if (!languageFeaturePath) {
      return undefined;
    }
    return {
      hover: true,
      semanticTokens: true,
      diagnostics: !languageFeatureReadOnly,
      completion: !languageFeatureReadOnly,
      refreshKey: languageFeatureRefreshKey,
      // The editor only calls this once the tab state holds the text it measured positions against.
      request: async (query: FileEditorLanguageFeatureQuery, signal: AbortSignal) => {
        const tab = activeTabRef.current;
        if (!tab || tab.path !== languageFeaturePath || signal.aborted) {
          return null;
        }
        return client.queryCodeIntelligence(botAlias, {
          ...query,
          requestId: `code-intelligence-${query.kind}-${Date.now()}-${++languageFeatureRequestSeqRef.current}`,
          document: {
            ...(tab.kind === "external-source" && tab.sourceId ? { sourceId: tab.sourceId } : { path: tab.path }),
            languageId: inferFileEditorLanguageId(tab.displayPath || tab.path),
            version: Math.max(1, Math.trunc(tab.documentVersion || 1)),
            content: tab.content,
          },
        }, signal);
      },
    };
  }, [botAlias, client, languageFeaturePath, languageFeatureReadOnly, languageFeatureRefreshKey]);

  const documentSymbols = useDocumentSymbols(
    client,
    botAlias,
    activeTab,
    canUseLanguageFeatures,
    languageFeatureRefreshKey,
  );
  const symbolPath = useMemo(
    () => findDocumentSymbolPath(
      documentSymbols.symbols,
      cursor && activeTab && cursor.path === activeTab.path ? cursor.position : null,
    ),
    [activeTab?.path, cursor, documentSymbols.symbols],
  );

  // A reveal requested by the workbench supersedes an earlier breadcrumb jump.
  useEffect(() => {
    setSymbolReveal(null);
  }, [editorReveal?.requestId, activeTabPath]);

  useEffect(() => () => {
    if (cursorTimerRef.current !== null) window.clearTimeout(cursorTimerRef.current);
  }, []);

  // The breadcrumb follows the cursor a moment behind, so typing does not re-render the pane per keystroke.
  function handleCursorChange(position: CodePosition) {
    pendingCursorRef.current = { path: activeTabRef.current?.path || "", position };
    if (cursorTimerRef.current !== null) return;
    cursorTimerRef.current = window.setTimeout(() => {
      cursorTimerRef.current = null;
      const next = pendingCursorRef.current;
      if (!next) return;
      setCursor((current) => (
        current
        && current.path === next.path
        && current.position.line === next.position.line
        && current.position.column === next.position.column
          ? current
          : next
      ));
    }, CURSOR_BREADCRUMB_DELAY_MS);
  }

  const [menuPath, setMenuPath] = useState("");
  const [menuPosition, setMenuPosition] = useState({ x: 0, y: 0 });
  const tabMenuRef = useRef<HTMLDivElement | null>(null);
  const tabMenuTriggerRef = useRef<HTMLElement | null>(null);
  const [pluginMenuOpen, setPluginMenuOpen] = useState(false);

  // A right-click opens the menu at the pointer; the keyboard opens it under the tab.
  function openTabMenu(path: string, anchor: HTMLElement, pointer?: { x: number; y: number }) {
    tabMenuTriggerRef.current = anchor.querySelector<HTMLElement>('[role="tab"]') || anchor;
    if (pointer) {
      setMenuPosition(pointer);
      setMenuPath(path);
      return;
    }
    const bounds = anchor.getBoundingClientRect();
    setMenuPosition({ x: bounds.left, y: bounds.bottom + 4 });
    setMenuPath((current) => current === path ? "" : path);
  }

  useLayoutEffect(() => {
    if (!menuPath || !tabMenuRef.current) return;
    const bounds = tabMenuRef.current.getBoundingClientRect();
    const x = Math.max(8, Math.min(menuPosition.x, window.innerWidth - bounds.width - 8));
    const y = Math.max(8, Math.min(menuPosition.y, window.innerHeight - bounds.height - 8));
    if (x !== menuPosition.x || y !== menuPosition.y) setMenuPosition({ x, y });
  }, [menuPath, menuPosition]);

  useEffect(() => {
    if (!menuPath) return;
    const closeOnPointerDown = (event: PointerEvent) => {
      const target = event.target as Node;
      if (!tabMenuRef.current?.contains(target) && !tabMenuTriggerRef.current?.contains(target)) setMenuPath("");
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      setMenuPath("");
      tabMenuTriggerRef.current?.focus();
    };
    document.addEventListener("pointerdown", closeOnPointerDown);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOnPointerDown);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [menuPath]);

  useEffect(() => {
    setPluginMenuOpen(false);
  }, [activeTabPath]);

  if (tabs.length === 0 || !activeTab) {
    return (
      <div
        data-testid="editor-empty-state"
        className="editor-empty-state relative flex h-full min-h-0 overflow-auto p-5 text-sm text-[var(--muted)]"
      >
        {focused ? (
          <button
            type="button"
            aria-label="退出聚焦编辑器"
            title="退出聚焦编辑器"
            onClick={onToggleFocus}
            className="absolute right-1 top-1 inline-flex h-7 w-7 items-center justify-center rounded text-[var(--muted)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--workbench-focus-ring)]"
          >
            <Minimize2 className="h-4 w-4" />
          </button>
        ) : null}
        {/* Auto margins centre the card and keep its top reachable when the pane is shorter than the card. */}
        <div className="orbit-window-card editor-empty-card m-auto">
          <p className="px-2 text-[13px] font-semibold text-[var(--text)]">未打开文件</p>
          {remotePlatform ? (
            // The workbench disables both shortcuts in remote workspaces.
            <p className="px-2">快速打开文件和全文搜索在远程工作区中不可用</p>
          ) : (
            <div className="grid gap-0.5">
              <EmptyStateAction label="快速打开文件" shortcut="Ctrl+P" onRun={onQuickOpen} />
              <EmptyStateAction label="全文搜索" shortcut="Ctrl+Shift+F" onRun={onOpenSearch} />
            </div>
          )}
          {autoFollow ? (
            <label className="editor-empty-action editor-empty-follow text-[13px]">
              <span className="flex-1">跟随智能体</span>
              <SettingsSwitch checked={autoFollow.on} onChange={(event) => autoFollow.onChange(event.target.checked)} />
            </label>
          ) : null}
          {onReopenClosed && recentlyClosedPaths.length > 0 ? (
            <div className="grid gap-0.5 border-t border-[var(--hairline)] pt-2.5">
              <p className="px-2 text-[11px] font-medium text-[var(--muted)]">最近关闭</p>
              {recentlyClosedPaths.map((path) => {
                const parts = splitBreadcrumbPath(path);
                const name = parts[parts.length - 1] || path;
                const directory = parts.slice(0, -1).join("/");
                return (
                  <button
                    key={path}
                    type="button"
                    title={path}
                    aria-label={`重新打开 ${path}`}
                    onClick={() => onReopenClosed(path)}
                    className="editor-empty-action text-[13px]"
                  >
                    <span className="min-w-0 truncate text-[var(--text)]">{name}</span>
                    {directory ? <span className="min-w-0 flex-1 truncate text-xs text-[var(--muted)]">{directory}</span> : null}
                  </button>
                );
              })}
            </div>
          ) : null}
        </div>
      </div>
    );
  }

  const visibleStatusText = activeTab.statusText === "语言服务同步失败"
    ? ""
    : activeTab.statusText;
  const visibleError = activeTab.error === "文档缺少语言标识"
    ? ""
    : activeTab.error;

  const activePluginTargets = activeTab.kind === "file" ? activeTab.pluginTargets || [] : [];
  const hasPluginMenu = activePluginTargets.length > 1;
  const singlePluginTarget = activePluginTargets.length === 1 ? activePluginTargets[0] : null;
  const breadcrumbParts = buildEditorBreadcrumb(activeTab);
  const activePreviewPath = activeTab.kind === "file-preview" ? activeTab.sourcePath || "" : "";
  const activePreviewResult = activeTab.kind === "file-preview" ? activeTab.filePreview || null : null;
  const activeFileViewPath = activeTab.kind === "file-preview"
    ? activePreviewPath
    : activeTab.kind === "file"
      ? activeTab.path
      : "";
  const activeFileView = activeTab.kind === "file-preview"
    ? "preview"
    : activeTab.kind === "file"
      ? "edit"
      : null;
  const followed = follow?.on && follow.place ? { ...follow, place: follow.place } : null;
  // The scroller itself is only hit at its scrollbars, and takes the focus there.
  const handleFollowPress = (event: SyntheticEvent) => {
    if ((event.target as Element).classList.contains("cm-scroller")) followed?.onLook();
    else followed?.onTakeOver();
  };

  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden">
      <div className="editor-tab-strip flex h-[34px] shrink-0 items-stretch justify-between border-b border-[var(--border)] bg-[var(--workbench-panel-elevated-bg)]">
        <div role="tablist" aria-label="打开的编辑器" className="flex min-w-0 flex-1 items-stretch overflow-x-auto">
          {tabs.map((tab) => {
            const isActive = activeTabPath === tab.path;
            const isFollowed = isActive && followed !== null;
            const isStandIn = isFollowed && followed.standIn;
            const isFilePreview = tab.kind === "file-preview";
            const tabLabel = isFilePreview ? `${tab.basename} 预览` : tab.basename;
            const displayPath = isFilePreview ? tab.sourcePath || tab.basename : tab.displayPath || tab.path;
            return (
              <div
                key={isStandIn ? "followed" : tab.path}
                data-editor-tab-active={isActive ? "true" : "false"}
                onContextMenu={(event) => {
                  event.preventDefault();
                  if (!isStandIn) openTabMenu(tab.path, event.currentTarget, { x: event.clientX, y: event.clientY });
                }}
                className={clsx(
                  "editor-tab group relative flex h-full shrink-0 items-center gap-1 border-r border-[var(--border)] px-2",
                  isActive
                    ? "bg-[var(--editor-bg)]"
                    : "bg-transparent hover:bg-[var(--workbench-hover-bg)]",
                )}
              >
                <button
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  aria-label={tabLabel}
                  title={displayPath}
                  onClick={() => {
                    setMenuPath("");
                    if (!isFollowed) void onActivateTab(tab.path);
                  }}
                  onKeyDown={(event) => {
                    if (event.key === "ContextMenu" || (event.shiftKey && event.key === "F10")) {
                      event.preventDefault();
                      if (!isStandIn) openTabMenu(tab.path, event.currentTarget);
                    }
                  }}
                  className="inline-flex max-w-52 min-w-0 items-center gap-1.5 text-[13px] text-[var(--text)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[var(--workbench-focus-ring)]"
                >
                  {isFollowed ? (
                    <MousePointer2 aria-hidden="true" data-live={followed.live ? "true" : "false"} className="editor-follow-icon h-3.5 w-3.5 shrink-0" />
                  ) : null}
                  <span className={clsx("truncate", isStandIn && "italic")}>{tab.basename}</span>
                  {isFilePreview ? (
                    <span className="shrink-0 text-[10px] text-[var(--muted)]">预览</span>
                  ) : null}
                </button>
                {tab.kind === "external-source" ? (
                  <span className="max-w-44 truncate text-[10px] text-[var(--muted)]" aria-label="外部依赖 · 只读">
                    外部依赖 · 只读
                  </span>
                ) : null}
                {tab.dirty ? (
                  <span
                    data-testid={`editor-tab-dirty-dot-${tab.path}`}
                    className="h-2 w-2 rounded-full bg-[var(--accent)]"
                  />
                ) : null}
                <button
                  type="button"
                  aria-label={`关闭 ${isFilePreview ? tabLabel : tab.displayPath || tab.path}`}
                  onClick={() => {
                    if (onCloseTab(tab.path)) {
                      setMenuPath((current) => current === tab.path ? "" : current);
                    }
                  }}
                  className="editor-tab-close inline-flex h-5 w-5 items-center justify-center rounded text-xs text-[var(--muted)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--workbench-focus-ring)]"
                >
                  ×
                </button>
                {/* Portalled: the glass editor pane would otherwise be the containing block of this fixed menu. */}
                {menuPath === tab.path && typeof document !== "undefined" ? createPortal(
                  <div
                    ref={tabMenuRef}
                    role="menu"
                    aria-label="标签页菜单"
                    className="desktop-workbench-menu fixed z-40 max-h-[calc(100dvh-16px)] w-44 overflow-y-auto rounded-md border border-[var(--border)] bg-[var(--surface)] p-1 text-[var(--text)] shadow-[var(--shadow-card)]"
                    style={{ left: menuPosition.x, top: menuPosition.y }}
                    onContextMenu={(event) => {
                      // React events bubble through the portal to the tab, which would reopen the menu.
                      event.preventDefault();
                      event.stopPropagation();
                    }}
                  >
                    {tab.kind === "file" && onOpenToRight ? (
                      <button
                        type="button"
                        onClick={() => {
                          setMenuPath("");
                          onOpenToRight(tab.path);
                        }}
                        className="flex w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-[var(--surface-strong)]"
                      >
                        在右侧打开
                      </button>
                    ) : null}
                    <button
                      type="button"
                      onClick={() => {
                        onCloseTab(tab.path);
                        setMenuPath("");
                      }}
                      className="flex w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-[var(--surface-strong)]"
                    >
                      关闭
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        onCloseOthers(tab.path);
                        setMenuPath("");
                      }}
                      className="flex w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-[var(--surface-strong)]"
                    >
                      关闭其他标签页
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        onCloseTabsToRight(tab.path);
                        setMenuPath("");
                      }}
                      className="flex w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-[var(--surface-strong)]"
                    >
                      关闭右侧标签页
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        void onReopenLastClosed();
                        setMenuPath("");
                      }}
                      className="flex w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-[var(--surface-strong)]"
                    >
                      重新打开刚关闭的标签页
                    </button>
                    {tab.kind !== "external-source" ? (
                      <button
                        type="button"
                        onClick={() => {
                          void onRevealInTree(tab.sourcePath || tab.path);
                          setMenuPath("");
                        }}
                        className="flex w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-[var(--surface-strong)]"
                      >
                        在文件树中定位
                      </button>
                    ) : null}
                  </div>,
                  document.body,
                ) : null}
              </div>
            );
          })}
        </div>
        <div className="editor-group-actions relative flex shrink-0 items-center gap-1 px-1">
          {follow ? (
            <button
              type="button"
              aria-label={`跟随 ${follow.name}`}
              title={`跟随 ${follow.name}`}
              aria-pressed={follow.on}
              onClick={follow.on ? follow.onTakeOver : follow.onStart}
              className="editor-follow-toggle inline-flex h-7 w-7 items-center justify-center rounded text-[var(--muted)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--workbench-focus-ring)]"
            >
              <MousePointer2 className="h-4 w-4" />
            </button>
          ) : null}
          {activeTab.kind === "file" && onOpenToRight && !followed?.standIn ? (
            <button
              type="button"
              aria-label="在右侧打开"
              title="在右侧打开"
              onClick={() => onOpenToRight(activeTab.path)}
              className="inline-flex h-7 w-7 items-center justify-center rounded text-[var(--muted)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)]"
            >
              <Columns2 className="h-4 w-4" />
            </button>
          ) : null}
          {onCloseGroup ? (
            <button
              type="button"
              aria-label="关闭右侧分栏"
              title="关闭右侧分栏"
              onClick={onCloseGroup}
              className="inline-flex h-7 w-7 items-center justify-center rounded text-[var(--muted)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)]"
            >
              <X className="h-4 w-4" />
            </button>
          ) : null}
          <button
            type="button"
            aria-label="导航后退"
            title="导航后退 (Alt+Left)"
            disabled={!canNavigateBack || !onNavigateBack}
            onClick={() => void onNavigateBack?.()}
            className="inline-flex h-7 w-7 items-center justify-center rounded text-[var(--muted)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)] disabled:cursor-not-allowed disabled:opacity-35"
          >
            <ArrowLeft className="h-4 w-4" />
          </button>
          <button
            type="button"
            aria-label="导航前进"
            title="导航前进 (Alt+Right)"
            disabled={!canNavigateForward || !onNavigateForward}
            onClick={() => void onNavigateForward?.()}
            className="inline-flex h-7 w-7 items-center justify-center rounded text-[var(--muted)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)] disabled:cursor-not-allowed disabled:opacity-35"
          >
            <ArrowRight className="h-4 w-4" />
          </button>
          {tabs.length > 1 ? (
            <button
              type="button"
              aria-label="关闭全部标签页"
              title="关闭全部标签页"
              onClick={onCloseAll}
              className="inline-flex h-7 w-7 items-center justify-center rounded text-[var(--muted)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--workbench-focus-ring)]"
            >
              <X className="h-4 w-4" />
            </button>
          ) : null}
          {activeFileView && activeFileViewPath && onSwitchFileView ? (
            <button
              type="button"
              aria-label={activeFileView === "preview" ? "切换到编辑" : "切换到预览"}
              title={activeFileView === "preview" ? "切换到编辑" : "切换到预览"}
              onClick={() => void onSwitchFileView(
                activeFileViewPath,
                activeFileView === "preview" ? "edit" : "preview",
              )}
              className="inline-flex h-7 items-center gap-1 rounded border border-[var(--border)] px-2 text-[12px] text-[var(--text)] hover:bg-[var(--workbench-hover-bg)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--workbench-focus-ring)]"
            >
              {activeFileView === "preview" ? <Code2 className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
              {activeFileView === "preview" ? "编辑" : "预览"}
            </button>
          ) : null}
          {singlePluginTarget ? (
            <button
              type="button"
              onClick={() => {
                void onReopenPluginView?.(singlePluginTarget);
              }}
              disabled={!onReopenPluginView}
              className="inline-flex h-7 items-center rounded border border-[var(--accent-outline)] bg-[var(--surface)] px-2 text-[12px] text-[var(--text)] hover:bg-[var(--surface-strong)] disabled:cursor-not-allowed disabled:opacity-60"
            >
              {pluginTargetLabel(singlePluginTarget)}
            </button>
          ) : null}
          {hasPluginMenu ? (
            <div className="relative">
              <button
                type="button"
                aria-expanded={pluginMenuOpen}
                aria-haspopup="menu"
                aria-label="插件入口"
                onClick={() => {
                  setPluginMenuOpen((current) => !current);
                }}
                className="inline-flex h-7 items-center gap-1 rounded border border-[var(--accent-outline)] bg-[var(--surface)] px-2 text-[12px] text-[var(--text)] hover:bg-[var(--surface-strong)]"
              >
                插件入口
                <ChevronDown className="h-4 w-4" />
              </button>
              {pluginMenuOpen ? (
                <div
                  role="menu"
                  aria-label="插件入口"
                  className="absolute right-0 top-full z-20 mt-2 min-w-40 rounded-xl border border-[var(--border)] bg-[var(--surface)] p-1 shadow-[var(--shadow-card)]"
                >
                  {activePluginTargets.map((target) => (
                    <button
                      key={`${target.pluginId}:${target.viewId}:${target.title}`}
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setPluginMenuOpen(false);
                        void onReopenPluginView?.(target);
                      }}
                      className="flex w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-[var(--surface-strong)]"
                    >
                      {pluginTargetLabel(target)}
                    </button>
                  ))}
                </div>
              ) : null}
            </div>
          ) : null}
          <button
            type="button"
            aria-label={focused ? "退出聚焦编辑器" : "聚焦编辑器"}
            title={focused ? "退出聚焦编辑器" : "聚焦编辑器"}
            onClick={onToggleFocus}
            className="inline-flex h-7 w-7 items-center justify-center rounded text-[var(--muted)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--workbench-focus-ring)]"
          >
            {focused ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />}
          </button>
        </div>
      </div>

      <div className="editor-breadcrumb-bar flex h-[22px] shrink-0 items-center border-b border-[var(--border)] bg-[var(--editor-bg)] text-[11px]">
        <nav aria-label="文件路径" className="editor-breadcrumb flex h-full min-w-0 flex-1 items-center overflow-x-auto px-2">
          <ol className="flex min-w-max items-center whitespace-nowrap">
            {breadcrumbParts.map((part, index) => {
              const isCurrent = index === breadcrumbParts.length - 1;
              return (
                <li key={`${part}-${index}`} className="flex items-center">
                  {index > 0 ? (
                    <ChevronRight aria-hidden="true" className="mx-0.5 h-3 w-3 shrink-0 text-[var(--muted)]" />
                  ) : null}
                  <span
                    aria-current={isCurrent ? "page" : undefined}
                    className={isCurrent ? "text-[var(--editor-text)]" : "text-[var(--muted)]"}
                  >
                    {part}
                  </span>
                </li>
              );
            })}
            {symbolPath.map((symbol, index) => (
              <li key={`${symbol.kind}:${symbol.name}:${symbol.selectionRange.start.line}:${index}`} className="flex items-center">
                <ChevronRight aria-hidden="true" className="mx-0.5 h-3 w-3 shrink-0 text-[var(--muted)]" />
                <button
                  type="button"
                  data-testid="editor-breadcrumb-symbol"
                  title={`${documentSymbolKindLabel(symbol.kind)} ${symbol.name}${symbol.detail ? ` ${symbol.detail}` : ""}`}
                  onClick={() => {
                    setSymbolReveal({
                      path: activeTab.path,
                      line: symbol.selectionRange.start.line,
                      column: symbol.selectionRange.start.column,
                      requestId: `breadcrumb-symbol-${++symbolRevealSeqRef.current}`,
                    });
                  }}
                  className={clsx(
                    "inline-flex items-center gap-1 rounded px-0.5 text-[11px] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)] focus-visible:outline focus-visible:outline-1 focus-visible:outline-[var(--workbench-focus-ring)]",
                    index === symbolPath.length - 1 ? "text-[var(--editor-text)]" : "text-[var(--muted)]",
                  )}
                >
                  <DocumentSymbolIcon kind={symbol.kind} className="h-3 w-3" />
                  <span>{symbol.name}</span>
                </button>
              </li>
            ))}
          </ol>
        </nav>
        {followed ? <FollowActivity doing={followed.doing} note={followed.place.note} /> : null}
      </div>

      {activeTab.kind !== "file-preview" && visibleStatusText ? (
        <div className="border-b border-[var(--border)] px-4 py-2 text-sm text-[var(--muted)]">
          {visibleStatusText}
        </div>
      ) : null}
      {activeTab.kind !== "file-preview" && visibleError ? (
        <div role="alert" className="border-b border-[var(--status-danger-border)] bg-[var(--status-danger-bg)] px-4 py-2 text-sm text-[var(--status-danger)]">
          {visibleError}
        </div>
      ) : null}

      <div
        className="min-h-0 flex-1 overflow-hidden"
        {...(followed ? {
          // A finger that goes down may only want to scroll; its tap ends in a click.
          onPointerDownCapture: (event) => { if (event.pointerType !== "touch") handleFollowPress(event); },
          onClickCapture: handleFollowPress,
          onFocusCapture: handleFollowPress,
          onPointerMoveCapture: () => followed.onLook(true),
          onPointerUpCapture: () => followed.onLook(),
          onKeyDownCapture: () => followed.onLook(),
          onWheelCapture: () => followed.onLook(),
          onTouchMoveCapture: () => followed.onLook(),
        } satisfies HTMLAttributes<HTMLDivElement> : {})}
      >
        {activeTab.kind === "file-preview" ? (
          previewVisible ? <FilePreviewPane
            remotePlatform={remotePlatform}
            title={activePreviewPath || activeTab.basename}
            result={activePreviewResult}
            htmlPreview={activeTab.htmlPreview}
            loading={activeTab.loading}
            botAlias={botAlias}
            statusText={visibleStatusText}
            error={visibleError}
            onRetry={onSwitchFileView ? () => void onSwitchFileView(activePreviewPath, "preview") : undefined}
            onLoadFull={
              activePreviewPath
              && activePreviewResult
              && !isFilePreviewFullyLoaded(activePreviewResult)
              && !isFilePreviewTooLarge(activePreviewResult)
              && onLoadFullPreview
                ? () => void onLoadFullPreview(activePreviewPath)
                : undefined
            }
          /> : null
        ) : activeTab.kind === "git-diff" ? (
          <GitDiffViewer
            content={activeTab.content}
            source={activeTab.gitDiff}
            onQuote={onQuoteDiff}
            testId="desktop-git-diff-viewer"
            className="h-full min-h-0 p-3 text-xs leading-6"
            enableSideBySide
            defaultViewMode="split"
          />
        ) : activeTab.kind === "plugin-view" ? (
          <div data-testid="desktop-plugin-view" className="h-full min-h-0">
            {activeTab.pluginView ? (
              <PluginViewSurface
                botAlias={botAlias}
                client={client}
                view={activeTab.pluginView}
                inputPayload={activeTab.pluginInput || {}}
                onApplyHostEffects={onApplyHostEffects}
                onClosePluginSession={() => onClosePluginTab?.(activeTab.path)}
                onRefreshPluginSession={() => activeTab.pluginInput
                  ? onReopenPluginView?.({
                      pluginId: activeTab.pluginView?.pluginId || "",
                      viewId: activeTab.pluginView?.viewId || "",
                      title: activeTab.pluginView?.title || activeTab.basename,
                      input: activeTab.pluginInput,
                    })
                  : undefined}
                onReopenPluginView={onReopenPluginView}
                onNotice={onNotice}
              />
            ) : activeTab.loading ? (
              <div className="flex h-full items-center justify-center text-sm text-[var(--muted)]">
                <PluginViewLoading />
              </div>
            ) : null}
          </div>
        ) : (
          <FileEditorSurface
            sessionKey={sessionKey}
            viewId={viewId}
            active={active}
            documentPaths={documentPaths}
            path={activeTab.path}
            languagePath={activeTab.displayPath || activeTab.path}
            value={activeTab.content}
            loading={activeTab.loading}
            saving={activeTab.saving}
            dirty={activeTab.dirty}
            canSave={activeTab.dirty && !activeTab.missing && !activeTab.readOnly}
            readOnly={Boolean(activeTab.readOnly)}
            breakpointLines={breakpointLines}
            currentLine={currentLine}
            reveal={symbolReveal?.path === activeTab.path
              ? symbolReveal
              : editorReveal?.path === activeTab.path ? editorReveal : null}
            navigationCommand={navigationCommand}
            canNavigateImplementation={canNavigateImplementation}
            canFindReferences={canUseLanguageFeatures}
            statusText=""
            error=""
            hideHeader
            inlineCompletion={inlineCompletion}
            codeNavigationHover={codeNavigationHover}
            languageFeatures={languageFeatures}
            onToggleBreakpoint={onToggleBreakpoint}
            onResolveCodeNavigation={allowCodeJump ? onResolveCodeNavigation : undefined}
            follow={followed ? { name: followed.name, live: followed.live, text: followed.place.file.text, mark: followed.place.mark } : undefined}
            onCursorChange={handleCursorChange}
            onChange={onChangeActiveContent}
            onSave={onSaveActiveTab}
            onClose={() => {
              onCloseTab(activeTab.path);
            }}
          />
        )}
      </div>
    </div>
  );
}
