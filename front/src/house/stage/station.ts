import { Actor, type Script } from "../girls/actor";
import { OVERHEAD, printGirl, printProp, TEMPERS } from "../girls/cast";
import { clamp, lerp, smoothstep, type P } from "../girls/geo";
import type { Held, Look } from "../girls/girl";
import type { Act } from "./act";
import { Caret, type Spot } from "./caret";
import type { Palette } from "./palette";
import { drop, oval, SANS, star, write } from "./shapes";
import { Win, type Kind } from "./windows";

/*
 * One girl at work, with her cursor and the windows she needs. Her floor is y = 0, up is negative,
 * and she is about ninety units tall. Whatever she does while the agent works was done by the agent.
 */

/** Height of a pane; everything fits below it, a jump and a raised sign as well. */
export const HEIGHT = 128;

/** `answer`: something is there to be read. The others say how long ago the last answer was. */
export type Rest = "answer" | "rest" | "sleep" | "away";
/** How a turn went; empty as long as nobody knows, and for good if it was stopped. */
export type Ended = "" | "ok" | "bad";
/** Somebody points at her, or is writing to her. */
export type Attention = "" | "seen" | "spoken";

type Fly = { kind: "plane" | "letter"; from: P; to: P; t: number; time: number; arc: number; text?: string };
type Fx = { kind: "bubble" | "star" | "sweat" | "bang" | "tag" | "spout"; x: number; y: number; vx: number; vy: number; t: number; life: number; r: number };

const { sin, cos, PI, abs, max, min, floor, exp } = Math;
const KINDS: readonly Kind[] = ["tree", "editor", "shell"];
/** Nobody stands closer to an edge than this, or to a window; a tail needs more. */
const EDGE = 27;
const TAILS: Partial<Record<Look["id"], number>> = { codex: 31, deepseek: 35 };
const BESIDE = 27;
/** A command that takes this long is watched standing, then sitting, with a cup, and finally asleep. */
const PATIENCE: readonly (readonly [number, "watch" | "crossed" | "hips" | "sit" | "sip" | "doze"])[] = [[7, "watch"], [16, "crossed"], [28, "hips"], [55, "sit"], [150, "sip"], [Infinity, "doze"]];
/** The last window stays for a moment: what is thought about is what was in it. */
const KEPT = 5;

/** What there is to do for whoever has nothing to do. Everybody begins with something else, so that agents of one CLI are not copies. */
type Pastime = "book" | "sheet" | "tea" | "air" | "lean" | "floor" | "hug" | "pat";
const PASTIMES: Record<Exclude<Look["id"], "antigravity">, readonly Pastime[]> = {
  claude: ["book", "lean", "tea", "floor", "air", "pat", "hug"],
  codex: ["lean", "tea", "hug", "air", "floor"],
  opencode: ["sheet", "floor", "tea", "lean"],
  deepseek: ["tea", "pat", "air", "floor", "lean"],
};
const AT_REST = /^(?:sit|sip|hover|lean|floor|hug|pat)/;
const DOWN = /^(?:sleep|curl|nap|doze)/;
/** Asleep, and the same awake. */
const SLEEPS = [["sleep", "floor"], ["curl", "hug"], ["nap", "sit"]] as const;

export class Station {
  readonly actor: Actor;
  time = 0;
  /** She is not in her pane at all. */
  gone = false;
  private wins: Win[] = [];
  private readonly caret: Caret;
  private caretAt: () => Spot = () => this.byHer();
  private act: Act | null = null;
  /** What she has been told to do; the same thing again changes nothing. */
  private told = "";
  private busy = false;
  private next: (() => Script) | null = null;
  private patience = 0;
  private shutAt = Infinity;
  private flies: Fly[] = [];
  private fx: Fx[] = [];
  private flip = 0;
  private change = [0, 0];
  private board: { x: number; y: number; w: number; h: number } | null = null;
  private r: number;

  /** `roof` is how high up she and what she holds may reach. */
  constructor(readonly look: Look, public width: number, private em: number, private readonly seed: number, x = width / 2, private roof = HEIGHT - 5) {
    // Neighbours have numbers in a row, and the first draws of such seeds would be nearly the same.
    this.r = (seed * 7919 + 13) * 16807 % 2147483647;
    this.pastime = seed;
    this.actor = new Actor(look, TEMPERS[look.id], x, 1, seed);
    this.caret = new Caret(look.id);
    this.wins = this.furnish();
  }

  private random() {
    this.r = (this.r * 16807) % 2147483647;
    return this.r / 2147483647;
  }

  /** A window opens beside her if there is room for words in it, and otherwise a small one within her reach. */
  private furnish() {
    const { width, em, seed } = this;
    // So many letters have to go into a line, however large they are.
    const w = max(84, em * 13.4);
    const make = (kind: Kind, x: number, wide: number) => new Win(kind, x, -116, wide, 96, em, true, seed);
    if (width < w + 66) {
      const small = clamp(width * 0.42, 30, 44);
      return KINDS.map((kind) => new Win(kind, width - small - 2.5, -90, small, small * 1.1, small / 10, false, seed));
    }
    if (width < w * 2 + 68) return KINDS.map((kind) => make(kind, width - w - 8, w));
    const wide = min(w * 1.25, width - w - 76);
    if (width < w * 3.2 + 62) return [make("tree", 8, w), make("editor", width - wide - 8, wide), make("shell", width - wide - 8, wide)];
    return [make("tree", 10, w), make("editor", width * 0.5 - 14, min(w * 1.4, width * 0.5 - w - 72)), make("shell", width - w - 10, w)];
  }

