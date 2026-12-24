import { lookOf, printProp, type GirlId } from "../girls/cast";
import { clamp, lerp, smoothstep, type P } from "../girls/geo";
import type { Act } from "./act";
import type { Palette } from "./palette";
import { SANS, write } from "./shapes";
import { ease, HEIGHT, Station, type Attention, type Ended, type Rest } from "./station";

/*
 * One terminal pane: the agent at work, and beside her a smaller pane for every other chat of hers and
 * for every helper. As in a terminal the pane splits when there is more to show.
 */

export { HEIGHT };
export type { Attention, Ended, Rest };

/** Units below the floor, for the edge of the stickers. */
export const FLOOR = 2.6;

export type WorkerState = Act & {
  /** The chat she works in. */
  key: string;
  title: string;
  girl: GirlId;
  /** The message has only just come in; what it says, if the page knows. */
  fresh: boolean;
  asked: string;
};

export type HelperStatus = "queued" | "working" | "done" | "failed" | "cancelled";
export type HelperState = Act & { key: string; name: string; tier: string; girl: GirlId; place: number; status: HelperStatus };

export type RoomState = {
  /** The girl of the agent's CLI. */
  girl: GirlId;
  workers: readonly WorkerState[];
  helpers: readonly HelperState[];
  rest: Rest;
  /** How the turn went that has just ended. */
  ended: Ended;
  attention: Attention;
};

type Rect = { x: number; y: number; w: number; h: number };
type Box = {
  key: string;
  station: Station;
  name: string;
  tier: string;
  /** Another chat of the agent, not a helper. */
  chat: boolean;
  tone: "work" | "wait" | "plea" | "done" | "failed";
  /** Where it is, and where it will be. */
  rect: Rect;
  goal: Rect;
  scale: number;
  open: number;
  /** Seconds until it closes; Infinity while there is work in it. */
  left: number;
  /** The result has still to be handed over. */
  brings: boolean;
};
/** A card on its way from the agent to a box, or an answer on its way back. */
type Flight = { box: Box; back: boolean; t: number };

const { min, max, ceil, floor, PI, sin } = Math;
const GAP = 4;
/** A helper is smaller than the one she works for. */
const HELPER = 0.76;
/** From the floor to over her head, and the width she takes up. */
const [TALL, WIDE] = [108, 60];

const atWork = ({ workers, helpers }: RoomState) => workers.length > 0 || helpers.some(({ status }) => status === "working" || status === "queued");

/** Width that is left to the agent beside so many others. */
function share(width: number, others: number, chats: number) {
  if (!others) return width;
  if (others === 1 && chats === 1) return width / 2;
  return width < 236 ? 72 : clamp(width * 0.4, 84, 180);
}

export class RoomScene {
  time = 0;
  private lead!: Station;
  private leadKey = "";
  private boxes: Box[] = [];
  private flights: Flight[] = [];
  private state: RoomState | null = null;
  /** 0 is dim, 1 is lit: a pane is repainted from top to bottom, as a terminal does it. */
  private glow = 0;
  private hidden = 0;
  private count = 0;

  /** `em` is the smallest size, in units, at which letters can be read; the clothes go by the `place` of the agent. */
  constructor(readonly width: number, private readonly em: number, private readonly place: number) {
    this.seed = place + 2;
  }
  private readonly seed: number;

  /** Somebody is at work here. */
  get lit() { return this.state !== null && atWork(this.state); }
  /** Work, its outcome and an answer that waits stand in full light. */
  private get bright() { return this.lit || this.lead.ending || this.state?.rest === "answer"; }
  get asleep() { return this.state?.rest === "sleep" && !this.lit && !this.state.attention; }

  /** Everybody whose picture is needed. */
  get cast(): GirlId[] { return [...new Set([this.lead?.look.id ?? "claude", ...this.boxes.map(({ station }) => station.look.id)])]; }

  // ------------------------------------------------------------------ what is wanted

