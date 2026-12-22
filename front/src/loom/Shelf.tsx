import { useContext, useLayoutEffect, useRef, type ReactNode } from "react";
import { clothColors } from "./dyes";
import { fadeFor, SchemeContext, useDevicePixelRatio } from "./environment";
import { answerTime } from "./patterns";
import { describeAgent, type WallAgent } from "./Wall";
import { createDraft, drawSelvedge } from "./weave/draft";
import { devicePitch, renderCloth } from "./weave/renderer";

const WARPS = 20;
const PICKS = 11;

function Fold({ agent, current, onOpen }: { agent: WallAgent; current: boolean; onOpen: () => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const dpr = useDevicePixelRatio();
  const scheme = useContext(SchemeContext);
  const pitch = devicePitch(2, dpr) / dpr;
  const { bot, name, dye, busy, unread } = agent;
  const fade = busy ? 0 : fadeFor(answerTime(bot));
  useLayoutEffect(() => {
    if (!canvas.current) return;
    const draft = createDraft(WARPS, PICKS);
    drawSelvedge(draft, 5, "right");
    renderCloth(canvas.current, {
      width: WARPS * pitch, height: PICKS * pitch, dpr, pitch: 2, pieces: [{ draft, top: 0 }], ...clothColors(dye.hex, scheme), fade,
    });
  }, [dpr, dye, fade, pitch, scheme]);
  return (
    <li>
      <button
        type="button"
        className="loom-fold"
        aria-label={`${name}，${describeAgent(agent)}`}
        aria-current={current || undefined}
        data-busy={busy || undefined}
        data-unread={unread || undefined}
        onClick={onOpen}
      >
        <canvas ref={canvas} aria-hidden="true" style={{ width: WARPS * pitch, height: PICKS * pitch }} />
        <span className="loom-fold-name" aria-hidden="true">
          <b>{name}</b>
          {describeAgent(agent)}
        </span>
      </button>
    </li>
  );
}

/** The agents as folded cloth: one press to change rooms without going back to the wall. */
export function Shelf({ agents, current, wallButton, children, onOpen }: {
  agents: readonly WallAgent[];
  current: string;
  wallButton: ReactNode;
  children: ReactNode;
  onOpen: (alias: string) => void;
}) {
  return (
    <nav className="loom-shelf" aria-label="智能体">
      {wallButton}
      <ul>
        {agents.map((agent) => (
          <Fold key={agent.bot.alias} agent={agent} current={agent.bot.alias === current} onOpen={() => onOpen(agent.bot.alias)} />
        ))}
      </ul>
      {children}
    </nav>
  );
}
