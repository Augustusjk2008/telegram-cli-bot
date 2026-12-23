import type { LanguageSupport, StreamParser } from "@codemirror/language";
import type { Extension } from "@codemirror/state";
import type { LanguageServerProviderId } from "../services/types";

const languageByExtension = {
  bat: "bat", cmd: "bat",
  c: "cpp", cc: "cpp", cp: "cpp", cpp: "cpp", cxx: "cpp", h: "cpp", hh: "cpp", hpp: "cpp", hxx: "cpp",
  css: "css",
  html: "html", htm: "html",
  ini: "ini", service: "ini",
  js: "javascript", mjs: "javascript", cjs: "javascript", jsx: "javascriptreact",
  json: "json", jsonc: "jsonc", jsonl: "jsonl", ndjson: "jsonl",
  md: "markdown", markdown: "markdown",
  ps1: "powershell", psm1: "powershell", psd1: "powershell",
  py: "python", pyi: "python",
  sh: "shellscript", bash: "shellscript",
  tcl: "tcl", toml: "toml",
  ts: "typescript", mts: "typescript", cts: "typescript", tsx: "typescriptreact",
  v: "verilog", vh: "verilog", sv: "verilog", svh: "verilog",
  vhd: "vhdl", vhdl: "vhdl",
  xml: "xml", svg: "xml",
  yaml: "yaml", yml: "yaml",
} as const;

export function inferFileEditorLanguageId(path: string) {
  const name = path.split(/[\\/]/).pop()?.toLowerCase() ?? "";
  if (name === ".env" || name.startsWith(".env.")) return "dotenv";
  if (name === ".bashrc") return "shellscript";
  if (/^tsconfig(?:\.[^.]+)*\.json$/.test(name)) return "jsonc";
  const dot = name.lastIndexOf(".");
  if (dot < 0) return "";
  const extension = name.slice(dot + 1) as keyof typeof languageByExtension;
  return Object.hasOwn(languageByExtension, extension) ? languageByExtension[extension] : "";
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

const streamLanguages = new WeakMap<object, Extension>();

async function streamExtensions<State>(parser: StreamParser<State>): Promise<Extension[]> {
  const { StreamLanguage } = await import("@codemirror/language");
  let language = streamLanguages.get(parser);
  if (!language) {
    language = StreamLanguage.define(parser);
    streamLanguages.set(parser, language);
  }
  return [language];
}

async function blockExtensions(support: LanguageSupport): Promise<Extension[]> {
  return [(await import("./fileEditorBlockParse")).withResumableBlocks(support)];
}

export async function loadFileEditorExtensions(path: string): Promise<Extension[]> {
  const id = inferFileEditorLanguageId(path);
  switch (id) {
    case "markdown":
      return [(await import("@codemirror/lang-markdown")).markdown()];
    case "javascript":
    case "javascriptreact":
    case "typescript":
    case "typescriptreact": {
      const { javascript } = await import("@codemirror/lang-javascript");
      return [javascript({ jsx: id.endsWith("react"), typescript: id.startsWith("typescript") })];
    }
    case "json":
      return [(await import("@codemirror/lang-json")).json()];
    case "jsonc": {
      const { jsoncLanguage } = await import("@shopify/lang-jsonc");
      return [jsoncLanguage, jsoncLanguage.data.of({ commentTokens: { line: "//", block: { open: "/*", close: "*/" } } })];
    }
    case "jsonl":
      return [(await import("./fileEditorJsonLines")).jsonLines];
    case "python":
      return blockExtensions((await import("@codemirror/lang-python")).python());
    case "cpp":
      return [(await import("@codemirror/lang-cpp")).cpp()];
    case "html":
      return [(await import("@codemirror/lang-html")).html()];
    case "css":
      return [(await import("@codemirror/lang-css")).css()];
    case "xml":
      return [(await import("@codemirror/lang-xml")).xml()];
    case "yaml":
      return blockExtensions((await import("@codemirror/lang-yaml")).yaml());
    case "dotenv":
      return streamExtensions((await import("./fileEditorDotenv")).dotenv);
    case "toml":
      return streamExtensions((await import("@codemirror/legacy-modes/mode/toml")).toml);
    case "ini": {
      const { ini, systemdUnit } = await import("./fileEditorIni");
      return streamExtensions(path.toLowerCase().endsWith(".service") ? systemdUnit : ini);
    }
    case "tcl":
      return streamExtensions((await import("./fileEditorTcl")).tcl);
    case "vhdl":
      return streamExtensions((await import("./fileEditorVhdl")).vhdl);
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