  /** Tells the pane what is really going on. The first call sets the scene without any walking. */
  show(next: RoomState) {
    const last = this.state;
    this.state = next;
    const [worker] = next.workers;
    const look = lookOf(worker?.girl ?? next.girl, this.place);
    const others = [...next.workers.slice(1).map((other) => ({ ...other, chat: true })), ...next.helpers.map((helper) => ({ ...helper, chat: false }))];
    this.invite(others, !last);
    if (this.lead?.look !== look) this.lead = new Station(look, this.width, this.em, this.seed, this.lead?.actor.girl.x);
    this.arrange();
    this.direct(next, last);
    if (!last) {
      this.glow = this.bright ? 1 : 0;
      this.lead.gone = next.rest === "away" && !this.lit;
      this.lead.settle(this.lit ? 2.6 : 5);
      for (const box of this.boxes) {
        box.open = 1;
        box.rect = box.goal;
        box.station.settle(2.6);
      }
    }
  }

  private direct(next: RoomState, last: RoomState | null) {
    const { lead } = this;
    const [worker] = next.workers;
    const helped = atWork(next);
    lead.others = this.boxes.length ? () => this.newest() : null;
    if (worker) {
      if (worker.fresh && this.leadKey !== worker.key && last) lead.greet(worker.asked);
      lead.work(worker);
      this.leadKey = worker.key;
      return;
    }
    this.leadKey = "";
    if (helped) {
      lead.oversee();
      return;
    }
    if (last && atWork(last)) lead.finish(() => this.state!.ended);
    lead.relax(next.rest, next.attention);
  }

  /** The box that has come last, seen from the agent. */
  private newest(): P {
    const { goal } = this.boxes.at(-1) ?? { goal: { x: this.width, y: -60, w: 0, h: 0 } };
    return [goal.x + goal.w / 2, goal.y + goal.h / 2];
  }

  // ------------------------------------------------------------------ the others

  private invite(others: readonly ((WorkerState | HelperState) & { chat: boolean })[], first: boolean) {
    const present = new Set(others.map(({ key }) => key));
    const most = this.width < 236 ? 4 : 6;
    for (const box of this.boxes) if (!present.has(box.key) && box.left === Infinity) this.part(box, box.chat ? "done" : "wait");
    this.hidden = 0;
    for (const other of others) {
      const status = "status" in other ? other.status : "working";
      const over = status === "done" || status === "failed" || status === "cancelled";
      let box = this.boxes.find(({ key }) => key === other.key);
      if (!box) {
        // Whoever had finished before anybody looked is not sent for again.
        if (over) continue;
        if (this.boxes.filter(({ left }) => left === Infinity).length >= most) {
          this.hidden += 1;
          continue;
        }
        const helper = "tier" in other ? other : null;
        box = {
          key: other.key, name: helper?.name ?? (other as WorkerState).title, tier: helper?.tier ?? "", chat: other.chat, tone: "work",
          station: new Station(lookOf(other.girl, helper?.place ?? this.place), 100, this.em, this.seed + (this.count += 1) * 3),
          rect: { x: 0, y: 0, w: 0, h: 0 }, goal: { x: 0, y: 0, w: 0, h: 0 }, scale: 1, open: first ? 1 : 0, left: Infinity, brings: helper !== null,
        };
        this.boxes.push(box);
        if (!first && helper) this.hand(box);
      }
      if (box.left !== Infinity) continue;
      if (over) this.part(box, status === "done" ? "done" : status === "failed" ? "failed" : "wait");
      else {
        box.tone = status === "queued" ? "wait" : other.doing === "plea" ? "plea" : "work";
        if (status === "queued") box.station.relax("rest");
        else box.station.work(other);
      }
    }
  }

  /** The agent throws a card, and where it lands a pane opens. */
  private hand(box: Box) {
    box.open = -0.5;
    this.flights.push({ box, back: false, t: 0 });
  }

  private part(box: Box, tone: "done" | "failed" | "wait") {
    box.tone = tone;
    box.left = tone === "wait" ? 0 : 3.6;
    if (tone !== "wait") box.station.finish(() => tone === "done" ? "ok" : "bad", 0);
  }

