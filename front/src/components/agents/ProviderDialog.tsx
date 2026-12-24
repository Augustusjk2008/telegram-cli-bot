import { ExternalLink, LoaderCircle, RefreshCw } from "lucide-react";
import { useMemo, useRef, useState, type FormEvent } from "react";
import { flushSync } from "react-dom";
import type {
  AgentProvider,
  AgentProviderChange,
  AgentProviderInput,
  AgentProviderModel,
  AgentProviderOverview,
} from "../../services/agentProviders";
import { WebApiClientError } from "../../services/types";
import type { WebBotClient } from "../../services/webBotClient";
import { getErrorMessage } from "../../utils/errorMessage";
import { ChatConfirmDialog } from "../ChatConfirmDialog";
import { AgentDialog } from "./AgentDialog";

const CUSTOM = "custom";
/** What only another key solves. */
const KEY_ERRORS = new Set<string | undefined>(["provider_key_required", "provider_key_rejected"]);
/** What a service has to offer before these agents can use it. */
const NEEDED_INTERFACE: Record<string, string> = { claude: "需要 Anthropic 接口", codex: "需要 Responses 接口" };

type Settings = {
  name: string;
  /** Everything the service offers, as far as it is known. */
  catalog: AgentProviderModel[];
  models: string[];
  /** The agents this service can serve, and those that use it. */
  supported: string[];
  agents: string[];
  agentModels: Record<string, string>;
};

type Props = {
  client: WebBotClient;
  overview: AgentProviderOverview;
  /** The service to edit; without one the window adds a service. */
  provider?: AgentProvider;
  /** The preset picked on the page. */
  preset?: string;
  onClose: () => void;
  onSaved: (change: AgentProviderChange) => void;
  onDeleted?: (change: AgentProviderChange) => void;
};

function mainModel(settings: Settings, agentId: string): string {
  const wanted = settings.agentModels[agentId];
  return settings.models.includes(wanted) ? wanted : settings.models[0] || "";
}

function chosenModels(settings: Settings): AgentProviderModel[] {
  const known = new Map(settings.catalog.map((model) => [model.id, model]));
  return settings.models.map((id) => known.get(id) || { id });
}

function sameMembers(one: string[], other: string[]): boolean {
  return one.length === other.length && one.every((item) => other.includes(item));
}

function linkedAgents(overview: AgentProviderOverview, providerId: string): string[] {
  return overview.agents.filter((agent) => agent.links.some((link) => link.provider === providerId)).map((agent) => agent.id);
}

/** Only the settings that belong into the request, so an untouched one stays as it is. */
function settingsInput(settings: Settings): AgentProviderInput {
  return {
    name: settings.name.trim(),
    models: chosenModels(settings),
    agentModels: Object.fromEntries(settings.supported.map((id) => [id, mainModel(settings, id)])),
  };
}

function AgentChoice({ overview, settings, onChange }: {
  overview: AgentProviderOverview; settings: Settings; onChange: (settings: Settings) => void;
}) {
  const possible = new Set(overview.presets.flatMap((preset) => preset.agents));
  return (
    <fieldset className="agent-form-group">
      <legend>智能体</legend>
      {overview.agents.filter((agent) => agent.installed && possible.has(agent.id)).map((agent) => {
        const supported = settings.supported.includes(agent.id);
        const used = supported && settings.agents.includes(agent.id);
        return (
          <div key={agent.id} className="agent-choice" data-off={!used || undefined}>
            <label>
              <input
                type="checkbox"
                checked={used}
                disabled={!supported}
                onChange={(event) => onChange({
                  ...settings,
                  agents: event.target.checked ? [...settings.agents, agent.id] : settings.agents.filter((id) => id !== agent.id),
                })}
              />
              {agent.name}
            </label>
            {used ? (
              <select
                aria-label={`${agent.name} 的模型`}
                className="orbit-field"
                value={mainModel(settings, agent.id)}
                onChange={(event) => onChange({
                  ...settings, agentModels: { ...settings.agentModels, [agent.id]: event.target.value },
                })}
              >
                {chosenModels(settings).map((model) => <option key={model.id} value={model.id}>{model.id}</option>)}
              </select>
            ) : supported ? null : <span>{NEEDED_INTERFACE[agent.id] || "不支持"}</span>}
          </div>
        );
      })}
    </fieldset>
  );
}

