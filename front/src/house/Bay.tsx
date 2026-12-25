import { createContext, memo, useContext, type CSSProperties } from "react";
import { STEP_NAMES } from "../chat/workSteps";
import { cliOf, type ChatLife, type HelperLife, type Past } from "./activity";
import { deedTone, plateTone, type Guest } from "./casting";
import { clock, lasted } from "./clock";
import { SQUARE, type Bay } from "./plan";
import type { Box } from "./sheet/orders";
import { clockTime, Elapsed, fromHost, onHost, useExpired, useSecond, useSilence } from "./time";
import { atWork, cliName, cliTitle, clockOf, deedLine, deedVerb, ENDS, helperLine, LAST_FAILED, newsOf, plainText, STATES, UNTITLED, type Line } from "./words";

/*
 * The words of somebody at work: who it is, how full the context is, what she has said, who works
 * beside her and for her, and the last steps on their axis of time. What she works on is drawn by
 * the stage, in the places that are left free here.
 */

/** Puts something where the plan says; whatever changes its place glides there. */
export const at = ({ x, y, w, h }: Box): CSSProperties => ({ transform: `translate(${x.toFixed(2)}px, ${y.toFixed(2)}px)`, width: w, height: h });

export function LineText({ line: { tone, verb, subject, lines } }: { line: Line }) {
  return (
    <span className="house-line" data-tone={tone}>
      <b>{verb}</b>
      {subject ? <span>{subject}</span> : null}
      {lines ? <small>{lines.added ? <ins>+{lines.added}</ins> : null}{lines.removed ? <del>−{lines.removed}</del> : null}</small> : null}
    </span>
  );
}

const Tokens = ({ usage }: { usage: ChatLife["usage"] }) => usage?.used && usage.window ? <small>{usage.used} / {usage.window}</small> : null;

/** Leads to the page where somebody signs in. */
export const SignIn = createContext<() => void>(() => undefined);
/** Since when nothing has been heard of the host, or that it asks for somebody to sign in again; empty as long as there is news. */
export function Silence() {
  const silent = useSilence();
  const expired = useExpired();
  const signIn = useContext(SignIn);
  // The place is there before the words are: only then they are read out.
  return (
    <span className="house-silence" role="status">
      {expired ? <button type="button" onClick={signIn}>登录已失效</button> : silent ? <>连接中断 · <time>{clockTime(silent).slice(0, 5)}</time></> : null}
    </span>
  );
}

/** How wide a name is in the large type, in pixels at most. */
const pixelsOf = (text: string) => Array.from(text).reduce((sum, sign) => sum + (sign > "\u2e7f" ? 25 : 14), 0);

/** Height of a step in the list of the last ones, as in the log of an opened agent. */
const STEP = SQUARE;

/** What stands at the end of a step: how long it runs or took, and that it has failed. */
const endOf = (step: Past, now: number) => step.running ? step.at ? clock((now - step.at) / 1000) : "…" : [step.failed ? "✗" : "", step.took ? lasted(step.took) : ""].filter(Boolean).join(" ");
/** How wide that is in its small type, in pixels at most. */
const endWidth = (end: string) => Array.from(end).reduce((sum, sign) => sum + (sign > "\u2e7f" ? 11 : sign === " " ? 3.7 : sign === "✗" ? 9 : 6.7), 1);

/** The last steps, each with its bar on the axis of time: how long it took, and how long the agent thought in between. */
export const Trail = memo(function Trail({ steps, high, over }: { steps: readonly Past[]; high: number; over: boolean }) {
  // After the end nothing runs any more, and how long the last step took nobody has said.
  const last = steps.slice(-Math.max(1, Math.floor(high / STEP))).map((step) => over && step.running ? { ...step, running: false } : step);
  const runs = last.some(({ running, at: begun }) => running && begun > 0);
  // The axis ends with the last step, or now if one is still running.
  const now = onHost(useSecond(runs));
  const from = Math.min(...last.map(({ at: begun }) => begun || Infinity));
  const to = Math.max(...last.map(({ at: begun, took }) => begun + took * 1000), runs ? now : 0);
  const span = to - from;
  // Some hosts write all steps down at one moment. Then there is no axis.
  const known = Number.isFinite(span) && span >= 1000;
  // Their column is as wide as the longest of them; what is left belongs to what was done.
  const ends = last.map((step) => endOf(step, now));
  return (
    <ol className="house-trail" data-plain={known ? undefined : ""} style={{ "--ends": `${Math.ceil(Math.max(0, ...ends.map(endWidth)))}px` } as CSSProperties}>
      {/* A CLI that is started again within a turn counts its steps from the beginning, so their names are no keys. */}
      {last.map((step, i) => (
        <li key={i} data-kind={step.kind} data-failed={step.failed || undefined} data-running={step.running || undefined}>
          {known ? <time>{clockTime(fromHost(step.at))}</time> : null}
          <b>{STEP_NAMES[step.kind]}</b>
          <span>{step.subject}</span>
          {known ? (
            <i style={{ "--from": ((step.at - from) / span).toFixed(4), "--wide": (step.running ? (to - step.at) / span : step.took * 1000 / span).toFixed(4) } as CSSProperties} />
          ) : null}
          <small>{ends[i]}</small>
        </li>
      ))}
    </ol>
  );
});