  /** Splits the pane between everybody who is there. */
  private arrange() {
    const { boxes, width } = this;
    const count = boxes.length;
    const chats = boxes.filter(({ chat }) => chat).length;
    const own = share(width, count, chats);
    this.lead.reshape(own, this.em);
    if (!count) return;
    const across = count === 1 ? 1 : count <= 4 && !(width >= 236 && count === 3) ? 2 : 3;
    const down = ceil(count / across);
    const [left, top] = [own + 1, -HEIGHT + 5];
    const w = (width - left - 3 - GAP * (across - 1)) / across;
    const h = (-FLOOR - top - GAP * (down - 1)) / down;
    boxes.forEach((box, i) => {
      box.goal = { x: left + (i % across) * (w + GAP), y: top + floor(i / across) * (h + GAP), w, h };
      const label = this.label;
      box.scale = min(box.chat ? 1 : HELPER, (h - label - 1.5) / TALL, w / WIDE);
      box.station.reshape(w / box.scale, this.em / box.scale, (h - label - 3) / box.scale);
      if (!box.rect.w) box.rect = box.goal;
    });
  }
  /** Height of the line with a name on it. */
  private get label() { return this.em * 1.6; }

  // ------------------------------------------------------------------ time

  settle(seconds: number) { for (let t = 0; t < seconds; t += 1 / 20) this.update(1 / 20); }

  /** Lets time pass; tells whether anything has moved by more than `least` units since it was drawn. */
  update(dt: number, least = 0) {
    // Quick movements need short steps, whatever the time between two pictures.
    const steps = max(1, ceil(dt * 24 - 0.25));
    for (let i = 0; i < steps; i += 1) this.step(dt / steps);
    return this.moved(least);
  }

  private step(dt: number) {
    this.time += dt;
    this.lead.update(dt);
    this.glow = clamp(this.glow + (this.bright ? dt / 0.5 : -dt / 0.9));
    const pull = ease(dt, 9);
    for (const box of this.boxes) {
      const { rect, goal } = box;
      box.rect = { x: lerp(rect.x, goal.x, pull), y: lerp(rect.y, goal.y, pull), w: lerp(rect.w, goal.w, pull), h: lerp(rect.h, goal.h, pull) };
      box.left -= dt;
      if (box.left > 0) {
        box.open = min(1, box.open + dt * (box.open < 0 ? 1 : 5));
        if (box.brings && box.left < 0.9) {
          box.brings = false;
          if (box.tone === "done") this.flights.push({ box, back: true, t: 0 });
        }
      } else box.open = max(0, box.open - dt * 5);
      if (box.open > 0) box.station.update(dt);
    }
    const staying = this.boxes.filter(({ left, open }) => left > 0 || open > 0);
    if (staying.length < this.boxes.length) {
      this.boxes = staying;
      this.arrange();
      // Somebody who had to wait outside comes in now.
      if (this.hidden) this.show(this.state!);
    }
    for (const flight of this.flights) flight.t += dt / 0.55;
    this.flights = this.flights.filter(({ t }) => t < 1);
  }

  private drawn: number[] = [];
  private moved(least: number) {
    const now: number[] = [this.glow * HEIGHT];
    this.lead.trace(now);
    for (const box of this.boxes) {
      now.push(box.open * box.rect.w, box.rect.x, box.rect.y, box.rect.w, box.rect.h);
      const from = now.length;
      box.station.trace(now);
      for (let i = from; i < now.length; i += 1) now[i] *= box.scale;
    }
    if (this.flights.length) now.push(floor(this.time * 30));
    const { drawn } = this;
    if (drawn.length === now.length && now.every((value, i) => Math.abs(value - drawn[i]) <= least)) return false;
    this.drawn = now;
    return true;
  }

  get lively() {
    return this.lead.lively || this.flights.length > 0 || (this.glow > 0 && this.glow < 1) || this.boxes.some(({ open, station }) => open < 1 || station.lively);
  }

