import { lookOf } from "../girls/cast";
import { smoothstep } from "../girls/geo";
import type { Look } from "../girls/girl";
import type { Art } from "../girls/mesh";
import { distance, penOf } from "../stage/palette";
import { roomIn, Station, type Pace } from "../stage/station";
import { Batch, type Cut } from "./batch";
import { Brush, MONO } from "./brush";
import { Card, rgb, type Canvas, type Drawing, type Finish, type Tile } from "./card";
import { Chart } from "./chart";
import { Gliding, type Glide } from "./glide";
import { Governor } from "./governor";
import { GLIDE, type Body, type Orders, type Tone } from "./orders";
import { Runs } from "./runs";

/*
 * The stage: one picture for the whole page, and one clock for everybody on it. It draws only when
 * something has moved, and no more often than the movement needs: sixty times a second for what is
 * quick, thirty for hands that type, fifteen for whoever works or makes a gesture. Whoever sits still
 * is looked at five times a second, and sleepers breathe on one slow beat that they all share. It runs
 * in a worker, so that it goes on while the page is busy, or on the page itself.
 */

const QUICK = 1000 / 60;
/** The part of the time between two pictures that has to have gone by; a faster screen has frames that nobody needs. */
const EARLY = 0.7;
const CALM = 1000 / 15;
const RESTING = CALM * 3;
const ASLEEP = CALM * 12;
/** Half a frame of an ordinary screen: one of its frames always comes this close to a beat. */
const TOLERANCE = 8.4;
/** What moves by less than this many pixels of the screen is not drawn again. */
const LEAST = 0.8;
/** Pixels to a unit below which nothing turns over a head: it is a picture in a row of text. */
const SMALL = 0.6;
/** Hair whose colour is not further than this from the ground (see `distance`) cannot be told from it. */
const LOST = 16;
/** Milliseconds a card needs from one girl to another. */
const FLIGHT = 620;
/** Steps from all of her paint to none. */
const PAINTS = 24;
/** On the way from the wall to the list everybody is quickest from now on, in milliseconds after the start. */
const QUICKEST = GLIDE * 0.15;
/** So many milliseconds may lie between an order and the glide of the words that belongs to it, and so far back the stage goes for it. */
const APART = 150;
/** So many change their pose in one picture on that way; more would hold it up. */
const TURNING = 4;
/** Milliseconds for which the first picture waits for a painting. */
const LATE = 4_000;

type Player = {
  key: string;
  look: Look;
  station: Station;
  body: Body;
  tile: Tile | null;
  /** For which size and finish her picture was made, and how far beyond a whole pixel she stood. */
  unit: number;
  finish: number;
  fx: number;
  fy: number;
  /** What she and what is beside her looked like in it. */
  self: number[];
  side: number[];
  /** How far she has moved so that what is seen of her is in the middle of her lane, in units. */
  aside: number;
  shifted: number;
  /** What she was asked last. */
  turn: string;
  due: number;
  last: number;
  /** From then on she takes her next pose at once, as soon as it is her turn; until then she keeps the one she has. 0: nothing of that kind. */
  turns: number;
};
type Flight = { from: string; to: string; start: number; name: "code" | "answer" };

export type Stats = { frames: number; presses: number; who: Record<string, number>; js: number; gaps: number[]; spans: number[]; gpu: number[]; level: number; slow: boolean; worker: boolean };
export type Events = {
  /** There is a first picture with everybody in it. */
  ready: () => void;
  /** It cannot go on. */
  failed: (reason: string) => void;
};

/** Milliseconds until a card that was taken away is given up. */
const PATIENCE = 12_000;
/** The part of the texture that has to be left over when all girls have found their places, or it would be full again at once. */
const SPARE = 0.15;

const { max, min, floor, round, ceil, abs } = Math;

const numbersOf = ({ girl, x, y, unit, finish, lane, window: win, within, faded }: Body) => [
  // Her paint fades by a hair with every minute, and it is only drawn anew in steps.
  x, y, lane ? unit * roomIn(lookOf(girl), lane).size : unit, round(finish * PAINTS) / PAINTS,
  ...(win ? [win.x, win.y, win.w, win.h] : [x + 40 * unit, y - 60 * unit, 0, 0]),
  ...(within ? [within.x, within.y, within.w, within.h] : [x - 90 * unit, y - 150 * unit, 180 * unit, 170 * unit]),
  faded ? 0.28 : 1,
];

