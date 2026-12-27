# 光标, the girls at the terminal

An experimental interface for Orbit Safe Claw at `<base>/house`. It uses the same host, session and data as the classic interface, and the classic interface does not change.

## The idea

**The wall is one plotted sheet of time.** Every agent has a lane, like a branch in `git log --graph`, and in it stands the girl of its CLI at the moment of the last answer. Her paint fades as that moment moves away: after a day it is bleached and the lines come through, after a week she is an old print in a single ink with a breath of colour in it, and after a month nothing is left but her pattern, like the blueprint of a paper doll, which shows where she used to be. So a look from afar tells which agents are fresh, and a closer one tells the time.

The upper edge of the sheet is the line 现在. Whoever gets work walks up to it. The line slides down, a board opens above it, and there the real code stands before her.

| Seen on the sheet | In the work |
| --- | --- |
| How far down she stands, with the time under her feet, and while the chart is high everybody's name as well, because the plates are far below | How long ago the last answer was, on a scale from one minute to sixty days |
| Full paint, bleached paint with lines of ink, a print in one ink that gets paler, and the bare pattern: every part in one flat tone with the same thin line round it. The ink is a blue, and on dark paper a silver | The same once more: resting for a day, asleep for thirty, then away. Four stages that can be told apart and little between them |
| A green lane; she holds up the answer | It has not been read yet |
| A red lane; her head is down, and the sheet in her hands is crossed out | The last turn ended without an answer, 没有完成, and nobody has looked at it yet. If she works again before that, a tag beside her name says so |
| A filled lane, and a line that runs up to 现在 and along it to her feet | A turn is running there. Only where somebody else stands on that part of 现在 it runs a little below. Her place in the lane is empty meanwhile, so the time there says what it is about: 上次回复, or 上一轮 if that turn has failed |
| A hatched lane and bay with striped tape, a broken line, a filled count in the bar | The turn waits for the user. It has a signal colour of its own (`--pane-alarm`) and never shows by its colour alone. In some themes amber is the colour of work; waiting is then a yellow, or where that is too close as well the blue of the theme |
| The dial round her, or the measured line over her | How full the context is. The hand is the cursor, and beside a dial the number has the same mark before it, as in the key of a chart |
| A letter flies in | A message has arrived |
| The spinner over her head, inside the dial | No tool is running, so the model is thinking; about half of a real turn. Everybody thinks in her own way |
| A window with rows struck out and rows typed by the cursor | Changes a file. The rows are those of the edit. The stroke fades once it is done, so that the words can be read |
| A window with a command | Runs it, with one mark for every second that has really gone by; then its output, its time and how it ended. If it failed, only the rows that tell of it are red. After half a minute she puts her hand to her chin, after a minute she folds her arms again and sinks a little, and after two and a half she nods off |
| A window that is read line by line, or the folders above a file | Looks at a file, or searches: then the words stand there until something is found, and afterwards the title says what for and where. Of a file whose text the report does not hold only the path is shown |
| A window with a message and a running clock | Works with the cluster team: what a helper was asked for, never the arguments of the tool. While she waits for them there is nothing else to see |
| Dimmed rows above a thin line | The steps before this one, as they scroll up in every terminal |
| A thin line with a kink, as where a drawing breaks off | Rows are left out here |
| A paper plane | Uses the web; it comes back with the answer |
| The words beside her | What the agent has just said |
| Rows with small girls | Further chats of the same agent, and the helpers of the cluster team with name, tier and the girl of their own CLI, and in words what each of them does; over so small a head nothing turns. A sheet flies to a helper who starts, and one comes back with the result |
| Bars on an axis | The last steps: when each one began and how long it took. In a line of its own a command is told without what only prepares it, such as going to a folder or giving names to paths, and a name in it is replaced by the file, the program or the words that were given to it. What only the shell can work out stays as it was typed; her window shows all of it |
| Five channels with marks, beside whoever rests in an opened agent | The course of the turn that is read, from the question to the answer. Every step is a mark where it happened, as wide as it took, and one that failed is taller and red; in the list its bar is red as well. A press on a mark opens the step there. Steps that were all written down at one moment stand in their order, without a time |
| She is startled and sighs, and the plate over her is red: 运行失败 | A step has failed. Her lane stays as it is, because the turn goes on |
| A raised sign, and in the window the command, or the change with its file and how many lines it is | Waits for an approval. Only Codex Server reports this |
| A raised fist, then she holds up the answer | The turn is over. Her bay says how it ended, 完成, 没有完成 or, if nobody knows, 结束, and is gone a moment later. A command whose end was not reported stops its clock and claims no result |
| 连接中断 in the bar | The host has not answered for twenty seconds. All clocks stand still until it does |

