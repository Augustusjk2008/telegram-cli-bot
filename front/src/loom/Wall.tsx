import { useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode } from "react";
import { getBusyActivity, isBotBusy } from "../app/botActivity";
import type { BotSummary } from "../services/types";
import { botDisplayName } from "../utils/botDisplayName";
import { cliTypeLabel } from "../utils/cliType";
import { clothColors, type Dye } from "./dyes";
import { fadeFor, prefersReducedMotion, SchemeContext, timeAgo, useDevicePixelRatio } from "./environment";
import { answerTime, type BannerPattern } from "./patterns";
import { StepLegend, totalSteps } from "./Swatch";
import { weaveBanner } from "./weave/compose";
import { devicePitch, renderCloth } from "./weave/renderer";

const FRINGE = 22;
/** Cloth hidden behind the rail; a banner slides down by this much when it is pointed at. */
const SPARE = 10;
/** Height of a banner on a phone, where the wall is several rails high. */
const SHORT_BANNER = 244;
/** CSS px over which the lamp above the wall fades at night. */
const LAMP_REACH = 640;

export type BannerCut = { pitch: number; warps: number; gap: number };

/** A rail this high has room for a pattern in coarse thread. */
const HIGH_RAIL = 1000;

/** From wide to narrow; the narrow ones use finer thread. */
const CUTS: readonly { pitch: number; warps: number }[] = [
  ...[48, 45, 42, 39].map((warps) => ({ pitch: 4, warps })),
  ...[48, 44, 40, 36, 32].map((warps) => ({ pitch: 3, warps })),
  ...Array.from({ length: 17 }, (_, index) => ({ pitch: 2, warps: 44 - index })),
];

/**
 * The widest banners that all fit on the rail. When even the narrowest do not, the last one in
 * sight is cut in half by the edge of the window, so that the rail is seen to go on.
 */
export function cutBanners(
  { room, gutter, height }: { room: number; gutter: number; height: number }, count: number, threadWidth: (pitch: number) => number,
): BannerCut {
  for (const { pitch, warps } of CUTS) {
    if (pitch > 3 && height < HIGH_RAIL) continue;
    const width = warps * threadWidth(pitch);
    const gap = count > 1 ? (room - count * width) / (count - 1) : width;
    if (count * width <= room && gap >= Math.max(9, width * 0.17)) return { pitch, warps, gap: Math.min(gap, Math.max(14, width * 0.24)) };
  }
  const width = 32 * threadWidth(2);
  const sight = room + gutter - width / 2;
  const whole = Math.max(1, Math.floor(sight / (width + 11)));
  return { pitch: 2, warps: 32, gap: sight / whole - width };
}

export type WallAgent = {
  bot: BotSummary;
  name: string;
  dye: Dye;
  busy: boolean;
  unread: boolean;
  pattern?: BannerPattern;
};

export function describeAgent(agent: WallAgent) {
  if (agent.busy) return "工作中";
  if (agent.unread) return "有新回复";
  const at = answerTime(agent.bot);
  return at ? timeAgo(at) : "还没有对话";
}

/** Newest on the left; whoever is working is the newest of all. */
export function sortByRecency(bots: readonly BotSummary[]) {
  const age = (bot: BotSummary) => isBotBusy(bot) ? "~" : answerTime(bot);
  return [...bots].sort((left, right) => (
    age(right) < age(left) ? -1 : age(right) > age(left) ? 1 : left.alias.localeCompare(right.alias)
  ));
}

function hashOf(text: string) {
  return [...text].reduce((sum, char) => (sum * 33 + char.charCodeAt(0)) % 9973, 5);
}

