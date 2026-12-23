import {
  AXLE, CRANK, drawBrushStand, drawCoveredDesk, drawCoveredMachine, drawCrank, drawDesk, drawDoor, drawFascia, drawInkStone, drawLantern, drawLowTable,
  drawPastime, drawPicture, drawPile, drawShelf, drawStool, drawWindow, MACHINES,
} from "../art/furniture";
import { box, Carvings, dab, ink, INK, path, piece, ring, rings, shade, type Press } from "../art/press";
import { drawCat, drawPigeon } from "../art/props";
import type { Look } from "../art/puppet";
import { Actor, HURRY, STRIDE, STROLL, type Script } from "./actor";
import { FLOOR, planRoom, ROOM_HEIGHT, seatHelpers, type Household, type Plan } from "./plan";

/** What somebody is doing. Everything but the rest comes from a real step of the agent. */
export type Doing = "think" | "read" | "run" | "edit" | "web" | "team" | "say" | "plea";

export type WorkerState = {
  /** The chat this person works for. */
  key: string;
  doing: Doing;
  /** Changes with every step, so that two readings in a row are two readings. */
  step: string;
  /** Seconds the step has been going on. */
  age: number;
  /** The message has only just come in. */
  fresh: boolean;
};

export type HelperStatus = "queued" | "working" | "done" | "failed" | "cancelled";
export type HelperState = { key: string; look: Look; status: HelperStatus; doing: Doing; step: string };

export type Rest = "tea" | "pastime" | "sleep" | "away";

export type RoomState = {
  workers: readonly WorkerState[];
  helpers: readonly HelperState[];
  rest: Rest;
  /** How full the agent's memory is, 0 to 1: the pile on the desk. */
  pile: number;
  /** Somebody is writing to the agent right now. */
  attention: boolean;
};

/** The house by night or by day; only the unlit parts of a room change with it. */
export type Scheme = {
  /** Lines of furniture and of people where no lamp is lit. */
  edge: string;
  figure: string;
  base: string;
  /** Seen through the windows. */
  sky: string;
  moon: string;
};

type Light = { x: number; y: number; r: number; goal: number };
type Flight = { from: readonly [number, number]; to: readonly [number, number]; t: number; time: number; letter: boolean; wait: number };

/** The light of a lamp in five rings, from the edge to the middle. Every room burns its own oil. */
const LIGHTS = [
  ["#e9a856", "#f2c274", "#f8d999", "#fcebc1", "#fff7e0"],
  ["#ddb05c", "#eac97e", "#f4dea2", "#faeec8", "#fffae8"],
  ["#e69f6b", "#f0bb89", "#f7d4aa", "#fce9ce", "#fff6e6"],
];
/** Reach of each ring of light, as a share of the whole. */
const REACH = [1, 0.8, 0.58, 0.38, 0.2];
const SILK = "#fff0c9";
/** Time a lamp takes to fill the room. */
const KINDLE = 0.34;
const HELPER_SIZE = 0.74;
/** From a helper to the candle on the low table in front of them. */
const ARM = 24;
/** Floor that somebody takes up next to somebody else. */
const SPACE = 37;
/** Height of the stool, and of the chair behind the desk. */
const STOOL = 30;
const CHAIR = 37;
/** Nothing holds them in their place: they move on by themselves. */
const PACING = /^(think|say):/;

type Lead = { actor: Actor; act: string; next: WorkerState | null; leaving: boolean };
type Helper = { actor: Actor; seat: number; status: HelperStatus; act: string; next: HelperState | null; table: number; candle: Light; leaving: boolean };

/** One room and everybody in it. Time only passes in `update`; `draw` changes nothing. */
export class RoomScene {
  readonly plan: Plan;
  private readonly leads = new Map<string, Lead>();
  private readonly helpers = new Map<string, Helper>();
  private readonly lamp: Light;
  private readonly candle: Light;
  private readonly rays: readonly string[];
  private flights: Flight[] = [];
  private resident = "";
  private rest: Rest | "" = "";
  private state: RoomState | null = null;
  private wheel = 0;
  private spin = 0;
  private pile = 0;
  private sheets = 0;
  private door = 0;
  private time: number;
  private changed = true;
  private pastimeOut = false;
  /** Nobody has been here for long: dust sheets lie over the furniture until a lamp is lit again. */
  private covered = false;

  constructor(readonly name: string, readonly home: Household, width: number) {
    this.plan = planRoom(width);
    this.time = home.seed;
    const { lamp, candle } = this.plan;
    this.lamp = { ...lamp, r: 0, goal: 0 };
    this.candle = { ...candle, r: 0, goal: 0 };
    this.rays = LIGHTS[home.seed % LIGHTS.length];
  }

