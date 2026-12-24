import { angleAt, INNER, lightAt, OUTER, see, SHADOW } from "./lens";
import { CORNER, lineRadius, orbitSpeed, RING_GAP, type Plate, type Track } from "./plate";

/** A body draws its way behind itself: as far as it came in this time, but not further than this many units of the disk. */
const EXPOSURE_MS = 2_400;
const LONGEST_TRAIL = 24;
const FALL_MS = 2_200;
/** Radians a millisecond, or nobody could follow the end of a fall. */
const FASTEST = 0.008;
/** The trail goes out so soon after its body. */
const SWALLOW_MS = 380;
/** A fall ends here, where the light goes out. Closer in, the way curls up. */
const FALL_RADIUS = 4.2;
const FADE_MS = 420;
/** Every step of its work sends a ring out from an agent. */
const PING_MS = 900;
/** The disk turns once in this time while the team works. It is heavy: it needs a while to get going, and to stop. */
const TURN_MS = 21_000;
const INERTIA_MS = 900;
const RING_MS = 2_600;
/** Time a wave takes from one line of the disk to the next. */
const WAVE_STEP_MS = 42;
const WAVE_MS = 95;
/** Enough for every screen; the disk below turns so slowly that half of it will do. */
const FRAME_MS = 12;
const DISK_FRAME_MS = 28;

const SIZES: Record<string, number> = { low: 3, high: 4.6, professional: 5.6 };
const MEDIUM = 3.8;

/** An agent at work. */
export type Traveller = {
  /** Its task; another one gets a body of its own. */
  key: string;
  agentId: string;
  track: Track;
  tier: string;
  /** The latest thing it did, empty if that is not known. */
  step: string;
};

export type Ending = "completed" | "failed" | "cancelled";

export type Programme = {
  plate: Plate;
  travellers: Traveller[];
  /** The tasks that are over. One that is neither here nor under way belongs to another conversation, or the list is not up to date. */
  endings: ReadonlyMap<string, Ending>;
  mainWorking: boolean;
  /** Without movement: one picture for every state. */
  still: boolean;
  visible: boolean;
};

type Spot = { x: number; y: number; size: number };
type Flight = Traveller & {
  /** When it leaves its name, or `null` if it was under way before anybody looked. */
  launchedAt: number | null;
  /** It is at `angle` of its orbit at this time. */
  since: number;
  angle: number;
  /** Only a result falls into the main agent. */
  end?: { at: number; how: Ending; fall: { radius: number; angle: number }[]; landed?: boolean };
  pingedAt: number;
  strength: number;
};

type Line = {
  x: Float32Array;
  y: Float32Array;
  /** Across the line, one long. */
  acrossX: Float32Array;
  acrossY: Float32Array;
  weight: Float32Array;
  /** Distance to the next line. */
  room: Float32Array;
  lag: number;
};

const SAMPLES = 168;
const SIN = new Float32Array(SAMPLES + 1);
const COS = new Float32Array(SAMPLES + 1);
for (let i = 0; i <= SAMPLES; i += 1) {
  SIN[i] = Math.sin(2 * angleAt(i / SAMPLES));
  COS[i] = Math.cos(2 * angleAt(i / SAMPLES));
}

const disks = new Map<number, Line[]>();

/** The lines of the disk, for every size of the picture. */
function diskLines(count: number) {
  const known = disks.get(count);
  if (known) return known;
  const lines = Array.from({ length: count }, (_, index): Line => {
    const radius = lineRadius(index, count);
    const next = radius + lineRadius(1, count) - lineRadius(0, count);
    const [x, y, acrossX, acrossY, weight, room] = Array.from({ length: 6 }, () => new Float32Array(SAMPLES + 1));
    for (let i = 0; i <= SAMPLES; i += 1) {
      const angle = angleAt(i / SAMPLES);
      const spot = see(radius, angle);
      const before = see(radius, angle - 0.004);
      const after = see(radius, angle + 0.004);
      const length = Math.hypot(after.x - before.x, after.y - before.y);
      x[i] = spot.x;
      y[i] = spot.y;
      acrossX[i] = (before.y - after.y) / length;
      acrossY[i] = (after.x - before.x) / length;
      weight[i] = 1.6 * lightAt(radius, spot.x);
      const beyond = see(next, angle);
      room[i] = Math.abs((beyond.x - spot.x) * acrossX[i] + (beyond.y - spot.y) * acrossY[i]);
    }
    // Further out the pattern lags behind, which winds it into two arms.
    return { x, y, acrossX, acrossY, weight, room, lag: 8 * Math.log(radius) };
  });
  disks.set(count, lines);
  return lines;
}

