import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { HouseApp } from "../house/HouseApp";
import { createWebBotClient } from "./webBotClientFactory";

/** Starts the experimental interface at `/house`; the classic app is not mounted then. */
export function mountHouse(root: HTMLElement) {
  createRoot(root).render(<StrictMode><HouseApp createClient={createWebBotClient} /></StrictMode>);
}
