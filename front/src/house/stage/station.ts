import { Actor, type Script } from "../girls/actor";
import { TEMPERS } from "../girls/cast";
import { clamp, lerp, smoothstep, type P } from "../girls/geo";
import { figureOf } from "../girls/bodies";
import type { Held, Look } from "../girls/girl";
import { Half } from "../girls/half";
import { poseAt, type PoseName } from "../girls/poses";
import type { Puppet } from "../girls/puppet";
import { SANS, type Brush } from "../sheet/brush";
import type { Attention, Ended, Rest, Tone } from "../sheet/orders";
import type { Act, Earlier, End } from "./act";
import { Caret, SPINS, type Spot } from "./caret";
import { Screen } from "./screen";
import type { Excerpt } from "./text";

/*
 * One girl with her cursor and her window. Her place is x = 0, her floor y = 0, up is negative, and
 * she is about ninety units tall. Whatever she does while the agent works was done by the agent.
 */

type Fly = { kind: "plane" | "letter"; from: P; to: P; t: number; time: number; arc: number };
/** A drop of sweat goes with her head: its place is counted from the middle of that. */
type Fx = { kind: "bubble" | "star" | "sweat" | "bang" | "spout"; x: number; y: number; vx: number; vy: number; t: number; life: number; r: number };

const { sin, cos, PI, abs, max, min, floor, hypot } = Math;
/** A command that takes this long is watched standing, then on the floor, and finally in her sleep. */
const PATIENCE: readonly (readonly [number, "watch" | "crossed" | "hips" | "hug" | "floor" | "curl"])[] = [[7, "watch"], [16, "crossed"], [28, "hips"], [55, "hug"], [150, "floor"], [Infinity, "curl"]];
/** Without a window, and unless she thinks, the cursor has no place. */
const nowhere = () => null;
/** What is thought about is what was in the window last; after so many seconds it is only a memory. */
const KEPT = 3;
/** So many seconds after the end of the work her window closes at the latest: soon after that its place is gone. */
const CLOSES = 3.6;
/** No movement takes longer than so many seconds before somebody is where she stays. */
const LONGEST_MOVE = 10;

/** What there is to do for whoever has nothing to do. Everybody begins with something else, so that agents of one CLI are not copies. */
type Pastime = "book" | "sheet" | "tea" | "air" | "lean" | "floor" | "hug";
const PASTIMES: Record<Look["id"], readonly Pastime[]> = {
  claude: ["book", "lean", "tea", "floor", "air", "hug"],
  codex: ["lean", "tea", "hug", "air", "floor"],
  opencode: ["sheet", "floor", "tea", "lean"],
  deepseek: ["tea", "air", "floor", "lean"],
  antigravity: ["lean", "book", "air", "tea"],
};
const AT_REST = /^(?:sit|sip|hover|lean|floor|hug)/;
const DOWN = /^(?:sleep|curl|nap)/;
/** Here her legs are hardly to be seen. That does in a lane, but not where she is large. */
const ON_FLOOR = /^(?:floor|hug|sleep|curl)$/;
/** Asleep, and the same awake. */
const SLEEPS: readonly (readonly [asleep: PoseName, awake: PoseName])[] = [["sleep", "floor"], ["curl", "hug"], ["nap", "sit"]];
const POSE_FOR: Record<Pastime, PoseName> = { book: "sitread", sheet: "sitread", tea: "sip", air: "sit", lean: "lean", floor: "floor", hug: "hug" };
/** Where the letters over a sleeper begin, seen from the middle of her head: beside her hair, or above what she wears on it. */
const overHat = ({ puppet: { meshes, head, stiff } }: Look) => min(-19, ...stiff.filter(({ part }) => /^(?:beret|visor|band)$/.test(part)).map(({ part }) => meshes[part].art.at[1] - head.at[1] - 2));
/** How high she sits in a pose. */
const heightOf = (pose: PoseName) => poseAt(pose, 0, 0).hip;

/** The answer that she holds up, and what she has in her hands at rest. */
const ANSWER: Held = ({ near, far }) => [{ name: "answer", x: (near[0] + far[0]) / 2 + 4, y: (near[1] + far[1]) / 2 - 3.4, turn: 0.1, size: 1.06 }];
const CUP: Held = ({ near: [x, y] }) => [{ name: "cup", x: x + 3.4, y: y - 3, turn: 0, size: 1.3 }];
const BOOK: Held = ({ near, far }) => [{ name: "book", x: (near[0] + far[0]) / 2 + 2.4, y: (near[1] + far[1]) / 2 - 2.4, turn: 0.06, size: 0.86 }];
/** What takes up room together with her. A failed sheet and one that she reads need no more than these. */
const HOLDS: { readonly [pose in PoseName]?: Held } = { show: ANSWER, sip: CUP, sitread: BOOK };

/*
 * On the wall everybody has a lane of her own, and stays in it. What there is no room for she leaves out,
 * as long as some choice remains. She stands on her mark, or as far beside it as it takes to have all that
 * is seen of her between the lines, and becomes smaller only if that is not enough.
 */

/** In a lane of so many units nobody has to become smaller, a small girl or one at her desk, and in one of so many the letters over a sleeper may rise beside her. */
const [ROOMY, BROAD, AIRY] = [70, 81, 80];
/** So many pastimes and ways to sleep she has at any rate. */
const [RESTS, NIGHTS] = [3, 2];
/** Beside her mark she stands if there is less than this between her and a line, but never farther than that. */
const [AIR, ASIDE] = [6, 5];
/** Whoever sits at a desk is wider than a small girl, and larger: she can become smaller. */
const [SMALLEST, SEATED] = [0.77, 0.68];
/** So much of a lane stays paper between her and her neighbours, as long as she does not have to be smaller than that for it. */
const CLEAR = 2;

