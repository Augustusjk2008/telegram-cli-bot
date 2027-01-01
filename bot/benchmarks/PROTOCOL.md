# Orbit Benchmark question and grading protocol

## Using the portable bank

Run from the project root with Python 3.10 or newer. This example only reads
packaged data and grades a literal answer.

```python
from bot.benchmarks.bank import QuestionBank
from bot.benchmarks.graders import grade

bank = QuestionBank()
bank.verify()
q = bank.question("legacy-24@1.0", "dials-0")
visible = bank.inputs(q)
assert visible.attachments[0][0] == "image.png"

key = bank.grading(q)
result = grade(key, "ANSWER: 130.0, 22.4, 3.0, 124.9")
assert result.passed and result.grader_version == "2.0.0"
```

[QuestionBank](bank/registry.py) resolves the packaged files relative to the
module. Its optional path arguments are for trusted installation paths or tests.
Loading the catalog checks the manifest pins and original grader definitions.
Reads restrict ZIP membership, check names and sizes, and verify each requested
member against its SHA-256. Use `verify()` before accepting work to check every
member, including the reference meshes. A missing or changed asset raises
`BankError` and must stop admission before spending quota.

Use `suite_ids` and `suite(id)` for discovery. The catalog offers
only the suites in `OFFERED`. Older runs still need the others. Only `bank.inputs(q)` belongs
in a model invocation. It provides the verbatim prompt, named attachment
bytes and the files of a project as a ZIP. `write_to(directory)` creates a fresh input directory and refuses to
reuse an existing one. The caller must provide an isolated parent. Creating
a directory alone provides no sandbox. Keep the bank, the rest of the catalog
and all grading material outside the agent's reach.

## Identities