function Banner({ agent, index, cut, maxHeight, open, moving, tabbable, onPoint }: {
  agent: WallAgent;
  index: number;
  cut: BannerCut;
  maxHeight: number;
  open: () => void;
  /** This cloth travels between the wall and its room. */
  moving: boolean;
  tabbable: boolean;
  onPoint: () => void;
}) {
  const { bot, name, dye, busy, unread, pattern } = agent;
  const dpr = useDevicePixelRatio();
  const scheme = useContext(SchemeContext);
  const pitch = devicePitch(cut.pitch, dpr) / dpr;
  const canvas = useRef<HTMLCanvasElement>(null);
  const cloth = useRef<HTMLSpanElement>(null);
  const shownHeight = useRef(0);
  const { warps } = cut;
  const draft = useMemo(
    () => weaveBanner(name, pattern?.steps ?? [], { warps, maxPicks: Math.floor(maxHeight / pitch), head: Math.ceil(SPARE / pitch) }),
    [maxHeight, name, pattern, pitch, warps],
  );
  const width = warps * pitch;
  const height = draft.picks * pitch;
  const fade = busy ? 0 : fadeFor(answerTime(bot));
  const seed = hashOf(bot.alias);

  useLayoutEffect(() => {
    if (!canvas.current) return;
    renderCloth(canvas.current, {
      width, height: height + FRINGE, dpr, pitch: cut.pitch, pieces: [{ draft, top: 0 }], ...clothColors(dye.hex, scheme),
      fade, drape: 1, foldWidth: 46 * Math.max(1, width / 70), phase: seed % 19, seed: seed % 101, warpTail: FRINGE,
      lampReach: scheme === "night" ? LAMP_REACH : 0,
    });
  }, [cut.pitch, dpr, draft, dye, fade, height, scheme, seed, width]);

  // A blind lets itself down from the rail, and further when its pattern arrives.
  useLayoutEffect(() => {
    const from = shownHeight.current;
    shownHeight.current = height;
    if (from === height || !cloth.current || prefersReducedMotion()) return;
    cloth.current.animate(
      [{ transform: `translateY(${from - height - (from ? 0 : FRINGE + 40)}px)` }, { transform: "none" }],
      { duration: from ? 700 : 900, delay: from ? 0 : index * 26, easing: "cubic-bezier(0.16, 0.84, 0.3, 1)", fill: "backwards" },
    );
  }, [height, index]);

  const state = describeAgent(agent);
  return (
    <li>
      <button
        type="button"
        className="loom-banner"
        data-alias={bot.alias}
        tabIndex={tabbable ? 0 : -1}
        aria-label={`${name}，${state}`}
        onClick={open}
        onFocus={onPoint}
        onPointerEnter={onPoint}
      >
        <span className="loom-banner-clip">
          <span ref={cloth} className="loom-banner-cloth">
            <span
              className="loom-banner-sheet"
              style={{ width, height, marginTop: -SPARE, viewTransitionName: moving ? "loom-cloth" : undefined } as CSSProperties}
            >
              <canvas ref={canvas} style={{ width, height: height + FRINGE }} aria-hidden="true" />
              {busy ? <span className="loom-shuttle" style={{ top: height - 5 }} aria-hidden="true" /> : null}
              {unread ? <span className="loom-tag" aria-hidden="true">新</span> : null}
            </span>
            <span className="loom-banner-state" data-busy={busy || undefined} data-unread={unread || undefined}>{state}</span>
          </span>
        </span>
      </button>
    </li>
  );
}

/** The label beside the work, as in a gallery: what one banner is, or how to read the wall. */
function Plate({ agent, agents }: { agent: WallAgent | undefined; agents: readonly WallAgent[] }) {
  if (!agent) {
    const busy = agents.filter((item) => item.busy).length;
    const unread = agents.filter((item) => item.unread).length;
    return (
      <div className="loom-plate">
        <h2>{[`${agents.length} 个智能体`, busy ? `${busy} 个正在工作` : "", unread ? `${unread} 个有新回复` : ""].filter(Boolean).join("，")}</h2>
        <p>点一匹布，进去和它对话。越靠左，最近一次回复越新；布越长，上一轮做的事越多；颜色越淡，越久没有动静。</p>
      </div>
    );
  }
  const { bot, name, pattern } = agent;
  const activity = getBusyActivity(bot);
  const working = [...activity.chats.map((chat) => chat.name), ...activity.subAgents.map((child) => child.name)];
  const total = totalSteps(pattern?.counts ?? {});
  return (
    <div className="loom-plate">
      <h2>
        {name}
        {name !== bot.alias ? <small>{bot.alias}</small> : null}
      </h2>
      <p>
        <span>{describeAgent(agent)}{agent.busy && working.length > 0 ? `：${working.join("、")}` : ""}</span>
        <span>{cliTypeLabel(bot.cliType)}</span>
        <span className="loom-plate-path" title={bot.remoteWorkspace?.root || bot.workingDir}>
          {bot.remoteWorkspace?.root || bot.workingDir}
        </span>
      </p>
      {pattern && total > 0 ? (
        <div className="loom-plate-work">
          <span>上一轮 {total} 步</span>
          <StepLegend counts={pattern.counts} dye={agent.dye.hex} />
        </div>
      ) : null}
    </div>
  );
}

