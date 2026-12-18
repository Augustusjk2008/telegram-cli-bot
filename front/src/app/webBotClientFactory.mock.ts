import { MockWebBotClient } from "../services/mockWebBotClient";
import type { WebBotClient } from "../services/webBotClient";

/** Client factory for test runs and mock builds; see `webBotClientFactory.ts`. */
export const usesMockWebBotClient: boolean = true;

export function createWebBotClient(): WebBotClient {
  return new MockWebBotClient();
}
