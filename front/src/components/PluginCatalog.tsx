import { clsx } from "clsx";
import { FolderOpen, SquareArrowOutUpRight, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import type { HostEffect, PluginAction, PluginSummary, PluginUpdateInput } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";
import { cliTypeLabel } from "../utils/cliType";
import { DirectoryPickerDialog } from "./DirectoryPickerDialog";
import { SettingsSwitch } from "./SettingsSection";
import { PluginConfigForm } from "./plugins/PluginConfigForm";
import { PluginIcon } from "./plugins/PluginIcon";
import {
  PluginFacts,
  PluginList,
  PluginListMessage,
  PluginListRow,
  PluginListToolbar,
  PluginTag,
  pluginButtonClass,
} from "./plugins/PluginListParts";
import { runPluginAction } from "./plugins/pluginActions";

type Props = {
  plugins: PluginSummary[];
  botAlias?: string;
  client?: WebBotClient;
  loading?: boolean;
  /** Shown instead of the list while there is nothing to list. */
  error?: string;
  updatingPluginId?: string;
  /** False when this account cannot run plugins on the Bot; actions are then shown disabled. */
  canRunActions?: boolean;
  onUpdatePlugin?: (pluginId: string, input: PluginUpdateInput) => void;
  onUninstallPlugin?: (pluginId: string) => void;
  onApplyHostEffects?: (effects: HostEffect[], pluginId?: string) => Promise<void> | void;
  onOpenPluginView?: (target: {
    pluginId: string;
    viewId: string;
    title: string;
    input: Record<string, unknown>;
  }) => Promise<void> | void;
  onNotice?: (message: string) => void;
  /** Reports a failed plugin action; an empty message clears the previous one. */
  onActionError?: (message: string) => void;
};

type StatusFilter = "all" | "enabled" | "disabled";

const RENDERER_LABELS: Record<string, string> = {
  table: "表格",
  tree: "树视图",
  document: "文档",
  hex: "十六进制",
  media: "媒体",
  waveform: "波形",
};

function pluginExtensions(plugin: PluginSummary) {
  return Array.from(new Set(plugin.fileHandlers.flatMap((handler) => handler.extensions)));
}

function describeViews(plugin: PluginSummary) {
  return plugin.views
    .map((view) => `${view.title || view.id}（${RENDERER_LABELS[view.renderer] || view.renderer}）`)
    .join("、");
}

function describePermissions(plugin: PluginSummary) {
  const permissions = plugin.runtime?.permissions;
  if (!permissions) {
    return "";
  }
  const labels = [
    permissions.workspaceRead ? "读取工作区" : "",
    permissions.workspaceList ? "列出目录" : "",
    permissions.workspaceWrite ? "写入工作区" : "",
    permissions.tempArtifacts ? "临时产物" : "",
  ].filter(Boolean);
  return labels.join("、");
}

function describeChatTools(plugin: PluginSummary) {
  return (plugin.mcpServers || [])
    .map((server) => {
      const chats = server.cliTypes.map(cliTypeLabel).join("、");
      return `${server.id}（${chats}，${server.approvalMode === "approve" ? "免确认" : "需绕过审批"}）`;
    })
    .join("、");
}

function matchesQuery(plugin: PluginSummary, query: string) {
  if (!query) {
    return true;
  }
  const haystack = [plugin.id, plugin.name, plugin.description, ...pluginExtensions(plugin)].join(" ").toLowerCase();
  return query.split(/\s+/).every((term) => haystack.includes(term));
}

function getPrimaryCatalogAction(plugin: PluginSummary): PluginAction | null {
  const directAction = (plugin.catalogActions || []).find((action) =>
    action.location === "catalog"
    && action.target === "host"
    && action.hostAction?.type === "open_plugin_view",
  );
  if (directAction) {
    return directAction;
  }
  if (plugin.fileHandlers.length === 0 && plugin.views.length > 0) {
    const view = plugin.views[0];
    return {
      id: `open-${plugin.id}`,
      label: `打开${view.title || plugin.name}`,
      target: "host",
      location: "catalog",
      variant: "primary",
      hostAction: {
        type: "open_plugin_view",
        pluginId: plugin.id,
        viewId: view.id,
        title: view.title || plugin.name,
        input: {},
      },
    };
  }
  return null;
}

function getOpenPluginViewAction(action: PluginAction) {
  return action.hostAction?.type === "open_plugin_view" ? action.hostAction : null;
}

function shouldPickFolder(action: PluginAction) {
  return Boolean(action.payload?.folderPicker);
}

function getFolderInputKey(action: PluginAction) {
  const key = action.payload?.folderInputKey;
  return typeof key === "string" && key.trim() ? key.trim() : "path";
}

function getFolderDialogTitle(action: PluginAction) {
  const title = action.payload?.folderTitle;
  return typeof title === "string" && title.trim() ? title.trim() : "选择文件夹";
}

export function PluginCatalog({
  plugins,
  botAlias = "",
  client,
  loading = false,
  error = "",
  updatingPluginId = "",
  canRunActions = true,
  onUpdatePlugin,
  onUninstallPlugin,
  onApplyHostEffects,
  onOpenPluginView,
  onNotice,
  onActionError,
}: Props) {
  const [folderAction, setFolderAction] = useState<{ plugin: PluginSummary; action: PluginAction } | null>(null);
  const [expandedPluginIds, setExpandedPluginIds] = useState<string[]>([]);
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const normalizedQuery = query.trim().toLowerCase();
  const disabledCount = plugins.filter((plugin) => plugin.enabled === false).length;
  const visiblePlugins = useMemo(() => plugins.filter((plugin) => {
    const enabled = plugin.enabled !== false;
    if (statusFilter === "enabled" && !enabled) {
      return false;
    }
    if (statusFilter === "disabled" && enabled) {
      return false;
    }
    return matchesQuery(plugin, normalizedQuery);
  }), [plugins, statusFilter, normalizedQuery]);

  function togglePluginExpanded(pluginId: string) {
    setExpandedPluginIds((current) => (
      current.includes(pluginId)
        ? current.filter((id) => id !== pluginId)
        : [...current, pluginId]
    ));
  }

  function reportActionError(nextError: unknown) {
    onActionError?.(nextError instanceof Error ? nextError.message : "插件动作执行失败");
  }

  function openCatalogPluginView(action: PluginAction, inputOverride?: Record<string, unknown>) {
    const openViewAction = getOpenPluginViewAction(action);
    if (!client || !botAlias || !openViewAction) {
      return;
    }
    const input = inputOverride || openViewAction.input;
    onActionError?.("");
    if (onOpenPluginView) {
      void Promise.resolve(onOpenPluginView({
        pluginId: openViewAction.pluginId,
        viewId: openViewAction.viewId,
        title: openViewAction.title,
        input,
      })).catch(reportActionError);
      return;
    }
    void client.openPluginView(
      botAlias,
      openViewAction.pluginId,
      openViewAction.viewId,
      input,
    ).catch(reportActionError);
  }

  function runCatalogAction(plugin: PluginSummary, action: PluginAction) {
    const defaultView = plugin.views[0];
    const openViewAction = getOpenPluginViewAction(action);
    if (action.target === "plugin" && !defaultView) {
      onActionError?.("插件未提供默认视图");
      return;
    }
    if (client && botAlias && openViewAction) {
      if (shouldPickFolder(action)) {
        setFolderAction({ plugin, action });
        return;
      }
      openCatalogPluginView(action);
      return;
    }
    onActionError?.("");
    void runPluginAction(action, {
      client: client as WebBotClient,
      botAlias,
      pluginId: plugin.id,
      viewId: openViewAction?.viewId || defaultView?.id || "",
      title: openViewAction?.title || defaultView?.title || plugin.name,
      inputPayload: openViewAction?.input || action.payload || {},
      applyHostEffects: (effects) => onApplyHostEffects?.(effects, plugin.id),
      reopenView: onOpenPluginView,
      pushToast: onNotice,
    }).catch(reportActionError);
  }

  function renderPlugin(plugin: PluginSummary) {
    const primaryAction = client && botAlias ? getPrimaryCatalogAction(plugin) : null;
    const extraActions = client && botAlias
      ? (plugin.catalogActions || []).filter((action) => action.id !== primaryAction?.id)
      : [];
    const pluginEnabled = plugin.enabled !== false;
    const updating = updatingPluginId === plugin.id;
    const actionsDisabled = !pluginEnabled || !canRunActions;
    const PrimaryIcon = primaryAction && shouldPickFolder(primaryAction) ? FolderOpen : SquareArrowOutUpRight;
    const uninstallButton = onUninstallPlugin ? (
      <button
        type="button"
        onClick={() => onUninstallPlugin(plugin.id)}
        disabled={updating}
        aria-label={`卸载 ${plugin.name}`}
        className={pluginButtonClass("danger")}
      >
        <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
        卸载
      </button>
    ) : null;
    const hasSettings = Boolean(onUpdatePlugin && plugin.configSchema?.sections.length);

    return (
      <PluginListRow
        key={plugin.id}
        testId={`plugin-catalog-item-${plugin.id}`}
        icon={<PluginIcon plugin={plugin} muted={!pluginEnabled} />}
        name={plugin.name}
        version={`v${plugin.version}`}
        tags={!pluginEnabled && !onUpdatePlugin ? <PluginTag>已禁用</PluginTag> : null}
        summary={plugin.description}
        extensions={pluginExtensions(plugin)}
        muted={!pluginEnabled}
        expanded={expandedPluginIds.includes(plugin.id)}
        onToggle={() => togglePluginExpanded(plugin.id)}
        trailing={(
          <>
            {primaryAction ? (
              // A narrow side panel keeps the icon; the label stays in the tooltip and for screen readers.
              <button
                type="button"
                title={primaryAction.tooltip || primaryAction.label}
                disabled={primaryAction.disabled || actionsDisabled}
                onClick={() => runCatalogAction(plugin, primaryAction)}
                className={pluginButtonClass("soft")}
              >
                <PrimaryIcon className="h-3.5 w-3.5" aria-hidden="true" />
                <span className="@max-[22rem]:sr-only">{primaryAction.label}</span>
              </button>
            ) : null}
            {onUpdatePlugin ? (
              // The label only enlarges the switch's hit area.
              <label className="-mx-1.5 flex h-12 cursor-pointer items-center px-1.5" title={pluginEnabled ? "已启用，点击禁用" : "已禁用，点击启用"}>
                <SettingsSwitch
                  className="is-quiet"
                  role="switch"
                  checked={pluginEnabled}
                  disabled={updating}
                  onChange={() => onUpdatePlugin(plugin.id, { enabled: !pluginEnabled })}
                  aria-label={`启用 ${plugin.name}`}
                />
              </label>
            ) : null}
          </>
        )}
      >
        {extraActions.length > 0 ? (
          <div className="flex flex-wrap gap-1.5">
            {extraActions.map((action) => (
              <button
                key={action.id}
                type="button"
                title={action.tooltip || action.label}
                disabled={action.disabled || actionsDisabled}
                onClick={() => runCatalogAction(plugin, action)}
                className={clsx(pluginButtonClass(action.variant === "danger" ? "danger" : action.variant === "primary" ? "soft" : "plain"), "px-2")}
              >
                {action.label}
              </button>
            ))}
          </div>
        ) : null}
        <PluginFacts
          facts={[
            { label: "插件 ID", value: <span className="font-mono">{plugin.id}</span> },
            { label: "版本", value: `v${plugin.version}` },
            { label: "视图", value: describeViews(plugin) },
            { label: "文件类型", value: pluginExtensions(plugin).length > 0 ? <span className="font-mono">{pluginExtensions(plugin).join(" ")}</span> : null },
            { label: "权限", value: describePermissions(plugin) },
            { label: "对话工具", value: describeChatTools(plugin) },
          ]}
        />
        {hasSettings && onUpdatePlugin ? (
          <PluginConfigForm
            plugin={plugin}
            disabled={updating}
            footerStart={uninstallButton}
            onSubmit={(input) => onUpdatePlugin(plugin.id, input)}
          />
        ) : uninstallButton}
      </PluginListRow>
    );
  }

  return (
    <div data-testid="plugins-catalog" className="flex min-h-0 flex-1 flex-col">
      <PluginListToolbar
        query={query}
        onQueryChange={setQuery}
        searchLabel="搜索插件"
        searchHint="按名称、描述或扩展名搜索"
        filterLabel="按状态筛选"
        filters={[
          { value: "all", label: "全部" },
          { value: "enabled", label: "启用" },
          { value: "disabled", label: "禁用", count: disabledCount },
        ]}
        filter={statusFilter}
        onFilterChange={setStatusFilter}
      />
      <div data-testid="plugins-scroll-region" className="min-h-0 flex-1 overflow-x-hidden overflow-y-auto">
        {plugins.length > 0 ? (
          visiblePlugins.length > 0
            ? <PluginList label="已安装的插件">{visiblePlugins.map(renderPlugin)}</PluginList>
            : <PluginListMessage>没有匹配的插件</PluginListMessage>
        ) : loading ? (
          <PluginListMessage busy>正在检测插件...</PluginListMessage>
        ) : error ? (
          <PluginListMessage danger>{error}</PluginListMessage>
        ) : (
          <PluginListMessage>未检测到插件，可从插件市场安装，或用右上角的「安装插件」选择插件目录。</PluginListMessage>
        )}
      </div>
      {folderAction && client && botAlias ? (
        <DirectoryPickerDialog
          title={getFolderDialogTitle(folderAction.action)}
          botAlias={botAlias}
          client={client}
          initialPath={String(getOpenPluginViewAction(folderAction.action)?.input?.[getFolderInputKey(folderAction.action)] || "")}
          onPick={(path) => {
            const openViewAction = getOpenPluginViewAction(folderAction.action);
            if (!openViewAction) {
              return;
            }
            const key = getFolderInputKey(folderAction.action);
            openCatalogPluginView(folderAction.action, {
              ...openViewAction.input,
              [key]: path,
            });
          }}
          onClose={() => setFolderAction(null)}
        />
      ) : null}
    </div>
  );
}
