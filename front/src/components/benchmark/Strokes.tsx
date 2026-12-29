const STROKE = 0.62;
/** Between the groups, in strokes. */
const PART = 0.9;

/** What is earned comes first in each group. `share` is from 0 to 1, and the last stroke of it can be lit in part. */
export function Strokes({ groups }: { groups: { share: number; count: number }[] }) {
  let at = 0;
  let [lit, dark] = ["", ""];
  for (const { share, count } of groups) {
    for (let index = 0; index < count; index += 1) {
      const place = at + index;
      const width = Math.min(1, Math.max(0, share * count - index)) * STROKE;
      if (width > 0.01) lit += `M${place} 1V0H${place + width}V1z`;
      if (STROKE - width > 0.01) dark += `M${place + width} 1V0H${place + STROKE}V1z`;
    }
    at += count + PART;
  }
  return (
    <svg className="bench-strokes" viewBox={`0 0 ${at - PART - 1 + STROKE} 1`} preserveAspectRatio="none" aria-hidden="true">
      <path className="bench-stroke-off" d={dark} />
      <path d={lit} />
    </svg>
  );
}
