import { clsx } from "clsx";
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { createPortal } from "react-dom";
import { LoaderCircle, PackagePlus, Puzzle, RefreshCw, X } from "lucide-react";
import { DirectoryPickerDialog } from "../components/DirectoryPickerDialog";
import { PluginCatalog } from "../components/PluginCatalog";
import { PluginInstallResultDialog } from "../components/plugins/PluginInstallResultDialog";
import { PluginStrip, pluginButtonClass } from "../components/plugins/PluginListParts";
import { PluginMarketPanel } from "../components/plugins/PluginMarketPanel";
import { SettingsNotice } from "../components/SettingsSection";
import { SurfacePanel } from "../components/SurfacePanel";
import type { HostEffect, PluginInstallBatchResult, PluginSummary } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";

type Props = {
  client: WebBotClient;
  botAlias?: string;
  canOperate?: boolean;
  onApplyHostEffects?: (effects: HostEffect[], pluginId?: string) => Promise<void> | void;
  onOpenPluginView?: (target: {
    pluginId: string;
    viewId: string;
    title: string;
    input: Record<string, unknown>;
  }) => Promise<void> | void;
};

const NOTICE_VISIBLE_MS = 4000;

type PluginsTab = "installed" | "market";

const PLUGINS_TABS: Array<{ id: PluginsTab; label: string }> = [
  { id: "installed", label: "已安装" },
  { id: "market", label: "插件市场" },
];

