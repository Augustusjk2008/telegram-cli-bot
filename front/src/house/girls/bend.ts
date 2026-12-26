import { clamp, lerp } from "./geo";
import type { Figure } from "./figure";
import { Girl, type Look, type Prop } from "./girl";
import { rgba, type Layer, type Mesh, type Outfit, type Tint } from "./mesh";
import { PATTERN, type Sort } from "./pattern";
import { kit, LAP, UNIT, type Lap, type Puppet, type Side } from "./puppet";
import type { Course, Tie } from "./strand";

export type Frame = readonly [sx: number, sy: number, ox: number, oy: number];

const HAND = ["open", "fist", "point", "palm", "flat", "pinch"];
const MOUTH = ["smile", "flat", "open", "o", "cat", "wave", "pout", "talk"];
const EYE = ["open", "asleep", "tight", "happy"];
const PROP = ["code", "answer", "cup", "book", "plane", "sign", "keys"];
const SIDES = ["near", "far"] as const;
const POINTS = 18;
/** Room for the skeleton, five falls, two locks and four soft things of her own. */
const ROWS = 118;
const STRIDE = 12 * 4;
const K = { body: 0, face: 1, cap: 2, shade: 3, blush: 4, strand: 5, hair: 6, limb: 7,
  skirt: 8, boot: 9, hand: 10, ear: 11, spin: 12, white: 13, iris: 14, lash: 15,
  stroke: 16, mouth: 17, brow: 18, prop: 19, post: 20, wire: 21 };