const clamp = (value: number) => Math.min(1, Math.max(0, value));

/** Draws the bodies, the turning disk and the light around the hole. Names, orbits and the hole itself are part of the page. */
export class Scene {
  private programme: Programme | null = null;
  private readonly flights = new Map<string, Flight>();
  private readonly over = new Set<string>();
  /** Results that have just reached the main agent. */
  private arrivals: number[] = [];
  private request = 0;
  private last = 0;
  private diskDrawnAt = -Infinity;
  private speed = 0;
  private turned = 0.6;
  private colors = { ink: "", accent: "", light: "", paper: "", good: "", bad: "" };

  constructor(
    private readonly stage: HTMLElement,
    private readonly disk: HTMLCanvasElement,
    private readonly sky: HTMLCanvasElement,
  ) {}

  close() {
    window.cancelAnimationFrame(this.request);
  }

  /** Something has changed: the team, the size, the theme. */
  play(programme: Programme) {
    const now = performance.now();
    const opening = this.programme === null;
    const { plate, travellers, endings, still, visible } = programme;
    this.programme = programme;
    const style = getComputedStyle(this.sky);
    this.colors = {
      ink: style.color,
      accent: style.borderTopColor,
      light: standingOut(style.borderTopColor, style.borderRightColor, style.textDecorationColor),
      paper: style.borderBottomColor,
      good: style.borderLeftColor,
      bad: style.outlineColor,
    };
    const quiet = still || !visible;
    for (const key of endings.keys()) this.over.add(key);
    for (const [key, flight] of this.flights) {
      if (travellers.some((traveller) => traveller.key === key)) continue;
      const how = endings.get(key);
      if (quiet || (!how && flight.end?.fall.length)) {
        this.flights.delete(key);
        this.mark(flight.agentId, null);
      } else {
        this.end(flight, how ?? "cancelled", now);
      }
    }
    travellers.forEach((traveller, index) => {
      const flight = this.flights.get(traveller.key);
      // After a message has been sent the list is old for a moment. No task runs twice.
      if (this.over.has(traveller.key)) {
        if (!flight) this.mark(traveller.agentId, null);
        return;
      }
      if (flight) {
        if (flight.step && flight.step !== traveller.step && !quiet) flight.pingedAt = now;
        Object.assign(flight, traveller, { end: undefined });
        return;
      }
      const { track } = traveller;
      const launched = !opening && !quiet;
      this.flights.set(traveller.key, {
        ...traveller,
        launchedAt: launched ? now : null,
        since: launched ? now + launchTime(track, plate) : now,
        // Those already under way when the view opens are spread over their orbits.
        angle: launched ? track.joinAngle : track.joinAngle + 2 * Math.PI * (0.32 + index * 0.382),
        pingedAt: -Infinity,
        strength: 1,
      });
      this.mark(traveller.agentId, null);
    });
    this.diskDrawnAt = -Infinity;
    window.cancelAnimationFrame(this.request);
    this.request = 0;
    if (visible) this.draw(now);
  }

  private end(flight: Flight, how: Ending, now: number) {
    if (flight.end) return;
    // Only the disk leads into the hole, so a result gets there first.
    const at = how === "completed" ? Math.max(now, flight.since) : now;
    const { radius } = flight.track;
    let angle = flight.angle + orbitSpeed(radius) * (at - flight.since);
    const steps = 64;
    const fall = how === "completed" ? Array.from({ length: steps + 1 }, (_, step) => {
      const spot = { radius: radius - (radius - FALL_RADIUS) * (step / steps) ** 1.5, angle };
      angle += Math.min(FASTEST, orbitSpeed(spot.radius) * (1 + (4 * step) / steps)) * (FALL_MS / steps);
      return spot;
    }) : [];
    flight.end = { at, how, fall };
    if (fall.length > 0) this.mark(flight.agentId, "away");
  }

  private readonly frame = (now: number) => {
    this.request = 0;
    if (now - this.last < FRAME_MS) this.request = window.requestAnimationFrame(this.frame);
    else this.draw(now);
  };

