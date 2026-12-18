import { RealWebBotClient } from "../services/realWebBotClient";
import type { WebBotClient } from "../services/webBotClient";

/**
 * Production client factory. Test runs and mock builds (`VITE_USE_MOCK=true`) resolve
 * `./webBotClientFactory` to `webBotClientFactory.mock.ts` through an alias in
 * `vite.config.ts`, so the mock client never enters the production bundle.
 */
export const usesMockWebBotClient: boolean = false;

export function createWebBotClient(): WebBotClient {
  return new RealWebBotClient();
}
