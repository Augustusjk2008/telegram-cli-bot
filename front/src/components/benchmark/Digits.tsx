/** Numerals of the ladder, drawn with a flat pen so that they look the same on every system. */
const STROKES: Record<string, string> = {
  0: "M1.5 0H5L6.5 1.5V8.5L5 10H1.5L0 8.5V1.5Z",
  1: "M1.7 0H4.8V10",
  2: "M0 0H5L6.5 1.5V3.6L0 8.4V10H6.5",
  3: "M0 0H5L6.5 1.5V3.5L5 5H1.6H5L6.5 6.5V8.5L5 10H0",
  4: "M1.6 0L0 5.2V6.7H6.7M5 3V10",
  5: "M6.3 0H0V4.4H5L6.5 5.9V8.5L5 10H0",
  6: "M6 0H1.5L0 1.5V8.5L1.5 10H5L6.5 8.5V6L5 4.5H0",
  7: "M0 0H6.5V1.8L2.6 10",
  8: "M1.5 5L0 3.5V1.5L1.5 0H5L6.5 1.5V3.5L5 5H1.5L0 6.5V8.5L1.5 10H5L6.5 8.5V6.5L5 5",
  9: "M.5 10H5L6.5 8.5V1.5L5 0H1.5L0 1.5V4L1.5 5.5H6.5",
};
const PEN = 2.3;
const ADVANCE = 9.9;
/** Parts the thousands. */
const GAP = 4.4;

/** Moves every point of a glyph. All numbers of `H` and of points before a space are horizontal. */
function shift(glyph: string, by: number) {
  return glyph.replace(/([MLH])([\d.]+)/g, (_, command: string, x: string) => `${command}${+(Number(x) + by).toFixed(2)}`);
}

/** Right-aligned, so that a number that grows keeps its place. */
export function digitsPath(text: string, places: number) {
  return [...text].map((digit, index) => {
    const place = places - text.length + index;
    return shift(STROKES[digit], place * ADVANCE + (places > 3 && place >= places - 3 ? GAP : 0));
  }).join("");
}

export function Digits({ value, places = String(value).length, className = "", ...data }: {
  value: number;
  places?: number;
  className?: string;
  "data-score"?: number;
}) {
  return (
    <svg className={`bench-digits ${className}`} role="img" aria-label={String(value)} data-places={places} {...data}
      viewBox={`${-PEN / 2} ${-PEN / 2} ${ADVANCE * places - ADVANCE + 6.5 + PEN + (places > 3 ? GAP : 0)} ${10 + PEN}`}>
      <path d={digitsPath(String(value), places)} strokeWidth={PEN} />
    </svg>
  );
}