  /** Gives her another part of the pane; she goes on with what she was doing. */
  reshape(width: number, em: number, roof = this.roof) {
    this.roof = roof;
    if (width === this.width && em === this.em) return;
    const { girl } = this.actor;
    girl.x *= width / this.width;
    this.width = width;
    this.em = em;
    this.wins = this.furnish();
    const { told } = this;
    // How the work ended is shown once, wherever she stands.
    if (!this.again || this.ending) return;
    this.told = "";
    this.direct(told, this.again, true);
  }
  private again: (() => Script) | null = null;

  private direct(told: string, script: () => Script, now = false) {
    if (told === this.told) return;
    this.told = told;
    this.next = script;
    this.again = script;
    // A movement that has begun is finished first, unless it takes too long; a message is read to its end.
    this.patience = now ? 0 : this.time < this.reading ? 4 : 1;
  }
  private reading = 0;

  private start(script: () => Script) {
    this.actor.girl.held = null;
    this.board = null;
    this.flip = 0;
    this.actor.play(script());
  }

  // ------------------------------------------------------------------ what is wanted

  /** A step of the agent. The same step again brings what has become known about it since. */
  work(act: Act) {
    this.ending = false;
    if (this.act?.step === act.step) for (const win of this.wins) if (win.act === this.act) win.act = act;
    this.act = act;
    const scripts: Record<Act["doing"], () => Script> = {
      think: () => this.think(), read: () => this.read(act), edit: () => this.edit(act), run: () => this.run(act),
      web: () => this.web(act), team: () => this.team(), say: () => this.say(act), plea: () => this.plea(act),
    };
    this.busy = true;
    this.direct(`${act.doing} ${act.step}`, scripts[act.doing]);
  }

  /** A message has just come in. */
  greet(text: string) {
    this.ending = false;
    this.busy = true;
    this.told = "";
    this.next = null;
    this.reading = this.time + 3.2;
    this.start(() => this.listen(text));
  }

  /** She has nothing to do herself, but others work for her. */
  oversee() {
    this.ending = false;
    this.busy = true;
    this.act = null;
    this.direct("oversee", () => this.watchOthers());
  }

  /** The work is over; `ended` tells how it went, for which she waits up to `delay` seconds. */
  finish(ended: () => Ended, delay = 2.4) {
    this.act = null;
    this.ending = true;
    this.direct("finish", () => this.end(ended, delay));
  }
  /** She shows how it went; what she does next has to wait for that. */
  ending = false;

  relax(rest: Rest, attention: Attention = "") {
    this.act = null;
    this.leisure = [rest, attention];
    if (!this.ending) this.direct(this.leisure.join(" "), () => this.idle());
  }
  private leisure: [Rest, Attention] = ["rest", ""];
  private idle(): Script {
    const [rest, attention] = this.leisure;
    this.told = this.leisure.join(" ");
    this.again = () => this.idle();
    return rest === "answer" ? this.show(attention) : rest === "rest" ? this.rest(attention) : rest === "sleep" ? this.sleep(attention) : this.leave();
  }

  /** Where the others are, seen from her; for when she looks at them. */
  others: (() => P) | null = null;

  /** As if this had been going on for a while. */
  settle(seconds: number) { for (let t = 0; t < seconds; t += 1 / 20) this.update(1 / 20); }

  // ------------------------------------------------------------------ time

  update(dt: number) {
    this.time += dt;
    const { actor, time } = this;
    if (this.next && (actor.free || (this.patience -= dt) <= 0)) {
      const script = this.next;
      this.next = null;
      this.start(script);
    }
    actor.girl.draught = this.busy || this.ending ? 1 : 0;
    actor.update(dt);
    if (time > this.shutAt) this.shut();
    for (const win of this.wins) win.update(dt, time);
    this.caret.update(dt, this.caretAt(), this.busy);
    for (const fly of this.flies) fly.t += dt / fly.time;
    this.flies = this.flies.filter(({ t }) => t < 1);
    for (const p of this.fx) {
      p.t += dt;
      if (p.t < 0) continue;
      p.x += p.vx * dt;
      p.y += p.vy * dt;
      if (p.kind === "spout") p.vy += 120 * dt;
    }
    this.fx = this.fx.filter(({ t, life }) => t < life);
    this.flip = max(0, this.flip - dt * 3.4);
  }

  /** Two pictures with the same trace look the same. */
  trace(out: number[]) {
    if (!this.gone) this.actor.girl.trace(out);
    this.caret.trace(out, this.time);
    for (const win of this.wins) if (win.open > 0.01) win.trace(out, this.time);
    out.push(this.flip * 12, this.snore * 9);
    if (this.flies.length || this.fx.length) out.push(floor(this.time * 30));
  }

  /** Something moves so fast that it needs every frame. */
  get lively() {
    const { actor } = this;
    return actor.lively || actor.talking || actor.pose === "type" || this.flies.length > 0 || this.fx.some(({ kind }) => kind !== "bubble") || this.wins.some(({ goal, open }) => abs(goal - open) > 0.02);
  }

  /** The top of her head. */
  get head(): P { const { girl } = this.actor; return girl.room(girl.headPoint(0, -22)); }

  // ------------------------------------------------------------------ the cursor

