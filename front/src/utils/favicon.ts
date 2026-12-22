import { withPublicBase } from "./publicBase";

/** What the browser tab's icon says about the agents. */
export type FaviconStatus = "idle" | "running" | "done";

const ICONS: Record<FaviconStatus, string> = {
  idle: "/assets/app-logo-classic.svg",
  running: "/assets/app-logo-classic-running.svg",
  done: "/assets/app-logo-classic-done.svg",
};

let current: FaviconStatus = "idle";

/** Sets the tab icon. Without an argument it applies the current one again, as every theme change does. */
export function applyFavicon(status: FaviconStatus = current) {
  current = status;
  document.querySelector<HTMLLinkElement>("link[data-theme-favicon]")?.setAttribute("href", withPublicBase(ICONS[status]));
}