const sides = new WeakMap<Puppet, Map<PoseName, P>>();
/** How far she reaches to the left and to the right of her feet in a pose, with her hair and what she holds, looking to the right. It is hers alone: what makes one of them wide makes another one narrow. */
function sidesOf(look: Look, pose: PoseName): P {
  let known = sides.get(look.puppet);
  if (!known) sides.set(look.puppet, known = new Map());
  let own = known.get(pose);
  if (!own) {
    const girl = figureOf(look);
    girl.pose = pose;
    girl.draught = 0;
    girl.held = HOLDS[pose] ?? null;
    girl.laid = true;
    // First her hands take up what the pose has in them.
    girl.update(0);
    Object.assign(girl.q, girl.goal(pose, 0, null));
    girl.update(1 / 30);
    // `reach` is on the safe side, and that by eight units.
    known.set(pose, own = girl.across());
  }
  return own;
}
/** The lane that somebody needs in a pose if she stands as far beside her mark as she may. */
const roomOf = (look: Look, pose: PoseName) => { const [from, to] = sidesOf(look, pose); return to - from + 2 * max(0, abs(from + to) / 2 - ASIDE); };
/** The poses in which somebody rests and sleeps. */
const restsOf = ({ id, half }: Look): readonly PoseName[] => id === "antigravity" && !half ? ["hover"] : PASTIMES[id].map((pastime) => POSE_FOR[pastime]);
const NIGHTLY = SLEEPS.map(([asleep]) => asleep);

/** How large she is in a lane, compared with her usual size, and how much room a pose may need there. */
type Room = { size: number; rest: number; sleep: number };
const rooms = new WeakMap<Puppet, Room & { lane: number }>();
/** The size is one number for all that she does in her lane, or she would change with every pose. */
export function roomIn(look: Look, lane: number): Room {
  if (lane >= (look.half ? BROAD : ROOMY)) return { size: 1, rest: lane, sleep: lane };
  let own = rooms.get(look.puppet);
  if (own?.lane !== lane) {
    const narrowest = (poses: readonly PoseName[], count: number) => { const wide = poses.map((pose) => roomOf(look, pose)).sort((a, b) => a - b); return wide[min(count, wide.length) - 1]; };
    const [rest, sleep] = [narrowest(restsOf(look), RESTS), narrowest(NIGHTLY, NIGHTS)];
    const size = clamp((lane - CLEAR) / max(rest, sleep, roomOf(look, "show")), look.half ? SEATED : SMALLEST, 1);
    rooms.set(look.puppet, own = { lane, size, rest: max(rest, (lane - CLEAR) / size), sleep: max(sleep, (lane - CLEAR) / size) });
  }
  return own;
}

/** How often somebody has to be drawn: quick movements, hands that type, everything else. */
export type Pace = "quick" | "busy" | "calm";

export class Station {
  readonly actor: Actor;
  /** She, if she sits at a desk: she does not walk, and everything is at hand. */
  private readonly half: Half | null;
  readonly screen = new Screen();
  time = 0;
  /** Units she may walk to the left and to the right of her place. */
  walk: P = [0, 0];
  /** There is a window for her work. */
  windowed = false;
  /** Units from one line beside her to the other; see `roomIn`. Without lines she has a page of her own, or a bay. */
  get lane() { return this.wide; }
  set lane(value) {
    if (value === this.wide) return;
    this.wide = value;
    // What there is no room for any more comes to its end.
    const { pose } = this.actor;
    if ((DOWN.test(pose) && !this.fits(pose, "sleep")) || (AT_REST.test(pose) && !this.fits(pose, "rest"))) this.told = "";
  }
  private wide = Infinity;
  /** Nothing moves on the page: a cursor that waits is simply there. */
  motionless = false;
  /** How high something may turn over her head or rise from it; see `roof` in orders.ts. */
  roof: P | null = null;
  /** She is a picture beside a row of text. Over her head a spinner would be a speck of dirt, and the row says what she does. */
  small = false;
  /** The moment on the clock of this computer, in milliseconds. */
  get now() { return this.screen.now; }
  set now(value) { this.screen.now = value; }
  private readonly caret: Caret;
  private caretAt: () => Spot | null = nowhere;
  private act: Act | null = null;
  /** The step before this one, as it was last heard of, and the one that is still in her window while she thinks: she may not have acted them out yet. */
  private past: Act | null = null;
  private before: Act | null = null;
  private text: Excerpt = { path: "", lines: [], more: false };
  private earlier: readonly Earlier[] = [];
  /** What she has been told to do; the same thing again changes nothing. */
  told = "";
  private busy = false;
  private next: (() => Script) | null = null;
  private patience = 0;
  private restAt = Infinity;
  private flies: Fly[] = [];
  private fx: Fx[] = [];
  private flip = 0;
  private board: { x: number; y: number; w: number; h: number } | null = null;
  /** The middle of what is crossed out on her sheet. */
  private cross: P | null = null;
  private r: number;

  constructor(readonly look: Look, private readonly seed: number) {
    // Neighbours have numbers in a row, and the first draws of such seeds would be nearly the same.
    this.r = (seed * 7919 + 13) * 16807 % 2147483647;
    this.pastime = seed;
    this.actor = new Actor(look, TEMPERS[look.id], seed);
    this.caret = new Caret(look.id);
    this.half = this.actor.girl instanceof Half ? this.actor.girl : null;
  }

  private random() {
    this.r = (this.r * 16807) % 2147483647;
    return this.r / 2147483647;
  }

  private direct(told: string, script: () => Script) {
    if (told === this.told) return;
    this.told = told;
    this.next = script;
    // A movement that has begun is finished first, unless it takes too long; a message is read to its end.
    this.patience = this.time < this.reading ? 4 : 1;
  }
  private reading = 0;