**Her partner is the cursor.** While the agent has the word it is solid: in her window behind the last thing that was written, or turning over her head while she thinks. Without a window it is not to be seen. While nobody is typing it is not to be seen either.

**The rule that keeps it honest:** whoever works does only what the trace says. Those without work are free to do as they like, and that never looks like work: no lane is lit and no window opens. Words and numbers appear only if they are known, and where nothing is known the window stays empty. Agents do not talk to each other, so the page does not pretend that they do.

A real step often lasts less than a second. It is therefore acted out for 4.4 seconds, and a new step begins as soon as the movement before it is finished. The words and the list of steps are never late.

## Who is who

| CLI | The girl |
| --- | --- |
| Claude | Long orange hair with a sunflower, a white cape |
| Codex, Codex Server | A lilac dragon with horns, wings and lace; quick and strict |
| OpenCode | Long black hair, antennas of glass and metal, arms with joints: a machine, and her eyes are cursors |
| DeepSeek Harness | A whale in a maid's dress, with fins for ears and a fluke behind her |
| Antigravity | A cat in blue and pink with one red and one yellow eye, stars and a tail |

The girl belongs to the CLI and her lane to the agent. A named chat and a helper get the girl of the CLI they really run. An unknown CLI gets Claude's. All Claudes look alike.

**Half figures.** All five are painted like a picture in a book, behind the edge of a desk, without legs. They type, read, drink tea, think with a hand at the chin and lie on their arms when they sleep; nobody walks or floats. They share one skeleton and one set of poses (`girls/halfPoses.ts`): the paintings were made on Claude's canvas, with her joints and her hands in the same places, and `girls/halves.ts` says only what is different about each of the others. `girls/half.ts` lays one out. The code for the small whole figures from before, who have legs (`girls/girl.ts`, `girls/poses.ts`), is still there, but `lookOf` hands out none of them; `girls/figure.ts` is what both kinds have in common.

## The style

- **An engineering drawing.** Fine lines, ticks, dials and exact type, and the girls in their paint on it. A line is there because it says something, and those that only help the eye are the faintest. Shadows are hatched, as on every drawing. There are no gloss, no glow and no white edges round the girls; only hair that is as dark as the paper gets a thin light line.
- **The bar over every page is the only large dark area.** On a light theme it is ink, on a dark one a shade of the ground. It stands still while the page below it changes.
- **The colours are those of the account's theme:** the terminal for the paper, the diffs for an edit, the status texts for the states (`stage/palette.ts`). There is no theme of its own. The picture of the theme shines through the paper, most at the top while everybody rests, and hardly at all under words that somebody works with. In an opened agent it goes on behind the conversation, at the right beside the words and hardly under them; behind the tools there is none. A dark one is also the room behind her, and gone where her steps begin.
- Names and states are always written out. The page carries no instructions.

## The pages

- **The wall** shows everybody at once. Lanes never change their places. Typing looks for a name, and everybody else turns pale; the arrow keys go from lane to lane. A window too narrow for all lanes gets them in several bands. In a narrow lane each girl keeps to the poses that need the least room for her and is up to a quarter smaller, and what is seen of her stands in the middle, so that nearly always some paper is left between neighbours.
- **The board** has a bay for each agent at work, in the order of the lanes: one wide one, up to four beside each other, then a second row. In a bay everybody is named, helpers who are done last; where there is little room each of the others gets a single line. All rows have the same columns, so that the line to an upper bay passes between the lower ones.
- **An opened agent** keeps the same bay above the steps of the turn that is being read, with the usual tools beside it: chat, files, Git, terminal, plugins and settings. The stage always shows the turn that runs; while none does, the one that is read is plotted beside her (`Course.tsx`), or in a small window only counted. The edge between both can be dragged. The conversation is that of the classic interface in the dress of this page: every question of the user begins with a line across the paper and its time at the end, like a moment on the wall, and all answers have one width. Everybody else stays in a list on the left, each with a portrait in what is left of her paint, and a coloured edge only for those who work, wait or have something new. The list has three groups: who has something new, who is at work, and everybody else, each in the order of the wall. Whoever has something new is told by the beginning of the answer, in its translation if there is one, and whoever is at work by the step and never by an older answer. Where two rows do not fit every line, the first two groups keep theirs. The opened agent stays in sight when she changes her group, and nobody who reads further down is called back. Whoever is at the end of the conversation stays there when only its height changes, because steps unfold or a keyboard opens; only somebody who scrolls gets the steps of another turn. Up to three agents stay open behind the one that is seen, and with them everyone who has a file with unsaved changes or a message that has been begun; before the page signs out, or in again, it asks about those.
- **On a phone** there is no room for a scale of time, and heights without one look like a mistake: everybody stands on one floor, and the paint and the words tell the time. The bays lie one below the other, and in an opened agent the stage is a strip above the chat, with her last words in two rows under it, or in one or none where the window is too low for them; a tap unfolds it over the chat, with the steps. An opened agent looks like this in every window up to 860 px wide, and also in low ones up to 1000 px, such as a turned phone (`usePortrait`); there the strip is lower still.
- **The sign-in page** shows all five. They follow the name that is typed and close their eyes for the password.
- With reduced motion every change is a new picture and nothing moves.
- These parts are only in the classic interface, one link away: Admin Center, creating and managing agents, debugging, LAN chat, announcements and registration.

