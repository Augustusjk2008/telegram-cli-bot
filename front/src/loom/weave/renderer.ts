import type { Draft } from "./draft";
import { FRAGMENT_SHADER, VERTEX_SHADER } from "./shader";

export type Rgb = readonly [number, number, number];

export type ClothPiece = {
  draft: Draft;
  /** Top edge in CSS px from the top of the view; may lie outside it. */
  top: number;
  /** Rows woven so far; the rest of the piece is not drawn. */
  woven?: number;
};

export type ClothScene = {
  width: number;
  height: number;
  dpr: number;
  /** CSS px per thread; rounded to whole device px so the threads never beat against the pixels. */
  pitch: number;
  pieces: ClothPiece[];
  dye: Rgb;
  undyed: Rgb;
  /** Palette in the order of `WEFT_YARNS`. */
  yarns: readonly Rgb[];
  /** 0: fresh from the vat, 1: bleached by years of sun. */
  fade?: number;
  /** 0: stretched on the loom, 1: hanging in folds. */
  drape?: number;
  foldWidth?: number;
  phase?: number;
  seed?: number;
  light?: readonly [number, number, number];
  /** Colour and strength of the light; 1, 1, 1 is daylight. */
  lamp?: Rgb;
  /** A lamp above the cloth fades over this many CSS px; daylight reaches everywhere. */
  lampReach?: number;
  /** Bare warps under the last piece, in CSS px. */
  warpTail?: number;
  /** The cloth opened between two rows: everything below `at` moves down by `gap`. */
  slit?: { at: number; gap: number };
};

/** Drafts that stay on the graphics card; a cloth that moves is drawn from its texture every frame. */
const KEPT_TEXTURES = 12;
const DEFAULT_LIGHT = [-0.5, -0.62, 0.72] as const;
const DAYLIGHT: Rgb = [1, 1, 1];

function linear(channel: number) {
  const value = channel / 255;
  return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
}

function linearRgb(color: Rgb) {
  return color.map(linear);
}

/** Threads are whole device px wide, and never thinner than two of them. */
export function devicePitch(pitch: number, dpr: number) {
  return Math.max(2, Math.round(pitch * dpr));
}

class ClothRenderer {
  readonly canvas: HTMLCanvasElement | OffscreenCanvas;
  private readonly gl: WebGL2RenderingContext;
  private readonly program: WebGLProgram;
  private readonly uniforms = new Map<string, WebGLUniformLocation | null>();
  private readonly textures = new Map<Uint8Array, WebGLTexture>();
  private readonly tallest: number;
  lost = false;

  constructor() {
    this.canvas = document.createElement("canvas");
    const gl = this.canvas.getContext("webgl2", {
      alpha: true, antialias: false, depth: false, premultipliedAlpha: true, preserveDrawingBuffer: false,
    }) as WebGL2RenderingContext | null;
    if (!gl) throw new Error("WebGL2 is not available");
    this.gl = gl;
    this.program = this.link();
    this.tallest = gl.getParameter(gl.MAX_TEXTURE_SIZE) as number;
    gl.useProgram(this.program);
    gl.bindVertexArray(gl.createVertexArray());
    (this.canvas as HTMLCanvasElement).addEventListener("webglcontextlost", () => { this.lost = true; });
  }

