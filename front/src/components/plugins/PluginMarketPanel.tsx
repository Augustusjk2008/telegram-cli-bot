import { clsx } from "clsx";
import { Check, ExternalLink, RefreshCw, TriangleAlert, Upload, X } from "lucide-react";
import { useEffect, useRef, useState, type ComponentProps } from "react";
import { createPortal } from "react-dom";
import {
  WebApiClientError,
  type PluginInstallOutcome,
  type PluginMarketCatalog,
  type PluginMarketInstallItem,
  type PluginMarketInstalledSource,
  type PluginMarketOperation,
  type PluginMarketOperationItem,
  type PluginMarketOperationStage,
  type PluginMarketPlugin,
  type PluginRuntimePermissions,
} from "../../services/types";
import type { WebBotClient } from "../../services/webBotClient";
import { formatFileSize } from "../../utils/fileSize";
import { formatTransferDetail } from "../../utils/transferProgress";
import { TransferProgressBar } from "../TransferProgressBar";
import { PluginIcon } from "./PluginIcon";
import {
  PluginFacts,
  PluginList,
  PluginListMessage,
  PluginListRow,
  PluginListToolbar,
  PluginStrip,
  PluginTag,
  pluginButtonClass,
} from "./PluginListParts";

type Props = {
  client: WebBotClient;
  canOperate?: boolean;
  /** Element in the page header that receives the market's own actions; null while the tab is not shown. */
  actionsSlot?: HTMLElement | null;
  /** Called after a market operation finishes, so the installed list can reload. */
  onInstalledChange?: () => void;
  onUpdatesAvailableChange?: (count: number) => void;
  pollIntervalMs?: number;
};

type MarketFilter = "all" | "installed" | "updates";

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

const ITEM_STATUS_TONES: Record<PluginMarketOperationItem["status"], ComponentProps<typeof PluginTag>["tone"]> = {
  pending: "neutral",
  running: "info",
  succeeded: "success",
  failed: "danger",
};

const PERMISSION_LABELS: Array<[keyof PluginRuntimePermissions, string]> = [
  ["workspaceRead", "读取工作区"],
  ["workspaceList", "列出目录"],
  ["workspaceWrite", "写入工作区"],
  ["tempArtifacts", "生成临时文件"],
];

const SOURCE_LABELS: Record<PluginMarketInstalledSource, string> = {
  market: "插件市场",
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
  /** What the row's button installs; null shows the label as plain status text. */
  item: PluginMarketInstallItem | null;
  label: string;
  /** Accessible name when the visible label is shortened. */
  name?: string;
  title?: string;
  /** Installed and current: a check mark is enough in a narrow pane. */
  done?: boolean;
  danger?: boolean;
};

