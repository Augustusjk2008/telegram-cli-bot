// Ctrl/Cmd+S would open the browser's "Save page" dialog, which is never useful for this app.
// Listen in the capture phase so components that stop propagation are covered too; the event
// still propagates, so the file editor keeps saving on the same shortcut. Shifted or Alt
// variants keep their browser meaning (for example Firefox screenshots).
export function isBrowserSaveShortcut(event: KeyboardEvent) {
  return (event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey && event.key.toLowerCase() === "s";
}

export function installBrowserSaveShortcutGuard(target: Window = window) {
  const onKeyDown = (event: KeyboardEvent) => {
    if (isBrowserSaveShortcut(event)) event.preventDefault();
  };
  target.addEventListener("keydown", onKeyDown, true);
  return () => target.removeEventListener("keydown", onKeyDown, true);
}
