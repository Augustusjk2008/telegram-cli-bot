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
module. Its optional root argument is for trusted installation paths or tests.
Loading the catalog checks the manifest pins and original grader definitions.
Reads restrict ZIP membership, check names and sizes, and verify each requested
member against its SHA-256. Use `verify()` before accepting work to check every
member, including the reference meshes. A missing or changed asset raises
`BankError` and must stop admission before spending quota.

Use `suite_ids` and `suite(id)` for discovery. Only `bank.inputs(q)` belongs
in a model invocation. It provides the verbatim prompt and named attachment
bytes. `write_to(directory)` creates a fresh input directory and refuses to
reuse an existing one. The caller must provide an isolated parent. Creating
a directory alone provides no sandbox. Keep the bank, the rest of the catalog
and all grading material outside the agent's reach.

## Identities

[Question and Grade](contracts.py) expose JSON-serializable `payload()` data
for the host. Legacy difficulty is uncalibrated and remains null. The original
level, seed, generator version, language-independent capability requirements
and original 900-second timeout are available separately. A modeling task still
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

The three suites have 136 entries with 91 distinct prompt texts and 112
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
| Programming | Isolated worker required. Each case has equal weight after structural validation. |
| Solid | Bounded, connected, consistently oriented OBJ with a positive signed volume. A topology failure gets zero. Geometry credit and pass thresholds are described below. |

### Programming boundary

Calling `grade` on a programming answer returns `unsupported`. This module
contains no execution worker or host fallback. Only after successful isolated
execution may the host call `grade_worker_results` with the worker's JSON
array, up to 512 KiB. Never pass raw model output through that entry point.
The entire array must have the correct length and shape. Each expression
returns an integer or null. Each ledger result contains one boolean per event
and integer balances. JSON booleans, floats and integers are distinct.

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

## Private run storage

[BenchmarkHost](../web/benchmark_host.py) opens a single
[BenchmarkStore](store.py) lazily per Web host. The store is synchronous.
Run its operations off the event loop. The current milestone exposes the
storage and permission layer internally. It launches no agents.

### Account and Bot boundaries

Supply the account ID from the authenticated Web context. Never read this ID
from a request body or substitute the shared chat user ID. The store checks
the current Web role and capabilities again for each claim. An enabled local
Bot, `chat_send`, `run_benchmarks` and Bot access are all required. The host
blocks admission during updates, restarts and storage maintenance. It also
reserves an alias while the Web administrator renames, archives or removes
the Bot, and refuses the change while evaluations are queued or running.
An in-memory Bot identity prevents a replacement Bot from taking over an old
claim. Resuming after a host restart requires a fresh authorization decision.

Owners retain their history and cancellation rights after execution privileges
are revoked. A disabled account cannot open its records. Completion of work
already claimed by the host can still preserve its results. An administrator
cannot read another account's private run by supplying its ID. Host limits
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
  work interrupted and never starts it automatically.
- [Artifact collection](artifacts.py) accepts bounded bytes or one named file
  from a stopped, disposable workspace. Each attempt allows up to 64 files,
  16 MiB per file and 64 MiB combined. Names are display metadata. The store
  uses generated IDs to locate opaque files and verifies size and SHA-256
  on read. Treat the bytes as untrusted even after verification.
- New files have a durable cleanup entry until the result transaction commits.
  Expiry or deletion queues physical removal in the same transaction that
  removes file metadata. Host recovery retries pending cleanup. A locked file
  can be retried later without blocking other accounts' history.
- `RunSettings.retention_days` defaults to 30 days from completion. Use
  `None` to retain files until manual deletion. The host checks expiry when
  opening existing storage. `expire_artifacts()` can also run as maintenance.
  Summaries and grades survive expiry. A pin, review, baseline or publication
  reference protects the entire run until released.
## Execution adapters and coordinator

The current execution milestone supports codex (Codex exec), claude (Claude Code) and deepseek (DeepSeek Harness ACP). OpenCode and Antigravity are intentionally deferred. The three adapters are thin wrappers around Orbit's existing command builders, provider launch resolution, JSON stream parsers, process-tree ownership and cost calculation.

Target resolution in targets.py reads the trusted Bot executable and a credential-free model catalog. It works on a detached copy of the Bot parameters. It records a non-secret executable/configuration fingerprint, provider, requested and effective model/effort, CLI version and capability snapshot. A queued target is revalidated before its claim. A provider or CLI change pauses admission for that target. A new Bot object with a reused alias cannot take over the old identity.

The standardized profile disables project rules and customization where the CLI supports it. Codex disables configured MCP rows and multi-agent features. Claude starts with an empty built-in tool list, strict MCP settings and no slash commands. DeepSeek's ACP profile is inspected with --dump-config and a per-invocation patch sets the ACP provider/model and disables tool, skill, web, MCP and agent-team rows. The existing profile preserves the user's tool configuration. Results then record observed tool categories. All three profiles use a fresh, non-user workspace, read-only or no-approval settings and no cluster injection. DeepSeek benchmark turns use its ACP profile with native image content blocks. Codex and Claude image inputs use their native interfaces. The ordinary Orbit chat path continues to use DeepSeek headless JSON.

RunCoordinator in coordinator.py claims one durable instance at a time, runs targets in deterministic round-robin order and applies run and host concurrency limits. It holds the selected Bot's existing chat-capacity slot only for the owned invocation. Each child process is attached through Orbit's process-tree lifecycle with a benchmark.<cli> resource label. Cancellation and timeout terminate that tree and release the slot. No UserSession, ChatStore, notification, gateway, cluster or normal conversation is created.

The coordinator uses Orbit's parser terminal events. Codex requires a successful turn.completed, Claude consumes every distinct result_index, and DeepSeek requires a session, final answer and completed turn_end. Invalid JSON, late events, missing terminal events, oversized output and CLI failures become explicit attempt statuses. Provider and quota errors are classified from the CLI's terminal diagnostic only. A model answer is never used as a service failure diagnostic.

Usage remains nullable when a CLI does not report complete measurements. Codex turn usage uses Orbit's in-turn token accounting. Claude's per-result reported cost is deduplicated. DeepSeek's step usage is summed only over common fields. A reported model or provider mismatch is recorded and does not silently switch the target.

The adapter stores the final response and declared files from the disposable workspace as private artifacts, including unsuccessful submissions. It never stores unrestricted raw stdout, stderr or hidden reasoning. The host commits the grade, metrics and artifact metadata together. A browser disconnect cannot cancel a run. Restart recovery marks unfinished attempts interrupted, and resuming requires a new explicit coordinator start after target revalidation.
