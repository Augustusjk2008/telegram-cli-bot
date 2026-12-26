import { Bender } from "../girls/bend";
import { reach } from "../girls/reach";
import type { Figure } from "../girls/figure";
import type { Look, Prop } from "../girls/girl";
import type { Art } from "../girls/mesh";
import { FLOATS, type Batch, type Cut } from "./batch";
import { NO_CARD } from "./governor";
import { BOX_FRAGMENT, BOX_VERTEX, FINISH_FRAGMENT, WHOLE_VERTEX } from "./shaders";

/*
 * The graphics card, with one canvas for the whole page. Girls are drawn into a texture that all of
 * them share, and only when something about them has changed; every picture of the page is then made
 * of boxes, a few calls for everything.
 */

/** Size of the texture with all girls. */
const ACROSS = 2048;
const DOWN = 4096;

/** How a girl is to look; see FINISH_FRAGMENT. `rim` is how light the line round her is if she is as dark as the paper: 0 is none, 1 the pen. Colours are red, green and blue from 0 to 1. */
export type Finish = { finish: number; ghost: number; dark: boolean; rim?: number; pen: Rgb; paper: Rgb };
export type Rgb = readonly [number, number, number];
/** Her place in the texture. What it shows begins at (left, top), seen from the point she stands on. */
export type Tile = Cut & { x: number; y: number; wide: number; high: number; left: number; top: number };

export const rgb = (hex: string): Rgb => [parseInt(hex.slice(1, 3), 16) / 255, parseInt(hex.slice(3, 5), 16) / 255, parseInt(hex.slice(5, 7), 16) / 255];

/** Finer lines than this come and go between the pixels. */
const FINEST = 0.75;
/** The pen for somebody who is `k` pixels to a unit: small portraits are drawn with a finer one, or their lines would be all that is seen of them. */
export const penFor = (fine: number, k: number) => Math.max(Math.min(fine, FINEST), Math.min(1, Math.max(0.6, k / (fine * 1.3))) * fine);

export type Canvas = HTMLCanvasElement | OffscreenCanvas;

/** What the stage draws with: the graphics card, or a plain canvas where there is none (see flat.ts). */
export interface Drawing {
  /** Everything about it has to be small and seldom. */
  readonly slow: boolean;
  /** It is gone for the moment, and nothing that goes wrong now is a mistake. */
  readonly lost: boolean;
  /** Pixels of the screen to the width of a fine line. */
  fine: number;
  /** Pixels of the longest side that a picture or a texture can have; `resize` may find out that it is less. */
  readonly limit?: number;
  /** Takes a painting for good; `holds` tells whether it has it, and `has` whether it has all of a girl's. */
  load(art: Art, image: ImageBitmap): void;
  holds(art: Art): boolean;
  has(look: Look): boolean;
  /** Room for the pictures of all words, and one that has been written, at its place there. */
  runs(w: number, h: number): void;
  write(page: Canvas, x: number, y: number, w: number, h: number): void;
  /** A new picture of a girl, `k` pixels to a unit, `dx` and `dy` beyond a whole pixel. */
  press(tile: Tile | null, girl: Figure, k: number, dx: number, dy: number, look: Finish): Tile | null;
  /** The same of a thing that flies through the air, `wide` units round its middle. */
  thing(tile: Tile | null, look: Look, prop: Prop, k: number, wide: number, finish: Finish): Tile | null;
  give(tile: Tile | null): void;
  sweep(): void;
  /** The part of the room for all girls that nobody has had yet since the last `sweep`, from 0 to 1. */
  readonly room?: number;
  resize(w: number, h: number): void;
  /** An empty page, and then the lists on it, one above the other. */
  begin(): void;
  draw(batch: Batch): void;
  /** For the test page: milliseconds of the graphics card for an earlier picture, and the clock for this one. */
  timed?(spent: (ms: number) => void): () => void;
}

type Program = { program: WebGLProgram; at: Record<string, WebGLUniformLocation | null> };
type Held = { buffer: WebGLBuffer; array: WebGLVertexArrayObject; version: number; room: number };
type Target = { texture: WebGLTexture; target: WebGLFramebuffer };

export class Card implements Drawing {
  private readonly gl: WebGL2RenderingContext;
  /** The processor does the work of the card. */
  readonly slow: boolean;
  private readonly box: Program;
  private readonly finish: Program;
  private readonly bender: Bender;
  private readonly bare: WebGLVertexArrayObject;
  private readonly lists = new Map<Batch, Held>();
  private readonly pictures = new Map<Art, WebGLTexture>();
  private readonly tiles: Target;
  private readonly down: number;
  private readonly sketch: Target & { w: number; h: number };
  private runTexture: WebGLTexture | null = null;
  fine = 1;
  limit: number;

