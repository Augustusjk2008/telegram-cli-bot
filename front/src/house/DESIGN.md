# 光标, the girls at the terminal

An experimental interface for Orbit Safe Claw at `<base>/house`. It uses the same host, session and data as the classic interface, and the classic interface does not change. The address is older than the page: a house of shadow puppets stood here before, and before that the loom, whose address `<base>/loom` leads here as well.

## The idea

Every agent is a terminal pane, and in it lives the girl of its CLI. **Her partner is the cursor.** It is always where the work is, solid while the agent has the word and hollow while nobody is typing. When no tool is running it turns over her head as the spinner of her CLI.

| Seen in a pane | In the work |
| --- | --- |
| A lit edge | A turn is running there. Amber: it waits for the user. Green: an answer has not been read |
| A letter flies in | A message has arrived |
| The spinner over her head | No tool is running, so the model is thinking; about half of a real turn. Everybody thinks in her own way |
| The window 文件, and a page in her hands | Looks at a file, or searches |
| The window of a file, with rows struck out and rows added | Changes the file. At the end the number of changed lines pops up |
| The window 终端 | Runs a command, one dot for every second that has really gone by. After half a minute she sits down on the cursor, after a minute she has tea, and after two and a half she nods off |
| A paper plane | Uses the web; it comes back with the answer |
| The pane splits | Another chat of the same agent, or a helper of the cluster team, with name, tier and the girl of its own CLI. A sheet flies to a helper who starts, and one comes back with the result |
| A balloon | The sentence the agent has just said |
| She is startled and sighs | A step has failed |
| A raised sign with a command | Waits for an approval. Only Codex Server reports this |
| A jump, then she holds up the answer | The turn is over; she holds it until it has been read |
| Tea, a book, a rest against the cursor | The last answer is less than a day old |
| Asleep, or only the hollow cursor | It is less than 30 days old, or older |

**The rule that keeps it honest:** whoever works does only what the trace says. Those without work are free to do as they like, and that never looks like work: no edge is lit and no window opens. Words and numbers appear in a window only if they are known; everything else in it is a bar. Agents do not talk to each other, so the page does not pretend that they do.

A real step often lasts less than a second. It is therefore acted out for 4.4 seconds, and a new step begins as soon as the movement before it is finished. The words under the picture and the list of steps are never late.

## Who is who

| CLI | The girl |
| --- | --- |
| Claude | Orange hair with a sunflower; walks up and down when she thinks |
| Codex, Codex Server | A lilac dragon; quick and strict, thinks with her arms crossed |
| OpenCode | Black hair, square brackets for a headdress; moves in beats, like a terminal |
| DeepSeek Harness | A whale in a maid's apron; blows bubbles when she thinks |
| Antigravity | A cat with odd eyes; floats and hardly ever stands |

The girl belongs to the CLI, her clothes and her place on the wall to the agent. Only Claude's clothes change their colours so far, because one CLI rarely runs that many agents. A named chat and a helper get the girl of the CLI they really run. An unknown CLI gets Claude's.

## The style

- **Painted girls in a flat page.** The girls are the only paintings, with a dark line and a white border like stickers. Windows, cursor and marks are flat shapes with hard edges, without gradients, glows or shadows.
- **The colours are those of the account's theme:** the terminal for a pane, the diffs for an edit, the status texts for lines (`stage/palette.ts`). There is no theme of its own.
- Names and state are always written out. The page carries no instructions.

## The pages

- **The wall** shows every agent at the largest size at which all of them fit. Rows and columns with work take room from the others, and places never change. Typing looks for a name, the arrow keys go from pane to pane.
- **An opened agent** has the stage above the steps of a turn, and the usual tools beside it: chat, files, Git, terminal, plugins and settings. The steps follow the turn that is being read in the chat, and the stage always shows the one that runs. The edge between both can be dragged. Everybody else stays in a list on the left.
- **On a phone** the wall has two or three columns, and whoever works takes the full width. In an opened agent the stage is a strip above the chat, and a tap opens it with the steps.
- **The sign-in page** shows all five. They follow the name that is typed and close their eyes for the password.
- With reduced motion every change is a new picture and nothing moves.
- These parts are only in the classic interface, one link away: Admin Center, creating and managing agents, debugging, LAN chat, announcements and registration.

## How it works

1. `useActivity.ts` asks the host what everybody does (`GET /api/activity`, see `AGENTS.md`) every 2 seconds while somebody works. The loop itself is `src/utils/pollActivity.ts`, which the orbit view of the cluster team uses as well. A host without this route gets lit panes whose girls think, and the line says 工作中.
2. `src/chat/workSteps.ts` folds a trace into steps. `activity.ts` turns them into deeds, and remembers when each one was first seen. For the opened agent the transcript on the page comes first, because it is ahead of the report.
3. `stage/scene.ts` is one pane and splits it. `stage/station.ts` directs one girl with her cursor and her windows: every deed is a small script (a generator) that walks her about, strikes the poses of `girls/poses.ts` and opens a window.
4. `girls/` is the puppet. `actor.ts` takes her from pose to pose with springs, each girl with a temper of her own; `girl.ts` turns the numbers of a pose into places for head, limbs and skirt; `strand.ts` lets hair, ribbons and tails follow; `mesh.ts` bends the painted parts, and `press.ts` prints them with WebGL2. All panes share one hidden canvas, because a browser allows only a few of these.
5. `stage/theatre.ts` is the only clock. A quick movement gets 30 frames a second, any other one 15, somebody at rest half of that, and a sleeper four. Everything shares its frames, because a frame costs more than what is drawn in it. Nothing is drawn if nothing has moved, and a hidden page gets no frames.

`Wall.tsx`, `Room.tsx` and `WorkPane.tsx` are the three screens, and `layout.ts` divides the wall for a number of agents and a window. Without WebGL2 the girls are missing; cursor, windows and words are not.

The host sends long calls shortened. A number taken from such a preview would be too small, so `lineCounts.ts` reads the full text of a turn's long edits in the background. Until then an edit shows no number, and the total says 至少.

## The paintings

`girls/art/` holds one texture for each girl and one (`kit`) with everything they share: eyes, mouths, hands and the things they hold. They are cut from larger paintings, and the points in `girls/cast.ts` are pixels of those. The paintings, the wording they were painted with, the cutting tools and a test page live in `docs/house-girls/`, which Git ignores; its `README.md` describes how to add or change a girl.

## In the rest of the code

The shared code knows this page in two places:

- `main.tsx` starts it when the address ends in `/house` or `/loom`.
- `ChatDraftContext` (`src/chat/chatHost.ts`) lets the page hear that something is being written, so that the agent looks up.

The browser keeps two things: the places (`house:places:v1`) and the width of the stage (`house:room-share`).

To remove the experiment, delete `src/house/`, `src/app/houseEntry.tsx` and `src/test/house-*`, take back the two places above, and remove the section in `front/README.md`. `/api/activity` stays, because the orbit view of the cluster team reads it.
