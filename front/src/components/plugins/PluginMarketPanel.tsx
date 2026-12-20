import { clsx } from "clsx";
import { ChevronDown, ExternalLink, RefreshCw, Search, Upload } from "lucide-react";
import { useEffect, useId, useRef, useState, type ComponentProps } from "react";
import {
  WebApiClientError,
  type PluginInstallOutcome,
  type PluginMarketCatalog,
  type PluginMarketInstallItem,
  type PluginMarketOperation,
  type PluginMarketOperationItem,
  type PluginMarketOperationStage,
  type PluginMarketPlugin,
  type PluginRuntimePermissions,
} from "../../services/types";
import type { WebBotClient } from "../../services/webBotClient";
import { formatFileSize } from "../../utils/fileSize";
import { formatTransferDetail } from "../../utils/transferProgress";
import { StateBadge } from "../StateBadge";
import { SurfacePanel } from "../SurfacePanel";
import { toolbarButtonClass } from "../ToolbarButton";
import { PluginIcon } from "./PluginIcon";

type Props = {
  client: WebBotClient;
  canOperate?: boolean;
  /** Called after a market operation finishes, so the installed list can reload. */
  onInstalledChange?: () => void;
  onUpdatesAvailableChange?: (count: number) => void;
  pollIntervalMs?: number;
};

type MarketFilter = "all" | "installed" | "updates";

const FILTERS: Array<{ value: MarketFilter; label: string }> = [
  { value: "all", label: "全部" },
  { value: "installed", label: "已安装" },
  { value: "updates", label: "可更新" },
];

const STAGE_LABELS: Record<PluginMarketOperationStage, string> = {
  queued: "排队中",
  downloading: "下载中",
  verifying: "校验中",
  dependencies: "安装依赖",
  activating: "启用中",
  done: "完成",
};

const ITEM_STATUS_LABELS: Record<PluginMarketOperationItem["status"], string> = {
  pending: "等待中",
  running: "进行中",
  succeeded: "成功",
  failed: "失败",
};

const ITEM_STATUS_TONES: Record<PluginMarketOperationItem["status"], ComponentProps<typeof StateBadge>["tone"]> = {
  pending: "neutral",
  running: "accent",
  succeeded: "success",
  failed: "danger",
};

const PERMISSION_LABELS: Array<[keyof PluginRuntimePermissions, string]> = [
  ["workspaceRead", "读取工作区"],
  ["workspaceList", "列出目录"],
  ["workspaceWrite", "写入工作区"],
  ["tempArtifacts", "生成临时文件"],
];

const SOURCE_LABELS: Record<string, string> = {
  bundled: "内置",
  local: "本地副本",
};

function errorText(error: unknown, fallback: string) {
  return error instanceof Error && error.message ? error.message : fallback;
}

function formatEpoch(seconds: number | null) {
  if (!seconds) {
    return "";
  }
  return new Date(seconds * 1000).toLocaleString("zh-CN", { hour12: false });
}

function formatPublishedAt(value: string) {
  return /^\d{4}-\d{2}-\d{2}/.test(value) ? value.slice(0, 10) : value;
}

function describeItemOutcome(item: PluginMarketOperationItem) {
  const name = item.name || item.pluginId;
  const outcome: PluginInstallOutcome = item.installOutcome || "installed";
  if (outcome === "upgraded") {
    return item.previousVersion ? `已更新 ${name} v${item.previousVersion} → v${item.version}` : `已更新 ${name} v${item.version}`;
  }
  if (outcome === "downgraded") {
    return item.previousVersion ? `已降级 ${name} v${item.previousVersion} → v${item.version}` : `已降级 ${name} 到 v${item.version}`;
  }
  if (outcome === "reinstalled") {
    return `已重新安装 ${name} v${item.version}`;
  }
  return `已安装 ${name} v${item.version}`;
}

function iconSource(plugin: PluginMarketPlugin) {
  return {
    id: plugin.id,
    name: plugin.name,
    iconUrl: plugin.iconUrl,
    views: [],
    fileHandlers: [{ id: plugin.id, label: plugin.name, extensions: plugin.fileExtensions, viewId: "" }],
  };
}

