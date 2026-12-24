import type { Art, Layer, Outfit } from "./mesh";

/*
 * Prints painted parts on one hidden canvas that serves every pane of the page, because browsers
 * allow only a handful of WebGL contexts. All girls share one texture with the face, the hands and
 * the things they hold; each has one of her own.
 */

const VERTEX = `#version 300 es
layout(location=0) in vec2 p; layout(location=1) in vec2 uv; layout(location=2) in vec2 mask; layout(location=3) in vec2 look; layout(location=4) in vec4 dye;
uniform vec4 frame;
out vec2 vUv; out vec2 vMask; out vec2 vLook; out vec4 vDye;
void main() { vUv = uv; vMask = mask; vLook = look; vDye = dye; gl_Position = vec4(p * frame.xy + frame.zw, 0., 1.); }`;

/** `dye.a`: 2 is a flat colour, 1 makes the painted one stronger, -1 marks clothes. */
const PART = `#version 300 es
precision highp float;
uniform sampler2D own; uniform sampler2D kit; uniform vec4 cloth; uniform vec4 trim;
in vec2 vUv; in vec2 vMask; in vec2 vLook; in vec4 vDye;
out vec4 color;
void main() {
  // Slightly sharper than the card would choose, or small girls look soft.
  vec2 dx = dFdx(vUv) * .7, dy = dFdy(vUv) * .7, mx = dFdx(vMask) * .7, my = dFdy(vMask) * .7;
  vec4 c = vUv.x > 1.5 ? textureGrad(kit, vUv - vec2(2., 0.), dx, dy) : textureGrad(own, vUv, dx, dy);
  if (vMask.x >= 0.) c *= smoothstep(.35, .65, textureGrad(kit, vMask, mx, my).a);
  if (vDye.a > 1.5) c.rgb = vDye.rgb * c.a;
  else if (vDye.a > .5) c.rgb = min(c.rgb * vDye.rgb, vec3(c.a));
  else if (vDye.a < -.5 && cloth.a > 0. && c.a > .01) {
    vec3 p = c.rgb / c.a;
    float most = max(p.r, max(p.g, p.b));
    float rich = (most - min(p.r, min(p.g, p.b))) / max(most, .01);
    float grey = dot(p, vec3(.3, .59, .11));
    float isTrim = smoothstep(.5, .62, rich) * smoothstep(.5, .66, most);
    float isCloth = smoothstep(.5, .36, most) * (1. - isTrim);
    p = mix(p, cloth.rgb * grey * 4.6, isCloth);
    p = mix(p, trim.rgb * grey * 1.75, isTrim);
    c.rgb = min(p, 1.) * c.a;
  }
  c.rgb *= vLook.x;
  color = c * vLook.y;
}`;

const QUAD = `#version 300 es
void main() { gl_Position = vec4(vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2. - 1., 0., 1.); }`;

/**
 * How far the figure is from every point, in two passes: along the rows first, then along the columns.
 * What a point keeps is the nearest pixel of its row and how much of that pixel is covered.
 */
const NEAR = `#version 300 es
precision highp float;
uniform sampler2D body; uniform ivec2 room; uniform int reach;
out vec4 color;
void main() {
  ivec2 p = ivec2(gl_FragCoord.xy);
  float best = 255.; vec2 keep = vec2(1., 0.);
  for (int i = -reach; i <= reach; i += 1) {
    int x = p.x + i;
    if (x < 0 || x >= room.x) continue;
    float a = texelFetch(body, ivec2(x, p.y), 0).a;
    if (a < .1) continue;
    float d = abs(float(i)) + .5 - a;
    if (d < best) { best = d; keep = vec2(abs(float(i)) / 255., a); }
  }
  color = vec4(keep, 0., 1.);
}`;

