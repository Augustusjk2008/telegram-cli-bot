# Orbit Benchmark

The [question and grading protocol](PROTOCOL.md) describes the portable Python
loader and corrected 2.0.0 graders. The original Legacy releases and scores
keep their original identifiers and grading rules.

## Orbit suites

The [Orbit bank](../data/benchmarks/orbit/) holds the project's own questions.
All except the [projects](#projects-and-pages) and `scales` can be graded without running a program. Too few models
have tried them to say how hard they are, so `difficulty` stays null.

| Suite | Questions | PNGs | Contents |
| --- | ---: | ---: | --- |
| quick@1.1 | 12 | 3 | For each ability an older question, a harder one and one of the deepest, drawn by lot |
| reasoning@1.0 | 18 | 0 | The reasoning questions of full@1.1 |
| coding@1.0 | 17 | 0 | The coding questions of full@1.1, and two small projects and a large one to repair with tools |
| seeing@1.0 | 34 | 24 | The pictures of full@1.1, and 20 questions about space |
| instructions@1.0 | 14 | 0 | The questions of full@1.1 about following instructions |
| knowledge@1.0 | 20 | 0 | Sheets of facts from memory |
| attention@1.0 | 9 | 0 | Three programs of 64K, 200K and 400K tokens each, whose faults have to be found by reading |
| design@1.0 | 2 | 0 | Web pages that the account scores itself |
| summit@1.1 | 5 | 1 | One [very hard question](#very-hard-questions) each for reasoning, coding, seeing, following instructions and knowledge |
| all@1.3 | 119 | 25 | The questions of the eight suites above |

Each suite but the first and the last fills one board of the [ladder](PROTOCOL.md#ladder).

A new run can choose only these. The suites below, like the Legacy ones, stay
for older runs and as the source of the questions, which are the same ones and
therefore stay comparable. Results of the last seven still count on the ladder.

| Older suite | Questions | Contents |
| --- | ---: | --- |
| core@1.0 | 12 | Nine questions of legacy-96@1.0, two `exprvalue` and one `views`. GPT-6.3 Astra had missed all nine in an earlier run, so its results here are biased against that model |
| challenge@1.0 | 27 | Nine families with three questions each |
| challenge@1.1 | 41 | The 27 of challenge@1.0 and 14 more for coding and following instructions |
| quick@1.0 | 12 | For each ability one older question and two harder ones |
| full@1.0 | 57 | The 26 older questions and 31 harder ones |
| full@1.1 | 60 | 26 older questions, which weaker models can solve too, 22 harder ones and 12 that go deepest. Contains quick@1.1 |
| space-facts@1.0 | 40 | 20 questions about space and 20 sheets of facts. No model had tried them when they were finished |
| projects@1.0 | 5 | Three projects and two web pages. No model had tried them when they were finished |
| all@1.0 | 105 | The questions of all@1.3 without attention@1.0 and summit@1.1 |
| all@1.1 | 114 | The questions of all@1.3 without summit@1.1 |
| summit@1.0 | 5 | The first [very hard questions](#very-hard-questions), three of which turned out to be too easy. The other two are those of summit@1.1 |
| all@1.2 | 119 | The questions of all@1.1 and summit@1.0 |

Which model solved a question before must not decide whether a suite contains it.

| Family | Task |
| --- | --- |
| machine | Infer unknown instructions from observations, predict programs and name what stays undetermined |
| conflict | Find a minimal conflict, the cheapest rules to drop and the best remaining schedule |
| journal | Recover two unreadable amounts of a bank journal with holds, reversals and a merge, then replay it |
| folding | Fold a pictured cube net and roll the cube |
| circuit, wiring | The same switch network as a picture and as a table. The three pairs separate seeing from reasoning |
| revisions | Follow orders that are changed, refused, locked and withdrawn |
| repair | Choose the smallest set of edits that repairs a function for every input |
| evidence | Order events that were recorded by clocks with unknown differences |
| exprvalue | Evaluate expressions of a language with its own precedence |
| views | Count cubes from three outlines |
| threads | Find every result that a few interleaved threads can have, with and without a lock |
| mutants | Tell which faulty variants of a function the tests notice, and which no test ever can |
| alias | Follow a Python program in which several names mean the same list |
| policy | Decide permission requests by a handbook of overlapping rules while roles and rules change |
| records | Turn a table into a sorted list of labels by rules that touch each other |
| rotor | Count where tens of thousands of tokens leave a network of flipping switches with wires that lead back |
| ricochet | Find the shortest solution for sliding robots that are obstacles for each other |
| towers | Complete a Latin square from a few numbers of visible towers |
| matches | Count the strings that two regular expressions accept, alone and together |
| steps | Say what slow loops return for large arguments |
| cipher | Recover a lost constant of a mixing program from one example, then undo the program |
| maze | Follow the ways of a pictured maze that falls into separate parts |
| gears | Work out turns and directions in a pictured gear train with belts |
| differ | Find the few differences between two crowded pictures |
| typeset | Set a text into lines and pages by character counts and rules for divisions |
| draft | Find the value and the best first moves of a game in which items unlock each other |
| twenty | Count the records that satisfy twelve overlapping rules, with and without one of them |
| swaps | Explore the permutations that swaps of neighbouring values can reach |
| vigil | Apply the first matching of five clauses to nine counters on 360 days |
| guests | Find the largest group of people of whom no two have quarrelled |
| flowshop | Find the fastest order of ten jobs on five machines |
| unlock | Find the best start in a game with 24 items that open each other |
| network | Tell which arrays a sorting network with missing steps leaves unsorted |
| strands | Follow lines of one colour through hundreds of crossings |
| scribe | Edit a long text without meaning letter by letter in many steps |
| part | Read a workshop drawing with views, sections and dimensions, and describe the part as a list of simple solids |
| rebuild | Name the position of every cube of a body that is shown from two opposite sides |
| turn | Find the three angles by which a pictured body was turned |
| twins | Tell which of up to twelve pictured bodies are the same after a turn, and not mirrored |
| assembly | Fill a body with four to seven given pieces |
| snake | Fold a chain of 18 or 27 cubes into a block |
| shadow | Build a connected body from a number of cubes and its three outlines |
| links | Say how often closed loops of wire in space are linked, for every pair |
| slices | Count the shapes, pieces and holes in a slanted cut through a block with tunnels |
| facts | Ten short questions from ten subjects, answered from memory |
| window | Repair a program that groups a stream of events into sessions |
| wal | Repair a key-value engine with a write-ahead log and recovery |
| dunlin | Repair a small SQL database |
| tarn | Find the faults of a long program that only show when distant modules are put together |
| landing | Make the home page of a lamp, whose colour and time of day a visitor can change |
| pelican | Draw a pelican that rides a bicycle, as an animated page |
| kiln | Find the cheapest order of 18 batches in a kiln with changeovers, due hours and closing time |
| scales | Write a program that loads trucks evenly and learns about the weights only from a balance |
| mosaic | Read ten small pictures of different kinds in one |
| crossword | Fill a grid with words of a list, with as many crossings as possible and six rules |
| census | Write a text that states its own numbers of letters, by twelve lines of rules. Only in summit@1.0 |
| news | Twenty short questions about events of 2026, answered from memory |

The 12 deepest questions are those of the last six families and the largest question of `ricochet`,
`maze` and `differ`. Their size was tried out on two models with other seeds, so no question was chosen
by a result. They and the 22 harder ones have a limit of 30 minutes instead of 15.

DeepSeek V4.1 Flash wrote `draft`, `twenty`, `swaps` and `vigil`, without giving or storing any
answers. [guest.py](../../scripts/benchmarks/orbit/guest.py) holds its texts word for word and
computes the answers. Results of that model on these four may be flattered.

In `part`, `rebuild`, `turn`, `assembly`, `snake` and `shadow` the model builds the answer, and every
solution that keeps the rules counts, not only the stored one.

The 200 facts of `facts` are in [facts.json](../../scripts/benchmarks/orbit/facts.json), each with its accepted
answers and its sources. They were drawn by lot from public databases such as Wikidata, GeoNames, PubChem, GBIF,
PubMed and MusicBrainz, at four levels of how well known the subject is, and two sources had to agree.
Nobody's own knowledge decided what is asked. Ten sheets are Chinese and ten are English. A right answer
gains a point, a wrong one costs a point and an open one counts nothing, so guessing does not pay.

### Long programs

`tarn` is an invented language, so no model knows it, and its rules stand at the top of every question.
[tarn.py](../../scripts/benchmarks/orbit/tarn.py) works like a compiler run backwards. It builds a program without
faults, plants 14 of them and lets a checker say what is wrong:

| Fault | What has to be put together |
| --- | --- |
| closed | A handle is used after a call that closes it several modules further down |
| unit | A length goes to a function whose type gets another unit through a chain of modules |
| quiet | A function that is marked as silent writes something, several calls away |
| deadlock | Two locks are taken in both orders, at two places that know nothing of each other |

| Length | Characters | Functions |
| --- | ---: | ---: |
| 64K | 178,000 | 1,520 |
| 200K | 556,000 | 4,900 |
| 400K | 1,040,000 | 9,300 |

The model judges 12 named functions, six of them faulty, and finds eight more faults anywhere. The three programs are the
same at every length, with the same faults and named functions. Only modules that have nothing to do with them are added, so the task stays the same
and only the text grows. The builder accepts a program only under these conditions:

- **Exact:** the checker reports the planted faults and nothing else. `solve.py` works them out again from the text alone,
  by running every function instead of comparing types and marks.
- **Independent:** without one of the faults, exactly this one is gone.
- **Far apart:** no planted fault shows to somebody who sees only the fifth of the text before it and the fifth after it.
- **No giveaway:** the named functions without a fault look like the faulty ones and reach equally deep.

### Very hard questions

The questions of summit@1.1 are short, about 3,000 tokens at most, and hardly anybody answers one completely. Their points
say how far a model came. They have a limit of 60 minutes, so nothing is left after 120, and no tools.

| Family | What makes it hard | What the best answer is known from |
| --- | --- | --- |
| kiln | 34 million million orders keep the rules, and taking the most urgent batch each time costs 1.7 times as much as the best order | The [generator](../../scripts/benchmarks/orbit/kiln.py) goes through all subsets. `solve.py` finds the same cost by another search |
| scales | A comparison says only which side is heavier, there are few of them, and the program cannot be tried out | Nobody knows it. The points compare with the [reference program](../../scripts/benchmarks/orbit/scales/reference.py), which estimates every weight from all comparisons, and a better one gets more than its 60 |
| mosaic | Ten kinds of reading in a row, and each counts only if it is completely right | The [generator](../../scripts/benchmarks/orbit/mosaic.py) drew it, and `solve.py` reads its source again by other means |
| crossword | Many crossings need words that close loops, and one wrong letter spoils a row and a column | Nobody knows it. The points compare with the best grid of a long search, which the [generator](../../scripts/benchmarks/orbit/crossword.py) holds and `solve.py` checks by other means |
| news | Some models were finished before the events | [news.json](../../scripts/benchmarks/orbit/news.json) names at least two publishers for each fact |

The first version, summit@1.0, had its size set by programs, before any model had seen it. In a trial Claude Opus 5.6 got 84 %
of the points and DeepSeek V4.1 Flash 36 %, so three questions became harder:

- **kiln:** the same batches, and a detour costs more points.
- **scales:** the same cases, and a much better reference program.
- **crossword** took the place of `census`, a text that states its own numbers of letters, which Opus had solved completely.

They became harder because of what Opus could do, so its results on them may look a little worse than they otherwise would. The knowledge question measures as well how recent a model is.

### Projects and pages

| Project | Lines | Faults | Hidden checks | Failing at first | Minutes |
| --- | ---: | ---: | ---: | ---: | ---: |
| window | 340 | 9 | 25 | 17 | 90 |
| wal | 730 | 18 | 33 | 27 | 90 |
| dunlin | 5,200 | 62 | 94 | 70 | 150 |

`window` and `wal` are based on two tasks of [Terminal-Bench](https://github.com/harbor-framework/terminal-bench),
`dunlin` was written for Orbit. The documents of a project state every rule that a check depends on, because
unstated rules would measure luck. Each folder of
[projects](../../scripts/benchmarks/orbit/projects/) has the correct program, the faults planted in it, the
hidden checks and what they have to observe. Those values were worked out by hand from the documents, or come from
SQLite and plain models where the checks are random, never from the program. The builder refuses a project unless its
correct program passes every check. Models get the program with the faults and never see a check.

The two pages have a brief and no right answer, so no program scores them. The
[account does](PROTOCOL.md#projects-and-pages).

The archives of released suites stay as they are. A host that has not restarted since an update refuses an
archive with files it does not know. New questions come in a folder of their own, see `ARCHIVES` in the registry.

[Generators](../../scripts/benchmarks/orbit/) with fixed seeds produce them and list the
accepted answers. [solve.py](../../scripts/benchmarks/orbit/solve.py) then solves each question
a second time from its text alone, by other means and without importing a
generator. It must find exactly the stored answers, or one of its own that the grader accepts. Facts cannot be
worked out, so there it checks the sources and what follows from rules. It leaves out projects@1.0, whose
checks are tested as described above. A changed question needs a new suite version and new pins.

```bash
python -m scripts.benchmarks.orbit.solve
python -m scripts.benchmarks.orbit.build --check    # needs the authoring dependencies
```

## Legacy v1 inventory and grader audit

The [frozen Legacy bank](../data/benchmarks/legacy/) contains three immutable manifests.
The overlap is intentional. The compact set selects 24 of the 96 short inputs.

| Suite | Seeds | Questions | PNGs | Source |
| --- | --- | ---: | ---: | --- |
| [legacy-24@1.0](../data/benchmarks/legacy/legacy-24@1.0.json) | 0–2 | 24 | 12 | Windows export, 2026-12-28 |
| [legacy-96@1.0](../data/benchmarks/legacy/legacy-96@1.0.json) | 0–7 | 96 | 32 | Full export, 2026-12-27 |
| [legacy-long@1.0](../data/benchmarks/legacy/legacy-long@1.0.json) | 0–7 at each length | 16 | 0 | Full export, 2026-12-27 |

All compact prompts and images match the full export byte for byte. Its
`exprlang` answers are Python source. The full export wraps the same bytes in
Markdown fences. Both versions are preserved. The full export's generators,
mesh code, Codex runner, self-check and mutants match the original project
files examined on 2026-12-28.

| Families | Original scoring | Required environment for evaluation |
| --- | --- | --- |
| registers, gridpaths | Final answer | Text, no tools |
| lines | Fraction of 13 rules satisfied | Text, no tools |
| exprlang | 78 hidden cases per seed | Text, no tools for the agent, isolated grading worker |
| shapes | All four counts | Native image, no tools |
| tangle | Fraction of six endpoints | Native image, no tools |
| dials | Fraction of four readings | Native image, no tools |
| solid_drawing | OBJ geometry | Native drawing, isolated modeling tools including Blender |
| schedule, relevance (full only) | Minimum cost, revised JSON request | Text, no tools |
| ledger (full only) | 60 hidden event sequences per seed | Isolated file workspace and grading worker |
| solid_text (full only) | OBJ geometry | Isolated modeling tools including Blender |
| longlog (long only) | Three exact balances | Text, no tools, appropriate context capacity |

## Data boundary

- `public.zip` contains only 112 original UTF-8 prompts and 32 PNGs, keyed by
  `<question_id>/<name>`. Only the current question's prompt and attachments
  belong in an invocation. Neither bundle belongs in its workspace.
- `grading.zip` holds original reference answers (including illustrative poems),
  the six good and missing-hole OBJ fixtures from the compact archive, and
  derived grading parameters. The pinned full generator supplies 1,104 hidden
  input/output pairs and 32 unrounded gauge value/scale pairs. Python references
  are data. No runner, personal result, generated submission, cache or credential
  is included.
- Images are pre-rendered. The Windows distribution includes DejaVu Sans and
  its Bitstream Vera notice. Rebuilding reads the original font in memory.
  Neither font software nor a local font path is needed in the packaged bank.
- Each manifest binds the original ZIP digest and the byte length and SHA-256
  of each member. The verifier pins the manifests themselves. ZIP compression
  and timestamps are outside the question identity. The grader digest covers
  its [definition](../data/benchmarks/legacy/graders.json) serialized as UTF-8
  JSON with sorted keys and no whitespace separators. Source hashes cover
  entire function lines, including nested closures, or the entire mesh module.
  The Windows `run_hidden` implementation has a distinct digest.
- Keep original `score`, `passed`, execution status and recorded version together.
  Corrected grading needs its own version, digest and separate record. Never
  rewrite a frozen manifest or present exploratory results as an official edition.

## Historical inventory

The local results directory contained 12 JSONL files and 58 failed-answer
directories at inspection. The following counts use the original recorded
outcomes. All history, filenames, model output and failure details stay in
the original project.

| Group | Attempts | Completed passes | Completed misses | Timeouts | Errors |
| --- | ---: | ---: | ---: | ---: | ---: |
| Nine compact runs | 216 | 187 | 26 | 2 | 1 |
| Full short run | 96 | 73 | 23 | 0 | 0 |
| Long run | 16 | 6 | 9 | 1 | 0 |
| Earlier pilot, different difficulty | 14 | 10 | 4 | 0 | 0 |

Fourteen compact questions passed in all nine runs. Curve tracing accounts
for 13 misses and all three unfinished attempts. The runners differ in native
image transport, configuration and tool enforcement. Historical zero usage
can mean unreported usage, including all 48 ACP attempts.

## Audit findings and boundaries for corrected versions

The [audit](../../scripts/benchmarks/audit_legacy.py) exercises the original
scoring functions on synthetic data. It replaces the subprocess interface with
a stub. The following behaviors are preserved as evidence.

| Area | Legacy behavior | Correction to version separately |
| --- | --- | --- |
| Exact output | Takes the last matching line, strips every period, so `1.2` matches `12`. | Check complete syntax, sign, arity and integer tokens. Reject ambiguous extra answers and bound input size. |
| Lines | Drops blank lines, uses ASCII letter/apostrophe matches, accepts hyphen-separated words. Empty output earns the digit check. | Specify whitespace, punctuation, Unicode and empty-output rules. Keep literary judgment separate. |
| Relevance | Partial credit for JSON inside prose. Python equality can coerce numeric types and the parser accepts duplicate keys. | Validate key order, types, single-line format and duplicate keys. |
| Tangle | Matches digit runs, accepting negative labels as positive. | Validate all six ordered labels and separators. |
| Dials | 2.25% of full scale, or 0.9 tick, inclusive. The prompt allows a whole tick. | Use full-precision values and 2.5% inclusive. Reject malformed, non-finite and extra readings. |
| Hidden tests | Comparing zipped pairs misses short and extra outputs. Empty arrays can pass. Booleans and floats can equal integers. | Check exact length, types and structure in the host. Require an isolated worker with bounded output. Never use the Windows direct subprocess fallback. |
| OBJ | Even edge incidence accepts duplicate shells, disconnected parts and inconsistent winding. Face limits follow parsing. | Bound input before parsing. Validate indices, finite coordinates, connectedness, manifold edges and orientation as well as all seven features. |
| Long context | Only two underlying logs, one per length. At 24,000 lines seeds 0 and 5 query the same bins in a different order. | Group by document and unordered bin set. Generate independent documents for new suites. |
| Generators | Grid and relevance generators retry indefinitely for some levels. | Restrict levels, bound retries and verify reference solutions independently. |
| Runners | Successful deliverables are discarded. Some outputs are truncated. Tool violations can keep a high diagnostic score while failing. CLI and grading failures can overlap. | Keep both outcomes' artifacts, separate violation credit and diagnostics, distinguish failure causes and preserve unavailable measurements as null. |
| Comparison | Task, level and seed alone do not identify a question. | Include prompt, attachments, generator, reference, grader and execution configuration fingerprints. |

## Reproduction

Run from the Orbit root. The offline check uses only the Python standard library.
The tests use Orbit's normal test environment. Neither needs the original project.

```bash
python -m scripts.benchmarks.verify_bank
python -m scripts.benchmarks.verify_graders
python -m pytest tests/test_benchmark_legacy.py tests/test_benchmark_registry.py tests/test_benchmark_graders.py tests/test_benchmark_geometry.py -q
```

For source comparison, set `ARCHIVES` to the original distribution directory
containing `codex-iq-check-2026-12-27.zip` and
`codex-iq-check-24-windows-2026-12-28.zip`. The optional rebuild and audit use
[authoring dependencies](../../scripts/benchmarks/requirements.txt) in a
separate developer environment. The tools verify both archive hashes before
loading the reviewed generator package in a temporary directory. Rebuild into
a new destination. Never repoint the pins to accept an unreviewed archive.

```bash
python -m scripts.benchmarks.verify_bank --archives "$ARCHIVES"
python -m scripts.benchmarks.audit_legacy "$ARCHIVES"
python -m scripts.benchmarks.freeze_legacy "$ARCHIVES" tmp/legacy-rebuilt
python -m scripts.benchmarks.verify_bank --root tmp/legacy-rebuilt --archives "$ARCHIVES"
```

## Execution

[Execution](PROTOCOL.md#execution) covers the supported CLIs, scheduling, and
usage and cost. Its tests use fake CLIs and never call a model.

```bash
python -m pytest tests/test_benchmark_targets.py tests/test_benchmark_adapters.py tests/test_benchmark_coordinator.py -q
```