const VERTEX = `#version 300 es
precision highp float;
layout(location=0) in vec4 rest;
layout(location=1) in vec4 part;
layout(location=2) in vec4 dye;
layout(location=3) in vec4 info;
layout(location=4) in vec4 a0;
layout(location=5) in vec4 a1;
layout(location=6) in vec4 a2;
layout(location=7) in vec4 a3;
layout(location=8) in vec4 b0;
layout(location=9) in vec4 b1;
layout(location=10) in vec4 b2;
layout(location=11) in vec4 b3;
uniform vec4 frame;
uniform vec4 s[${ROWS}];
uniform vec4 lids[22];
out vec2 vUv; out vec2 vMask; out vec2 vLook; out vec4 vDye;
flat out int picture; flat out int sort;

vec2 rotateBy(vec2 p, vec2 cs) { return p*cs.x + vec2(-p.y,p.x)*cs.y; }
vec2 turn(vec2 p, float t) { return rotateBy(p,vec2(cos(t),sin(t))); }
vec2 put(vec2 p, float z) {
  vec2 r = p-s[0].xy;
  vec4 h = s[1];
  vec2 d = vec2(r.x*h.z+z*h.w, r.y*h.x+(z*h.z-r.x*h.w)*h.y);
  return s[2].xy + rotateBy(s[0].xy+d-s[0].zw,s[2].zw);
}
float depth(vec2 p) {
  vec2 r = (p-s[0].xy-vec2(2,0))/vec2(18.5,20);
  return 12.5*sqrt(max(0.,1.-r.x*r.x*.9-r.y*r.y*.72));
}
vec2 face(vec2 p) { return put(p,depth(p)); }
vec2 follow(vec4 joints, vec4 weight, vec4 offset, vec4 angle) {
  ivec4 j = ivec4(joints);
  float a = s[int(angle.x)].z;
  float t = offset.z-a-(s[int(angle.y)].z-a)*offset.w;
  return s[j.x].xy*weight.x+s[j.y].xy*weight.y+s[j.z].xy*weight.z+s[j.w].xy*weight.w+turn(offset.xy,t);
}
vec2 gather(vec2 p) {
  if (p.y > -7.) p.y = -7.+6.4*tanh((p.y+7.)/6.4);
  return p;
}
vec2 skirt(vec2 p) {
  float f = info.x, w = info.y, sit = s[5].y;
  float wave = s[6].x*info.z + s[6].y*info.w;
  float sway = s[6].x*a0.x + s[6].y*a0.y;
  float x = mix(mix(a1.x,s[17].x,f),mix(a1.y,s[17].y,f),w);
  x += (s[5].z*1.1+.35*wave*s[6].z)*f*f + s[5].x*(5./5.2)*a0.z - s[5].w*a0.w;
  float y = s[3].w+s[5].x*s[4].y+(p.y-s[3].y)*(1.-s[17].z*sit)+sit*(w*f*1.6-.4*f)+.25*sway*f*s[6].z;
  // On the floor the cloth lies on it.
  if (y > -3.2) y = -3.2+2.9*tanh((y+3.2)/2.9);
  return vec2(x,y);
}
// The kit supplies two sets of lid curves. The iris moves before clipping.
vec2 eye(vec2 p, int k) {
  vec2 shift = k==${K.iris} ? s[7].xy : vec2(0);
  p += shift;
  int base = int(info.x);
  vec2 u = clamp((p.xx-a0.xy)*a0.zw,0.,1.)*vec2(8,10);
  ivec2 i = min(ivec2(u),ivec2(7,9));
  vec2 edge = mix(lids[base+i.x].xy,lids[base+i.x+1].xy,u.x-float(i.x))+info.y;
  float line = mix(lids[base+i.y].z,lids[base+i.y+1].z,u.y-float(i.y))+info.y;
  float arch = mix(mix(info.z,edge.y,.55)-.9,line,s[7].z);
  if (k==${K.lash}) p.y += arch-line;
  else {
    float cut = s[7].z>.97 ? edge.x : max(edge.x,arch);
    p.y = max(p.y,min(cut,a1.y+a1.w+shift.y));
    vUv.y = (a2.y+(p.y-shift.y-a1.y)/a1.w*a2.w)/info.w;
    if (k==${K.iris}) vMask = (b1.xy+(p-b0.xy)/b0.zw*b1.zw)/vec2(${kit.size.join(",")});
  }
  return face(p);
}
float stretch(float u,float start,float len,float edge) {
  if (u<.125) return start+u*8.*edge;
  if (u>.875) return start+len-(1.-u)*8.*edge;
  return start+edge+(u-.125)/.75*(len-2.*edge);
}
vec2 held(vec2 p, int k) {
  vec4 prop = s[14];
  if (s[15].z==0.) return prop.xy+turn((p-a0.xy-.5*a0.zw)*s[15].xy,prop.z);
  vec2 uv = (p-a0.xy)/a0.zw;
  float row = uv.y*9.;
  vec4 board = s[16];
  if (k==${K.post}) return vec2(prop.x+(uv.x-.5)*a0.z*.6,mix(board.y+board.w-1.5,prop.y+2.6,max(0.,row-5.)/4.));
  return vec2(stretch(uv.x,board.x,board.z,a0.z*.1),stretch(min(1.,row/5.),board.y,board.w,a0.w/18.));
}
void main() {
  int k = int(part.x);
  sort = k;
  picture = int(part.y);
  vLook = part.zw;
  vDye = dye;
  vMask = vec2(-1.);
  vUv = rest.zw;
  vec2 p = rest.xy;
  // Unused hands, expressions and props collapse outside the frame.
  gl_Position = vec4(2.,2.,0.,1.);
  if (k==${K.body}) {
    vec2 d = p-s[3].xy;
    d.y *= d.y>0. ? s[4].w : s[4].z;
    d.x += s[5].x*sqrt(max(0.,1.-d.x*d.x/81.));
    p = s[3].zw+rotateBy(d,s[4].xy);
  } else if (k==${K.face} || k==${K.blush}) {
    p = face(p);
    if (k==${K.blush}) vLook.y = s[6].w;
  } else if (k==${K.cap} || k==${K.shade}) {
    vec2 r = (p-s[0].xy)/18.4;
    r.y = min(0.,r.y);
    p = put(p,14.5*max(0.,1.-dot(r,r)));
    if (k==${K.shade}) { p += vec2(.25,1.25); vMask = info.xy; }
  } else if (k==${K.hair}) {
    p = gather(follow(a0,a1,a2,a3)*info.x+follow(b0,b1,b2,b3)*info.y+put(p,info.w)*info.z);
  } else if (k==${K.strand} || k==${K.limb}) {
    p = follow(a0,a1,a2,a3);
    if (k==${K.strand}) p = gather(p);
  } else if (k==${K.skirt}) p = skirt(p);
  else if (k==${K.hand} || k==${K.boot}) {
    if (k==${K.hand} && s[13][int(info.z)-9]!=info.w) return;
    vec4 joint = s[int(info.z)];
    p = joint.xy+turn((p-info.xy)*vec2(joint.w,1.),joint.z);
  } else if (k==${K.ear} || k==${K.wire}) {
    p = put(info.xy+turn(p-info.xy,info.w==0. ? 0. : s[13][int(info.w)]),info.z);
  } else if (k==${K.spin}) p = put(info.xy,info.z)+turn(p-info.xy,s[8].w);
  else if (k==${K.white} || k==${K.iris} || k==${K.lash}) {
    if (s[8].x!=0.) return;
    p = eye(p,k);
  } else if (k==${K.stroke}) {
    if (s[8].x!=max(0.,info.x)) return;
    p = face(p);
  } else if (k==${K.mouth}) {
    if (info.x!=s[8].y) return;
    p = face(vec2(p.x,info.y+(p.y-info.y)*s[8].z));
  } else if (k==${K.brow}) {
    float b = s[7].w;
    p = put(p+vec2(0.,b*info.x*.95+abs(b)*(b>0. ? .35 : -.55)),depth(p)+1.);
  } else {
    if (s[14].w!=info.x || (k==${K.post} && s[15].z==0.)) return;
    p = held(p,k);
  }
  gl_Position = vec4(p*frame.xy+frame.zw,0.,1.);
}`;