  /** Radius at which the lantern lights the whole room. */
  private get far() {
    const { width, lamp } = this.plan;
    return Math.hypot(Math.max(lamp.x, width - lamp.x), -lamp.y + FLOOR) + 4;
  }

  private random() {
    this.time = (this.time * 16807 + 11) % 2147483647;
    return this.time / 2147483647;
  }

  // ---------------------------------------------------------------- what is wanted

  /** Tells the room what is really going on. The first call sets the scene without any walking. */
  show(next: RoomState) {
    const first = !this.state;
    this.state = next;
    this.changed = true;
    if (first) this.pile = next.pile;
    this.showWorkers(next, first);
    this.showHelpers(next, first);
    const working = next.workers.length > 0;
    this.lamp.goal = working ? this.far : 0;
    this.candle.goal = !working && next.rest === "tea" ? 84 : 0;
    if (first) for (const light of [this.lamp, this.candle]) light.r = light.goal;
  }

  private showWorkers({ workers, rest }: RoomState, first: boolean) {
    const { plan } = this;
    if (!this.resident) {
      // The one who lives here takes up whichever chat is running.
      this.resident = workers[0]?.key ?? "main";
      const actor = new Actor(this.home.look, plan.stool, 1, this.home.seed % 97);
      this.leads.set(this.resident, { actor, act: "", next: null, leaving: false });
    }
    if (workers.length > 0 && !workers.some(({ key }) => key === this.resident)) {
      const free = workers.find(({ key }) => !this.leads.has(key)) ?? workers[0];
      const lead = this.leads.get(this.resident)!;
      this.leads.delete(this.resident);
      this.leads.delete(free.key);
      this.resident = free.key;
      this.leads.set(free.key, lead);
    }
    for (const worker of workers) {
      let lead = this.leads.get(worker.key);
      if (!lead) {
        const actor = new Actor(this.home.look, plan.door, 0.96, this.leads.size * 3 + 1);
        lead = { actor, act: "", next: null, leaving: false };
        this.leads.set(worker.key, lead);
        if (!first) this.door = 1.4;
      }
      if (lead.leaving) {
        lead.leaving = false;
        lead.actor.shown = 1;
      }
      if (lead.act !== `${worker.doing}:${worker.step}`) lead.next = worker;
      if (first) {
        this.cast(lead, worker);
        this.settle(lead.actor);
      }
    }
    for (const [key, lead] of this.leads) {
      if (key === this.resident || workers.some((worker) => worker.key === key) || lead.leaving) continue;
      lead.leaving = true;
      lead.next = null;
      lead.actor.play(this.leave(lead.actor));
    }
    const lead = this.leads.get(this.resident)!;
    if (workers.length === 0) {
      const attention = Boolean(this.state?.attention);
      const act = attention ? "listen" : `rest:${rest}`;
      if (lead.act !== act) {
        const worked = !first && this.rest === "" && !attention;
        lead.next = null;
        lead.act = act;
        this.rest = rest;
        lead.actor.play(attention ? this.listen(lead.actor) : this.relax(lead.actor, rest, worked));
        if (first) this.settle(lead.actor);
      }
    } else this.rest = "";
  }

  private showHelpers({ helpers }: RoomState, first: boolean) {
    for (const helper of helpers) {
      if (this.helpers.has(helper.key)) continue;
      if (helper.status !== "queued" && helper.status !== "working") continue;
      const actor = new Actor(helper.look, this.plan.door, HELPER_SIZE, this.helpers.size * 2 + 3);
      this.helpers.set(helper.key, {
        actor, seat: 0, status: "queued", act: "", next: null, table: 0, leaving: false,
        candle: { x: 0, y: -14, r: 0, goal: 0 },
      });
    }
    const seated = [...this.helpers.values()].filter((helper) => !helper.leaving);
    const seats = seatHelpers(this.plan, seated.length);
    seated.forEach((helper, index) => {
      if (Math.abs(helper.seat - seats[index]) < 1) return;
      const moved = helper.seat > 0;
      helper.seat = seats[index];
      if (moved && helper.act) helper.act = "";
      helper.next ??= { key: "", look: helper.actor.look, status: helper.status, doing: "think", step: "seat" };
    });
    let waiting = 0;
    for (const [key, helper] of this.helpers) {
      const wanted = helpers.find((item) => item.key === key);
      if (helper.leaving) continue;
      if (!wanted || wanted.status === "done" || wanted.status === "failed" || wanted.status === "cancelled") {
        helper.leaving = true;
        helper.next = null;
        helper.actor.play(this.report(helper, wanted?.status ?? "done"));
        continue;
      }
      helper.status = wanted.status;
      if (helper.act !== `${wanted.status}:${wanted.doing}:${wanted.step}`) helper.next = wanted;
      if (!helper.act && !first) {
        helper.actor.play(this.enter(waiting * 0.5));
        helper.act = "enter";
        waiting += 1;
      }
      if (first) {
        this.castHelper(helper, wanted);
        this.settle(helper.actor);
        helper.table = 1;
        helper.candle.x = helper.actor.x + ARM;
        helper.candle.r = helper.candle.goal;
      }
    }
  }