type PrimaryAction = {
  label: string;
  item: PluginMarketInstallItem | null;
  title?: string;
};

function resolvePrimaryAction(plugin: PluginMarketPlugin): PrimaryAction {
  const incompatible: PrimaryAction = {
    label: "不兼容",
    item: null,
    title: plugin.versions[0]?.incompatibleReason || "没有适用于当前主机的版本",
  };
  const installed = plugin.installed;
  if (!installed) {
    return plugin.latestVersion ? { label: "安装", item: { pluginId: plugin.id, version: plugin.latestVersion } } : incompatible;
  }
  if (plugin.updateAvailable && plugin.latestVersion) {
    return {
      label: `更新到 v${plugin.latestVersion}`,
      item: { pluginId: plugin.id, version: plugin.latestVersion },
      title: installed.source === "local" ? "当前为本地副本，更新会覆盖它" : undefined,
    };
  }
  if (installed.dependenciesStale) {
    return {
      label: "修复依赖",
      item: { pluginId: plugin.id, version: installed.version },
      title: "主机 Python 或平台已变化，重新安装当前版本以修复依赖",
    };
  }
  if (!plugin.latestVersion) {
    return incompatible;
  }
  return { label: "已是最新", item: null };
}

function matchesQuery(plugin: PluginMarketPlugin, query: string) {
  if (!query) {
    return true;
  }
  return [plugin.name, plugin.id, plugin.summary, ...plugin.fileExtensions]
    .some((value) => value.toLowerCase().includes(query));
}

function matchesFilter(plugin: PluginMarketPlugin, filter: MarketFilter) {
  if (filter === "installed") {
    return plugin.installed !== null;
  }
  if (filter === "updates") {
    return plugin.updateAvailable;
  }
  return true;
}

