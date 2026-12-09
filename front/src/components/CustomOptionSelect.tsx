import { useEffect, useRef, useState } from "react";

/** Sentinel option meaning "type my own value". Never sent to the host. */
export const CUSTOM_OPTION_VALUE = "__custom__";
/** Legacy sentinel the host adds to model/effort lists for "the CLI's own default". */
const LEGACY_DEFAULT_VALUE = "none";

export type CustomOption = { value: string; label?: string; title?: string };

export function isLegacyDefaultOption(value: string) {
  return value.trim().toLowerCase() === LEGACY_DEFAULT_VALUE;
}

/** Maps the host's "none" placeholder onto the empty "no explicit choice" value. */
export function normalizeCustomValue(value: unknown) {
  const text = typeof value === "string" ? value.trim() : "";
  return isLegacyDefaultOption(text) ? "" : text;
}

type Props = {
  /** Accessible name of the dropdown, e.g. "模型" or "思考深度". */
  label: string;
  value: string;
  options: CustomOption[];
  disabled?: boolean;
  /** Shown in the free-text box while it is empty; an empty value keeps the CLI's own default. */
  placeholder?: string;
  title?: string;
  /** Called with the chosen option, or with the trimmed custom text ("" clears the choice). */
  onCommit: (value: string) => void;
  /** Id used when a surrounding `<label htmlFor>` names the dropdown. */
  id?: string;
  /** When set (or with an adornment) the dropdown sits in a wrapper span carrying this class. */
  className?: string;
  /** Replaces `className` while the text box is open, e.g. to leave the width to the box. */
  customClassName?: string;
  selectClassName?: string;
  inputClassName?: string;
  /** Rendered after the dropdown, e.g. a chevron icon inside a relatively positioned wrapper. */
  selectAdornment?: React.ReactNode;
  /** Accessible name of the text box; defaults to `自定义${label}`. */
  inputLabel?: string;
};

/**
 * A dropdown of known values whose last entry is "自定义…": choosing it reveals a text box that
 * accepts any model name or thinking depth. The host's "none" placeholder is never listed.
 * Without known options only the text box is shown.
 */
export function CustomOptionSelect({
  label,
  value,
  options,
  disabled,
  placeholder = "留空使用 CLI 默认",
  title,
  onCommit,
  id,
  className,
  customClassName,
  selectClassName,
  inputClassName,
  selectAdornment,
  inputLabel,
}: Props) {
  const known = options.filter((option) => !isLegacyDefaultOption(option.value));
  const current = normalizeCustomValue(value);
  const isKnown = known.some((option) => option.value === current);
  const [customChosen, setCustomChosen] = useState(false);
  const [draft, setDraft] = useState(current);
  const inputRef = useRef<HTMLInputElement>(null);
  const focusOnCustomRef = useRef(false);
  const custom = customChosen || !isKnown;
  const onlyText = known.length === 0;

  useEffect(() => {
    setDraft(current);
    if (isKnown) setCustomChosen(false);
  }, [current, isKnown]);

  useEffect(() => {
    if (custom && focusOnCustomRef.current) {
      focusOnCustomRef.current = false;
      inputRef.current?.focus();
      inputRef.current?.select();
    }
  }, [custom]);

  function commitDraft() {
    const next = draft.trim();
    if (next !== current) onCommit(next);
  }

  const input = (
    <input
      ref={inputRef}
      type="text"
      aria-label={onlyText ? label : inputLabel || `自定义${label}`}
      title={onlyText ? title || label : `自定义${label}`}
      value={draft}
      placeholder={placeholder}
      disabled={disabled}
      autoComplete="off"
      spellCheck={false}
      onChange={(event) => setDraft(event.target.value)}
      onBlur={commitDraft}
      onKeyDown={(event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          commitDraft();
        } else if (event.key === "Escape") {
          setDraft(current);
        }
      }}
      className={inputClassName}
    />
  );
  if (onlyText) return input;

  const select = (
    <select
      id={id}
      aria-label={label}
      title={title || label}
      value={custom ? CUSTOM_OPTION_VALUE : current}
      disabled={disabled}
      onChange={(event) => {
        const next = event.target.value;
        if (next === CUSTOM_OPTION_VALUE) {
          // Start from the current value, so leaving the box untouched changes nothing.
          focusOnCustomRef.current = true;
          setCustomChosen(true);
          setDraft(current);
          return;
        }
        setCustomChosen(false);
        onCommit(next);
      }}
      className={selectClassName}
    >
      {known.map((option) => (
        <option key={option.value} value={option.value} title={option.title}>
          {option.label || option.value}
        </option>
      ))}
      <option value={CUSTOM_OPTION_VALUE}>自定义…</option>
    </select>
  );

  return (
    <>
      {className || selectAdornment ? (
        <span className={custom && customClassName ? customClassName : className}>
          {select}
          {selectAdornment}
        </span>
      ) : select}
      {custom ? input : null}
    </>
  );
}
