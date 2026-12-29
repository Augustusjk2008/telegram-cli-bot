"""Decides how a query is executed."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from . import nodes as n
from .binder import (
    Binder, Level, Name, Scope, conjunction, conjuncts, is_aggregate, moved, slots, without_aggregates,
)
from .catalog import Catalog, IndexInfo, TableInfo
from .errors import AmbiguousName, Grouping, SyntaxProblem, UnknownName, Unsupported
from .expressions import Function, Plan, Slot, compile_expression, compile_test
from .operators import (
    Access, Aggregate, Combination, Common, Distinct, Filter, Group, Join, Limit, OneRow, Operator, Project,
    Recursion, Sort, SortTerm, TableScan, ValueRows, WindowCall, Windows,
)
from .values import truth

Commons = dict[str, Common]

_MIRRORED = {"=": "=", "<": ">", "<=": ">=", ">": "<", ">=": "<="}


@dataclass
class _Leaf:
    """A table or a query in FROM."""

    names: list[Name]
    build: Callable[[list[n.Expression]], Operator]  # From conditions for its rows.
    start: int = 0

    @property
    def stop(self) -> int:
        return self.start + len(self.names)


@dataclass
class _Joined:
    kind: str
    left: Any
    right: Any
    names: list[Name]
    condition: list[n.Expression]

    @property
    def start(self) -> int:
        return self.left.start

    @property
    def stop(self) -> int:
        return self.right.stop


class Planner:
    def __init__(self, catalog: Catalog) -> None:
        self._catalog = catalog
        self.tables: set[int] = set()  # The tables that are read.

    def statement(self, node: n.Node) -> Any:
        from .changes import plan_change

        if isinstance(node, n.Query):
            return self.query(node, Level(None), {})
        return plan_change(self, self._catalog, node)

    # Queries

    def query(self, node: n.Query, level: Level, commons: Commons) -> Plan:
        commons = self._commons(node, commons)
        limit = tuple(self._constant(part, level, commons) for part in (node.limit, node.offset))
        if isinstance(node.body, n.Select):
            operator, names = self._select(node.body, level, commons, node.order)
        else:
            operator, names = self._body(node.body, level, commons)
            if node.order:
                terms = [SortTerm(compile_expression(Slot(_output(term.expression, names))), term.descending,
                                  term.nulls_first) for term in node.order]
                operator = Sort(operator, terms)
        if limit != (None, None):
            operator = Limit(operator, *limit)
        return Plan(operator, tuple(names))

    def _constant(self, node: n.Expression | None, level: Level, commons: Commons) -> Function | None:
        if node is None:
            return None
        return compile_expression(without_aggregates(self._bind(node, Scope(level, []), commons), "LIMIT"))

    def bind(self, node: n.Expression, scope: Scope) -> n.Expression:
        return self._bind(node, scope, {})

    def outputs(self, items: tuple[n.Node, ...], scope: Scope) -> tuple[tuple[str, ...], list[n.Expression]]:
        """Names and expressions of what RETURNING lists."""
        expanded = _expanded(items, scope.names)
        return (tuple(_name(item, place) for place, item in enumerate(expanded)),
                [self.bind(item.expression, scope) for item in expanded])

    def _bind(self, node: n.Expression, scope: Scope, commons: Commons) -> n.Expression:
        def subquery(query: n.Query, around: Scope) -> tuple:
            level = Level(around)
            plan = self.query(query, level, commons)
            return plan, tuple(level.arguments)

        return Binder(scope, subquery).bind(node)

    def _body(self, node: n.Node, level: Level, commons: Commons) -> tuple[Operator, list[str]]:
        if isinstance(node, n.Query):
            plan = self.query(node, level, commons)
            return plan.operator, list(plan.names)
        if isinstance(node, n.Select):
            return self._select(node, level, commons, ())
        if isinstance(node, n.Values):
            scope = Scope(level, [])
            rows = [[compile_expression(without_aggregates(self._bind(value, scope, commons), "VALUES"))
                     for value in row] for row in node.rows]
            return ValueRows(rows), [f"column{place + 1}" for place in range(len(rows[0]))]
        left, names = self._body(node.left, level, commons)
        right, others = self._body(node.right, level, commons)
        if len(names) != len(others):
            raise SyntaxProblem(f"both sides of {node.operator.upper()} need the same number of columns")
        return Combination(node.operator, left, right), names

    def _commons(self, node: n.Query, commons: Commons) -> Commons:
        """The common table expressions that this query can use. They do not see the queries around it."""
        for item in node.commons:
            common = Common(item.name)
            if node.recursive and _uses(item.query, item.name):
                self._recursive(item, common, commons)
            else:
                plan = self.query(item.query, Level(None), commons)
                common.source, common.names = plan.operator, item.columns or plan.names
                _same_length(item.columns, plan.names)
            commons = {**commons, item.name: common}
        return commons

    def _recursive(self, item: n.Common, common: Common, commons: Commons) -> None:
        query = item.query
        body = query.body
        if not isinstance(body, n.Compound) or body.operator not in ("union", "union all") or query.order \
                or query.limit or query.commons or _uses(body.left, item.name):
            raise Unsupported("a recursive query is START UNION [ALL] STEP")
        if not isinstance(body.right, n.Select) or _uses(body.right, item.name) != 1 \
                or not _in_from(body.right.source, item.name):
            raise Unsupported("the step of a recursive query reads the last rows once, in FROM")
        start, names = self._body(body.left, Level(None), commons)
        _same_length(item.columns, names)
        common.names = item.columns or tuple(names)
        step, others = self._body(body.right, Level(None), {**commons, item.name: common})
        _same_length(tuple(names), others)
        common.source = Recursion(common, start, step, body.operator == "union")

    # FROM

    def _tree(self, node: n.Node, start: int, level: Level, commons: Commons) -> Any:
        if isinstance(node, n.Join):
            left = self._tree(node.left, start, level, commons)
            right = self._tree(node.right, left.stop, level, commons)
            names = left.names + right.names
            shared = {name.table for name in left.names} & {name.table for name in right.names}
            if shared:
                raise AmbiguousName(f"{shared.pop()} is there twice in FROM")
            condition = []
            if node.condition is not None:
                condition = conjuncts(without_aggregates(
                    self._bind(node.condition, Scope(level, names, start), commons), "ON"))
            return _Joined(node.kind, left, right, names, condition)
        if isinstance(node, n.QuerySource):
            plan = self.query(node.query, level, commons)
            _same_length(node.columns, plan.names)
            names = [Name(node.alias, name) for name in node.columns or plan.names]
            return _Leaf(names, lambda parts: _filtered(plan.operator, parts), start)
        if node.name in commons:
            common = commons[node.name]
            return _Leaf([Name(node.alias, name) for name in common.names], lambda parts: _filtered(common, parts),
                         start)
        table = self._catalog.table(node.name)
        self.tables.add(table.id)
        return _Leaf(table_names(table, node.alias), lambda parts: self.scan(table, parts), start)

    def _build(self, tree: Any, parts: list[n.Expression]) -> Operator:
        """The rows of a part of FROM for which these conditions of WHERE are true."""
        if isinstance(tree, _Leaf):
            return tree.build([moved(part, -tree.start) for part in parts])
        kind, left, right = tree.kind, [], []
        here, above = [], []
        for part in parts:
            side = _side(part, tree)
            if side == "left" and kind in ("inner", "cross", "left"):
                left.append(part)
            elif side == "right" and kind in ("inner", "cross", "right"):
                right.append(part)
            else:
                (here if kind in ("inner", "cross") else above).append(part)
        # A condition of ON decides which rows fit together. It must not remove rows of a side that is kept.
        for part in tree.condition:
            side = _side(part, tree)
            if side == "left" and kind in ("inner", "right"):
                left.append(part)
            elif side == "right" and kind in ("inner", "left"):
                right.append(part)
            else:
                here.append(part)
        operator = self._join(tree, here, self._build(tree.left, left), self._build(tree.right, right))
        return _filtered(operator, [moved(part, -tree.start) for part in above])

    @staticmethod
    def _join(tree: _Joined, parts: list[n.Expression], left: Operator, right: Operator) -> Operator:
        left_key, right_key, rest = [], [], []
        for part in parts:
            if isinstance(part, n.Binary) and part.operator == "=":
                sides = _side(part.left, tree), _side(part.right, tree)
                if sides in (("left", "right"), ("right", "left")):
                    first, second = (part.left, part.right) if sides[0] == "left" else (part.right, part.left)
                    left_key.append(compile_expression(moved(first, -tree.left.start)))
                    right_key.append(compile_expression(moved(second, -tree.right.start)))
                    continue
            rest.append(moved(part, -tree.start))
        whole = conjunction(rest)
        return Join(tree.kind, left, right, (len(tree.left.names), len(tree.right.names)),
                    None if whole is None else compile_test(whole), left_key, right_key)

    def scan(self, table: TableInfo, parts: list[n.Expression]) -> TableScan:
        whole = conjunction(parts)
        condition = None if whole is None else compile_test(whole)
        return TableScan(table, condition, self._access(table, parts))

    def _access(self, table: TableInfo, parts: list[n.Expression]) -> Access | None:
        """The index that narrows the rows down best."""
        equal: dict[int, list] = {}
        low: dict[int, tuple] = {}
        high: dict[int, tuple] = {}
        for part in parts:
            _collect(part, equal, low, high)
        best, best_score = None, (0, False, False)
        for index in table.indexes:
            if not self._covers(index, table, parts):
                continue
            prefix = []
            for slot in index.slots:
                if slot not in equal:
                    break
                prefix.append(equal[slot])
            following = index.slots[len(prefix)] if len(prefix) < len(index.slots) else None
            bounds = low.get(following), high.get(following)
            score = len(prefix), bounds != (None, None), index.unique
            if score[:2] > (0, False) and score > best_score:
                best, best_score = Access(index, prefix, *bounds), score
        return best

    def _covers(self, index: IndexInfo, table: TableInfo, parts: list[n.Expression]) -> bool:
        """Whether every row for which the conditions are true is in the index."""
        if index.where is None:
            return True
        scope = Scope(Level(None), table_names(table, table.name))
        return all(part in parts for part in conjuncts(self._bind(index.where, scope, {})))

    # SELECT

    def _select(self, node: n.Select, level: Level, commons: Commons,
                order: tuple[n.Order, ...]) -> tuple[Operator, list[str]]:
        tree = None if node.source is None else self._tree(node.source, 0, level, commons)
        scope = Scope(level, tree.names if tree else [])
        items = _expanded(node.items, scope.names)
        outputs = [self._bind(item.expression, scope, commons) for item in items]
        names = [_name(item, place) for place, item in enumerate(items)]
        where = []
        if node.where is not None:
            where = conjuncts(without_aggregates(self._bind(node.where, scope, commons), "WHERE"))
        keys = [without_aggregates(self._group_key(term, items, outputs, scope, commons), "GROUP BY")
                for term in node.group]
        having = None
        if node.having is not None:
            having = self._bind(_with_names(node.having, items, scope), scope, commons)
        terms = [n.Order(self._order_key(term.expression, items, names, outputs, scope, commons), term.descending,
                         term.nulls_first) for term in order]

        operator = self._build(tree, where) if tree else _filtered(OneRow(), where)
        everything = [*outputs, *([having] if having is not None else []), *(term.expression for term in terms)]
        grouped = bool(keys) or having is not None or any(
            is_aggregate(part) for whole in everything for part in n.walk(whole))
        width = len(scope.names)
        if grouped:
            group = _Grouping(keys)
            outputs = [group.rewrite(output) for output in outputs]
            having = None if having is None else group.rewrite(having)
            terms = [n.Order(group.rewrite(term.expression), term.descending, term.nulls_first) for term in terms]
            operator = Group(operator, [compile_expression(key) for key in keys], group.compiled())
            width = len(keys) + len(group.calls)
            if having is not None:
                operator = Filter(operator, compile_test(without_aggregates(having, "HAVING")))
        windows = _WindowCalls(width)
        outputs = [windows.rewrite(output) for output in outputs]
        terms = [n.Order(windows.rewrite(term.expression), term.descending, term.nulls_first) for term in terms]
        if windows.calls:
            operator = Windows(operator, windows.compiled())
        simple = isinstance(tree, _Leaf) and not grouped and not windows.calls and not node.distinct
        functions = [compile_expression(output) for output in outputs]
        if node.distinct:
            operator = Distinct(Project(operator, functions))
            if any(term.expression not in outputs for term in terms):
                raise Unsupported("with DISTINCT, ORDER BY can only use what is selected")
            terms = [n.Order(Slot(outputs.index(term.expression)), term.descending, term.nulls_first)
                     for term in terms]
        if terms and not (simple and isinstance(operator, TableScan) and self._in_order(operator, terms)):
            operator = Sort(operator, [_sort_term(term) for term in terms])
        return (operator if node.distinct else Project(operator, functions)), names

    def _group_key(self, term: n.Expression, items: list[n.Item], outputs: list[n.Expression], scope: Scope,
                   commons: Commons) -> n.Expression:
        if isinstance(term, n.Literal) and term.kind == "INTEGER":
            return outputs[_place(term.value, len(outputs))]
        return self._bind(_with_names(term, items, scope), scope, commons)

    def _order_key(self, term: n.Expression, items: list[n.Item], names: list[str], outputs: list[n.Expression],
                   scope: Scope, commons: Commons) -> n.Expression:
        """A name alone means a column of the result, if there is one."""
        if isinstance(term, n.Literal) and term.kind == "INTEGER":
            return outputs[_place(term.value, len(outputs))]
        if isinstance(term, n.Column) and term.table is None:
            found = {outputs[place] for place, item in enumerate(items)
                     if names[place] == term.name and (item.alias or isinstance(item.expression, n.Column))}
            if len(found) > 1:
                raise AmbiguousName(f"{term.name} is ambiguous in ORDER BY")
            if found:
                return found.pop()
        return self._bind(term, scope, commons)

    def _in_order(self, scan: TableScan, terms: list[n.Order]) -> bool:
        """Let an index bring the rows in this order, if that is possible."""
        if not all(isinstance(term.expression, Slot) and term.nulls_first is None for term in terms) \
                or len({term.descending for term in terms}) > 1:
            return False
        wanted = [term.expression.index for term in terms]
        access = scan.access
        if access is not None:
            if any(len(values) > 1 for values in access.equal):
                return False
            bound = access.index.slots[:len(access.equal)]
            wanted = [slot for slot in wanted if slot not in bound]
            if tuple(wanted) != access.index.slots[len(bound):len(bound) + len(wanted)]:
                return False
        else:
            index = next((index for index in scan.table.indexes
                          if index.where is None and list(index.slots[:len(wanted)]) == wanted), None)
            if index is None:
                return False
            access = scan.access = Access(index, [])
        access.reverse = terms[0].descending
        return True


class _Grouping:
    """Expressions after GROUP BY: their rows have the keys and then the results of the aggregates."""

    def __init__(self, keys: list[n.Expression]) -> None:
        self._keys = keys
        self.calls: list[n.Call] = []

    def rewrite(self, node: n.Expression) -> n.Expression:
        if node in self._keys:
            return Slot(self._keys.index(node))
        if is_aggregate(node):
            for argument in (*node.arguments, *([node.filter] if node.filter else [])):
                without_aggregates(argument, "an aggregate")
            if node not in self.calls:
                self.calls.append(node)
            return Slot(len(self._keys) + self.calls.index(node))
        if isinstance(node, Slot):
            raise Grouping("a column has to be in GROUP BY or in an aggregate")
        return n.rebuild(node, self.rewrite)

    def compiled(self) -> list[Aggregate]:
        return [Aggregate(call.name, call.distinct, _arguments(call), _condition(call)) for call in self.calls]


class _WindowCalls:
    """Expressions after the windows: their rows have one more value for each call."""

    def __init__(self, width: int) -> None:
        self._width = width
        self.calls: list[n.Call] = []

    def rewrite(self, node: n.Expression) -> n.Expression:
        if isinstance(node, n.Call) and node.window is not None:
            for part in n.walk(node):
                if part is not node and isinstance(part, n.Call) and part.window is not None:
                    raise Grouping(f"{part.name} cannot be used in a window")
            if node not in self.calls:
                self.calls.append(node)
            return Slot(self._width + self.calls.index(node))
        return n.rebuild(node, self.rewrite)

    def compiled(self) -> list[WindowCall]:
        return [WindowCall(call.name, _arguments(call), _condition(call),
                           [compile_expression(part) for part in call.window.partition],
                           [_sort_term(term) for term in call.window.order], call.window.frame.unit,
                           call.window.frame.start, call.window.frame.end) for call in self.calls]


def _arguments(call: n.Call) -> list[Function]:
    if call.star:
        return [lambda row, args, run: 1]
    return [compile_expression(argument) for argument in call.arguments]


def _condition(call: n.Call) -> Function | None:
    return None if call.filter is None else compile_test(call.filter)


def _sort_term(term: n.Order) -> SortTerm:
    return SortTerm(compile_expression(term.expression), term.descending, term.nulls_first)


def _filtered(operator: Operator, parts: list[n.Expression]) -> Operator:
    whole = conjunction(parts)
    return operator if whole is None else Filter(operator, compile_test(whole))


def _side(node: n.Expression, tree: _Joined) -> str | None:
    """The side of a join on which the expression depends, if it is only one."""
    used = slots(node)
    if not used:
        return None
    if max(used) < tree.right.start:
        return "left"
    return "right" if min(used) >= tree.right.start else None


def _collect(part: n.Expression, equal: dict, low: dict, high: dict) -> None:
    """Notes what a condition says about a column, if it compares it with something that is the same for all rows."""
    if isinstance(part, n.Binary) and part.operator in _MIRRORED:
        for slot, symbol, other in ((part.left, part.operator, part.right),
                                    (part.right, _MIRRORED[part.operator], part.left)):
            if isinstance(slot, Slot) and not slots(other):
                bound = compile_expression(other)
                if symbol == "=":
                    equal.setdefault(slot.index, [(bound, False)])
                elif symbol in ("<", "<="):
                    high.setdefault(slot.index, (bound, symbol == "<="))
                else:
                    low.setdefault(slot.index, (bound, symbol == ">="))
                return
    elif isinstance(part, n.Is) and not part.negated and isinstance(part.left, Slot) and not slots(part.right):
        equal.setdefault(part.left.index, [(compile_expression(part.right), True)])
    elif isinstance(part, n.InList) and not part.negated and isinstance(part.operand, Slot) \
            and not any(map(slots, part.items)):
        equal.setdefault(part.operand.index, [(compile_expression(item), False) for item in part.items])
    elif isinstance(part, n.Between) and not part.negated and isinstance(part.operand, Slot) \
            and not slots(part.low) and not slots(part.high):
        low.setdefault(part.operand.index, (compile_expression(part.low), True))
        high.setdefault(part.operand.index, (compile_expression(part.high), True))


def _uses(node: Any, name: str) -> int:
    """How often a table is named, also in subqueries."""
    if isinstance(node, n.TableSource):
        return int(node.name == name)
    if isinstance(node, n.Node):
        return sum(_uses(value, name) for value in vars(node).values())
    return sum(_uses(value, name) for value in node) if isinstance(node, tuple) else 0


def _in_from(node: n.Node | None, name: str) -> bool:
    if isinstance(node, n.Join):
        return _in_from(node.left, name) or _in_from(node.right, name)
    return isinstance(node, n.TableSource) and node.name == name


def _same_length(given: tuple[str, ...], names: Iterable[str]) -> None:
    if given and len(given) != len(tuple(names)):
        raise SyntaxProblem("the list of names does not fit the columns")


def _place(position: int, count: int) -> int:
    if not 1 <= position <= count:
        raise UnknownName(f"there is no column {position} in the result")
    return position - 1


def _output(node: n.Expression, names: list[str]) -> int:
    if isinstance(node, n.Literal) and node.kind == "INTEGER":
        return _place(node.value, len(names))
    if isinstance(node, n.Column) and node.table is None and node.name in names:
        if names.count(node.name) > 1:
            raise AmbiguousName(f"{node.name} is ambiguous in ORDER BY")
        return names.index(node.name)
    raise UnknownName("here, ORDER BY can only use the columns of the result")


def _expanded(items: tuple[n.Node, ...], names: list[Name]) -> list[n.Item]:
    """The items of a SELECT without *."""
    found = []
    for item in items:
        if isinstance(item, n.Item):
            found.append(item)
            continue
        columns = [n.Item(Slot(place), name.column) for place, name in enumerate(names)
                   if name.column is not None and item.table in (None, name.table) and not name.qualified]
        if not columns:
            raise UnknownName("there is nothing that * could stand for")
        found += columns
    return found


def _name(item: n.Item, place: int) -> str:
    if item.alias is not None:
        return item.alias
    return item.expression.name if isinstance(item.expression, n.Column) else f"column{place + 1}"


def _with_names(node: n.Expression, items: list[n.Item], scope: Scope) -> n.Expression:
    """Replace names that are not columns of the tables, but of the result."""
    if isinstance(node, n.Column) and node.table is None and scope.find(None, node.name) is None:
        return next((item.expression for item in items if item.alias == node.name), node)
    return n.rebuild(node, lambda child: _with_names(child, items, scope))


def table_names(table: TableInfo, alias: str) -> list[Name]:
    names = [Name(alias, None)] * table.width
    for column in table.columns:
        names[column.slot] = Name(alias, column.name)
    return names


def compile_condition(node: n.Expression, table: TableInfo) -> Callable[[tuple], bool | None]:
    """A condition of the schema, for the stored rows of the table."""
    def refuse(*_: object) -> tuple:
        raise Unsupported("a subquery in the schema")

    bound = Binder(Scope(Level(None), table_names(table, table.name)), refuse).bind(node)
    function = compile_expression(without_aggregates(bound, "the schema"))
    return lambda values: truth(function(values, (), None))