  private draw(now: number) {
    const { plate, travellers, mainWorking, still } = this.programme!;
    const elapsed = Math.min(64, Math.max(0, now - this.last));
    this.last = now;
    const working = !still && (mainWorking || travellers.length > 0);
    this.speed += ((working ? (2 * Math.PI) / TURN_MS : 0) - this.speed) * (1 - Math.exp(-elapsed / INERTIA_MS));
    if (!working && this.speed < 2e-6) this.speed = 0;
    this.turned += this.speed * elapsed;

    for (const [key, flight] of this.flights) {
      if (!flight.end) continue;
      const over = now - flight.end.at;
      const landing = flight.end.fall.length > 0 ? FALL_MS : 0;
      if (landing && over >= landing && !flight.end.landed) {
        flight.end.landed = true;
        this.arrivals.push(flight.end.at + landing);
        // The same agent may have sent another one after it.
        const expected = [...this.flights.values()].some(({ agentId, end }) => agentId === flight.agentId && end?.fall.length && !end.landed);
        if (!expected) this.mark(flight.agentId, "landed");
      }
      if (over >= landing + Math.max(FADE_MS, SWALLOW_MS)) this.flights.delete(key);
    }
    this.arrivals = this.arrivals.filter((at) => now - at < WAVE_STEP_MS * plate.lines + 4 * WAVE_MS);

    if (now - this.diskDrawnAt >= DISK_FRAME_MS || still) {
      this.diskDrawnAt = now;
      this.drawDisk(now);
    }
    this.drawSky(now, elapsed);
    const moving = working || this.speed > 0 || this.flights.size > 0 || this.arrivals.length > 0;
    if (moving && !still) this.request = window.requestAnimationFrame(this.frame);
  }

  /** Its place in front of the name stays empty until the result has arrived. */
  private mark(agentId: string, flight: "away" | "landed" | null) {
    for (const agent of this.stage.querySelectorAll<HTMLElement>("[data-agent]")) {
      if (agent.dataset.agent !== agentId) continue;
      if (flight) agent.dataset.flight = flight;
      else delete agent.dataset.flight;
    }
  }

  private context(canvas: HTMLCanvasElement) {
    const { width, height } = this.programme!.plate;
    const density = window.devicePixelRatio || 1;
    // On a zoomed page it may begin between two pixels of the screen, which would blur every line.
    const { left, top } = canvas.parentElement!.getBoundingClientRect();
    const [x, y] = [left, top].map((at) => Math.round(at * density) / density - at);
    const [pixelsX, pixelsY] = [Math.ceil(width * density), Math.ceil(height * density)];
    if (canvas.width !== pixelsX || canvas.height !== pixelsY) {
      canvas.width = pixelsX;
      canvas.height = pixelsY;
    }
    Object.assign(canvas.style, { left: `${x}px`, top: `${y}px`, width: `${pixelsX / density}px`, height: `${pixelsY / density}px` });
    const context = canvas.getContext("2d");
    context?.setTransform(density, 0, 0, density, -x * density, -y * density);
    context?.clearRect(-1, -1, width + 2, height + 2);
    return context;
  }

  private drawDisk(now: number) {
    const context = this.context(this.disk);
    if (!context) return;
    const { scale, centre, lines: count, tracks } = this.programme!.plate;
    const taken = new Set(tracks.map(({ line }) => line));
    const lines = diskLines(count);
    const trace = (line: Line, extra: number) => {
      const [sin, cos] = [Math.sin(2 * this.turned - line.lag), Math.cos(2 * this.turned - line.lag)];
      const side = (i: number, sign: number) => {
        const swell = 1 + 0.55 * (SIN[i] * cos - COS[i] * sin);
        // Never so thick that lines run together.
        const width = Math.max(0.32, Math.min(2.1, line.room[i] * scale * 0.6, line.weight[i] * swell));
        const half = (sign * (width + extra)) / 2;
        return [centre.x + line.x[i] * scale + line.acrossX[i] * half, centre.y + line.y[i] * scale + line.acrossY[i] * half] as const;
      };
      context.moveTo(...side(0, 1));
      for (let i = 1; i <= SAMPLES; i += 1) context.lineTo(...side(i, 1));
      for (let i = SAMPLES; i >= 0; i -= 1) context.lineTo(...side(i, -1));
      context.closePath();
    };
    context.fillStyle = this.colors.ink;
    context.beginPath();
    lines.forEach((line, index) => { if (!taken.has(index)) trace(line, 0); });
    context.fill();
    // A result that has arrived runs through the disk as a wave.
    context.fillStyle = this.colors.good;
    for (const at of this.arrivals) {
      lines.forEach((line, index) => {
        const height = Math.exp(-(((now - at - WAVE_MS - index * WAVE_STEP_MS) / WAVE_MS) ** 2));
        if (height < 0.04) return;
        context.globalAlpha = height;
        context.beginPath();
        trace(line, 1.5 * height);
        context.fill();
      });
    }
    context.globalAlpha = 1;
  }

