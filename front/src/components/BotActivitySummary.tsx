import { LoaderCircle, Network } from "lucide-react";
import type { BotSummary } from "../services/types";
import { busyActivityLabels, getBusyActivity, isBotBusy, type BusyChatActivity } from "../app/botActivity";

type Props = {
  bot: BotSummary;
  className?: string;
  showLatestAnswerTime?: boolean;
  /**
   * `inline`: one compact line for list rows. `detail`: the running chats and child agents
   * one per line, for a detail pane next to such a row.
   */
  variant?: "inline" | "detail";
  /** Turn off where a status pill beside the summary already says "处理中". */
  busyLabel?: boolean;
};


function formatLatestAnswerTime(value: string | undefined) {
  if (!value) {
    return "暂无回答";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "暂无回答";
  }
  return `上次回答 ${date.toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  })}`;
}

/** The first running chat by name; the others collapse into "+N" so the row stays one line. */
function InlineChats({ chats, botCliType }: { chats: BusyChatActivity[]; botCliType: string }) {
  const [first] = chats;
  if (!first) return null;
  // The Bot's own CLI is already on the row; only a chat pinned to another CLI names its tool.
  const tool = first.tool && first.cliType !== botCliType ? first.tool : "";
  return (
    <span className="bot-activity__segment bot-activity__chat">
      <span className="bot-activity__name">{first.name}</span>
      {tool ? <span className="bot-activity__tool">{tool}</span> : null}
      {chats.length > 1 ? <span className="bot-activity__more">+{chats.length - 1}</span> : null}
    </span>
  );
}

export function BotActivitySummary({ bot, className = "", showLatestAnswerTime = false, variant = "inline", busyLabel = true }: Props) {
  if (!isBotBusy(bot)) {
    return <span className={`inline-flex min-h-5 items-center text-xs text-[var(--muted)] ${className}`}>
      {showLatestAnswerTime ? formatLatestAnswerTime(bot.lastAnswerCompletedAt) : "全部空闲"}
    </span>;
  }
  const activity = getBusyActivity(bot);
  const { chats, subAgents } = activity;
  const labels = busyActivityLabels(activity);
  const hasDetails = labels.length > 0;
  // Without details (no access, or an older host) a list row beside a busy pill has nothing to add.
  if (!hasDetails && !busyLabel && variant === "inline") return null;
  const showLabel = busyLabel || !hasDetails;
  const assistiveText = hasDetails ? `处理中：${labels.join("、")}` : "处理中";

  if (variant === "detail" && hasDetails) {
    return (
      <div className={`bot-activity-detail ${className}`} data-testid="bot-activity-detail">
        {busyLabel ? (
          <div className="bot-activity-detail__head">
            <LoaderCircle aria-hidden="true" className="bot-activity__spinner animate-spin" />
            处理中
          </div>
        ) : null}
        <ul className="bot-activity-detail__list" aria-label="运行中的 Agent">
          {chats.map((chat) => (
            <li key={chat.id} className="bot-activity-detail__row">
              <span aria-hidden="true" className="bot-activity__pulse" />
              <span className="bot-activity-detail__name">{chat.name}</span>
              {chat.tool ? <span className="bot-activity-detail__tool">{chat.tool}</span> : null}
            </li>
          ))}
          {subAgents.length > 0 ? (
            <li className="bot-activity-detail__team">
              <span className="bot-activity-detail__row">
                <Network aria-hidden="true" className="bot-activity__icon" />
                <span className="bot-activity-detail__name">子 Agent</span>
                <span className="bot-activity__count">{subAgents.length}</span>
              </span>
              <span className="bot-activity-detail__members">
                {subAgents.map((agent) => (
                  <span key={agent.id} className="bot-activity-detail__member" title={agent.id !== agent.name ? agent.id : undefined}>
                    {agent.name}
                  </span>
                ))}
              </span>
            </li>
          ) : null}
        </ul>
      </div>
    );
  }

  return (
    <span className={`bot-activity ${className}`} title={hasDetails ? labels.join("\n") : undefined}>
      <span className="sr-only">{assistiveText}</span>
      <span aria-hidden="true" className="bot-activity__capsule" data-labelled={showLabel ? "true" : undefined}>
        <span className="bot-activity__lead">
          <LoaderCircle className="bot-activity__spinner animate-spin" />
          {showLabel ? <span className="bot-activity__label">处理中</span> : null}
        </span>
        <InlineChats chats={chats} botCliType={bot.cliType} />
        {subAgents.length > 0 ? (
          <span className="bot-activity__segment bot-activity__team">
            <Network className="bot-activity__icon" />
            子 Agent
            <span className="bot-activity__count">{subAgents.length}</span>
          </span>
        ) : null}
      </span>
    </span>
  );
}