  /** Where a tail lies there is no room behind her. */
  private byHer(): Spot { const { girl, dir } = this.actor; return { x: girl.x + dir * (this.look.id in TAILS ? 23 : -25) - 2.7, y: -11, w: 5.4, h: 11 }; }
  private company(): Spot { const { girl, dir } = this.actor; return { x: girl.x + dir * 29 - 2.7, y: -11, w: 5.4, h: 11 }; }
  private overHead(): Spot {
    const { girl } = this.actor;
    const [u, v] = OVERHEAD[this.look.id];
    // Between the brackets it is their content, and it moves from one to the other.
    const step = this.look.id === "opencode" ? 6.5 * [-1, -0.33, 0.33, 1, 0.33, -0.33][floor(this.time * 4) % 6] : 0;
    const [x, y] = girl.room(girl.headPoint(u + step, v));
    return step ? { x: x - 2.4, y: y - 5, w: 4.8, h: 10 } : { x: x - 5.5, y: y - 5.5 + 1.2 * sin(this.time * 2), w: 11, h: 11, spins: true };
  }
  private seat(): Spot { const { girl, dir } = this.actor; return { x: girl.x - (dir > 0 ? 13 : 9), y: -15, w: 22, h: 15, behind: true }; }
  private pillow(): Spot { const { girl, dir } = this.actor; return { x: girl.x - (dir > 0 ? 35 : -21), y: -32, w: 14, h: 32, behind: true }; }
  private post(): Spot { const { girl, dir } = this.actor; return { x: girl.x - dir * 27 - 4.5, y: -68, w: 9, h: 68, behind: true }; }
  /** It gives a little under her hand. */
  private patted(): Spot {
    const { girl: { x, q }, dir } = this.actor;
    const h = clamp(23 - q.fy, 12, 22);
    return { x: x + dir * 25 - 4, y: -h, w: 8, h, behind: true };
  }

  // ------------------------------------------------------------------ windows

  private open(kind: Kind, act: Act) {
    this.shutAt = Infinity;
    for (const win of this.wins) if (win.kind !== kind) win.goal = 0;
    const win = this.wins.find((item) => item.kind === kind)!;
    win.load(act, this.time);
    return win;
  }
  private shut() {
    this.shutAt = Infinity;
    for (const win of this.wins) win.goal = 0;
  }

  /** The window beside her; of two that change places the one that is open wider. */
  get window(): Win | undefined { return this.wins.filter(({ open }) => open > 0.02).sort((a, b) => b.open - a.open)[0]; }

  private get edge() { return TAILS[this.look.id] ?? EDGE; }
  /** Where she stands to use a window. */
  private by({ x, w }: Win) {
    return x + w / 2 < this.width / 2 ? x + w + BESIDE : max(min(this.edge, this.width * 0.4), x > 130 ? x - BESIDE : x / 2);
  }
  /** Where she may walk: not in front of an open window. */
  private get range(): P {
    let [from, to] = [this.edge, this.width - this.edge];
    for (const { x, w, goal } of this.wins) {
      if (!goal) continue;
      if (x + w / 2 < this.width / 2) from = max(from, x + w + BESIDE);
      else to = min(to, max(x - BESIDE, x / 2));
    }
    return from < to ? [from, to] : [(from + to) / 2, (from + to) / 2];
  }
  private get middle() { const [from, to] = this.range; return (from + to) / 2; }
  private around(reach: number) {
    const [from, to] = this.range;
    const { middle, actor: { girl: { x } } } = this;
    return middle + (x < middle ? 1 : -1) * min(reach, (to - from) / 2) * (0.5 + this.random() * 0.5);
  }

  // ------------------------------------------------------------------ scripts
  // A positive wait has to pass; a negative one ends as soon as something else is wanted.

  private *up(): Script {
    const { actor } = this;
    if (this.gone) {
      this.gone = false;
      actor.girl.x = -30;
    }
    if (/^(?:sit|sip|doze|sleep|nap|floor|hug|curl|pat)/.test(actor.pose)) {
      actor.strike("stand");
      yield 0.22;
    }
  }

  private *stroll(x: number, pace = 1): Script {
    yield* this.up();
    this.actor.strike("stand", { mouth: "flat" });
    yield* this.actor.go(x, pace);
  }

  private *listen(text: string): Script {
    const { actor } = this;
    const { girl } = actor;
    this.shut();
    this.caretAt = this.atSide;
    yield* this.up();
    actor.dir = 1;
    const letter: Fly = { kind: "letter", from: [min(girl.x + 62, this.width - 52), -8], to: [girl.x + 24, -43], t: -0.4, time: 0.7, arc: 24, text };
    this.flies.push(letter);
    actor.strike("listen", { mouth: "o" });
    actor.look = () => this.at(letter);
    yield 0.98;
    actor.look = null;
    girl.held = this.sheet("code");
    actor.strike("read", { mouth: "flat" });
    yield 1.3;
    girl.held = null;
    actor.strike("pump", { mouth: "smile" });
    yield 0.7;
    yield* this.think();
  }

