"""The errors of dunlin. The code is part of the interface (docs/API.md), the message is for people."""

from __future__ import annotations


class DunlinError(Exception):
    code = "error"


class SyntaxProblem(DunlinError):
    code = "syntax"


class UnknownName(DunlinError):
    code = "unknown"


class AmbiguousName(DunlinError):
    code = "ambiguous"


class NameTaken(DunlinError):
    code = "exists"


class Dependent(DunlinError):
    code = "dependent"


class Unsupported(DunlinError):
    code = "unsupported"


class TypeProblem(DunlinError):
    code = "type"


class Overflow(DunlinError):
    code = "overflow"


class Cardinality(DunlinError):
    code = "cardinality"


class Grouping(DunlinError):
    code = "grouping"


class NotNullViolation(DunlinError):
    code = "not_null"


class UniqueViolation(DunlinError):
    code = "unique"


class CheckViolation(DunlinError):
    code = "check"


class ForeignKeyViolation(DunlinError):
    code = "foreign_key"


class Conflict(DunlinError):
    code = "conflict"


class TransactionProblem(DunlinError):
    code = "transaction"


class Corrupt(DunlinError):
    code = "corrupt"


class Closed(DunlinError):
    code = "closed"