/** `dye.a`: 2 is a flat colour, 1 makes the painted one stronger, -1 marks clothes. */
const DYE = `  if (vDye.a > 1.5) c.rgb = vDye.rgb * c.a;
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
`;

/** Which part of her pattern each kind is. The sleeve and the leg of the far side are known by their light, which is a little less. */
const SORTS: readonly (readonly [Sort, readonly number[], also?: string])[] = [
  ["hair", [K.hair, K.cap]], ["strand", [K.strand]], ["torso", [K.body]], ["near", [K.limb], "vLook.x > .99"], ["far", [K.limb], "vLook.x <= .99"], ["skirt", [K.skirt]], ["boot", [K.boot]],
  ["own", [K.ear, K.spin]], ["thing", [K.prop, K.post]], ["ink", [K.lash, K.stroke, K.brow, K.wire]], ["mark", [K.mouth, K.iris]], ["none", [K.shade, K.blush]],
];
const INK: Partial<Record<Sort, string>> = { ink: "1.", mark: "1. - dot(c.rgb, vec3(.3, .59, .11)) / max(c.a, .01)", none: "0." };
const number = (value: number) => value.toFixed(2);
/** Red is the tone of a part, green its number, and blue is ink. */
const PLAIN = `  if (plain > 0.) {
    vec2 told = vec2(${PATTERN.skin!.map(number).join()});
    float ink = -1.;
${SORTS.map(([name, kinds, also]) => `    if ((${kinds.map((kind) => `sort==${kind}`).join(" || ")})${also ? ` && ${also}` : ""}) ${INK[name] ? `ink = ${INK[name]}` : `told = vec2(${PATTERN[name]!.map(number).join()})`};`).join("\n")}
    color = (ink < 0. ? vec4(told, 0., 1.) : vec4(0., 0., ink, 0.)) * c.a * vLook.y;
    return;
  }
`;

const FRAGMENT = `#version 300 es
precision highp float;
precision highp int;
uniform sampler2D own, kit, third, fourth;
uniform vec4 cloth, trim;
uniform float plain;
in vec2 vUv; in vec2 vMask; in vec2 vLook; in vec4 vDye;
flat in int picture; flat in int sort;
out vec4 color;
void main() {
  vec2 dx = dFdx(vUv)*.7, dy = dFdy(vUv)*.7, mx = dFdx(vMask)*.7, my = dFdy(vMask)*.7;
  vec4 c;
  if (picture==0) c = textureGrad(own,vUv,dx,dy);
  else if (picture==1) c = textureGrad(kit,vUv-vec2(2,0),dx,dy);
  else if (picture==2) c = textureGrad(third,vUv,dx,dy);
  else c = textureGrad(fourth,vUv,dx,dy);
  if (vMask.x >= 0.) c *= smoothstep(.35, .65, textureGrad(kit, vMask, mx, my).a);
${PLAIN}${DYE}
}`;

/** The same colours for parts whose corners have been laid already: a half figure comes like that. Of her own picture is also what cuts off her eyes. */
const LAID_VERTEX = `#version 300 es
precision highp float;
layout(location=0) in vec4 place;
layout(location=1) in vec4 part;
layout(location=2) in vec4 dye;
layout(location=3) in vec2 mask;
uniform vec4 frame;
out vec2 vUv; out vec2 vMask; out vec2 vLook; out vec4 vDye;
flat out int picture; flat out int sort;
void main() {
  sort = int(part.x);
  picture = int(part.y);
  vLook = part.zw;
  vDye = dye;
  vMask = mask;
  vUv = place.zw;
  gl_Position = vec4(place.xy*frame.xy+frame.zw,0.,1.);
}`;
const LAID_FRAGMENT = FRAGMENT.replace("textureGrad(kit, vMask", "textureGrad(own, vMask");
const LAID = 14;
/** What stands for each kind of part in the shader. */
const KIND: Record<Sort, number> = { hair: K.hair, strand: K.strand, skin: K.face, torso: K.body, near: K.limb, far: K.limb, skirt: K.skirt, boot: K.boot, own: K.ear, thing: K.prop, ink: K.lash, mark: K.mouth, none: K.shade };

