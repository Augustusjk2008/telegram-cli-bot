// Loaded on demand through `loadReadAloudText`: the Markdown parser lives in the vendor
// chunk that first paint must not wait for.
import { unified } from "unified";
import remarkParse from "remark-parse";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import type { Root, RootContent } from "mdast";

const parser = unified().use(remarkParse).use(remarkGfm).use(remarkMath);

function spokenText(node: Root | RootContent): string {
  switch (node.type) {
    case "text":
    case "inlineCode":
      return node.value;
    case "code":
    case "html":
    case "definition":
    case "image":
    case "imageReference":
    case "math":
    case "inlineMath":
      return "";
    case "break":
      return "\n";
    default: {
      if (!("children" in node)) return "";
      const separator = ["root", "blockquote", "list", "listItem", "table", "tableRow"].includes(node.type) ? "\n" : "";
      return node.children.map((child) => spokenText(child)).join(separator);
    }
  }
}

/** Read Markdown prose without link destinations, code blocks or formatting syntax. */
export function readAloudText(markdown: string): string {
  const visible = markdown.replace(/<(think|thinking)\b[^>]*>[\s\S]*?(?:<\/\1\s*>|$)/gi, "");
  return spokenText(parser.parse(visible) as Root)
    .replace(/[\t ]+/g, " ")
    .replace(/ *\n */g, "\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}
