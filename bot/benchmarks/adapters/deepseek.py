"""DeepSeek Harness benchmark adapter over the native ACP transport.

Ordinary Orbit chat continues to use the headless JSON path.
"""

from .runner import CliAdapter


class DeepSeekAdapter(CliAdapter):
    cli_type = "deepseek"