  constructor(readonly canvas: Canvas) {
    const gl = canvas.getContext("webgl2", { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, stencil: false, powerPreference: "low-power" }) as WebGL2RenderingContext | null;
    if (!gl) throw new Error("WebGL2 is missing");
    this.gl = gl;
    const names = gl.getExtension("WEBGL_debug_renderer_info");
    this.slow = NO_CARD.test(String(gl.getParameter(names ? names.UNMASKED_RENDERER_WEBGL : gl.RENDERER)));
    this.box = this.make(BOX_VERTEX, BOX_FRAGMENT);
    this.finish = this.make(WHOLE_VERTEX, FINISH_FRAGMENT);
    this.bender = new Bender(gl);
    this.bare = gl.createVertexArray()!;
    this.limit = Math.min(gl.getParameter(gl.MAX_TEXTURE_SIZE) as number, gl.getParameter(gl.MAX_RENDERBUFFER_SIZE) as number, ...(gl.getParameter(gl.MAX_VIEWPORT_DIMS) as Int32Array));
    this.down = Math.min(DOWN, this.limit);
    this.tiles = this.target(this.texture(ACROSS, this.down));
    this.sketch = { ...this.target(null), w: 0, h: 0 };
    gl.disable(gl.DEPTH_TEST);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.clearColor(0, 0, 0, 0);
  }