export function PluginsScreen({
  client,
  botAlias = "main",
  canOperate = true,
  onApplyHostEffects,
  onOpenPluginView,
}: Props) {
  const [plugins, setPlugins] = useState<PluginSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [updatingPluginId, setUpdatingPluginId] = useState("");
  const [pendingUninstallPlugin, setPendingUninstallPlugin] = useState("");
  const [installPickerOpen, setInstallPickerOpen] = useState(false);
  const [installingPlugin, setInstallingPlugin] = useState(false);
  const [installResult, setInstallResult] = useState<PluginInstallBatchResult | null>(null);
  const [activeTab, setActiveTab] = useState<PluginsTab>("installed");
  const [marketUpdates, setMarketUpdates] = useState(0);
  const [marketActionsSlot, setMarketActionsSlot] = useState<HTMLElement | null>(null);
  const requestIdRef = useRef(0);
  const tabIdPrefix = useId();

  function loadData(refresh = false, nextNotice = "") {
    const requestId = requestIdRef.current + 1;
    requestIdRef.current = requestId;
    setLoading(true);
    setError("");
    if (!nextNotice) {
      setNotice("");
    }

    client.listPlugins(refresh)
      .then((pluginData) => {
        if (requestIdRef.current !== requestId) {
          return;
        }
        setPlugins(pluginData);
        if (nextNotice) {
          setNotice(nextNotice);
        }
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (requestIdRef.current !== requestId) {
          return;
        }
        setError(err instanceof Error && err.message ? err.message : "插件列表加载失败");
        setLoading(false);
      });
  }

  useEffect(() => {
    loadData();
    return () => {
      requestIdRef.current += 1;
    };
  }, [client]);

  useEffect(() => {
    if (!notice) {
      return;
    }
    const timer = window.setTimeout(() => setNotice(""), NOTICE_VISIBLE_MS);
    return () => window.clearTimeout(timer);
  }, [notice]);

  function updatePlugin(pluginId: string, input: Parameters<WebBotClient["updatePlugin"]>[1]) {
    if (!canOperate) {
      return;
    }
    setUpdatingPluginId(pluginId);
    setError("");
    setNotice("");
    client.updatePlugin(pluginId, input)
      .then((updated) => {
        setPlugins((current) => current.map((plugin) => (plugin.id === updated.id ? updated : plugin)));
        setNotice(`${updated.name} 设置已保存`);
      })
      .catch((err: unknown) => {
        setError(err instanceof Error && err.message ? err.message : "插件配置保存失败");
      })
      .finally(() => {
        setUpdatingPluginId("");
      });
  }

  function installPluginsFromPath(sourcePath: string) {
    if (!canOperate) {
      return;
    }
    setInstallingPlugin(true);
    setError("");
    setNotice("");
    client.installPluginsFromPath(sourcePath, { force: true, allowDevSourcePath: true })
      .then((result) => {
        setInstallResult(result);
        loadData();
      })
      .catch((err: unknown) => {
        setError(err instanceof Error && err.message ? err.message : "插件安装失败");
      })
      .finally(() => {
        setInstallingPlugin(false);
      });
  }

  function uninstallPlugin(pluginId: string) {
    if (!canOperate) {
      return;
    }
    setUpdatingPluginId(pluginId);
    setError("");
    setNotice("");
    client.uninstallPlugin(pluginId)
      .then(() => {
        setPendingUninstallPlugin("");
        loadData(true, "插件已卸载");
      })
      .catch((err: unknown) => {
        setError(err instanceof Error && err.message ? err.message : "卸载插件失败");
      })
      .finally(() => {
        setUpdatingPluginId("");
      });
  }

  function handleTabKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const delta = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!delta) {
      return;
    }
    event.preventDefault();
    const next = PLUGINS_TABS[(index + delta + PLUGINS_TABS.length) % PLUGINS_TABS.length];
    setActiveTab(next.id);
    document.getElementById(`${tabIdPrefix}-tab-${next.id}`)?.focus();
  }

  const installedTabActive = activeTab === "installed";
  const tabList = (
    <div role="tablist" aria-label="插件视图" className="flex h-full min-w-0 items-stretch gap-3 overflow-x-auto [scrollbar-width:none]">
      {PLUGINS_TABS.map((tab, index) => {
        const selected = activeTab === tab.id;
        const count = tab.id === "market" ? marketUpdates : plugins.length;
        const countText = tab.id === "market" ? `${count} 个插件可更新` : `已安装 ${count} 个插件`;
        return (
          <button
            key={tab.id}
            id={`${tabIdPrefix}-tab-${tab.id}`}
            type="button"
            role="tab"
            aria-selected={selected}
            aria-controls={`${tabIdPrefix}-panel-${tab.id}`}
            aria-label={tab.label}
            aria-describedby={count ? `${tabIdPrefix}-tab-${tab.id}-count` : undefined}
            tabIndex={selected ? 0 : -1}
            onClick={() => setActiveTab(tab.id)}
            onKeyDown={(event) => handleTabKeyDown(event, index)}
            className={clsx(
              "relative inline-flex shrink-0 items-center gap-1 whitespace-nowrap text-[13px] font-semibold transition-colors focus-visible:outline-offset-[-2px]!",
              selected
                ? "text-[var(--text)] after:absolute after:inset-x-0 after:bottom-0 after:h-0.5 after:rounded-full after:bg-[var(--accent)]"
                : "text-[var(--muted)] hover:text-[var(--text)]",
            )}
          >
            {tab.id === "market" ? <span><span className="@max-[22rem]:hidden">插件</span>市场</span> : tab.label}
            {count ? (
              <>
                <span
                  aria-hidden="true"
                  title={countText}
                  className={clsx(
                    "inline-flex h-4 min-w-4 items-center justify-center rounded-full px-1 text-[10px] font-semibold tabular-nums",
                    tab.id === "market" ? "bg-[var(--status-info-bg)] text-[var(--status-info)]" : "bg-[var(--fill-subtle)] text-[var(--muted)] @max-[14rem]:hidden",
                  )}
                >
                  {count}
                </span>
                <span id={`${tabIdPrefix}-tab-${tab.id}-count`} hidden>{countText}</span>
              </>
            ) : null}
          </button>
        );
      })}
    </div>
  );

  const pendingUninstallName = plugins.find((plugin) => plugin.id === pendingUninstallPlugin)?.name || pendingUninstallPlugin;
  const uninstallDialog = pendingUninstallPlugin ? (
    <div role="dialog" aria-modal="true" aria-labelledby="plugin-uninstall-title" className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--overlay-backdrop-50)] p-4">
      <SurfacePanel className="utility-controls w-full max-w-md p-4">
        <h2 id="plugin-uninstall-title" className="text-base font-semibold text-[var(--text)]">卸载插件</h2>
        <p className="mt-2 text-sm text-[var(--muted)]">卸载 <span className="font-medium text-[var(--text)]">{pendingUninstallName}</span> 后会停止插件运行时并清理视图缓存。</p>
        <div className="mt-4 flex justify-end gap-2">
          <button type="button" onClick={() => setPendingUninstallPlugin("")} className={clsx(pluginButtonClass(), "px-2.5")}>取消</button>
          <button type="button" disabled={!canOperate || updatingPluginId === pendingUninstallPlugin} onClick={() => uninstallPlugin(pendingUninstallPlugin)} className={clsx(pluginButtonClass("solid-danger"), "px-2.5")}>确认卸载</button>
        </div>
      </SurfacePanel>
    </div>
  ) : null;
  const renderedUninstallDialog = uninstallDialog && typeof document !== "undefined"
    ? createPortal(uninstallDialog, document.body)
    : uninstallDialog;
  const installPickerDialog = installPickerOpen && canOperate ? (
    <DirectoryPickerDialog
      title="选择插件目录（递归查找 plugin.json）"
      botAlias={botAlias}
      client={client}
      onPick={(path) => installPluginsFromPath(path)}
      onClose={() => setInstallPickerOpen(false)}
    />
  ) : null;

  // A failed first load is shown in the empty list; anything later floats over it, so rows never move.
  const floatingError = plugins.length > 0 ? error : "";

  return (
    <>
      <main
        data-ui-density="compact"
        className="utility-controls @container relative flex h-full min-h-0 flex-col bg-[var(--workbench-titlebar-bg)] text-[var(--text)]"
      >
        <header className="flex h-11 shrink-0 items-center gap-2.5 border-b border-[var(--workbench-hairline)] px-2.5">
          <span aria-hidden="true" className="hidden h-7 w-7 shrink-0 items-center justify-center rounded-md bg-[var(--workbench-active-bg)] text-[var(--accent)] @min-[16rem]:inline-flex">
            <Puzzle className="h-4 w-4" />
          </span>
          <h1 className="sr-only">插件</h1>
          {tabList}
          <div className="ml-auto flex shrink-0 items-center gap-0.5">
            {installedTabActive ? (
              <>
                <button
                  type="button"
                  onClick={() => setInstallPickerOpen(true)}
                  disabled={!canOperate || loading || installingPlugin}
                  title="安装插件：选择插件目录，递归查找并安装其中的 plugin.json"
                  className={pluginButtonClass("ghost")}
                >
                  {installingPlugin
                    ? <LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" />
                    : <PackagePlus className="h-4 w-4" aria-hidden="true" />}
                  <span className="@max-[22rem]:sr-only">{installingPlugin ? "安装中..." : "安装插件"}</span>
                </button>
                <button
                  type="button"
                  onClick={() => loadData(true)}
                  disabled={loading}
                  aria-label="刷新"
                  title="刷新插件列表"
                  className={pluginButtonClass("ghost")}
                >
                  <RefreshCw className={clsx("h-4 w-4", loading && "animate-spin")} aria-hidden="true" />
                </button>
              </>
            ) : null}
            <div ref={setMarketActionsSlot} className="contents" />
          </div>
        </header>
        {!canOperate ? <PluginStrip tone="neutral">只读：当前账号不能安装、配置或运行插件</PluginStrip> : null}

        <div
          id={`${tabIdPrefix}-panel-installed`}
          role="tabpanel"
          aria-labelledby={`${tabIdPrefix}-tab-installed`}
          hidden={!installedTabActive}
          className="flex min-h-0 flex-1 flex-col"
        >
          <PluginCatalog
            plugins={plugins}
            botAlias={botAlias}
            client={client}
            loading={loading}
            error={error}
            updatingPluginId={updatingPluginId}
            canRunActions={canOperate}
            onUpdatePlugin={canOperate ? updatePlugin : undefined}
            onUninstallPlugin={canOperate ? setPendingUninstallPlugin : undefined}
            onApplyHostEffects={onApplyHostEffects}
            onOpenPluginView={onOpenPluginView}
            onNotice={setNotice}
            onActionError={setError}
          />
        </div>
        <div
          id={`${tabIdPrefix}-panel-market`}
          role="tabpanel"
          aria-labelledby={`${tabIdPrefix}-tab-market`}
          hidden={installedTabActive}
          className="flex min-h-0 flex-1 flex-col"
        >
          <PluginMarketPanel
            client={client}
            canOperate={canOperate}
            actionsSlot={installedTabActive ? null : marketActionsSlot}
            onInstalledChange={() => loadData(true)}
            onUpdatesAvailableChange={setMarketUpdates}
          />
        </div>

        {floatingError || notice ? (
          <div className="absolute inset-x-2.5 bottom-2.5 z-10 mx-auto w-fit max-w-[calc(100%-1.25rem)] rounded-[var(--radius-control)] bg-[var(--island-solid)] shadow-[var(--shadow-raised)]">
            <SettingsNotice tone={floatingError ? "danger" : "success"} role={floatingError ? "alert" : "status"} className="flex items-start gap-2">
              <span className="min-w-0 flex-1">{floatingError || notice}</span>
              <button
                type="button"
                aria-label="关闭提示"
                onClick={() => {
                  setError("");
                  setNotice("");
                }}
                className="-mr-1 rounded p-0.5 opacity-70 hover:opacity-100"
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </SettingsNotice>
          </div>
        ) : null}
      </main>
      {installPickerDialog}
      {renderedUninstallDialog}
      {installResult ? <PluginInstallResultDialog result={installResult} onClose={() => setInstallResult(null)} /> : null}
    </>
  );
}
