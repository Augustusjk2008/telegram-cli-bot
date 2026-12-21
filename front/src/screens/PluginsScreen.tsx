import { clsx } from "clsx";
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { createPortal } from "react-dom";
import { Puzzle, Trash2 } from "lucide-react";
import { DirectoryPickerDialog } from "../components/DirectoryPickerDialog";
import { PluginCatalog } from "../components/PluginCatalog";
import { PluginInstallResultDialog } from "../components/plugins/PluginInstallResultDialog";
import { PluginMarketPanel } from "../components/plugins/PluginMarketPanel";
import { SectionHeader } from "../components/SectionHeader";
import { SurfacePanel } from "../components/SurfacePanel";
import { ToolbarButton, toolbarButtonClass } from "../components/ToolbarButton";
import type { HostEffect, PluginInstallBatchResult, PluginSummary } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";

type Props = {
  client: WebBotClient;
  botAlias?: string;
  canOperate?: boolean;
  embedded?: boolean;
  onApplyHostEffects?: (effects: HostEffect[], pluginId?: string) => Promise<void> | void;
  onOpenPluginView?: (target: {
    pluginId: string;
    viewId: string;
    title: string;
    input: Record<string, unknown>;
  }) => Promise<void> | void;
};

function sectionStackClass(extra = "") {
  return clsx("min-w-0 space-y-3 bg-[var(--workbench-titlebar-bg)]", extra);
}

function sectionBodyClass(extra = "") {
  return clsx("px-3", extra);
}

function buttonClass(extra = "") {
  return toolbarButtonClass("plain", "sm", extra);
}

type PluginsTab = "installed" | "market";

const PLUGINS_TABS: Array<{ id: PluginsTab; label: string }> = [
  { id: "installed", label: "已安装" },
  { id: "market", label: "插件市场" },
];