  /** Half of every turn, so everybody has a way of their own. */
  private *think(): Script {
    const { actor, look: { id } } = this;
    this.shutAt = this.time + KEPT;
    this.caretAt = () => this.overHead();
    yield* this.up();
    if (id === "antigravity") {
      actor.strike("hover", { mouth: "cat" });
      for (;;) {
        yield* actor.go(this.around(20), 0.4);
        yield -(2.4 + this.random() * 2.4);
      }
    }
    if (id === "opencode") {
      actor.strike("stand", { mouth: "flat" });
      yield* actor.go(this.middle, 0.7);
      for (;;) {
        actor.extra = { lid: 0.6, hr: 0, gx: 0 };
        yield -(1.6 + this.random() * 2);
        actor.extra = { lid: 0.8, hr: this.random() < 0.5 ? 0.16 : -0.16, gx: 0.6, gy: -0.5 };
        yield -(0.8 + this.random());
      }
    }
    if (id === "codex") {
      actor.strike("crossed", { mouth: "flat" });
      for (;;) {
        actor.extra = { lid: 0 };
        yield -(1.8 + this.random() * 2);
        actor.extra = { lid: 0.7, gx: 0.8, gy: -0.3 };
        yield -(0.9 + this.random());
        if (this.random() < 0.3) yield* actor.go(this.around(24), 0.6);
      }
    }
    if (id === "deepseek") {
      for (;;) {
        actor.strike("chin", { mouth: "pout" });
        for (let i = 0; i < 4; i += 1) {
          this.blow();
          actor.extra = { hr: i % 2 ? 0.14 : -0.16 };
          yield -0.55;
        }
        if (this.random() < 0.4) {
          actor.strike("pump", { mouth: "open" });
          actor.jump(7);
          const [x, y] = actor.girl.room(actor.girl.headPoint(0, -26));
          for (let i = 0; i < 9; i += 1) this.fx.push({ kind: "spout", x, y, vx: (i - 4) * 5, vy: -44 - this.random() * 14, t: -i * 0.02, life: 0.9, r: 1.3 + this.random() });
          yield 0.9;
        }
        actor.extra = null;
        yield* actor.go(this.around(26), 0.6);
      }
    }
    for (;;) {
      actor.strike("behind", { mouth: "flat" });
      yield* actor.go(this.around(38), 0.55);
      actor.strike("chin", { mouth: "flat" });
      yield 0.3;
      yield -(1.6 + this.random() * 2);
    }
  }

  private blow() {
    const { girl } = this.actor;
    const [x, y] = girl.room(girl.headPoint(18, 6));
    const pace = this.busy ? 1 : 0.6;
    this.fx.push({ kind: "bubble", x, y, vx: (5 + this.random() * 6) * girl.m * pace, vy: (-12 - this.random() * 8) * pace, t: 0, life: 2.4 / pace, r: 1.6 + this.random() * 3 });
  }

  private *say({ subject }: Act): Script {
    const { actor } = this;
    this.shutAt = this.time + KEPT;
    this.caretAt = this.atSide;
    yield* this.up();
    actor.dir = actor.girl.x < this.width * 0.56 ? 1 : -1;
    actor.strike("palm", { mouth: "smile" });
    actor.extra = { hy: 0.2, yaw: 0.25 };
    actor.talking = true;
    yield clamp(subject.length / 17, 0.9, 4);
    actor.talking = false;
    yield -1.4;
    yield* this.think();
  }

  /** The far hand on its way to something in the room, as far as an arm goes. */
  private toward([x, y]: P) {
    const { girl } = this.actor;
    const [sx, sy] = girl.room([7, -50]);
    return { fx: clamp((x - sx) * girl.m, 17, 27), fy: clamp(y - sy, -15, 12) };
  }

  private *read(act: Act): Script {
    const { actor } = this;
    const { girl } = actor;
    const win = this.open("tree", act);
    yield* this.stroll(this.by(win));
    actor.dir = win.x + win.w / 2 > girl.x ? 1 : -1;
    this.caretAt = () => win.mark;
    yield 0.16;
    const [x, y] = win.spot;
    const spot: P = [actor.dir > 0 ? x : win.x + win.w - 6, y];
    actor.look = () => spot;
    actor.strike("reach", { mouth: "o" });
    actor.extra = this.toward(spot);
    yield 0.42;
    actor.look = null;
    actor.extra = null;
    if (this.failed(act)) yield* this.fail();
    actor.strike("read", { mouth: "flat" });
    const from = this.time;
    girl.held = this.sheet("code", spot, () => smoothstep((this.time - from) / 0.3));
    for (;;) {
      yield -1.9;
      this.flip = 1;
      yield 0.2;
    }
  }

  /** The step may have ended since the script began. */
  private failed({ step }: Act) { return this.act?.step === step && this.act.failed; }
  private over({ step }: Act) { return this.act?.step !== step || !this.act.running; }

  private *edit(act: Act): Script {
    const { actor } = this;
    const win = this.open("editor", act);
    const { page } = win;
    yield* this.stroll(this.by(win));
    actor.dir = win.x + win.w / 2 > actor.girl.x ? 1 : -1;
    this.caretAt = () => win.end;
    do {
      page.struck = 0;
      page.written = 0;
      actor.strike("type", { mouth: "flat" });
      yield 0.25;
      for (; page.struck < page.removed; page.struck = min(page.removed, page.struck + 0.25)) yield 0.05;
      while (page.written < page.added) {
        const time = 0.42 + this.random() * 0.3;
        page.written = min(page.added, page.written + 0.05 / time);
        yield 0.05;
      }
      yield -0.3;
    } while (!this.over(act));
    if (this.failed(act)) return yield* this.fail();
    // The last key is not just pressed.
    actor.strike("windup", { mouth: "flat" });
    yield 0.24;
    actor.strike("strike", { mouth: "smile" });
    const lines = this.act?.lines ?? act.lines;
    if (lines && lines.added + lines.removed > 0) {
      this.change = [lines.added, lines.removed];
      this.fx.push({ kind: "tag", x: win.x + win.w - 3, y: win.y + win.h + 1, vx: 0, vy: 0, t: 0, life: 3.4, r: 0 });
    }
    yield 0.5;
    actor.strike("stand", { mouth: "smile" });
    yield -Infinity;
  }