  private start(script: () => Script) {
    this.actor.girl.held = null;
    this.board = this.cross = null;
    this.flip = 0;
    this.actor.play(script());
  }

  // ------------------------------------------------------------------ what is wanted

  /** A step of the agent. The same step again brings what has become known about it since. */
  work(act: Act, text: Excerpt, before: Act | null, earlier: readonly Earlier[] = []) {
    const { screen, act: last } = this;
    this.ending = false;
    if (last && last.step !== act.step) this.past = last;
    this.act = act;
    this.before = before;
    this.text = text;
    this.earlier = earlier;
    if (!before) {
      // Until she has come to the new step, her window keeps the one before; but that one is over.
      if (screen.act && screen.act.step !== act.step) screen.halt(this.endOf(screen.act));
      screen.renew(act, text, earlier, this.time);
    } else screen.leave(before, text, earlier, this.time);
    const scripts: Record<Act["doing"], () => Script> = {
      think: () => this.think(), read: () => this.read(act), edit: () => this.edit(act), run: () => this.run(act),
      web: () => this.web(act), team: () => this.team(act), say: () => this.say(act), plea: () => this.plea(act),
    };
    this.busy = true;
    this.direct(`${act.doing} ${act.step}`, scripts[act.doing]);
    // A question to the user does not wait until she has read a letter.
    if (act.doing === "plea" && this.time < this.reading) this.patience = this.reading = 0;
  }

  /** A message has just come in. */
  greet(asked: string) {
    this.ending = false;
    this.busy = true;
    this.told = "";
    this.next = null;
    this.reading = this.time + 3.2;
    this.screen.ask(asked, this.time);
    this.start(() => this.listen());
  }
  /** She has been asked something new, and what is in the window belongs to the turn before. */
  forget() { this.screen.ask("", this.time); }
  /** What the turn was asked for, for whoever comes in the middle of it. */
  recall(asked: string) { if (asked && this.screen.empty) this.screen.ask(asked, this.time); }

  /** She has nothing to do herself, but others work for her. */
  oversee() {
    this.ending = false;
    this.busy = true;
    this.act = null;
    this.direct("oversee", () => this.watchOthers());
  }

  /** At the door she follows what is typed, and looks away from a password. */
  attend(field: "" | "name" | "password", failed: boolean, at: P) {
    this.busy = false;
    this.direct(`door ${field} ${failed}`, () => this.guard(field, failed, at));
  }

  /** Only her head is seen, and she keeps still for it. */
  portray(awake: boolean) {
    this.busy = this.ending = false;
    this.act = null;
    this.direct(`portrait ${awake}`, () => this.pose(awake));
  }

  /** The work is over; `ended` tells how it went, for which she waits up to `delay` seconds. */
  finish(ended: () => Ended, delay = 2.4) {
    this.past = this.act ?? this.past;
    this.act = null;
    this.ending = true;
    this.closes = this.time + CLOSES;
    this.screen.stop();
    this.direct("finish", () => this.end(ended, delay));
  }
  /** She shows how it went; what she does next has to wait for that. */
  ending = false;
  private closes = Infinity;

  /** `failed`: the answer that nobody has read yet only says that it has gone wrong. */
  relax(rest: Rest, attention: Attention = "", failed = false) {
    this.act = null;
    this.leisure = [rest, attention];
    this.sad = failed && rest === "answer";
    if (!this.ending) this.direct(this.wish, () => this.idle());
  }
  private leisure: [Rest, Attention] = ["rest", ""];
  private sad = false;
  private get wish() { return `${this.leisure.join(" ")} ${this.sad}`; }
  private idle(): Script {
    const [rest, attention] = this.leisure;
    this.told = this.wish;
    return this.sad ? this.regret(attention) : rest === "answer" ? this.show(attention) : rest === "rest" ? this.rest(attention) : this.sleep(attention);
  }

