"""Additive benchmark schema. Each version runs under the caller's writer lock."""

from __future__ import annotations

import sqlite3

# Composite foreign keys keep a target, question, attempt and artifact in one run
# even when their IDs are supplied independently. Timestamps are UTC milliseconds.
# The first runs belonged to a Bot. Its two anchor columns are empty in newer ones.
_INITIAL = (
    """CREATE TABLE benchmark_runs (
        id TEXT PRIMARY KEY, owner_account_id TEXT NOT NULL, anchor_bot_alias TEXT NOT NULL,
        anchor_identity TEXT NOT NULL, title TEXT NOT NULL,
        suite_id TEXT NOT NULL, suite_version TEXT NOT NULL, suite_digest TEXT NOT NULL,
        execution_profile TEXT NOT NULL, seed_manifest_json TEXT NOT NULL, settings_json TEXT NOT NULL,
        request_key TEXT NOT NULL, request_digest TEXT NOT NULL,
        status TEXT NOT NULL, created_at INTEGER NOT NULL, started_at INTEGER, finished_at INTEGER,
        revision INTEGER NOT NULL DEFAULT 1, cancel_requested INTEGER NOT NULL DEFAULT 0,
        pinned INTEGER NOT NULL DEFAULT 0, retention_days INTEGER CHECK(retention_days >= 0),
        UNIQUE (owner_account_id, request_key), UNIQUE (id, owner_account_id)
    )""",
    "CREATE INDEX benchmark_history ON benchmark_runs(owner_account_id, created_at DESC, id)",
    "CREATE INDEX benchmark_pending ON benchmark_runs(status, anchor_bot_alias)",
    """CREATE TABLE benchmark_targets (
        id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES benchmark_runs ON DELETE CASCADE,
        ordinal INTEGER NOT NULL, cli_type TEXT NOT NULL, cli_version TEXT,
        executable_fingerprint TEXT NOT NULL, provider_identity TEXT NOT NULL,
        requested_model TEXT, effective_model TEXT, requested_effort TEXT, effective_effort TEXT,
        configuration_digest TEXT NOT NULL, target_fingerprint TEXT NOT NULL, capabilities_json TEXT NOT NULL,
        status TEXT NOT NULL, UNIQUE (run_id, ordinal), UNIQUE (id, run_id)
    )""",
    "CREATE INDEX benchmark_comparison ON benchmark_targets(target_fingerprint, run_id)",
    """CREATE TABLE benchmark_instances (
        id TEXT PRIMARY KEY, run_id TEXT NOT NULL, target_id TEXT NOT NULL, ordinal INTEGER NOT NULL,
        question_id TEXT NOT NULL, family TEXT NOT NULL, difficulty TEXT, seed INTEGER NOT NULL,
        instance_digest TEXT NOT NULL, input_digest TEXT NOT NULL, problem_digest TEXT NOT NULL,
        prompt_digest TEXT NOT NULL, attachment_digest TEXT NOT NULL, grader_version TEXT NOT NULL,
        grader_digest TEXT NOT NULL, max_score INTEGER NOT NULL, tool_policy TEXT NOT NULL,
        repetition INTEGER NOT NULL, status TEXT NOT NULL,
        UNIQUE (target_id, question_id, repetition), UNIQUE (id, run_id),
        FOREIGN KEY (target_id, run_id) REFERENCES benchmark_targets(id, run_id) ON DELETE CASCADE
    )""",
    "CREATE INDEX benchmark_instance_identity ON benchmark_instances(instance_digest, target_id)",
    "CREATE INDEX benchmark_queue ON benchmark_instances(run_id, status, ordinal)",
    """CREATE TABLE benchmark_attempts (
        id TEXT PRIMARY KEY, run_id TEXT NOT NULL, instance_id TEXT NOT NULL,
        stage_id TEXT NOT NULL, attempt_number INTEGER NOT NULL, attempt_kind TEXT NOT NULL,
        status TEXT NOT NULL, started_at INTEGER NOT NULL, first_response_at INTEGER, finished_at INTEGER,
        duration_ms INTEGER, input_tokens INTEGER, cached_input_tokens INTEGER, output_tokens INTEGER,
        reasoning_tokens INTEGER, cost_amount TEXT, cost_currency TEXT, usage_complete INTEGER NOT NULL DEFAULT 0,
        tool_count INTEGER, tool_policy_status TEXT, error_code TEXT, error_summary TEXT,
        UNIQUE (instance_id, stage_id, attempt_number), UNIQUE (id, instance_id, run_id),
        FOREIGN KEY (instance_id, run_id) REFERENCES benchmark_instances(id, run_id) ON DELETE CASCADE
    )""",
    """CREATE UNIQUE INDEX benchmark_single_claim ON benchmark_attempts(instance_id)
       WHERE status = 'running'""",
    "CREATE INDEX benchmark_time_series ON benchmark_attempts(run_id, started_at)",
    """CREATE TABLE benchmark_grades (
        id TEXT PRIMARY KEY, run_id TEXT NOT NULL, instance_id TEXT NOT NULL, attempt_id TEXT NOT NULL,
        grader_version TEXT NOT NULL, grader_digest TEXT NOT NULL, instance_digest TEXT NOT NULL,
        status TEXT NOT NULL, score REAL, diagnostic_score REAL, max_score INTEGER NOT NULL,
        passed INTEGER, details_json TEXT NOT NULL, created_at INTEGER NOT NULL,
        UNIQUE (attempt_id, grader_version, grader_digest),
        CHECK (score BETWEEN 0 AND max_score AND diagnostic_score BETWEEN 0 AND max_score),
        CHECK (passed IN (0,1)), CHECK (status != 'rule_violation' OR (score = 0 AND passed = 0)),
        FOREIGN KEY (attempt_id, instance_id, run_id)
            REFERENCES benchmark_attempts(id, instance_id, run_id) ON DELETE CASCADE
    )""",
    """CREATE TRIGGER benchmark_grade_immutable BEFORE UPDATE ON benchmark_grades
       BEGIN SELECT RAISE(ABORT, 'benchmark_grade_immutable'); END""",
    """CREATE TABLE benchmark_artifacts (
        id TEXT PRIMARY KEY, run_id TEXT NOT NULL, instance_id TEXT NOT NULL, attempt_id TEXT NOT NULL,
        logical_name TEXT NOT NULL COLLATE NOCASE, storage_key TEXT NOT NULL UNIQUE,
        content_type TEXT NOT NULL, byte_size INTEGER NOT NULL, sha256 TEXT NOT NULL, created_at INTEGER NOT NULL,
        CHECK (storage_key = run_id || '/' || id || '.blob'),
        UNIQUE (attempt_id, logical_name), UNIQUE (id, run_id, sha256),
        FOREIGN KEY (attempt_id, instance_id, run_id)
            REFERENCES benchmark_attempts(id, instance_id, run_id) ON DELETE CASCADE
    )""",
    "CREATE INDEX benchmark_artifacts_by_run ON benchmark_artifacts(run_id, created_at)",
    # New files are journaled before creation. A completed write removes its
    # entry in the same transaction that makes the artifact visible.
    """CREATE TABLE benchmark_unlinks (
        artifact_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, staging INTEGER NOT NULL DEFAULT 0
    )""",
    """CREATE TRIGGER benchmark_queue_unlink AFTER DELETE ON benchmark_artifacts
       BEGIN INSERT INTO benchmark_unlinks (artifact_id,run_id) VALUES (OLD.id, OLD.run_id); END""",
    """CREATE TABLE benchmark_project_checkpoints (
        id TEXT PRIMARY KEY, run_id TEXT NOT NULL, instance_id TEXT NOT NULL, stage_id TEXT NOT NULL,
        attempt_id TEXT NOT NULL, artifact_manifest TEXT NOT NULL, previous_check_results TEXT NOT NULL,
        stage_check_results TEXT NOT NULL, regression_count INTEGER NOT NULL, checkpoint_digest TEXT NOT NULL,
        UNIQUE (attempt_id, stage_id),
        FOREIGN KEY (attempt_id, instance_id, run_id)
            REFERENCES benchmark_attempts(id, instance_id, run_id) ON DELETE CASCADE
    )""",
    """CREATE TABLE benchmark_publications (
        id TEXT PRIMARY KEY, edition TEXT NOT NULL UNIQUE, curator_account_id TEXT NOT NULL,
        suite_digest TEXT NOT NULL, methodology_version TEXT NOT NULL, rubric_version TEXT NOT NULL,
        source_manifest_digest TEXT, public_snapshot_digest TEXT, status TEXT NOT NULL,
        created_at INTEGER NOT NULL, published_at INTEGER, UNIQUE (id, curator_account_id)
    )""",
    """CREATE TABLE benchmark_publication_runs (
        publication_id TEXT NOT NULL REFERENCES benchmark_publications ON DELETE CASCADE,
        run_id TEXT NOT NULL REFERENCES benchmark_runs ON DELETE RESTRICT,
        PRIMARY KEY (publication_id, run_id)
    )""",
    """CREATE TABLE benchmark_reviews (
        id TEXT PRIMARY KEY, run_id TEXT NOT NULL, artifact_id TEXT NOT NULL, artifact_digest TEXT NOT NULL,
        reviewer_account_id TEXT NOT NULL, publication_id TEXT, rubric_version TEXT NOT NULL,
        ratings_json TEXT NOT NULL, score REAL, comment TEXT NOT NULL, status TEXT NOT NULL,
        revision INTEGER NOT NULL, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
        FOREIGN KEY (artifact_id, run_id, artifact_digest)
            REFERENCES benchmark_artifacts(id, run_id, sha256) ON DELETE RESTRICT,
        FOREIGN KEY (publication_id, reviewer_account_id)
            REFERENCES benchmark_publications(id, curator_account_id) ON DELETE RESTRICT
    )""",
    "CREATE INDEX benchmark_review_run ON benchmark_reviews(run_id, status)",
    """CREATE TABLE benchmark_baselines (
        id TEXT PRIMARY KEY, owner_account_id TEXT NOT NULL, target_fingerprint TEXT NOT NULL,
        suite_digest TEXT NOT NULL, created_at INTEGER NOT NULL, UNIQUE (id, owner_account_id)
    )""",
    # Normalize baseline_run_ids so that one account can never point at another's history.
    """CREATE TABLE benchmark_baseline_runs (
        baseline_id TEXT NOT NULL, run_id TEXT NOT NULL, owner_account_id TEXT NOT NULL,
        PRIMARY KEY (baseline_id, run_id),
        FOREIGN KEY (baseline_id, owner_account_id) REFERENCES benchmark_baselines(id, owner_account_id)
            ON DELETE CASCADE,
        FOREIGN KEY (run_id, owner_account_id) REFERENCES benchmark_runs(id, owner_account_id)
            ON DELETE RESTRICT
    )""",
)
_EXECUTION = (
    "ALTER TABLE benchmark_attempts ADD COLUMN reported_model TEXT",
    "ALTER TABLE benchmark_attempts ADD COLUMN reported_provider TEXT",
    "ALTER TABLE benchmark_attempts ADD COLUMN identity_mismatch INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE benchmark_attempts ADD COLUMN output_truncated INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE benchmark_attempts ADD COLUMN tool_categories_json TEXT NOT NULL DEFAULT '[]'",
    "ALTER TABLE benchmark_runs ADD COLUMN stop_reason TEXT",
)
_REASONS = (
    # Why the rest of one target was stopped, and why a question was never sent.
    "ALTER TABLE benchmark_targets ADD COLUMN stop_reason TEXT",
    "ALTER TABLE benchmark_instances ADD COLUMN skip_reason TEXT",
)
_LADDER = (
    # An entered result is protected with its run. Leaving the ladder releases it.
    """CREATE TABLE benchmark_ladder (
        target_id TEXT PRIMARY KEY, run_id TEXT NOT NULL,
        FOREIGN KEY (target_id, run_id) REFERENCES benchmark_targets(id, run_id) ON DELETE RESTRICT
    )""",
    "CREATE INDEX benchmark_ladder_run ON benchmark_ladder(run_id)",
    "CREATE TABLE benchmark_ladder_weights (owner_account_id TEXT PRIMARY KEY, weights_json TEXT NOT NULL)",
)
_RATINGS = (
    # The score of a work that is judged by eye. It can change, so it is no grade.
    """CREATE TABLE benchmark_ratings (
        attempt_id TEXT PRIMARY KEY, instance_id TEXT NOT NULL, run_id TEXT NOT NULL,
        score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100), updated_at INTEGER NOT NULL,
        FOREIGN KEY (attempt_id, instance_id, run_id)
            REFERENCES benchmark_attempts(id, instance_id, run_id) ON DELETE CASCADE
    )""",
)
_MIGRATIONS = (_INITIAL, _EXECUTION, _REASONS, _LADDER, _RATINGS)


def migrate(db: sqlite3.Connection) -> None:
    """Apply missing versions atomically. Never open a newer schema for writing."""
    version, = db.execute("PRAGMA user_version").fetchone()
    if not 0 <= version <= len(_MIGRATIONS):
        raise ValueError("unsupported benchmark schema")
    for index in range(version, len(_MIGRATIONS)):
        for statement in _MIGRATIONS[index]:
            db.execute(statement)
        db.execute(f"PRAGMA user_version = {index + 1}")