/** The die-cut edge: a dark line of constant width round the figure, then the white of the sticker. */
const EDGE = `#version 300 es
precision highp float;
uniform sampler2D body; uniform sampler2D near; uniform ivec2 room; uniform ivec2 from; uniform int reach;
uniform float border; uniform float line; uniform vec4 white; uniform vec4 ink; uniform vec4 cut;
out vec4 color;
void main() {
  ivec2 p = ivec2(gl_FragCoord.xy) - from;
  vec4 c = texelFetch(body, p, 0);
  vec4 o = vec4(0.);
  if (border > 0. && c.a < .999) {
    float d = 255.;
    for (int i = -reach; i <= reach; i += 1) {
      int y = p.y + i;
      if (y < 0 || y >= room.y) continue;
      vec2 n = texelFetch(near, ivec2(p.x, y), 0).rg;
      if (n.g > 0.) d = min(d, length(vec2(n.r * 255., float(i))) + .5 - n.g);
    }
    if (cut.a > 0.) o = cut * clamp(border + 1.6 - d, 0., 1.);
    o = mix(o, white, clamp(border + .5 - d, 0., 1.));
    if (line > 0.) o = mix(o, ink, clamp(line + .5 - d, 0., 1.) * ink.a);
  }
  color = c + o * (1. - c.a);
}`;

const FLOATS = 12;
const MOST_CORNERS = 9000;

export type Edge = {
  /** Width of the white border and of the dark line inside it, in units. */
  border: number;
  line?: number;
  ink: string;
  white?: string;
  /** A hairline round the border, for paper as light as the border itself. */
  cut?: string;
};

const NOTHING: Rgba = [0, 0, 0, 0];
type Rgba = readonly [number, number, number, number];
const seen = new Map<string, Rgba>();
function rgba(hex: string | undefined): Rgba {
  if (!hex) return NOTHING;
  let value = seen.get(hex);
  if (!value) {
    value = [parseInt(hex.slice(1, 3), 16) / 255, parseInt(hex.slice(3, 5), 16) / 255, parseInt(hex.slice(5, 7), 16) / 255, 1];
    seen.set(hex, value);
  }
  return value;
}

export class Press {
  private readonly canvas = document.createElement("canvas");
  private readonly gl: WebGL2RenderingContext;
  private readonly pictures = new Map<Art, { image: TexImageSource; texture: WebGLTexture | null }>();
  private readonly verts = new Float32Array(MOST_CORNERS * FLOATS);
  private readonly tris = new Uint16Array(60000);
  private programs!: Record<"part" | "near" | "edge", WebGLProgram>;
  private at: Record<string, WebGLUniformLocation | null> = {};
  private vertices: WebGLBuffer | null = null;
  private triangles: WebGLBuffer | null = null;
  private mesh: WebGLVertexArrayObject | null = null;
  private bare: WebGLVertexArrayObject | null = null;
  /** The figure, and the distances to it. */
  private sheets: { target: WebGLFramebuffer | null; texture: WebGLTexture | null }[] = [];
  private held: [number, number] = [0, 0];
  private working = false;

  constructor(private readonly kit: Art) {
    const gl = this.canvas.getContext("webgl2", { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, stencil: false, powerPreference: "low-power" });
    if (!gl) throw new Error("WebGL2 is missing");
    this.gl = gl;
    this.canvas.addEventListener("webglcontextlost", (event) => { event.preventDefault(); this.working = false; });
    this.canvas.addEventListener("webglcontextrestored", () => this.prepare());
    this.prepare();
  }