  private make(vertex: string, fragment: string): Program {
    const { gl } = this;
    const program = gl.createProgram()!;
    for (const [kind, source] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]] as const) {
      const shader = gl.createShader(kind)!;
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS) && !gl.isContextLost()) {
      throw new Error((gl.getAttachedShaders(program) ?? []).map((shader) => gl.getShaderInfoLog(shader)).join("\n") || gl.getProgramInfoLog(program) || "program");
    }
    const at: Program["at"] = {};
    const count = gl.getProgramParameter(program, gl.ACTIVE_UNIFORMS) as number;
    for (let i = 0; i < count; i += 1) { const { name } = gl.getActiveUniform(program, i)!; at[name] = gl.getUniformLocation(program, name); }
    return { program, at };
  }

  /** An empty one. */
  private texture(w: number, h: number) {
    const { gl } = this;
    const texture = gl.createTexture()!;
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texStorage2D(gl.TEXTURE_2D, 1, gl.RGBA8, w, h);
    this.soft();
    return texture;
  }
  private soft(least: number = this.gl.LINEAR) {
    const { gl } = this;
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, least);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  }
  /** Something to draw into. */
  private target(texture: WebGLTexture | null): Target {
    const { gl } = this;
    const made = { texture: texture ?? gl.createTexture()!, target: gl.createFramebuffer()! };
    if (texture) this.attach(made);
    return made;
  }
  private attach({ texture, target }: Target) {
    const { gl } = this;
    gl.bindFramebuffer(gl.FRAMEBUFFER, target);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0);
  }

  // ------------------------------------------------------------------ what it keeps

  /** Takes a painting, with smaller copies for small girls. */
  load(art: Art, image: ImageBitmap) {
    const { gl } = this;
    const texture = gl.createTexture()!;
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
    gl.generateMipmap(gl.TEXTURE_2D);
    this.soft(gl.LINEAR_MIPMAP_LINEAR);
    const sharp = gl.getExtension("EXT_texture_filter_anisotropic");
    if (sharp) gl.texParameterf(gl.TEXTURE_2D, sharp.TEXTURE_MAX_ANISOTROPY_EXT, 4);
    this.pictures.set(art, texture);
    // The card has its own copy. Should it be lost, the browser still has the file.
    image.close();
  }
  holds(art: Art) { return this.pictures.has(art); }
  /** Everything that is needed to draw her has arrived. */
  has(look: Look) { return look.pictures.every((art) => this.pictures.has(art)); }
  private picturesOf(look: Look) { return look.pictures.map((art) => this.pictures.get(art)); }

  runs(w: number, h: number) { this.runTexture = this.texture(w, h); }
  write(page: Canvas, x: number, y: number, w: number, h: number) {
    const { gl } = this;
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, this.runTexture);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, x, y, w, h, gl.RGBA, gl.UNSIGNED_BYTE, page);
  }

  // ------------------------------------------------------------------ girls

  private readonly shelves: { y: number; h: number; x: number }[] = [];
  private readonly spare: Tile[] = [];

  /** Room for a girl; `null` if the texture is full. */
  private take(w: number, h: number): Tile | null {
    const [wide, high] = [Math.ceil(w / 32) * 32, Math.ceil(h / 32) * 32];
    // The smallest place that somebody has given back, if she does not waste much of it.
    let [best, least] = [-1, Infinity];
    this.spare.forEach((tile, i) => { if (tile.wide >= wide && tile.high >= high && tile.wide * tile.high < least) [best, least] = [i, tile.wide * tile.high]; });
    const old = () => best < 0 ? null : this.spare.splice(best, 1)[0];
    if (least <= wide * high * 1.5) return old();
    let shelf = this.shelves.find((item) => item.h === high && item.x + wide <= ACROSS);
    if (!shelf) {
      const y = this.used;
      if (y + high > this.down || wide > ACROSS) return old();
      this.shelves.push(shelf = { y, h: high, x: 0 });
    }
    const tile: Tile = { x: shelf.x, y: shelf.y, wide, high, w: 0, h: 0, left: 0, top: 0, u0: 0, v0: 0, u1: 0, v1: 0 };
    shelf.x += wide;
    return tile;
  }
  give(tile: Tile | null) { if (tile) this.spare.push(tile); }
  /** All places are free again. */
  sweep() { this.shelves.length = this.spare.length = 0; }
  private get used() { const last = this.shelves.at(-1); return last ? last.y + last.h : 0; }
  get room() { return 1 - this.used / this.down; }

  /**
   * Draws a girl with what she holds into a place of the texture, `k` pixels to a unit. She stands
   * `dx`, `dy` beyond a whole pixel. Hands back her place, a larger one if she needs it, or `null` if
   * there is no room for her.
   */
  press(tile: Tile | null, girl: Figure, k: number, dx: number, dy: number, look: Finish): Tile | null {
    const { squash } = girl.q;
    return this.print(tile, reach(girl), girl.m * k / Math.sqrt(squash), k * squash, dx, dy, look, (frame, plain) => this.bender.draw(girl, frame, this.picturesOf(girl.look), plain), girl.desk);
  }
  /** Draws only a thing, `reach` units round its middle. */
  thing(tile: Tile | null, look: Look, prop: Prop, k: number, wide: number, finish: Finish): Tile | null {
    return this.print(tile, [-wide, -wide, wide, wide], k, k, 0, 0, finish, (frame) => this.bender.thing(look, prop, frame, this.picturesOf(look)));
  }

  private print(tile: Tile | null, [a, y0, b, y1]: readonly [number, number, number, number], kx: number, ky: number, dx: number, dy: number, look: Finish,
    draw: (frame: readonly [number, number, number, number], plain: boolean) => void, cut = false): Tile | null {
    const { gl, sketch, finish } = this;
    const [x0, x1] = kx < 0 ? [b, a] : [a, b];
    // Room for her outline, and as much again that is empty, for whoever looks for an edge there.
    const edge = Math.ceil(this.fine * 1.5) + 1;
    const left = Math.floor(x0 * kx + dx) - edge;
    const top = Math.floor(y0 * ky + dy) - edge;
    const w = Math.min(ACROSS, Math.ceil(x1 * kx + dx) + edge - left);
    const h = Math.min(this.down, cut ? Math.round(y1 * ky + dy) - top : Math.ceil(y1 * ky + dy) + edge - top);
    // Where she is cut she goes on below, or her outline would run along there.
    const deep = cut ? h + edge * 2 : h;
    if (!(w > 0 && h > 0)) return tile;
    let place = tile;
    if (!place || place.wide < w || place.high < h) {
      this.give(place);
      place = this.take(Math.max(w, tile?.wide ?? 0), Math.max(h, tile?.high ?? 0));
      if (!place) return null;
    }
    const { x, y } = place;
    Object.assign(place, { w, h, left, top, u0: x / ACROSS, v0: y / this.down, u1: (x + w) / ACROSS, v1: (y + h) / this.down });

    // Who is on the way between her paint and her pattern is needed as both, one below the other.
    const both = look.ghost > 0 && look.ghost < 1, below = both ? deep + edge : 0;
    if (sketch.w < w + edge || sketch.h < deep + edge + below) {
      sketch.w = Math.max(sketch.w, Math.ceil((w + edge) / 128) * 128);
      sketch.h = Math.max(sketch.h, Math.ceil((deep + edge + below) / 128) * 128);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, sketch.texture);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, sketch.w, sketch.h, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
      this.soft();
      this.attach(sketch);
    }
    // The painted girl alone, somewhere at the side.
    const frame = [2 * kx / w, 2 * ky / deep, 2 * (dx - left) / w - 1, 2 * (dy - top) / deep - 1] as const;
    gl.bindFramebuffer(gl.FRAMEBUFFER, sketch.target);
    gl.enable(gl.SCISSOR_TEST);
    gl.scissor(0, 0, w + edge, deep + edge + below);
    gl.clear(gl.COLOR_BUFFER_BIT);
    if (look.ghost < 1) { gl.viewport(0, 0, w, deep); draw(frame, false); }
    if (look.ghost > 0) { gl.viewport(0, below, w, deep); draw(frame, true); }
    // Then as she is to look, in her place.
    gl.bindVertexArray(this.bare);
    gl.useProgram(finish.program);
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.tiles.target);
    gl.viewport(x, y, w, h);
    // What was wider or higher here before must not show at her edges while she glides between two pixels.
    gl.scissor(x, y, Math.min(w + 1, place.wide), Math.min(h + 1, place.high));
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.scissor(x, y, w, h);
    gl.disable(gl.BLEND);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, sketch.texture);
    gl.uniform1i(finish.at.body, 0);
    gl.uniform2i(finish.at.from, x, y);
    gl.uniform2f(finish.at.size, 1 / sketch.w, 1 / sketch.h);
    gl.uniform1f(finish.at.fine, penFor(this.fine, ky));
    gl.uniform1f(finish.at.finish, look.finish);
    gl.uniform1f(finish.at.ghost, look.ghost);
    gl.uniform1f(finish.at.below, below);
    gl.uniform1f(finish.at.dark, look.dark ? 1 : 0);
    gl.uniform1f(finish.at.rim, look.rim ?? 0);
    gl.uniform3fv(finish.at.pen, look.pen);
    gl.uniform3fv(finish.at.paper, look.paper);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    gl.enable(gl.BLEND);
    gl.disable(gl.SCISSOR_TEST);
    return place;
  }

  // ------------------------------------------------------------------ pictures of the page

  get lost() { return this.gl.isContextLost(); }

  /** Empties the picture, so there has to be a new one at once. */
  resize(w: number, h: number) {
    const { gl, canvas } = this;
    if (canvas.width === w && canvas.height === h) return;
    if (canvas.width !== w) canvas.width = w;
    if (canvas.height !== h) canvas.height = h;
    // A browser that has no room for so many pixels makes fewer of them without a word, and everything would be somewhere else.
    const got = Math.min(gl.drawingBufferWidth / w, gl.drawingBufferHeight / h);
    if (got > 0 && got < 1) this.limit = Math.floor(Math.max(w, h) * got);
  }

  begin() {
    const { gl, box, canvas: { width, height } } = this;
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.viewport(0, 0, width, height);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.useProgram(box.program);
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, this.runTexture);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, this.tiles.texture);
    gl.uniform1i(box.at.tiles, 0);
    gl.uniform1i(box.at.runs, 1);
    gl.uniform2f(box.at.room, width, height);
  }

  draw(batch: Batch) {
    if (!batch.count) return;
    const { gl, box } = this;
    let held = this.lists.get(batch);
    if (!held) {
      held = { buffer: gl.createBuffer()!, array: gl.createVertexArray()!, version: -1, room: 0 };
      this.lists.set(batch, held);
      gl.bindVertexArray(held.array);
      gl.bindBuffer(gl.ARRAY_BUFFER, held.buffer);
      let offset = 0;
      for (const [i, size, bytes] of [[0, 4, 16], [1, 4, 16], [2, 4, 4], [3, 4, 16]] as const) {
        gl.enableVertexAttribArray(i);
        gl.vertexAttribPointer(i, size, i === 2 ? gl.UNSIGNED_BYTE : gl.FLOAT, i === 2, FLOATS * 4, offset);
        gl.vertexAttribDivisor(i, 1);
        offset += bytes;
      }
    } else gl.bindVertexArray(held.array);
    if (held.version !== batch.version) {
      gl.bindBuffer(gl.ARRAY_BUFFER, held.buffer);
      const used = batch.count * FLOATS;
      if (held.room < used) {
        held.room = batch.floats.length;
        gl.bufferData(gl.ARRAY_BUFFER, held.room * 4, gl.DYNAMIC_DRAW);
      }
      gl.bufferSubData(gl.ARRAY_BUFFER, 0, batch.floats, 0, used);
      held.version = batch.version;
    }
    gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, batch.count);
  }

  private query: WebGLQuery | null = null;
  timed(spent: (ms: number) => void) {
    const { gl } = this;
    const none = () => undefined;
    const clock = gl.getExtension("EXT_disjoint_timer_query_webgl2") as { TIME_ELAPSED_EXT: number } | null;
    if (!clock) return none;
    if (this.query) {
      if (!gl.getQueryParameter(this.query, gl.QUERY_RESULT_AVAILABLE)) return none;
      spent((gl.getQueryParameter(this.query, gl.QUERY_RESULT) as number) / 1e6);
      gl.deleteQuery(this.query);
    }
    this.query = gl.createQuery();
    if (!this.query) return none;
    gl.beginQuery(clock.TIME_ELAPSED_EXT, this.query);
    return () => gl.endQuery(clock.TIME_ELAPSED_EXT);
  }
}
