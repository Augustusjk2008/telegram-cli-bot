# Orbit Benchmark

The [question and grading protocol](PROTOCOL.md) describes the portable Python
loader and corrected 2.0.0 graders. The original Legacy releases and scores
keep their original identifiers and grading rules.

## Legacy v1 inventory and grader audit

The [frozen bank](../data/benchmarks/legacy/) contains three immutable manifests.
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

## Current execution milestone

M3 now has offline-verified adapters for Codex exec, Claude Code and DeepSeek Harness ACP. OpenCode V2 and Antigravity are deferred to a later milestone. The adapters reuse Orbit's existing executable discovery, provider selection, command construction, stream parsers, process containment and cost code. The coordinator runs only fake CLI fixtures in automated tests. It does not call a model during preflight or ordinary verification.

    python -m pytest tests/test_benchmark_targets.py tests/test_benchmark_adapters.py tests/test_benchmark_coordinator.py -q
