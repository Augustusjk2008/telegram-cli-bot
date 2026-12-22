import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { LoomApp } from "../loom/LoomApp";
import { createWebBotClient } from "./webBotClientFactory";

/** Starts the experimental interface at `/loom`; the classic app is not mounted then. */
export function mountLoom(root: HTMLElement) {
  createRoot(root).render(<StrictMode><LoomApp createClient={createWebBotClient} /></StrictMode>);
}