  private *run(act: Act): Script {
    const { actor } = this;
    const { girl } = actor;
    const win = this.open("shell", act);
    if (act.age < PATIENCE[2][0]) {
      yield* this.stroll(this.by(win));
      actor.dir = win.x + win.w / 2 > girl.x ? 1 : -1;
    }
    if (act.age < 3) {
      this.caretAt = () => win.at(0, win.w * 0.7);
      actor.strike("windup", { mouth: "flat" });
      yield 0.3;
      actor.strike("strike", { mouth: "flat" });
      win.sent = true;
      yield 0.4;
    }
    const spinner = (): Spot => { const spot = win.at(1); return { ...spot, x: spot.x - spot.w * 0.4, w: spot.w * 2, h: spot.h, spins: true }; };
    let last = "";
    while (!this.over(act)) {
      const waited = this.time - win.began;
      const pose = PATIENCE.find(([until]) => waited < until)![1];
      if (pose !== last) {
        last = pose;
        const sits = pose === "sit" || pose === "sip" || pose === "doze";
        if (sits && this.caretAt !== this.onSeat) {
          yield* this.stroll(max(this.edge, this.by(win) - 6));
          actor.dir = win.x + win.w / 2 > girl.x ? 1 : -1;
          this.caretAt = this.onSeat;
          yield 0.3;
        } else if (!sits) this.caretAt = spinner;
        girl.held = pose === "sip" ? this.cup : null;
        actor.strike(pose, pose === "doze" ? { eyes: "closed", mouth: "o" } : { mouth: pose === "sip" ? "smile" : "flat" });
      }
      yield -0.4;
    }
    girl.held = null;
    this.caretAt = () => win.prompt;
    if (this.failed(act)) yield* this.fail();
    else yield* this.pass(this.time - win.began > PATIENCE[0][0]);
  }
  private readonly onSeat = () => this.seat();
  private readonly onPillow = () => this.pillow();
  private readonly onPost = () => this.post();
  private readonly underHand = () => this.patted();
  private readonly atSide = () => this.byHer();
  private readonly atFeet = () => this.company();

  /** How many letters stand over a sleeper; they are typed one by one, as everything is in a terminal. */
  private get snore() { return DOWN.test(this.actor.pose) && this.actor.age > 2 ? min(3, floor(this.time / 1.5 + this.seed * 0.7) % 6) : 0; }

  private *fail(): Script {
    const { actor } = this;
    const { girl } = actor;
    yield* this.up();
    actor.strike("startled", { eyes: "tight", mouth: "wave" });
    actor.jump(4);
    const [x, y] = girl.room(girl.headPoint(18, -26));
    this.fx.push({ kind: "bang", x, y, vx: 0, vy: 0, t: 0, life: 0.9, r: 7 });
    yield 0.8;
    actor.strike("sigh", { mouth: "wave" });
    const [u, v] = girl.room(girl.headPoint(-15, -8, 6));
    this.fx.push({ kind: "sweat", x: u, y: v, vx: 0, vy: 9, t: 0, life: 1.1, r: 2.4 });
    yield 1.1;
    actor.strike("pump", { mouth: "flat" });
    yield 0.6;
    yield* this.think();
  }

  /** What took long is cheered; the many short commands of a turn get a smile. */
  private *pass(long: boolean): Script {
    const { actor } = this;
    yield* this.up();
    if (long) {
      actor.strike("pump", { eyes: "happy", mouth: "open" });
      actor.jump(5);
    } else actor.strike("hips", { eyes: "happy" });
    yield 1;
    actor.strike("stand");
    yield -1;
    yield* this.think();
  }

  /** Sends a paper plane out, waits for as long as the answer takes, and reads what comes back. */
  private *web(act: Act): Script {
    const { actor } = this;
    const { girl } = actor;
    this.shut();
    this.caretAt = this.atSide;
    yield* this.stroll(this.width * 0.38);
    actor.dir = 1;
    const out: P = [this.width + 14, -HEIGHT + 14];
    girl.held = ({ near: [x, y] }) => [{ name: "plane", x: x + 4, y: y - 2.6, turn: -0.1, size: 1 }];
    actor.strike("read", { mouth: "flat" });
    yield 0.4;
    actor.strike("windback", { mouth: "flat" });
    yield 0.34;
    actor.strike("throw", { mouth: "open" });
    yield 0.07;
    girl.held = null;
    const plane: Fly = { kind: "plane", from: girl.room([24, -58]), to: out, t: 0, time: 1, arc: 14 };
    this.flies.push(plane);
    actor.look = () => plane.t < 1 ? this.at(plane) : out;
    yield 0.45;
    actor.strike("shade", { mouth: "o" });
    yield 0.8;
    while (!this.over(act)) yield -0.4;
    const back: Fly = { kind: "plane", from: out, to: [girl.x + 22, -62], t: 0, time: 1, arc: 12 };
    this.flies.push(back);
    actor.look = () => this.at(back);
    yield 0.8;
    actor.strike("reach", { mouth: "open" });
    actor.extra = { fx: 22, fy: -9 };
    yield 0.25;
    actor.extra = null;
    actor.look = null;
    if (this.failed(act)) yield* this.fail();
    girl.held = this.sheet("code");
    actor.strike("read", { mouth: "smile" });
    yield -Infinity;
  }