[Question and Grade](contracts.py) expose JSON-serializable `payload()` data
for the host. Legacy difficulty is uncalibrated and remains null. The original
level, seed, generator version, language-independent capability requirements
and the timeout (900 seconds, 1800 for the harder Orbit questions, 3600 for a long program or a very hard
question, up to 9000 for a project) are available separately. The timeout is not part of the question's identity, and
[overtime costs points](#overtime). A modeling task still
requires an isolated workspace and Blender to produce the requested file.
Static grading of an existing OBJ file needs only the Python standard library.

| Identifier | Meaning |
| --- | --- |
| `suite_id`, `suite_digest` | Original frozen suite and its exact manifest hash |
| `original_grader` | Historical definition, preserved for recorded results |
| `grader` | Corrected definition for new grading, including version and rule digest |
| `reference_digest` | Hash of the reference and optional private parameter hashes |
| `input_digest` | Hash of the prompt and named attachments visible to the model |
| `instance_digest` | Identity of the actual inputs, generation parameters, policy, output contract and grading context |
| `problem_digest` | Groups identical inputs and equivalent long-log queries independently of the order of their bins |
| `document_sha256` | Groups all queries over one underlying document |

A question that a newer suite takes over from an older one keeps its
`instance_digest`, so results of both suites can be compared.

The three Legacy suites have 136 entries with 91 distinct prompt texts and 112
distinct inputs once images are included. The three overlapping programming
questions have different reference wrappers, so their input identities match
but their full grading fingerprints remain separate. The 16 long-log
entries represent 15 unordered queries over two documents. Preserve them for
replay. Use the grouping keys to avoid treating duplicates or correlated
questions as independent observations. Configuration and budget comparisons
also need the execution settings. Keep an old grade together with its original
version, even when regrading the same response.

Structured hashes use sorted-key, compact UTF-8 JSON. File hashes use the
original bytes. A changed grader needs a new semantic version and updated
[rule definition](graders/definitions.py) even for a code-only correction.

## Corrected grading 2.0.0

The [grading entry points](graders/__init__.py) distinguish exact pass from
partial credit. Text submissions accept UTF-8 and CRLF or LF, up to 64 KiB.
A malformed submission receives `format_error` and zero. An unavailable
grader, failed worker, interrupted run or other execution failure has a
separate status and null credit. Use `Grade.unscored` for those outcomes.
For a known policy violation pass `rule_violation=True` to preserve the
diagnostic score while setting credited points to zero and pass to false.

| Output | Validation and points out of 100 |
| --- | --- |
| Integer answers | One final `ANSWER:` line, correct arity, comma-separated ASCII integers. Earlier reasoning is allowed. Each position has equal weight. Curve labels must lie between 1 and 6. |
| Dials | Four ordinary decimal readings. Each is compared to its unrounded reference with an inclusive tolerance of one fortieth of that gauge's scale. |
| Lines | Nine nonempty lines. Separate words by one or more ASCII spaces. Internal apostrophes and hyphens stay within a word. Normalize to NFC, ignore surrounding punctuation for required words, and count letters in the final word. All 13 mechanical checks have equal weight. Literary quality is outside this score. |
| Relevance | One JSON line with exactly `ids` then `net`. Ordered product IDs and integer total are scored separately and equally. Duplicate keys and coerced numeric types are invalid. |
| Named answers | The last `ANSWER:` is followed by one JSON object. Each field has equal weight, and in a listed sequence each position. A missing, extra-long or mistyped value is wrong by itself. Unknown fields are ignored. Duplicate keys, fractions and text after the object are malformed. Sets may come in any order, and every accepted alternative is listed in the reference. |
| Constructions | One JSON object that builds something from cubes. Any solution that keeps the rules passes. Partial credit is the share of pieces placed correctly, of cubes in common with the body, of outlines met, or of the chain before its first mistake. Mirrored pieces, overlaps and repeated cubes are wrong. |
| Turn | Three whole angles about fixed axes. The orientation counts, not the angles. It passes up to 8 degrees off, and credit ends at 45 degrees. |
| Part | Up to 40 boxes, cylinders and prisms in whole millimetres that add or cut material. Only the finished shape counts. Each feature of the part is compared at its faces, which notices a deviation of 1 mm, and the overlap has to reach 0.98. |
| Facts | Ten answers. Right minus wrong, but not less than zero, at 10 points each. `null`, an empty text or "unknown" is open and costs nothing. Passing requires 60 points. Case, accents and punctuation do not matter, a family name is enough for a person, and the order of atoms in a formula is free. |
| Faults | The faults of a [long program](README.md#long-programs), as one JSON object. 60 points for the verdicts on named functions, right minus wrong, where `null` or a missing one costs nothing. 40 points for the other faults, found minus falsely reported. Neither part goes below zero, so guessing and reporting everything do not pay. Passing requires all of it. |
| News | Like facts, with 20 answers at 5 points each. |
| Order of batches | A string of batches and its cost. 10 points if the order keeps the rules, 10 more if the stated cost is its real one, and up to 80 for how low it is: `80 * (4 * best / cost - 3)`, not less than zero (in summit@1.0 `80 * (2.5 * best / cost - 1.5)`). Passing requires the best order with its cost. |
| Crossword | The rows of a grid. 5 points for each of six rules, once the grid has ten words, and up to 70 for the crossings of words across and down: `70 * (1.5 * own / best - 0.5)`, not less than zero and never more than 70, where `best` is the best known grid. Each mistake costs 5: a run that is no word of the list, a word that appears again, a letter without a word and a row of another length. Passing requires all points. |
| Text that counts itself | A list of up to 12 lines. Every number is held against the text as it was given. 3 points for each true number and 12 for all of them, 3 for each line that keeps its rules and 16 for all of them. Passing requires both. |
| Program | The last Python code block of the answer. The checks play 30 hidden cases with it in a container, and the host compares the imbalance of each loading with that of a reference program: 60 points for the same, 10 less for every doubling (in summit@1.0 15, with a weaker program), and `100 - 40 * own / reference` for a smaller one. An answer without a block is `format_error`. Passing requires 60 points. |
| Programming | Isolated worker required. Each case has equal weight after structural validation. |
| Project | Isolated worker required. The share of the checks failing at first that pass in the end, minus the checks that passed at first and fail now, but not less than zero. The untouched project has 0 points. Passing requires every check. |
| Page | A UTF-8 file `index.html` of up to 2 MiB. It gets the status `submitted` and no score, see [Projects and pages](#projects-and-pages). |
| Solid | Bounded, connected, consistently oriented OBJ with a positive signed volume. A topology failure gets zero. Geometry credit and pass thresholds are described below. |

### Programming boundary

Calling `grade` on a programming answer returns `unsupported`. This module
contains no execution worker or host fallback. Only after successful isolated
execution may the host call `grade_worker_results` with the worker's JSON
array, up to 512 KiB. Never pass raw model output through that entry point.
The entire array must have the correct length and shape. Each expression
returns an integer or null. Each ledger result contains one boolean per event
and integer balances. JSON booleans, floats and integers are distinct.
A project works the same way: the worker only reports what each check has
observed, and the host compares it with the expected values. So does a question whose
`output_type` is `program`. The model answers it without tools, and only the program in its answer goes into the container.

### Static geometry

Supply the bytes of the authorized `out.obj` artifact to `grade`. The parser
limits input to 4 MiB, 60,000 vertices, 60,000 triangle equivalents and 2,048
vertices per face. It accepts polygon faces with ordinary or relative indices.
Materials and object names are inert. The grader checks opposite directed edges,
a single fan at each vertex, one connected shell and outward orientation.

A repeatable vertical ray test compares the mesh to the analytical part.
The score gives 40 points for volume intersection over union, 40 for the
fraction of matching features, 10 for bounds and 10 for topology. Passing
requires at least 0.96 overlap, bounds within 1% on each axis, and a match
of at least 0.93 in every feature. The corrected grader checks the boss radius
alongside the four holes, bore, pocket and slot. It samples each feature's
volume and both sides of its measured surfaces at a 0.25 mm offset. Circular
features must also have at least 64 distinct angular positions on the lower
rim. Sampling and rim counts are approximations. They cannot certify a mesh
against every self-intersection or manufacturing defect.

## Offline verification

`python -m scripts.benchmarks.verify_graders` checks reference and deliberately
incorrect answers twice for every suite entry. It constructs [test meshes](../../scripts/benchmarks/reference_mesh.py)
from the part dimensions and independently computes [programming results](../../scripts/benchmarks/reference_programs.py)
from the prompts and test inputs. It never imports reference programs, runs
submissions or calls a model. The [inventory](README.md) includes source
comparison and focused test commands.

## Run storage

[BenchmarkHost](../web/benchmark_host.py) opens a single
[BenchmarkStore](store.py) lazily per Web host. The store is synchronous.
Run its operations off the event loop.

### Accounts

All personal accounts share the runs, the works with their scores and one [ladder](#ladder). Reading
needs no further right. Guests get nothing. Everything that changes something needs `run_benchmarks` and `chat_send`, no matter who
started the run: starting, resuming, stopping, pinning, importing and deleting runs, scoring pages and choosing
the results of the ladder.

Supply the account ID from the authenticated Web context. Never read this ID
from a request body or substitute the shared chat user ID. The store checks
the current Web role and capabilities again for each claim. The calls of a run
need the rights of the account that started it, or of the one that resumed it last,
and count for that account. An evaluation belongs to no Bot, so neither
Bot access nor a Bot's settings, workspace or changes matter to it. The host
blocks admission during updates, restarts and storage maintenance. Runs from
before 2026-12-29 still name their Bot in the database, and nothing reads it.

The runs of an account stay when it loses its rights or is disabled, and
completion of work already claimed by the host can still preserve its results.
`owner_account_id` only records who started a run. Nothing is selected by it. Host limits
require `admin_ops`. An official edition additionally requires its designated
administrator curator.

### Persistence and recovery

- Runtime paths come from [runtime_paths.py](../runtime_paths.py). The active
  app data root contains `benchmarks/benchmark.sqlite3` and `benchmarks/artifacts/`.
  A fresh host uses the committed locator after a storage move.
- The [schema](migrations.py) uses SQLite `user_version`, foreign keys and a
  writer transaction for each additive migration. A newer schema is refused.
  Connections close after each operation. UTC timestamps use milliseconds.
- A request key is unique within one account. Repeating it with the same
  configuration returns the same run ID. Changing the configuration needs a
  fresh key. The store materializes up to 100,000 question instances per run.
  Store only normalized [target snapshots](records.py), including executable
  and configuration fingerprints. Keep paths, keys, environment and raw
  command arguments out of the snapshots.
- A claim moves a queued instance to running and reserves its attempt in one
  transaction. The store records unknown measurements as null. A result and
  its files become visible together. Regrading appends a separate record for
  a matching input and leaves the first grade intact. Startup marks unfinished
  work interrupted and never starts it automatically. Somebody can
  [resume](#resuming) it.
- [Artifact collection](artifacts.py) accepts bounded bytes or one named file
  from a stopped, disposable workspace. Each attempt allows up to 64 files,
  16 MiB per file and 64 MiB combined. Names are display metadata. The store
  uses generated IDs to locate opaque files and verifies size and SHA-256
  on read. Treat the bytes as untrusted even after verification.
- New files have a durable cleanup entry until the result transaction commits.
  Expiry or deletion queues physical removal in the same transaction that
  removes file metadata. Host recovery retries pending cleanup. A locked file
  can be retried later without blocking the other runs.
- `RunSettings.retention_days` defaults to 30 days from completion. Use
  `None` to retain files until manual deletion. The host checks expiry when
  opening existing storage. `expire_artifacts()` can also run as maintenance.
  Summaries and grades survive expiry. A pin, a place on the ladder, a review,
  baseline or publication reference protects the entire run until released.

### Export and import

[One ZIP file](transfer.py) takes finished runs to another Orbit or keeps them.
`records.json` holds the format, its version and the runs with their targets,
questions, attempts, grades and page scores. `files/<sha256>` holds what the
artifacts contain. Accounts, pins, places on the ladder and CLI sessions stay
behind. An answer whose file has expired is left out, its result is not.

- Runs keep their IDs. A run that is here already stays as it is, also when the
  file has a newer state of it: delete it first to take that one.
- An import adds all new runs of a file or none. It belongs to the account that
  imports, enters no ladder, sends no question and counts for no statistics.
  Its answers stay as long as those of a new run, counted from the import.
- The file can come from anywhere. Sizes, IDs, names, states and hashes are
  checked, nothing is unpacked to a path from the file, and the hashes only show
  damage. Grades and scores are taken as they are, so whoever can write the file
  can write them.
- A file of a newer version, or with a suite that this Orbit does not know, is
  refused with `benchmark_import_newer`.

## Execution

An evaluation runs on Codex exec (`codex`), Claude Code (`claude`), the
DeepSeek Harness (`deepseek`), Antigravity (`antigravity`) and OpenCode 2
(`opencode`). Codex app-server is left out for now.

### Targets

[Target resolution](targets.py) finds the installed CLI as Admin Center does,
the service it uses and a credential-free model catalog. What a choice leaves
open follows the CLI's own configuration. No prompt is sent. Before every claim
the target is resolved again. If its service, model, effort or the configuration
that its launch reads has changed, only that target stops
(`benchmark_target_changed`). File dates, other services and the
folders in which Codex was opened do not count as a change.

Another version of a CLI is still the same target. A run goes on after an update
or a downgrade: the CLI is asked again which tools to turn off, and only a
different service, model, effort or set of capabilities stops the target.
`cli_version` lists the versions that answered, as in `0.179.0 → 0.177.4`.

`target_fingerprint` identifies a target for comparisons over time: CLI,
service, model and effort. It includes the configuration digest only
while the model is unknown. Rows from before 2026-12-29 still have the version
in it, so nothing compares the stored value.

Every CLI saves the session of a call. Orbit deletes it with the folder once the question has its result, a Codex
thread by `codex delete`. After a call that broke off, both stay so that it can [go on](#going-on-in-the-same-session).

Both execution profiles run in an empty temporary folder, with read-only or
no-approval settings, no cluster injection and no tools of the CLI. `standardized` also
leaves out project instructions and, at the vendor's own service, the user's
Codex and Claude configuration. `existing` keeps both. A tool call that happens
anyway is recorded and breaks the rules of a tool-free question.

| CLI | Tools are off through | Images |
| --- | --- | --- |
| Codex | Disabled shell, web search, agents and MCP servers | `--image` |
| Claude | Empty tool list, strict MCP settings, no slash commands | Content block on stdin |
| DeepSeek | A patch that disables the tool rows of its profile, and the session title, which would cost another model call | ACP content block |
| Antigravity | An [agent of its own](adapters/antigravity.py) that names no tools | ACP content block |
| OpenCode | An [agent of its own](adapters/opencode.py) whose rules deny every tool, so that none is offered | `--file` |

DeepSeek and Antigravity text questions use the headless JSON CLI. Only questions
with an image use [ACP](adapters/acp.py). There the Harness reports no token usage,
and whether its chosen model reads images is asked in an ACP `initialize`.

Antigravity has no switch for its tools, so every call gets the definition of an
agent in its folder:

- **Tools:** the agent has none except `manage_task`, which every agent has. It
  finds nothing here, so a call of it does not count.
- **What the user has added:** a disabled server keeps the user's MCP servers from
  the model, although Antigravity still starts them. `standardized` also turns off
  the user's hooks and leaves out Antigravity's own instructions and the user's.
- **The right agent:** over ACP, Antigravity silently answers with all its tools
  if it does not find the agent. So an image question first starts the headless
  CLI, which names its agent and ends without a question.
- **Model and depth:** `gemini-4-neon-high` is the model `gemini-4-neon` at the
  depth `high`. A call always names a depth if the model has any, because the two
  protocols have different defaults.
- **Title:** over ACP, Antigravity asks a small model for a title. This cannot be
  turned off, and the reported usage leaves it out.

OpenCode answers every question through `opencode run`. Its settings for a call come
from `OPENCODE_CONFIG_CONTENT`, which wins over the user's:

- **What the user has added:** `standardized` starts with a configuration folder
  of its own that holds only the user's services. Instructions, plugins, agents
  and MCP servers stay out. The logins are in OpenCode's database and stay in use.
  `existing` keeps all of it, and the tools still stay off.
- **Output limit:** Orbit sets none of its own, for any CLI. OpenCode always states one
  to the service, and 32,000 tokens for a model that it does not know. A call therefore
  names the most that the model's vendor publishes (`most_output` in
  `bot/agent_providers/catalog.py`), and for any other model 256,000, OpenCode's own
  ceiling; a service that allows less says so in its error. A size of the context that
  Orbit only assumed is lifted too, because it would shorten the answer. A limit that
  the user or OpenCode's own list sets stays. OpenCode lets an answer that reached the
  limit go on twice, and Orbit joins the parts.
- **Failing services:** OpenCode tries again on its own, for up to a day when the
  network is gone. Orbit ends the call after three minutes of waiting. A call that
  waits for its service when the time is up counts as a failure of the service
  and not of the model.
- **Images:** OpenCode would put an error in the place of a picture for a model that
  reads none. Such a target is not asked those questions.

### Long texts

The programs of attention@1.0 have 178,000 to 1,040,000 characters. A model gets such a text whole, in one
message, or not at all ([context.py](context.py)). It is never cut to the size of a window.

- **Length:** every model gets the same characters. 64K, 200K and 400K are rounded token counts. Codex
  takes 1,048,576 characters in one message, so the longest program has 373,000 tokens with the tokenizer
  of GPT and 383,000 with that of DeepSeek.
- **Who is asked:** a model whose window leaves no room for the text and the answer, which takes 96,000,
  240,000 or 460,000 tokens (`context_64k` to `context_400k`). The size comes from what the vendor publishes, the
  linked service, the user's configuration of the CLI or the CLI's own list, and the smallest counts. A model of
  unknown size is asked, and the check before the run says so (`context_unverified`). A run keeps the sizes that it
  started with.
- **No summary:** a CLI would shorten a long conversation by itself, or refuse a text that is too long for the
  size it assumes. For these questions alone, Codex gets a window of a million tokens, which it lowers to what the
  model has, and Claude, the Harness and OpenCode do not compact. Orbit tells a CLI 200,000 tokens for a linked model whose size nobody
  states. That assumption is raised for the call, a stated size stays. Antigravity cuts every message after 192,000
  bytes, so there the text stands in the instructions of its agent, which go whole.
- **Did all of it arrive:** a service could cut a text without a word. An answer to fewer than 0.28 input tokens
  per character is `cli_error` with `context_shortened`. Where OpenCode or the Harness needed several calls, the
  largest one has to reach that. A text that the service or the CLI refuses as too
  long is `cli_error` with `context_refused`. Both leave the question open. A service that reports no input tokens
  cannot be checked: its answers are graded, with an incomplete usage.

`input_tokens` is all input of a call, with what came from the cache or went into it. For CLIs other than Codex, rows from before
2026-12-31 leave the cache out.

### Projects and pages

The questions of [projects@1.0](README.md#orbit-suites), which coding@1.0 and design@1.0 took over, give the model tools,
and these alone. The CLI stays on the host and
starts one MCP server, `project` ([tools.py](sandbox/tools.py)), which reads, writes, edits and
lists files. What else the server can do depends on the question's `tool_policy`:

| | `project_tools` | `file_tools` |
| --- | --- | --- |
| Questions | window, wal, dunlin | landing, pelican |
| Place | A Docker container of its own | The temporary folder of the call. No path leads out of it |
| Commands | `run_command`, bash as a user without rights | None |
| Result | The files, checked in a second container | `index.html` |

- **Container:** Linux with Python 3.13, two processors, 2 GiB of memory, up to 512 processes and
  no network. Its root file system is read-only and no folder of the host is mounted, so the project
  is copied in and its result out. Codex, Claude and the Harness, their logins and keys stay outside.
  [docker.py](sandbox/docker.py) pins the image by its digest and fetches it from Docker Hub, a mirror
  in China or Amazon's copy (45 MB). The page offers that download. On Windows the containers need
  Docker Desktop in its Linux mode.
- **Checks:** once the model has finished, its processes end and only its files go on. The checks run
  in a new container that the model has never seen ([runner.py](sandbox/runner.py)), each in a process
  of its own. They use the original documents and report observations. The expected values never
  enter a container.
- **Time:** every command says how much is left, and later that overtime [costs points](#overtime). When the
  model's own output limit ends the turn, the project or page counts as it is. A call that never reached the tools is `cli_error` with
  `tools_unavailable`. If Docker fails, the question is `sandbox_error` after three tries of the checks.
- **Launch:** Codex gets the server through `-c mcp_servers.project.*`, Claude through `--mcp-config`,
  the Harness through a row of its patch, Antigravity through its agent and OpenCode through its settings. Claude's `--safe-mode` would leave the server out, so
  `--restricted` takes its place. OpenCode waits only two seconds for a server and then asks the model without it. If the model never
  had the tools, that is `tools_unavailable` as well.
- **Pages:** only people can judge them, and a page has one score for everybody. The gallery 作品 shows the pages of one run side by side
  and hides the models until all of them have a score from 0 to 100. A score can be changed or taken
  back at any time and is kept apart from the grades (`benchmark_ratings`). A page is served with a
  content security policy that gives it an origin of its own, scripts and no network.

### Temporary files

Nothing that a call needs only while it runs is kept. Each call works in a new
[folder](workspace.py) in the system's temporary directory, or under the app data
root when that directory lies inside the program. It is removed as soon as the call
ends, however it ends. Codex and
Claude file no session. The Harness does, with a summary next to it, and Orbit
deletes both. It leaves the Harness's copies of the pictures, which are stored once per
picture and shared with other sessions. Antigravity files every conversation, also
one that was asked nothing. Orbit deletes its files and its row in Antigravity's index, found by its ID or
its folder. What stays is one file of about 300 bytes per
start in `~/.gemini/antigravity-cli/implicit`, which nothing connects to a call.
OpenCode files a session, which Orbit deletes through `opencode session delete`. It also lists every folder that it
starts in as a project, so all of its calls start in the same empty folder `orbit-benchmark-opencode`, and their files lie
in the folder of the call. What stays is that one project and one or two notes of a few hundred bytes per call with the date and the system, but nothing of the question.
After each run, Orbit also removes
folders, Claude Code, Harness and OpenCode sessions and Antigravity conversations of evaluations that are older than seven days, which
only a crash or a locked file can leave behind, and the entries of deleted folders in Antigravity's list. A container is removed after its use. One that
outlives a crash of the host goes with the next start, or ends by itself soon after the time for its project.

### Preflight

`POST /api/benchmarks/preflight` [checks a planned run](preflight.py)
and sends no prompt. The body has a `suite_id`, up to eight `targets`
(`cli_type`, `provider`, `model`, `effort`) and optional `question_ids` and
`settings`. Any other field is refused. The answer has the number of calls and
one report for each target, in order:

| Status | Meaning |
| --- | --- |
| `ready` | It can answer every selected question |
| `limited` | `unsupported` lists what is missing, with the questions that cost no call |
| `blocked` | `problems` says why it cannot run |

A blocked target blocks the whole plan. It is never left out and never replaced
by another model. So do a damaged bank, less than 512 MiB of free disk space
and more calls than `max_invocations`. With a project or `scales` in the plan, Docker has to answer, run Linux
containers and have the image (`docker_missing`, `docker_stopped`, `docker_no_linux`, `docker_no_image`), and
for a project Claude Code has to know `--restricted` (`cli_too_old`). Storage migration, a pending update and
missing rights refuse the request.

`warnings` do not block: a model or effort that the service does not list, as
custom names are allowed, a third-party model whose image input is unknown, a model
whose window is unknown with a long text in the plan, an
unreadable sign-in state, the last failure of the service, and an option that
the help of Claude Code or OpenCode does not list.

| CLI | Asked without a prompt |
| --- | --- |
| Codex | `--help` after the real options, which fails on an unknown one. For the official service also the account and its models with image input and efforts, from the app-server |
| Claude | `--help` as a list of options, and `claude auth status` for the official service |
| DeepSeek | The tool rows of both profiles, the catalog and an ACP `initialize` for each model |
| Antigravity | `agy models` and `agy login --status`, then a start with the real options that is asked nothing. A model or depth that it does not have blocks the target |
| OpenCode | `opencode run --help` as a list of options, its catalog, and `opencode models` with the settings of a question. A model or depth that it does not list blocks the target |

Each program starts once for all of its targets, except for the checks of one
launch. Whether a key of DeepSeek or OpenCode works and how much quota is left stay unknown.
Orbit reads no quota of Antigravity either.
Continuing a conversation is not checked, because no question needs it yet.

A plan that is ready gets a `revision` for ten minutes, bound to the account and
kept in memory only. `BenchmarkHost.start_checked` resolves the
targets again and starts exactly that plan. A changed target needs a new check,
another version of its CLI does not.

### Web API and page

[The routes](../web/routes/benchmark_routes.py) serve the 模型评测 page, which
opens from the Bot switcher for every personal account. Without `run_benchmarks` and `chat_send` it
shows everything and leaves out what changes something.

| Route | Purpose |
| --- | --- |
| `GET /api/benchmarks/catalog` | Suites and their questions, without prompts or answers |
| `GET /api/benchmarks/clis` | What each installed CLI offers: services, models, efforts and the usual choice. Null for one that cannot tell |
| `POST /api/benchmarks/preflight` | Checks a plan |
| `GET /api/benchmarks/runs` | All runs, newest first (`limit`, `offset`) |
| `POST /api/benchmarks/runs` | Starts a checked plan. The body is its `{"revision"}` alone, and sending it again returns the same run |
| `GET /api/benchmarks/runs/{id}` | One run with every question. With the known `revision` an unchanged run is not sent again |
| `POST /api/benchmarks/runs/{id}/cancel` | Stops a run and keeps its results |
| `POST /api/benchmarks/runs/{id}/resume` | [Resumes](#resuming) a finished run. With `{"session": "same"}`, questions [go on in their sessions](#going-on-in-the-same-session) where they can. `"new"` or no body starts all of them over. `concurrency` changes how many are asked at the same time from now on, and `instance_ids` names the [questions to ask](#resuming), all by default. An active run is returned as it is |
| `PATCH /api/benchmarks/runs/{id}` | `{"pinned"}` |
| `DELETE /api/benchmarks/runs/{id}` | Deletes a finished run |
| `GET /api/benchmarks/export` | [A file](#export-and-import) with the runs named by `run`, which can be repeated, or with every finished run |
| `POST /api/benchmarks/import` | Adds the runs of such a file, which is the body. Answers with the IDs in `imported` and, for those that were here, in `existing` |
| `GET /api/benchmarks/instances/{id}` | Question, images, answer, reference and grade of one call. Of a project also the checks and the model's changes as a diff |
| `GET /api/benchmarks/works` | The pages that models have made, newest first, with their scores |
| `GET /api/benchmarks/instances/{id}/work` | Such a page itself |
| `PUT /api/benchmarks/instances/{id}/rating` | Its score, `{"score"}` from 0 to 100, or null to take it back |
| `GET /api/benchmarks/sandbox` | Whether projects can run on this computer, and the state of the download |
| `POST /api/benchmarks/sandbox/image` | Downloads the image for the containers. It goes on without the page |
| `GET /api/benchmarks/ladder` | The [boards](#ladder), and every model with its points, what it misses and its entered results |
| `PUT /api/benchmarks/ladder/targets/{id}` | Enters the result of one target. The body is `{"accept_unanswered"}` |
| `DELETE /api/benchmarks/ladder/targets/{id}` | Takes it off the ladder again |

The `GET` routes work for every [personal account](#accounts), except for those of the CLIs and the sandbox. These and
all other routes need `run_benchmarks`.

A run says how many of its questions a resumed run would ask (`resumable`) and how many of these still have their
session (`continuable`). In the report of one run, each of these questions, and no other, has a `continuable` of its own. The list of runs
also says of each target how its questions ended (`results`),
as pairs of a status and a count in the order of the questions.

The page puts targets side by side by the questions that were sent to all of
them under the same `comparisonKey`. With repetitions the majority of a
target's attempts decides whether it solved a question. Failed calls have no
grade and are shown apart from wrong answers.

### Scheduling

One [coordinator](coordinator.py) per host sends each queued question once and
never retries it by itself.

- Questions go out in their stored order, which alternates between the targets.
  A run uses `concurrency` calls at a time, one by default. All runs together
  use at most four, and at most two of them projects. While both containers are
  in use, questions that need none go first.
- A question that needs a missing capability (`requires_isolated_python`,
  `requires_native_image`, `requires_context_400k`) is stored as `unsupported` when the run is created
  and never costs a call.
- A failed call affects its own question. A usage limit, an empty balance, a
  failed sign-in or an unavailable model also stops the rest of that target.
  Revoked rights, `run_timeout_seconds` and a result that cannot be stored stop
  the run.
- Cancelling a question, a target or a run also ends its calls in progress.
  A pause lets them finish, and resuming needs a new start.
- Host shutdown and storage migration end every call and record it as
  `interrupted`. The private store drains before it moves.

### Resuming

Everybody who may run evaluations can resume a finished run of a suite in `RESUMABLE`: the offered ones, and those
that the boards of the ladder were filled from. Older suites stay readable only.

- **Asked again:** every question that ended without a final answer: stopped,
  interrupted or failed (`RESUMED` in [store.py](store.py)), and what an older
  version recorded as `model_timeout`. The new
  attempt has the kind `resumed`, or `continued` in the same session, and the first one stays on record.
- **Chosen:** whoever resumes the run can leave some of these questions out. They keep their state and their session
  and can be asked another time. The checks look only at the chosen questions and their targets.
- **Kept:** every answer, right, wrong or out of time, also one that could not be graded, a page
  with or without a score, and what the target cannot be asked at all.
- **Targets:** those with open questions go through the same check as a new plan.
  Each has to have the service, model and effort of its first start. Other settings
  may have changed. A target that cannot run now keeps its questions and gets the
  reason as `stop_reason`, while the others go on. If none can run, nothing changes.
- **Time:** the break does not count as time that the run took.
- **Ladder:** an entered result stays entered and takes in the new answers.

#### Going on in the same session

Whoever resumes a run chooses between the sessions that broke off and new ones.

- **Kept:** a call that its service, the host or a person ended, or that failed with `cli_failed`,
  `incomplete_protocol` or `model_token_limit` (`_BROKEN_OFF` in [coordinator.py](coordinator.py)), leaves its session and
  its folder in place for seven days, of a project also the files as they were. After other errors the session lacks a
  part of the question or its tools, so that question starts over. The [index](sessions.py) is
  `benchmarks/sessions/` in the app data root.
- **Message:** `Continue.` and nothing else. The tools and all other settings are those of a new call. An answer can have
  been cut anywhere, so the index keeps what it had said. If the new part alone is a `format_error`, both parts together are graded. Questions with pictures that started over ACP go on in the headless mode.
- **Measurements:** the new attempt covers the whole session. Its time counts from the first call, without the break, also on the page (`started_at` in the reports), and
  only the rest of the time limit is left, but at least a minute. Tool calls and tokens add up. Tokens are unknown when one
  part did not report them. Codex and Antigravity report the total of the session by themselves (`RUNNING_TOTALS`).
- **Deleted:** with the result, when the question starts over, with the run, and after seven days.

### Results

Only a complete protocol ending is graded: `turn.completed` for Codex, a result
for Claude, a completed `turn_end` with a final answer for the headless Harness, a last step
that ends neither at the output limit nor with a tool for OpenCode
and the stop reason `end_turn` over ACP. An answer cut off by the model's output
limit is `cli_error` with `model_token_limit` and leaves the question open, because the settings of a CLI can
allow less than the model could write. Where the vendor's own maximum is known (`_MOST_OUTPUT` in
[coordinator.py](coordinator.py), so far for DeepSeek) and the model has used all of it, the question counts as
`incorrect` with 0 points and the same reason. Service failures come from the
CLI's own error events, never from an answer. Over ACP Antigravity has no such event: it tells
every failure, a used up quota as well, in a message of its own that starts with `⚠` and then ends the
turn normally, so such a message counts as the error and not as the answer. The store keeps the answer, the
grade and the measurements, of a project also the diff of its changes and of a
page the file, but no raw output and no reasoning. Of a failed call it also keeps what the CLI
said about it (`error_summary`): its error event, or else the last lines of its error output, without
credentials and at most 2,000 characters ([diagnostics.py](adapters/diagnostics.py)). The page shows
that in place of the missing answer. Unknown
measurements stay null. A reported model or service that differs from the
target sets `identity_mismatch`. Aliases and dated versions of the same model
do not.

### Overtime

A question that takes longer than its limit goes on and loses points in proportion:
none at the limit, half at one and a half times the limit, everything at twice the limit.
There the call ends as `incorrect` with 0 points and the reason `question_timeout`, a
project or page as well. It is a result like every other wrong answer, also when the
service was the slow one, and resuming does not ask it again.

A late result has the share that is left in its details (`kept`). `diagnostic_score` is
what the answer was worth without the deduction, and a late right answer is `partial`.
Where the ladder counts only solved questions, a late right one counts for its share. The
score that people give a page stays as it is, and the deduction applies to its points.

### Ladder

Everybody shares [one ladder](ladder.py) with one board for each ability and an overall one. A
board has a suite of its own (`BOARDS` in [registry.py](bank/registry.py)). A result enters
only when somebody says so, one target of a finished run at a time.

| Board | Suite | Points |
| --- | --- | --- |
| Reasoning | reasoning@1.0 | 10,000, the same for each question |
| Coding | coding@1.0 | 10,000: 3,000 for `dunlin`, 1,500 each for `window` and `wal`, and 4,000 shared by the 14 short questions |
| Seeing and space | seeing@1.0 | 10,000, the same for each question |
| Instructions | instructions@1.0 | 10,000, the same for each question |
| Knowledge | knowledge@1.0 | 10,000, the same for each sheet |
| Attention | attention@1.0 | 10,000: 2,000 for the programs of 64K, 3,500 for 200K and 4,500 for 400K |
| Design | design@1.0 | 5,000, the same for each page |
| Challenge | summit@1.1 | 10,000, the same for each question |

The overall score is the sum of the boards, 75,000 in all. The page shows it as a share of the first place, which is
100 %.

The page has one [table](../../front/src/components/benchmark/LadderTable.tsx) of all models against seven areas (`areas`): the boards without the challenge, whose
questions count in the areas they belong to (`CHALLENGES`), so these five are worth 12,000 each. An area shows its
points in percent and marks what is still open, and the first three have a medal there. Medals have no points. A click
on a model compares its areas with those of the first place, and those of the first place with the second.

- **What counts:** [projects, pages, long programs, sheets of facts and the very hard questions](points.py) count by their score. Every
  other question counts once it is solved, a [late one](#overtime) less, and partial credit adds
  nothing. Each repetition counts for its share of a question.
- **Which results:** those of the boards' suites, of all@1.3, which has the questions of every board, of
  all@1.1, which lacks the challenge, of all@1.0, which lacks attention as well, of summit@1.0 and all@1.2, which share
  two questions of the challenge with the newer suites, and of the three suites that the boards were filled from (`RANKED`). A question counts by its
  `instance_digest`, so it does not matter which of these suites asked it.
- **Entry:** the name alone makes a model, whichever CLI, service or thinking depth answered. Of all its entered
  results the best answer to each question counts, and of equally good ones the one with fewer tokens, then the
  faster one. A model with more results therefore had more tries. Each result says how many of its answers
  count (`questions`) and on which boards, and the page names the CLIs and thinking depths that a score comes from.
  The questions that a board took from the same older suite form a part, and a part that was asked counts as a whole.
- **Rank:** only a model that was asked every part of every board has a rank. The others stand below
  without one, with what they earned so far, and the page can set up a run with just the
  questions they miss. In an area, every model that has answered something of it has a place, and what is open
  counts as nothing. No two models share a rank or a place: of equal scores, the one with fewer output tokens stands
  first, then the faster one, and an unknown number comes last.
- **Tokens and time:** the output tokens (`output_tokens`, thinking included) and the answering times (`duration_ms`) of the answered questions of an area added up, with the mean of the
  repetitions, so it does not matter what else the run asked or how much at a time. Each is
  unknown (`null`) if one of these questions does not report it.
- **Lengths:** the attention board also has the points at each length (`lengths`). The page derives the
  effective length (有效长度) from them, the longest text up to which a model keeps at least 85 % of its share at 64K.
  It is only shown and has no points: a model that fails everywhere would keep all of it.
- **Tokens per question** (`tokens_per_question`): the mean output tokens of the 46 short questions about reasoning,
  coding and instructions, thinking included. The page shows them, and they have no points. Questions with pictures do
  not count, because the Harness reports no tokens for them.
- **Pages without a score:** they have no points until somebody has scored them. The result can enter
  before that and takes in the scores by itself.
- **No result:** a failed or stopped call, a question that the run left out of a part, an answer of
  another model, and pictures that the Harness or a third-party service could not pass on.
  They count as unsolved until another entered result of the model answers them. Entering a result that leaves some open needs `accept_unanswered`
  (`benchmark_ladder_unanswered` otherwise). Questions with pictures count as
  unsolved without asking when the vendor itself says that the model reads none, and long texts when its
  published window is too small. If only the service or the CLI is too small, they stay open.
- **Falling behind:** a finished run is compared with an entered result of the same model and thinking depth, the one that
  counts and shares the most questions with it. The page says so when chance explains the loss in
  5 % of cases at most: were the model as good as ever, the entry would be a random
  one of all its results of a question. For one run this is a sign test over the
  questions that only one of the two solved and takes at least five lost ones.
  A run of fewer than 40 questions that shows nothing by itself is judged once more together with up to
  two runs of the same suite before it. The newest run has to be below the entry in any case.
  Calls without a grade do not count.

### Usage and cost

[Evaluation calls count like chat turns](accounting.py) in Orbit's own
statistics, under the same switches and rules:

- The Cost page lists the Codex and Claude calls as 模型评测 beside the Bots,
  under the account that started the run, or resumed it for these calls. Their rows have the Bot name `@benchmark`,
  which no Bot can have, the run as their conversation and the attempt as their
  turn. Rows from before 2026-12-29 stay with the Bot they were recorded for.
  Third-party services, DeepSeek, Antigravity and OpenCode have no rows, as in chats. The evaluation
  still keeps an estimate for DeepSeek's official service, and for OpenCode what it reports or its catalog says.
- Calls that may spend the account's quota add a sample to the remaining-quota
  curve, except while the host closes.
- A stopped call is marked partial. Claude reports usage while it answers.
  Codex reports it only at the end, so a stopped Codex call has no cost even
  though it used quota.
