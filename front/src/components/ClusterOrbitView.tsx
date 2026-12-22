import { useId, useLayoutEffect, useRef, useState } from "react";
import { useReducedMotion } from "motion/react";
import { Bot, Check, Minus, X } from "lucide-react";
import {
  CLUSTER_MEMBER_STATE_LABELS,
  describeClusterMember,
  type ClusterMember,
  type ClusterMemberState,
} from "../utils/clusterTeam";
import "./ClusterOrbitView.css";

const TAU = Math.PI * 2;
/** One lap of a running agent around the main agent. */
const LAP_MS = 22_000;
/** So slow a motion looks smooth at some 30 frames a second, which halves what it costs the page. */
const ORBIT_FRAME_MS = 28;
/** Size of the orbit relative to the docking ring around it. */
const ORBIT_DISTANCE = 0.58;
const ORB_RADIUS = 12;
const NAME_HEIGHT = 18;

const STATE_ORDER = Object.keys(CLUSTER_MEMBER_STATE_LABELS) as ClusterMemberState[];
const STATE_ICONS: Partial<Record<ClusterMemberState, typeof Check>> = { completed: Check, failed: X, cancelled: Minus };

/** Clockwise angle from the right, and distance from the planet where 1 is the docking ring. */
type Pose = { angle: number; distance: number };

type Flight = {
  /** Names the place the agent flies to, so one whose place is unchanged is left alone. */
  destination: string;
  from: Pose;
  to: Pose;
  startedAt: number;
  durationMs: number;
  /** Rotation of the orbit at the start; whoever is in orbit has moved on with it since. */
  rotation: number;
};

type Motion = { flights: Map<string, Flight>; rotation: number; speed: number };

type Props = {
  members: ClusterMember[];
  activeAgentId: string;
  mainWorking?: boolean;
  navigationDisabled?: boolean;
  /** False while the chat is hidden, so nothing is animated out of sight. */
  visible?: boolean;
  compact?: boolean;
  onSelectAgent: (agentId: string) => void;
};

function berthAngle(index: number, count: number) {
  // Starts half a step from the front, which leaves the space below the planet free.
  const angle = Math.PI / 2 + ((index + 0.5) * TAU) / count;
  // Seen at a slant, a full ring would bunch up at its two ends.
  return angle + 0.15 * Math.sin(2 * angle);
}

function rotationSince(flight: Flight, rotation: number) {
  return flight.to.distance < 1 ? rotation - flight.rotation : 0;
}

function poseAt(flight: Flight, now: number, rotation: number): Pose {
  const progress = Math.min(1, Math.max(0, (now - flight.startedAt) / flight.durationMs));
  const eased = progress < 0.5 ? 4 * progress ** 3 : 1 - ((2 - 2 * progress) ** 3) / 2;
  return {
    angle: flight.from.angle + (flight.to.angle - flight.from.angle) * eased + rotationSince(flight, rotation),
    distance: flight.from.distance + (flight.to.distance - flight.from.distance) * eased,
  };
}

/** Sends every agent whose place changed there: running ones into evenly spaced orbit, the others to their berth. */
function planFlights(motion: Motion, members: ClusterMember[], now: number) {
  const { flights, rotation } = motion;
  const orbiting = members.filter((member) => member.state === "running");
  const spacing = TAU / Math.max(1, orbiting.length);
  // Turn the spaced-out places so that agents already in orbit move as little as possible.
  let x = 0;
  let y = 0;
  orbiting.forEach((member, lane) => {
    const flight = flights.get(member.agentId);
    if (!flight || flight.to.distance === 1) return;
    const angle = flight.to.angle + rotationSince(flight, rotation) - lane * spacing;
    x += Math.cos(angle);
    y += Math.sin(angle);
  });
  const firstLane = x || y ? Math.atan2(y, x) : berthAngle(members.indexOf(orbiting[0]), members.length);

  members.forEach((member, index) => {
    const lane = orbiting.indexOf(member);
    const destination = lane < 0 ? `berth ${index}/${members.length}` : `orbit ${lane}/${orbiting.length}`;
    const previous = flights.get(member.agentId);
    if (previous?.destination === destination) return;
    const angle = lane < 0 ? berthAngle(index, members.length) : firstLane + lane * spacing;
    // A new agent spirals out of the planet.
    const from = previous ? poseAt(previous, now, rotation) : { angle: angle - 1.4, distance: 0 };
    const forward = (((angle - from.angle) % TAU) + TAU) % TAU;
    const turn = forward > TAU * 0.6 ? forward - TAU : forward;
    flights.set(member.agentId, {
      destination,
      from,
      to: { angle: from.angle + turn, distance: lane < 0 ? 1 : ORBIT_DISTANCE },
      startedAt: now,
      durationMs: 700 + 260 * Math.abs(turn),
      rotation,
    });
  });
  const current = new Set(members.map((member) => member.agentId));
  [...flights.keys()].filter((agentId) => !current.has(agentId)).forEach((agentId) => flights.delete(agentId));
}

