import { AlertTriangle } from "lucide-react";
import type { BotSummary, Capability, RegisterCodeGrant } from "../../services/types";
import { botDisplayName } from "../../utils/botDisplayName";

export const ACCOUNT_CAPABILITY_OPTIONS: Array<{ id: Capability; label: string }> = [
  { id: "chat_send", label: "聊天" },
  { id: "read_file_content", label: "读文件" },
  { id: "inline_completion", label: "AI 补全" },
  { id: "write_files", label: "写文件" },
  { id: "terminal_exec", label: "终端" },
  { id: "debug_exec", label: "调试" },
  { id: "git_ops", label: "Git" },
  { id: "manage_bots", label: "管理智能体" },
  { id: "create_workdir_directory", label: "新建工作目录" },
  { id: "run_plugins", label: "运行插件" },
  { id: "run_benchmarks", label: "运行模型评测" },
  { id: "run_unsafe_cli", label: "高风险 CLI" },
  { id: "admin_ops", label: "管理操作" },
  { id: "manage_register_codes", label: "邀请码/用户" },
];

/** Read-only member set every invite grants; it is always included and not toggleable. */
export const REGISTER_CODE_BASE_CAPABILITIES: Capability[] = [
  "view_bots",
  "view_bot_status",
  "view_file_tree",
  "mutate_browse_state",
  "view_chat_history",
  "view_chat_trace",
  "read_file_content",
  "view_plugins",
];

// Invites can never grant code/user management.
const REGISTER_CODE_CAPABILITY_OPTIONS = ACCOUNT_CAPABILITY_OPTIONS.filter(
  (option) => option.id !== "manage_register_codes" && !REGISTER_CODE_BASE_CAPABILITIES.includes(option.id),
);

export const REGISTER_CODE_PRESETS: Array<{ id: string; label: string; capabilities: Capability[] }> = [
  { id: "readonly", label: "只读", capabilities: [] },
  { id: "collaborator", label: "协作者", capabilities: ["chat_send"] },
  {
    id: "developer",
    label: "开发者",
    capabilities: [
      "chat_send",
      "inline_completion",
      "write_files",
      "terminal_exec",
      "debug_exec",
      "git_ops",
      "create_workdir_directory",
      "run_plugins",
    ],
  },
];

export const DEFAULT_REGISTER_CODE_PRESET = "collaborator";

/** Capabilities on top of the base set; `allowedBots === null` means "the main Bot" until edited. */
export type RegisterCodeGrantDraft = {
  extraCapabilities: Capability[];
  allowedBots: string[] | null;
};

function orderedExtras(capabilities: Iterable<Capability>): Capability[] {
  const selected = new Set(capabilities);
  return REGISTER_CODE_CAPABILITY_OPTIONS.map((option) => option.id).filter((id) => selected.has(id));
}

export function presetExtras(presetId: string, allowed?: (capability: Capability) => boolean): Capability[] {
  const preset = REGISTER_CODE_PRESETS.find((item) => item.id === presetId);
  return orderedExtras((preset?.capabilities || []).filter((id) => !allowed || allowed(id)));
}

export function createRegisterCodeGrantDraft(allowed?: (capability: Capability) => boolean): RegisterCodeGrantDraft {
  return { extraCapabilities: presetExtras(DEFAULT_REGISTER_CODE_PRESET, allowed), allowedBots: null };
}

export function grantToDraft(grant: RegisterCodeGrant | null): RegisterCodeGrantDraft {
  return {
    extraCapabilities: orderedExtras(grant?.capabilities || []),
    allowedBots: grant ? [...grant.allowedBots] : [],
  };
}

export function mainBotAliases(bots: BotSummary[]): string[] {
  return bots.filter((bot) => bot.isMain).map((bot) => bot.alias);
}

export function draftBots(draft: RegisterCodeGrantDraft, bots: BotSummary[]): string[] {
  return draft.allowedBots ?? mainBotAliases(bots);
}

export function draftToGrant(draft: RegisterCodeGrantDraft, bots: BotSummary[]): RegisterCodeGrant {
  return {
    capabilities: [...REGISTER_CODE_BASE_CAPABILITIES, ...orderedExtras(draft.extraCapabilities)],
    allowedBots: [...draftBots(draft, bots)],
  };
}

function matchingPreset(extras: Capability[]) {
  const key = orderedExtras(extras).join(",");
  return REGISTER_CODE_PRESETS.find((preset) => orderedExtras(preset.capabilities).join(",") === key);
}