/** Neighbours do something else at rest, and two chats of one agent do not move alike. */
const seedOf = ({ key, place }: Body) => place + 2 + (key.includes("/chat/") ? Array.from(key).reduce((sum, sign) => (sum * 31 + sign.charCodeAt(0)) % 997, 7) : 0);

async function pictureAt(source: string) {
  const response = await fetch(source);
  if (!response.ok) throw new Error(`${response.status}`);
  return createImageBitmap(await response.blob(), { premultiplyAlpha: "premultiply" });
}

/** How much room all of them need. */
const crowdOf = ({ bodies }: Orders) => bodies.reduce((sum, { unit }) => sum + unit * unit, 0);

export class Stage {
  private card: Drawing | null = null;
  private runs!: Runs;
  private brush!: Brush;
  private things = new Map<string, Tile>();
  private orders: Orders | null = null;
  private readonly chart = new Chart();
  private readonly bodies = new Gliding<Body>(numbersOf, [1, 5, 9]);
  private readonly players = new Map<string, Player>();
  private readonly ground = new Batch();
  private readonly front = new Batch();
  private readonly notes = new Batch();
  private flights: Flight[] = [];
  private readonly governor = new Governor();
  private visible = true;
  private closed = false;
  private frame = 0;
  private timer: ReturnType<typeof setTimeout> | 0 = 0;
  /** The chart has to be written again; something has to be drawn again. */
  private redraw = true;
  private dirty = true;
  /** For which texture of words the chart was written. */
  private written = 0;
  /** Somebody has found no place in the texture of all girls; how much smaller they are because of that, and for how large a crowd. */
  private full = false;
  private tight = 1;
  private crowd = 0;
  private told = false;
  readonly stats: Stats = { frames: 0, presses: 0, who: {}, js: 0, gaps: [], spans: [], gpu: [], level: 0, slow: false, worker: typeof window === "undefined" };
  /** The last picture, and when the next one was asked for. */
  private last = 0;
  private asked = 0;
  /** Height of the picture in pixels of the page. */
  private high = 0;

  /** With `plain` it does without a graphics card, and nothing moves. */
  constructor(private readonly canvas: Canvas, private readonly events: Events, private readonly measured = false, private readonly plain: ((canvas: Canvas) => Drawing) | null = null) {
    canvas.addEventListener("webglcontextlost", this.onLost as EventListener);
    canvas.addEventListener("webglcontextrestored", this.onRestored as EventListener);
  }

  close() {
    this.closed = true;
    this.cancel();
    clearTimeout(this.gone);
    this.canvas.removeEventListener("webglcontextlost", this.onLost as EventListener);
    this.canvas.removeEventListener("webglcontextrestored", this.onRestored as EventListener);
  }

  // The card may be taken away at any time, for instance while the computer sleeps. Usually it comes back.
  private lost = false;
  private gone: ReturnType<typeof setTimeout> | 0 = 0;
  /** It is given up only if somebody has looked at the empty page for so long. */
  private wait() {
    clearTimeout(this.gone);
    if (this.lost && this.visible) this.gone = setTimeout(() => this.events.failed("the graphics card has not come back"), PATIENCE);
  }
  private readonly onLost = (event: Event) => {
    event.preventDefault();
    this.card = null;
    this.lost = true;
    this.cancel();
    this.wait();
  };
  private readonly onRestored = () => {
    this.lost = false;
    this.wait();
    if (this.orders) this.take(this.orders);
  };

  /** Everything that belongs to a new card. */
  private open(palette: Orders["palette"]) {
    const card = this.plain?.(this.canvas) ?? new Card(this.canvas);
    this.card = card;
    this.runs = new Runs(card);
    this.things.clear();
    for (const player of this.players.values()) {
      player.tile = null;
      this.dress(player.look);
    }
    this.brush = new Brush(this.front, this.runs, palette, (look, name, k) => this.thing(look, name, k));
    this.stats.slow = card.slow;
    if (card.slow && !this.plain) this.governor.begin();
  }