function trackNode(nodes: Map<string, HTMLElement>, agentId: string) {
  return (node: HTMLElement | null) => {
    if (node) nodes.set(agentId, node);
    else nodes.delete(agentId);
  };
}

/** The cluster team as a small solar system around the main agent. */
export function ClusterOrbitView({
  members,
  activeAgentId,
  mainWorking = false,
  navigationDisabled = false,
  visible = true,
  compact = false,
  onSelectAgent,
}: Props) {
  const descriptionId = useId();
  const stageRef = useRef<HTMLDivElement>(null);
  const bodiesRef = useRef(new Map<string, HTMLElement>());
  const trailsRef = useRef(new Map<string, HTMLElement>());
  const motionRef = useRef<Motion>({ flights: new Map(), rotation: 0, speed: 1 });
  const [width, setWidth] = useState(0);
  const [inspectedId, setInspectedId] = useState("");
  const reducedMotion = useReducedMotion();

  const height = compact ? 164 : 188;
  const ry = height / 2 - ORB_RADIUS - NAME_HEIGHT - 2;
  const cx = (width || 360) / 2;
  const cy = height / 2;
  const rx = Math.max(ry, Math.min(cx - 38, ry * 3.2));

  const inspected = members.find((member) => member.agentId === inspectedId);
  const pausedRef = useRef(false);
  // An agent holds still while it is pointed at, so it can be clicked.
  pausedRef.current = Boolean(inspected);
  const orbitingCount = members.filter((member) => member.state === "running").length;
  // With more agents or less room the names would cover each other; one then shows while its agent is pointed at.
  const berthsNamed = members.length <= 8;
  const orbitNamed = orbitingCount <= 5 && members.length <= 12 && rx >= 100;
  const still = Boolean(reducedMotion) || !width;
  const layout = members.map((member) => `${member.agentId} ${member.state === "running"}`).join("\n");

  useLayoutEffect(() => {
    const stage = stageRef.current;
    if (!stage) return;
    const update = () => setWidth(stage.clientWidth);
    update();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(update);
    observer.observe(stage);
    return () => observer.disconnect();
  }, []);

  useLayoutEffect(() => {
    const motion = motionRef.current;
    const startedAt = performance.now();
    planFlights(motion, members, startedAt);

    // Whoever has stopped for good is left alone until the next change.
    const settled = new Set<string>();
    /** Draws the scene at a moment, or its end state at Infinity. Returns whether anyone is still changing place. */
    const place = (now: number) => {
      let flying = false;
      motion.flights.forEach((flight, agentId) => {
        const body = bodiesRef.current.get(agentId);
        const orb = body?.firstElementChild as HTMLElement | null | undefined;
        const trail = trailsRef.current.get(agentId);
        if (!body || !orb || !trail || settled.has(agentId)) return;
        const { angle, distance } = poseAt(flight, now, motion.rotation);
        const depth = Math.sin(angle) * distance;
        const x = cx + Math.cos(angle) * rx * distance;
        const y = cy + depth * ry;
        body.style.transform = `translate3d(${x.toFixed(2)}px, ${y.toFixed(2)}px, 0) translateX(-50%)`;
        orb.style.transform = `scale(${(1 + 0.12 * depth).toFixed(3)})`;
        trail.style.transform = `rotate(${angle.toFixed(4)}rad) scale(${(distance / ORBIT_DISTANCE).toFixed(3)})`;
        trail.style.opacity = Math.max(0, (1 - distance) / (1 - ORBIT_DISTANCE)).toFixed(3);
        // Painted from far to near around the planet (2), which also covers those just leaving it.
        const near = depth >= 0 && distance >= 0.35;
        const outside = distance > (1 + ORBIT_DISTANCE) / 2;
        const layer = near ? (outside ? "4" : "3") : (outside ? "0" : "1");
        if (body.style.getPropertyValue("--orbit-layer") !== layer) body.style.setProperty("--orbit-layer", layer);

        const docked = flight.to.distance === 1;
        const arrived = now >= flight.startedAt + flight.durationMs;
        flying ||= !arrived;
        const stopped = arrived && (docked || now === Infinity);
        if (stopped) settled.add(agentId);
        body.toggleAttribute("data-moving", !stopped);
        trail.toggleAttribute("data-moving", !stopped);
        // A name at a far berth goes above its agent, out of the way of those in orbit.
        body.toggleAttribute("data-name-above", docked && Math.sin(flight.to.angle) < -0.01);
        // Back from orbit, as opposed to a first arrival from the planet or a move between berths.
        body.toggleAttribute("data-returned", docked && arrived && flight.from.distance > 0 && flight.from.distance < 1);
      });
      return flying;
    };

    if (still || !visible) {
      place(Infinity);
      return;
    }
    let frame = 0;
    let last = startedAt;
    let flying = true;
    const draw = (now: number) => {
      if (!flying && now - last < ORBIT_FRAME_MS) {
        frame = window.requestAnimationFrame(draw);
        return;
      }
      const elapsed = Math.min(64, Math.max(0, now - last));
      last = now;
      motion.speed += ((pausedRef.current ? 0 : 1) - motion.speed) * (1 - Math.exp(-elapsed / 180));
      motion.rotation += (TAU * motion.speed * elapsed) / LAP_MS;
      flying = place(now);
      // At rest nothing is scheduled, so an idle team costs nothing.
      frame = flying || orbitingCount > 0 ? window.requestAnimationFrame(draw) : 0;
    };
    draw(startedAt);
    return () => window.cancelAnimationFrame(frame);
    // `layout` stands for the members: only their order and who is running move anything.
  }, [cx, cy, layout, orbitingCount, rx, ry, still, visible]);

  const select = (agentId: string) => {
    if (!navigationDisabled && agentId !== activeAgentId) onSelectAgent(agentId);
  };
  const viewingChild = activeAgentId !== "main";
  const planet = <Bot className="h-5 w-5" aria-hidden="true" />;

  return (
    <>
      <div
        ref={stageRef}
        role="group"
        aria-label="集群轨道视图"
        data-testid="cluster-orbit"
        className="cluster-orbit"
        style={{ height }}
      >
        <svg className="cluster-orbit-rings" aria-hidden="true">
          <ellipse className="cluster-orbit-ring cluster-orbit-ring--dock" cx={cx} cy={cy} rx={rx} ry={ry} />
          <ellipse
            className="cluster-orbit-ring"
            data-live={orbitingCount > 0 || undefined}
            cx={cx}
            cy={cy}
            rx={rx * ORBIT_DISTANCE}
            ry={ry * ORBIT_DISTANCE}
          />
          {members.map((member, index) => {
            const angle = berthAngle(index, members.length);
            return (
              <circle
                key={member.agentId}
                className="cluster-orbit-berth"
                cx={cx + Math.cos(angle) * rx}
                cy={cy + Math.sin(angle) * ry}
                r={2.5}
              />
            );
          })}
        </svg>
        <div
          aria-hidden="true"
          className="cluster-orbit-plane"
          style={{ left: cx, top: cy, width: 2 * rx * ORBIT_DISTANCE, transform: `translate(-50%, -50%) scaleY(${ry / rx})` }}
        >
          {members.map((member) => (
            <span key={member.agentId} ref={trackNode(trailsRef.current, member.agentId)} className="cluster-orbit-trail" />
          ))}
        </div>
        {viewingChild ? (
          <button
            type="button"
            aria-label="查看主 Agent 对话"
            title="主 Agent"
            aria-disabled={navigationDisabled || undefined}
            onClick={() => select("main")}
            className="cluster-orbit-planet"
            style={{ left: cx, top: cy }}
          >
            {planet}
          </button>
        ) : (
          <span
            role="img"
            aria-label={mainWorking ? "主 Agent，处理中" : "主 Agent"}
            data-working={mainWorking || undefined}
            className="cluster-orbit-planet"
            style={{ left: cx, top: cy }}
          >
            {planet}
          </span>
        )}
        {members.map((member) => {
          const current = member.agentId === activeAgentId;
          const StateIcon = STATE_ICONS[member.state];
          const named = member.state === "running" ? orbitNamed : berthsNamed;
          return (
            <button
              key={member.agentId}
              ref={trackNode(bodiesRef.current, member.agentId)}
              type="button"
              aria-label={`查看${member.name}对话`}
              aria-describedby={`${descriptionId}${member.agentId}`}
              aria-current={current || undefined}
              aria-disabled={navigationDisabled || undefined}
              data-testid="cluster-orbit-agent"
              data-state={member.state}
              data-named={named || current || undefined}
              className="cluster-orbit-body"
              onClick={() => select(member.agentId)}
              onPointerEnter={() => setInspectedId(member.agentId)}
              onPointerLeave={() => setInspectedId("")}
              onFocus={(event) => {
                if (event.currentTarget.matches(":focus-visible")) setInspectedId(member.agentId);
              }}
              onBlur={() => setInspectedId("")}
            >
              <span className="cluster-orbit-orb" aria-hidden="true">
                {Array.from(member.name.trim())[0]?.toUpperCase()}
                {StateIcon ? <StateIcon className="cluster-orbit-badge" strokeWidth={4} /> : null}
              </span>
              <span className="cluster-orbit-name">{member.name}</span>
              <span id={`${descriptionId}${member.agentId}`} className="sr-only">{describeClusterMember(member)}</span>
            </button>
          );
        })}
      </div>
      <div className="cluster-orbit-caption">
        {/* Stays in place under the details, so pointing at an agent never moves the scene. */}
        <p className="cluster-orbit-counts" data-covered={Boolean(inspected) || undefined}>
          {STATE_ORDER.map((state) => {
            const count = members.filter((member) => member.state === state).length;
            return count > 0 ? (
              <span key={state} data-state={state}>{`${CLUSTER_MEMBER_STATE_LABELS[state]} ${count}`}</span>
            ) : null;
          })}
        </p>
        {inspected ? <p className="truncate">{`${inspected.name} · ${describeClusterMember(inspected)}`}</p> : null}
      </div>
    </>
  );
}