/** One-line summary of a code's grant for the invite list. */
export function describeRegisterCodeGrant(grant: RegisterCodeGrant | null, bots: BotSummary[]): string {
  if (!grant) {
    return "权限: 只读（旧邀请码） · Bot: 无";
  }
  const extras = orderedExtras(grant.capabilities);
  const preset = matchingPreset(extras);
  const labels = extras.map((id) => ACCOUNT_CAPABILITY_OPTIONS.find((option) => option.id === id)?.label || id);
  const capabilities = preset
    ? `${preset.label}${labels.length ? `（${labels.join("、")}）` : ""}`
    : `只读 + ${labels.join("、")}`;
  const botNames = grant.allowedBots.map((alias) => {
    const bot = bots.find((item) => item.alias === alias);
    return bot ? botDisplayName(bot) : alias;
  });
  return `权限: ${capabilities} · Bot: ${botNames.length ? botNames.join("、") : "无"}`;
}

type Props = {
  labelPrefix: string;
  draft: RegisterCodeGrantDraft;
  onChange: (draft: RegisterCodeGrantDraft) => void;
  bots: BotSummary[];
  /** Capabilities the viewer may not grant; the host rejects them anyway. */
  isCapabilityGrantable?: (capability: Capability) => boolean;
  disabled?: boolean;
};

export function RegisterCodeGrantEditor({ labelPrefix, draft, onChange, bots, isCapabilityGrantable, disabled }: Props) {
  const grantable = (capability: Capability) => !isCapabilityGrantable || isCapabilityGrantable(capability);
  const activePreset = matchingPreset(draft.extraCapabilities);
  const selectedBots = draftBots(draft, bots);

  const toggleCapability = (capability: Capability, enabled: boolean) => {
    const next = enabled
      ? [...draft.extraCapabilities, capability]
      : draft.extraCapabilities.filter((item) => item !== capability);
    onChange({ ...draft, extraCapabilities: orderedExtras(next) });
  };

  const toggleBot = (alias: string, enabled: boolean) => {
    const next = enabled ? [...selectedBots, alias] : selectedBots.filter((item) => item !== alias);
    onChange({ ...draft, allowedBots: Array.from(new Set(next)) });
  };

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm text-[var(--text)]">权限预设</span>
        <div className="orbit-segmented" role="group" aria-label={`${labelPrefix}权限预设`}>
          {REGISTER_CODE_PRESETS.map((preset) => (
            <button
              key={preset.id}
              type="button"
              aria-pressed={activePreset?.id === preset.id}
              disabled={disabled}
              onClick={() => onChange({ ...draft, extraCapabilities: presetExtras(preset.id, grantable) })}
              className="h-7 px-3 text-xs"
            >
              {preset.label}
            </button>
          ))}
        </div>
        {activePreset ? null : <span className="text-xs text-[var(--muted)]">自定义</span>}
      </div>
      <p className="admin-group-caption">账号能力（始终包含查看 Bot、文件树、聊天记录、读文件等只读能力）</p>
      <div className="admin-toggle-grid">
        {REGISTER_CODE_CAPABILITY_OPTIONS.map((capability) => {
          const checked = draft.extraCapabilities.includes(capability.id);
          return (
            <label key={capability.id} className="admin-permission-toggle">
              <input
                className="admin-permission-toggle-input"
                type="checkbox"
                aria-label={`${labelPrefix}账号能力 ${capability.label}`}
                checked={checked}
                disabled={disabled || (!checked && !grantable(capability.id))}
                onChange={(event) => toggleCapability(capability.id, event.target.checked)}
              />
              <span className="admin-permission-toggle-label" title={capability.label}>{capability.label}</span>
            </label>
          );
        })}
      </div>
      {draft.extraCapabilities.includes("run_benchmarks") ? (
        <p className="admin-tint px-3 py-2 text-xs" data-tone="warning">
          模型评测会消耗模型额度或余额，需要同时授予聊天权限和本地 Bot 访问权限。
        </p>
      ) : null}
      {draft.extraCapabilities.includes("run_unsafe_cli") ? (
        <p className="admin-tint px-3 py-2 text-xs" data-tone="warning">
          高风险 CLI 允许新账号以跳过审批（yolo）等不安全参数运行智能体，请只发给可信的人。
        </p>
      ) : null}
      <p className="admin-group-caption">可操作 Bot</p>
      {bots.length ? (
        <div className="admin-toggle-grid">
          {bots.map((bot) => (
            <label key={bot.alias} className="admin-permission-toggle">
              <input
                className="admin-permission-toggle-input"
                type="checkbox"
                aria-label={`${labelPrefix}可操作 Bot ${bot.alias}`}
                checked={selectedBots.includes(bot.alias)}
                disabled={disabled}
                onChange={(event) => toggleBot(bot.alias, event.target.checked)}
              />
              <span className="admin-permission-toggle-label" title={bot.alias}>{botDisplayName(bot)}</span>
              {bot.isMain ? <span className="orbit-chip">主 Bot</span> : null}
            </label>
          ))}
        </div>
      ) : null}
      {selectedBots.length ? null : (
        <p className="flex items-center gap-1.5 text-xs text-[var(--status-warning)]" role="status">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
          未选择 Bot：注册后看不到任何内容
        </p>
      )}
    </div>
  );
}