  // ------------------------------------------------------------------ what is wanted

  /** Takes the wishes of the page; whoever is already here goes on from where they are. */
  take(wanted: Orders) {
    if (this.closed) return;
    try {
      this.accept(wanted);
    } catch (error) {
      this.fail(error);
    }
  }

  /** What goes wrong while the card is taken away is no mistake, also if that happens while it is being opened. */
  private fail(error: unknown) {
    if (this.card?.lost) return;
    if (!this.card && !this.plain && (this.canvas.getContext("webgl2") as WebGL2RenderingContext | null)?.isContextLost()) {
      this.lost = true;
      this.wait();
    } else this.events.failed(error instanceof Error ? error.stack ?? error.message : String(error));
  }

  private accept(wanted: Orders) {
    const last = this.orders;
    const orders = this.plain ? { ...wanted, still: true } : wanted;
    // On its way to a worker everything becomes a new object; only other colours are a reason to paint anew.
    if (last && JSON.stringify(last.palette) === JSON.stringify(orders.palette)) orders.palette = last.palette;
    this.orders = orders;
    const { palette, still, w, h, dpr, view, lift } = orders;
    if (this.lost) return;
    if (!this.card) this.open(palette);
    if (w <= 0 || h <= 0) return;
    // Another window is not a movement on the page. If the page only becomes higher, everything goes its way.
    const other = !last || last.w !== w || last.view !== view || last.dpr !== dpr;
    if (other) this.high = 0;
    // For a frame or two the browser may show the picture in the place of the one before, and then a new height would stretch it.
    // So it does not become lower again, and that of a page which goes on below the window has some to spare.
    if (h + lift > this.high) this.high = h + lift + (h > view ? view / 4 : 0);
    if (this.tight < 1 && (other || crowdOf(orders) < this.crowd * 0.8)) this.tight = 1;
    if (last && (last.palette !== palette || last.dpr !== dpr)) this.repaint();
    this.brush.palette = palette;
    const now = performance.now();
    const jump = still || orders.dragged || other;
    this.chart.set(orders, now, jump);
    this.bodies.set(orders.bodies, now, jump, orders.lift, this.chart.paper);
    const present = new Set(orders.bodies.map(({ key }) => key));
    // Where nothing moves any more, everybody has to be where they were going.
    const halts = still && last?.still === false;
    if (halts) this.flights = [];
    for (const body of orders.bodies) this.invite(body, !last || still, now, halts, jump);
    for (const [key, player] of this.players) {
      if (present.has(key) || this.bodies.items.has(key)) continue;
      this.card?.give(player.tile);
      this.players.delete(key);
    }
    this.redraw = this.dirty = true;
    this.schedule();
  }

  /** The words of the page have set off at this moment, and whatever has been ordered since then goes with them. */
  began(since: number, at: number) {
    // A hidden page lets its words wait, and a glide from before has nothing to do with it.
    if (abs(at - since) > APART) return;
    const { timeOrigin } = performance;
    const time = max(at - timeOrigin, performance.now() - APART);
    this.chart.date(since - timeOrigin, time);
    this.bodies.date(since - timeOrigin, time);
  }

  /** Nobody sees the page: then nothing moves on it. */
  show(visible: boolean) {
    if (this.visible === visible) return;
    this.visible = visible;
    this.cancel();
    this.wait();
    const now = performance.now();
    for (const player of this.players.values()) player.last = now;
    if (visible) this.schedule();
  }

  private repaint() {
    this.runs.forget();
    this.clear();
    for (const player of this.players.values()) this.seat(player);
  }
  /** Nobody has a place in the texture any more. */
  private clear() {
    this.card?.sweep();
    this.things.clear();
    for (const player of this.players.values()) player.tile = null;
  }