/*
 * Rows are told apart by their names, so the rest gives way to them: that it is a chat, then the CLI,
 * the context, and the time at last. In `house-row-rest` they stand in the opposite order.
 */

/** In a single line that it is a chat is only told where it takes nothing from its name, its verb, and a few letters behind them. `w` is the width of the row. */
const SPARE = 24 + 36 + 3 * 7;
function ChatRow({ chat, short, vague, w }: { chat: ChatLife; short: boolean; vague: boolean; w: number }) {
  const name = chat.title || UNTITLED;
  const line = deedLine(chat, vague);
  if (short) return <><strong>{name}</strong>{(pixelsOf(name) + pixelsOf(line.verb)) * 0.48 + SPARE <= w ? <span>会话</span> : null}<LineText line={line} /></>;
  return (
    <>
      <p>
        <strong>{name}</strong>
        <span className="house-row-rest">
          <time><Elapsed since={clockOf(chat)} /></time>
          {chat.usage ? <b><i>上下文 </i>{chat.usage.percent}%</b> : null}
          <span>{cliName(chat.cli)}</span>
          <b>会话</b>
        </span>
      </p>
      <LineText line={line} />
    </>
  );
}
function HelperRow({ helper, short, vague }: { helper: HelperLife; short: boolean; vague: boolean }) {
  const line = <LineText line={helperLine(helper, vague)} />;
  if (short) return <><strong>{helper.name}</strong><span>{helper.tier}</span>{line}</>;
  return <><p><strong>{helper.name}</strong><b>{helper.tier}</b><span className="house-row-rest"><span>{cliName(helper.cli)}</span></span></p>{line}</>;
}

/** In a head narrower than this the name of the CLI is a single word. */
const NARROW = 420;

/** `named` is false where her name and her CLI already stand over it. */
export const BayWords = memo(function BayWords({ guest, bay, named = true }: { guest: Guest; bay: Bay; named?: boolean }) {
  const { resident, over } = guest;
  const { name, bot, busy } = resident;
  const life = over ?? resident.life;
  const { vague } = life;
  const [chat, ...others] = life.chats;
  const { box, head, lines, say, rows, short, hidden, more, steps, size } = bay;
  const wide = size === "wide";
  const inside = (part: Box): Box => ({ ...part, x: part.x - box.x, y: part.y - box.y });
  const tone = plateTone(guest);
  const doing = over ? ENDS[resident.life.ended].word : tone === "plea" ? STATES.plea : chat && !vague ? deedVerb(chat) : !chat && atWork(life.helpers).length > 0 ? "帮手在忙" : STATES.work;
  // For whoever works again.
  const news = busy && newsOf(resident);
  const cli = chat?.cli ?? cliOf(bot);
  const usage = chat?.usage;
  const since = chat ? clockOf(chat) : 0;
  const long = wide && pixelsOf(name) > head.w;
  const list = [...others.map((other) => ({ key: other.id, tone: deedTone(other), row: <ChatRow chat={other} short={short} vague={vague} w={rows[0]?.w ?? 0} /> })), ...life.helpers.map((helper) => ({
    key: helper.key, tone: helper.status === "failed" ? "failed" : helper.status === "working" ? deedTone(helper) : "rest", row: <HelperRow helper={helper} short={short} vague={vague} />,
  }))];
  return (
    <>
      <div className="house-bay-head" data-size={size} data-lines={wide ? undefined : lines} style={at(inside(head))}>
        <p className="house-tag" data-tone={tone}>
          <b>{doing}</b>
          {news ? <b data-tone={news}>{news === "answer" ? STATES.answer : LAST_FAILED}</b> : null}
          {since && !over ? <time><Elapsed since={since} /></time> : null}
        </p>
        <div className="house-who">
          {named ? <strong data-long={long || undefined}>{name}</strong> : null}
          {/* What stands behind the CLI gives way from the end, and never by halves. */}
          <span className="house-cli">
            {named ? <span>{!wide && head.w < NARROW ? cliName(cli) : cliTitle(cli)}</span> : null}
            <span className="house-spare">
              {chat?.title ? <em>{chat.title}</em> : null}
              {named && usage?.model ? <span>{usage.model}</span> : null}
              {wide ? null : <Tokens usage={usage} />}
            </span>
          </span>
        </div>
        {usage ? <span className="house-context">上下文 <b>{usage.percent}%</b>{wide ? <Tokens usage={usage} /> : null}</span> : null}
      </div>
      {say ? <p className="house-say" data-size={size} data-brief={say.h < 24 || undefined} style={at(inside(say))}><span>{chat?.said ? plainText(chat.said) : ""}</span></p> : null}
      {rows.map((row, i) => list[i] ? (
        <div key={list[i].key} className="house-row" data-tone={list[i].tone} data-short={short || undefined} style={at(inside(row))}>{list[i].row}</div>
      ) : null)}
      {more ? <p className="house-more" style={at(inside(more))}>还有 {hidden} 个</p> : null}
      {steps && chat && !vague ? <div className="house-bay-steps" style={at(inside(steps))}><Trail steps={chat.steps} high={steps.h} over={Boolean(over)} /></div> : null}
    </>
  );
});
