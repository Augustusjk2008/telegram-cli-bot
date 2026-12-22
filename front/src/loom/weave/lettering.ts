/** Text as crossings: a bitmap whose pixels are single warp and weft threads. */
export type Lettering = { width: number; height: number; bits: Uint8Array };

const SUPERSAMPLE = 4;
const DISPLAY_FONT = "\"Noto Sans CJK SC\", \"Source Han Sans SC\", \"PingFang SC\", \"Microsoft YaHei UI\", \"Microsoft YaHei\", \"Segoe UI\", sans-serif";

let scratch: HTMLCanvasElement | null = null;

function scratchContext(width: number, height: number) {
  scratch ??= document.createElement("canvas");
  scratch.width = width;
  scratch.height = height;
  const context = scratch.getContext("2d", { willReadFrequently: true });
  if (!context) return null;
  context.clearRect(0, 0, width, height);
  context.fillStyle = "#000";
  context.textBaseline = "alphabetic";
  return context;
}

function threshold(context: CanvasRenderingContext2D, width: number, height: number, cut: number): Lettering {
  const { data } = context.getImageData(0, 0, width * SUPERSAMPLE, height * SUPERSAMPLE);
  const bits = new Uint8Array(width * height);
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      let sum = 0;
      for (let sy = 0; sy < SUPERSAMPLE; sy += 1) {
        for (let sx = 0; sx < SUPERSAMPLE; sx += 1) {
          sum += data[((y * SUPERSAMPLE + sy) * width * SUPERSAMPLE + x * SUPERSAMPLE + sx) * 4 + 3];
        }
      }
      if (sum / (SUPERSAMPLE * SUPERSAMPLE) >= cut) bits[y * width + x] = 1;
    }
  }
  return { width, height, bits };
}

/** One line of text, `threads` weft threads high. */
export function letterLine(text: string, threads: number, weight = 700): Lettering {
  const size = threads * SUPERSAMPLE;
  const font = `${weight} ${size}px ${DISPLAY_FONT}`;
  const probe = scratchContext(8, 8);
  if (!probe) return { width: 0, height: threads, bits: new Uint8Array(0) };
  probe.font = font;
  const width = Math.max(1, Math.ceil(probe.measureText(text).width / SUPERSAMPLE));
  const height = Math.ceil(threads * 1.16);
  const context = scratchContext(width * SUPERSAMPLE, height * SUPERSAMPLE)!;
  context.font = font;
  context.fillText(text, 0, threads * 0.94 * SUPERSAMPLE);
  return threshold(context, width, height, 118);
}

const UPRIGHT = /[\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uff60\u3000-\u303f]/;

/** Text for a hanging banner: Chinese stands upright, runs of Latin letters lie on their side. */
export function letterColumn(text: string, threads: number, weight = 700): Lettering {
  const runs: { text: string; upright: boolean }[] = [];
  for (const char of text) {
    const upright = UPRIGHT.test(char);
    const last = runs[runs.length - 1];
    if (last && !upright && !last.upright) last.text += char;
    else runs.push({ text: char, upright });
  }
  const gap = Math.round(threads * 0.12);
  const parts = runs.filter((run) => run.text.trim()).map((run) => {
    if (run.upright) return letterLine(run.text, threads, weight);
    const line = letterLine(run.text.trim(), Math.round(threads * 0.86), weight);
    // Turn the run clockwise so it reads downwards.
    const turned: Lettering = { width: line.height, height: line.width, bits: new Uint8Array(line.bits.length) };
    for (let y = 0; y < line.height; y += 1) {
      for (let x = 0; x < line.width; x += 1) {
        turned.bits[x * turned.width + (line.height - 1 - y)] = line.bits[y * line.width + x];
      }
    }
    return turned;
  });
  const width = Math.max(1, ...parts.map((part) => part.width));
  const height = parts.reduce((sum, part) => sum + part.height + gap, 0);
  const bits = new Uint8Array(width * Math.max(1, height));
  let top = 0;
  for (const part of parts) {
    const left = Math.floor((width - part.width) / 2);
    for (let y = 0; y < part.height; y += 1) {
      for (let x = 0; x < part.width; x += 1) {
        if (part.bits[y * part.width + x]) bits[(top + y) * width + left + x] = 1;
      }
    }
    top += part.height + gap;
  }
  return { width, height: Math.max(1, height), bits };
}
