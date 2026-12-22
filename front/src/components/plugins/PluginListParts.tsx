import { clsx } from "clsx";
import { ChevronDown, LoaderCircle, Search } from "lucide-react";
import { useId, type ReactNode } from "react";

/*
 * Building blocks shared by the installed list and the plugin market. The page is a size container
 * (see PluginsScreen), so everything here adapts to the pane width rather than to the window.
 * Touch screens get taller controls, and 16px fields because iOS zooms into smaller ones.
 */

const focusRing = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--workbench-focus-ring)]";

type ButtonTone = "plain" | "soft" | "solid" | "ghost" | "danger" | "solid-danger";

const buttonToneClass: Record<ButtonTone, string> = {
  plain: "border-[var(--workbench-hairline)] bg-[var(--workbench-panel-elevated-bg)] text-[var(--text)] hover:border-[var(--workbench-hover-border)] hover:bg-[var(--workbench-hover-bg)]",
  soft: "border-transparent bg-[var(--accent-soft)] text-[var(--accent)] hover:bg-[var(--accent-soft-strong)]",
  solid: "tcb-solid-accent border-transparent hover:opacity-90",
  ghost: "border-transparent text-[var(--text)] hover:bg-[var(--workbench-hover-bg)]",
  danger: "border-transparent text-[var(--muted)] hover:bg-[var(--feedback-error-background-subtle)] hover:text-[var(--feedback-error-text-strong)]",
  "solid-danger": "tcb-solid-danger border-transparent hover:opacity-90",
};

export function pluginButtonClass(tone: ButtonTone = "plain") {
  return clsx(
    "inline-flex h-7 min-w-7 shrink-0 items-center justify-center gap-1 whitespace-nowrap rounded-[var(--radius-control)] border px-1.5 text-xs font-medium transition-colors disabled:pointer-events-none disabled:opacity-50 pointer-coarse:h-9 pointer-coarse:min-w-9",
    buttonToneClass[tone],
    focusRing,
  );
}

export const pluginFieldClassName = clsx(
  "h-7 min-w-0 rounded-[var(--radius-control)] border border-[var(--workbench-hairline)] bg-[var(--bg)] px-2 text-xs text-[var(--text)] outline-none transition-colors",
  "placeholder:text-xs placeholder:text-[var(--muted)] hover:border-[var(--workbench-hover-border)] focus:border-[var(--accent-outline)] focus:ring-2 focus:ring-[var(--workbench-focus-ring)] disabled:opacity-60",
  "pointer-coarse:h-9 pointer-coarse:text-base",
);

type Tone = "neutral" | "info" | "success" | "warning" | "danger";

const toneClass: Record<Tone, string> = {
  neutral: "bg-[var(--fill-subtle)] text-[var(--muted)]",
  info: "bg-[var(--status-info-bg)] text-[var(--status-info)]",
  success: "bg-[var(--status-success-bg)] text-[var(--status-success)]",
  warning: "bg-[var(--status-warning-bg)] text-[var(--status-warning)]",
  danger: "bg-[var(--status-danger-bg)] text-[var(--status-danger)]",
};

export function PluginTag({ tone = "neutral", title, children }: { tone?: Tone; title?: string; children: ReactNode }) {
  return (
    <span title={title} className={clsx("inline-flex h-4 shrink-0 items-center rounded-[4px] px-1 text-[10px] font-medium", toneClass[tone])}>
      {children}
    </span>
  );
}

/** A full-width band between the toolbar and the list. */
export function PluginStrip({ tone, role, children }: { tone: Tone; role?: string; children: ReactNode }) {
  return (
    <div role={role} className={clsx("flex min-h-9 shrink-0 items-center gap-2 border-b border-[var(--workbench-hairline)] px-2.5 py-1 text-xs leading-4", toneClass[tone])}>
      {children}
    </div>
  );
}

type ToolbarProps<Value extends string> = {
  query: string;
  onQueryChange: (query: string) => void;
  searchLabel: string;
  searchHint: string;
  filterLabel: string;
  filters: Array<{ value: Value; label: string; count?: number }>;
  filter: Value;
  onFilterChange: (filter: NoInfer<Value>) => void;
};

/** Search and status filter on one line; the filter wraps below the field only in a very narrow pane. */
export function PluginListToolbar<Value extends string>({
  query,
  onQueryChange,
  searchLabel,
  searchHint,
  filterLabel,
  filters,
  filter,
  onFilterChange,
}: ToolbarProps<Value>) {
  return (
    <div className="flex shrink-0 flex-wrap items-center gap-1.5 border-b border-[var(--workbench-hairline)] px-2.5 py-1.5">
      <label className="relative flex min-w-0 flex-[1_1_5rem] items-center">
        <Search className="pointer-events-none absolute left-2 h-3.5 w-3.5 text-[var(--muted)]" aria-hidden="true" />
        <input
          type="search"
          value={query}
          onChange={(event) => onQueryChange(event.target.value)}
          placeholder="搜索插件"
          title={searchHint}
          aria-label={searchLabel}
          className={clsx(pluginFieldClassName, "w-full text-ellipsis pl-7")}
        />
      </label>
      <div role="radiogroup" aria-label={filterLabel} className="inline-flex h-7 shrink-0 items-center gap-0.5 rounded-[var(--radius-control)] bg-[var(--fill-subtle)] p-0.5 pointer-coarse:h-9">
        {filters.map((item) => (
          <button
            key={item.value}
            type="button"
            role="radio"
            aria-checked={filter === item.value}
            onClick={() => onFilterChange(item.value)}
            className={clsx(
              "inline-flex h-full items-center gap-1 rounded-[calc(var(--radius-control)-2px)] px-1 text-[11px] font-medium transition-colors @min-[16rem]:px-1.5",
              filter === item.value
                ? "bg-[var(--fill-pressed)] text-[var(--text)]"
                : "text-[var(--muted)] hover:text-[var(--text)]",
              focusRing,
            )}
          >
            {item.label}
            {item.count ? <span className="tabular-nums opacity-75">{item.count}</span> : null}
          </button>
        ))}
      </div>
    </div>
  );
}

