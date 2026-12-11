import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ChatScreen } from "../screens/ChatScreen";
import { MockWebBotClient } from "../services/mockWebBotClient";
import { RealWebBotClient } from "../services/realWebBotClient";
import { resolveAppearance } from "../theme/resolveAppearance";
import type { ThemeLibrary } from "../theme/types";
import { getBotIdentityTextStyle } from "../utils/botVisual";
import presetCatalog from "../../../bot/web/theme_presets.json";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe("OpenCode V2 frontend integration", () => {
  it("maps OpenCode bot creation, overview and atomic provider/model/effort selection in RealWebBotClient", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(Response.json({
        ok: true,
        data: {
          bot: { alias: "oc", cli_type: "opencode", status: "running", working_dir: "C:/workspace" },
        },
      }))
      .mockResolvedValueOnce(Response.json({
        ok: true,
        data: {
          cli_type: "opencode",
          params: { provider: "anthropic", model: "claude-sonnet-4-6", reasoning_effort: "high" },
          defaults: { provider: null, model: null, reasoning_effort: null },
          schema: { model: { type: "string", enum: ["none", "claude-sonnet-4-6"] } },
          provider_options: [
            { id: "openai", label: "openai", default_model: "gpt-6.2-sol" },
            { id: "anthropic", label: "anthropic", default_model: "claude-sonnet-4-6" },
          ],
          model_options_by_provider: {
            anthropic: [{ id: "claude-sonnet-4-6", label: "Claude Sonnet 4.6", reasoning_efforts: ["low", "medium", "high", "max"] }],
          },
          selected_provider: "anthropic",
          catalog_status: "ready",
          provider_changed: false,
          session_reset: false,
        },
      }));
    vi.stubGlobal("fetch", fetchMock);

    const client = new RealWebBotClient();
    const created = await client.addBot({
      alias: "oc",
      cliType: "opencode",
      cliPath: "",
      workingDir: "C:/workspace",
    });
    expect(created).toMatchObject({
      cliType: "opencode",
      cliPath: "opencode",
      executionMode: "cli",
    });
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toMatchObject({
      cli_type: "opencode",
      cli_path: "opencode",
    });

    const updated = await client.updateDeepSeekSelection("oc", {
      cliType: "opencode",
      provider: "anthropic",
      model: "claude-sonnet-4-6",
      reasoningEffort: "high",
    });
    expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({
      cli_type: "opencode",
      selection: {
        provider: "anthropic",
        model: "claude-sonnet-4-6",
        reasoning_effort: "high",
      },
    });
    expect(updated).toMatchObject({
      cliType: "opencode",
      selectedProvider: "anthropic",
    });
    expect(updated.providerChanged).toBeFalsy();
    expect(updated.sessionReset).toBeFalsy();
  });

  it("supports two-level Provider + Model + Reasoning Effort selection on ChatScreen without resetting the session", async () => {
    const user = userEvent.setup();
    const client = new MockWebBotClient();
    await client.updateBotCli("main", "opencode", "opencode");
    const updateSpy = vi.spyOn(client, "updateDeepSeekSelection");

    render(<ChatScreen botAlias="main" client={client} />);

    const providerSelect = await screen.findByRole("combobox", { name: "Provider" });
    expect(providerSelect).toHaveValue("openai");

    await user.selectOptions(providerSelect, "anthropic");

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith("main", expect.objectContaining({
        cliType: "opencode",
        provider: "anthropic",
        model: "claude-sonnet-4-6",
      }));
    });
    expect(providerSelect).toHaveValue("anthropic");
    // OpenCode sessions support switching providers across turns without showing a session-reset notice.
    expect(screen.queryByTestId("deepseek-selection-notice")).not.toBeInTheDocument();

    const modelSelect = screen.getByRole("combobox", { name: "模型" });
    await user.selectOptions(modelSelect, "claude-opus-4-6");
    await waitFor(() => {
      expect(updateSpy).toHaveBeenLastCalledWith("main", expect.objectContaining({
        cliType: "opencode",
        provider: "anthropic",
        model: "claude-opus-4-6",
      }));
    });
  });

  it("renders OpenCode identity as black on light themes and white on dark themes", () => {
    expect(getBotIdentityTextStyle("opencode")).toEqual({
      color: "var(--identity-opencode, var(--text))",
    });

    const library = presetCatalog as unknown as ThemeLibrary;
    for (const theme of library.themes) {
      const resolved = resolveAppearance(theme);
      expect(resolved.cssVariables["--identity-opencode"], theme.name).toBe(
        theme.appearance.colors.scheme === "dark" ? "#FFFFFFFF" : "#111111FF",
      );
    }

    const withoutOverride = {
      ...library.themes[0],
      appearance: {
        ...library.themes[0].appearance,
        colors: {
          ...library.themes[0].appearance.colors,
          overrides: Object.fromEntries(
            Object.entries(library.themes[0].appearance.colors.overrides).filter(([key]) => key !== "identity.opencode"),
          ),
        },
      },
    };
    const fallbackResolved = resolveAppearance(withoutOverride);
    expect(fallbackResolved.cssVariables["--identity-opencode"]).toBe(fallbackResolved.cssVariables["--text"]);
  });
});