  private *team(): Script {
    const { actor } = this;
    this.shut();
    this.caretAt = this.atSide;
    yield* this.stroll(min(this.width / 2, 60));
    actor.dir = 1;
    if (this.others) {
      actor.look = this.others;
      actor.strike("point", { mouth: "open" });
      yield 0.9;
    }
    yield* this.watchOthers();
  }

  private *watchOthers(): Script {
    const { actor } = this;
    this.shut();
    this.caretAt = this.atSide;
    yield* this.up();
    yield* actor.go(clamp(actor.girl.x, this.edge, max(this.edge, this.width - this.edge)));
    actor.dir = 1;
    actor.look = this.others;
    for (;;) {
      actor.strike(this.random() < 0.5 ? "hips" : "crossed", { mouth: "smile" });
      yield -(3 + this.random() * 4);
    }
  }

  private *plea(act: Act): Script {
    const { actor } = this;
    this.shut();
    this.caretAt = () => ({ ...this.byHer(), blinks: true });
    yield* this.stroll(this.width / 2, 1.4);
    actor.dir = 1;
    actor.girl.held = this.sign;
    this.act = act;
    actor.strike("plea", { mouth: "wave" });
    actor.extra = { hy: 0.12, yaw: 0.15 };
    yield -Infinity;
  }

  private *end(ended: () => Ended, delay: number): Script {
    const { actor } = this;
    const { girl } = actor;
    this.shut();
    this.caretAt = this.atSide;
    yield* this.stroll(this.width / 2);
    actor.dir = 1;
    // The report that the work is over comes a little before the one that says how it went.
    for (let waited = 0; !ended() && waited < delay; waited += 0.3) yield 0.3;
    this.busy = false;
    if (ended() === "bad") {
      actor.strike("sigh", { mouth: "wave" });
      yield 2;
    } else if (ended()) {
      actor.strike("windup");
      yield 0.24;
      actor.strike("strike", { mouth: "open" });
      yield 0.25;
      actor.strike("cheer", { eyes: "happy", mouth: "open" });
      actor.jump(13);
      const [x, y] = girl.room(girl.headPoint(0, -20));
      for (let i = 0; i < 10; i += 1) {
        const a = i * PI / 5;
        this.fx.push({ kind: "star", x: x + cos(a) * 14, y: y + sin(a) * 9, vx: cos(a) * 30, vy: sin(a) * 22 - 8, t: 0, life: 0.8, r: 2.6 });
      }
      yield 1.2;
      girl.held = this.sheet("answer");
      actor.strike("show", { mouth: "smile" });
      yield 3;
      girl.held = null;
    }
    this.ending = false;
    yield* this.idle();
  }

  /** The answer is held up until somebody has read it. */
  private *show(attention: Attention): Script {
    const { actor } = this;
    this.busy = false;
    this.shut();
    this.caretAt = this.atSide;
    yield* this.stroll(this.width / 2);
    actor.dir = 1;
    actor.girl.held = this.sheet("answer");
    actor.strike("show", { eyes: attention ? "happy" : "open", mouth: attention ? "open" : "smile" });
    actor.extra = { hy: 0.15, yaw: 0.2 };
    yield -Infinity;
  }

  /** Looks up at whoever is there. */
  private *heed(attention: Attention): Script {
    const { actor } = this;
    if (attention === "seen") {
      actor.extra = { hy: 0.06, yaw: 0.16, hp: -0.06, hr: 0.06, gx: 0, gy: 0 };
      actor.face = { eyes: "open", mouth: this.told.startsWith("sleep") ? "o" : "smile" };
      yield -Infinity;
    }
    yield* this.stroll(this.width / 2);
    actor.dir = 1;
    this.caretAt = () => ({ ...this.byHer(), blinks: true });
    actor.strike("listen", { mouth: "smile" });
    actor.look = () => [this.width + 40, -40];
    yield -Infinity;
  }

  private *rest(attention: Attention): Script {
    const { actor, look: { id } } = this;
    this.busy = false;
    this.shut();
    if (attention === "spoken") return yield* this.heed(attention);
    if (abs(actor.girl.x - this.width / 2) > 6 || !AT_REST.test(actor.pose)) {
      yield* this.stroll(this.width / 2, 0.8);
      actor.dir = this.random() < 0.7 ? 1 : -1;
      this.caretAt = this.atSide;
    }
    if (attention) {
      // Whatever she had in her hands is put away; apart from that she stays as she is.
      if (/^si/.test(actor.pose)) actor.strike("sit");
      yield* this.heed(attention);
    }
    if (id === "antigravity") {
      this.caretAt = this.atSide;
      actor.strike("hover", { mouth: "cat" });
      for (;;) {
        yield -(6 + this.random() * 5);
        actor.face = { eyes: this.random() < 0.4 ? "happy" : "open", mouth: "cat" };
      }
    }
    for (;; this.pastime += 1) yield* this.spend(PASTIMES[id][this.pastime % PASTIMES[id].length]);
  }
  private pastime: number;

