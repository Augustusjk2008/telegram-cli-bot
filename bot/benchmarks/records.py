"""Typed, non-secret snapshots for durable benchmark records."""

from __future__ import annotations

import re
from dataclasses import dataclass

from bot.cli_params import SUPPORTED_CLI_TYPES

from .contracts import digest

_HEX = re.compile(r"[0-9a-f]{64}")
_ID = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}")


def _name(value: str | None) -> None:
    if value is not None and (
        not isinstance(value, str) or not 1 <= len(value) <= 256 or value != value.strip()
        or not value.isprintable() or value.startswith(("/", "~", "-"))
        or any(mark in value for mark in (":/", "\\", "?", "=", "../"))
    ):
        raise ValueError("invalid benchmark name")


@dataclass(frozen=True)
class TargetSnapshot:
    """Only IDs and fingerprints cross from the trusted CLI resolver into storage."""

    cli_type: str
    executable_fingerprint: str
    configuration_digest: str
    provider_identity: str
    cli_version: str | None = None
    requested_model: str | None = None
    effective_model: str | None = None
    requested_effort: str | None = None
    effective_effort: str | None = None
    capabilities: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.cli_type not in SUPPORTED_CLI_TYPES or not _ID.fullmatch(self.provider_identity):
            raise ValueError("invalid benchmark target")
        if not _HEX.fullmatch(self.executable_fingerprint) or not _HEX.fullmatch(self.configuration_digest):
            raise ValueError("expected configuration and executable fingerprints")
        for value in (self.cli_version, self.requested_model, self.effective_model):
            _name(value)
        for effort in (self.requested_effort, self.effective_effort):
            if effort is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", effort):
                raise ValueError("invalid reasoning effort")
        if not isinstance(self.capabilities, tuple) or any(not _ID.fullmatch(c) for c in self.capabilities):
            raise ValueError("invalid capability")

    @property
    def fingerprint(self) -> str:
        """What makes it the same target at another time. Another version of its CLI does."""
        return digest([
            self.cli_type, self.provider_identity, self.effective_model, self.effective_effort,
            # Without a known model, only the same configuration can be the same target.
            None if self.effective_model else self.configuration_digest,
        ])


@dataclass(frozen=True)
class RunSettings:
    execution_profile: str = "standardized"
    repetitions: int = 1
    concurrency: int = 1
    retention_days: int | None = 30
    timeout_seconds: int | None = None
    run_timeout_seconds: int | None = None
    max_invocations: int | None = None

    def __post_init__(self) -> None:
        if self.execution_profile not in ("standardized", "existing"):
            raise ValueError("unknown execution profile")
        for value, limit in ((self.repetitions, 100), (self.concurrency, 20)):
            if type(value) is not int or not 1 <= value <= limit:
                raise ValueError("invalid execution settings")
        for value, limit in ((self.timeout_seconds, 86_400), (self.run_timeout_seconds, 30 * 86_400),
                             (self.max_invocations, 100_000)):
            if value is not None and (type(value) is not int or not 1 <= value <= limit):
                raise ValueError("invalid execution budget")
        if self.retention_days is not None and (
            type(self.retention_days) is not int or not 0 <= self.retention_days <= 36_500
        ):
            raise ValueError("invalid retention")


@dataclass(frozen=True)
class AttemptMetrics:
    first_response_at: int | None = None
    duration_ms: int | None = None
    input_tokens: int | None = None
    cached_input_tokens: int | None = None
    output_tokens: int | None = None
    reasoning_tokens: int | None = None
    cost_amount: str | None = None
    cost_currency: str | None = None
    usage_complete: bool = False
    tool_count: int | None = None
    tool_policy_status: str = "unverified"
    error_code: str | None = None
    # What the CLI or the host said about it, after ``diagnostics.error_summary``.
    error_summary: str | None = None
    tool_categories: tuple[str, ...] = ()
    reported_model: str | None = None
    reported_provider: str | None = None
    identity_mismatch: bool = False
    output_truncated: bool = False

    def __post_init__(self) -> None:
        for value in (self.first_response_at, self.duration_ms, self.input_tokens, self.cached_input_tokens,
                      self.output_tokens, self.reasoning_tokens, self.tool_count):
            if value is not None and (type(value) is not int or not 0 <= value < 2**63):
                raise ValueError("invalid measurement")
        if type(self.usage_complete) is not bool or (
            self.usage_complete and (self.input_tokens is None or self.output_tokens is None)
        ):
            raise ValueError("incomplete usage")
        if self.tool_policy_status not in ("enforced", "observed", "unverified"):
            raise ValueError("invalid tool policy status")
        _name(self.reported_model)
        if self.reported_provider is not None and not _ID.fullmatch(self.reported_provider):
            raise ValueError("invalid provider identifier")
        if any(not _ID.fullmatch(name) for name in self.tool_categories):
            raise ValueError("invalid tool category")
        if self.error_code is not None and not _ID.fullmatch(self.error_code):
            raise ValueError("expected error code, not raw diagnostics")
        if self.cost_amount is not None or self.cost_currency is not None:
            if (not re.fullmatch(r"[0-9]{1,16}(?:\.[0-9]{1,16})?", self.cost_amount or "")
                    or not re.fullmatch(r"[A-Z]{3}", self.cost_currency or "")):
                raise ValueError("invalid cost or currency")