  /** The top of the head of whoever works in this chat. */
  headOf(key: string): P | null {
    if (key === this.leadKey) return this.lead.gone ? null : this.lead.head;
    const box = this.boxes.find((item) => item.key === key);
    if (!box || box.open < 1) return null;
    const [x, y] = box.station.head;
    return [box.rect.x + x * box.scale, box.rect.y + box.rect.h - 1.5 + y * box.scale];
  }

  /** The window whoever works in this chat has open, for words that should not cover it. */
  windowOf(key: string) { return key === this.leadKey ? this.lead.window : undefined; }

  // ------------------------------------------------------------------ drawing

  /** Draws the pane with its floor at y = 0; `k` is the size of a unit in device pixels. */
  draw(c: CanvasRenderingContext2D, palette: Palette, k: number) {
    const { width, glow, lead } = this;
    c.clearRect(-1, -HEIGHT - 2, width + 2, HEIGHT + FLOOR + 4);
    lead.draw(c, palette, k);
    // Dim, until the line of light has come by.
    if (glow < 1) {
      const down = -HEIGHT + (HEIGHT + FLOOR) * smoothstep(glow);
      c.save();
      c.globalCompositeOperation = "source-atop";
      c.globalAlpha = this.asleep ? 0.42 : 0.16;
      c.fillStyle = palette.bg;
      c.fillRect(0, down, width, FLOOR - down);
      c.restore();
      if (glow > 0 && this.bright) {
        c.fillStyle = palette.accent;
        c.fillRect(0, down, width, 1.2);
      }
    }
    for (const box of this.boxes) if (box.open > 0) this.drawBox(c, palette, k, box);
    if (this.hidden) write(c, `+${this.hidden}`, width - 4, -4, { size: this.em * 1.15, color: palette.muted, align: "right" });
    for (const { box: { goal }, back, t } of this.flights) {
      const u = smoothstep(back ? 1 - t : t);
      const [x, y] = lead.actor.girl.room([18, -52]);
      printProp(lead.look, c, { name: back ? "answer" : "code", x: lerp(x, goal.x + goal.w / 2, u), y: lerp(y, goal.y + goal.h / 2, u) - 12 * sin(PI * u), turn: 0.4 * sin(PI * 2 * u), size: 0.62 }, { border: 1.1, cut: palette.cut });
    }
  }

  private drawBox(c: CanvasRenderingContext2D, palette: Palette, k: number, { rect: { x, y, w, h }, open, scale, station, name, tier, tone }: Box) {
    const u = smoothstep(open);
    const line = max(0.8, 1.4 / k);
    const color = { work: palette.accent, wait: palette.border, plea: palette.warn, done: palette.green, failed: palette.red }[tone];
    c.save();
    c.beginPath();
    c.rect(x + w * (1 - u) / 2, y, w * u, h);
    c.clip();
    c.fillStyle = palette.panel;
    c.fillRect(x, y, w, h);
    c.save();
    c.translate(x + w / 2 - station.width * scale / 2, y + h - 1.5 - line);
    c.scale(scale, scale);
    station.draw(c, palette, k * scale);
    c.restore();
    // Who it is and which tier stays readable at every size, however high she jumps; without room for both the tier moves to the corner below.
    const size = this.em;
    c.font = `${size}px ${SANS}`;
    const [own, other] = [c.measureText(name).width, tier ? c.measureText(tier).width + size : 0];
    const below = own + other > w - size;
    c.fillStyle = palette.panel;
    c.fillRect(x, y, w, this.label);
    if (tier && below) c.fillRect(x + w - other, y + h - this.label, other, this.label);
    write(c, name, x + size / 2, y + size * 1.18, { size, color: palette.fg, font: SANS, most: w - size });
    if (tier) write(c, tier, x + w - size / 2, below ? y + h - size * 0.5 : y + size * 1.18, { size, color: palette.accent, font: SANS, align: "right" });
    c.strokeStyle = color;
    c.lineWidth = line;
    c.strokeRect(x + line / 2, y + line / 2, w - line, h - line);
    c.restore();
  }
}
