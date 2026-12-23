# 灯影, the house

An experimental interface for Orbit Safe Claw at `<base>/house`. It uses the same host, session and data as the classic interface, and the classic interface does not change. It took the place of the loom, whose address `<base>/loom` leads here.

## The idea

Every agent is a shadow puppet with a room of its own in a house cut open. **A lit lamp means work.** By night most of the house is drawn in thin lines, and one or two bright rooms show at once who is busy.

| Seen in the house | In the work |
| --- | --- |
| A lit room | A turn is running there |
| Somebody at the shelf | Looks at files, or searches |
| At the desk with a brush | Changes files; every change adds a column to the sheet |
| At the machine, with its wheels turning | Runs a command. After half a minute they sit down beside it and take up a fan, and after two and a half they nod off |
| Sending a pigeon off | Uses the web |
| Handing out a sheet | Deals with the team |
| Pacing up and down | No tool is running, so the model is thinking; about half of a real turn |
| A strip of paper over a head | The sentence the agent has just said |
| A red tablet with an exclamation mark | Waits for an approval. Only Codex Server reports this |
| Several figures in the same robe | Several chats of the same agent, one figure for each |
| Kneeling helpers, each with a candle | The tasks of the cluster team. The hat shows the tier: kerchief low, scholar medium, official high, crown professional. A helper brings the result to the agent and leaves |
| The pile of paper on the desk | How full the context is |
| A pigeon through the window | A message comes in, or the answer goes out |
| Tea by candlelight | An answer from the last ten minutes, or one that has not been read; that one also has a red seal 新 |
| A pastime, sleep, dust sheets | The last answer is less than a day, less than 30 days, or longer ago |

**The rule that keeps it honest:** whoever works does only what the trace says. Those without work are free to do as they like, and that never looks like work: no lamp is lit. Agents do not talk to each other, so the house does not pretend that they do.

A real step often lasts less than a second. It is therefore acted out for 4.4 seconds, and a new step begins as soon as the movement before it is finished. The words under the picture and the list of steps are never late.

## The style

- **Cut leather in front of a lamp.** Every shape has a dark cut edge, a light line inside it, and holes the lamp shines through. Without a lamp only the lines are left. `art/press.ts` draws both from one description.
- **Light is a set of rings with hard edges.** There are no gradients, glows or drop shadows, and no perspective. The moon, the lamps and the candles all shine this way.
- **Colour belongs to the lit.** Night is indigo with gold lines, day is rice paper with ink. The robe of an agent gives the accent of its room.
- Names and state are always written out on the plate below a room. Pointing at a room only adds detail, in the sky beside the roof. The page carries no instructions.
- Text uses the system's interface font. The brush face is only for the inscription in the sky and the name of a room.
- `houseTheme.ts` re-dyes a built-in theme for the classic screens inside a room, and keeps every text at the contrast its token asks for.

## The pages

- **In front of the house** every agent has a room. The first ones live in the pavilion, with the main agent in its middle. Places, faces and robes stay the same in this browser. Typing looks for a name, the arrow keys go from room to room.
- **A room** has the stage above the steps of a turn, and the usual tools beside it: chat, files, Git, terminal, plugins and settings. The steps follow the turn that is being read in the chat, and the stage always shows the one that runs. The edge between both can be dragged.
- **On a phone** the house is a tower with two or three rooms on a storey. In a room the stage is a strip above the chat, and a tap opens it with the steps.
- These parts are only in the classic interface, one link away: Admin Center, creating and managing agents, debugging, LAN chat, announcements and registration.

## How it works

1. `useActivity.ts` asks the host what everybody does (`GET /api/activity`, see `AGENTS.md`) every 2 seconds while somebody works. A host without this route gets lit rooms whose people pace up and down, and the plate says 工作中.
2. `src/chat/workSteps.ts` folds a trace into steps. `activity.ts` turns them into deeds, and remembers when each one was first seen. For the open room the transcript on the page comes first, because it is ahead of the report.
3. `stage/scene.ts` directs one room: every deed is a small script (a generator) for an `Actor`, which walks, takes things up and strikes the poses of `stage/poses.ts`.
4. `stage/theatre.ts` is the only clock. Rooms at work get 30 frames a second, resting ones 15 and only while somebody moves. Everything shares its frames, because a frame costs more than what is drawn in it. A hidden page gets none.
5. `Carvings` in `art/press.ts` keeps finished drawings at the size of the screen, so a frame only puts them in their places.

`Facade.tsx`, `Room.tsx` and `WorkPane.tsx` are the three screens, and `stage/layout.ts` builds the house for a number of agents and a window. With reduced motion every change is a new picture and nothing walks.

The host sends long calls shortened. A number taken from such a preview would be too small, so `lineCounts.ts` reads the full text of a turn's long edits in the background. Until then an edit shows no number, and the total says 至少.

The shared code knows the house in three places:

- `main.tsx` starts it when the address ends in `/house` or `/loom`.
- `ChatDraftContext` (`src/chat/chatHost.ts`) lets the page hear that something is being written, so that the agent looks up.
- `getActivity` of the client reads the report of the host.

The browser keeps three things: the places (`house:places:v1`), day or night (`house:scheme`) and the width of the room (`house:room-share`).

To remove the experiment, delete `src/house/`, `src/app/houseEntry.tsx`, `src/test/house-*` and `src/test/canvasStub.ts`, take back the three places above, and remove the section in `front/README.md`. Without it nothing uses `/api/activity`.
