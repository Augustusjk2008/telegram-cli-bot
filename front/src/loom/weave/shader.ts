export const VERTEX_SHADER = `#version 300 es
uniform vec4 uRect; // left, top, right, bottom in device px, y down
uniform vec2 uView;
void main() {
  vec2 corner = vec2(gl_VertexID & 1, (gl_VertexID >> 1) & 1);
  vec2 px = mix(uRect.xy, uRect.zw, corner);
  gl_Position = vec4(px.x / uView.x * 2.0 - 1.0, 1.0 - px.y / uView.y * 2.0, 0.0, 1.0);
}`;

/*
 * Lights every thread as a round yarn: across the yarn the surface curves away, and along it the
 * yarn dives where the draft says it passes under the next one. Long floats stay flat and catch the
 * light as one sheet, which is what makes satin shine and plain weave look matt.
 */
export const FRAGMENT_SHADER = `#version 300 es
precision highp float;
precision highp int;
precision highp usampler2D;

uniform usampler2D uCells;
uniform ivec2 uSize;
uniform int uTall;        // picks in one column of the texture
uniform vec2 uView;
uniform vec2 uOrigin;
uniform float uPitch;
uniform int uBare;        // 1: only the warps, hanging below the woven part
uniform float uBareLength;
uniform vec3 uYarn[8];
uniform vec3 uDye;
uniform vec3 uUndyed;
uniform float uFade;
uniform float uDrape;
uniform float uFoldWidth;
uniform float uPhase;
uniform vec3 uLight;
uniform vec2 uHem;        // top and bottom edge of the cloth in device px
uniform float uSeed;
uniform vec3 uLamp;       // colour and strength of the light
uniform float uLampReach; // device px over which it fades downwards; 0 lights the whole cloth
out vec4 color;

float hash(float n) { return fract(sin(n * 91.3458 + uSeed * 7.13) * 47453.5453); }
float hash2(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233)) + uSeed) * 43758.5453); }
float smoothNoise(float x, float id) {
  float i = floor(x), f = fract(x);
  f = f * f * (3.0 - 2.0 * f);
  return mix(hash2(vec2(i, id)), hash2(vec2(i + 1.0, id)), f);
}

uint cellAt(ivec2 c) {
  c.x = clamp(c.x, 0, uSize.x - 1);
  c.y = clamp(c.y, 0, uSize.y - 1);
  return texelFetch(uCells, ivec2(c.y / uTall * uSize.x + c.x, c.y % uTall), 0).r;
}
bool weftUpAt(ivec2 c) { return (cellAt(c) & 3u) == 1u; }

void main() {
  vec2 px = vec2(gl_FragCoord.x, uView.y - gl_FragCoord.y);
  vec2 cloth = (px - uOrigin) / uPitch;
  float bareY = 0.0;
  if (uBare == 1) {
    bareY = (px.y - uOrigin.y) / max(1.0, uBareLength);
    float id = floor(cloth.x);
    cloth.x += sin(bareY * 5.0 + hash(id) * 6.283 + uPhase) * 0.34 * bareY + (hash(id + 40.0) - 0.5) * 0.5 * bareY;
  }
  ivec2 cell = ivec2(floor(cloth));
  vec2 f = fract(cloth) * 2.0 - 1.0;
  uint value = cellAt(cell);
  bool bare = uBare == 1 || (value & 2u) != 0u;
  bool weftUp = !bare && (value & 1u) != 0u;
  bool undyed = (value & 32u) != 0u;

  float along = weftUp ? f.x : f.y;
  float across = weftUp ? f.y : f.x;
  float run = weftUp ? cloth.x : cloth.y;
  float id = weftUp ? float(cell.y) + 1000.0 : float(cell.x);

  bool before, after;
  if (weftUp) {
    before = !weftUpAt(cell + ivec2(-1, 0));
    after = !weftUpAt(cell + ivec2(1, 0));
  } else {
    before = weftUpAt(cell + ivec2(0, -1));
    after = weftUpAt(cell + ivec2(0, 1));
  }
  if (bare) { before = false; after = false; }
  float dive = ((along < 0.0 && before) || (along > 0.0 && after)) ? smoothstep(0.2, 1.05, abs(along)) : 0.0;

  float thickness = (bare ? 0.62 : 0.97) - 0.08 * hash(id + 3.0);
  float c = across / thickness;
  float body = sqrt(max(0.0, 1.0 - c * c));

  // The spin of the yarn: fine slanting ridges, only where a thread is wide enough to show them.
  float ridges = smoothstep(3.0, 7.0, uPitch);
  float twist = sin((run * 2.2 + c * 0.75 + hash(id) * 3.0) * 6.283) * ridges;

  float tiltAlong = sign(along) * dive * 0.95 + twist * 0.16;
  float tiltAcross = c * 0.9;
  vec3 yarnNormal = vec3(tiltAlong, tiltAcross, body + 0.42);
  vec3 normal = normalize(weftUp ? yarnNormal : yarnNormal.yxz);
  vec3 yarnTangent = vec3(1.0, 0.0, -tiltAlong * 0.8);
  vec3 tangent = normalize(weftUp ? yarnTangent : yarnTangent.yxz);

  // Hanging cloth falls in long vertical folds.
  float foldAt = px.x / uFoldWidth * 6.283 + uPhase + 0.55 * sin(px.y / (uFoldWidth * 5.5) + uPhase * 0.7 + uSeed);
  float fold = uDrape * sin(foldAt);
  normal = normalize(normal + vec3(fold * 0.42, 0.0, 0.0));
  tangent = normalize(tangent + vec3(0.0, 0.0, -fold * 0.42) * abs(tangent.x));

  vec3 base;
  if (weftUp) base = uYarn[int((value >> 2u) & 7u)];
  else base = undyed ? uUndyed : uDye;

  // No two dyed threads take the vat alike.
  float streak = hash(id + 11.0) * 0.6 + smoothNoise(run * 0.03, id) * 0.4;
  base *= 0.86 + 0.28 * streak;
  // Sun: the dye lifts towards the paler colour of the worn fibre.
  vec3 worn = mix(vec3(dot(base, vec3(0.25, 0.6, 0.15))), base, 0.62);
  base = mix(base, pow(worn, vec3(0.62)) * 0.92, uFade);

  vec3 light = normalize(uLight);
  float wrap = clamp(dot(normal, light) * 0.78 + 0.22, 0.0, 1.0);
  vec3 halfway = normalize(light + vec3(0.0, 0.0, 1.0));
  float th = dot(tangent, halfway);
  float sheen = pow(max(0.0, 1.0 - th * th), 22.0) * body * (1.0 - dive);
  bool ground = weftUp && ((value >> 2u) & 7u) == 0u;
  float gap = mix(ground ? 0.6 : 0.3, 1.0, smoothstep(0.0, 0.62, body)) * (1.0 - (ground ? 0.12 : 0.5) * dive);

  vec3 lit = base * (0.24 + 0.98 * wrap) * gap;
  lit += (base * 0.75 + 0.05) * sheen * (weftUp ? 0.34 : 0.2) * (1.0 - 0.6 * uFade);
  lit *= 1.0 + fold * 0.16;
  lit *= 0.965 + 0.07 * hash2(floor(px));

  // Both cut edges roll over a little.
  float toTop = (px.y - uHem.x) / (uPitch * 2.4);
  float toBottom = (uHem.y - px.y) / (uPitch * 2.4);
  if (uBare == 0) lit *= mix(0.55, 1.0, clamp(min(toTop, toBottom) + 0.25, 0.0, 1.0));

  lit *= uLamp;
  if (uLampReach > 0.0) lit *= mix(0.42, 1.0, exp(-px.y / uLampReach));

  float alpha = 1.0;
  if (bare) {
    alpha = smoothstep(0.0, 0.5, body);
    if (uBare == 1) {
      float end = 0.8 + 0.2 * hash(id + 21.0);
      alpha *= 1.0 - smoothstep(end - 0.04, end, bareY);
      lit *= 0.92 + 0.2 * (1.0 - smoothstep(0.0, 0.12, bareY)) * -1.0;
    }
  }
  color = vec4(pow(max(lit, 0.0), vec3(1.0 / 2.2)) * alpha, alpha);
}`;
