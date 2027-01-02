/** What can be picked for a CLI: with a service list the models belong to a service (供应商). */
import type { CliParamsPayload } from "../services/types";

/** The service in use: the picked one, else the Bot's. Empty for a CLI without a service list. */
export function usedProvider(params: CliParamsPayload, picked = ""): string {
  return picked || params.selectedProvider || String(params.params.provider || "");
}

export function modelNames(params: CliParamsPayload, picked = ""): string[] {
  const provider = usedProvider(params, picked);
  const byProvider = params.modelOptionsByProvider;
  if (byProvider && Object.prototype.hasOwnProperty.call(byProvider, provider)) {
    return byProvider[provider].map((model) => model.id);
  }
  if (byProvider && provider && provider !== usedProvider(params)) {
    return [];
  }
  return params.schema.model?.enum || [];
}

/** The depths of a model, or of the Bot's while no other is picked. */
export function effortNames(params: CliParamsPayload, model: string, picked = ""): string[] {
  const provider = usedProvider(params, picked);
  const used = model || (provider === usedProvider(params) ? params.params.model : "");
  const own = params.modelOptionsByProvider?.[provider]?.find((item) => item.id === used)?.reasoningEfforts;
  if (own) return own;
  const shared = params.providerOptions?.find((item) => item.id === provider)?.reasoningEfforts;
  return shared?.length ? shared : params.schema.reasoning_effort?.enum || params.schema.effort?.enum || [];
}
