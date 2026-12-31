/** Each model wears the colour of the vendor who makes it, whichever CLI or service it came through. */
export type Vendor = {
  name: string;
  /** For lines and text. */
  color: string;
  /** The ends of the fill of its bars. */
  fill: string[];
};

const VENDORS: (Vendor & { models: RegExp })[] = [
  { models: /claude/i, name: "Anthropic", color: "#d97757", fill: ["#c25e3d", "#f0a07c"] },
  { models: /gpt|codex|^o\d/i, name: "OpenAI", color: "#10a37f", fill: ["#0b8a6a", "#35d0a6"] },
  { models: /deepseek/i, name: "DeepSeek", color: "#4d6bfe", fill: ["#3a54e6", "#7f9bff"] },
  { models: /gemini|gemma/i, name: "Google", color: "#9b72cb", fill: ["#4796e3", "#9b72cb", "#d96570"] },
];
const OTHER: Vendor = { name: "其他", color: "#8b929e", fill: ["#767d89", "#a3aab5"] };

export const vendorOf = (model: string | null): Vendor => VENDORS.find(({ models }) => models.test(model || "")) ?? OTHER;

export const fillOf = ({ fill }: Vendor) => `linear-gradient(135deg, ${fill.join(", ")})`;