export function Wall({ agents, visible, portrait, lastAlias, loading, error, actions, onOpen }: {
  agents: readonly WallAgent[];
  visible: boolean;
  portrait: boolean;
  /** The room that was open last; its cloth is the one that travels. */
  lastAlias: string;
  loading: boolean;
  error: string;
  actions: ReactNode;
  onOpen: (alias: string) => void;
}) {
  const [query, setQuery] = useState("");
  const [pointed, setPointed] = useState("");
  const [leaving, setLeaving] = useState("");
  const [rail, setRail] = useState({ width: 0, height: 0, gutter: 0 });
  const railRef = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const needle = query.trim().toLowerCase();
  const shown = useMemo(() => needle
    ? agents.filter(({ bot, name }) => `${name}\n${bot.alias}\n${bot.workingDir}`.toLowerCase().includes(needle))
    : agents, [agents, needle]);
  // What Enter would open is on the plate while a name is being typed.
  const current = shown.find(({ bot }) => bot.alias === pointed) ?? (needle ? shown[0] : undefined);

  useLayoutEffect(() => {
    const element = railRef.current;
    if (!element) return;
    const measure = () => {
      const { clientWidth: width, clientHeight: height } = element;
      const gutter = parseFloat(getComputedStyle(element).getPropertyValue("--loom-gutter")) || 0;
      if (height > 0) setRail((last) => last.height === height && last.width === width && last.gutter === gutter ? last : { width, height, gutter });
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  // Typing anywhere on the wall looks for an agent. With a keyboard the field has the focus from the
  // start, because an input method for Chinese only catches the first letter in a field.
  useEffect(() => {
    if (!visible) {
      setQuery("");
      setLeaving("");
      return;
    }
    if (!window.matchMedia("(pointer: coarse)").matches) input.current?.focus({ preventScroll: true });
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey || event.isComposing) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest("input, textarea, [contenteditable], dialog, [role='dialog']")) return;
      if (event.key.length === 1 && event.key !== " " && event.key !== "/") input.current?.focus();
      if (event.key === "/") {
        event.preventDefault();
        input.current?.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [visible]);

  const open = (alias: string) => {
    setLeaving(alias);
    onOpen(alias);
  };

  const moveFocus = (event: KeyboardEvent<HTMLUListElement>) => {
    if (event.key === "ArrowUp") input.current?.focus();
    const buttons = [...event.currentTarget.querySelectorAll<HTMLButtonElement>(".loom-banner")];
    const index = buttons.indexOf(document.activeElement as HTMLButtonElement);
    const next = event.key === "ArrowRight" ? index + 1 : event.key === "ArrowLeft" ? index - 1
      : event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1 : -2;
    if (next === -2) return;
    event.preventDefault();
    buttons[Math.min(buttons.length - 1, Math.max(0, next))]?.focus();
  };

  const dpr = useDevicePixelRatio();
  const count = agents.length;
  // Cut for the whole house, so that looking for a name does not weave everything again.
  const threadWidth = useCallback((pitch: number) => devicePitch(pitch, dpr) / dpr, [dpr]);
  const cut = useMemo<BannerCut>(() => portrait
    ? { pitch: 2, warps: 32, gap: 0 }
    : cutBanners({ room: rail.width - 2 * rail.gutter, gutter: rail.gutter, height: rail.height }, count, threadWidth),
  [count, portrait, rail, threadWidth]);
  const maxHeight = portrait ? SHORT_BANNER : Math.max(180, rail.height - 64);
  const firstTab = shown.some(({ bot }) => bot.alias === pointed) ? pointed : shown[0]?.bot.alias;
  return (
    <main className="loom-wall" hidden={!visible} data-portrait={portrait || undefined}>
      <header className="loom-wall-head">
        {actions}
        <input
          ref={input}
          type="search"
          className="loom-filter"
          value={query}
          placeholder="输入名字查找"
          aria-label="查找智能体"
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => {
            if (event.nativeEvent.isComposing) return;
            if (event.key === "Enter" && shown[0]) open(shown[0].bot.alias);
            if (event.key === "Escape") setQuery("");
            if (event.key === "ArrowDown") {
              event.preventDefault();
              railRef.current?.querySelector<HTMLButtonElement>(".loom-banner[tabindex='0']")?.focus();
            }
          }}
        />
      </header>
      <div
        ref={railRef}
        className="loom-rail"
        onPointerLeave={() => setPointed("")}
        onWheel={(event) => {
          // An ordinary wheel moves along the rail; there is nothing above or below it.
          if (!portrait && Math.abs(event.deltaY) > Math.abs(event.deltaX)) event.currentTarget.scrollLeft += event.deltaY;
        }}
      >
        {rail.height > 0 ? (
          <ul
            className="loom-banners"
            style={{ gap: cut.gap, "--loom-banner": `${cut.warps * threadWidth(cut.pitch)}px` } as CSSProperties}
            onKeyDown={moveFocus}
          >
            {shown.map((agent, index) => (
              <Banner
                key={agent.bot.alias}
                agent={agent}
                index={index}
                cut={cut}
                maxHeight={maxHeight}
                moving={visible && (leaving || lastAlias) === agent.bot.alias}
                tabbable={agent.bot.alias === firstTab}
                open={() => open(agent.bot.alias)}
                onPoint={() => setPointed(agent.bot.alias)}
              />
            ))}
          </ul>
        ) : null}
        {shown.length === 0 ? (
          <p className="loom-wall-note" role="status">
            {error ? `读取智能体失败：${error}` : loading ? "正在取布…" : needle ? `没有名字里带“${query.trim()}”的智能体` : "还没有智能体。请先在经典界面里新建一个。"}
          </p>
        ) : null}
      </div>
      <Plate agent={current} agents={agents} />
    </main>
  );
}

export function agentName(bot: BotSummary) {
  return botDisplayName(bot);
}
