"""Turns tokens into a syntax tree."""

from __future__ import annotations

from . import nodes as n
from .errors import SyntaxProblem
from .lexer import RESERVED, Token, tokens
from .values import KINDS, LARGEST, SMALLEST, kind_of

_COMPARISONS = ("=", "<>", "<", "<=", ">", ">=")
_JOINS = ("left", "right", "full")
NULL = n.Literal(None, "NULL")


def literal(value) -> n.Literal:
    return n.Literal(value, kind_of(value))


class Parser:
    def __init__(self, sql: str) -> None:
        self._sql = sql
        self._tokens = tokens(sql)
        self._position = 0
        self.parameters = 0

    # Tokens

    @property
    def _token(self) -> Token:
        return self._tokens[self._position]

    def _next(self) -> Token:
        token = self._token
        self._position += 1
        return token

    def _is(self, *words: str) -> bool:
        """Whether these keywords come next."""
        following = self._tokens[self._position:self._position + len(words)]
        return [(token.kind, token.value) for token in following] == [("word", word) for word in words]

    def _accept(self, *words: str) -> bool:
        if self._is(*words):
            self._position += len(words)
            return True
        return False

    def _expect(self, *words: str) -> None:
        if not self._accept(*words):
            raise self._problem(" ".join(words).upper())

    def _is_symbol(self, *symbols: str) -> bool:
        return self._token.kind == "operator" and self._token.value in symbols

    def _accept_symbol(self, symbol: str) -> bool:
        if self._is_symbol(symbol):
            self._position += 1
            return True
        return False

    def _expect_symbol(self, symbol: str) -> None:
        if not self._accept_symbol(symbol):
            raise self._problem(symbol)

    def _problem(self, expected: str) -> SyntaxProblem:
        token = self._token
        found = self._sql[token.start:token.stop] or "the end"
        return SyntaxProblem(f"expected {expected} at {token.start}, found {found}")

    def _is_name(self) -> bool:
        return self._token.kind == "name" or self._token.kind == "word" and self._token.value not in RESERVED

    def _name(self) -> str:
        if not self._is_name():
            raise self._problem("a name")
        return self._next().value

    def _names(self) -> tuple[str, ...]:
        self._expect_symbol("(")
        names = [self._name()]
        while self._accept_symbol(","):
            names.append(self._name())
        self._expect_symbol(")")
        return tuple(names)

    # Statements

    def statement(self) -> n.Node:
        node = self._statement()
        self._accept_symbol(";")
        if self._token.kind != "end":
            raise self._problem("the end of the statement")
        return node

    def _statement(self) -> n.Node:
        if self._is("select") or self._is("values") or self._is("with") or self._is_symbol("("):
            return self.query()
        word = self._token.value if self._token.kind == "word" else None
        parse = {"insert": self._insert, "update": self._update, "delete": self._delete, "create": self._create,
                 "drop": self._drop, "alter": self._alter, "begin": self._begin, "commit": self._commit,
                 "rollback": self._rollback, "savepoint": self._savepoint, "release": self._release,
                 "checkpoint": self._checkpoint, "vacuum": self._vacuum, "explain": self._explain}.get(word)
        if parse is None:
            raise self._problem("a statement")
        self._next()
        return parse()

    def _begin(self) -> n.Node:
        self._accept("transaction")
        serializable = self._accept("serializable")
        if not serializable:
            self._accept("snapshot")
        return n.Begin(serializable)

    def _commit(self) -> n.Node:
        self._accept("transaction")
        return n.Commit()

    def _rollback(self) -> n.Node:
        self._accept("transaction")
        if self._accept("to"):
            self._accept("savepoint")
            return n.Rollback(self._name())
        return n.Rollback(None)

    def _savepoint(self) -> n.Node:
        return n.Savepoint(self._name())

    def _release(self) -> n.Node:
        self._accept("savepoint")
        return n.Release(self._name())

    def _checkpoint(self) -> n.Node:
        return n.Checkpoint()

    def _vacuum(self) -> n.Node:
        return n.Vacuum()

    def _explain(self) -> n.Node:
        return n.Explain(self.query())

    # Changes

    def _insert(self) -> n.Node:
        self._expect("into")
        table = self._name()
        columns = self._names() if self._is_symbol("(") else ()
        if self._accept("default", "values"):
            source = None
        else:
            source = self.query()
        conflict = self._on_conflict() if self._accept("on", "conflict") else None
        return n.Insert(table, columns, source, conflict, self._returning())

    def _on_conflict(self) -> n.OnConflict:
        columns = self._names() if self._is_symbol("(") else ()
        self._expect("do")
        if self._accept("nothing"):
            return n.OnConflict(columns, None, None)
        if not columns:
            raise self._problem("the columns before DO UPDATE")
        self._expect("update", "set")
        return n.OnConflict(columns, self._assignments(), self._where())

    def _assignments(self) -> tuple:
        found = []
        while True:
            name = self._name()
            self._expect_symbol("=")
            found.append((name, self.expression()))
            if not self._accept_symbol(","):
                return tuple(found)

    def _where(self) -> n.Expression | None:
        return self.expression() if self._accept("where") else None

    def _returning(self) -> tuple[n.Node, ...]:
        return self._items() if self._accept("returning") else ()

    def _update(self) -> n.Node:
        table = self._name()
        alias = self._alias() or table
        self._expect("set")
        return n.Update(table, alias, self._assignments(), self._where(), self._returning())

    def _delete(self) -> n.Node:
        self._expect("from")
        table = self._name()
        alias = self._alias() or table
        return n.Delete(table, alias, self._where(), self._returning())

    # The schema

    def _create(self) -> n.Node:
        if self._accept("table"):
            return self._create_table()
        unique = self._accept("unique")
        self._expect("index")
        if_not_exists = self._accept("if", "not", "exists")
        name = self._name()
        self._expect("on")
        table = self._name()
        return n.CreateIndex(name, table, self._names(), unique, self._where(), if_not_exists)

    def _create_table(self) -> n.Node:
        if_not_exists = self._accept("if", "not", "exists")
        name = self._name()
        self._expect_symbol("(")
        columns, primary, uniques, checks, references = [], [], [], [], []
        while True:
            if self._is("constraint"):
                self._next()
                self._name()
            if self._accept("primary", "key"):
                primary.append(self._names())
            elif self._accept("unique"):
                uniques.append(self._names())
            elif self._accept("check"):
                checks.append(self._parenthesized())
            elif self._accept("foreign", "key"):
                own = self._names()
                self._expect("references")
                references.append(self._references(own))
            else:
                self._column(columns, primary, uniques, checks, references)
            if not self._accept_symbol(","):
                break
        self._expect_symbol(")")
        if len(primary) > 1:
            raise SyntaxProblem("a table has one primary key")
        return n.CreateTable(name, tuple(columns), primary[0] if primary else (), tuple(uniques), tuple(checks),
                             tuple(references), if_not_exists)

    def _column(self, columns: list, primary: list, uniques: list, checks: list, references: list) -> None:
        name, kind = self._name(), self._kind()
        not_null, default = False, None
        while True:
            if self._accept("not", "null"):
                not_null = True
            elif self._accept("null"):
                pass
            elif self._accept("default"):
                default = self._unary()
            elif self._accept("primary", "key"):
                primary.append((name,))
            elif self._accept("unique"):
                uniques.append((name,))
            elif self._accept("check"):
                checks.append(self._parenthesized())
            elif self._accept("references"):
                references.append(self._references((name,)))
            else:
                break
        columns.append(n.ColumnDefinition(name, kind, not_null, default))

    def _kind(self) -> str:
        kind = str(self._token.value).upper()
        if self._token.kind != "word" or kind not in KINDS:
            raise self._problem("INTEGER, REAL or TEXT")
        self._next()
        return kind

    def _parenthesized(self) -> n.Expression:
        self._expect_symbol("(")
        node = self.expression()
        self._expect_symbol(")")
        return node

    def _references(self, columns: tuple[str, ...]) -> n.References:
        table = self._name()
        targets = self._names() if self._is_symbol("(") else ()
        actions = {"delete": "no action", "update": "no action"}
        while self._accept("on"):
            event = self._next().value
            if event not in actions:
                raise self._problem("DELETE or UPDATE")
            if self._accept("cascade"):
                actions[event] = "cascade"
            elif self._accept("set", "null"):
                actions[event] = "set null"
            else:
                self._expect("no", "action")
                actions[event] = "no action"
        return n.References(columns, table, targets, actions["delete"], actions["update"])

    def _drop(self) -> n.Node:
        kind = n.DropTable if self._accept("table") else n.DropIndex
        if kind is n.DropIndex:
            self._expect("index")
        if_exists = self._accept("if", "exists")
        return kind(self._name(), if_exists)

    def _alter(self) -> n.Node:
        self._expect("table")
        table = self._name()
        if self._accept("add"):
            self._accept("column")
            columns, others = [], []
            self._column(columns, others, others, others, others)
            if others:
                raise SyntaxProblem("a new column can only have DEFAULT and NOT NULL")
            return n.AddColumn(table, columns[0])
        if self._accept("drop"):
            self._accept("column")
            return n.DropColumn(table, self._name())
        self._expect("rename")
        if self._accept("to"):
            return n.RenameTable(table, self._name())
        self._accept("column")
        column = self._name()
        self._expect("to")
        return n.RenameColumn(table, column, self._name())

    # Queries

    def query(self) -> n.Query:
        commons, recursive = [], False
        if self._accept("with"):
            recursive = self._accept("recursive")
            while True:
                name = self._name()
                columns = self._names() if self._is_symbol("(") else ()
                self._expect("as")
                self._expect_symbol("(")
                commons.append(n.Common(name, columns, self.query()))
                self._expect_symbol(")")
                if not self._accept_symbol(","):
                    break
        body = self._body()
        order = self._order() if self._accept("order", "by") else ()
        limit = offset = None
        if self._accept("limit"):
            limit = self.expression()
            if self._accept("offset"):
                offset = self.expression()
        return n.Query(body, order, limit, offset, tuple(commons), recursive)

    def _body(self) -> n.Node:
        """INTERSECT binds more tightly than UNION and EXCEPT."""
        left = self._intersection()
        while True:
            if self._accept("union"):
                operator = "union all" if self._accept("all") else "union"
            elif self._accept("except"):
                operator = "except"
            else:
                return left
            left = n.Compound(operator, left, self._intersection())

    def _intersection(self) -> n.Node:
        left = self._core()
        while self._accept("intersect"):
            left = n.Compound("intersect", left, self._core())
        return left

    def _core(self) -> n.Node:
        if self._accept_symbol("("):
            query = self.query()
            self._expect_symbol(")")
            return query
        if self._accept("values"):
            rows = [self._row()]
            while self._accept_symbol(","):
                rows.append(self._row())
            if len({len(row) for row in rows}) > 1:
                raise SyntaxProblem("the rows of VALUES have different lengths")
            return n.Values(tuple(rows))
        self._expect("select")
        distinct = self._accept("distinct")
        if not distinct:
            self._accept("all")
        items = self._items()
        source = self._from() if self._accept("from") else None
        where = self._where()
        group = self._expressions() if self._accept("group", "by") else ()
        having = self.expression() if self._accept("having") else None
        return n.Select(items, source, where, group, having, distinct)

    def _row(self) -> tuple[n.Expression, ...]:
        self._expect_symbol("(")
        row = self._expressions()
        self._expect_symbol(")")
        return row

    def _expressions(self) -> tuple[n.Expression, ...]:
        found = [self.expression()]
        while self._accept_symbol(","):
            found.append(self.expression())
        return tuple(found)

    def _items(self) -> tuple[n.Node, ...]:
        items = []
        while True:
            if self._accept_symbol("*"):
                items.append(n.Star(None))
            elif self._is_name() and [token.value for token in self._tokens[self._position + 1:self._position + 3]
                                      if token.kind == "operator"] == [".", "*"]:
                items.append(n.Star(self._name()))
                self._position += 2
            else:
                items.append(n.Item(self.expression(), self._alias()))
            if not self._accept_symbol(","):
                return tuple(items)

    def _alias(self) -> str | None:
        if self._accept("as") or self._is_name():
            return self._name()
        return None

    def _order(self) -> tuple[n.Order, ...]:
        terms = []
        while True:
            expression, descending, nulls_first = self.expression(), False, None
            if self._accept("desc"):
                descending = True
            else:
                self._accept("asc")
            if self._accept("nulls", "first"):
                nulls_first = True
            elif self._accept("nulls", "last"):
                nulls_first = False
            terms.append(n.Order(expression, descending, nulls_first))
            if not self._accept_symbol(","):
                return tuple(terms)

    def _from(self) -> n.Node:
        left = self._joined()
        while self._accept_symbol(","):
            left = n.Join("cross", left, self._joined(), None)
        return left

    def _joined(self) -> n.Node:
        left = self._source()
        while True:
            if self._accept("cross", "join"):
                left = n.Join("cross", left, self._source(), None)
                continue
            kind = next((word for word in _JOINS if self._is(word)), None)
            if kind:
                self._next()
                self._accept("outer")
                self._expect("join")
            elif self._accept("inner", "join") or self._accept("join"):
                kind = "inner"
            else:
                return left
            right = self._source()
            self._expect("on")
            left = n.Join(kind, left, right, self.expression())

    def _source(self) -> n.Node:
        if self._accept_symbol("("):
            if self._is("select") or self._is("values") or self._is("with"):
                query = self.query()
                self._expect_symbol(")")
                alias = self._alias()
                if alias is None:
                    raise self._problem("a name for the subquery")
                return n.QuerySource(query, alias, self._names() if self._is_symbol("(") else ())
            source = self._from()
            self._expect_symbol(")")
            return source
        name = self._name()
        return n.TableSource(name, self._alias() or name)

    # Expressions, from loose to tight

    def expression(self) -> n.Expression:
        left = self._conjunction()
        while self._accept("or"):
            left = n.Binary("or", left, self._conjunction())
        return left

    def _conjunction(self) -> n.Expression:
        left = self._negation()
        while self._accept("and"):
            left = n.Binary("and", left, self._negation())
        return left

    def _negation(self) -> n.Expression:
        if self._accept("not"):
            return n.Unary("not", self._negation())
        return self._predicate()

    def _predicate(self) -> n.Expression:
        left = self._sum()
        while True:
            if self._is_symbol(*_COMPARISONS):
                left = n.Binary(self._next().value, left, self._sum())
            elif self._accept("is"):
                negated = self._accept("not")
                left = n.Is(left, self._sum(), negated)
            elif self._is("not") or self._is("in") or self._is("like") or self._is("between"):
                left = self._test(left, self._accept("not"))
            else:
                return left

    def _test(self, left: n.Expression, negated: bool) -> n.Expression:
        if self._accept("between"):
            low = self._sum()
            self._expect("and")
            return n.Between(left, low, self._sum(), negated)
        if self._accept("like"):
            pattern = self._sum()
            return n.Like(left, pattern, self._sum() if self._accept("escape") else None, negated)
        self._expect("in")
        self._expect_symbol("(")
        if self._is("select") or self._is("values") or self._is("with"):
            node: n.Expression = n.InQuery(left, self.query(), negated)
        else:
            node = n.InList(left, () if self._is_symbol(")") else self._expressions(), negated)
        self._expect_symbol(")")
        return node

    def _sum(self) -> n.Expression:
        left = self._product()
        while self._is_symbol("+", "-"):
            left = n.Binary(self._next().value, left, self._product())
        return left

    def _product(self) -> n.Expression:
        left = self._concatenation()
        while self._is_symbol("*", "/", "%"):
            left = n.Binary(self._next().value, left, self._concatenation())
        return left

    def _concatenation(self) -> n.Expression:
        left = self._unary()
        while self._accept_symbol("||"):
            left = n.Binary("||", left, self._unary())
        return left

    def _unary(self) -> n.Expression:
        if self._accept_symbol("+"):
            return self._unary()
        if self._accept_symbol("-"):
            if self._token.kind == "number":
                return self._number(-1)
            return n.Unary("-", self._unary())
        return self._primary()

    def _number(self, sign: int = 1) -> n.Literal:
        token = self._next()
        value = sign * token.value
        if isinstance(value, int) and not SMALLEST <= value <= LARGEST or value in (float("inf"), float("-inf")):
            raise SyntaxProblem(f"the number at {token.start} is too large")
        return literal(value)

    def _primary(self) -> n.Expression:
        token = self._token
        if token.kind == "number":
            return self._number()
        if token.kind == "string":
            return literal(self._next().value)
        if self._accept_symbol("?"):
            self.parameters += 1
            return n.Parameter(self.parameters - 1)
        if self._accept_symbol("("):
            if self._is("select") or self._is("values") or self._is("with"):
                node: n.Expression = n.Scalar(self.query())
            else:
                node = self.expression()
            self._expect_symbol(")")
            return node
        if self._accept("null"):
            return NULL
        if self._accept("case"):
            return self._case()
        if self._accept("cast"):
            self._expect_symbol("(")
            operand = self.expression()
            self._expect("as")
            kind = self._kind()
            self._expect_symbol(")")
            return n.Cast(operand, kind)
        if self._accept("exists"):
            self._expect_symbol("(")
            query = self.query()
            self._expect_symbol(")")
            return n.Exists(query)
        if token.kind == "word" and token.value in ("true", "false"):
            self._next()
            return literal(int(token.value == "true"))
        name = self._name()
        if token.kind == "word" and self._accept_symbol("("):
            return self._call(name)
        if self._accept_symbol("."):
            return n.Column(name, self._name())
        return n.Column(None, name)

    def _case(self) -> n.Expression:
        operand = None if self._is("when") else self.expression()
        branches = []
        while self._accept("when"):
            condition = self.expression()
            self._expect("then")
            branches.append((condition, self.expression()))
        if not branches:
            raise self._problem("WHEN")
        otherwise = self.expression() if self._accept("else") else None
        self._expect("end")
        return n.Case(operand, tuple(branches), otherwise)

    def _call(self, name: str) -> n.Expression:
        star = distinct = False
        arguments: tuple[n.Expression, ...] = ()
        if self._accept_symbol("*"):
            star = True
        elif not self._is_symbol(")"):
            distinct = self._accept("distinct")
            arguments = self._expressions()
        self._expect_symbol(")")
        condition = window = None
        if self._accept("filter"):
            self._expect_symbol("(")
            self._expect("where")
            condition = self.expression()
            self._expect_symbol(")")
        if self._accept("over"):
            window = self._window()
        return n.Call(name, arguments, star, distinct, condition, window)

    def _window(self) -> n.Window:
        self._expect_symbol("(")
        partition = self._expressions() if self._accept("partition", "by") else ()
        order = self._order() if self._accept("order", "by") else ()
        # Without a frame, a row sees everything up to its last equal in the order.
        frame = n.Frame("range", None, 0)
        if self._is("rows") or self._is("range"):
            unit = self._next().value
            if self._accept("between"):
                start = self._bound()
                self._expect("and")
                end = self._bound()
            else:
                start, end = self._bound(), ("current", 0)
            if start == ("following", None) or end == ("preceding", None):
                raise SyntaxProblem("the frame of the window is upside down")
            if unit == "range" and any(offset for _, offset in (start, end)):
                raise SyntaxProblem("RANGE cannot count rows")
            frame = n.Frame(unit, start[1], end[1])
        self._expect_symbol(")")
        return n.Window(partition, order, frame)

    def _bound(self) -> tuple[str, int | None]:
        if self._accept("current", "row"):
            return "current", 0
        if self._accept("unbounded"):
            offset = None
        else:
            if self._token.kind != "number" or not isinstance(self._token.value, int):
                raise self._problem("a number of rows")
            offset = self._next().value
        if self._accept("preceding"):
            return "preceding", offset and -offset
        self._expect("following")
        return "following", offset


def parse(sql: str) -> tuple[n.Node, int]:
    """One statement and the number of its parameters."""
    parser = Parser(sql)
    return parser.statement(), parser.parameters


def parse_expression(sql: str) -> n.Expression:
    """An expression as render() has written it."""
    parser = Parser(sql)
    return parser.expression()
