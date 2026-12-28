"""Stable failure categories without host paths, subprocess output or credentials."""


class BenchmarkError(Exception):
    def __init__(self, code: str, message: str, *, status: int = 409):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def not_found() -> BenchmarkError:
    # Use the same response for absent resources and resources belonging to another account.
    return BenchmarkError("benchmark_not_found", "评测记录不存在", status=404)