  /** Lets a script run up to where it only waits, without showing the way there. */
  private settle(actor: Actor) {
    // Whoever has just arrived still has to sit down and take something up.
    for (let time = 0, idle = 0; time < 60 && idle < 3; time += 0.05) {
      actor.update(0.05);
      idle = actor.walking ? 0 : idle + 0.05;
    }
    actor.stand(actor.x);
  }

  // ---------------------------------------------------------------- places

  /** The place at `x`, or one beside it if another chat's figure is there already. */
  private beside(actor: Actor, x: number, pacing = false) {
    const taken = [...this.leads.values()].flatMap(({ actor: other, act, leaving }) => (
      other === actor || leaving || !other.shown || (!pacing && PACING.test(act)) ? [] : [other.place]
    ));
    if (taken.every((place) => Math.abs(place - x) >= SPACE)) return x;
    let best = x;
    let least = Infinity;
    for (let place = this.plan.shelfSpot; place <= this.plan.machineSpot; place += 3) {
      const crowd = taken.reduce((sum, other) => sum + Math.max(0, SPACE - Math.abs(other - place)), 0);
      const cost = Math.abs(place - x) + crowd * 4;
      if (cost < least) [best, least] = [place, cost];
    }
    return best;
  }

  /** Where somebody paces up and down: everybody who is here has their own part of the floor. */
  private lane(actor: Actor) {
    const [from, to] = this.plan.lane;
    const present = [...this.leads.values()].filter(({ leaving }) => !leaving);
    const share = (to - from) / present.length;
    const start = from + share * present.findIndex((lead) => lead.actor === actor);
    return [start, start + share] as const;
  }

  // ---------------------------------------------------------------- scripts

  private cast(lead: Lead, worker: WorkerState) {
    const begins = lead.act === "" || lead.act.startsWith("rest:") || lead.act === "listen";
    lead.act = `${worker.doing}:${worker.step}`;
    lead.next = null;
    lead.actor.play(this.work(lead.actor, worker, begins && worker.fresh));
  }

  private *work(actor: Actor, worker: WorkerState, letter: boolean): Script {
    actor.asleep = false;
    actor.still = false;
    this.pastimeOut = false;
    yield* this.arrive(actor);
    if (letter) yield* this.receive(actor);
    if (actor.prop && actor.prop !== "brush") {
      if ((actor.prop === "scroll" || actor.prop === "book") && worker.doing === "read") yield 0.12;
      actor.prop = null;
    }
    switch (worker.doing) {
      case "read": return yield* this.read(actor);
      case "edit": return yield* this.write(actor);
      case "run": return yield* this.turn(actor, worker.age);
      case "web": return yield* this.ask(actor);
      case "team": return yield* this.lead(actor);
      case "say": return yield* this.speak(actor);
      case "plea": return yield* this.plead(actor);
      default: return yield* this.think(actor);
    }
  }

  private *receive(actor: Actor): Script {
    const spot = this.beside(actor, this.plan.windowSpot);
    this.flights.push({ from: [this.plan.window, -96], to: [spot + 22, -78], t: 0, time: 1.1, letter: true, wait: 0.15 });
    yield* actor.go(spot, HURRY);
    actor.dir = 1;
    actor.pose = "reach";
    actor.grip = () => ({ x: spot + 24, y: -76 });
    yield 0.55;
    actor.grip = null;
    actor.prop = "letter";
    actor.pose = "read";
    yield 1.3;
    actor.prop = null;
  }

  private *read(actor: Actor): Script {
    const { shelf, shelfSpot } = this.plan;
    const spot = this.beside(actor, shelfSpot);
    actor.pose = "stand";
    yield* actor.go(spot, STRIDE);
    for (;;) {
      const x = shelf + 6 + this.random() * 16;
      const y = -98 + this.random() * 44;
      actor.prop = null;
      if (spot === shelfSpot) {
        actor.dir = -1;
        actor.grip = () => ({ x, y });
        actor.pose = "reach";
      }
      yield 0.5;
      actor.prop = this.random() < 0.6 ? "scroll" : "book";
      actor.grip = null;
      actor.pose = "read";
      actor.dir = 1;
      yield 0.8;
      yield -(7 + this.random() * 6);
    }
  }