  /** Gives the picture its size. If the card cannot make so large a one after all, everything on it is made for a smaller one. */
  private measure(card: Drawing) {
    for (let d = 0; d !== this.density;) {
      if (d) for (const player of this.players.values()) this.seat(player);
      d = this.density;
      card.resize(max(1, round(this.orders!.w * d)), max(1, round(this.high * d)));
      card.fine = d;
    }
  }
  /** Pixels of the picture to one of the page: fewer where the computer cannot keep up, and where the card cannot make so large a picture. */
  private get density() {
    const { w, dpr } = this.orders!;
    return min(dpr * this.governor.resolution, (this.card?.limit ?? Infinity) / max(1, w, this.high));
  }
  /** The time that everybody on the page goes by. While the host is silent nobody knows whether anything goes on. */
  private get clock() { return min(Date.now(), this.orders!.asOf || Infinity); }

  private invite(body: Body, first: boolean, now: number, halts: boolean, jump: boolean) {
    let player = this.players.get(body.key);
    const last = player?.body ?? null;
    const look = lookOf(body.girl);
    const fresh = !player || player.look !== look;
    if (!player || fresh) {
      if (player) this.card?.give(player.tile);
      player = { key: body.key, look, station: new Station(look, seedOf(body)), body, tile: null, unit: 0, finish: 0, fx: 0, fy: 0, self: [], side: [], aside: 0, shifted: 0, turn: "", due: 0, last: now, turns: 0 };
      this.players.set(body.key, player);
      this.dress(look);
      if (!last && !first && body.from && body.called) this.flights.push({ from: body.from, to: body.key, start: now, name: "code" });
    }
    player.body = body;
    const { station } = player;
    const { does, attention = "", walk = [0, 0], roof, unit } = body;
    const { told, windowed } = station;
    // Whoever sits at a desk stays there.
    station.walk = look.half ? [0, 0] : [walk[0] / unit, walk[1] / unit];
    station.roof = roof ? [(roof[0] - body.y) / unit, roof[1] / unit] : null;
    station.small = unit < SMALL;
    station.windowed = Boolean(body.window);
    station.lane = body.lane ?? Infinity;
    station.motionless = this.orders!.still;
    station.now = this.clock;
    this.seat(player);
    if (does.kind === "work") {
      if (does.turn && does.turn !== player.turn) {
        player.turn = does.turn;
        // A picture that stays has no greeting: it would never end.
        if (last && does.fresh && !this.orders!.still) station.greet(does.asked);
        else station.forget();
      }
      station.recall(does.asked);
      station.work(does.act, does.text, does.before, does.earlier);
    } else if (does.kind === "oversee") station.oversee();
    else if (does.kind === "portrait") station.portray(does.awake);
    else if (does.kind === "done") {
      if (last?.does.kind !== "done") {
        station.finish(() => does.ended, 0);
        if (last && !first && body.from && does.ended === "ok") this.flights.push({ from: body.key, to: body.from, start: now + 900, name: "answer" });
      }
    } else if (does.kind === "door") {
      station.attend(does.field, does.failed, [(does.at[0] - body.x) / unit, (does.at[1] - body.y) / unit]);
    } else {
      if (last && last.does.kind !== "idle" && last.does.kind !== "portrait") {
        const { key } = body;
        station.finish(() => { const now_ = this.players.get(key)?.body.does; return now_?.kind === "idle" ? now_.ended : ""; });
      }
      station.relax(does.rest, attention, does.ended === "bad");
    }
    // What she does now begins now, however long ago somebody at rest has been looked at.
    if (!fresh && station.told !== told) {
      player.last = now;
      // Nobody can follow twenty who stand up while they fly into the list. Each of them changes from one picture to the next: when she is quickest, and on the way back while she is smallest.
      const flies = !jump && last && last.does.kind !== does.kind && [last, body].every(({ does: { kind } }) => kind === "idle" || kind === "portrait");
      player.turns = flies ? now + (does.kind === "portrait" ? QUICKEST : 0) : 0;
    }
    // Where nothing moves, a new picture shows her as she is a little later, and only if she does something else.
    if (fresh || halts || (this.orders!.still && (windowed !== station.windowed || JSON.stringify([last?.does, last?.attention]) !== JSON.stringify([does, body.attention])))) station.settle(does.kind === "idle" ? 5 : 2.6, this.orders!.still);
    player.due = 0;
  }

  /** Until all her paintings have arrived a girl is not there yet; everything else already is. */
  private dress(look: Look) { look.pictures.forEach((art, i) => void this.fetch(art, look.pictureSources[i])); }