  private drawSky(now: number, elapsed: number) {
    const context = this.context(this.sky);
    if (!context) return;
    const { mainWorking, still } = this.programme!;
    this.drawRing(context, now, mainWorking, still);
    const pointed = this.flights.size > 0
      ? new Set([...this.stage.querySelectorAll<HTMLElement>("[data-agent]:is(:hover, :focus-visible, [aria-current])")].map((node) => node.dataset.agent))
      : null;
    for (const flight of this.flights.values()) {
      const target = !pointed?.size || pointed.has(flight.agentId) ? 1 : 0.3;
      flight.strength += (target - flight.strength) * (still ? 1 : 1 - Math.exp(-elapsed / 90));
      const color = flight.end?.how === "failed" ? this.colors.bad : this.colors.light;
      context.globalAlpha = flight.strength;
      context.fillStyle = color;
      const trail = this.trail(flight, now);
      ribbon(context, trail, (spot, share) => 1.6 * spot.size * (1 - share) ** 1.3);
      const { x, y, size } = trail[0];
      if (size > 0.05) {
        context.globalAlpha = 1;
        context.fillStyle = this.colors.paper;
        disc(context, x, y, size + 1.7 * Math.min(1, size / 3));
        context.globalAlpha = flight.strength;
        context.fillStyle = color;
        disc(context, x, y, size);
      }
      const ring = (progress: number, width: number) => {
        if (progress < 0 || progress >= 1) return;
        context.strokeStyle = color;
        context.lineWidth = width * (1 - progress);
        context.beginPath();
        context.arc(x, y, 5 + 13 * Math.sqrt(progress), 0, 2 * Math.PI);
        context.stroke();
      };
      if (!flight.end) ring((now - flight.pingedAt) / PING_MS, 1.6);
      else if (flight.end.how === "failed") ring((now - flight.end.at) / FADE_MS, 2);
    }
    context.globalAlpha = 1;
  }