  private *write(actor: Actor): Script {
    if (actor.pose !== "write") {
      actor.pose = "stand";
      yield* actor.go(this.beside(actor, this.plan.deskSpot), STRIDE);
      actor.dir = 1;
      actor.prop = "brush";
      actor.pose = "write";
      yield 0.9;
    }
    for (;;) {
      this.sheets += 1;
      yield 0.5;
      yield -6;
    }
  }

  private *turn(actor: Actor, age: number): Script {
    const { machine, machineSpot } = this.plan;
    actor.pose = "stand";
    if (age < 40) {
      const spot = this.beside(actor, machineSpot);
      yield* actor.go(spot, STRIDE);
      actor.dir = 1;
      if (spot === machineSpot) {
        actor.pose = "crank";
        actor.grip = () => ({ x: machine + Math.cos(this.wheel) * CRANK, y: -AXLE + Math.sin(this.wheel) * CRANK });
        yield 1;
        yield -Math.max(1, 11 - age);
        actor.grip = null;
      }
      actor.pose = "watch";
      yield -Math.max(1, 24 - Math.max(0, age - 11));
    }
    // It runs on by itself; there is time to sit down, and after a while to nod off.
    yield* this.sit(actor);
    yield 0.5;
    if (age < 150) {
      yield -8;
      actor.prop = "fan";
      actor.pose = "fan";
      yield -Math.max(10, 90 - age);
      actor.prop = null;
      actor.pose = "sit";
      yield -20;
    }
    actor.asleep = true;
    actor.pose = "doze";
    yield -Infinity;
  }

  private *ask(actor: Actor): Script {
    actor.pose = "stand";
    yield* actor.go(this.beside(actor, this.plan.windowSpot), STRIDE);
    yield* this.send(actor);
    yield 0.8;
    yield -Infinity;
  }

  /** Lets a pigeon fly out through the window. */
  private *send(actor: Actor): Script {
    actor.dir = 1;
    actor.prop = "letter";
    actor.pose = "give";
    yield 0.6;
    actor.prop = null;
    this.flights.push({ from: [actor.x + 26, -72], to: [this.plan.window, -98], t: 0, time: 1, letter: true, wait: 0 });
    actor.pose = "listen";
  }

  /** Sits down on the stool, or behind the desk if somebody is on it. */
  private *sit(actor: Actor): Script {
    const { stool, deskSpot } = this.plan;
    const free = this.beside(actor, stool) === stool;
    yield* actor.go(free ? stool : this.beside(actor, deskSpot), STROLL, "behind");
    actor.dir = 1;
    actor.seat = free ? STOOL : CHAIR;
    actor.pose = "sit";
  }

  private *lead(actor: Actor): Script {
    actor.pose = "stand";
    yield* actor.go(this.beside(actor, this.plan.front), STRIDE);
    actor.dir = 1;
    actor.prop = "sheet";
    actor.pose = "give";
    yield 0.9;
    actor.prop = null;
    actor.pose = "point";
    yield -5;
    actor.pose = "watch";
    yield -9;
    yield* this.sit(actor);
    yield -6;
    actor.prop = "cup";
    actor.pose = "sip";
    yield -Infinity;
  }

  private *speak(actor: Actor): Script {
    actor.grip = null;
    actor.pose = this.random() < 0.5 ? "point" : "give";
    yield 1.1;
    yield -4;
    yield* this.think(actor);
  }

  private *plead(actor: Actor): Script {
    actor.pose = "stand";
    yield* actor.go(this.beside(actor, this.plan.front), HURRY);
    actor.dir = this.home.mirrored ? -1 : 1;
    actor.prop = "plea";
    actor.pose = "plea";
    yield -Infinity;
  }

  private *think(actor: Actor): Script {
    actor.grip = null;
    actor.pose = "chin";
    yield 0.3;
    yield -1.4;
    for (;;) {
      const [from, to] = this.lane(actor);
      const far = actor.x < (from + to) / 2 ? to : from;
      const goal = far + (actor.x - far) * this.random() * 0.45;
      yield* actor.go(this.beside(actor, goal, true), STROLL, "behind");
      const pick = this.random();
      actor.pose = pick < 0.5 ? "chin" : pick < 0.8 ? "behind" : "stand";
      yield 0.2;
      yield -(1.6 + this.random() * 2.8);
    }
  }

  private *listen(actor: Actor): Script {
    actor.asleep = false;
    actor.prop = null;
    actor.grip = null;
    actor.dir = this.home.mirrored ? -1 : 1;
    actor.pose = "listen";
    yield 0.6;
    yield -Infinity;
  }