  /** What is on its way, once for everybody who waits for it, and what has not come so far: nobody waits for that to begin. */
  private readonly awaited = new Set<Art>();
  private readonly absent = new Set<Art>();
  /** Asks for a painting. If it does not come, it is asked for again after `wait` milliseconds. */
  private async fetch(art: Art, source: string, wait = 4_000) {
    if (!this.card || this.card.holds(art) || this.awaited.has(art)) return;
    this.awaited.add(art);
    const miss = () => {
      this.absent.add(art);
      this.dirty = true;
      this.schedule();
    };
    // It may also neither come nor fail.
    const late = setTimeout(miss, LATE);
    const image = await pictureAt(source).catch(() => null);
    clearTimeout(late);
    if (!image) {
      miss();
      setTimeout(() => {
        this.awaited.delete(art);
        if (!this.closed && [...this.players.values()].some(({ look }) => look.pictures.includes(art))) void this.fetch(art, source, min(wait * 2, 60_000));
      }, wait);
      return;
    }
    this.awaited.delete(art);
    this.absent.delete(art);
    const { card } = this;
    // If the card has gone in the meantime, the next one asks for everything it needs.
    if (this.closed || !card) { image.close(); return; }
    card.load(art, image);
    if (![...this.players.values()].some(({ look, tile }) => !tile && card.has(look))) return;
    this.dirty = true;
    this.schedule();
  }

  // ------------------------------------------------------------------ time

  private cancel() {
    if (this.frame) cancelAnimationFrame(this.frame);
    if (this.timer) clearTimeout(this.timer);
    this.frame = 0;
    this.timer = 0;
  }

  private schedule() {
    this.cancel();
    const { due } = this;
    if (!this.visible || this.closed || !this.card || !this.orders || due === Infinity) return;
    this.asked = performance.now();
    const wait = due - this.asked;
    const draw = () => { this.timer = 0; this.frame = requestAnimationFrame(this.run); };
    // Movements go with the frames of the screen; whoever waits longer than two of them does not even ask for one.
    if (wait <= 2 * QUICK) draw();
    else this.timer = setTimeout(draw, wait - TOLERANCE);
  }

  private get gliding() { return !this.chart.arrived || !this.bodies.arrived || this.flights.length > 0; }
  /** When somebody needs the next picture: with the next frame, on a beat, or never. */
  private get due() {
    if (this.dirty || this.gliding) return 0;
    let due = Infinity;
    for (const player of this.players.values()) due = min(due, player.due);
    return due;
  }

  /** Whoever is quick moves with every frame, and everybody else on the same beats, so that they share their pictures. */
  private next(now: number, player: Player, moved: boolean) {
    const { station, body } = player;
    // A pattern does not breathe, a portrait keeps still, and so does whoever stands there with bad news.
    if (station.still && (body.does.kind === "portrait" || station.grieves)) return Infinity;
    if (body.does.kind === "idle" && body.does.rest === "away" && !body.attention && station.asleep && station.time > 5) return Infinity;
    const pace: Pace = station.pace;
    if (pace === "quick") return 0;
    const ms = pace === "busy" ? this.governor.busy : station.asleep && body.does.kind === "idle" ? ASLEEP : body.does.kind !== "idle" || moved ? CALM : RESTING;
    // Everybody who waits as long does so until the same moment.
    return round((now + ms) / ms) * ms;
  }