function resolvePrimaryAction(plugin: PluginMarketPlugin): PrimaryAction {
  const incompatible: PrimaryAction = {
    label: "不兼容",
    item: null,
    title: plugin.versions[0]?.incompatibleReason || "没有适用于当前主机的版本",
    danger: true,
  };
  const installed = plugin.installed;
  if (!installed) {
    return plugin.latestVersion ? { label: "安装", item: { pluginId: plugin.id, version: plugin.latestVersion } } : incompatible;
  }
  if (plugin.updateAvailable && plugin.latestVersion) {
    return {
      label: "更新",
      name: `更新到 v${plugin.latestVersion}`,
      item: { pluginId: plugin.id, version: plugin.latestVersion },
      title: installed.source === "local" ? "当前为本地副本，更新会覆盖它" : `更新到 v${plugin.latestVersion}`,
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
  return installed.enabled
    ? { label: "已安装", item: null, title: "已安装，已是最新版本", done: true }
    : { label: "已禁用", item: null, title: "已安装，当前已禁用" };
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
  actionsSlot = null,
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

  const headerActions = (
    <>
      {catalog?.canUpload ? (
        <button
          type="button"
          onClick={() => uploadInputRef.current?.click()}
          disabled={!canOperate || busy}
          title="上传离线 .ocp 插件包"
          className={pluginButtonClass("ghost")}
        >
          <Upload className="h-4 w-4" aria-hidden="true" />
          <span className="@max-[22rem]:sr-only">上传插件包</span>
        </button>
      ) : null}
      <button
        type="button"
        onClick={() => loadCatalog(true)}
        disabled={loading}
        aria-label="刷新市场"
        title="刷新市场"
        className={pluginButtonClass("ghost")}
      >
        <RefreshCw className={clsx("h-4 w-4", loading && "animate-spin")} aria-hidden="true" />
      </button>
    </>
  );

  return (
    <div data-testid="plugin-market-panel" className="flex min-h-0 flex-1 flex-col">
      {actionsSlot ? createPortal(headerActions, actionsSlot) : null}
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
      <PluginListToolbar
        query={query}
        onQueryChange={setQuery}
        searchLabel="搜索插件市场"
        searchHint="按名称、ID、简介或扩展名搜索"
        filterLabel="市场筛选"
        filters={[
          { value: "all", label: "全部" },
          { value: "installed", label: "已安装" },
          { value: "updates", label: "可更新", count: catalog?.updatesAvailable },
        ]}
        filter={filter}
        onFilterChange={setFilter}
      />

      {catalog?.lastError ? (
        <PluginStrip tone="danger" role="alert">
          <span className="min-w-0 flex-1 break-words">获取插件索引失败：{catalog.lastError.message}</span>
          <button type="button" onClick={() => loadCatalog(true)} disabled={loading} className={clsx(pluginButtonClass(), "px-2")}>重试</button>
        </PluginStrip>
      ) : null}
      {bulkUpdates.length > 0 && !operationRunning ? (
        <PluginStrip tone="info">
          <span className="min-w-0 flex-1 truncate" title={bulkUpdates.map((plugin) => plugin.name).join("、")}>
            可更新：{bulkUpdates.map((plugin) => plugin.name).join("、")}
          </span>
          <button
            type="button"
            onClick={() => startOperation(bulkUpdates.map((plugin) => ({ pluginId: plugin.id, version: plugin.latestVersion || undefined })))}
            disabled={actionsDisabled}
            className={clsx(pluginButtonClass("solid"), "px-2")}
          >
            全部更新 ({bulkUpdates.length})
          </button>
        </PluginStrip>
      ) : null}
      {operation ? (
        <OperationPanel
          operation={operation}
          onDismiss={operation.status === "running" ? undefined : () => setOperation(null)}
        />
      ) : null}
      {actionError || pollError ? <PluginStrip tone="danger" role="alert">{actionError || pollError}</PluginStrip> : null}

      <div className="min-h-0 flex-1 overflow-x-hidden overflow-y-auto">
        {loadError && !catalog ? (
          <PluginListMessage danger>
            <span className="min-w-0 break-words">{loadError}</span>
            <button type="button" onClick={() => loadCatalog()} disabled={loading} className={clsx(pluginButtonClass(), "px-2")}>重试</button>
          </PluginListMessage>
        ) : null}
        {loading && !catalog && !loadError ? <PluginListMessage busy>正在加载插件市场...</PluginListMessage> : null}
        {catalog && !catalog.enabled ? (
          <PluginListMessage>插件市场未启用，可在管理中心的环境配置中开启 PLUGIN_MARKET_ENABLED。</PluginListMessage>
        ) : null}
        {catalog?.enabled && visiblePlugins.length === 0 ? (
          <PluginListMessage>{plugins.length === 0 ? "插件市场暂无插件" : "没有匹配的插件"}</PluginListMessage>
        ) : null}
        {catalog?.enabled && visiblePlugins.length > 0 ? (
          <PluginList label="插件市场列表">
            {visiblePlugins.map((plugin) => (
              <MarketPluginRow
                key={plugin.id}
                plugin={plugin}
                expanded={expandedIds.includes(plugin.id)}
                actionsDisabled={actionsDisabled}
                onToggle={() => toggleExpanded(plugin.id)}
                onInstall={(item) => startOperation([item])}
              />
            ))}
          </PluginList>
        ) : null}
        {catalog ? (
          <div className="px-2.5 py-2 text-[11px] leading-4 text-[var(--muted)]">
            <p>
              {[
                catalog.name || "官方插件市场",
                catalog.fetchedAt ? `上次获取 ${formatEpoch(catalog.fetchedAt)}` : "尚未成功获取",
                catalog.canInstall ? "安装在主机上执行" : "当前账号无安装权限",
              ].join(" · ")}
            </p>
            {catalog.url ? <p className="truncate" title={catalog.url}>{catalog.url}</p> : null}
          </div>
        ) : null}
      </div>
    </div>
  );
}

type RowProps = {
  plugin: PluginMarketPlugin;
  expanded: boolean;
  actionsDisabled: boolean;
  onToggle: () => void;
  onInstall: (item: PluginMarketInstallItem) => void;
};

function MarketPluginRow({ plugin, expanded, actionsDisabled, onToggle, onInstall }: RowProps) {
  const primary = resolvePrimaryAction(plugin);
  const installed = plugin.installed;
  const newest = plugin.versions[0];
  const version = installed?.version || plugin.latestVersion;
  const change = installed && plugin.updateAvailable && plugin.latestVersion ? `v${installed.version} → v${plugin.latestVersion}` : "";
  const permissions = newest ? PERMISSION_LABELS.filter(([key]) => newest.permissions[key]).map(([, label]) => label) : [];

  return (
    <PluginListRow
      testId={`plugin-market-item-${plugin.id}`}
      icon={<PluginIcon plugin={iconSource(plugin)} muted={!plugin.latestVersion && !installed} />}
      name={plugin.name}
      version={version && !change ? `v${version}` : ""}
      change={change}
      tags={(
        <>
          {installed?.source === "local" ? <PluginTag title="当前安装的是本地副本">本地</PluginTag> : null}
          {installed?.dependenciesStale ? (
            <span role="img" aria-label="依赖需修复" title="依赖需修复" className="shrink-0 text-[var(--status-warning)]">
              <TriangleAlert className="h-3 w-3" aria-hidden="true" />
            </span>
          ) : null}
        </>
      )}
      summary={plugin.summary}
      extensions={plugin.fileExtensions}
      expanded={expanded}
      onToggle={onToggle}
      trailing={primary.item ? (
        <button
          type="button"
          disabled={actionsDisabled}
          aria-label={primary.name}
          title={primary.title}
          onClick={() => primary.item && onInstall(primary.item)}
          className={clsx(pluginButtonClass("soft"), "px-2")}
        >
          {primary.label}
        </button>
      ) : (
        <span title={primary.title} className={clsx("inline-flex items-center gap-1 text-[11px]", primary.danger ? "text-[var(--status-danger)]" : "text-[var(--muted)]")}>
          {primary.done ? <Check className="h-3.5 w-3.5 text-[var(--status-success)]" aria-hidden="true" /> : null}
          <span className={clsx(primary.done && "@max-[22rem]:sr-only")}>{primary.label}</span>
        </span>
      )}
    >
      {plugin.description ? <p className="whitespace-pre-wrap leading-[18px] text-[var(--text)]">{plugin.description}</p> : null}
      <PluginFacts
        facts={[
          { label: "插件 ID", value: <span className="font-mono">{plugin.id}</span> },
          { label: "发布者", value: plugin.publisher },
          { label: "文件类型", value: plugin.fileExtensions.length > 0 ? <span className="font-mono">{plugin.fileExtensions.join(" ")}</span> : null },
          { label: "权限", value: permissions.length > 0 ? permissions.join("、") : "无" },
          { label: "许可证", value: plugin.license },
          { label: "安装来源", value: installed ? SOURCE_LABELS[installed.source] : null },
          {
            label: "主页",
            value: plugin.homepage ? (
              <a href={plugin.homepage} target="_blank" rel="noreferrer" className="inline-flex max-w-full items-center gap-1 break-all text-[var(--accent)] hover:underline">
                {plugin.homepage}
                <ExternalLink className="h-3 w-3 shrink-0" aria-hidden="true" />
              </a>
            ) : null,
          },
        ]}
      />
      {plugin.versions.length > 0 ? (
        <ul aria-label={`${plugin.name} 的版本`}>
          {plugin.versions.map((version) => {
            const isInstalled = installed?.version === version.version;
            const installable = version.compatible && !version.yanked && !isInstalled;
            return (
              <li key={version.version} aria-label={`v${version.version}`} className="flex min-w-0 items-start gap-2 border-t border-[var(--workbench-hairline)] py-1.5 last:pb-0">
                <div className="min-w-0 flex-1 text-[11px] leading-4 text-[var(--muted)]">
                  <div className="flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-0.5">
                    <span className="text-xs font-medium tabular-nums text-[var(--text)]">v{version.version}</span>
                    {version.channel === "beta" ? <PluginTag tone="warning">Beta</PluginTag> : null}
                    {isInstalled ? <PluginTag tone="success">当前版本</PluginTag> : null}
                    {version.yanked ? <PluginTag tone="danger">已撤回</PluginTag> : null}
                    {!version.compatible ? <PluginTag tone="danger">不兼容</PluginTag> : null}
                    {version.publishedAt ? <span className="tabular-nums">{formatPublishedAt(version.publishedAt)}</span> : null}
                    {version.packageSize !== null ? <span className="tabular-nums">{formatFileSize(version.packageSize)}</span> : null}
                  </div>
                  {!version.compatible && version.incompatibleReason ? <p className="text-[var(--status-danger)]">{version.incompatibleReason}</p> : null}
                  {version.changelog ? <p className="whitespace-pre-wrap">{version.changelog}</p> : null}
                </div>
                {installable ? (
                  <button
                    type="button"
                    disabled={actionsDisabled}
                    onClick={() => onInstall({ pluginId: plugin.id, version: version.version })}
                    className={clsx(pluginButtonClass(), "px-2")}
                  >
                    安装此版本
                  </button>
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : null}
    </PluginListRow>
  );
}

function OperationPanel({ operation, onDismiss }: { operation: PluginMarketOperation; onDismiss?: () => void }) {
  const running = operation.status === "running";
  const failed = operation.status === "failed";
  const progress = operation.progress;
  const succeededItems = operation.items.filter((item) => item.status === "succeeded");
  const title = running
    ? (operation.kind === "upload" ? "正在安装上传的插件包" : "正在安装插件")
    : failed ? "插件安装失败" : "插件安装完成";

  return (
    <section
      data-testid="plugin-market-operation"
      aria-label={title}
      className={clsx(
        "max-h-[45%] shrink-0 space-y-1.5 overflow-y-auto border-b border-[var(--workbench-hairline)] px-2.5 py-2 text-xs leading-4",
        running ? "bg-[var(--fill-subtle)]" : failed ? "bg-[var(--status-danger-bg)]" : "bg-[var(--status-success-bg)]",
      )}
    >
      <div className="flex min-w-0 items-center gap-2">
        <span className="font-semibold text-[var(--text)]">{title}</span>
        {running && progress ? (
          <span className="ml-auto shrink-0 text-[11px] tabular-nums text-[var(--muted)]">{formatTransferDetail(progress.downloadedBytes, progress.totalBytes)}</span>
        ) : running ? (
          <span className="ml-auto shrink-0 text-[11px] text-[var(--muted)]">{STAGE_LABELS[operation.stage]}</span>
        ) : null}
        {onDismiss ? (
          <button type="button" onClick={onDismiss} aria-label="关闭安装结果" title="关闭" className={clsx(pluginButtonClass("ghost"), "-my-1.5 -mr-1.5 ml-auto")}>
            <X className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        ) : null}
      </div>
      {running && progress ? (
        <TransferProgressBar
          label="下载进度"
          percent={progress.totalBytes > 0 ? (progress.downloadedBytes / progress.totalBytes) * 100 : 0}
          className="h-1"
        />
      ) : null}
      {!running && succeededItems.length > 0 ? (
        <p role="status" className="text-[var(--status-success)]">{succeededItems.map(describeItemOutcome).join("；")}</p>
      ) : null}
      {failed && operation.error ? (
        <p role="alert" className="break-words text-[var(--status-danger)]">{operation.error.message}</p>
      ) : null}
      {(running || failed) && operation.items.length > 0 ? (
        <ul aria-label="安装项目" className="space-y-1">
          {operation.items.map((item) => (
            <li key={`${item.pluginId}@${item.version}`} className="flex min-w-0 flex-wrap items-center gap-1.5">
              <span className="min-w-0 break-words text-[var(--text)]">{item.name || item.pluginId}</span>
              {item.version ? <span className="text-[11px] tabular-nums text-[var(--muted)]">v{item.version}</span> : null}
              <PluginTag tone={ITEM_STATUS_TONES[item.status]}>
                {item.status === "running" ? STAGE_LABELS[operation.stage] : ITEM_STATUS_LABELS[item.status]}
              </PluginTag>
              {item.error && item.error.message !== operation.error?.message ? (
                <span className="min-w-0 break-words text-[var(--status-danger)]">{item.error.message}</span>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
      {operation.log.length > 0 ? (
        <details open={failed || undefined}>
          <summary className="cursor-pointer select-none text-[11px] text-[var(--muted)]">安装日志</summary>
          <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-all rounded border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-bg)] p-2 font-mono text-[11px] text-[var(--text)]">
            {operation.log.join("\n")}
          </pre>
        </details>
      ) : null}
    </section>
  );
}