  /** The time without work: nothing here claims to be anything but rest. */
  private *relax(actor: Actor, rest: Rest, worked: boolean): Script {
    const { plan, home } = this;
    actor.still = false;
    if (worked) {
      // The answer goes out through the window.
      actor.prop = null;
      actor.pose = "stand";
      yield* actor.go(plan.windowSpot, STRIDE);
      yield* this.send(actor);
      yield 1.1;
    }
    actor.prop = null;
    actor.asleep = false;
    if (rest === "away") {
      yield* this.leave(actor);
      this.covered = true;
      return;
    }
    yield* this.arrive(actor);
    this.covered = false;
    actor.pose = "stand";
    yield* actor.go(plan.deskSpot, STROLL, "behind");
    actor.dir = 1;
    actor.seat = CHAIR;
    if (rest === "sleep") {
      actor.asleep = true;
      actor.pose = "sleep";
      yield 1.2;
      for (;;) {
        actor.still = true;
        yield -(14 + this.random() * 18);
        actor.still = false;
        yield -2;
      }
    }
    const tea = rest === "tea";
    this.pastimeOut = !tea;
    const hobby = home.pastime === "zither" ? "play" : home.pastime === "go" ? "place" : home.pastime === "tea" ? "sip" : "tend";
    for (;;) {
      const pick = this.random();
      const pose = tea ? (pick < 0.7 ? "sip" : "sit") : pick < 0.6 ? hobby : pick < 0.8 ? "leaf" : "fan";
      actor.prop = pose === "sip" ? "cup" : pose === "leaf" ? "book" : pose === "fan" ? "fan" : pose === "place" ? "stone" : pose === "tend" && home.pastime === "bonsai" ? "can" : null;
      actor.pose = pose;
      yield 0.8;
      for (let beats = 3 + Math.floor(this.random() * 4); beats > 0; beats -= 1) {
        yield -(pose === "play" ? 5 : 2.4);
        actor.still = true;
        yield -(tea ? 2 : 6 + this.random() * 10);
        actor.still = false;
      }
    }
  }

  /** Comes back from wherever they have been. */
  private *arrive(actor: Actor): Script {
    if (actor.shown) return;
    this.door = 1.2;
    actor.shown = 1;
    actor.pose = "stand";
    yield 0.3;
  }

  private *leave(actor: Actor): Script {
    actor.prop = null;
    actor.pose = "stand";
    yield* actor.go(this.plan.door + 2, STRIDE);
    this.door = 1.2;
    actor.shown = 0;
    yield 0.4;
  }

  private *enter(delay: number): Script {
    yield delay + 0.01;
    this.door = 1.2;
    yield 0.2;
  }

  private castHelper(helper: Helper, wanted: HelperState) {
    helper.act = `${wanted.status}:${wanted.doing}:${wanted.step}`;
    helper.next = null;
    helper.candle.goal = wanted.status === "working" ? 34 : 0;
    helper.actor.play(this.help(helper, wanted));
  }

  private *help(helper: Helper, { status, doing }: HelperState): Script {
    const { actor } = helper;
    if (Math.abs(actor.x - helper.seat) > 2) {
      actor.prop = "sheet";
      actor.pose = "stand";
      yield* actor.go(helper.seat, STRIDE, "carry");
      actor.prop = null;
      actor.dir = 1;
      helper.table = 1;
    }
    if (status === "queued") {
      actor.pose = "kneel";
      yield 0.5;
      yield -Infinity;
    }
    if (doing === "read" || doing === "web") {
      actor.prop = "scroll";
      actor.pose = "kneelRead";
    } else if (doing === "edit" || doing === "say") {
      actor.prop = "brush";
      actor.pose = "kneelWrite";
    } else if (doing === "run") {
      actor.prop = null;
      actor.pose = "kneelTurn";
    } else {
      actor.prop = null;
      actor.pose = "kneelThink";
    }
    yield 0.9;
    yield -Infinity;
  }

  /** Brings the result to the one who gave the task, and goes. */
  private *report({ actor, candle }: Helper, status: HelperStatus): Script {
    candle.goal = 0;
    actor.grip = null;
    actor.pose = "stand";
    actor.prop = status === "cancelled" ? null : status === "failed" ? "slip" : "sheet";
    yield 0.6;
    const lead = this.leads.get(this.resident);
    if (lead && status !== "cancelled" && !lead.leaving && lead.actor.shown) {
      const side = actor.x < lead.actor.x ? -1 : 1;
      yield* actor.go(lead.actor.x + side * 30, STRIDE, "carry");
      actor.dir = side < 0 ? 1 : -1;
      actor.pose = "bow";
      yield 0.9;
      actor.prop = null;
    }
    yield* this.leave(actor);
  }

  // ---------------------------------------------------------------- time

