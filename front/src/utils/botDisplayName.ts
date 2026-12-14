type NamedBot = { alias: string; displayName?: string };

/** The name shown for a Bot: its optional display name, otherwise its alias. */
export function botDisplayName(bot: NamedBot | null | undefined, fallback = "") {
  return bot?.displayName?.trim() || bot?.alias || fallback;
}

/** Display name of the Bot with `alias` among `bots`, falling back to the alias itself. */
export function botDisplayNameFor(bots: readonly NamedBot[] | null | undefined, alias: string) {
  return botDisplayName(bots?.find((bot) => bot.alias === alias), alias);
}