const FALL = 20, LOCK = 55, SOFT = 67;
type Order = { start: number; held: number; end: number };
/** The corners of a part, counted from its first one among all of hers. */
type Piece = { first: number; index: Uint16Array };
type Corner = (i: number, x: number, y: number) => number[];
/** What the graphics card is told about the corners of a part is worked out once, for all who have it. */
const written = new WeakMap<Mesh, Map<string, Float32Array>>();

/** Each tie occupies four attributes. Indices address the pose array directly. */
function tie(at: number, t: Tie) {
  const p = POINTS + at;
  return [p+t.h, p+t.i, p+t.j, p+t.k, t.kh, t.ki, t.kj, t.kk,
    t.ex, t.ey, t.angle, t.u, p+t.a, p+t.b, 0, 0];
}

/** Everybody is put together here on the way to the graphics card, instead of a megabyte for each of them. */
let desk = { vertices: new Float32Array(0), indices: new Uint16Array(0) };

/** `vertices` and `indices` are gone as soon as the next one is put together. */
function geometry(puppet: Puppet) {
  const { meshes, sketch, head, hair, ties } = puppet;
  const orders: Order[] = [];
  const chunks: Float32Array[] = [];
  let corners = 0;
  /** `place` tells the uses of a part apart whose `data` differ. */
  function part(mesh: Mesh, kind: number, { light = 1, alpha = 1, flat, gain, cloth }: Tint = {}, data?: Corner, place = 0): Piece {
    let uses = written.get(mesh);
    if (!uses) written.set(mesh, uses = new Map());
    const use = [kind,light,alpha,flat,gain,cloth,place].join();
    let chunk = uses.get(use);
    if (!chunk) {
      uses.set(use, chunk = new Float32Array(mesh.corners*STRIDE));
      const color = gain ?? rgba(flat);
      for (let i = 0; i < mesh.corners; i++) {
        const j = i*2;
        const x = mesh.rest[j], y = mesh.rest[j+1];
        chunk.set([x, y, mesh.uv[j], mesh.uv[j+1], kind, mesh.picture, light, alpha,
          color[0], color[1], color[2], flat ? 2 : gain ? 1 : cloth ? -1 : 0, ...data?.(i,x,y) ?? []], i*STRIDE);
      }
    }
    chunks.push(chunk);
    corners += mesh.corners;
    return { first: corners-mesh.corners, index: mesh.index };
  }

  const extras: Piece[][] = [[], [], [], [], []];
  puppet.soft.forEach(({ depth, part: name, cloth, ties }, i) => {
    extras[depth].push(part(meshes[name], K.strand, { cloth }, j => [0,0,0,0,...tie(SOFT+i*8,ties[j])], i));
  });
  for (const { depth, part: name, cloth, root, moves, side, on } of puppet.stiff) {
    const mesh = meshes[name];
    const [x,y,w,h] = mesh.art.at;
    if (moves === "spin") extras[depth].push(part(mesh, K.spin, { cloth }, () => [x+w/2,y+h/2,Number(on)]));
    else extras[depth].push(part(mesh, name === "glasses" ? K.wire : K.ear, { cloth }, () => [...root,Number(on),moves === "ear" ? side === -1 ? 2 : 3 : 0]));
  }
  const back = part(meshes.backhair, K.hair, {}, (i,x,y) => {
    const { a, w, head: top, ta, tb } = hair[i];
    const dx = x-head.at[0], dy = y-head.at[1], u = clamp(dy/8);
    const z = dy < 0 ? -5*Math.max(0,1-Math.sqrt(dx*dx+dy*dy*.9409)/18.4) : -4*u*u*(3-2*u);
    return [(1-w)*(1-top),w*(1-top),top,z,...tie(FALL+a*7,ta),...tie(FALL+(a+1)*7,tb)];
  });
  function limb(name: string, at: number, light: number) {
    return part(meshes[name], K.limb, { light, cloth: true }, j => [0,0,0,0,...tie(at,ties[name][j])]);
  }
  function arm(n: number, light: number) {
    const hand = HAND.map((h,i) => part(meshes["hand-"+h], K.hand, { light, gain: sketch.skin }, () => [...kit.wrist,9+n,i], n));
    return [...hand, limb(n ? "armF" : "armN", n*5, light)];
  }
  const far = arm(1,.94), near = arm(0,1);
  const lower: Piece[] = [];
  function leg(side: Side, n: number, light: number) {
    const suffix = n ? "F" : "N";
    lower.push(limb("leg"+suffix,10+n*5,light),
      part(meshes["boot"+suffix], K.boot, { light }, () => [...puppet.legs[side][2],11+n]));
  }
  leg("far",1,.9);
  leg("near",0,1);
  const { skirt: { top, hem, y }, floor } = sketch;
  const xl = (top[0]-floor[0])/UNIT, xr = (top[1]-floor[0])/UNIT;
  const left = (hem[0]-floor[0])/UNIT, right = (hem[1]-floor[0])/UNIT;
  lower.push(part(meshes.skirt, K.skirt, { cloth: true }, (_,x,py) => {
    const dy = py-(y[0]-floor[1])/UNIT;
    const f = clamp(dy*UNIT/(y[1]-y[0]),-.2,1.3);
    const l = lerp(xl,left,f), w = (x-l)/(lerp(xr,right,f)-l);
    return [f,w,Math.cos(w*4),Math.sin(w*4),Math.cos(w*5),Math.sin(w*5),
      Math.sqrt(Math.max(0,1-(w*2-1)**2))*(1-f*.4),dy,xl,xr];
  }));
  const torso = part(meshes.torso, K.body, { cloth: true });

  const face = [part(meshes[sketch.earless ? "bald" : "head"], K.face, { gain: sketch.skin }),
    ...extras[2], part(meshes.blushN,K.blush), part(meshes.blushF,K.blush),
    part(puppet.shade,K.shade,{ alpha:.3, flat:"#db7359" }, i => [puppet.shade.mask![2*i],puppet.shade.mask![2*i+1]])];
  const brows: Piece[] = [];
  function eye(side: Side, suffix: string) {
    const prefix = "eye"+suffix+"-";
    const { from, to, low, lash } = puppet.lids[side];
    const avg = low.reduce((a,b) => a+b)/low.length;
    const white = meshes[prefix+"white"];
    const shape = (m: Mesh) => () => [side === "near" ? 0 : 11, low[0]-kit.lids[side].low[0], avg,
      (m.shared ? kit : sketch.art).size[1],from,lash.from,1/(to-from),1/(lash.to-lash.from),
      ...m.art.at,...m.art.src,0,0,0,0,...white.art.at,...white.art.src];
    const ink = { flat: sketch.lash };
    const iris = meshes["iris"+suffix], lashes = meshes[prefix+"lash"];
    face.push(part(white,K.white,{},shape(white)),part(iris,K.iris,{},shape(iris)),
      part(meshes[prefix+"low"],K.stroke,{...ink,alpha:.6},()=>[-1]),part(lashes,K.lash,ink,shape(lashes)));
    for (let i=1; i<EYE.length; i++) face.push(part(meshes[prefix+EYE[i]],K.stroke,ink,()=>[i]));
    const brow = meshes[prefix+"brow"];
    const [x,,w] = brow.art.at;
    brows.unshift(part(brow,K.brow,{alpha:.92,flat:sketch.brow},(_,px)=>[((px-x)/w*2-1)*(side==="near"?1:-1)]));
  }
  eye("far","F");
  eye("near","N");
  face.push(part(meshes.nose,K.face));
  MOUTH.forEach((name,i) => {
    const mesh = meshes["mouth-"+name];
    const [,y,,h] = mesh.art.at;
    face.push(part(mesh,K.mouth,{},()=>[i,y+h*.2]));
  });
  function lock(name: string, at: number) {
    return part(meshes[name],K.strand,{},j=>[0,0,0,0,...tie(at,ties[name][j])]);
  }
  face.push(lock("lockF",LOCK+6));
  const fringe = [lock("lockN",LOCK),...extras[3],part(meshes.fringe,K.cap),...brows,...extras[4]];
  const props: Piece[] = [];
  PROP.forEach((name,i) => {
    const mesh = meshes["prop-"+name];
    const shape = () => [i,0,0,0,...mesh.art.at];
    if (name==="sign") props.push(part(mesh,K.post,{},shape));
    props.push(part(mesh,K.prop,{},shape));
  });

  // Nine orders share every vertex. Choosing a different pair of sleeves costs only an offset.
  const laid: Piece[] = [];
  let length = 0;
  const add = (...pieces: Piece[]) => { for (const piece of pieces) { laid.push(piece); length += piece.index.length; } };
  for (let f=0; f<3; f++) for (let n=0; n<3; n++) {
    const start = length;
    add(...extras[0],back,...extras[1]);
    if (!f) add(...far);
    if (!n) add(...near);
    add(...lower);
    // Reaching forward the far arm lies over her lap, but its shoulder is behind her.
    if (f===2) add(...far);
    add(torso);
    if (f===1) add(...far);
    if (n===1) add(...near);
    add(...face);
    add(...fringe);
    const held = length;
    add(...props);
    if (n===2) add(...near);
    orders.push({ start, held, end:length });
  }
  if (desk.vertices.length < corners*STRIDE || desk.indices.length < length) desk = { vertices: new Float32Array(corners*STRIDE*1.2), indices: new Uint16Array(length*1.2) };
  const vertices = desk.vertices.subarray(0,corners*STRIDE), indices = desk.indices.subarray(0,length);
  let at = 0;
  for (const chunk of chunks) { vertices.set(chunk,at); at += chunk.length; }
  at = 0;
  for (const { first, index } of laid) for (let i=0; i<index.length; i++) indices[at++] = index[i]+first;
  return { vertices, indices, orders, left, right, lap: sketch.skirt.lap ?? LAP };
}