  /** Returns whether the room looks any different from the last time it was drawn. */
  update(dt: number) {
    let moving = this.changed;
    this.changed = false;
    if (!this.state) return moving;

    for (const [key, lead] of this.leads) {
      if (lead.next && !lead.leaving && lead.actor.free) this.cast(lead, lead.next);
      moving = lead.actor.update(dt) || moving;
      if (lead.leaving && lead.actor.gone) this.leads.delete(key);
    }
    for (const [key, helper] of this.helpers) {
      const { actor, candle } = helper;
      if (helper.next && !helper.leaving && actor.free) this.castHelper(helper, helper.next);
      actor.update(dt);
      candle.x = actor.x + ARM;
      candle.r += (candle.goal - candle.r) * Math.min(1, dt * 5);
      if (helper.leaving) helper.table = Math.max(0, helper.table - dt * 4);
      if (helper.leaving && actor.gone) this.helpers.delete(key);
      moving = true;
    }
    for (const light of [this.lamp, this.candle]) {
      if (light.r === light.goal) continue;
      light.r += (light.goal - light.r) * (1 - Math.exp(-dt / KINDLE));
      if (Math.abs(light.goal - light.r) < 1.5) light.r = light.goal;
      moving = true;
    }
    if (this.lamp.r >= this.far) this.covered = false;
    const running = [...this.leads.values()].some(({ act, actor }) => act.startsWith("run:") && !actor.walking && actor.pose !== "stand")
      || [...this.leads.values()].some(({ act, actor }) => act.startsWith("run:") && this.spin > 0.2 && actor.pose === "stand");
    this.spin += ((running ? 3.4 : 0) - this.spin) * Math.min(1, dt * (running ? 2.4 : 1.5));
    if (this.spin > 0.02) {
      this.wheel += this.spin * dt;
      moving = true;
    }
    if (this.door > 0) {
      this.door = Math.max(0, this.door - dt);
      moving = true;
    }
    if (Math.abs(this.state.pile - this.pile) > 0.004) {
      this.pile += (this.state.pile - this.pile) * Math.min(1, dt * 2);
      moving = true;
    }
    if (this.flights.length > 0) {
      for (const flight of this.flights) {
        if (flight.wait > 0) flight.wait -= dt;
        else flight.t += dt / flight.time;
      }
      this.flights = this.flights.filter(({ t }) => t < 1);
      moving = true;
    }
    return moving;
  }

  /** Whether the room is lit by the lantern: then it is worth more frames. */
  get lit() {
    return this.lamp.goal > 0 || this.lamp.r > 0 || this.helpers.size > 0;
  }

  /** Where a remark of this person belongs, in units of the room; nowhere while they are out. */
  headOf(key: string) {
    const lead = this.leads.get(key);
    return lead?.actor.shown ? { x: this.home.mirrored ? this.plan.width - lead.actor.headX : lead.actor.headX, y: lead.actor.headY } : undefined;
  }

  // ---------------------------------------------------------------- drawing

  /** Draws the room with its floor line at y = 0 and its left wall at x = 0. */
  draw(c: CanvasRenderingContext2D, carvings: Carvings, scheme: Scheme) {
    const { width } = this.plan;
    c.save();
    if (this.home.mirrored) {
      c.translate(width, 0);
      c.scale(-1, 1);
    }
    const area = box(0, -ROOM_HEIGHT, width, ROOM_HEIGHT + FLOOR);
    c.clip(area);
    const lights = [this.lamp, this.candle, ...(this.lamp.r >= this.far ? [] : [...this.helpers.values()].map(({ candle }) => candle))].filter(({ r }) => r > 1);
    if (this.lamp.r < this.far) this.layers({ c, lit: false, fine: 1 / carvings.scale, silk: SILK, edge: scheme.edge, base: scheme.base }, carvings, scheme, []);
    if (lights.length > 0) {
      c.save();
      const reach = new Path2D();
      for (const { x, y, r } of lights) reach.addPath(ring(x, y, r));
      if (this.lamp.r < this.far) c.clip(reach);
      this.layers({ c, lit: true, fine: 1 / carvings.scale, silk: SILK, edge: INK, base: scheme.base }, carvings, scheme, lights);
      c.restore();
    }
    c.restore();
  }