  /**
   * As if this had been going on for a while. With `whole` it is a picture that stays: what she did before is over and whatever
   * moves at the beginning as well, and everything that is known stands in her window.
   */
  settle(seconds: number, whole = false) {
    const { girl } = this.actor;
    const until = this.time + seconds;
    while (this.time < until || (whole && this.moves && this.time < until + LONGEST_MOVE)) {
      // Nobody sees how she comes to rest. Only her breath and her hair have to be as they are after a while.
      girl.laid = !this.busy && this.time < until - 0.8;
      this.update(girl.laid ? 1 / 2 : 1 / 20);
    }
    girl.laid = false;
    if (!whole) return;
    // What she thinks about is only a memory in it.
    if (this.restAt < Infinity) { this.restAt = Infinity; this.screen.rest(); }
    this.screen.complete(this.time);
  }
  /** Her window has another size in a picture that stays: at once it is as high as what is in it, with the cursor in its place. */
  fit() {
    this.screen.complete(this.time);
    this.caret.update(1, this.caretAt(), this.busy);
  }
  private get moves() { return this.ending || this.next !== null || this.actor.settling || this.pace === "quick"; }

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
    if (time > this.restAt) {
      this.restAt = Infinity;
      this.screen.rest();
    }
    if (this.ending && time > this.closes) {
      this.closes = Infinity;
      this.shut();
    }
    // A window whose place is gone does not stay open unseen, and nobody waits for what is written in it.
    if (this.windowed) this.screen.update(dt, time);
    else {
      this.screen.open = 0;
      if (this.screen.writing) this.screen.complete();
    }
    this.caret.update(dt, this.caretAt(), this.busy);
    for (const fly of this.flies) fly.t += dt / fly.time;
    if (this.flies.length) this.flies = this.flies.filter(({ t }) => t < 1);
    for (const p of this.fx) {
      p.t += dt;
      if (p.t < 0) continue;
      p.x += p.vx * dt;
      p.y += p.vy * dt;
      if (p.kind === "spout") p.vy += 120 * dt;
    }
    if (this.fx.length) this.fx = this.fx.filter(({ t, life }) => t < life);
    this.flip = max(0, this.flip - dt * 3.4);
  }

  /** What is drawn beside her: with the same trace it looks the same. Of herself her girl tells. */
  trace(out: number[]) {
    this.caret.trace(out, this.time);
    if (this.windowed && this.screen.open > 0.01) this.screen.trace(out, this.time);
    out.push(this.snore * 9);
    if (this.flies.length || this.fx.length) out.push(floor(this.time * 60));
  }
  private fits(pose: PoseName, kind: "rest" | "sleep") { return this.lane === Infinity ? !ON_FLOOR.test(pose) : roomOf(this.look, pose) <= roomIn(this.look, this.lane)[kind]; }
  /** The first of these poses, from `at` on, that there is room for. */
  private fitting(poses: readonly PoseName[], at: number, kind: "rest" | "sleep") {
    for (let i = at; i < at + poses.length; i += 1) if (this.fits(poses[i % poses.length], kind)) return i;
    return at;
  }
  /** How far she reaches too much to one side, and therefore moves to the other. */
  get aside() {
    const { look, lane, actor: { pose, dir } } = this;
    if (lane === Infinity) return 0;
    const [from, to] = sidesOf(look, pose);
    const free = lane / roomIn(look, lane).size / 2 - AIR;
    return clamp(to - from > 2 * free ? (from + to) / 2 : clamp(0, to - free, from + free), -ASIDE, ASIDE) * dir;
  }
  /** What turns a page changes how she is drawn, too. */
  get turning() { return this.flip * 12; }

  get pace(): Pace {
    const { actor, screen } = this;
    if (actor.lively || this.flies.length > 0 || this.fx.some(({ kind }) => kind !== "bubble") || this.flip > 0 || this.caret.fades || (this.windowed && abs(screen.goal - screen.open) > 0.01)) return "quick";
    return actor.talking || actor.settling || actor.pose === "type" || screen.writing ? "busy" : "calm";
  }
  /** Nothing about her moves any more. */
  get still() { return this.actor.free && !this.busy && this.actor.age > 3 && !this.actor.blinking; }
  /** She stands there with what has failed. */
  get grieves() { return this.actor.girl.held === this.failure; }
  get asleep() { return DOWN.test(this.actor.pose) && this.actor.free && !this.busy; }

  // ------------------------------------------------------------------ the cursor

  private overHead(): Spot | null {
    if (this.small) return null;
    const { girl } = this.actor;
    const [u, v] = this.look.above;
    // Between the brackets it is their content, and it moves from one to the other.
    const step = this.look.id === "opencode" ? 6.5 * [-1, -0.33, 0.33, 1, 0.33, -0.33][floor(this.time * 4) % 6] : 0;
    if (step) {
      const [x, y] = this.lowered(girl.room(girl.headPoint(u + step, v)), 5);
      return { x: x - 2.4, y: y - 5, w: 4.8, h: 10 };
    }
    // Within a dial there is most room in the middle of it. So it turns on that side of her, whichever way she looks, and changes when she has gone to the other half.
    if (!this.roof?.[1]) this.side = girl.m < 0 ? -1 : 1;
    else if (abs(girl.x) > 6) this.side = girl.x < 0 ? 1 : -1;
    const [x, y] = girl.room(girl.headPoint(girl.m < 0 === this.side < 0 ? u : -u, v));
    const [cx, cy] = this.lowered([x, y + 1.2 * sin(this.time * 2)], 11 * SPINS);
    return { x: cx - 5.5, y: cy - 5.5, w: 11, h: 11, spins: true };
  }
  /** On which side of her something turns over her head. */
  private side = 1;
  /** Brings what reaches so far to all sides under her roof. */
  private lowered([x, y]: P, far: number): P {
    if (!this.roof) return [x, y];
    const [top, r] = this.roof;
    if (!r) return [x, max(y, top + far)];
    const middle = top + r;
    const share = min(1, (r - far) / max(0.1, hypot(x, y - middle)));
    return [x * share, middle + (y - middle) * share];
  }
  private readonly onSeat = (): Spot => { const { girl, dir } = this.actor; return { x: girl.x - (dir > 0 ? 13 : 9), y: -15, w: 22, h: 15, behind: true }; };
  /** Somewhere in her window, as soon as that is open. */
  private inWindow(there: () => Spot) { return () => this.windowed && this.screen.ready ? there() : null; }
  /** Where it waits while she does something else: a terminal with nothing to write has its cursor behind the last row. */
  private readonly atEnd = this.inWindow(() => this.screen.prompt(this.time));

  // ------------------------------------------------------------------ her window

  /** Opens it for a step, with all that has become known about it since her script began. If that step is over already, it waits for the next one. */
  private open({ step }: Act) {
    const { act } = this;
    if (act?.step !== step) return;
    this.restAt = Infinity;
    this.screen.load(act, this.text, this.earlier, this.time);
    // It may get its place while she is at it, and then everything done so far stands there.
    if (!this.windowed) this.screen.complete();
  }
  /** What was in it stays there while she thinks about it. */
  private keep() { this.restAt = this.time + KEPT; }
  private shut() { this.restAt = Infinity; this.screen.shut(); }

  /** Somewhere else within her reach. */
  private around(reach: number) {
    const [from, to] = this.walk;
    const { x } = this.actor.girl;
    const middle = (from + to) / 2;
    return clamp(middle + (x < middle ? 1 : -1) * min(reach, (to - from) / 2) * (0.5 + this.random() * 0.5), from, to);
  }
  /** Where she stands to use the window: a step towards it, and still in the middle of her dial. */
  private get near() { return min(3, this.walk[1] * 0.6); }

  // ------------------------------------------------------------------ scripts
  // A positive wait has to pass; a negative one ends as soon as something else is wanted.

  private *up(): Script {
    const { actor } = this;
    if (!this.half && /^(?:sit|sip|sleep|nap|floor|hug|curl)/.test(actor.pose)) {
      actor.strike("stand");
      yield 0.22;
    }
  }

  private *stroll(x: number, pace = 1): Script {
    yield* this.up();
    if (abs(x - this.actor.girl.x) >= 1.5) this.actor.strike("stand", { mouth: "flat" });
    yield* this.actor.go(x, pace);
  }

  private *listen(): Script {
    const { actor } = this;
    const { girl } = actor;
    this.caretAt = this.atEnd;
    yield* this.up();
    actor.dir = 1;
    const from: P = this.windowed ? this.screen.edge : [girl.x + 58, -20];
    const letter: Fly = { kind: "letter", from, to: [girl.x + 24, -43], t: -0.4, time: 0.7, arc: 24 };
    this.flies.push(letter);
    actor.strike("listen", { mouth: "o" });
    actor.look = () => this.at(letter);
    yield 0.98;
    actor.look = null;
    girl.held = this.sheet();
    actor.strike("read", { mouth: "flat" });
    yield 1.6;
    girl.held = null;
    actor.strike("pump", { mouth: "smile" });
    yield 0.7;
    yield* this.think();
  }

  /** Half of every turn, so everybody has a way of their own. */
  private *think(): Script {
    const { actor, look: { id } } = this;
    // Nothing is left to think about when it is over.
    if (this.ending) yield -Infinity;
    this.keep();
    this.caretAt = () => this.overHead();
    yield* this.up();
    if (id === "antigravity") {
      actor.strike("hover", { mouth: "cat" });
      for (;;) {
        if (this.half) actor.extra = { hr: 0.1 * this.random() - 0.08, gx: this.random() < 0.6 ? 0.7 : -0.4, gy: -0.7 };
        else yield* actor.go(this.around(20), 0.4);
        yield -(2.4 + this.random() * 2.4);
      }
    }
    if (id === "opencode") {
      actor.strike("stand", { mouth: "flat" });
      yield* actor.go(this.around(6), 0.7);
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
      actor.dir = this.random() < 0.7 ? 1 : actor.dir;
      actor.strike("chin", { mouth: "flat" });
      yield 0.3;
      yield -(2.2 + this.random() * 2.6);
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
    this.keep();
    this.caretAt = this.atEnd;
    yield* this.up();
    actor.dir = 1;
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
    this.open(act);
    yield* this.stroll(this.near);
    actor.dir = 1;
    this.caretAt = this.inWindow(() => this.screen.line(this.time));
    yield 0.12;
    const spot: P = this.windowed ? this.screen.edge : [girl.x + 30, -58];
    actor.look = () => spot;
    actor.strike("reach", { mouth: "o" });
    actor.extra = this.toward(spot);
    yield 0.42;
    actor.look = null;
    actor.extra = null;
    if (!this.failed(act)) {
      actor.strike("read", { mouth: "flat" });
      const from = this.time;
      girl.held = this.sheet(spot, () => smoothstep((this.time - from) / 0.3));
      for (let read = 0; !this.failed(act); read += 0.3) {
        if (read > 1.9) { this.flip = 1; read = 0; }
        yield -0.3;
      }
    }
    yield* this.fail();
  }

  /** The step may have ended since the script began, and another one may have begun. How it went is `null` as long as nobody knows. Only steps above the shown one are over without an end; for the others `unsure` is a safeguard. */
  private endOf({ step }: Act): End | null {
    return [this.act, this.past, this.before].find((act) => act?.step === step && !act.running && !act.unsure) ?? this.earlier.find((item) => item.step === step && !item.unsure) ?? null;
  }
  private failed(act: Act) { return this.endOf(act)?.failed ?? false; }
  private settled({ step }: Act) { return this.act?.step !== step || !this.act.running; }

  private *edit(act: Act): Script {
    const { actor, screen } = this;
    this.open(act);
    yield* this.stroll(this.near);
    actor.dir = 1;
    this.caretAt = this.atEnd;
    actor.girl.held = this.keys();
    actor.strike("type", { mouth: "flat" });
    yield 0.25;
    if (this.windowed) {
      screen.writing = true;
      while (screen.writing) yield 0.05;
    } else yield clamp(((act.lines?.added ?? 2) + (act.lines?.removed ?? 0)) * 0.3, 1.2, 3.4);
    while (!this.settled(act)) yield -0.3;
    const end = this.endOf(act);
    if (!end) return yield* this.think();
    if (end.failed) return yield* this.fail();
    // The last key is not just pressed.
    actor.strike("windup", { mouth: "flat" });
    yield 0.24;
    actor.strike("strike", { mouth: "smile" });
    yield 0.5;
    actor.girl.held = null;
    // Pleased with it.
    actor.strike("hips", { mouth: "smile" });
    yield -Infinity;
  }

  private *run(asked: Act): Script {
    const { actor, screen } = this;
    const { girl } = actor;
    // By now it may be over.
    const act = this.act?.step === asked.step ? this.act : asked;
    const from = this.time;
    const waited = () => act.began ? max(0, (this.now - act.began) / 1000) : this.time - from;
    this.open(act);
    // Whoever comes late does not see it being typed. Her window alone decides that, for without the key it would show neither the seconds nor a result.
    const typed = !act.running || !screen.sent;
    if (waited() < PATIENCE[2][0]) {
      yield* this.stroll(this.near);
      actor.dir = 1;
    }
    if (typed) {
      this.caretAt = this.atEnd;
      girl.held = this.keys();
      actor.strike("windup", { mouth: "flat" });
      yield 0.3;
      actor.strike("strike", { mouth: "flat" });
      screen.send(this.time);
      yield 0.4;
      girl.held = null;
    }
    const watched = () => this.windowed ? this.atEnd() : this.overHead();
    let last = "";
    while (!this.settled(act)) {
      const pose = PATIENCE.find(([until]) => waited() < until)![1];
      if (pose !== last) {
        last = pose;
        this.caretAt = watched;
        actor.strike(pose, pose === "curl" ? { eyes: "closed", mouth: "o" } : { mouth: "flat" });
      }
      yield -0.4;
    }
    this.caretAt = watched;
    const end = this.endOf(act);
    if (!end) yield* this.think();
    else if (end.failed) yield* this.fail();
    else yield* this.pass((end.took || waited()) > PATIENCE[0][0]);
  }

  /** How many letters stand over a sleeper; they are typed one by one, as everything is in a terminal. Whoever is long gone is not heard any more. */
  private get snore() { return DOWN.test(this.actor.pose) && this.actor.age > 2 && this.leisure[0] !== "away" ? min(3, floor(this.time / 1.5 + this.seed * 0.7) % 6) : 0; }

  private *fail(): Script {
    const { actor } = this;
    const { girl } = actor;
    girl.held = null;
    this.caretAt = this.atEnd;
    yield* this.up();
    actor.strike("startled", { eyes: "tight", mouth: "wave" });
    actor.jump(4);
    const [x, y] = girl.room(girl.headPoint(18, -26));
    this.fx.push({ kind: "bang", x, y, vx: 0, vy: 0, t: 0, life: 0.9, r: 7 });
    yield 0.8;
    actor.strike("sigh", { mouth: "wave" });
    this.fx.push({ kind: "sweat", x: -11, y: -6, vx: 0, vy: 9, t: 0, life: 1.1, r: 2 });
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
    this.open(act);
    this.caretAt = this.atEnd;
    yield* this.stroll(this.walk[0] * 0.5);
    actor.dir = 1;
    const out: P = this.windowed ? this.screen.corner : [girl.x + 70, -104];
    const { half } = this;
    girl.held = (hands) => { const [x, y] = hands[half ? "far" : "near"]; return [{ name: "plane", x: x + 4, y: y - 2.6, turn: -0.1, size: 1 }]; };
    if (!half) {
      actor.strike("read", { mouth: "flat" });
      yield 0.4;
    }
    actor.strike("windback", { mouth: "flat" });
    // She takes it up from her desk.
    yield half ? 0.7 : 0.34;
    actor.strike("throw", { mouth: "open" });
    yield 0.07;
    girl.held = null;
    const plane: Fly = { kind: "plane", from: girl.room(half ? [44, -40] : [24, -58]), to: out, t: 0, time: 1.1, arc: 22 };
    this.flies.push(plane);
    actor.look = () => plane.t < 1 ? this.at(plane) : out;
    yield 0.45;
    actor.strike("shade", { mouth: "o" });
    yield 0.8;
    while (!this.settled(act)) yield -0.4;
    const back: Fly = { kind: "plane", from: out, to: [girl.x + 22, -62], t: 0, time: 1, arc: 16 };
    this.flies.push(back);
    actor.look = () => this.at(back);
    yield 0.8;
    actor.strike("reach", { mouth: "open" });
    actor.extra = { fx: 22, fy: -9 };
    yield 0.25;
    actor.extra = null;
    actor.look = null;
    const end = this.endOf(act);
    if (!end) return yield* this.think();
    if (end.failed) return yield* this.fail();
    girl.held = this.sheet();
    actor.strike("read", { mouth: "smile" });
    yield -Infinity;
  }

  private *team(act: Act): Script {
    const { actor } = this;
    this.open(act);
    this.caretAt = this.atEnd;
    yield* this.stroll(this.near);
    actor.dir = 1;
    actor.strike("point", { mouth: "open" });
    yield 1.1;
    while (!this.settled(act)) yield* this.watchOnce();
    yield* this.watchOthers();
  }

  private *watchOthers(): Script {
    const { actor } = this;
    this.keep();
    this.caretAt = this.atEnd;
    yield* this.up();
    yield* actor.go(clamp(actor.girl.x, this.walk[0], this.walk[1]));
    actor.dir = 1;
    for (;;) yield* this.watchOnce();
  }
  private *watchOnce(): Script {
    this.actor.strike(this.random() < 0.5 ? "hips" : "crossed", { mouth: "smile" });
    yield -(3 + this.random() * 4);
  }

  private *plea(act: Act): Script {
    const { actor } = this;
    this.open(act);
    this.flies = this.flies.filter(({ kind }) => kind !== "letter");
    this.caretAt = () => { const at = this.atEnd(); return at && { ...at, blinks: !this.motionless }; };
    yield* this.stroll(0, 1.4);
    actor.dir = 1;
    actor.girl.held = this.sign;
    actor.strike("plea", { mouth: "wave" });
    actor.extra = { hy: 0.12, yaw: 0.15 };
    yield -Infinity;
  }

  private *end(ended: () => Ended, delay: number): Script {
    const { actor } = this;
    const { girl } = actor;
    this.caretAt = this.atEnd;
    yield* this.stroll(0);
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
      this.shut();
      girl.held = ANSWER;
      actor.strike("show", { mouth: "smile" });
      yield 2.4;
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
    this.caretAt = nowhere;
    yield* this.stroll(0);
    actor.dir = 1;
    actor.girl.held = ANSWER;
    actor.strike("show", { eyes: attention ? "happy" : "open", mouth: attention ? "open" : "smile" });
    actor.extra = { hy: 0.15, yaw: 0.2 };
    yield -Infinity;
  }

  /** It has gone wrong, and until somebody has read that she stands there with her head down. For days, if need be, so nothing about her moves. */
  private *regret(attention: Attention): Script {
    const { actor } = this;
    this.busy = false;
    this.shut();
    this.caretAt = nowhere;
    yield* this.stroll(0);
    actor.dir = 1;
    actor.girl.held = this.failure;
    actor.strike("show", { mouth: attention ? "wave" : "flat" });
    actor.extra = { nx: 7, ny: 16.5, fx: 9.5, fy: 16, hip: 31.6, lean: 0.07, hr: 0, brow: -0.7, blush: 0.4, ...(attention ? { hp: 0.02, hy: 0.15, yaw: 0.2 } : { hp: 0.25, lid: 0.55, gy: 0.6 }) };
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
    yield* this.stroll(0);
    actor.dir = 1;
    this.caretAt = nowhere;
    actor.strike("listen", { mouth: "smile" });
    actor.look = () => [120, -40];
    yield -Infinity;
  }

  private *guard(field: "" | "name" | "password", failed: boolean, at: P): Script {
    const { actor } = this;
    actor.dir = (at[0] >= 0) === (field !== "password") ? 1 : -1;
    actor.look = field === "name" ? () => at : null;
    actor.strike(failed ? "sigh" : "stand", { eyes: field === "password" ? "closed" : "open", mouth: failed ? "wave" : "smile" });
    yield -Infinity;
  }

  private *pose(awake: boolean): Script {
    const { actor } = this;
    this.shut();
    this.caretAt = nowhere;
    actor.look = null;
    yield* this.stroll(0, 2);
    actor.dir = 1;
    actor.strike("stand", { eyes: awake ? "open" : "closed", mouth: "smile" });
    yield -Infinity;
  }

  private *rest(attention: Attention): Script {
    const { actor, look: { id } } = this;
    this.busy = false;
    this.shut();
    if (attention === "spoken") return yield* this.heed(attention);
    if (abs(actor.girl.x) > 2 || !AT_REST.test(actor.pose)) {
      yield* this.stroll(0, 0.8);
      actor.dir = this.random() < 0.7 ? 1 : -1;
      this.caretAt = nowhere;
    }
    if (attention) {
      // Whatever she had in her hands is put away; apart from that she stays as she is.
      if (/^si/.test(actor.pose)) actor.strike("sit");
      yield* this.heed(attention);
    }
    if (id === "antigravity" && !this.half) {
      this.caretAt = nowhere;
      actor.strike("hover", { mouth: "cat" });
      for (;;) {
        yield -(6 + this.random() * 5);
        actor.face = { eyes: this.random() < 0.4 ? "happy" : "open", mouth: "cat" };
      }
    }
    const pastimes = PASTIMES[id];
    for (;; this.pastime += 1) {
      this.pastime = this.fitting(restsOf(this.look), this.pastime, "rest");
      yield* this.spend(pastimes[this.pastime % pastimes.length]);
    }
  }
  private pastime: number;

  private *spend(pastime: Pastime): Script {
    const { actor } = this;
    const { girl } = actor;
    const pose = POSE_FOR[pastime];
    if (AT_REST.test(actor.pose) && heightOf(actor.pose) !== heightOf(pose)) {
      actor.strike("stretch", { eyes: "closed", mouth: "o" });
      yield 1.5;
      // Meanwhile she may have come where this has no place.
      if (!this.fits(pose, "rest")) return;
    }
    this.caretAt = !this.half && heightOf(pose) === heightOf("sit") ? this.onSeat : nowhere;
    // Long enough that somebody who watches sees her settle down to it.
    const until = this.time + 24 + this.random() * 16;
    if (pastime === "book" || pastime === "sheet") {
      girl.held = pastime === "book" ? BOOK : this.sheet();
      actor.strike("sitread", { mouth: "smile" });
      while (this.time < until) {
        yield -(6 + this.random() * 4);
        this.flip = 1;
        actor.extra = { fx: 11.5, fy: 5 };
        yield 0.3;
        actor.extra = null;
      }
    } else if (pastime === "tea") {
      girl.held = CUP;
      actor.strike("sip", { mouth: "smile" });
    } else if (pastime === "air") {
      actor.strike("sit", { mouth: "smile" });
      while (this.look.id === "deepseek" && this.time < until) {
        for (let i = 0; i < 3; i += 1) { this.blow(); yield -(0.7 + this.random()); }
        yield -(6 + this.random() * 4);
      }
    } else actor.strike(pose, { mouth: "smile" });
    if (this.time < until) yield this.time - until;
    girl.held = null;
  }

  private *sleep(attention: Attention): Script {
    const { actor } = this;
    this.busy = false;
    this.shut();
    if (attention === "spoken") return yield* this.heed(attention);
    const [asleep, awake] = SLEEPS[this.fitting(NIGHTLY, this.seed, "sleep") % SLEEPS.length];
    if (abs(actor.girl.x) > 2) yield* this.stroll(0, 0.8);
    actor.dir = this.seed % 2 ? 1 : -1;
    this.caretAt = !this.half && asleep === "nap" ? this.onSeat : nowhere;
    if (attention) {
      actor.strike(awake);
      yield* this.heed(attention);
    }
    actor.strike(asleep, { eyes: "closed", mouth: "o" });
    yield -Infinity;
  }

  // ------------------------------------------------------------------ what she holds

  /** A sheet that has just been taken comes out of the row it was in; turning a page squeezes it once. */
  private sheet(from?: P, out = () => 1): Held {
    return ({ near, far }) => {
      const { girl } = this.actor;
      const u = from ? out() : 1;
      const [sx, sy] = from ? [(from[0] - girl.x) * girl.m, from[1]] : [0, 0];
      const wide = this.flip > 0 ? max(0.06, abs(cos(PI * this.flip))) : 1;
      return [{ name: "code", x: lerp(sx, (near[0] + far[0]) / 2 + 4, u), y: lerp(sy, (near[1] + far[1]) / 2 - 3.4, u), turn: 0.1, size: 0.98 * lerp(0.3, 1, u), wide }];
    };
  }
  /** Let down, without a seal, and crossed out. */
  private readonly failure: Held = ({ near, far }) => {
    const { girl } = this.actor;
    const [x, y] = [(near[0] + far[0]) / 2 + 1, (near[1] + far[1]) / 2 + 5.5];
    const [cx, cy] = this.half?.gripped ?? [x, y];
    this.cross = [girl.x + girl.m * cx, cy];
    return [{ name: "code", x, y, turn: 0.06, size: 1.06 }];
  };
  /** Flat in front of her, so that both hands find their keys. One of them keeps it while the other winds up, and it stays in its place when that one comes down. */
  private keys(): Held {
    let place: P = [0, 0];
    return ({ near, far }) => {
      const { pose } = this.actor.girl;
      if (pose === "windup") place = [far[0] - 2.4, far[1] + 3.4];
      else if (pose !== "strike") place = [(near[0] + far[0]) / 2 + 2, (near[1] + far[1]) / 2 + 3];
      return "prop-keys" in this.look.puppet.meshes ? [{ name: "keys", x: place[0], y: place[1], turn: 0, size: 1 }] : [];
    };
  }
  /** Somebody has to allow something: the question is on a sign, the command in the window. */
  private readonly sign: Held = ({ far: [x, y] }) => {
    const { girl } = this.actor;
    const [w, h] = [22, 19];
    const board = { x: x - (this.half ? 6 : w / 2 - 2), y: y - 34 - girl.q.lift * 0.4, w, h };
    this.board = { ...board, x: girl.x + girl.m * (board.x + w / 2) };
    return [{ name: "sign", x, y, turn: 0, size: 1, board }];
  };

  // ------------------------------------------------------------------ drawing

  private at({ from, to, t, arc }: Fly): P {
    const u = smoothstep(clamp(t));
    return [lerp(from[0], to[0], u), lerp(from[1], to[1], u) - sin(PI * u) * arc];
  }

  /** Everything behind her; `paint` is how much of hers is left. */
  under(brush: Brush, tone: Tone, paint: number) {
    if (this.windowed) this.screen.draw(brush, tone, this.time);
    this.caret.under(brush, paint);
  }

  /** Everything in front of her. */
  over(brush: Brush) {
    const { caret, time, actor: { girl }, board } = this;
    const { palette } = brush;
    if (board) brush.word("?", board.x, board.y + board.h * 0.76, { size: board.h * 0.72, color: "#a35f00", font: SANS, weight: 700, align: "center" });
    if (this.cross) {
      const [x, y] = this.cross;
      for (const m of [-1, 1]) brush.line(x - 4.6 * m, y - 5, x + 4.6 * m, y + 5, "#c4262e", 2.6);
    }
    caret.draw(brush, time);
    const upright = this.lane < AIRY;
    if (this.snore) {
      const [x, y] = girl.room(upright ? girl.headPoint(6, min(-25, overHat(this.look))) : girl.headPoint(14, overHat(this.look)));
      // Under an edge they stand closer, and none is cut by it.
      const air = this.roof ? y - this.roof[0] : Infinity;
      const pitch = clamp((air - 6.4) / 2, 3, 7.5);
      for (let i = 0; i < this.snore; i += 1) {
        const size = 7 + i * 1.8;
        if (i * pitch + size * 0.6 > air) break;
        brush.word("z", x + (i * (upright ? 1.2 : 5.5) - 1.5) * girl.m, y - i * pitch, { size, color: palette.fg, align: "center", alpha: 0.8 });
      }
    }
    for (const fly of this.flies) {
      if (fly.t <= 0) continue;
      const [x, y] = this.at(fly);
      if (fly.kind === "letter") { brush.thing(this.look, "code", x, y, 0.1, 0.62); continue; }
      const [nx, ny] = this.at({ ...fly, t: min(1, fly.t + 0.03) });
      const turn = Math.atan2(ny - y, nx - x);
      const flip = abs(turn) > PI / 2;
      brush.thing(this.look, "plane", x, y, turn + (flip ? PI - 0.1 : 0.1), 1, flip);
    }
    for (const { kind, x, y, t, life, r } of this.fx) {
      if (t <= 0) continue;
      const u = t / life;
      const alpha = u > 0.7 ? (1 - u) / 0.3 : 1;
      if (kind === "bubble") {
        const [bx, size] = [x + sin(t * 4) * 1.6, r * min(1, u * 5)];
        brush.oval(bx, y, size, size, palette.cyan, alpha, 0.7);
        brush.oval(bx - r * 0.35, y - r * 0.35, r * 0.2, r * 0.2, palette.cyan, alpha);
      } else if (kind === "star") brush.star(x, y, r * (1.6 - u * 0.8), palette.yellow, alpha);
      else if (kind === "bang") brush.word("!", x, y, { size: 19 * min(1, u * 7), color: palette.red, font: SANS, weight: 800, align: "center", alpha });
      else if (kind === "sweat") {
        const [sx, sy] = girl.room(girl.headPoint(x, y, 11));
        // With a light edge it is seen on blue hair as well.
        brush.oval(sx, sy, r * 0.8 + 0.6, r * 1.25 + 0.6, "#ffffff", alpha * 0.9);
        brush.oval(sx, sy, r * 0.8, r * 1.25, "#5fb8f5", alpha);
      } else brush.oval(x, y, r * 0.8, r * 1.3, "#5fb8f5", alpha);
    }
  }
}