export function PluginMarketPanel({
  client,
  canOperate = true,
  onInstalledChange,
  onUpdatesAvailableChange,
  pollIntervalMs = 1000,
}: Props) {
  const [catalog, setCatalog] = useState<PluginMarketCatalog | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<MarketFilter>("all");
  const [expandedIds, setExpandedIds] = useState<string[]>([]);
  const [operation, setOperation] = useState<PluginMarketOperation | null>(null);
  const [starting, setStarting] = useState(false);
  const [actionError, setActionError] = useState("");
  const [pollError, setPollError] = useState("");
  const [pollAttempt, setPollAttempt] = useState(0);
  const requestIdRef = useRef(0);
  const finishedOperationIdsRef = useRef(new Set<string>());
  const trackedOperationIdRef = useRef("");
  const uploadInputRef = useRef<HTMLInputElement>(null);
  const onInstalledChangeRef = useRef(onInstalledChange);
  const onUpdatesAvailableChangeRef = useRef(onUpdatesAvailableChange);
  onInstalledChangeRef.current = onInstalledChange;
  onUpdatesAvailableChangeRef.current = onUpdatesAvailableChange;
  const idPrefix = useId();

  function loadCatalog(refresh = false) {
    const requestId = requestIdRef.current + 1;
    requestIdRef.current = requestId;
    setLoading(true);
    client.getPluginMarket(refresh ? { refresh: true } : undefined)
      .then((next) => {
        if (requestIdRef.current !== requestId) {
          return;
        }
        setCatalog(next);
        setLoadError("");
        setLoading(false);
        onUpdatesAvailableChangeRef.current?.(next.updatesAvailable);
        const active = next.activeOperation;
        if (active?.status === "running" && trackedOperationIdRef.current !== active.operationId) {
          trackOperation(active);
        }
      })
      .catch((err: unknown) => {
        if (requestIdRef.current !== requestId) {
          return;
        }
        setLoadError(errorText(err, "插件市场加载失败"));
        setLoading(false);
      });
  }

  function trackOperation(next: PluginMarketOperation) {
    trackedOperationIdRef.current = next.operationId;
    setOperation(next);
    if (next.status !== "running" && !finishedOperationIdsRef.current.has(next.operationId)) {
      finishedOperationIdsRef.current.add(next.operationId);
      loadCatalog();
      onInstalledChangeRef.current?.();
    }
  }

  useEffect(() => {
    loadCatalog();
    return () => {
      requestIdRef.current += 1;
    };
  }, [client]);

  const operationId = operation?.operationId || "";
  const operationRunning = operation?.status === "running";
  useEffect(() => {
    if (!operationId || !operationRunning) {
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(() => {
      client.getPluginMarketOperation(operationId)
        .then((next) => {
          if (cancelled) {
            return;
          }
          setPollError("");
          trackOperation(next);
          if (next.status === "running") {
            setPollAttempt((value) => value + 1);
          }
        })
        .catch((err: unknown) => {
          if (cancelled) {
            return;
          }
          if (err instanceof WebApiClientError && err.status === 404) {
            // In-memory operations do not survive a host restart.
            setOperation(null);
            trackedOperationIdRef.current = "";
            setPollError("安装任务已不存在，主机可能已重启");
            loadCatalog();
            onInstalledChangeRef.current?.();
            return;
          }
          setPollError(errorText(err, "安装进度获取失败，正在重试"));
          setPollAttempt((value) => value + 1);
        });
    }, pollIntervalMs);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [client, operationId, operationRunning, pollAttempt, pollIntervalMs]);

  const busy = starting || operationRunning;
  const canInstall = Boolean(catalog?.canInstall) && canOperate;
  const actionsDisabled = !canInstall || busy;
  const plugins = catalog?.plugins || [];
  const normalizedQuery = query.trim().toLowerCase();
  const visiblePlugins = plugins.filter((plugin) => matchesQuery(plugin, normalizedQuery) && matchesFilter(plugin, filter));
  const bulkUpdates = plugins.filter((plugin) => plugin.updateAvailable && plugin.latestVersion && plugin.installed?.source !== "local");

  function handleStartError(err: unknown) {
    setActionError(errorText(err, "插件安装失败"));
    if (err instanceof WebApiClientError && err.code === "plugin_market_operation_running") {
      client.getActivePluginMarketOperation()
        .then((active) => {
          if (active?.status === "running") {
            trackOperation(active);
          }
        })
        .catch(() => undefined);
    }
  }

  function startOperation(items: PluginMarketInstallItem[]) {
    if (actionsDisabled || items.length === 0) {
      return;
    }
    setStarting(true);
    setActionError("");
    setPollError("");
    client.startPluginMarketOperation(items)
      .then(trackOperation)
      .catch(handleStartError)
      .finally(() => setStarting(false));
  }

  function uploadPackage(file: File) {
    if (!catalog?.canUpload || !canOperate || busy) {
      return;
    }
    setStarting(true);
    setActionError("");
    setPollError("");
    client.uploadPluginMarketPackage(file)
      .then(trackOperation)
      .catch(handleStartError)
      .finally(() => setStarting(false));
  }

  function toggleExpanded(pluginId: string) {
    setExpandedIds((current) => (
      current.includes(pluginId) ? current.filter((id) => id !== pluginId) : [...current, pluginId]
    ));
  }

  const toolbar = (
    <div className={clsx("flex flex-wrap items-center gap-2 border-b border-[var(--workbench-hairline)] px-3 py-2")}>
      <label className="relative flex min-w-[10rem] flex-1 items-center">
        <Search className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-[var(--muted)]" aria-hidden="true" />
        <input
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="搜索名称、ID、简介或扩展名"
          aria-label="搜索插件市场"
          className="h-8 w-full rounded-[var(--radius-control)] border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-elevated-bg)] pl-8 pr-2 text-xs text-[var(--text)] outline-none placeholder:text-[var(--muted)] focus-visible:ring-2 focus-visible:ring-[var(--workbench-focus-ring)]"
        />
      </label>
      <div role="radiogroup" aria-label="市场筛选" className="inline-flex h-8 items-center rounded-[var(--radius-control)] border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-elevated-bg)] p-0.5">
        {FILTERS.map((item) => (
          <button
            key={item.value}
            type="button"
            role="radio"
            aria-checked={filter === item.value}
            onClick={() => setFilter(item.value)}
            className={clsx(
              "h-full rounded-[calc(var(--radius-control)-2px)] px-2.5 text-xs font-medium transition-colors",
              filter === item.value
                ? "bg-[var(--workbench-hover-bg)] text-[var(--text)]"
                : "text-[var(--muted)] hover:text-[var(--text)]",
            )}
          >
            {item.label}
          </button>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          onClick={() => loadCatalog(true)}
          disabled={loading}
          className={toolbarButtonClass("plain", "sm", "text-xs")}
        >
          <RefreshCw className={clsx("h-3.5 w-3.5", loading && "animate-spin")} aria-hidden="true" />
          刷新市场
        </button>
        {bulkUpdates.length > 0 ? (
          <button
            type="button"
            onClick={() => startOperation(bulkUpdates.map((plugin) => ({ pluginId: plugin.id, version: plugin.latestVersion || undefined })))}
            disabled={actionsDisabled}
            className={toolbarButtonClass("primary", "sm", "text-xs")}
          >
            全部更新 ({bulkUpdates.length})
          </button>
        ) : null}
        {catalog?.canUpload ? (
          <>
            <button
              type="button"
              onClick={() => uploadInputRef.current?.click()}
              disabled={!canOperate || busy}
              className={toolbarButtonClass("plain", "sm", "text-xs")}
            >
              <Upload className="h-3.5 w-3.5" aria-hidden="true" />
              上传插件包
            </button>
            <input
              ref={uploadInputRef}
              type="file"
              accept=".ocp"
              hidden
              data-testid="plugin-market-upload-input"
              onChange={(event) => {
                const file = event.target.files?.[0];
                event.target.value = "";
                if (file) {
                  uploadPackage(file);
                }
              }}
            />
          </>
        ) : null}
      </div>
    </div>
  );

  const fetchedText = catalog?.fetchedAt ? `上次获取 ${formatEpoch(catalog.fetchedAt)}` : "尚未成功获取";
  const statusLine = catalog ? (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 px-3 py-1.5 text-[11px] text-[var(--muted)]">
      <span className="font-medium text-[var(--text)]">{catalog.name || "官方插件市场"}</span>
      {catalog.url ? <span className="min-w-0 break-all">{catalog.url}</span> : null}
      <span>{fetchedText}</span>
      {!catalog.canInstall ? <span>当前账号无安装权限</span> : null}
    </div>
  ) : null;

  return (
    <div data-testid="plugin-market-panel" className="min-w-0 space-y-3">
      <SurfacePanel>
        {toolbar}
        {statusLine}
        {catalog?.lastError ? (
          <div role="alert" className="flex flex-wrap items-center gap-2 border-t border-[var(--status-danger-border)] bg-[var(--status-danger-bg)] px-3 py-2 text-xs text-[var(--status-danger)]">
            <span className="min-w-0 flex-1 break-words">获取插件索引失败：{catalog.lastError.message}</span>
            <button type="button" onClick={() => loadCatalog(true)} disabled={loading} className={toolbarButtonClass("plain", "sm", "text-xs")}>
              重试
            </button>
          </div>
        ) : null}
      </SurfacePanel>

      {operation ? (
        <OperationPanel
          operation={operation}
          onDismiss={operation.status === "running" ? undefined : () => setOperation(null)}
        />
      ) : null}
      {actionError || pollError ? (
        <SurfacePanel role="alert" className="border-[var(--status-danger-border)] bg-[var(--status-danger-bg)]">
          <div className="px-3 py-2 text-sm text-[var(--status-danger)]">{actionError || pollError}</div>
        </SurfacePanel>
      ) : null}

      {loadError && !catalog ? (
        <SurfacePanel>
          <div className="flex flex-wrap items-center gap-2 px-3 py-2 text-sm text-[var(--danger)]">
            <span className="min-w-0 flex-1 break-words">{loadError}</span>
            <button type="button" onClick={() => loadCatalog()} disabled={loading} className={toolbarButtonClass("plain", "sm", "text-xs")}>重试</button>
          </div>
        </SurfacePanel>
      ) : null}

      {catalog && !catalog.enabled ? (
        <SurfacePanel>
          <div className="px-3 py-2 text-sm text-[var(--muted)]">插件市场未启用，可在管理中心的环境配置中开启 PLUGIN_MARKET_ENABLED。</div>
        </SurfacePanel>
      ) : null}

      {loading && !catalog && !loadError ? (
        <SurfacePanel>
          <div className="px-3 py-2 text-sm text-[var(--muted)]">正在加载插件市场...</div>
        </SurfacePanel>
      ) : null}

      {catalog?.enabled ? (
        <SurfacePanel>
          {visiblePlugins.length === 0 ? (
            <div className="px-3 py-6 text-center text-sm text-[var(--muted)]">
              {plugins.length === 0 ? "插件市场暂无插件" : "没有匹配的插件"}
            </div>
          ) : (
            <ul aria-label="插件市场列表" className="divide-y divide-[var(--workbench-hairline)]">
              {visiblePlugins.map((plugin) => (
                <MarketPluginRow
                  key={plugin.id}
                  plugin={plugin}
                  idPrefix={idPrefix}
                  expanded={expandedIds.includes(plugin.id)}
                  actionsDisabled={actionsDisabled}
                  onToggle={() => toggleExpanded(plugin.id)}
                  onInstall={(item) => startOperation([item])}
                />
              ))}
            </ul>
          )}
        </SurfacePanel>
      ) : null}
    </div>
  );
}

type RowProps = {
  plugin: PluginMarketPlugin;
  idPrefix: string;
  expanded: boolean;
  actionsDisabled: boolean;
  onToggle: () => void;
  onInstall: (item: PluginMarketInstallItem) => void;
};

function MarketPluginRow({ plugin, idPrefix, expanded, actionsDisabled, onToggle, onInstall }: RowProps) {
  const nameId = `${idPrefix}-plugin-${plugin.id}-name`;
  const detailsId = `${idPrefix}-plugin-${plugin.id}-details`;
  const primary = resolvePrimaryAction(plugin);
  const installed = plugin.installed;
  const sourceLabel = installed ? SOURCE_LABELS[installed.source] : undefined;
  const newest = plugin.versions[0];
  const permissions = newest ? PERMISSION_LABELS.filter(([key]) => newest.permissions[key]).map(([, label]) => label) : [];

  return (
    <li aria-labelledby={nameId} data-testid={`plugin-market-item-${plugin.id}`} className="min-w-0 px-3 py-2.5">
      <div className="flex min-w-0 items-start gap-3">
        <PluginIcon plugin={iconSource(plugin)} muted={!plugin.latestVersion && !installed} />
        <div className="min-w-0 flex-1">
          <div className="flex min-w-0 flex-wrap items-center gap-1.5">
            <h3 id={nameId} className="min-w-0 break-words text-sm font-semibold text-[var(--text)]">{plugin.name}</h3>
            {plugin.latestVersion ? <span className="text-[11px] tabular-nums text-[var(--muted)]">v{plugin.latestVersion}</span> : null}
            {installed ? <StateBadge tone="success">已安装 v{installed.version}</StateBadge> : null}
            {plugin.updateAvailable ? <StateBadge tone="accent">可更新</StateBadge> : null}
            {installed?.dependenciesStale ? <StateBadge tone="warning">依赖需修复</StateBadge> : null}
            {sourceLabel ? <StateBadge>{sourceLabel}</StateBadge> : null}
            {installed && !installed.enabled ? <StateBadge>已禁用</StateBadge> : null}
          </div>
          <div className="mt-0.5 flex min-w-0 flex-wrap items-center gap-x-1.5 text-[11px] text-[var(--muted)]">
            {plugin.publisher ? <span>{plugin.publisher}</span> : null}
            {plugin.publisher ? <span aria-hidden="true">·</span> : null}
            <span className="font-mono">{plugin.id}</span>
          </div>
          {plugin.summary ? <p className="mt-1 text-xs leading-5 text-[var(--muted)]">{plugin.summary}</p> : null}
          {plugin.fileExtensions.length > 0 ? (
            <div className="mt-1.5 flex min-w-0 flex-wrap gap-1" aria-label="支持的文件类型">
              {plugin.fileExtensions.map((extension) => (
                <span key={extension} className="rounded border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-bg)] px-1.5 py-px font-mono text-[10.5px] text-[var(--muted)]">
                  {extension}
                </span>
              ))}
            </div>
          ) : null}
          <div className="mt-2 flex min-w-0 flex-wrap items-center gap-1.5">
            <button
              type="button"
              disabled={actionsDisabled || !primary.item}
              title={primary.title}
              onClick={() => primary.item && onInstall(primary.item)}
              className={toolbarButtonClass(primary.item ? "primary" : "plain", "sm", "text-xs")}
            >
              {primary.label}
            </button>
            <button
              type="button"
              aria-expanded={expanded}
              aria-controls={expanded ? detailsId : undefined}
              onClick={onToggle}
              className={toolbarButtonClass("ghost", "sm", "ml-auto text-xs")}
            >
              详情
              <ChevronDown className={clsx("h-3.5 w-3.5 transition-transform", expanded && "rotate-180")} aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>

      {expanded ? (
        <div id={detailsId} className="mt-2.5 space-y-2.5 rounded-md border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-elevated-bg)] px-3 py-2.5 text-xs">
          {plugin.description ? <p className="whitespace-pre-wrap leading-5 text-[var(--text)]">{plugin.description}</p> : null}
          <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1.5">
            {plugin.homepage ? (
              <>
                <dt className="text-[var(--muted)]">主页</dt>
                <dd className="min-w-0">
                  <a href={plugin.homepage} target="_blank" rel="noreferrer" className="inline-flex max-w-full items-center gap-1 break-all text-[var(--accent)] hover:underline">
                    {plugin.homepage}
                    <ExternalLink className="h-3 w-3 shrink-0" aria-hidden="true" />
                  </a>
                </dd>
              </>
            ) : null}
            {plugin.license ? (
              <>
                <dt className="text-[var(--muted)]">许可证</dt>
                <dd className="min-w-0 text-[var(--text)]">{plugin.license}</dd>
              </>
            ) : null}
            <dt className="text-[var(--muted)]">权限</dt>
            <dd className="min-w-0 text-[var(--text)]">{permissions.length > 0 ? permissions.join("、") : "无"}</dd>
          </dl>
          {plugin.versions.length > 0 ? (
            <ul aria-label={`${plugin.name} 的版本`} className="divide-y divide-[var(--workbench-hairline)] rounded-md border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-bg)]">
              {plugin.versions.map((version) => {
                const isInstalled = installed?.version === version.version;
                const installable = version.compatible && !version.yanked && !isInstalled;
                return (
                  <li key={version.version} aria-label={`v${version.version}`} className="min-w-0 px-2.5 py-2">
                    <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                      <span className="font-medium tabular-nums text-[var(--text)]">v{version.version}</span>
                      {version.channel === "beta" ? <StateBadge tone="warning">Beta</StateBadge> : null}
                      {isInstalled ? <StateBadge tone="success">当前版本</StateBadge> : null}
                      {version.yanked ? <StateBadge tone="danger">已撤回</StateBadge> : null}
                      {!version.compatible ? <StateBadge tone="danger">不兼容</StateBadge> : null}
                      {version.publishedAt ? <span className="text-[11px] text-[var(--muted)]">{formatPublishedAt(version.publishedAt)}</span> : null}
                      {version.packageSize !== null ? <span className="text-[11px] text-[var(--muted)]">{formatFileSize(version.packageSize)}</span> : null}
                      {installable ? (
                        <button
                          type="button"
                          disabled={actionsDisabled}
                          onClick={() => onInstall({ pluginId: plugin.id, version: version.version })}
                          className={toolbarButtonClass("plain", "sm", "ml-auto h-7 text-xs")}
                        >
                          安装此版本
                        </button>
                      ) : null}
                    </div>
                    {!version.compatible && version.incompatibleReason ? (
                      <p className="mt-1 text-[11px] text-[var(--status-danger)]">{version.incompatibleReason}</p>
                    ) : null}
                    {version.changelog ? (
                      <p className="mt-1 whitespace-pre-wrap leading-5 text-[var(--muted)]">{version.changelog}</p>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

function OperationPanel({ operation, onDismiss }: { operation: PluginMarketOperation; onDismiss?: () => void }) {
  const running = operation.status === "running";
  const failed = operation.status === "failed";
  const progress = operation.progress;
  const percent = progress && progress.totalBytes > 0
    ? Math.min(100, Math.round((progress.downloadedBytes / progress.totalBytes) * 100))
    : null;
  const succeededItems = operation.items.filter((item) => item.status === "succeeded");
  const title = running
    ? (operation.kind === "upload" ? "正在安装上传的插件包" : "正在安装插件")
    : failed ? "插件安装失败" : "插件安装完成";

  return (
    <SurfacePanel
      data-testid="plugin-market-operation"
      aria-label={title}
      className={clsx(
        !running && !failed && "border-[var(--status-success-border)] bg-[var(--status-success-bg)]",
        failed && "border-[var(--status-danger-border)] bg-[var(--status-danger-bg)]",
      )}
    >
      <div className="space-y-2 px-3 py-2 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-semibold text-[var(--text)]">{title}</span>
          {running ? <StateBadge tone="accent">{STAGE_LABELS[operation.stage]}</StateBadge> : null}
          {onDismiss ? (
            <button type="button" onClick={onDismiss} className={toolbarButtonClass("ghost", "sm", "ml-auto h-7 text-xs")}>关闭</button>
          ) : null}
        </div>
        {running && progress ? (
          <div className="space-y-1">
            <div
              role="progressbar"
              aria-label="下载进度"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={percent ?? undefined}
              className="h-1.5 overflow-hidden rounded-full bg-[var(--workbench-hover-bg)]"
            >
              <div className="h-full rounded-full bg-[var(--accent)] transition-[width]" style={{ width: `${percent ?? 0}%` }} />
            </div>
            <div className="tabular-nums text-[11px] text-[var(--muted)]">
              {formatTransferDetail(progress.downloadedBytes, progress.totalBytes)}
            </div>
          </div>
        ) : null}
        {!running && succeededItems.length > 0 ? (
          <p role="status" className="text-[var(--status-success)]">{succeededItems.map(describeItemOutcome).join("；")}</p>
        ) : null}
        {failed && operation.error ? (
          <p role="alert" className="break-words text-[var(--status-danger)]">{operation.error.message}</p>
        ) : null}
        {operation.items.length > 0 ? (
          <ul aria-label="安装项目" className="space-y-1">
            {operation.items.map((item) => (
              <li key={`${item.pluginId}@${item.version}`} className="flex min-w-0 flex-wrap items-center gap-1.5">
                <span className="min-w-0 break-words text-[var(--text)]">{item.name || item.pluginId}</span>
                {item.version ? <span className="tabular-nums text-[var(--muted)]">v{item.version}</span> : null}
                <StateBadge tone={ITEM_STATUS_TONES[item.status]}>
                  {item.status === "running" ? STAGE_LABELS[operation.stage] : ITEM_STATUS_LABELS[item.status]}
                </StateBadge>
                {item.error && item.error.message !== operation.error?.message ? (
                  <span className="min-w-0 break-words text-[var(--status-danger)]">{item.error.message}</span>
                ) : null}
              </li>
            ))}
          </ul>
        ) : null}
        {operation.log.length > 0 ? (
          <details open={failed || undefined}>
            <summary className="cursor-pointer select-none text-[var(--muted)]">安装日志</summary>
            <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-all rounded border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-bg)] p-2 font-mono text-[11px] text-[var(--text)]">
              {operation.log.join("\n")}
            </pre>
          </details>
        ) : null}
      </div>
    </SurfacePanel>
  );
}