  private link() {
    const { gl } = this;
    const program = gl.createProgram()!;
    for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX_SHADER], [gl.FRAGMENT_SHADER, FRAGMENT_SHADER]] as const) {
      const shader = gl.createShader(type)!;
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
        throw new Error(gl.getShaderInfoLog(shader) || "shader failed to compile");
      }
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      throw new Error(gl.getProgramInfoLog(program) || "shader failed to link");
    }
    return program;
  }

  private at(name: string) {
    let location = this.uniforms.get(name);
    if (location === undefined) {
      location = this.gl.getUniformLocation(this.program, name);
      this.uniforms.set(name, location);
    }
    return location;
  }

  /** Makes `draft` the one that is drawn. One taller than a texture may be lies in columns side by side. */
  private lay({ warps, picks, cells }: Draft) {
    const { gl, textures } = this;
    const tall = Math.min(picks, this.tallest);
    gl.uniform2i(this.at("uSize"), warps, picks);
    gl.uniform1i(this.at("uTall"), tall);
    const known = textures.get(cells);
    const texture = known ?? gl.createTexture()!;
    textures.delete(cells);
    textures.set(cells, texture);
    gl.bindTexture(gl.TEXTURE_2D, texture);
    if (known) return;
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8UI, warps * Math.ceil(picks / tall), tall, 0, gl.RED_INTEGER, gl.UNSIGNED_BYTE, null);
    for (let from = 0, left = 0; from < picks; from += tall, left += warps) {
      gl.texSubImage2D(
        gl.TEXTURE_2D, 0, left, 0, warps, Math.min(tall, picks - from), gl.RED_INTEGER, gl.UNSIGNED_BYTE, cells.subarray(from * warps),
      );
    }
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    for (const [oldest, unused] of textures) {
      if (textures.size <= KEPT_TEXTURES) break;
      gl.deleteTexture(unused);
      textures.delete(oldest);
    }
  }

  render(scene: ClothScene) {
    const { gl } = this;
    const width = Math.max(1, Math.round(scene.width * scene.dpr));
    const height = Math.max(1, Math.round(scene.height * scene.dpr));
    if (this.canvas.width < width || this.canvas.height < height) {
      this.canvas.width = Math.max(this.canvas.width, width);
      this.canvas.height = Math.max(this.canvas.height, height);
    }
    gl.viewport(0, this.canvas.height - height, width, height);
    gl.enable(gl.SCISSOR_TEST);
    gl.scissor(0, this.canvas.height - height, width, height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);

    const pitch = devicePitch(scene.pitch, scene.dpr);
    // gl_FragCoord counts from the bottom of the shared canvas.
    gl.uniform2f(this.at("uView"), width, this.canvas.height);
    gl.uniform1f(this.at("uPitch"), pitch);
    gl.uniform3fv(this.at("uYarn[0]"), scene.yarns.flatMap(linearRgb));
    gl.uniform3fv(this.at("uDye"), linearRgb(scene.dye));
    gl.uniform3fv(this.at("uUndyed"), linearRgb(scene.undyed));
    gl.uniform1f(this.at("uFade"), scene.fade ?? 0);
    gl.uniform1f(this.at("uDrape"), scene.drape ?? 0);
    gl.uniform1f(this.at("uFoldWidth"), (scene.foldWidth ?? 90) * scene.dpr);
    gl.uniform1f(this.at("uPhase"), scene.phase ?? 0);
    gl.uniform1f(this.at("uSeed"), scene.seed ?? 0);
    gl.uniform3fv(this.at("uLight"), scene.light ?? DEFAULT_LIGHT);
    gl.uniform3fv(this.at("uLamp"), scene.lamp ?? DAYLIGHT);
    gl.uniform1f(this.at("uLampReach"), (scene.lampReach ?? 0) * scene.dpr);
    // The view is as tall as the shared canvas; the drawn part is its top.
    gl.viewport(0, 0, width, this.canvas.height);

    const bottomOf = (piece: ClothPiece) => piece.top * scene.dpr + Math.min(piece.woven ?? piece.draft.picks, piece.draft.picks) * pitch;
    const last = scene.pieces[scene.pieces.length - 1];
    const clothTop = scene.pieces.length ? scene.pieces[0].top * scene.dpr : 0;
    const clothBottom = last ? bottomOf(last) : 0;
    const cut = scene.slit ? scene.slit.at * scene.dpr : Infinity;
    const gap = scene.slit ? scene.slit.gap * scene.dpr : 0;
    const bands = scene.slit && gap > 0
      ? [{ from: -Infinity, to: cut, shift: 0 }, { from: cut, to: Infinity, shift: gap }]
      : [{ from: -Infinity, to: Infinity, shift: 0 }];

    for (const band of bands) {
      gl.uniform2f(this.at("uHem"), Math.max(clothTop, band.from) + band.shift, Math.min(clothBottom, band.to) + band.shift);
      for (const piece of scene.pieces) {
        const origin = Math.round(piece.top * scene.dpr);
        const top = Math.max(origin, band.from) + band.shift;
        const bottom = Math.min(bottomOf(piece), band.to) + band.shift;
        if (bottom <= 0 || top >= height || bottom <= top) continue;
        this.lay(piece.draft);
        gl.uniform1i(this.at("uBare"), 0);
        gl.uniform2f(this.at("uOrigin"), 0, origin + band.shift);
        gl.uniform4f(this.at("uRect"), 0, Math.max(0, top), Math.min(width, piece.draft.warps * pitch), Math.min(height, bottom));
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      }
    }
    if (last && scene.warpTail) {
      const top = clothBottom + (clothBottom > cut ? gap : 0);
      const length = scene.warpTail * scene.dpr;
      if (top < height && top + length > 0) {
        this.lay(last.draft);
        gl.uniform1i(this.at("uBare"), 1);
        gl.uniform1f(this.at("uBareLength"), length);
        gl.uniform2f(this.at("uOrigin"), 0, top);
        gl.uniform4f(this.at("uRect"), 0, top, Math.min(width, last.draft.warps * pitch), Math.min(height, top + length));
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      }
    }
    return { width, height };
  }
}