  private layers(p: Press, carvings: Carvings, scheme: Scheme, lights: readonly Light[]) {
    const { c } = p;
    const { plan, home, name } = this;
    const { look } = home;
    const { width } = plan;
    const whole = [0, -ROOM_HEIGHT, width, FLOOR] as const;
    const figures = p.lit ? p : { ...p, edge: scheme.figure };

    // Most of the time the light does not change; then wall, light and furniture are a single picture.
    if (!p.lit || this.lamp.r >= this.far) {
      carvings.still(p, `${name} wall`, whole, (press) => {
        this.shine(press, lights);
        this.furnish(press, scheme);
      });
    } else {
      this.shine(p, lights);
      carvings.still(p, `${name} back`, whole, (press) => this.furnish(press, scheme));
    }
    const open = Math.round(Math.min(1, this.door > 0.3 ? (1.4 - this.door) * 4 : this.door / 0.3) * 6) / 6;
    carvings.place(p, `door ${look.trim} ${look.dye} ${this.door > 0 ? open : 0}`, [-19, -126, 19, 2], (press) => drawDoor(press, look.trim, look.dye, this.door > 0 ? open : 0), plan.door, 0);
    this.drawMachine(p, carvings);
    for (const { actor } of this.leads.values()) actor.draw(figures, carvings);
    carvings.still(p, `${name} desk`, this.reach(carvings, plan.desk - 42, -54, plan.desk + 42, 2), (press) => {
      press.c.translate(plan.desk, 0);
      drawDesk(press, look.dye, look.trim);
    });
    if (this.covered && !p.lit) {
      carvings.place(p, "covered desk", [-47, -73, 47, 2], drawCoveredDesk, plan.desk, 0);
      carvings.place(p, "covered machine", [-33, -86, 42, 2], drawCoveredMachine, plan.machine, 0);
    } else this.drawDeskTop(p, carvings);
    for (const flight of this.flights) this.drawFlight(figures, flight);
    for (const { actor, table, candle } of this.helpers.values()) {
      if (table > 0) {
        c.save();
        c.translate(candle.x - 2, 0);
        c.scale(HELPER_SIZE * 0.96, HELPER_SIZE * 0.96 * table);
        carvings.place(p, `table ${actor.look.trim}`, [-15, -19, 15, 2], (press) => drawLowTable(press, actor.look.trim), 0, 0);
        c.restore();
      }
      actor.draw(figures, carvings);
      if (table > 0 && candle.goal > 0) this.drawFlame(p, candle.x + 4, -17);
    }
    if (p.lit) this.darken(c);
    carvings.still(p, `${name} floor`, this.reach(carvings, 0, -2, width, FLOOR), (press) => drawFloor(press, width, look.dye));
    carvings.still(p, `${name} fascia`, this.reach(carvings, 0, -ROOM_HEIGHT, width, -ROOM_HEIGHT + 38), (press) => {
      press.c.translate(0, -ROOM_HEIGHT);
      drawFascia(press, width, look.dye);
    });
  }

  /** A part of the room in whole pixels, so that it is put back exactly where it was cut out. */
  private reach({ scale }: Carvings, left: number, top: number, right: number, bottom: number) {
    const x = (value: number) => Math.floor(value * scale) / scale;
    const y = (value: number) => Math.floor((value + ROOM_HEIGHT) * scale) / scale - ROOM_HEIGHT;
    return [x(left), y(top), right, bottom] as const;
  }

  /** The wall, and on it the rings of every lamp and candle. */
  private shine({ c, lit, base }: Press, lights: readonly Light[]) {
    c.fillStyle = lit ? this.rays[0] : base;
    c.fillRect(0, -ROOM_HEIGHT, this.plan.width, ROOM_HEIGHT + FLOOR);
    REACH.forEach((share, index) => {
      if (index === 0) return;
      c.fillStyle = this.rays[index];
      for (const { x, y, r } of lights) c.fill(ring(x, y, r * share));
    });
  }

  /** What stands against the wall and never moves. */
  private furnish(p: Press, scheme: Scheme) {
    const { plan, home } = this;
    const { c } = p;
    const at = (x: number, y: number, draw: () => void, size = 1) => {
      c.save();
      c.translate(x, y);
      if (size !== 1) c.scale(size, size);
      draw();
      c.restore();
    };
    at(plan.window, -95, () => drawWindow(p, home.window, scheme.sky, scheme.moon), Math.min(1, 0.84 + (plan.width - 262) / 300));
    at(plan.shelf, 0, () => drawShelf(p, home.shelf, home.seed));
    if (home.cat) at(plan.shelf + 4, -112.6, () => drawCat(p, home.seed % 2 ? "#e08a2c" : "#4a4048", 0, true));
    if (plan.picture !== null) at(plan.picture, -ROOM_HEIGHT + 26, () => drawPicture(p, home.picture));
    at(plan.stool, 0, () => drawStool(p, home.look.trim));
    at(plan.lamp.x, -ROOM_HEIGHT + 8, () => drawLantern(p, home.look.dye, LIGHTS[0][4]));
    at(plan.machine, 0, () => MACHINES[home.machine].base(p, home.look.dye));
  }

