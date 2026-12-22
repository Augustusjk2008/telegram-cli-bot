import { clsx } from "clsx";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import type { PluginConfigField, PluginSummary, PluginUpdateInput } from "../../services/types";
import { SettingsSwitch } from "../SettingsSection";
import { pluginButtonClass, pluginFieldClassName } from "./PluginListParts";

type Props = {
  plugin: PluginSummary;
  disabled?: boolean;
  /** Shown at the start of the row that ends with the save button. */
  footerStart?: ReactNode;
  onSubmit: (input: PluginUpdateInput) => void;
};

function fieldDefault(field: PluginConfigField) {
  if (typeof field.default !== "undefined") {
    return field.default;
  }
  if (field.type === "boolean") {
    return false;
  }
  return "";
}

function buildInitialDraft(plugin: PluginSummary) {
  const draft: Record<string, unknown> = {};
  for (const section of plugin.configSchema?.sections || []) {
    for (const field of section.fields) {
      draft[field.key] = plugin.config?.[field.key] ?? fieldDefault(field);
    }
  }
  return draft;
}

function validateField(field: PluginConfigField, value: unknown) {
  if (field.type === "boolean") {
    return { ok: true as const, value: Boolean(value) };
  }
  if (field.type === "string") {
    return { ok: true as const, value: String(value ?? "") };
  }
  if (field.type === "select") {
    const options = new Set(field.options.map((option) => option.value));
    const next = String(value ?? "");
    if (!options.has(next)) {
      return { ok: false as const, message: `${field.label} 选项无效` };
    }
    return { ok: true as const, value: next };
  }
  const raw = String(value ?? "").trim();
  const numeric = raw === "" ? Number.NaN : Number(raw);
  if (!Number.isFinite(numeric)) {
    return { ok: false as const, message: `${field.label} 必须是数字` };
  }
  if (typeof field.minimum === "number" && numeric < field.minimum) {
    return { ok: false as const, message: `${field.label} 不能小于 ${field.minimum}` };
  }
  if (typeof field.maximum === "number" && numeric > field.maximum) {
    return { ok: false as const, message: `${field.label} 不能大于 ${field.maximum}` };
  }
  return { ok: true as const, value: field.type === "integer" ? Math.trunc(numeric) : numeric };
}

type FieldProps = {
  field: PluginConfigField;
  value: unknown;
  disabled: boolean;
  onChange: (value: unknown) => void;
};

function ConfigFieldControl({ field, value, disabled, onChange }: FieldProps) {
  if (field.type === "boolean") {
    return (
      <SettingsSwitch
        checked={Boolean(value)}
        disabled={disabled}
        onChange={(event) => onChange(event.currentTarget.checked)}
        aria-label={field.label}
      />
    );
  }
  if (field.type === "select") {
    return (
      <select
        value={String(value ?? "")}
        disabled={disabled}
        onChange={(event) => onChange(event.currentTarget.value)}
        className={clsx(pluginFieldClassName, "min-w-24 max-w-[55%]")}
        aria-label={field.label}
      >
        {field.options.map((option) => (
          <option key={option.value} value={option.value}>{option.label}</option>
        ))}
      </select>
    );
  }
  const numeric = field.type !== "string";
  return (
    <input
      type={numeric ? "number" : "text"}
      value={String(value ?? "")}
      disabled={disabled}
      min={numeric ? field.minimum : undefined}
      max={numeric ? field.maximum : undefined}
      step={numeric ? field.step : undefined}
      placeholder={field.placeholder}
      onChange={(event) => onChange(event.currentTarget.value)}
      className={clsx(pluginFieldClassName, numeric ? "w-24 shrink-0 pointer-coarse:w-28" : "w-full")}
      aria-label={field.label}
    />
  );
}

export function PluginConfigForm({ plugin, disabled = false, footerStart, onSubmit }: Props) {
  const [draft, setDraft] = useState<Record<string, unknown>>(() => buildInitialDraft(plugin));
  const [error, setError] = useState("");

  useEffect(() => {
    setDraft(buildInitialDraft(plugin));
    setError("");
  }, [plugin]);

  const sections = useMemo(() => plugin.configSchema?.sections || [], [plugin.configSchema]);
  if (!plugin.configSchema || sections.length === 0) {
    return null;
  }

  function save() {
    const nextConfig: Record<string, unknown> = {};
    for (const section of sections) {
      for (const field of section.fields) {
        const result = validateField(field, draft[field.key]);
        if (!result.ok) {
          setError(result.message);
          return;
        }
        nextConfig[field.key] = result.value;
      }
    }
    setError("");
    onSubmit({ config: nextConfig });
  }

  return (
    <div className="space-y-2.5">
      {sections.map((section, index) => {
        // The form title shares the first section's line.
        const heading = [index === 0 ? plugin.configSchema?.title : "", section.title].filter(Boolean).join(" · ");
        return (
          <div key={section.id} className="space-y-1.5 border-t border-[var(--workbench-hairline)] pt-2">
            {heading ? <h3 className="text-[11px] font-semibold leading-4 text-[var(--muted)]">{heading}</h3> : null}
            {section.description ? <p className="text-[11px] leading-4 text-[var(--muted)]">{section.description}</p> : null}
            <div className="grid grid-cols-[minmax(0,1fr)] gap-x-6 gap-y-1.5 @2xl:grid-cols-2">
              {section.fields.map((field) => (
                <label
                  key={field.key}
                  className={field.type === "string"
                    ? "grid min-w-0 gap-1 @2xl:col-span-full @2xl:grid-cols-[minmax(0,1fr)_minmax(0,2fr)] @2xl:items-center @2xl:gap-3"
                    : "flex min-h-7 min-w-0 items-center justify-between gap-3"}
                >
                  <span className="min-w-0 text-xs leading-4 text-[var(--text)]">
                    {field.label}
                    {field.description ? <span className="block text-[11px] text-[var(--muted)]">{field.description}</span> : null}
                  </span>
                  <ConfigFieldControl
                    field={field}
                    value={draft[field.key]}
                    disabled={disabled}
                    onChange={(value) => setDraft((current) => ({ ...current, [field.key]: value }))}
                  />
                </label>
              ))}
            </div>
          </div>
        );
      })}

      <div className="flex min-w-0 items-center gap-2">
        {footerStart}
        <p role="alert" className="min-w-0 flex-1 text-right text-[11px] leading-4 text-[var(--danger)]">{error}</p>
        <button type="button" disabled={disabled} onClick={save} className={clsx(pluginButtonClass("solid"), "px-3")} aria-label={`保存 ${plugin.name} 设置`}>
          保存
        </button>
      </div>
    </div>
  );
}
