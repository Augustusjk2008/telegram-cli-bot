import { describe, expect, it } from "vitest";
import type { CliParamsPayload } from "../services/types";
import { effortNames, modelNames } from "../utils/cliSelection";

describe("cliSelection", () => {
  it("does not leak active provider schema.model.enum when another provider has an empty list", () => {
    const params: CliParamsPayload = {
      cliType: "codex",
      params: { provider: "gate", model: "glm-5.4" },
      defaults: {},
      schema: {
        model: { type: "string", enum: ["glm-5.4", "kimi-k3", "none"] },
        reasoning_effort: { type: "string", enum: ["high", "medium", "low"] },
      },
      selectedProvider: "gate",
      providerOptions: [
        { id: "official", label: "ChatGPT 账号", reasoningEfforts: ["xhigh", "high", "medium", "low"] },
        { id: "gate", label: "Gate", reasoningEfforts: ["high", "medium", "low"] },
      ],
      modelOptionsByProvider: {
        official: [],
        gate: [{ id: "glm-5.4" }, { id: "kimi-k3" }],
      },
    };

    expect(modelNames(params, "official")).toEqual([]);
    expect(modelNames(params, "unlisted-provider")).toEqual([]);
    expect(modelNames(params, "gate")).toEqual(["glm-5.4", "kimi-k3"]);
  });

  it("returns native official models and per-model reasoning efforts", () => {
    const params: CliParamsPayload = {
      cliType: "codex",
      params: { provider: "gate", model: "glm-5.4" },
      defaults: {},
      schema: {
        model: { type: "string", enum: ["glm-5.4", "none"] },
        reasoning_effort: { type: "string", enum: ["high", "medium", "low"] },
      },
      selectedProvider: "gate",
      providerOptions: [
        { id: "official", label: "ChatGPT 账号", reasoningEfforts: ["persistent", "ultra", "max", "high"] },
        { id: "gate", label: "Gate", reasoningEfforts: ["high", "low"] },
      ],
      modelOptionsByProvider: {
        official: [
          { id: "gpt-6.3-astra", label: "GPT-6.3-Astra", reasoningEfforts: ["persistent", "ultra", "max", "high"] },
          { id: "gpt-6.2-sol", label: "GPT-6.2-Sol", reasoningEfforts: ["ultra", "max", "high"] },
        ],
        gate: [{ id: "glm-5.4", reasoningEfforts: ["high", "low"] }],
      },
    };

    expect(modelNames(params, "official")).toEqual(["gpt-6.3-astra", "gpt-6.2-sol"]);
    expect(effortNames(params, "gpt-6.3-astra", "official")).toEqual(["persistent", "ultra", "max", "high"]);
    expect(effortNames(params, "gpt-6.2-sol", "official")).toEqual(["ultra", "max", "high"]);
  });
});
