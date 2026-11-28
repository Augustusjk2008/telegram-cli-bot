import type { StreamParser } from "@codemirror/language";
import type { Extension } from "@codemirror/state";
import type { LanguageServerProviderId } from "../services/types";

export function inferFileEditorLanguageId(path: string) {
  const normalized = path.toLowerCase();
  if (/\.(py|pyi)$/.test(normalized)) return "python";
  if (/\.tsx$/.test(normalized)) return "typescriptreact";
  if (/\.(ts|mts|cts)$/.test(normalized)) return "typescript";
  if (/\.jsx$/.test(normalized)) return "javascriptreact";
  if (/\.(js|mjs|cjs)$/.test(normalized)) return "javascript";
  if (/\.json$/.test(normalized)) return "json";
  if (/\.(md|markdown)$/.test(normalized)) return "markdown";
  if (/\.(html|htm)$/.test(normalized)) return "html";
  if (/\.css$/.test(normalized)) return "css";
  if (/\.(v|vh|sv|svh)$/.test(normalized)) return "verilog";
  if (/\.(c|cc|cp|cpp|cxx|h|hh|hpp|hxx)$/.test(normalized)) return "cpp";
  if (normalized.endsWith(".bat")) return "bat";
  if (normalized.endsWith(".sh")) return "shellscript";
  if (normalized.endsWith(".ps1")) return "powershell";
  return "";
}

export function inferLanguageServerProviderId(path: string): LanguageServerProviderId | null {
  const languageId = inferFileEditorLanguageId(path);
  if (languageId === "python") return "pyright";
  if (languageId === "typescript" || languageId === "typescriptreact" || languageId === "javascript" || languageId === "javascriptreact") {
    return "typescript";
  }
  if (languageId === "cpp") return "clangd";
  return null;
}

async function streamExtensions<State>(parser: StreamParser<State>): Promise<Extension[]> {
  const { StreamLanguage } = await import("@codemirror/language");
  return [StreamLanguage.define(parser)];
}

export async function loadFileEditorExtensions(path: string): Promise<Extension[]> {
  const normalizedPath = path.toLowerCase();

  if (/\.(md|markdown)$/.test(normalizedPath)) {
    const { markdown } = await import("@codemirror/lang-markdown");
    return [markdown()];
  }

  if (/\.(js|jsx|mjs|cjs|ts|tsx|mts|cts)$/.test(normalizedPath)) {
    const { javascript } = await import("@codemirror/lang-javascript");
    return [javascript({
      jsx: /\.(jsx|tsx)$/.test(normalizedPath),
      typescript: /\.(ts|tsx|mts|cts)$/.test(normalizedPath),
    })];
  }

  if (/\.json$/.test(normalizedPath)) {
    const { json } = await import("@codemirror/lang-json");
    return [json()];
  }

  if (/\.py$/.test(normalizedPath)) {
    const { python } = await import("@codemirror/lang-python");
    return [python()];
  }

  if (/\.(c|cc|cp|cpp|cxx|h|hh|hpp|hxx)$/.test(normalizedPath)) {
    const { cpp } = await import("@codemirror/lang-cpp");
    return [cpp()];
  }

  if (/\.(html|htm)$/.test(normalizedPath)) {
    const { html } = await import("@codemirror/lang-html");
    return [html()];
  }

  if (/\.css$/.test(normalizedPath)) {
    const { css } = await import("@codemirror/lang-css");
    return [css()];
  }

  switch (inferFileEditorLanguageId(path)) {
    case "bat":
      return streamExtensions((await import("./fileEditorBatch")).batch);
    case "shellscript":
      return streamExtensions((await import("@codemirror/legacy-modes/mode/shell")).shell);
    case "powershell":
      return streamExtensions((await import("@codemirror/legacy-modes/mode/powershell")).powerShell);
    case "verilog":
      return streamExtensions((await import("@codemirror/legacy-modes/mode/verilog")).verilog);
    default:
      return [];
  }
}
