/*
 * How long something took, in as few letters as possible. The stage and the page write the same.
 */

const { floor, round, max } = Math;
export const two = (value: number) => String(value).padStart(2, "0");

/** "1:35", and "1:02:07" after an hour. */
export function clock(seconds: number) {
  const whole = floor(max(0, seconds));
  if (whole < 3600) return `${floor(whole / 60)}:${two(whole % 60)}`;
  return `${floor(whole / 3600)}:${two(floor(whole / 60) % 60)}:${two(whole % 60)}`;
}

/** "0.4 秒", "12 秒", "1 分 35 秒", "3 分", "2 时 5 分". */
export function lasted(seconds: number) {
  if (seconds < 9.95) return `${seconds.toFixed(1)} 秒`;
  const whole = round(seconds);
  if (whole < 60) return `${whole} 秒`;
  const [large, small, names] = whole < 3600 ? [floor(whole / 60), whole % 60, "分秒"] : [floor(whole / 3600), floor(whole / 60) % 60, "时分"];
  return `${large} ${names[0]}${small ? ` ${small} ${names[1]}` : ""}`;
}