  private drawMachine(p: Press, carvings: Carvings) {
    const { machine: x } = this.plan;
    const { machine: kind, look } = this.home;
    MACHINES[kind].wheels.forEach(({ x: dx, y, r, ratio, draw }, index) => {
      carvings.place(p, `wheel ${kind} ${index} ${look.dye}`, [-r - 1, -r - 1, r + 1, r + 1], (press) => draw(press, look.dye), x + dx, y, this.wheel * ratio);
    });
    p.c.save();
    p.c.translate(x, -AXLE);
    drawCrank(p, this.wheel);
    p.c.restore();
  }

  private drawDeskTop(p: Press, carvings: Carvings) {
    const { desk, candle } = this.plan;
    const { look, pastime, seed } = this.home;
    const height = Math.round(this.pile * 12) / 12 * 27;
    if (height > 0) carvings.place(p, `pile ${seed} ${height.toFixed(1)}`, [-11, -30, 11, 1], (press) => drawPile(press, height, seed), desk - 27, -47);
    if (this.pastimeOut && this.lamp.goal === 0) {
      carvings.place(p, `pastime ${pastime} ${look.dye}`, [-27, -30, 28, 6], (press) => drawPastime(press, pastime, look.dye), desk + 13, -47);
      return;
    }
    carvings.place(p, "stand", [-12, -23, 12, 2], drawBrushStand, desk + 27, -47);
    carvings.place(p, "stone", [-7, -5, 7, 1], drawInkStone, desk + 11, -47);
    // The sheet that is being written hangs over the edge of the desk; a column for every change.
    if (this.sheets > 0 && this.lamp.goal > 0) {
      const { c } = p;
      piece(p, path(`M${desk - 8}-47.6H${desk + 7}L${desk + 7.6}-31C${desk + 3}-29.4 ${desk - 3}-32.6 ${desk - 8.4}-31Z`), "#fff3dc", { band: 0.5, gap: 0 });
      for (let index = 0; index < ((this.sheets - 1) % 5) + 1; index += 1) ink(p, path(`M${desk + 4.6 - index * 2.7}-43V${-35 - (index % 2) * 3}`), 0.8, "#4a3a36");
    }
    if (this.candle.r > 1) this.drawFlame(p, candle.x - 14, -52);
  }

  private drawFlame(p: Press, x: number, y: number) {
    piece(p, box(x - 1.3, y, 2.6, 5), "#c22a1e", { band: 0.3, gap: 0 });
    piece(p, path(`M${x} ${y - 7}C${x + 3} ${y - 3} ${x + 2} ${y} ${x} ${y}S${x - 3} ${y - 3} ${x} ${y - 7}Z`), "#fffbe9", { band: 0.4, gap: 0 });
  }

  private drawFlight(p: Press, { from, to, t, letter, wait }: Flight) {
    if (wait > 0) return;
    const { c } = p;
    const u = t * t * (3 - 2 * t);
    const x = from[0] + (to[0] - from[0]) * u;
    const y = from[1] + (to[1] - from[1]) * u - Math.sin(Math.PI * u) * 12;
    // Small in the distance beyond the window, large in the room.
    const near = to[1] > from[1] ? u : 1 - u;
    c.save();
    c.globalAlpha *= Math.min(1, near * 5 + 0.1);
    c.translate(x, y);
    const size = 0.34 + 0.62 * near;
    c.scale(to[0] < from[0] ? -size : size, size);
    drawPigeon(p, t * 5, letter);
    c.restore();
  }

  /** Less light at the ends of the room: the rings lie over everything in it. */
  private darken(c: CanvasRenderingContext2D) {
    const { lamp } = this.plan;
    const { r } = this.lamp;
    if (r < 2) return;
    c.save();
    c.globalCompositeOperation = "multiply";
    for (const [share, color] of [[REACH[1], "#f3d2a2"], [REACH[2], "#fbeacb"]] as const) {
      const outer = ring(lamp.x, lamp.y, r);
      outer.moveTo(lamp.x + r * share, lamp.y);
      outer.arc(lamp.x, lamp.y, r * share, 0, Math.PI * 2, true);
      c.fillStyle = color;
      c.fill(outer);
    }
    c.restore();
  }
}

function drawFloor(p: Press, width: number, dye: string) {
  if (p.lit) {
    p.c.fillStyle = "#4a231d";
    p.c.fillRect(0, 0, width, FLOOR);
    p.c.fillStyle = shade(dye, 0.9);
    p.c.fillRect(0, 1.6, width, 1.5);
  } else {
    p.c.fillStyle = p.base;
    p.c.fillRect(0, 0, width, FLOOR);
  }
  ink(p, path(`M0 0H${width}`), 0.8, INK);
  for (let x = 8; x < width; x += 16) dab(p, rings(x, 5, 1.4, 1), "#e9b14a");
}