  private readonly run = (time: number) => {
    this.frame = 0;
    const { card, orders, due: wanted } = this;
    if (!card || !orders) return;
    const started = performance.now();
    // The frames of a screen are even, and with them every movement, while the moment they get here is not. A browser that counts them from some other moment is not listened to.
    const now = abs(time - started) < 100 ? time : started;
    const early = this.last + this.governor.quick * EARLY;
    if (now < early || wanted > now + TOLERANCE) { this.schedule(); return; }
    const late = now - max(wanted, this.asked, early);
    const { clock } = this;
    try {
      if (this.dirty) this.measure(card);
      const chart = this.chart.move(now);
      const bodies = this.bodies.move(now);
      if (chart) this.redraw = true;
      let quick = chart || bodies || this.flights.length > 0;
      let changed = this.dirty || quick;
      let turning = 0;
      for (const player of this.players.values()) {
        const entry = this.bodies.items.get(player.key);
        if (!entry) { card.give(player.tile); this.players.delete(player.key); continue; }
        if (bodies) this.seat(player);
        const turns = player.turns > 0 && now >= player.turns && turning < TURNING;
        const due = player.due <= now + TOLERANCE && (turns || !player.turns);
        if (due) {
          player.station.now = clock;
          const dt = min(0.3, max(0, now - player.last) / 1000);
          player.last = now;
          if (turns) {
            turning += 1;
            player.turns = 0;
            player.station.settle(0.6);
          }
          // Quick movements need short steps, whatever the time between two pictures.
          const steps = max(1, ceil(dt * 24 - 0.25));
          if (!orders.still && dt > 0) for (let i = 0; i < steps; i += 1) player.station.update(dt / steps);
          // A clock goes on where nothing else moves, with every full second, and its window grows with the minutes.
          const { windowed, screen } = player.station;
          const counts = orders.still && windowed && screen.timed;
          if (counts) player.station.fit();
          const moved = this.look(player);
          changed = moved || changed;
          player.due = !orders.still ? this.next(now, player, moved) : counts ? now + 1010 - clock % 1000 : Infinity;
          quick = quick || player.station.pace === "quick";
        }
        if (due || bodies || !player.tile) changed = this.press(player, entry.at) || changed;
        if (this.centre(player, now)) {
          changed = true;
          player.due = 0;
        }
      }
      if (this.full) { this.pack(card); changed = true; }
      this.dirty = false;
      if (changed) this.draw(card, orders, now);
      // Before everybody is there, and has been drawn once, nothing tells how fast this computer is.
      if (this.told && changed && quick && this.governor.watch(late, performance.now() - started)) {
        this.repaint();
        this.redraw = this.dirty = true;
      }
      this.stats.level = this.governor.level;
      if (this.measured && changed) {
        if (this.last) this.stats.gaps.push(now - this.last);
        this.stats.frames += 1;
      }
      this.last = now;
      const span = performance.now() - started;
      this.stats.js += span;
      if (this.measured && changed) this.stats.spans.push(span);
    } catch (error) {
      this.fail(error);
      if (!card.lost) return;
    }
    this.schedule();
  };

  /** Tells whether something beside her looks different from before. */
  private look(player: Player) {
    const side: number[] = [];
    player.station.trace(side);
    const least = LEAST / max(0.1, player.body.unit * this.density);
    const same = side.length === player.side.length && side.every((value, i) => abs(value - player.side[i]) <= least);
    if (!same) player.side = side;
    return !same;
  }

  /** Puts her window where it is now. */
  private seat(player: Player) {
    const entry = this.bodies.items.get(player.key);
    if (!entry || !player.station.windowed) return;
    const d = this.density;
    const [x, y, unit, , wx, wy, ww, wh] = entry.at.now;
    const [, , , , , , w, h] = entry.at.goal;
    player.station.screen.place({ x: wx * d, y: wy * d, w: ww * d, h: wh * d }, { w: w * d, h: h * d }, { x: x * d, y: y * d, k: unit * d }, d, this.runs, this.orders!.palette);
    if (this.orders!.still) player.station.fit();
  }

  /** Makes a new picture of a girl if she has moved, or if she is to be of another size or finish. */
  private press(player: Player, { now: [, , wide, finish], goal: [x, y, aim] }: Glide) {
    const { card } = this;
    if (!card || !card.has(player.look)) return false;
    const { station: { actor: { girl }, turning } } = player;
    const d = this.density * this.tight;
    const size = wide * d;
    // Made for the size and the place she will have; on the way there it is only stretched. Whoever becomes smaller keeps her old picture until it is twice too large.
    let unit = aim * d;
    if (player.tile && size > unit * 1.05) unit = player.unit < size * 2 ? player.unit : size;
    const [fx, fy] = [(x + girl.x * aim) * d, y * d].map((at) => at - floor(at));
    const paint = round(finish * PAINTS) / PAINTS;
    const self: number[] = [];
    girl.trace(self);
    self.push(turning);
    const least = LEAST / max(0.1, unit);
    const same = player.tile && abs(player.unit - unit) < 0.001 && abs(player.fx - fx) + abs(player.fy - fy) < 0.02 && player.finish === paint && self.length === player.self.length && self.every((value, i) => abs(value - player.self[i]) <= least);
    if (same) return false;
    // A place that is much too large for her is of more use to others.
    if (unit < player.unit * 0.8) {
      card.give(player.tile);
      player.tile = null;
    }
    player.fx = fx;
    player.fy = fy;
    player.unit = unit;
    player.finish = paint;
    player.self = self;
    player.tile = card.press(player.tile, girl, unit, player.fx, player.fy, this.finishOf(paint, player.look, unit));
    if (!player.tile) this.full = true;
    this.stats.presses += 1;
    if (this.measured) this.stats.who[`${player.key} ${player.station.actor.pose}`] = (this.stats.who[`${player.key} ${player.station.actor.pose}`] ?? 0) + 1;
    return true;
  }

