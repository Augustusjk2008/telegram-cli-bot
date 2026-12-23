import { useId, useLayoutEffect, useRef, useState } from "react";
import { useReducedMotion } from "motion/react";
import { describeClusterMember, type ClusterMember } from "../utils/clusterTeam";
import "./ClusterOrbitView.css";

/** The tracks end this far outside the pane, which crops them. */
const BLEED = 8;
/** Height of the space inside the innermost track, where the main agent is. */
const CORE_SPACE = 42;
const MAX_FREE_TRACKS = 7;
/** Length of the line that a running agent draws behind itself. */
const TAIL = 64;
/** Pixels a millisecond. */
const CRUISING_SPEED = 0.052;
/** So slow a motion looks smooth at some 30 frames a second, which halves what it costs the page. */
const FRAME_MS = 28;

type Track = {
  /** Heights of the two straights. */
  top: number;
  bottom: number;
  radius: number;
  length: number;
  path: string;
};

type Runner = {
  /** Distance along the track, from its upper end. */
  position: number;
  speed: number;
  /** The way back to its place once the task has ended. */
  flight?: { from: number; to: number; startedAt: number; durationMs: number };
};

type Props = {
  members: ClusterMember[];
  capacity: number;
  activeAgentId: string;
  mainWorking?: boolean;
  navigationDisabled?: boolean;
  /** False while the chat is hidden, so nothing is animated out of sight. */
  visible?: boolean;
  compact?: boolean;
  onSelectAgent: (agentId: string) => void;
};

/**
 * One track for every place in the team: along its name, around the main agent and back below all names.
 * The free places are the innermost tracks. Further down the tracks lie closer together, so they turn as a bundle.
 */
function layOutTracks(count: number, capacity: number, width: number, inset: number, compact: boolean) {
  const free = Math.min(MAX_FREE_TRACKS, Math.max(0, capacity - count));
  // Odd, so that thin lines and the marks on them lie on whole pixels.
  const rowHeight = (count > 10 ? 17 : count > 6 ? 19 : count > 4 ? 23 : 25) + (compact ? 2 : 0);
  const spacing = count + free > 6 ? 5 : 7;
  const tops = Array.from({ length: count + free }, (_, index) => (
    index < count ? rowHeight * (index + 0.5) : rowHeight * (count - 0.5) + 15 + (index - count) * (free > 3 ? 6 : 8)
  ));
  const innermost = tops[tops.length - 1];
  const floor = innermost + CORE_SPACE + (tops.length - 1) * spacing;
  const turnX = width - inset - (floor - tops[0]) / 2;
  const tracks = tops.map((top, index): Track => {
    const bottom = floor - index * spacing;
    const radius = (bottom - top) / 2;
    return {
      top,
      bottom,
      radius,
      length: 2 * (turnX + BLEED) + Math.PI * radius,
      path: `M${-BLEED} ${top}H${turnX}A${radius} ${radius} 0 0 1 ${turnX} ${bottom}H${-BLEED}`,
    };
  });
  return { tracks, rowHeight, turnX, coreY: innermost + CORE_SPACE / 2, height: floor + 8 };
}

function pointOnTrack({ top, bottom, radius }: Track, turnX: number, position: number) {
  const turned = position - turnX - BLEED;
  if (turned <= 0) return { x: position - BLEED, y: top };
  const angle = turned / radius;
  if (angle >= Math.PI) return { x: turnX - (turned - Math.PI * radius), y: bottom };
  return { x: turnX + radius * Math.sin(angle), y: (top + bottom) / 2 - radius * Math.cos(angle) };
}

/** Faster behind the names, where it is out of sight, and a little faster around the main agent. */
function paceAt({ radius }: Track, turnX: number, position: number) {
  const angle = (position - turnX - BLEED) / radius;
  return 1
    + 2.5 * Math.min(1, Math.max(0, (170 - position) / 70))
    + (angle > 0 && angle < Math.PI ? 0.7 * Math.sin(angle) ** 2 : 0);
}

function easeInOut(progress: number) {
  return progress < 0.5 ? 4 * progress ** 3 : 1 - ((2 - 2 * progress) ** 3) / 2;
}

