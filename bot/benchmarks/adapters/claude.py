"""Claude Code benchmark adapter over the shared process/parser implementation."""

from .runner import CliAdapter


class ClaudeAdapter(CliAdapter):
    cli_type = "claude"