  /**
   * Hair and tails reach further to one side than to the other. Where that leads into the lane of a neighbour,
   * the middle of all that is seen of somebody has to be in the middle of their own, and not the feet.
   */
  private centre(player: Player, now: number) {
    const { aside } = player.station;
    const rest = aside - player.aside;
    if (!rest) return false;
    const dt = min(0.1, max(0, now - player.shifted) / 1000);
    player.shifted = now;
    player.aside = this.orders!.still || !this.told || abs(rest) < 0.2 ? aside : player.aside + rest * (1 - Math.exp(-dt * 9));
    return true;
  }

  /**
   * There was no place left for somebody: all places are given out anew, and if they are not enough,
   * everybody becomes a little smaller. It happens within one picture, so nobody is ever missing.
   */
  private pack(card: Drawing) {
    for (;;) {
      this.full = false;
      this.clear();
      for (const player of this.players.values()) {
        const entry = this.bodies.items.get(player.key);
        if (entry) this.press(player, entry.at);
      }
      if ((!this.full && (card.room ?? 1) >= SPARE) || this.tight < 0.3) break;
      this.tight *= 0.85;
      this.crowd = crowdOf(this.orders!);
    }
    this.full = false;
  }

  private finishOf(finish: number, look?: Look, unit = 1): Finish {
    const { palette } = this.orders!, { light, bg } = palette;
    // Whoever is as dark as the ground would be lost on it, the more so the smaller she is.
    const rim = look && distance(look.ink, bg) < LOST ? min(0.6, max(0.4, 0.7 - unit * 0.25)) : 0;
    return { finish: max(0, finish), ghost: max(0, -finish), dark: !light, rim, pen: rgb(penOf(palette, finish < 0)), paper: rgb(bg) };
  }

  private thing(look: Look, name: string, k: number): Tile | null {
    const key = `${look.id} ${name} ${round(k * 8)}`;
    let tile = this.things.get(key) ?? null;
    if (!tile && this.card?.has(look)) {
      tile = this.card.thing(null, look, { name, x: 0, y: 0, turn: 0, size: 1 }, k, 14, this.finishOf(1));
      if (tile) this.things.set(key, tile);
      else this.full = true;
    }
    return tile;
  }

  // ------------------------------------------------------------------ drawing

  private draw(card: Drawing, orders: Orders, now: number) {
    const { runs, ground, front, notes } = this;
    const { palette, w } = orders;
    const d = this.density;
    for (let attempt = 0; attempt < 2; attempt += 1) {
      // The texture of all words may have been full since, and then what was written before is gone. If it is full once
      // more with nothing in it but the words of this picture, some of them are left out: nobody gets those of somebody else.
      runs.sealed = attempt > 0;
      const { generation } = runs;
      if (this.redraw || this.written !== generation) {
        this.chart.draw(ground.clear(), runs, palette, d, round(w * d));
        this.chart.notes(notes.clear(), runs, palette, d);
        this.written = generation;
      }
      this.people(front.clear(), d, now);
      if (runs.generation === generation) break;
    }
    runs.sealed = false;
    this.redraw = false;
    const stop = this.measured ? card.timed?.((ms) => this.stats.gpu.push(ms)) : undefined;
    card.begin();
    card.draw(ground);
    card.draw(front);
    card.draw(notes);
    stop?.();
    if (!this.told && [...this.players.values()].every(({ tile, look }) => tile || look.pictures.some((art) => this.absent.has(art)))) {
      this.told = true;
      this.events.ready();
      if (!orders.still) this.warm();
    }
  }