## How it works

**One picture for the whole page.** A single canvas lies behind the words, as large as the page. `sheet/` draws it with WebGL2 in a worker, so it keeps moving while the page is busy. The words are ordinary HTML, laid out by the same numbers.

1. `useActivity.ts` asks the host what everybody does (`GET /api/activity`, see `AGENTS.md`) every 2 seconds while somebody works. The loop itself is `src/utils/pollActivity.ts`, which the orbit view of the cluster team uses as well. A host without this route gets lit lanes whose girls think, and the line says 工作中.
2. `src/chat/workSteps.ts` folds a trace into steps. `activity.ts` turns them into deeds, remembers when each one was first seen, and has `stage/text.ts` take the real lines out of the events: the rows of an edit, the output of a command, what was read. For the opened agent the transcript on the page comes first, because it is ahead of the report. Times are those of the host; `time.ts` knows how far its clock is from the one of this browser.
3. `residents.ts` joins the list of agents with the report, in their places, and keeps those on the board for a moment whose work has just ended. Lane and bay change together; if the host has not said yet how the turn ended, both wait for it, but no longer than a second.
4. `plan.ts` says where everything is: lanes, bays, the places in an opened agent. It is plain arithmetic, so page and stage never have to measure anything.
5. `casting.ts` puts these together and says who stands where and does what (`sheet/orders.ts`). Every part of the page hands its wishes to `SheetView.tsx`, which sends them to the stage in one message. A key belongs to an agent and not to a place: whoever is opened or begins to work glides from the one place to the other. A step is handed over with the moment it began and never with its age, so a clock is right also after a pause.
6. `sheet/stage.ts` is the only clock. `sheet/chart.ts` draws the lines, `stage/station.ts` directs one girl with her cursor and her window (`stage/screen.ts`): every deed is a small script (a generator) that walks her about and strikes the poses of `girls/poses.ts`.
7. `girls/` is the puppet. `actor.ts` takes her from pose to pose with springs, each girl with a temper of her own; `girl.ts` turns the numbers of a pose into places for head, limbs and skirt; `strand.ts` lets hair, ribbons and tails follow; `bend.ts` bends the painted parts on the graphics card, `pattern.ts` says what each of them is once no paint is left, and `reach.ts` says beforehand how much room she takes. A painted part is cut and written for the card once, however many wear it. A half figure is laid by the processor instead, in `Half.parts()`, and the card only draws it.
8. `sheet/card.ts` keeps a picture of every girl in one texture and makes it anew only when she has moved. Lines of text are written once into a second texture (`sheet/runs.ts`). A picture of the page is then three lists of boxes, whoever is in it.

Every change of place takes 480 ms on one curve, on the stage (`sheet/glide.ts`) and in the stylesheet (`--house-glide`). The stage lives in a worker and hears of a change some moments after the browser has set off the words, so the page tells it when that really was (`began` in `sheet/link.ts`), and both arrive together. Every number has a start of its own, so what changes a moment later does not hold up the rest, and whatever comes or goes on the board travels with its paper. The page is laid out once at the beginning of a change and not for every frame of it. A wall higher than the window has a picture as high as itself, so the browser scrolls words and picture together and nothing is drawn for it. Whoever opens an agent from there begins at the top of a new page. The scroll bar and the next picture of a worker never come in the same frame, so the page is moved up by what was scrolled instead (`lift`), and nobody jumps. The same happens when the board opens or closes above lanes that somebody is looking at: a wall that scrolls has 480 pixels of spare paper above it, and what is seen stays where it is.

### What it costs

A frame costs more than what is drawn in it, so everybody shares the same beats: 60 a second while a limb travels, a page flies or something changes its place, 30 for hands that type and for hair that is still swinging, 15 for other work and for gestures. How fast she really moves decides (`FAST` in `girls/actor.ts`): most changes of pose need sixty for a fifth of a second. The hand of a context that has grown by a percent or two jumps, or every step would keep the whole page in motion. Whoever sits still is looked at five times a second, sleepers breathe on a slow common beat, and a bare pattern is drawn once and neither breathes nor snores. Nothing is drawn if nothing has moved, and a hidden page draws nothing.