function ModelChoice({ settings, open, onChange, onRefresh, refreshing }: {
  settings: Settings;
  open?: boolean;
  onChange: (settings: Settings) => void;
  onRefresh?: () => void;
  refreshing?: boolean;
}) {
  const [filter, setFilter] = useState("");
  const wanted = filter.trim();
  const models = useMemo(() => {
    const listed = new Set(settings.catalog.map((model) => model.id));
    return [...settings.models.filter((id) => !listed.has(id)).map((id) => ({ id }) as AgentProviderModel), ...settings.catalog];
  }, [settings.catalog, settings.models]);
  const visible = models.filter((model) => `${model.id} ${model.name || ""}`.toLowerCase().includes(wanted.toLowerCase()));
  const toggle = (id: string, on: boolean) => onChange({
    ...settings, models: on ? [...settings.models, id] : settings.models.filter((model) => model !== id),
  });
  return (
    <details className="agent-form-group agent-models" open={open}>
      <summary>模型 <span>{settings.models.length} / {models.length}</span></summary>
      <div className="agent-models-tools">
        <input
          type="text"
          className="orbit-field"
          aria-label="查找模型"
          placeholder="查找或输入模型名称"
          value={filter}
          autoComplete="off"
          spellCheck={false}
          onChange={(event) => setFilter(event.target.value)}
        />
        {onRefresh ? (
          <button type="button" className="orbit-btn orbit-btn--ghost" disabled={refreshing} onClick={onRefresh}>
            <RefreshCw className={refreshing ? "h-3.5 w-3.5 animate-spin" : "h-3.5 w-3.5"} aria-hidden="true" />
            刷新
          </button>
        ) : null}
      </div>
      <div className="agent-models-list">
        {visible.map((model) => (
          <label key={model.id}>
            <input type="checkbox" checked={settings.models.includes(model.id)} onChange={(event) => toggle(model.id, event.target.checked)} />
            <span>{model.id}</span>
          </label>
        ))}
        {wanted && !models.some((model) => model.id === wanted) ? (
          <button
            type="button"
            className="orbit-btn orbit-btn--ghost"
            onClick={() => {
              toggle(wanted, true);
              setFilter("");
            }}
          >
            添加 {wanted}
          </button>
        ) : null}
      </div>
    </details>
  );
}

