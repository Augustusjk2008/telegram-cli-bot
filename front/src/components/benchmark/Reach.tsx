import { KEPT } from "./results";

/** How long a text can be before a model overlooks much more in it. */
export function Reach({ tokens, className }: { tokens: number | null; className?: string }) {
  return tokens === null ? null : (
    <span className={className} title={`得分不低于最短一档的 ${KEPT * 100}%`}>有效长度 {tokens}K</span>
  );
}
