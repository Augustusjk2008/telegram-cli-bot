/* What the graphics card runs. In every texture the first row is the top one, as in a picture. */

/** One box of a list; see batch.ts. */
export const BOX_VERTEX = `#version 300 es
layout(location=0) in vec4 box; layout(location=1) in vec4 par; layout(location=2) in vec4 ink; layout(location=3) in vec4 way;
uniform vec2 room;
out vec2 at; flat out vec2 half_; flat out vec4 vPar; flat out vec4 vInk; flat out vec4 vWay;
void main() {
  vec2 q = vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2. - 1.;
  bool picture = way.x > 1.5 && way.x < 3.5;
  // One pixel more for the soft edge of what is not a picture.
  at = q * (box.zw + (picture ? 0. : 1.));
  half_ = box.zw; vPar = par; vInk = ink; vWay = way;
  float s = sin(way.y), c = cos(way.y);
  vec2 p = box.xy + vec2(at.x * c - at.y * s, at.x * s + at.y * c);
  gl_Position = vec4(p.x / room.x * 2. - 1., 1. - p.y / room.y * 2., 0., 1.);
}`;

export const BOX_FRAGMENT = `#version 300 es
precision highp float;
uniform sampler2D tiles; uniform sampler2D runs;
in vec2 at; flat in vec2 half_; flat in vec4 vPar; flat in vec4 vInk; flat in vec4 vWay;
out vec4 color;
float box(vec2 p, vec2 b, float r) { vec2 d = abs(p) - b + r; return length(max(d, 0.)) + min(max(d.x, d.y), 0.) - r; }
void main() {
  int kind = int(vWay.x + .5);
  float strong = vInk.a;
  if (kind == 2) {
    vec4 c = texture(tiles, mix(vPar.xy, vPar.zw, at / half_ * .5 + .5));
    color = mix(c, vec4(vInk.rgb, 1.) * c.a, vWay.z) * strong;
    return;
  }
  if (kind == 3) { color = texture(runs, mix(vPar.xy, vPar.zw, at / half_ * .5 + .5)) * strong; return; }
  float cover = 0.;
  if (kind == 0) cover = clamp(.5 - box(at, half_, vWay.z), 0., 1.);
  else if (kind == 1) { float d = box(at, half_, vWay.w); cover = clamp(.5 - d, 0., 1.) * clamp(.5 + d + vWay.z, 0., 1.); }
  else if (kind == 4) {
    cover = clamp(.5 + half_.x - abs(at.x), 0., 1.) * clamp(.5 + half_.y - abs(at.y), 0., 1.);
    if (vPar.x > 0.) { float s = mod(at.x + half_.x + vPar.z, vPar.x); cover *= clamp(.5 + min(s, vPar.y - s), 0., 1.); }
  } else if (kind == 5) {
    float r = length(at), a = atan(at.x, -at.y), from = vPar.y, to = vPar.z;
    // Angles count from where the arc begins, so that it may pass the bottom.
    float turn = mod(a - from, 6.2831853);
    float along = min(turn, 6.2831853 - turn) * r, over = (turn - (to - from)) * r;
    cover = clamp(.5 + vWay.z * .5 - abs(r - vPar.x), 0., 1.) * (turn <= to - from ? 1. : max(0., 1. - min(along, over)));
  } else if (kind == 6) {
    float s = mod(at.x + at.y, vWay.z), d = min(s, vWay.z - s) * .7071;
    cover = clamp(.5 - box(at, half_, 0.), 0., 1.) * clamp(.5 + vWay.w * .5 - d, 0., 1.);
  } else {
    float d = (length(at / half_) - 1.) * min(half_.x, half_.y);
    cover = clamp(.5 - d, 0., 1.) * (vWay.z > 0. ? clamp(.5 + d + vWay.z, 0., 1.) : 1.);
  }
  color = vec4(vInk.rgb, 1.) * (cover * strong);
}`;

/** Covers whatever part of the picture is open for drawing. */
export const WHOLE_VERTEX = `#version 300 es
void main() { gl_Position = vec4(vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2. - 1., 0., 1.); }`;

/**
 * How much of her paint is still there. It tells how long she has been away, so there are four stages
 * that differ also from afar. At 1 she is painted; below that the paint bleaches and her lines come
 * through it in ink. At about .36 she becomes a print in a single ink, like a blueprint photograph:
 * all her shades are there, of her colours only a breath, which goes too. With `ghost` no paint is left
 * at all, only her pattern: see girls/pattern.ts. On dark paper the print is one in silver.
 */