  /** Everything on the graphics card; done again when the card has forgotten it. */
  private prepare() {
    const { gl } = this;
    const make = (vertex: string, fragment: string, name: string) => {
      const program = gl.createProgram()!;
      for (const [kind, source] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]] as const) {
        const shader = gl.createShader(kind)!;
        gl.shaderSource(shader, source);
        gl.compileShader(shader);
        if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader) ?? "shader");
        gl.attachShader(program, shader);
      }
      gl.linkProgram(program);
      if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program) ?? "program");
      const count = gl.getProgramParameter(program, gl.ACTIVE_UNIFORMS) as number;
      for (let i = 0; i < count; i += 1) {
        const info = gl.getActiveUniform(program, i)!;
        this.at[`${name}.${info.name}`] = gl.getUniformLocation(program, info.name);
      }
      return program;
    };
    this.programs = { part: make(VERTEX, PART, "part"), near: make(QUAD, NEAR, "near"), edge: make(QUAD, EDGE, "edge") };
    this.vertices = gl.createBuffer();
    this.triangles = gl.createBuffer();
    this.mesh = gl.createVertexArray();
    this.bare = gl.createVertexArray();
    gl.bindVertexArray(this.mesh);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.vertices);
    gl.bufferData(gl.ARRAY_BUFFER, this.verts.byteLength, gl.STREAM_DRAW);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.triangles);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, this.tris.byteLength, gl.STREAM_DRAW);
    let offset = 0;
    [2, 2, 2, 2, 4].forEach((size, i) => {
      gl.enableVertexAttribArray(i);
      gl.vertexAttribPointer(i, size, gl.FLOAT, false, FLOATS * 4, offset);
      offset += size * 4;
    });
    this.sheets = [0, 1].map(() => ({ target: gl.createFramebuffer(), texture: gl.createTexture() }));
    this.held = [0, 0];
    gl.disable(gl.DEPTH_TEST);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.enable(gl.SCISSOR_TEST);
    gl.clearColor(0, 0, 0, 0);
    this.working = true;
    for (const [art, { image }] of this.pictures) this.load(art, image);
  }

  /** Takes a painting to the graphics card, with smaller copies for small girls. */
  load(art: Art, image: TexImageSource) {
    const { gl } = this;
    const texture = gl.createTexture();
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    const sharp = gl.getExtension("EXT_texture_filter_anisotropic");
    if (sharp) gl.texParameterf(gl.TEXTURE_2D, sharp.TEXTURE_MAX_ANISOTROPY_EXT, 4);
    this.pictures.set(art, { image, texture });
  }

  has(art: Art) { return this.working && this.pictures.has(art) && this.pictures.has(this.kit); }

  /** Room for a picture of this size; it only grows. */
  private room(w: number, h: number) {
    const { gl, canvas } = this;
    if (canvas.width < w) canvas.width = Math.ceil(w / 64) * 64;
    if (canvas.height < h) canvas.height = Math.ceil(h / 64) * 64;
    if (this.held[0] >= w && this.held[1] >= h) return;
    this.held = [Math.max(this.held[0], canvas.width), Math.max(this.held[1], canvas.height)];
    gl.activeTexture(gl.TEXTURE0);
    for (const { target, texture } of this.sheets) {
      gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, this.held[0], this.held[1], 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      gl.bindFramebuffer(gl.FRAMEBUFFER, target);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0);
    }
  }

  private fill(layers: readonly Layer[]) {
    const { verts, tris } = this;
    let [v, t, base] = [0, 0, 0];
    for (const { mesh, mask, tint } of layers) {
      const { out, uv, corners, index } = mesh;
      if (base + corners > MOST_CORNERS || t + index.length > tris.length) break;
      const light = tint?.light ?? 1;
      const alpha = tint?.alpha ?? 1;
      const dye = tint?.gain ?? rgba(tint?.flat);
      const kind = tint?.flat ? 2 : tint?.gain ? 1 : tint?.cloth ? -1 : 0;
      const cutter = mask ? mesh.mask : null;
      for (let j = 0; j < corners * 2; j += 2) {
        verts[v] = out[j]; verts[v + 1] = out[j + 1];
        verts[v + 2] = uv[j]; verts[v + 3] = uv[j + 1];
        verts[v + 4] = cutter ? cutter[j] : -1; verts[v + 5] = cutter ? cutter[j + 1] : -1;
        verts[v + 6] = light; verts[v + 7] = alpha;
        verts[v + 8] = dye[0]; verts[v + 9] = dye[1]; verts[v + 10] = dye[2]; verts[v + 11] = kind;
        v += FLOATS;
      }
      for (let i = 0; i < index.length; i += 1) tris[t + i] = index[i] + base;
      t += index.length;
      base += corners;
    }
    return { floats: v, count: t };
  }

  /**
   * Prints the parts of one girl, or a single thing, into a pane. The units of `c` are set up already;
   * a point (x, y) of the girl lands at (at + (x, y) * scale) in them, and `flip` mirrors her.
   */
  print(c: CanvasRenderingContext2D, art: Art, layers: readonly Layer[], at: readonly [number, number], scale: readonly [number, number], flip: boolean, { border, line = 0.32, ink, white = "#ffffff", cut }: Edge, outfit?: Outfit) {
    const own = this.pictures.get(art)?.texture;
    const kit = this.pictures.get(this.kit)?.texture;
    if (!this.working || !own || !kit || !layers.length) return;
    // Only the space she takes up is worked on.
    let [x0, y0, x1, y1] = [Infinity, Infinity, -Infinity, -Infinity];
    for (const { mesh: { out } } of layers) {
      for (let i = 0; i < out.length; i += 2) {
        if (out[i] < x0) x0 = out[i];
        if (out[i] > x1) x1 = out[i];
        if (out[i + 1] < y0) y0 = out[i + 1];
        if (out[i + 1] > y1) y1 = out[i + 1];
      }
    }
    if (!Number.isFinite(x0 + x1 + y0 + y1)) return;
    if (flip) [x0, x1] = [-x1, -x0];
    const now = c.getTransform();
    const [kx, ky] = [now.a * scale[0], now.d * scale[1]];
    const pad = border * now.a + 3;
    const [px, py] = [now.a * at[0] + now.e, now.d * at[1] + now.f];
    // Whole pixels, or everything would be blurred once more. What lies outside the pane is left out.
    const left = Math.max(-pad, Math.floor(px + x0 * kx - pad));
    const top = Math.max(-pad, Math.floor(py + y0 * ky - pad));
    const w = Math.ceil(Math.min(c.canvas.width + pad, px + x1 * kx + pad) - left);
    const h = Math.ceil(Math.min(c.canvas.height + pad, py + y1 * ky + pad) - top);
    if (w < 2 || h < 2) return;
    this.draw(own, kit, layers, { w, h, kx: flip ? -kx : kx, ky, ox: px - left, oy: py - top }, { border: border * now.a, line: Math.max(0.75, line * now.a), ink, white, cut }, outfit);
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.drawImage(this.canvas, 0, 0, w, h, left, top, w, h);
    c.setTransform(now);
  }

  private draw(own: WebGLTexture, kit: WebGLTexture, layers: readonly Layer[], { w, h, kx, ky, ox, oy }: { w: number; h: number; kx: number; ky: number; ox: number; oy: number }, { border, line, ink, white, cut }: { border: number; line: number; ink: string; white: string; cut?: string }, outfit?: Outfit) {
    const { gl, at, programs, sheets } = this;
    this.room(w, h);
    gl.bindVertexArray(this.mesh);
    gl.useProgram(programs.part);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.vertices);
    const { floats, count } = this.fill(layers);
    gl.bufferSubData(gl.ARRAY_BUFFER, 0, this.verts, 0, floats);
    gl.bufferSubData(gl.ELEMENT_ARRAY_BUFFER, 0, this.tris, 0, count);
    gl.bindFramebuffer(gl.FRAMEBUFFER, sheets[0].target);
    gl.viewport(0, 0, w, h);
    gl.scissor(0, 0, w, h);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, kit);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, own);
    gl.uniform1i(at["part.own"], 0);
    gl.uniform1i(at["part.kit"], 1);
    gl.uniform4fv(at["part.cloth"], rgba(outfit?.cloth));
    gl.uniform4fv(at["part.trim"], rgba(outfit?.trim));
    gl.uniform4f(at["part.frame"], 2 * kx / w, -2 * ky / h, 2 * ox / w - 1, 1 - 2 * oy / h);
    gl.drawElements(gl.TRIANGLES, count, gl.UNSIGNED_SHORT, 0);

    const reach = Math.ceil(border + 2);
    gl.bindVertexArray(this.bare);
    gl.bindTexture(gl.TEXTURE_2D, sheets[0].texture);
    if (border > 0) {
      gl.bindFramebuffer(gl.FRAMEBUFFER, sheets[1].target);
      gl.useProgram(programs.near);
      gl.uniform1i(at["near.body"], 0);
      gl.uniform2i(at["near.room"], w, h);
      gl.uniform1i(at["near.reach"], reach);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    }
    const y = this.canvas.height - h;
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.useProgram(programs.edge);
    gl.viewport(0, y, w, h);
    gl.scissor(0, y, w, h);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, sheets[1].texture);
    gl.uniform1i(at["edge.body"], 0);
    gl.uniform1i(at["edge.near"], 1);
    gl.uniform2i(at["edge.room"], w, h);
    gl.uniform2i(at["edge.from"], 0, y);
    gl.uniform1i(at["edge.reach"], reach);
    gl.uniform1f(at["edge.border"], border);
    gl.uniform1f(at["edge.line"], line);
    gl.uniform4fv(at["edge.white"], rgba(white));
    gl.uniform4fv(at["edge.ink"], rgba(ink));
    gl.uniform4fv(at["edge.cut"], rgba(cut));
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  }
}