/** The cluster team as tracks around the main agent, which the running agents travel. */
export function ClusterOrbitView({
  members,
  capacity,
  activeAgentId,
  mainWorking = false,
  navigationDisabled = false,
  visible = true,
  compact = false,
  onSelectAgent,
}: Props) {
  const descriptionId = useId();
  const stageRef = useRef<HTMLDivElement>(null);
  const agentsRef = useRef(new Map<string, HTMLElement>());
  const runnersRef = useRef(new Map<string, Runner>());
  const openedRef = useRef(false);
  const [measuredWidth, setMeasuredWidth] = useState(0);
  const reducedMotion = useReducedMotion();
  const still = Boolean(reducedMotion);

  const width = measuredWidth || 382;
  const inset = compact ? 8 : 12;
  /** Where an agent has its place on its track. */
  const home = BLEED + inset + 4.5;
  const { tracks, rowHeight, turnX, coreY, height } = layOutTracks(members.length, capacity, width, inset, compact);
  const layout = members.map((member) => `${member.agentId} ${member.state}`).join("\n");

  useLayoutEffect(() => {
    const stage = stageRef.current;
    if (!stage) return;
    const update = () => setMeasuredWidth(stage.clientWidth);
    update();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(update);
    observer.observe(stage);
    return () => observer.disconnect();
  }, []);

  useLayoutEffect(() => {
    if (!measuredWidth) return;
    const runners = runnersRef.current;
    const opening = !openedRef.current;
    openedRef.current = true;
    const startedAt = performance.now();
    const lapOf = (track: Track) => track.length + TAIL;

    [...runners.keys()]
      .filter((agentId) => !members.some((member) => member.agentId === agentId))
      .forEach((agentId) => runners.delete(agentId));
    members.forEach(({ agentId, state }, index) => {
      const track = tracks[index];
      const runner = runners.get(agentId);
      if (state === "running") {
        if (runner) runner.flight = undefined;
        // Those already on their way when the view opens are spread over their tracks.
        else runners.set(agentId, { position: opening ? lapOf(track) * (0.3 + ((0.2 + index * 0.382) % 0.6)) : home, speed: 0 });
      } else if (!runner || runner.flight) {
        return;
      } else if (still || !visible || state === "failed" || state === "cancelled") {
        runners.delete(agentId);
      } else {
        const { position } = runner;
        // On to the end of the track and in again at its start, unless it has only just left.
        const to = position < home + 90 ? home : lapOf(track) + home;
        runner.flight = { from: position, to, startedAt, durationMs: 500 + 0.9 * Math.abs(to - position) };
      }
    });

    const place = (agentId: string, index: number, position: number | null) => {
      const agent = agentsRef.current.get(agentId);
      if (!agent) return;
      agent.toggleAttribute("data-away", position !== null);
      if (position === null) return;
      const { x, y } = pointOnTrack(tracks[index], turnX, position);
      // Set on these two alone: a variable on the agent would restyle everything in it on every frame.
      const [tail, runner] = agent.querySelectorAll<HTMLElement | SVGElement>(".cluster-orbit-tail, .cluster-orbit-runner");
      tail.style.strokeDashoffset = (TAIL - position).toFixed(2);
      runner.style.transform = `translate(${x.toFixed(2)}px, ${(y - tracks[index].top).toFixed(2)}px)`;
    };

    if (still || !visible) {
      members.forEach(({ agentId, state }, index) => {
        const runner = runners.get(agentId);
        if (runner?.flight) runners.delete(agentId);
        const resting = turnX + BLEED + tracks[index].radius * (index % 2 ? 1.9 : 1.2);
        place(agentId, index, state !== "running" || !runner ? null : still ? resting : runner.position);
      });
      return;
    }

    let frame = 0;
    let last = startedAt;
    const draw = (now: number) => {
      const flying = [...runners.values()].some((runner) => runner.flight);
      const elapsed = Math.min(64, Math.max(0, now - last));
      if (elapsed > 0 && elapsed < FRAME_MS && !flying) {
        frame = window.requestAnimationFrame(draw);
        return;
      }
      last = now;
      members.forEach(({ agentId }, index) => {
        const track = tracks[index];
        const lap = lapOf(track);
        const runner = runners.get(agentId);
        if (runner?.flight) {
          const { from, to, startedAt: departure, durationMs } = runner.flight;
          const progress = Math.min(1, (now - departure) / durationMs);
          if (progress === 1) runners.delete(agentId);
          runner.position = (from + (to - from) * easeInOut(progress)) % lap;
        } else if (runner) {
          runner.speed += (CRUISING_SPEED * paceAt(track, turnX, runner.position) - runner.speed) * (1 - Math.exp(-elapsed / 250));
          runner.position = (runner.position + runner.speed * elapsed) % lap;
        }
        place(agentId, index, runners.has(agentId) ? runner!.position : null);
      });
      // At rest nothing is scheduled, so an idle team costs nothing.
      frame = runners.size > 0 ? window.requestAnimationFrame(draw) : 0;
    };
    draw(startedAt);
    return () => window.cancelAnimationFrame(frame);
    // `layout` stands for the members, and the sizes for the tracks.
  }, [layout, height, home, measuredWidth, still, turnX, visible]);

  const select = (agentId: string) => {
    if (!navigationDisabled && agentId !== activeAgentId) onSelectAgent(agentId);
  };
  const core = (
    <>
      主 Agent
      <span className="cluster-orbit-core-disc" />
    </>
  );
  const coreProps = {
    "data-working": mainWorking || undefined,
    className: "cluster-orbit-core",
    style: { right: width - turnX - 11, top: coreY },
  };

  return (
    <div
      ref={stageRef}
      role="group"
      aria-label="集群轨道视图"
      data-testid="cluster-orbit"
      className={`cluster-orbit ${compact ? "-mx-2" : "-mx-3"}`}
    >
      <div className="cluster-orbit-tracks" style={{ height }}>
        <svg className="cluster-orbit-free" aria-hidden="true">
          {tracks.slice(members.length).map(({ path, top }) => <path key={top} d={path} />)}
        </svg>
        {activeAgentId !== "main" ? (
          <button
            type="button"
            aria-label="查看主 Agent 对话"
            aria-disabled={navigationDisabled || undefined}
            onClick={() => select("main")}
            {...coreProps}
          >
            {core}
          </button>
        ) : (
          <span role="img" aria-label={mainWorking ? "主 Agent，处理中" : "主 Agent"} {...coreProps}>{core}</span>
        )}
        {members.map((member, index) => {
          const { top, radius, path } = tracks[index];
          const stopped = member.state === "failed" || member.state === "cancelled";
          const tierId = `${descriptionId}${member.agentId}-tier`;
          const detailsId = `${descriptionId}${member.agentId}-details`;
          // Up to where the line stops, or else to where it has turned too far down to leave the name at its end.
          const labelWidth = turnX - inset - 32 + (stopped ? 0 : Math.sqrt(12 * radius));
          return (
            <button
              key={member.agentId}
              ref={(node) => {
                if (node) agentsRef.current.set(member.agentId, node);
                else agentsRef.current.delete(member.agentId);
              }}
              type="button"
              aria-label={`查看${member.name}对话`}
              aria-describedby={`${tierId} ${detailsId}`}
              aria-current={member.agentId === activeAgentId || undefined}
              aria-disabled={navigationDisabled || undefined}
              data-testid="cluster-orbit-agent"
              data-state={member.state}
              data-tier={member.modelTier || undefined}
              className="cluster-orbit-agent"
              style={{ top: top - rowHeight / 2, width: turnX, height: rowHeight, paddingLeft: inset }}
              onClick={() => select(member.agentId)}
            >
              <svg className="cluster-orbit-track" style={{ top: rowHeight / 2 - top }} aria-hidden="true">
                <path d={path} />
                {stopped ? (
                  <>
                    <path className="cluster-orbit-stopped" d={`M${-BLEED} ${top}H${turnX - 14}`} />
                    <path
                      className="cluster-orbit-stopped"
                      d={member.state === "failed"
                        ? `M${turnX - 10} ${top - 4}l8 8m0 -8l-8 8`
                        : `M${turnX - 14} ${top - 5}v10`}
                    />
                  </>
                ) : null}
                <path className="cluster-orbit-tail" d={path} strokeDasharray={`${TAIL} 9999`} />
              </svg>
              <span className="cluster-orbit-runner" />
              <span className="cluster-orbit-mark" />
              <span className="cluster-orbit-label" style={{ maxWidth: labelWidth }}>
                <span className="cluster-orbit-name">{member.name}</span>
                {member.tierLabel ? <span id={tierId} className="cluster-orbit-tier">{member.tierLabel}</span> : null}
                <span id={detailsId} className="cluster-orbit-details">{describeClusterMember(member)}</span>
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
