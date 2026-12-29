import { useEffect, useId, useLayoutEffect, useMemo, useReducer, useRef, useState, type CSSProperties } from "react";
import { useReducedMotion } from "motion/react";
import type { ClusterAgentTask } from "../../services/types";
import { useResolvedAppearance } from "../../theme/appearanceRuntime";
import { CLUSTER_MEMBER_STATE_LABELS, clusterCompletedText, describeClusterMember, type ClusterMember } from "../../utils/clusterTeam";
import { hostNow } from "../../utils/hostClock";
import type { ActivitySource } from "../../utils/pollActivity";
import { layOutPlate, LINE_END } from "./plate";
import { Scene } from "./scene";
import { tellStep, useAgentSteps, wordStep } from "./useAgentSteps";
import "./ClusterOrbitView.css";

type Props = {
  /** Tells what the agents are doing, if the host can. */
  client?: ActivitySource;
  members: ClusterMember[];
  tasks?: ClusterAgentTask[];
  activeAgentId: string;
  mainWorking?: boolean;
  navigationDisabled?: boolean;
  /** False while the chat is hidden, so nothing is animated out of sight. */
  visible?: boolean;
  compact?: boolean;
  onSelectAgent: (agentId: string) => void;
};

/** Taller than this, the picture scrolls. */
const MAX_HEIGHT = 340;

function duration(ms: number) {
  const seconds = Math.max(0, Math.floor(ms / 1000));
  const [hours, minutes] = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60];
  const tail = String(seconds % 60).padStart(2, "0");
  return hours > 0 ? `${hours}:${String(minutes).padStart(2, "0")}:${tail}` : `${minutes}:${tail}`;
}

/** Time a task has taken, or takes so far. */
function TaskTime({ from, to, running }: { from: string; to: string; running: boolean }) {
  const [, tick] = useReducer((count: number) => count + 1, 0);
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [running]);
  const start = Date.parse(from);
  const end = running ? hostNow() : Date.parse(to);
  return Number.isNaN(end - start) ? null : <span className="cluster-orbit-time">{duration(end - start)}</span>;
}