type Body = {
  puppet: Puppet;
  vao: WebGLVertexArrayObject;
  vertices: WebGLBuffer;
  indices: WebGLBuffer;
  orders: Order[];
  left: number;
  right: number;
  lap: Lap;
};

function program(gl: WebGL2RenderingContext, vertex: string, fragment: string) {
  const p = gl.createProgram()!;
  for (const [kind, source] of [[gl.VERTEX_SHADER,vertex],[gl.FRAGMENT_SHADER,fragment]] as const) {
    const shader = gl.createShader(kind)!;
    gl.shaderSource(shader,source);
    gl.compileShader(shader);
    gl.attachShader(p,shader);
    gl.deleteShader(shader);
    if (!gl.getShaderParameter(shader,gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(shader) ?? "shader");
  }
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p,gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(p) ?? "link");
  return p;
}

export class Bender {
  private readonly bodies = new Map<Puppet,Body>();
  private readonly paint: WebGLProgram;
  private readonly at: Record<string,WebGLUniformLocation> = {};
  private readonly data = new Float32Array(ROWS*4);

  constructor(private readonly gl: WebGL2RenderingContext) {
    const p = this.paint = program(gl,VERTEX,FRAGMENT);
    gl.useProgram(p);
    for (const key of ["s[0]","s[14]","frame","cloth","trim","plain"]) this.at[key] = gl.getUniformLocation(p,key)!;
    ["own","kit","third","fourth"].forEach((name,i)=>gl.uniform1i(gl.getUniformLocation(p,name),i));
    const curves: number[] = [];
    for (const side of SIDES) {
      const { top,low,lash } = kit.lids[side];
      lash.line.forEach((y,i)=>curves.push(top[i]??0,low[i]??0,y,0));
    }
    gl.uniform4fv(gl.getUniformLocation(p,"lids[0]"),curves);
  }

