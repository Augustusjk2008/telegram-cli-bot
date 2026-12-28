"""Codex exec benchmark adapter over the shared process/parser implementation."""

from .runner import CliAdapter


class CodexAdapter(CliAdapter):
    cli_type = "codex"