export const FINISH_FRAGMENT = `#version 300 es
precision highp float;

uniform sampler2D body;
uniform ivec2 from;
uniform vec2 size;
uniform float fine;
uniform float finish;
uniform float ghost;
// So many rows below her painted self lies her pattern.
uniform float below;
uniform float dark;
uniform float rim;
uniform vec3 pen;
uniform vec3 paper;
out vec4 color;

const vec3 LUMA = vec3(.30, .59, .11);
const float TAU = 6.28318530718;

vec4 bodyAt(vec2 p) { return texture(body, p * size); }

// Every part of her pattern in one tone, with the same thin line round each of them. It is cut out of paper, so that nothing behind her runs through it.
vec4 drawn(vec2 p) {
  vec4 c = bodyAt(p);
  if (c.a < .004) return vec4(0.);
  // Between two parts lies one line, however little their numbers differ: it is where half of what is round a pixel belongs to each.
  float inner = 1., low = c.g / c.a, high = low, sum = low;
  for (int i = 0; i < 8; i += 1) {
    float a = float(i) * TAU / 8.;
    vec2 way = vec2(cos(a), sin(a)) * fine;
    inner = min(inner, bodyAt(p + way * 1.5).a);
    vec4 n = bodyAt(p + way * .85);
    float part = n.a > .5 ? n.g / n.a : low;
    low = min(low, part);
    high = max(high, part);
    sum += part;
  }
  float edge = c.a * smoothstep(.1, .62, c.a - inner);
  float apart = high - low;
  float seam = c.a * smoothstep(.04, .08, apart) * (1. - smoothstep(.1, .4, abs(sum / 9. - (high + low) * .5) / max(apart, .01)));
  // On dark paper her skin is the lightest, or nobody could make out her face; its lines are then the paper.
  float tone = c.r / c.a, wash = dark > .5 ? c.a * mix(.74, .15, sqrt(tone)) * (1. - c.b * .9) : max(c.b * .8, c.a * mix(.05, .24, tone));
  float ink = min(1., max(max(edge * .9, seam * .62), wash));
  return vec4(mix(paper, pen, ink) * c.a, c.a);
}

vec4 looks(vec2 p) {
  vec4 outline = ghost > 0. ? drawn(p + vec2(0., below)) : vec4(0.);
  if (ghost >= 1.) return outline;
  vec4 c = bodyAt(p);
  float a0 = c.a;
  if (a0 < .004) return outline * ghost;

  // Two rings of eight points: brightness and alpha of each.
  float inner = 1.;
  vec2 near = vec2(0.), far = vec2(0.);
  for (int i = 0; i < 8; i += 1) {
    float a = float(i) * TAU / 8., b = a + TAU / 16.;
    vec2 d = vec2(cos(a), sin(a)), e = vec2(cos(b), sin(b));
    vec4 n = bodyAt(p + d * 1.05 * fine), f = bodyAt(p + e * 2.6 * fine);
    inner = min(inner, n.a);
    near += vec2(dot(n.rgb, LUMA), n.a);
    far += vec2(dot(f.rgb, LUMA), f.a);
  }
  float l0 = dot(c.rgb, LUMA) / a0;
  float light = (l0 * a0 * 2. + near.x) / (a0 * 2. + near.y);
  float around = (near.x + far.x) / max(near.y + far.y, .01);
  // The line round her lies inside of her outline: a pen draws one line, not two.
  float edge = a0 * smoothstep(.1, .62, a0 - inner);

  // Whatever is darker than its surroundings is a line of the painting, also in dark clothes.
  float line = a0 * smoothstep(.05, .26, (around - mix(l0, light, .25)) / max(around, .12));
  float worn = 1. - smoothstep(.36, .95, finish);
  float printed = 1. - smoothstep(.3, .42, finish);
  float age = 1. - smoothstep(0., .36, finish);

  // Her paint, bleached a little, and the lines that come through it.
  vec3 own = c.rgb / a0;
  // Where she is as dark as the paper, a thin light line says where she ends.
  if (rim > 0.) own = mix(own, mix(paper, pen, rim), edge * (1. - smoothstep(.12, .3, l0 - dot(paper, LUMA))));
  vec3 fill = mix(own, paper, worn * .3);
  if (dark > .5) fill = mix(mix(fill, paper, line * worn * .7), pen, edge * worn * .5);
  else fill = mix(fill, pen, max(edge * .85, line * .7) * worn);

  if (printed > 0.) {
    // Her shades in the one ink, sharpened so that it looks printed and not blurred, and on dark paper her lights. The older a print, the paler.
    float sharp = clamp(l0 + (l0 - around) * .9, 0., 1.);
    vec3 print = dark > .5
      ? mix(mix(paper, pen, smoothstep(0., .95, sharp) * mix(.95, .7, age)), pen, edge * .55)
      : mix(paper, pen, max(smoothstep(.03, 1., 1. - sharp) * mix(.95, .68, age), max(edge * .8, line * mix(.75, .6, age))));
    fill = mix(fill, mix(print, own, (1. - age) * (1. - age) * .3), printed);
  }
  // Who comes back from being a pattern goes through the print.
  return mix(vec4(fill * a0, a0), outline, ghost);
}

void main() {
  vec2 p = gl_FragCoord.xy - vec2(from);
  if (finish >= .95 && ghost == 0.) { color = rim == 0. ? bodyAt(p) : looks(p); return; }
  // Her lines are hardly wider than a pixel. Looked at once for each they would be steps.
  color = vec4(0.);
  for (int i = 0; i < 4; i += 1) color += looks(p + vec2(i & 1, i >> 1) * .5 - .25) * .25;
}
`;