  /** The light around the hole runs round it while the main agent works, and lights up when a result arrives. */
  private drawRing(context: CanvasRenderingContext2D, now: number, working: boolean, still: boolean) {
    const { scale, centre } = this.programme!.plate;
    const radius = SHADOW * scale + RING_GAP;
    // The front of the disk hides the rest.
    const [from, to] = [-Math.PI - 0.1, 0.1];
    const steps = 72;
    const arc = (width: (angle: number) => number) => ribbon(context, Array.from({ length: steps + 1 }, (_, step) => {
      const angle = from + ((to - from) * step) / steps;
      return { x: centre.x + radius * Math.cos(angle), y: centre.y + radius * Math.sin(angle), size: width(angle) };
    }), (spot) => spot.size);
    if (working) {
      const head = (2 * Math.PI * now) / RING_MS;
      context.fillStyle = this.colors.accent;
      arc((angle) => {
        const behind = (((angle - head) % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI) / (2 * Math.PI);
        return still ? 1.8 : 3 * clamp(1 - (1 - behind) / 0.72) ** 1.4 * clamp((1 - behind) * 26);
      });
    }
    context.fillStyle = this.colors.good;
    for (const at of this.arrivals) {
      const height = clamp((now - at) / 90) * Math.exp(-(now - at) / 260);
      context.globalAlpha = Math.min(1, 2 * height);
      arc(() => 4.2 * height);
    }
    context.globalAlpha = 1;
  }

  /** Where it is and where it came from, closer together where it is fast. */
  private trail(flight: Flight, now: number) {
    const landing = flight.end?.fall.length ? FALL_MS : 0;
    const gone = flight.end ? clamp((now - flight.end.at - landing) / SWALLOW_MS) : 0;
    const earliest = now - EXPOSURE_MS * (1 - gone);
    const longest = LONGEST_TRAIL * this.programme!.plate.scale * (1 - gone);
    const spots = [this.spot(flight, now)];
    let [time, step, way] = [now, 60, 0];
    while (time > earliest && way < longest) {
      const last = spots[spots.length - 1];
      let spot = this.spot(flight, Math.max(earliest, time - step));
      let distance = Math.hypot(spot.x - last.x, spot.y - last.y);
      while (distance > 5 && step > 2) {
        step /= 2;
        spot = this.spot(flight, time - step);
        distance = Math.hypot(spot.x - last.x, spot.y - last.y);
      }
      time -= step;
      way += distance;
      step = Math.min(60, step * 1.7);
      spots.push(spot);
    }
    return spots;
  }

  private onDisk(radius: number, angle: number, size: number): Spot {
    const { scale, centre } = this.programme!.plate;
    const { x, y } = see(radius, angle);
    // What comes towards us is brighter.
    return { x: centre.x + x * scale, y: centre.y + y * scale, size: size * (1 - (0.16 * x) / OUTER) };
  }

  private spot(flight: Flight, time: number): Spot {
    const { end, track } = flight;
    let size = (SIZES[flight.tier] ?? MEDIUM) * this.programme!.plate.fineness;
    if (end && time > end.at) {
      if (end.fall.length > 0) {
        const step = clamp((time - end.at) / FALL_MS) * (end.fall.length - 1);
        const [before, after] = [end.fall[Math.floor(step)], end.fall[Math.ceil(step)]];
        const share = step % 1;
        const radius = before.radius + (after.radius - before.radius) * share;
        return this.onDisk(radius, before.angle + (after.angle - before.angle) * share, size * clamp((radius - FALL_RADIUS) / (INNER - FALL_RADIUS)) ** 1.2);
      }
      size *= 1 - clamp((time - end.at) / FADE_MS);
      time = end.at;
    }
    if (flight.launchedAt === null || time >= flight.since) {
      return this.onDisk(track.radius, flight.angle + orbitSpeed(track.radius) * (time - flight.since), size);
    }
    return { ...this.onLine(track, (time - flight.launchedAt) / (flight.since - flight.launchedAt)), size };
  }

  /** On its way from the name into the orbit; it arrives as fast as it will go on. */
  private onLine(track: Track, progress: number) {
    const { startX, scale } = this.programme!.plate;
    const u = clamp(progress);
    const straight = track.turnX - CORNER - startX;
    const bend = (Math.PI / 2) * CORNER;
    const rise = track.rowY - CORNER - track.joinY;
    const length = straight + bend + rise;
    const [a, b] = [see(track.radius, track.joinAngle), see(track.radius, track.joinAngle + 0.01)];
    const arrival = Math.hypot(b.x - a.x, b.y - a.y) * 100 * scale * orbitSpeed(track.radius) * launchTime(track, this.programme!.plate);
    const way = length * (3 * u * u - 2 * u ** 3) + arrival * (u ** 3 - u * u);
    if (way <= straight) return { x: startX + Math.max(0, way), y: track.rowY };
    if (way <= straight + bend) {
      const angle = (way - straight) / CORNER;
      return { x: track.turnX - CORNER + CORNER * Math.sin(angle), y: track.rowY - CORNER + CORNER * Math.cos(angle) };
    }
    return { x: track.turnX, y: track.rowY - CORNER - (way - straight - bend) };
  }
}

/** Of two colours of the theme the one that differs more from its accent, which the orbits have. */
function standingOut(accent: string, ...colors: string[]) {
  const channels = (color: string) => (color.match(/[\d.]+/g) ?? []).slice(0, 3).map(Number);
  const from = channels(accent);
  const difference = (color: string) => Math.hypot(...channels(color).map((value, index) => value - from[index]));
  return colors.reduce((best, color) => (difference(color) > difference(best) ? color : best));
}

function launchTime(track: Track, { startX }: Plate) {
  return 620 + 1.9 * (track.turnX - startX + track.rowY - track.joinY);
}

function disc(context: CanvasRenderingContext2D, x: number, y: number, radius: number) {
  context.beginPath();
  context.arc(x, y, radius, 0, 2 * Math.PI);
  context.fill();
}

/** Fills a line whose width changes along its way; `share` is the part of the way that lies behind a spot. */
function ribbon(context: CanvasRenderingContext2D, spots: Spot[], width: (spot: Spot, share: number) => number) {
  const ways = [0];
  for (let index = 1; index < spots.length; index += 1) {
    ways.push(ways[index - 1] + Math.hypot(spots[index].x - spots[index - 1].x, spots[index].y - spots[index - 1].y));
  }
  const last = spots.length - 1;
  if (ways[last] < 0.5) return;
  const edge = spots.map((spot, index) => {
    const [before, after] = [spots[Math.max(0, index - 1)], spots[Math.min(last, index + 1)]];
    const length = Math.hypot(after.x - before.x, after.y - before.y);
    const half = length < 1e-6 ? 0 : width(spot, ways[index] / ways[last]) / 2 / length;
    return { x: (before.y - after.y) * half, y: (after.x - before.x) * half };
  });
  const side = (sign: number) => spots.map((spot, index) => ({ x: spot.x + sign * edge[index].x, y: spot.y + sign * edge[index].y }));
  const outline = [...side(1), ...side(-1).reverse()];
  context.beginPath();
  // Near the hole the way bends sharply. Curves through the middle of each piece leave no corners.
  outline.forEach((point, index) => {
    const next = outline[Math.min(index + 1, outline.length - 1)];
    context.quadraticCurveTo(point.x, point.y, (point.x + next.x) / 2, (point.y + next.y) / 2);
  });
  context.closePath();
  context.fill();
}