export function PluginsScreen({
  client,
  botAlias = "main",
  canOperate = true,
  embedded = false,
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

  const headerActions = (
    <div className="flex shrink-0 items-center gap-1.5">
      <ToolbarButton
        type="button"
        onClick={() => setInstallPickerOpen(true)}
        disabled={!canOperate || loading || installingPlugin}
      >
        {installingPlugin ? "安装中..." : "安装插件"}
      </ToolbarButton>
      <ToolbarButton
        type="button"
        onClick={() => loadData(true)}
        disabled={loading}
      >
        刷新
      </ToolbarButton>
    </div>
  );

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

  const tabList = (
    <div role="tablist" aria-label="插件视图" className={clsx("flex min-w-0 items-center gap-1", embedded ? "px-3 pt-2" : "mx-auto w-full max-w-3xl px-2 pb-2")}>
      {PLUGINS_TABS.map((tab, index) => {
        const selected = activeTab === tab.id;
        const badge = tab.id === "market" && marketUpdates > 0 ? marketUpdates : 0;
        return (
          <button
            key={tab.id}
            id={`${tabIdPrefix}-tab-${tab.id}`}
            type="button"
            role="tab"
            aria-selected={selected}
            aria-controls={`${tabIdPrefix}-panel-${tab.id}`}
            aria-label={tab.label}
            aria-describedby={badge ? `${tabIdPrefix}-tab-${tab.id}-badge` : undefined}
            tabIndex={selected ? 0 : -1}
            onClick={() => setActiveTab(tab.id)}
            onKeyDown={(event) => handleTabKeyDown(event, index)}
            className={clsx(
              "inline-flex h-8 items-center gap-1.5 rounded-[var(--radius-control)] border px-2.5 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--workbench-focus-ring)]",
              selected
                ? "border-[var(--workbench-hover-border)] bg-[var(--workbench-hover-bg)] text-[var(--text)]"
                : "border-transparent text-[var(--muted)] hover:bg-[var(--workbench-hover-bg)] hover:text-[var(--text)]",
            )}
          >
            {tab.label}
            {badge ? (
              <>
                <span
                  aria-hidden="true"
                  title={`${badge} 个插件可更新`}
                  className="inline-flex min-w-[1.25rem] items-center justify-center rounded-full border border-[var(--status-info-border)] bg-[var(--status-info-bg)] px-1 text-[10.5px] font-semibold tabular-nums text-[var(--status-info)]"
                >
                  {badge}
                </span>
                <span id={`${tabIdPrefix}-tab-${tab.id}-badge`} hidden>{`${badge} 个插件可更新`}</span>
              </>
            ) : null}
          </button>
        );
      })}
    </div>
  );
  const installedTabActive = activeTab === "installed";

  const uninstallDialog = pendingUninstallPlugin ? (
    <div role="dialog" aria-modal="true" aria-labelledby="plugin-uninstall-title" className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--overlay-backdrop-50)] p-4">
      <SurfacePanel className="w-full max-w-md p-4">
        <h2 id="plugin-uninstall-title" className="text-base font-semibold text-[var(--text)]">卸载插件</h2>
        <p className="mt-2 text-sm text-[var(--muted)]">卸载后会停止插件运行时并清理视图缓存。</p>
        <div className="mt-4 flex justify-end gap-2">
          <button type="button" onClick={() => setPendingUninstallPlugin("")} className={buttonClass()}>取消</button>
          <button type="button" disabled={!canOperate || updatingPluginId === pendingUninstallPlugin} onClick={() => uninstallPlugin(pendingUninstallPlugin)} className={buttonClass("border-[var(--feedback-error-border-light)] text-[var(--feedback-error-text-deep)] hover:bg-[var(--feedback-error-background-subtle)]")}>确认卸载</button>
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

  const tabPanels = (
    <>
      <div
        id={`${tabIdPrefix}-panel-installed`}
        role="tabpanel"
        aria-labelledby={`${tabIdPrefix}-tab-installed`}
        hidden={!installedTabActive}
        className="min-w-0 space-y-3"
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
          onApplyHostEffects={onApplyHostEffects}
          onOpenPluginView={onOpenPluginView}
          onNotice={setNotice}
          renderPluginActions={(plugin) => (
            <button
              type="button"
              onClick={() => setPendingUninstallPlugin(plugin.id)}
              disabled={!canOperate || updatingPluginId === plugin.id}
              aria-label={`卸载 ${plugin.name}`}
              title="卸载"
              className={toolbarButtonClass("ghost", "icon", "h-7 w-7 hover:bg-[var(--feedback-error-background-subtle)] hover:text-[var(--feedback-error-text-deep)]")}
            >
              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          )}
        />
        {notice ? (
          <SurfacePanel className="border-[var(--status-success-border)] bg-[var(--status-success-bg)] shadow-[var(--shadow-surface)]">
            <div className={sectionBodyClass("py-2 text-sm text-[var(--status-success)]")}>{notice}</div>
          </SurfacePanel>
        ) : null}
      </div>
      <div
        id={`${tabIdPrefix}-panel-market`}
        role="tabpanel"
        aria-labelledby={`${tabIdPrefix}-tab-market`}
        hidden={installedTabActive}
        className="min-w-0"
      >
        <PluginMarketPanel
          client={client}
          canOperate={canOperate}
          onInstalledChange={() => loadData(true)}
          onUpdatesAvailableChange={setMarketUpdates}
        />
      </div>
    </>
  );

  return (
    <>
      {embedded ? (
        <main data-ui-density="compact" className="flex h-full min-h-0 flex-col bg-[var(--workbench-titlebar-bg)]">
          <section
            data-testid="plugins-scroll-region"
            className="min-h-0 min-w-0 flex-1 overflow-x-hidden overflow-y-auto bg-[var(--workbench-titlebar-bg)] py-0.5"
          >
            <div className={sectionStackClass("mx-auto w-full max-w-6xl")}>
              <SurfacePanel data-testid="plugins-overview-panel">
                <div data-testid="plugins-overview-header">
                  <SectionHeader
                    title="插件"
                    icon={<Puzzle className="h-4 w-4" aria-hidden="true" />}
                    actions={installedTabActive ? headerActions : null}
                    className="gap-3"
                  />
                </div>
                {tabList}
                <div className={sectionBodyClass("py-2")}>
                  <p className="text-sm text-[var(--muted)]">
                    {installedTabActive ? "选择插件父目录后会递归查找并安装其中的 plugin.json。" : "从官方插件市场浏览并安装、更新插件，安装在主机上执行。"}
                  </p>
                  {!canOperate ? <p className="mt-1 text-xs text-[var(--muted)]">只读模式</p> : null}
                </div>
              </SurfacePanel>
              {tabPanels}
            </div>
          </section>
        </main>
      ) : (
        // The portrait page follows the other portrait tabs: a compact title bar over a centred column.
        <main data-ui-density="compact" className="flex h-full min-h-0 flex-col bg-[var(--workbench-panel-bg)] text-[var(--text)]">
          <header className="shrink-0 border-b border-[var(--workbench-hairline)] bg-[var(--workbench-titlebar-bg)]">
            <div className="mx-auto flex h-11 w-full min-w-0 max-w-3xl items-center gap-2 px-2">
              <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-[var(--workbench-active-bg)] text-[var(--accent)]">
                <Puzzle className="h-4 w-4" aria-hidden="true" />
              </span>
              <div className="min-w-0 flex-1">
                <h1 className="truncate text-xs font-semibold leading-4">插件</h1>
                <p className="truncate text-[11px] leading-4 text-[var(--muted)]">
                  {installedTabActive
                    ? loading ? "正在检测插件..." : `已安装 ${plugins.length} 个`
                    : "官方插件市场，安装在主机上执行"}
                  {canOperate ? "" : " · 只读"}
                </p>
              </div>
              {installedTabActive ? headerActions : null}
            </div>
            {tabList}
          </header>
          <section data-testid="plugins-scroll-region" className="min-h-0 min-w-0 flex-1 overflow-x-hidden overflow-y-auto">
            <div className="mx-auto w-full min-w-0 max-w-3xl space-y-3 p-3">
              {tabPanels}
            </div>
          </section>
        </main>
      )}
      {installPickerDialog}
      {renderedUninstallDialog}
      {installResult ? <PluginInstallResultDialog result={installResult} onClose={() => setInstallResult(null)} /> : null}
    </>
  );
}