/** Adds a service from an address and a key, or changes one. */
export function ProviderDialog({ client, overview, provider, preset: pickedPreset = "", onClose, onSaved, onDeleted }: Props) {
  const [preset, setPreset] = useState(provider?.preset || pickedPreset);
  const savedAddress = provider ? Object.values(provider.endpoints)[0] || "" : "";
  const [address, setAddress] = useState(savedAddress);
  const [key, setKey] = useState("");
  const [endpoints, setEndpoints] = useState<Record<string, string>>({});
  const [settings, setSettings] = useState<Settings | null>(() => (provider ? {
    name: provider.name,
    catalog: provider.models,
    models: provider.models.map((model) => model.id),
    supported: provider.agents,
    agents: linkedAgents(overview, provider.id),
    agentModels: provider.agentModels,
  } : null));
  const [busy, setBusy] = useState<"" | "check" | "save" | "delete">("");
  const [error, setError] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const addressRef = useRef<HTMLInputElement>(null);
  const keyRef = useRef<HTMLInputElement>(null);
  const source = overview.presets.find((item) => item.id === preset);
  const custom = provider ? !provider.preset : preset === CUSTOM;
  const linked = provider ? linkedAgents(overview, provider.id) : [];
  // The field the window was opened for gets the cursor.
  const keyRefused = provider !== undefined && overview.agents.some((agent) => (
    agent.links.some((link) => link.provider === provider.id && link.health?.state === "auth")
  ));

  async function run(kind: "check" | "save" | "delete", action: () => Promise<void>) {
    setBusy(kind);
    setError("");
    try {
      await action();
    } catch (err) {
      setError(getErrorMessage(err, "操作失败"));
      setBusy("");
      if (err instanceof WebApiClientError && KEY_ERRORS.has(err.code)) keyRef.current?.focus();
    }
  }

  /** Asks the service what it offers; the answer fills the rest of the form. */
  const ask = () => client.checkAgentProvider({
    ...(provider ? { provider: provider.id } : custom ? {} : { preset }),
    ...(custom ? { address: address.trim() } : {}),
    ...(key.trim() ? { key: key.trim() } : {}),
  });

  const check = () => run("check", async () => {
    const offer = await ask();
    const installed = overview.agents.filter((agent) => agent.installed).map((agent) => agent.id);
    setEndpoints(offer.endpoints);
    setSettings({
      name: source?.name || offer.name,
      catalog: offer.models,
      models: offer.selected,
      supported: offer.agents,
      agents: offer.agents.filter((id) => installed.includes(id)),
      agentModels: offer.agentModels,
    });
    setBusy("");
  });

  const refresh = () => run("check", async () => {
    const offer = await ask();
    setSettings((current) => (current ? { ...current, catalog: offer.models } : current));
    setBusy("");
  });

  const add = (chosen: Settings) => run("save", async () => {
    onSaved(await client.createAgentProvider({
      ...(custom ? { endpoints } : { preset }),
      ...settingsInput(chosen),
      ...(key.trim() ? { key: key.trim() } : {}),
      agents: chosen.agents,
    }));
  });

  const save = (saved: AgentProvider, chosen: Settings) => run("save", async () => {
    // Another address can speak other protocols, so the service is asked again first.
    const moved = custom && address.trim() !== savedAddress ? await ask() : null;
    let change = await client.updateAgentProvider(saved.id, {
      ...settingsInput(chosen),
      ...(key.trim() ? { key: key.trim() } : {}),
      ...(moved ? { endpoints: moved.endpoints } : {}),
    });
    if (!sameMembers(chosen.agents, linkedAgents(change, saved.id))) {
      const { problems } = change;
      change = await client.setAgentProviderAgents(saved.id, chosen.agents);
      change = { ...change, problems: { ...problems, ...change.problems } };
    }
    onSaved(change);
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    if (!settings) void check();
    else if (provider) void save(provider, settings);
    else void add(settings);
  }

  const ready = settings
    ? settings.models.length > 0
    : Boolean(preset) && (custom ? Boolean(address.trim()) : Boolean(key.trim()));

  return (
    <AgentDialog
      title={provider ? `编辑 ${provider.name}` : settings ? `添加 ${settings.name}` : "添加供应商"}
      onClose={onClose}
      footer={(
        <>
          {provider ? (
            <button
              type="button"
              className="orbit-btn orbit-btn--ghost agent-delete"
              disabled={Boolean(busy)}
              onClick={() => setConfirmDelete(true)}
            >
              删除
            </button>
          ) : settings ? (
            <button type="button" className="orbit-btn orbit-btn--ghost" disabled={Boolean(busy)} onClick={() => setSettings(null)}>
              上一步
            </button>
          ) : null}
          <button type="submit" form="agent-provider-form" className="orbit-btn orbit-btn--primary" disabled={!ready || Boolean(busy)}>
            {busy ? <LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
            {provider ? "保存" : settings ? "添加" : busy ? "正在连接" : "下一步"}
          </button>
        </>
      )}
    >
      <form id="agent-provider-form" className="agent-form" onSubmit={submit}>
        {!provider && !settings ? (
          <div role="group" aria-label="供应商" className="agent-form-presets">
            {[...overview.presets, { id: CUSTOM, name: "自定义地址" }].map((item) => (
              <button
                key={item.id}
                type="button"
                aria-pressed={preset === item.id}
                className="agent-preset"
                onClick={() => {
                  flushSync(() => {
                    setPreset(item.id);
                    setError("");
                  });
                  (addressRef.current || keyRef.current)?.focus();
                }}
              >
                {item.name}
              </button>
            ))}
          </div>
        ) : null}
        {settings ? (
          <label className="agent-form-field">
            名称
            <input
              type="text"
              className="orbit-field"
              value={settings.name}
              maxLength={40}
              autoComplete="off"
              onChange={(event) => setSettings({ ...settings, name: event.target.value })}
            />
          </label>
        ) : null}
        {custom && (provider || !settings) ? (
          <label className="agent-form-field">
            地址
            <input
              ref={addressRef}
              type="url"
              className="orbit-field"
              value={address}
              placeholder="https://"
              autoComplete="off"
              spellCheck={false}
              data-autofocus={!provider || undefined}
              onChange={(event) => setAddress(event.target.value)}
            />
          </label>
        ) : null}
        {provider || !settings ? (
          <div className="agent-form-field">
            <span>
              <label htmlFor="agent-provider-key">API Key</label>
              {source?.keyUrl ? (
                <a href={source.keyUrl} target="_blank" rel="noreferrer">
                  获取 Key
                  <ExternalLink className="h-3 w-3" aria-hidden="true" />
                </a>
              ) : null}
            </span>
            <input
              ref={keyRef}
              id="agent-provider-key"
              type="password"
              className="orbit-field"
              value={key}
              placeholder={provider?.keyHint ? `··${provider.keyHint}` : ""}
              autoComplete="new-password"
              spellCheck={false}
              data-autofocus={(provider ? keyRefused : Boolean(preset)) || undefined}
              onChange={(event) => setKey(event.target.value)}
            />
          </div>
        ) : null}
        {settings ? (
          <>
            <AgentChoice overview={overview} settings={settings} onChange={setSettings} />
            <ModelChoice
              settings={settings}
              open={settings.models.length === 0}
              onChange={setSettings}
              onRefresh={provider ? () => void refresh() : undefined}
              refreshing={busy === "check"}
            />
          </>
        ) : null}
        {error ? <p className="agent-form-error" role="alert">{error}</p> : null}
      </form>
      {confirmDelete && provider ? (
        <ChatConfirmDialog
          label="删除供应商"
          title={`删除 ${provider.name}？`}
          description={linked.length
            ? `${overview.agents.filter((agent) => linked.includes(agent.id)).map((agent) => agent.name).join("、")} 会恢复接入前的配置。`
            : "保存的 Key 会一并删除。"}
          confirmLabel="删除"
          tone="danger"
          onCancel={() => setConfirmDelete(false)}
          onConfirm={() => {
            setConfirmDelete(false);
            void run("delete", async () => { onDeleted?.(await client.deleteAgentProvider(provider.id)); });
          }}
        />
      ) : null}
    </AgentDialog>
  );
}