  /** The first words in a font take long. That is done with while nobody waits for a window. */
  private warm() {
    const d = this.density;
    const voices = [13.5, 13, 12].flatMap((em) => [400, 600, 700].map((weight) => ({ font: MONO, size: round(em * d * 2) / 2, weight, color: "#000000" })));
    const next = () => {
      const voice = voices.shift();
      if (!voice || this.closed) return;
      if (!this.gliding) this.runs.learn("const { a } = 0; // +−✓✗⋯… 修改查看运行失败完成秒", voice);
      setTimeout(next, 80);
    };
    setTimeout(next, 500);
  }

  private people(batch: Batch, d: number, now: number) {
    const { brush, players, bodies } = this;
    const { bg } = this.orders!.palette;
    brush.dpr = d;
    for (const [key, { item, at: { now: [x, y, unit, paint, , , , , wx, wy, ww, wh, shade, here] } }] of bodies.items) {
      const player = players.get(key);
      if (!player) continue;
      const { station, tile } = player;
      const { girl } = station.actor;
      const k = unit * d;
      // Her picture was made for whole pixels.
      const aside = round(player.aside * k);
      brush.at(x * d - aside, y * d, k, shade * here);
      if (!item.within) station.under(brush, toneOf(item), paint);
      if (tile) {
        const ratio = k / player.unit;
        const cut: Cut = tile;
        const left = (x + girl.x * unit) * d - aside + (tile.left - player.fx) * ratio;
        const top = y * d + (tile.top - player.fy) * ratio;
        if (item.within) crop(batch, cut, left, top, tile.w * ratio, tile.h * ratio, wx * d, wy * d, ww * d, wh * d, here, 1 - shade, bg);
        else batch.tile(cut, left, top, tile.w * ratio, tile.h * ratio, here, 0, 1 - shade, bg);
      }
      if (!item.within) station.over(brush);
    }
    this.flights = this.flights.filter(({ start }) => now - start < FLIGHT);
    for (const { from, to, start, name } of this.flights) {
      const [a, b] = [bodies.items.get(from)?.at.now, bodies.items.get(to)?.at.now];
      const look = players.get(from)?.look;
      if (!a || !b || !look || now < start) continue;
      const u = smoothstep((now - start) / FLIGHT);
      const [x0, y0, x1, y1] = [a[0] + 24 * a[2], a[1] - 46 * a[2], b[0], b[1] - 46 * b[2]];
      brush.at((x0 + (x1 - x0) * u) * d, (y0 + (y1 - y0) * u - Math.sin(Math.PI * u) * 26) * d, max(a[2], b[2]) * 0.8 * d);
      brush.thing(look, name, 0, 0, 0.1 + 0.5 * Math.sin(Math.PI * u), 1);
    }
  }
}

function toneOf({ does }: Body): Tone {
  if (does.kind === "work") return does.act.doing === "plea" ? "plea" : does.act.failed ? "failed" : "work";
  return does.kind === "done" ? does.ended === "bad" ? "failed" : "answer" : "work";
}

/** The part of a picture that lies in a box. */
function crop(batch: Batch, cut: Cut, x: number, y: number, w: number, h: number, bx: number, by: number, bw: number, bh: number, alpha: number, pale: number, paper: string) {
  const [x0, y0, x1, y1] = [max(x, bx), max(y, by), min(x + w, bx + bw), min(y + h, by + bh)];
  if (x1 <= x0 || y1 <= y0) return;
  const [u, v] = [(cut.u1 - cut.u0) / w, (cut.v1 - cut.v0) / h];
  batch.tile({ u0: cut.u0 + (x0 - x) * u, v0: cut.v0 + (y0 - y) * v, u1: cut.u0 + (x1 - x) * u, v1: cut.v0 + (y1 - y) * v, w: x1 - x0, h: y1 - y0 }, x0, y0, x1 - x0, y1 - y0, alpha, 0, pale, paper);
}