/** One column in the sidebar and on phones, more once a row still has room for its text. */
export function PluginList({ label, children }: { label: string; children: ReactNode }) {
  return (
    // Rows draw their right and bottom edges; the margin pushes the last column's edge out of view.
    <ul aria-label={label} className="-mr-px grid grid-flow-row-dense grid-cols-1 @2xl:grid-cols-2 @5xl:grid-cols-3 @7xl:grid-cols-4">
      {children}
    </ul>
  );
}

export function PluginListMessage({ busy = false, danger = false, children }: { busy?: boolean; danger?: boolean; children: ReactNode }) {
  return (
    <div className={clsx("flex flex-wrap items-center justify-center gap-2 px-4 py-10 text-center text-xs leading-5", danger ? "text-[var(--danger)]" : "text-[var(--muted)]")}>
      {busy ? <LoaderCircle className="h-3.5 w-3.5 animate-spin" aria-hidden="true" /> : null}
      {children}
    </div>
  );
}

type RowProps = {
  testId: string;
  icon: ReactNode;
  name: string;
  tags?: ReactNode;
  version?: string;
  /** What an update would change; leads the second line. */
  change?: string;
  summary: string;
  extensions: string[];
  muted?: boolean;
  expanded: boolean;
  onToggle: () => void;
  /** Controls at the end of the row; they stay clickable above the row's own toggle. */
  trailing?: ReactNode;
  children: ReactNode;
};

/** Two lines per plugin. The whole row toggles the details, which open across the full width below it. */
export function PluginListRow({
  testId,
  icon,
  name,
  tags,
  version = "",
  change = "",
  summary,
  extensions,
  muted = false,
  expanded,
  onToggle,
  trailing,
  children,
}: RowProps) {
  const id = useId();
  return (
    <li
      aria-labelledby={`${id}-name`}
      data-testid={testId}
      className={clsx(
        "min-w-0 border-b border-r border-[var(--workbench-hairline)]",
        expanded && "col-span-full bg-[var(--fill-subtle)] shadow-[inset_2px_0_0_var(--accent)]",
      )}
    >
      {/* The toggle covers the row: above the faded icon and the turned chevron, below the row's own controls. */}
      <div className={clsx("relative isolate flex min-w-0 items-start px-2.5 py-2 transition-colors", !expanded && "hover:bg-[var(--workbench-hover-bg)]")}>
        <button
          type="button"
          aria-expanded={expanded}
          aria-controls={expanded ? `${id}-details` : undefined}
          aria-describedby={summary ? `${id}-summary` : undefined}
          aria-label={`${expanded ? "收起" : "展开"} ${name}`}
          title={expanded ? undefined : [[name, version].filter(Boolean).join(" "), summary, extensions.join(" ")].filter(Boolean).join("\n")}
          onClick={onToggle}
          className="absolute inset-0 z-[1] focus-visible:outline-offset-[-2px]!"
        />
        {icon}
        <div className="ml-2.5 mr-2 min-w-0 flex-1 text-[var(--muted)]">
          {/* Wrapped items are clipped, so whatever does not fit disappears before the name has to shrink. */}
          <div className="flex h-4 flex-wrap items-center gap-x-1.5 overflow-hidden text-[11px] leading-4">
            <h2 id={`${id}-name`} className={clsx("max-w-full truncate text-[13px] font-semibold", muted ? "text-[var(--muted)]" : "text-[var(--text)]")}>{name}</h2>
            {tags}
            {version ? <span className="tabular-nums @max-[22rem]:hidden">{version}</span> : null}
            {extensions.length > 0 && !expanded ? (
              // A clamp ends after a whole file type, where an ellipsis would cut into one.
              <span className="line-clamp-1 min-w-0 flex-[1_1_2rem] font-mono text-[10.5px]">{extensions.join(" ")}</span>
            ) : null}
          </div>
          <p id={`${id}-summary`} className={clsx("text-[11.5px] leading-4", !expanded && "truncate")}>
            {change ? <span className="mr-1.5 tabular-nums text-[var(--status-info)]">{change}</span> : null}
            {summary}
          </p>
        </div>
        {trailing ? <div className="relative z-[2] flex h-8 shrink-0 items-center gap-2">{trailing}</div> : null}
        <ChevronDown className={clsx("ml-1.5 h-8 w-3 shrink-0 text-[var(--muted)] transition-transform", expanded && "rotate-180")} aria-hidden="true" />
      </div>
      {expanded ? <div id={`${id}-details`} className="space-y-2.5 px-2.5 pb-2.5 text-xs">{children}</div> : null}
    </li>
  );
}

export type PluginFact = { label: string; value: ReactNode };

export function PluginFacts({ facts }: { facts: PluginFact[] }) {
  return (
    <dl className="grid grid-cols-[minmax(0,1fr)] gap-x-6 gap-y-1 text-[11px] leading-4 @2xl:grid-cols-2">
      {facts.filter((fact) => fact.value).map((fact) => (
        <div key={fact.label} className="flex min-w-0 gap-2.5">
          <dt className="w-12 shrink-0 text-[var(--muted)]">{fact.label}</dt>
          <dd className="min-w-0 flex-1 break-words text-[var(--text)]">{fact.value}</dd>
        </div>
      ))}
    </dl>
  );
}