let shared: ClothRenderer | null | undefined;

function sharedRenderer() {
  if (shared?.lost) shared = undefined;
  if (shared === undefined) {
    try {
      shared = new ClothRenderer();
    } catch {
      shared = null;
    }
  }
  return shared;
}

const flatDrafts = new WeakMap<Uint8Array, HTMLCanvasElement>();

/** One pixel per crossing: the point paper itself, for browsers without WebGL2. */
function flatDraft(draft: Draft, scene: ClothScene) {
  let canvas = flatDrafts.get(draft.cells);
  if (canvas) return canvas;
  canvas = document.createElement("canvas");
  canvas.width = draft.warps;
  canvas.height = draft.picks;
  const context = canvas.getContext("2d");
  if (!context) return canvas;
  const image = context.createImageData(draft.warps, draft.picks);
  draft.cells.forEach((cell, index) => {
    if (cell & 2) return;
    const [red, green, blue] = cell & 1 ? scene.yarns[(cell >> 2) & 7] : cell & 32 ? scene.undyed : scene.dye;
    image.data.set([red, green, blue, 255], index * 4);
  });
  context.putImageData(image, 0, 0);
  flatDrafts.set(draft.cells, canvas);
  return canvas;
}

function renderFlat(context: CanvasRenderingContext2D, scene: ClothScene) {
  const pitch = devicePitch(scene.pitch, scene.dpr);
  const cut = scene.slit ? scene.slit.at * scene.dpr : Infinity;
  const gap = scene.slit ? scene.slit.gap * scene.dpr : 0;
  context.imageSmoothingEnabled = false;
  for (const { draft, top, woven } of scene.pieces) {
    const image = flatDraft(draft, scene);
    const origin = Math.round(top * scene.dpr);
    const rows = Math.min(draft.picks, Math.floor(woven ?? draft.picks));
    const above = Math.max(0, Math.min(rows, Math.round((cut - origin) / pitch)));
    for (const [from, to, shift] of [[0, above, 0], [above, rows, gap]]) {
      if (to > from) {
        context.drawImage(image, 0, from, draft.warps, to - from, 0, origin + from * pitch + shift, draft.warps * pitch, (to - from) * pitch);
      }
    }
  }
}

/** Draws the scene into `target`. All cloths share one WebGL context; browsers allow only a few. */
export function renderCloth(target: HTMLCanvasElement, scene: ClothScene) {
  const width = Math.max(1, Math.round(scene.width * scene.dpr));
  const height = Math.max(1, Math.round(scene.height * scene.dpr));
  if (target.width !== width) target.width = width;
  if (target.height !== height) target.height = height;
  const context = target.getContext("2d");
  if (!context) return;
  context.clearRect(0, 0, width, height);
  const renderer = sharedRenderer();
  if (!renderer) {
    renderFlat(context, scene);
    return;
  }
  renderer.render(scene);
  context.drawImage(renderer.canvas as CanvasImageSource, 0, 0, width, height, 0, 0, width, height);
}