`sheet/governor.ts` counts the pictures that come too late. A computer that cannot keep up gets fewer of them, then smaller ones, and never less to read. After a while the better level is tried again.

| Where | What draws |
| --- | --- |
| A worker with WebGL2 | The usual case |
| No `OffscreenCanvas`, or the worker fails or does not answer for twelve seconds | The same stage on the page itself |
| No WebGL2, or only the processor behind it | The same stage on a plain canvas (`sheet/flat.ts`), and nothing moves |

The card may be taken away at any time, by a sleeping computer or a new driver. The stage waits twelve seconds for it to come back and paints everything again; after that it starts anew one row further down in this table. A painting that did not arrive is asked for again, and after four seconds the page appears without it.

`docs/house-girls/README.md` tells how to measure it. Keep these limits for 22 agents at 1707 × 830 with 1.5 pixels each: 6 % of one core at rest, 15 % with three at work, 11 % with one opened and at work, 2 ms of the graphics card for a frame, and 1.5 MB of pictures.

### Traps

- Any animation without an end makes the browser put the page together for every frame of the screen. The marks of the classic chat that turn while a turn runs do so in eight steps here (`room.css`).
- What travels to a worker arrives as a new object. Compare it by value, or everything is painted again with every report.
- All words on the stage lie in one texture, and it can be full. `Runs.generation` tells when the places handed out earlier are gone. A line that finds no room even in an empty one is left out.
- A canvas that has been given to a worker cannot be used again. After a failure `SheetView` mounts a new one.
- WebGL2 where the processor does the work of the card takes a quarter of a second for a picture and all of the processor. `bestWay` in `sheet/link.ts` knows these drivers by name.
- Vite leaves workers out of its manifest, and the host lets browsers keep only files that it finds there. `front/scripts/workerManifestPlugin.ts` adds them.
- The bones of a girl are an array of uniforms (`ROWS` in `girls/bend.ts`). A girl with more things that hang or swing needs more rows; a write past the end is dropped without a word, and her last parts stay behind.
- The arms of a half figure were painted for each pose, whole. Hands and all that is in front of her move in one piece; only the sleeves stretch, and only below the hem of her cape. What of a painted arm belongs where is in the name of its part: `-top` goes with the hand, `-fore` and `-over` with her dress, the rest stretches. A girl with bare arms (`bare` in `girls/halves.ts`) stretches only between two heights of her upper arm, or her elbow would lose its shape. Between two poses the hands go below the desk while the hanging sleeves of `hang` are shown. Whatever is changed there has to be looked at as a film, one picture every thirtieth of a second (`docs/house-girls/tools/film.mjs`): a third arm or a hole at an elbow is on no picture of a pose. `front/src/test/house-half.test.ts` only finds torn ones.
- A half figure is cut off at the desk, so there has to be a line under her wherever she sits: the floor on her lane, the lead under a bay in an upper row, also on a phone.
- Nothing outside of `reach.ts` is drawn. A new pose or a wider painting has to go through `docs/house-girls/tools/proof.mjs`.
- The host sends long calls shortened. A number taken from such a preview would be too small, so `lineCounts.ts` reads the full text of a turn's long edits in the background. Until then an edit shows no number, and the total says 至少.

`Wall.tsx`, `Room.tsx` and `Door.tsx` are the three screens, and `Bay.tsx` holds the words of somebody at work for the first two.

## The paintings

`girls/art/` holds one texture for each half figure (`<girl>-half`) and one (`kit`) with the things that fly about, such as the paper plane and the raised sign. `<girl>` without `-half` and `wardrobe/` belong to the small figures and are not loaded. A browser loads only what its agents wear.

The girls are modelled on the work of other artists, whose terms exclude commercial use for most of them; the root `NOTICE` says whose and what holds for which file. Keep it up to date with every picture. The textures are cut from larger paintings, and the points in `girls/cast.ts` and `girls/halves.ts` are pixels of those. The paintings, the wording they were painted with, the cutting tools and a test page live in `docs/house-girls/`, which Git ignores; its `README.md` describes how to add or change a girl.

## In the rest of the code

The shared code knows this page in two places:

- `main.tsx` starts it when the address ends in `/house`.
- `ChatDraftContext` (`src/chat/chatHost.ts`) lets the page hear that something is being written, so that the agent looks up.

The browser keeps two things: the places (`house:places:v1`) and the width of the stage (`house:room-share`).

To remove the experiment, delete `src/house/`, `src/app/houseEntry.tsx`, `src/test/house-*` and `scripts/workerManifestPlugin.ts` with its line in `vite.config.ts`, take back the two places above, and remove the section in `front/README.md`. `/api/activity` stays, because the orbit view of the cluster team reads it.