  private *spend(pastime: Pastime): Script {
    const { actor } = this;
    const { girl } = actor;
    const spot = pastime === "lean" ? this.onPost : pastime === "floor" ? this.onPillow : pastime === "hug" ? this.atFeet : pastime === "pat" ? this.underHand : this.onSeat;
    if (spot !== this.caretAt && AT_REST.test(actor.pose)) {
      actor.strike("stretch", { eyes: "closed", mouth: "o" });
      yield 1.5;
    }
    this.caretAt = spot;
    // Long enough that somebody who watches sees her settle down to it.
    const until = this.time + 24 + this.random() * 16;
    if (pastime === "book" || pastime === "sheet") {
      girl.held = pastime === "book" ? this.book : this.sheet("code");
      actor.strike("sitread", { mouth: "smile" });
      while (this.time < until) {
        yield -(6 + this.random() * 4);
        this.flip = 1;
        actor.extra = { fx: 11.5, fy: 5 };
        yield 0.3;
        actor.extra = null;
      }
    } else if (pastime === "tea") {
      girl.held = this.cup;
      actor.strike("sip", { mouth: "smile" });
    } else if (pastime === "air") {
      actor.strike("sit", { mouth: "smile" });
      while (this.look.id === "deepseek" && this.time < until) {
        for (let i = 0; i < 3; i += 1) { this.blow(); yield -(0.7 + this.random()); }
        yield -(6 + this.random() * 4);
      }
    } else actor.strike(pastime, { eyes: pastime === "pat" ? "happy" : "open", mouth: "smile" });
    if (this.time < until) yield this.time - until;
    girl.held = null;
  }

  private *sleep(attention: Attention): Script {
    const { actor } = this;
    this.busy = false;
    this.shut();
    if (attention === "spoken") return yield* this.heed(attention);
    const [asleep, awake] = SLEEPS[this.seed % SLEEPS.length];
    if (abs(actor.girl.x - this.width / 2) > 2) yield* this.stroll(this.width / 2, 0.8);
    actor.dir = this.seed % 2 ? 1 : -1;
    this.caretAt = asleep === "sleep" ? this.onPillow : asleep === "nap" ? this.onSeat : this.atFeet;
    if (attention) {
      actor.strike(awake);
      yield* this.heed(attention);
    }
    actor.strike(asleep, { eyes: "closed", mouth: "o" });
    yield -Infinity;
  }

  private *leave(): Script {
    const { actor } = this;
    this.busy = false;
    this.shut();
    const home = this.width / 2;
    this.caretAt = () => ({ x: home - 2.7, y: -11, w: 5.4, h: 11 });
    if (!this.gone) {
      yield* this.stroll(-40, 1);
      this.gone = true;
    }
    actor.strike("stand");
    yield -Infinity;
  }

  // ------------------------------------------------------------------ what she holds

  /** A sheet that has just been taken comes out of the row it was in; turning a page squeezes it once. */
  private sheet(name: "code" | "answer", from?: P, out = () => 1): Held {
    return ({ near, far }) => {
      const { girl } = this.actor;
      const u = from ? out() : 1;
      const [sx, sy] = from ? [(from[0] - girl.x) * girl.m, from[1]] : [0, 0];
      const wide = this.flip > 0 ? max(0.06, abs(cos(PI * this.flip))) : 1;
      return [{ name, x: lerp(sx, (near[0] + far[0]) / 2 + 4, u), y: lerp(sy, (near[1] + far[1]) / 2 - 3.4, u), turn: 0.1, size: (name === "answer" ? 1.06 : 0.98) * lerp(0.3, 1, u), wide }];
    };
  }
  private readonly cup: Held = ({ near: [x, y] }) => [{ name: "cup", x: x + 3.4, y: y - 3, turn: 0, size: 1.3 }];
  private readonly book: Held = ({ near, far }) => [{ name: "book", x: (near[0] + far[0]) / 2 + 2.4, y: (near[1] + far[1]) / 2 - 2.4, turn: 0.06, size: 0.86 }];
  /** What has to be allowed stands on a board over her head; its post is in her far hand. */
  private readonly sign: Held = ({ far: [x, y] }) => {
    const { girl } = this.actor;
    const w = min(86, this.width - 5);
    const h = clamp(this.roof - 92, 17, 28);
    const left = clamp(girl.x + x - w / 2, 2.5, this.width - 2.5 - w);
    const board = { x: left - girl.x, y: -this.roof - girl.q.lift * 0.4, w, h };
    this.board = { x: left + w / 2, y: board.y, w, h };
    return [{ name: "sign", x, y, turn: 0, size: 1, board }];
  };

  // ------------------------------------------------------------------ drawing

  private at({ from, to, t, arc }: Fly): P {
    const u = smoothstep(clamp(t));
    return [lerp(from[0], to[0], u), lerp(from[1], to[1], u) - sin(PI * u) * arc];
  }