/** The cluster team as orbits around a black hole, the main agent. Every name has a line of its own into its orbit. */
export function ClusterOrbitView({
  client,
  members,
  tasks,
  activeAgentId,
  mainWorking = false,
  navigationDisabled = false,
  visible = true,
  compact = false,
  onSelectAgent,
}: Props) {
  const descriptionId = useId();
  const stageRef = useRef<HTMLDivElement>(null);
  const diskRef = useRef<HTMLCanvasElement>(null);
  const skyRef = useRef<HTMLCanvasElement>(null);
  const sceneRef = useRef<Scene | null>(null);
  const [width, setWidth] = useState({ outer: 0, inner: 0 });
  const still = Boolean(useReducedMotion());
  const appearance = useResolvedAppearance();
  const steps = useAgentSteps(client, visible && members.some(({ state }) => state === "running"));
  const stepOf = ({ state, task }: ClusterMember) => (state === "running" && task ? steps.get(task.id) : undefined);
  const { plate, scrolls } = useMemo(() => {
    const layOut = (available: number) => layOutPlate(members.length, available || 382, compact);
    // A scroll bar makes the picture narrower and thus lower. Whether there is one must not depend on that, or it comes and goes.
    const whole = layOut(width.outer);
    return whole.height > MAX_HEIGHT ? { plate: layOut(width.inner), scrolls: true } : { plate: whole, scrolls: false };
  }, [compact, members.length, width]);

  useLayoutEffect(() => {
    const stage = stageRef.current;
    if (!stage) return;
    const update = () => setWidth({ outer: stage.offsetWidth, inner: stage.clientWidth });
    update();
    // Another zoom or screen needs other pixels, even where the width stays the same.
    window.addEventListener("resize", update);
    const density = window.matchMedia?.(`(resolution: ${window.devicePixelRatio}dppx)`);
    density?.addEventListener("change", update);
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(update);
    observer?.observe(stage);
    return () => {
      window.removeEventListener("resize", update);
      density?.removeEventListener("change", update);
      observer?.disconnect();
    };
  }, []);

  useLayoutEffect(() => {
    const scene = new Scene(stageRef.current!, diskRef.current!, skyRef.current!);
    sceneRef.current = scene;
    return () => {
      scene.close();
      sceneRef.current = null;
    };
  }, []);

  const roster = JSON.stringify(members.map((member) => [member.agentId, member.state, member.modelTier, member.task?.id, stepOf(member)?.id]));
  // Before the change is painted: a name must not show a result that is still on its way.
  useLayoutEffect(() => {
    sceneRef.current?.play({
      plate,
      travellers: members.flatMap((member, index) => {
        const { agentId, state, modelTier, task } = member;
        return state === "running"
          ? [{ key: task?.id || agentId, agentId, track: plate.tracks[index], tier: modelTier, step: stepOf(member)?.id ?? "" }]
          : [];
      }),
      endings: new Map((tasks ?? []).flatMap(({ taskId, status }) => (
        status === "completed" || status === "failed" || status === "cancelled" ? [[taskId, status] as const] : []
      ))),
      mainWorking,
      still,
      visible: visible && width.inner > 0,
    });
    // `roster` stands for the members, their tasks and steps.
  }, [appearance, mainWorking, plate, roster, still, visible, width]);

  const select = (agentId: string) => {
    if (!navigationDisabled && agentId !== activeAgentId) onSelectAgent(agentId);
  };
  const { centre, scale } = plate;
  const reach = 5.2 * scale;
  const coreProps = {
    className: "cluster-orbit-core",
    style: { left: centre.x - reach, top: centre.y - reach, width: 2 * reach, height: 1.18 * reach },
  };
  const core = (
    <>
      <svg className="cluster-orbit-hole" style={{ left: reach - centre.x, top: reach - centre.y }} aria-hidden="true">
        <path d={plate.hole} />
        <path className="cluster-orbit-ring" d={plate.ring} />
      </svg>
      <span className="cluster-orbit-core-name">主 Agent</span>
    </>
  );

  return (
    <div
      ref={stageRef}
      role="group"
      aria-label="集群轨道视图"
      data-testid="cluster-orbit"
      className={`cluster-orbit ${compact ? "-mx-2" : "-mx-3"}`}
      style={{ maxHeight: MAX_HEIGHT, overflowY: scrolls ? "scroll" : "hidden" }}
    >
      <div className="cluster-orbit-plate" style={{ width: plate.width, height: plate.height, "--orbit-fineness": plate.fineness } as CSSProperties}>
        <canvas ref={diskRef} className="cluster-orbit-disk" aria-hidden="true" />
        {members.map((member, index) => {
          const { rowY, turnX, path, labelWidth } = plate.tracks[index];
          const { rowHeight, startX } = plate;
          const stopped = member.state === "failed" || member.state === "cancelled";
          const step = stepOf(member);
          const count = member.completedCount;
          const total = count < 2 ? "" : member.state === "completed" ? `共 ${count} 次` : clusterCompletedText(count);
          const more = [total, member.cliLabel].filter(Boolean).join(" · ");
          const tierId = `${descriptionId}${member.agentId}-tier`;
          const detailsId = `${descriptionId}${member.agentId}-details`;
          const stepId = `${descriptionId}${member.agentId}-step`;
          const trackStyle = { top: rowHeight / 2 - rowY };
          return (
            <button
              key={member.agentId}
              type="button"
              aria-label={`查看${member.name}对话`}
              aria-describedby={`${tierId} ${detailsId} ${stepId}`}
              aria-current={member.agentId === activeAgentId || undefined}
              aria-disabled={navigationDisabled || undefined}
              data-testid="cluster-orbit-agent"
              data-agent={member.agentId}
              data-state={member.state}
              data-tier={member.modelTier || undefined}
              className="cluster-orbit-agent"
              title={step ? [tellStep(step), more].filter(Boolean).join("\n") : undefined}
              style={{ top: rowY - rowHeight / 2, width: turnX, height: rowHeight, paddingLeft: startX - 4.5 }}
              onClick={() => select(member.agentId)}
            >
              <svg className="cluster-orbit-reach" style={trackStyle} aria-hidden="true">
                <path d={path} />
              </svg>
              <svg className="cluster-orbit-track" style={trackStyle} aria-hidden="true">
                <path d={path} />
                {stopped ? (
                  <>
                    <path className="cluster-orbit-cut" d={`M${turnX - 26} ${rowY}H${turnX + 4}`} />
                    <path className="cluster-orbit-stopped" d={`M${startX} ${rowY}H${turnX - 26}`} />
                    <path
                      className="cluster-orbit-stopped"
                      d={member.state === "failed"
                        ? `M${turnX - 21} ${rowY - 4}l8 8m0 -8l-8 8`
                        : `M${turnX - 25} ${rowY - 5}v10`}
                    />
                  </>
                ) : null}
                <path className="cluster-orbit-hit" d={path} />
              </svg>
              <span className="cluster-orbit-mark" />
              <span className="cluster-orbit-label" style={{ maxWidth: labelWidth - (stopped ? 12 : 0) }}>
                <span className="cluster-orbit-name">{member.name}</span>
                {member.tierLabel ? <span id={tierId} className="cluster-orbit-tier">{member.tierLabel}</span> : null}
                <span className="cluster-orbit-state" aria-hidden="true">
                  {member.state === "running" && member.task?.startedAt ? null : CLUSTER_MEMBER_STATE_LABELS[member.state]}
                  {member.task && (member.state === "running" || member.state === "completed") ? (
                    <TaskTime from={member.task.startedAt} to={member.task.completedAt} running={member.state === "running" && visible} />
                  ) : null}
                </span>
                {step ? null : <span className="cluster-orbit-more" aria-hidden="true">{more}</span>}
                <span id={detailsId} className="sr-only">{describeClusterMember(member)}</span>
              </span>
              {step ? (
                <span id={stepId} className="cluster-orbit-step" style={{ marginRight: LINE_END }} aria-hidden="true">
                  <span key={step.id}>{wordStep(step)}</span>
                </span>
              ) : null}
            </button>
          );
        })}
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
        <canvas ref={skyRef} className="cluster-orbit-sky" aria-hidden="true" />
      </div>
    </div>
  );
}