  private cachedBody(puppet: Puppet): Body {
    const known = this.bodies.get(puppet);
    if (known) return known;
    const { gl } = this;
    const cut = geometry(puppet);
    const vao = gl.createVertexArray()!;
    const vertices = gl.createBuffer()!, indices = gl.createBuffer()!;
    gl.bindVertexArray(vao);
    gl.bindBuffer(gl.ARRAY_BUFFER,vertices);
    gl.bufferData(gl.ARRAY_BUFFER,cut.vertices,gl.STATIC_DRAW);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,indices);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,cut.indices,gl.STATIC_DRAW);
    for (let i=0; i<STRIDE/4; i++) {
      gl.enableVertexAttribArray(i);
      gl.vertexAttribPointer(i,4,gl.FLOAT,false,STRIDE*4,i*16);
    }
    gl.bindVertexArray(null);
    const body = { puppet,vao,vertices,indices,orders:cut.orders,left:cut.left,right:cut.right,lap:cut.lap };
    this.bodies.set(puppet,body);
    return body;
  }

  private row(i: number, x: number, y: number, z: number, w: number) {
    const d = this.data;
    d[i*4]=x; d[i*4+1]=y; d[i*4+2]=z; d[i*4+3]=w;
  }

  private course(at: number, { line,angles }: Course) {
    for (let i=0; i<line.length; i++) this.row(POINTS+at+i,line[i][0],line[i][1],angles[i]??0,0);
  }

  private prop(p?: Prop) {
    if (!p) { this.data[14*4+3] = -1; return; }
    this.row(14,p.x,p.y,p.turn,PROP.indexOf(p.name));
    this.row(15,p.size*(p.wide??1),p.size,p.board ? 1 : 0,0);
    if (p.board) this.row(16,p.board.x,p.board.y,p.board.w,p.board.h);
  }

  private pose(body: Body, girl: Girl) {
    const { q,face,time,draught,hanging } = girl;
    const { puppet: { head,waist,falls,locks,soft,stiff } } = body;
    const b = girl.skeleton();
    this.row(0,head.at[0],head.at[1],head.neck[0],head.neck[1]);
    this.row(1,b.cp,b.sp,b.cd,b.sd);
    this.row(2,b.px,b.py,b.hc,b.hs);
    this.row(3,waist[0],waist[1],b.bx,b.by);
    this.row(4,b.bc,b.bs,b.breath,b.slack);
    this.row(5,b.turn,q.sit,girl.hem,q.lean*.35);
    this.row(6,Math.sin(time*1.6),Math.cos(time*1.6),draught,clamp(.35+q.blush*.85));
    this.row(7,q.gx*1.15,q.gy*.95,clamp(q.lid,.1,1.06),q.brow);
    const eyes = face.eyes==="closed" || (face.eyes==="open" && q.lid<.12) ? "asleep" : face.eyes;
    const talk = q.talk>.05;
    this.row(8,EYE.indexOf(eyes),Math.max(0,MOUTH.indexOf(talk?"talk":face.mouth)),talk?.35+.75*q.talk:1,girl.ornament);
    for (let i=0; i<2; i++) {
      const arm = girl.armJoints(SIDES[i]), leg = girl.legJoints(SIDES[i]);
      this.course(i*5,arm.now);
      this.course(10+i*5,leg.now);
      this.row(9+i,arm.wx,arm.wy,arm.turn,arm.flip);
      this.row(11+i,leg.wx,leg.wy,leg.turn,1);
      this.data[52+i] = HAND.indexOf(arm.hand);
    }
    for (const { side, much, moves } of stiff) if (moves==="ear") this.data[side===-1 ? 54 : 55] = girl.ear(side,much);
    const spread = Math.max(0,Math.abs(q.bx-q.ax)-9)*.35*(1-q.sit);
    this.row(17,lerp(body.left-spread,body.lap[0],q.sit),lerp(body.right+spread,body.lap[1],q.sit),1-body.lap[2],0);
    for (let i=0; i<falls.length; i++) this.course(FALL+i*7,girl.hang(hanging.falls[i],falls[i]));
    for (let i=0; i<2; i++) this.course(LOCK+i*6,girl.hang(hanging.locks[i],locks[i],i?1:-1));
    for (let i=0; i<soft.length; i++) this.course(SOFT+i*8,girl.hang(hanging.soft[i],soft[i].home));
    // There is only one thing at a time in her hands.
    this.prop(girl.props()?.[0]);
  }

  private upload(body: Body, [sx,sy,ox,oy]: Frame, pictures: readonly (WebGLTexture | undefined)[], outfit?: Outfit, plain = false) {
    const { gl,at } = this;
    gl.useProgram(this.paint);
    gl.bindVertexArray(body.vao);
    gl.uniform4f(this.at.frame,sx,sy,ox,oy);
    for (let i=3; i>=0; i--) {
      gl.activeTexture(gl.TEXTURE0+i);
      gl.bindTexture(gl.TEXTURE_2D,pictures[i] ?? pictures[0] ?? null);
    }
    gl.uniform4fv(at["s[0]"],this.data);
    gl.uniform1f(at.plain,plain ? 1 : 0);
    gl.uniform4fv(at.cloth,rgba(outfit?.cloth));
    gl.uniform4fv(at.trim,rgba(outfit?.trim));
  }

  private order(body: Body, { q }: Girl) {
    const ahead = q.arms>-.5 && q.fx>4 && q.fy>-6;
    const passes = q.arms>=-.5 && q.ny<3 && q.nx>-12.5 && q.nx<4.5;
    const f = ahead ? 2 : q.arms<.5 ? 0 : 1;
    const n = passes ? 1 : q.arms<-.5 ? 0 : 2;
    return body.orders[f*3+n];
  }

  private submit(start: number, end: number) {
    const { gl } = this;
    gl.drawElements(gl.TRIANGLES,end-start,gl.UNSIGNED_SHORT,start*2);
  }

  private laid: { paint: WebGLProgram; at: Record<string,WebGLUniformLocation | null>; vao: WebGLVertexArrayObject; vertices: WebGLBuffer; indices: WebGLBuffer } | null = null;
  private corners = new Float32Array(0);
  private fields = new Uint16Array(0);

  /** Everything for parts that come laid already, made when the first of them comes. */
  private opened() {
    const { gl } = this;
    const paint = program(gl,LAID_VERTEX,LAID_FRAGMENT);
    gl.useProgram(paint);
    ["own","kit","third","fourth"].forEach((name,i)=>gl.uniform1i(gl.getUniformLocation(paint,name),i));
    const at = Object.fromEntries(["frame","cloth","trim","plain"].map(key=>[key,gl.getUniformLocation(paint,key)]));
    const vao = gl.createVertexArray()!, vertices = gl.createBuffer()!, indices = gl.createBuffer()!;
    gl.bindVertexArray(vao);
    gl.bindBuffer(gl.ARRAY_BUFFER,vertices);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,indices);
    [4,4,4,2].forEach((size,i)=>{ gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i,size,gl.FLOAT,false,LAID*4,i*16); });
    return this.laid = { paint,at,vao,vertices,indices };
  }

  private lay(layers: readonly Layer[], [sx,sy,ox,oy]: Frame, pictures: readonly (WebGLTexture | undefined)[], outfit?: Outfit, plain = false) {
    const { gl } = this;
    const { paint,at,vao,vertices,indices } = this.laid ?? this.opened();
    const count = layers.reduce((sum,{ mesh })=>sum+mesh.corners,0), length = layers.reduce((sum,{ mesh })=>sum+mesh.index.length,0);
    if (this.corners.length < count*LAID) this.corners = new Float32Array(count*LAID*1.2|0);
    if (this.fields.length < length) this.fields = new Uint16Array(length*1.2|0);
    const { corners, fields } = this;
    let first = 0, next = 0;
    for (const { mesh, mask, tint = {}, sort = "skin" } of layers) {
      const { light = 1, alpha = 1, flat, gain, cloth } = tint;
      const [r,g,b] = gain ?? rgba(flat), dyed = flat ? 2 : gain ? 1 : cloth ? -1 : 0, cut = mask ? mesh.mask : null, far = sort === "far" ? .99*light : light;
      for (let i=0; i<mesh.corners; i++) {
        const j = (first+i)*LAID, k = i*2;
        corners[j] = mesh.out[k]; corners[j+1] = mesh.out[k+1]; corners[j+2] = mesh.uv[k]; corners[j+3] = mesh.uv[k+1];
        corners[j+4] = KIND[sort]; corners[j+5] = mesh.picture; corners[j+6] = far; corners[j+7] = alpha;
        corners[j+8] = r; corners[j+9] = g; corners[j+10] = b; corners[j+11] = dyed;
        corners[j+12] = cut ? cut[k] : -1; corners[j+13] = cut ? cut[k+1] : -1;
      }
      for (let i=0; i<mesh.index.length; i++) fields[next++] = mesh.index[i]+first;
      first += mesh.corners;
    }
    gl.useProgram(paint);
    gl.bindVertexArray(vao);
    gl.bindBuffer(gl.ARRAY_BUFFER,vertices);
    gl.bufferData(gl.ARRAY_BUFFER,corners.subarray(0,count*LAID),gl.STREAM_DRAW);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,indices);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,fields.subarray(0,length),gl.STREAM_DRAW);
    for (let i=3; i>=0; i--) {
      gl.activeTexture(gl.TEXTURE0+i);
      gl.bindTexture(gl.TEXTURE_2D,pictures[i] ?? pictures[0] ?? null);
    }
    gl.uniform4f(at.frame,sx,sy,ox,oy);
    gl.uniform1f(at.plain,plain ? 1 : 0);
    gl.uniform4fv(at.cloth,rgba(outfit?.cloth));
    gl.uniform4fv(at.trim,rgba(outfit?.trim));
    gl.drawElements(gl.TRIANGLES,length,gl.UNSIGNED_SHORT,0);
  }

  /** Draws one girl into the framebuffer already bound by the caller, painted or as her pattern. */
  draw(girl: Figure, frame: Frame, pictures: readonly (WebGLTexture | undefined)[], plain = false): void {
    if (!(girl instanceof Girl)) { this.lay(girl.parts(), frame, pictures, girl.look.outfit, plain); return; }
    const body = this.cachedBody(girl.look.puppet);
    this.pose(body, girl);
    const { start, end } = this.order(body, girl);
    this.upload(body, frame, pictures, girl.look.outfit, plain);
    this.submit(start, end);
  }

  /** Draws one held thing without drawing the girl around it. */
  thing(look: Look, prop: Prop, frame: Frame, pictures: readonly (WebGLTexture | undefined)[]): void {
    const body = this.cachedBody(look.puppet);
    this.data.fill(0);
    this.prop(prop);
    this.upload(body, frame, pictures, look.outfit);
    this.submit(body.orders[0].held, body.orders[0].end);
  }
}