  /** `k` is the size of a unit in device pixels. */
  draw(c: CanvasRenderingContext2D, palette: Palette, k: number) {
    const { actor: { girl }, caret, time } = this;
    for (const win of this.wins) if (win.open > 0.02) win.draw(c, palette, k, time);
    if (caret.behind) caret.draw(c, palette, k, time);
    if (!this.gone) printGirl(girl, c, { border: max(1.35, 2.6 / k), cut: palette.cut });
    if (this.board) this.drawPlea(c);
    if (!caret.behind) caret.draw(c, palette, k, time);
    for (let i = 0; i < this.snore; i += 1) {
      const [x, y] = girl.room(girl.headPoint(14, -19));
      write(c, "z", x + (i * 5.5 - 1.5) * girl.m, y - i * 7.5, { size: 7 + i * 1.8, color: palette.fg, align: "center" });
    }
    for (const fly of this.flies) if (fly.t > 0) this.drawFly(c, palette, k, fly);
    for (const item of this.fx) if (item.t > 0) this.drawFx(c, palette, item);
  }

  /** In a small pane the question itself is all there is room for. */
  private drawPlea(c: CanvasRenderingContext2D) {
    const { x, y, w, h } = this.board!;
    const { act } = this;
    const size = max(6.6, this.em);
    const worded = h > size * 2.8;
    const subject = worded ? act?.subject : "";
    if (subject) write(c, subject, x, y + h * 0.43, { size, color: "#3a2a10", align: "center", most: w - 9 });
    write(c, worded ? "允许吗？" : "?", x, y + h * (subject ? 0.8 : worded ? 0.6 : 0.75), { size: worded ? size : h * 0.68, color: "#a35f00", font: SANS, align: "center" });
  }

  private drawFly(c: CanvasRenderingContext2D, palette: Palette, k: number, fly: Fly) {
    const [x, y] = this.at(fly);
    const edge = { border: max(1.1, 2 / k), cut: palette.cut };
    if (fly.kind === "plane") {
      const [nx, ny] = this.at({ ...fly, t: min(1, fly.t + 0.03) });
      const turn = Math.atan2(ny - y, nx - x);
      const flip = abs(turn) > PI / 2;
      printProp(this.look, c, { name: "plane", x, y, turn: turn + (flip ? -0.1 : 0.1), size: 1, flip }, edge);
      return;
    }
    const size = lerp(1, 0.4, smoothstep(clamp(fly.t * 1.6 - 0.6)));
    if (!fly.text) {
      printProp(this.look, c, { name: "code", x, y, turn: 0.1, size: 0.6 }, edge);
      return;
    }
    c.save();
    c.translate(x, y);
    c.scale(size, size);
    c.font = `6.4px ${SANS}`;
    const text = fly.text.slice(0, 14);
    const w = c.measureText(text).width + 10;
    c.fillStyle = palette.accent;
    c.fillRect(-w / 2, -6, w, 12);
    write(c, text, 0, 2.4, { size: 6.4, color: palette.accentText, font: SANS, align: "center" });
    c.restore();
  }

  private drawFx(c: CanvasRenderingContext2D, palette: Palette, { kind, x, y, t, life, r }: Fx) {
    const u = t / life;
    c.save();
    c.globalAlpha = u > 0.7 ? (1 - u) / 0.3 : 1;
    if (kind === "bubble") {
      const [bx, size] = [x + sin(t * 4) * 1.6, r * min(1, u * 5)];
      c.strokeStyle = palette.cyan;
      c.fillStyle = palette.cyan;
      c.lineWidth = 0.7;
      c.stroke(oval(bx, y, size));
      c.fill(oval(bx - r * 0.35, y - r * 0.35, r * 0.2));
    } else if (kind === "spout" || kind === "sweat") {
      c.fillStyle = "#8fd3ff";
      c.fill(kind === "spout" ? oval(x, y, r * 0.8, r * 1.2) : drop(x, y, r));
    } else if (kind === "star") {
      c.fillStyle = palette.yellow;
      c.fill(star(x, y, r * (1.2 - u * 0.6), t * 3));
    } else if (kind === "bang") {
      c.translate(x, y);
      c.rotate(0.16);
      c.scale(1.25 * min(1, u * 7), 1.25 * min(1, u * 7));
      const mark = new Path2D("M-2.6-10Q0-12.4 2.6-10L1.3 0Q0 1-1.3 0Z");
      mark.addPath(oval(0, 4.2, 1.8));
      c.lineJoin = "round";
      c.strokeStyle = "#ffffff";
      c.lineWidth = 3;
      c.stroke(mark);
      c.fillStyle = palette.red;
      c.fill(mark);
    } else {
      const pop = u < 0.05 ? u / 0.05 * 1.15 : u < 0.09 ? 1.15 - (u - 0.05) / 0.04 * 0.15 : 1;
      const words = [["+", palette.add], ["−", palette.del]].map(([sign, color], i) => ({ text: sign + this.change[i], color, count: this.change[i] })).filter(({ count }) => count > 0);
      const size = max(6.4, this.em * 1.08);
      c.translate(x, y);
      c.scale(pop, pop);
      const wide = words.map(({ text }) => write(c, text, 0, 0, { size, color: "transparent" }));
      const w = wide.reduce((sum, one) => sum + one, size * 0.7 * (words.length + 1));
      c.fillStyle = palette.bg;
      c.fillRect(-w, -size, w, size * 2);
      c.strokeStyle = palette.border;
      c.lineWidth = 0.6;
      c.strokeRect(-w, -size, w, size * 2);
      words.forEach(({ text, color }, i) => write(c, text, -w + size * 0.7 * (i + 1) + (i ? wide[0] : 0), size * 0.36, { size, color }));
    }
    c.restore();
  }
}

/** Slows down towards the end, whatever the time between two frames. */
export const ease = (dt: number, speed: number) => 1 - exp(-dt * speed);
