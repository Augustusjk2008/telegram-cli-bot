import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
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
            anthropic: [
              { id: "claude-sonnet-4-6", label: "Claude Sonnet 4.6", reasoning_efforts: ["low", "medium", "high", "max"] },
              { id: "plain", reasoning_efforts: [] },
              "unknown",
            ],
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

    const updated = await client.updateCliSelection("oc", {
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
    // A model without any depth is not one whose depths nobody knows.
    expect(updated.modelOptionsByProvider?.anthropic.map((model) => model.reasoningEfforts)).toEqual([
      ["low", "medium", "high", "max"], [], undefined,
    ]);
  });

  it("supports two-level Provider + Model + Reasoning Effort selection on ChatScreen", async () => {
    const user = userEvent.setup();
    const client = new MockWebBotClient();
    await client.updateBotCli("main", "opencode", "opencode");
    const updateSpy = vi.spyOn(client, "updateCliSelection");

    render(<ChatScreen botAlias="main" client={client} />);

    const providerSelect = await screen.findByRole("combobox", { name: "供应商" });
    expect(providerSelect).toHaveValue("openai");

    await user.selectOptions(providerSelect, "anthropic");

    // OpenCode names no usual depth: an empty one is the model's own, and the first of the list the weakest.
    const thinkingSelect = screen.getByRole("combobox", { name: "思考深度" });
    await waitFor(() => expect(providerSelect).toHaveValue("anthropic"));
    expect(updateSpy).toHaveBeenLastCalledWith("main", {
      cliType: "opencode", provider: "anthropic", model: "claude-sonnet-4-6", reasoningEffort: null,
    });
    await user.selectOptions(thinkingSelect, "high");
    await waitFor(() => expect(thinkingSelect).toHaveValue("high"));
    await user.selectOptions(providerSelect, "openai");
    await waitFor(() => expect(providerSelect).toHaveValue("openai"));
    expect(updateSpy).toHaveBeenLastCalledWith("main", {
      cliType: "opencode", provider: "openai", model: "gpt-6.2-sol", reasoningEffort: "high",
    });
    await user.selectOptions(providerSelect, "anthropic");
    await waitFor(() => expect(providerSelect).toHaveValue("anthropic"));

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

  it("offers no depth at a model that has none, but lets a stored one be taken out", async () => {
    const user = userEvent.setup();
    const client = new MockWebBotClient();
    await client.updateBotCli("main", "opencode", "opencode");
    const params = await client.getCliParams("main");
    const shown = (depth: string | null) => ({
      ...params,
      params: { ...params.params, provider: "openai", model: "plain", reasoning_effort: depth },
      modelOptionsByProvider: { openai: [{ id: "plain", reasoningEfforts: [] }] },
    });
    vi.spyOn(client, "getCliParams").mockResolvedValue(shown("high"));
    const updateSpy = vi.spyOn(client, "updateCliSelection").mockResolvedValue(shown(null));
    render(<ChatScreen botAlias="main" client={client} />);

    const depth = await screen.findByRole("combobox", { name: "思考深度" });
    expect(within(depth).getAllByRole("option").map((option) => option.textContent)).toEqual(["high", "自定义…"]);
    await user.selectOptions(depth, "自定义…");
    await user.clear(screen.getByRole("textbox", { name: "自定义思考深度" }));
    await user.keyboard("{Enter}");

    await waitFor(() => expect(screen.queryByRole("combobox", { name: "思考深度" })).not.toBeInTheDocument());
    expect(updateSpy).toHaveBeenCalledWith("main", {
      cliType: "opencode", provider: "openai", model: "plain", reasoningEffort: null,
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
