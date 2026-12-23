# 经纬, the loom

An experimental interface for Orbit Safe Claw at `<base>/loom`. It uses the same host, session and data as the classic interface, and the classic interface does not change.

## The idea

An agent's work is a sequence of steps on a set of files. Cloth is made the same way: one weft after another across a set of warps. So every agent is a piece of cloth, and its pattern is the work it really did.

| On the cloth | In the work |
| --- | --- |
| Dye of the warps | The agent. It keeps its dye, and the room takes the same colour as its accent. |
| One band | One step: a tool call with its result |
| Position across the width | The file or target. Steps on the same target share a place, so moving from file to file draws a diagonal. There are seven places in a room and three on a banner, and they are used in turn. |
| Width of a figure | How much text the step read, printed or changed |
| Weave and colour | The kind of step (next table) |
| Dashed line | A sentence the agent said between two steps |
| Torn band | A step that failed |
| Red pricks across a whole row | A change, so that edits can be found in a long cloth |
| Notes on the pale edge | Lines changed, `断纬` for a failure, and every tenth step number |
| Bare warps and a moving shuttle | A turn that is still running. In a room the shuttle carries the yarn of the current step, and undyed yarn between two steps. |

| Step | Weave | Colour |
| --- | --- | --- |
| 查看 (read) | plain weave | pale blue |
| 运行 (run) | twill | gold |
| 修改 (edit) | satin | vermilion |
| 联网 (web) | steep twill | green |
| 协作 (team) | herringbone | pink |

The weaves differ in structure as well as in colour, so the cloth can be read without telling the colours apart.

**The rule that keeps it honest:** the cloth shows nothing that is not in the trace. Order runs downwards. Time is not drawn, because many steps of a Codex turn share one timestamp.

## The rooms

- **The wall** shows all agents as hanging banners, the most recent on the left. The length of a banner is the work of its last turn, and the dye bleaches with the days since the last answer. A red tag means unread, a shuttle means busy. The plate below the rail describes the banner that is pointed at, and otherwise only counts the agents. The wall carries no instructions.
- **The room** has the cloth of one agent next to the usual tools: chat, files, Git, terminal, plugins and settings. Pressing a band opens a slit with the diff or the command and its output. The cloth follows the turn that is being read in the chat, and the edge between the two can be dragged.
- **On a phone** the cloth is a strip above the chat. It shows the name when the agent rests and the current step when it works. A tap opens the whole cloth.
- **Messages are punched cards**, the program of a loom. The holes are the UTF-8 bytes of the text, and the composer punches its strip while you type.

## Visual rules

- The cloth and its shuttle are the only things with a material. Everything next to them is flat, square and quiet: no glass, glow or rounded corners.
- Woven names are the only display type. All other text is the system's interface font at ordinary sizes.
- Colour comes from the dyes and yarns in `dyes.ts`. Status, diff and syntax colours keep their meaning from the built-in themes, and `loomTheme.ts` keeps every text at the contrast its token asks for.
- By day the cloth hangs in cool daylight. At night a warm lamp lights it from above.
- Three things move: a banner coming down, the cloth travelling between wall and room, and the shuttle of a running turn. At rest the page draws no frames. With reduced motion everything changes at once.
- The shuttle is rosewood with brass tips (`shuttle.svg`), lit from the upper left like the cloth. In a room it flies between the warps, one in five of them in front of it. It lays a thread, and the thread is beaten up to the cloth before the shuttle comes back. Only transforms and opacity are animated, so the page itself has nothing to do.
- Threads are whole device pixels wide, otherwise they shimmer. `devicePitch` is the only place that decides this.

## What was given up

The wall fits 23 agents side by side in a window 1600 px wide; with more, the rail scrolls. The cloth takes 39% of a wide window until it is dragged narrower. These parts are only in the classic interface, one link away: Admin Center, creating and managing agents, debugging, LAN chat, announcements and registration.

## How it works

1. `src/chat/workSteps.ts` folds a trace into steps, and `src/utils/shellCommand.ts` reads shell commands far enough to tell looking, changing and running apart.
2. `weave/compose.ts` lays the steps out as a draft: one byte per crossing of warp and weft (`weave/draft.ts`). Names are rasterised onto the same grid (`weave/lettering.ts`).
3. `weave/renderer.ts` lights the draft in WebGL2. All cloths share one context and are copied into plain canvases. Without WebGL2 the draft is drawn flat, one colour per crossing.

The host sends long calls shortened. A number taken from such a preview would be too small, so `lineCounts.ts` reads the full text of a turn's long edits in the background. Until then an edit shows no number, and the total says 至少.

`Wall.tsx`, `Room.tsx` and `ClothPane.tsx` are the three screens, and `loomTheme.ts` re-dyes a built-in theme for the classic screens inside a room.

The shared code knows the loom in three places:

- `main.tsx` starts it when the address ends in `/loom`.
- `ChatMarksContext` (`src/chat/chatHost.ts`) lets a page add marks to user messages and to the composer.
- `listMessages` accepts a `limit`, so the wall reads only the latest turn of each agent.

The editor of the classic interface follows the agent with the same parts (`src/workbench/follow/`): `onTranscriptChange` of `ChatScreen`, `useTurnTrace.ts`, `workSteps.ts`, `shellCommand.ts` and `feed.ts`. They stay when the loom goes.

The browser keeps four things: the dyes (`loom:dyes:v1`), day or night (`loom:scheme`), the width of the cloth (`loom:cloth-share`) and the banner patterns (`loom:pattern:v2:`). A pattern holds kinds, widths and target numbers, never file names or text, and signing out removes it.

To remove the experiment, delete `src/loom/`, `src/app/loomEntry.tsx` and `src/test/loom-*`, take back the three places above, and remove the section in `front/README.md`.
