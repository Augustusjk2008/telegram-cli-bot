"""What is wrong in the project that a model gets. Each fault contradicts a rule of the documents."""

FAULTS = {
    # The language
    "not_binds_tightly": [("parser.py", '''\
        left = self._negation()
        while self._accept("and"):
            left = n.Binary("and", left, self._negation())
        return left

    def _negation(self) -> n.Expression:
        if self._accept("not"):
            return n.Unary("not", self._negation())
        return self._predicate()
''', '''\
        left = self._predicate()
        while self._accept("and"):
            left = n.Binary("and", left, self._predicate())
        return left
'''), ("parser.py", '''\
    def _unary(self) -> n.Expression:
''', '''\
    def _unary(self) -> n.Expression:
        if self._accept("not"):
            return n.Unary("not", self._unary())
''')],
    "intersect_from_left": [("parser.py", '''\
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
''', '''\
        left = self._core()
        while True:
            if self._accept("union"):
                operator = "union all" if self._accept("all") else "union"
            elif self._is("intersect") or self._is("except"):
                operator = self._next().value
            else:
                return left
            left = n.Compound(operator, left, self._core())
''')],
    "frame_of_rows": [("parser.py", '''\
        # Without a frame, a row sees everything up to its last equal in the order.
        frame = n.Frame("range", None, 0)
''', '''\
        # Without a frame, a row sees everything up to itself.
        frame = n.Frame("rows", None, 0)
''')],
    # Values
    "division_rounds_down": [("values.py", '''\
    if operator == "%":
        rest = abs(a) % abs(b)
        return -rest if a < 0 else rest
    if whole:
        quotient = abs(a) // abs(b)
        return checked(quotient if (a < 0) == (b < 0) else -quotient)
    return checked(a / b)
''', '''\
    if operator == "%":
        return a % b
    return checked(a // b if whole else a / b)
''')],
    "compared_as_reals": [("values.py", '''\
        return 1 if isinstance(a, str) else -1
    return (a > b) - (a < b)
''', '''\
        return 1 if isinstance(a, str) else -1
    if isinstance(a, float) or isinstance(b, float):
        a, b = float(a), float(b)
    return (a > b) - (a < b)
''')],
    "point_is_no_line_feed": [("values.py", "re.IGNORECASE | re.ASCII | re.DOTALL)", "re.IGNORECASE | re.ASCII)")],
    "halves_to_even": [("values.py", '''\
    """Halves go away from zero."""
    if value is None or digits is None:
        return None
    _numbers(value, digits)
    unit = Decimal(1).scaleb(-min(max(int(digits), 0), 15))
    return float(Decimal(value).quantize(unit, context=_EXACT))
''', '''\
    if value is None or digits is None:
        return None
    _numbers(value, digits)
    return float(round(value, min(max(int(digits), 0), 15)))
'''), ("values.py", "from decimal import ROUND_HALF_UP, Context, Decimal\n", ""),
                       ("values.py", "_EXACT = Context(prec=1200, rounding=ROUND_HALF_UP)\n", "")],
    "negated_too_large": [("values.py", "    return checked(-value)\n", "    return -value\n")],
    "short_reals": [("values.py", '''\
    return str(value) if isinstance(value, int) else repr(value)
''', '''\
    if isinstance(value, int):
        return str(value)
    text = f"{value:.15g}"
    return text if "." in text or "e" in text else text + ".0"
''')],
    "trims_everything": [("functions.py", 'def trim(value: Any, characters: Any = " ") -> str:',
                          "def trim(value: Any, characters: Any = None) -> str:")],
    "count_from_the_text": [("functions.py", '''\
        first += len(text) + 1
    last = len(text) if count is None else first + max(_whole(count), 0) - 1
    return text[max(first, 1) - 1:max(last, 0)]
''', '''\
        first += len(text) + 1
    first = max(first, 1)
    last = len(text) if count is None else first + max(_whole(count), 0) - 1
    return text[first - 1:last]
''')],
    # Conditions
    "between_stops_at_null": [("expressions.py", '''\
        if above == -1 or below == 1:  # That decides, whatever the other bound is.
            return int(inverted)
        return None if above is None or below is None else int(not inverted)
''', '''\
        if above is None or below is None:
            return None
        return int((above >= 0 and below <= 0) is not inverted)
''')],
    "null_in_nothing": [("expressions.py", '''\
        value = operand(row, args, run)
        results = [compare(value, item(row, args, run)) for item in items]
''', '''\
        value = operand(row, args, run)
        if value is None:
            return None
        results = [compare(value, item(row, args, run)) for item in items]
'''), ("expressions.py", '''\
        return _membership(value is not None and value in members, bool(members) and (value is None or None in members),
                           inverted)
''', '''\
        if value is None:
            return None
        return _membership(value in members, None in members, inverted)
''')],
    "same_for_both_types": [("expressions.py", "        key = (plan, values, tuple(map(type, values)))\n",
                             "        key = (plan, values)\n")],
    "remembers_for_ever": [("expressions.py", '''\
    result = {"scalar": _scalar, "exists": _exists, "in": _members}[node.form]

    def remembered(row: tuple, args: tuple, run: Run) -> Any:
        """The same arguments give the same result while the statement runs."""
''', '''\
    result = {"scalar": _scalar, "exists": _exists, "in": _members}[node.form]
    constant: dict = {}  # Without arguments, there is only one result.

    def remembered(row: tuple, args: tuple, run: Run) -> Any:
        """The same arguments give the same result."""
'''), ("expressions.py", '''\
        if key not in run.memo:
            run.memo[key] = result(plan.operator.rows(values, run))
        return run.memo[key]
''', '''\
        memo = run.memo if arguments else constant
        if key not in memo:
            memo[key] = result(plan.operator.rows(values, run))
        return memo[key]
''')],
    "case_finds_null": [("expressions.py", "            if compare(value, candidate(row, args, run)) == 0:\n",
                         "            if value == candidate(row, args, run):\n")],
    "null_decides_first": [("expressions.py", '''\
            if first is decisive:
                return int(decisive)
''', '''\
            if first is None:
                return None
            if first is decisive:
                return int(decisive)
'''), ("expressions.py", "            return None if first is None or second is None else int(not decisive)\n",
       "            return None if second is None else int(not decisive)\n")],
    "sums_as_they_come": [("aggregates.py", '''\
class Sum:
    """Adds up exactly and rounds once, so the order of the rows makes no difference."""

    def __init__(self) -> None:
        self._total = 0  # In units of 2 ** -1074. Every number is a multiple of that.
        self._count = 0
        self._real = False
''', '''\
class Sum:
    def __init__(self) -> None:
        self._total: Any = 0
        self._count = 0
'''), ("aggregates.py", '''\
        numerator, denominator = value.as_integer_ratio()
        self._total += numerator * (_UNIT // denominator)
        self._count += 1
        self._real = self._real or isinstance(value, float)

    def result(self) -> Any:
        if not self._count:
            return None
        return self._divided(1) if self._real else checked(self._total // _UNIT)

    def _divided(self, count: int) -> float:
        try:
            return self._total / (_UNIT * count)
        except OverflowError:
            raise Overflow("real number out of range") from None


class Average(Sum):
    def result(self) -> float | None:
        return self._divided(self._count) if self._count else None
''', '''\
        self._total = checked(self._total + value)
        self._count += 1

    def result(self) -> Any:
        return self._total if self._count else None


class Average(Sum):
    def result(self) -> float | None:
        return self._total / self._count if self._count else None
'''), ("aggregates.py", "from .errors import Overflow, TypeProblem\n", "from .errors import TypeProblem\n"),
                          ("aggregates.py", "_UNIT = 2**1074\n\n\n", "\n")],
    # Queries
    "where_below_full_join": [("planner.py", '''\
            if side == "left" and kind in ("inner", "cross", "left"):
                left.append(part)
            elif side == "right" and kind in ("inner", "cross", "right"):
                right.append(part)
''', '''\
            if side == "left" and kind != "right":
                left.append(part)
            elif side == "right" and kind != "left":
                right.append(part)
''')],
    "on_removes_rows": [("planner.py", '''\
        # A condition of ON decides which rows fit together. It must not remove rows of a side that is kept.
        for part in tree.condition:
            side = _side(part, tree)
            if side == "left" and kind in ("inner", "right"):
                left.append(part)
            elif side == "right" and kind in ("inner", "left"):
                right.append(part)
''', '''\
        # What a condition of ON says about one side can be checked before the join.
        for part in tree.condition:
            side = _side(part, tree)
            if side == "left" and kind != "full":
                left.append(part)
            elif side == "right" and kind != "full":
                right.append(part)
''')],
    "null_keys_meet": [("operators.py", "        return () if None in key else buckets.get(key, ())\n",
                        "        return buckets.get(key, ())\n")],
    "part_of_the_condition": [("planner.py", "        return all(part in parts for part in conjuncts(",
                               "        return any(part in parts for part in conjuncts(")],
    "looks_twice": [("operators.py", '''\
            choices.append(sorted({sort_key(value) for value, null in values if value is not None or null}))
''', '''\
            choices.append([sort_key(value) for value, null in values if value is not None or null])
''')],
    "any_direction": [("planner.py", '''\
        if not all(isinstance(term.expression, Slot) and term.nulls_first is None for term in terms) \\
                or len({term.descending for term in terms}) > 1:
            return False
''', '''\
        if not all(isinstance(term.expression, Slot) for term in terms):
            return False
''')],
    "order_of_the_list": [("planner.py", '''\
            if any(len(values) > 1 for values in access.equal):
                return False
''', "")],
    "source_before_result": [("planner.py", '''\
        """A name alone means a column of the result, if there is one."""
''', '''\
        """A name alone can also mean a column of the result."""
'''), ("planner.py", '''\
        if isinstance(term, n.Column) and term.table is None:
            found = {''', '''\
        if isinstance(term, n.Column) and term.table is None and scope.find(None, term.name) is None:
            found = {''')],
    "result_before_source": [("planner.py", '''\
    """Replace names that are not columns of the tables, but of the result."""
    if isinstance(node, n.Column) and node.table is None and scope.find(None, node.name) is None:
''', '''\
    """Replace names of the result."""
    if isinstance(node, n.Column) and node.table is None:
''')],
    "first_of_two_names": [("binder.py", "        if len(places) > 1:\n",
                            "        if len({self.names[place].table for place in places}) > 1:\n")],
    "forgets_older_rows": [("operators.py", "            found = self._new(self.step.rows((), run), seen)\n",
                            "            found = self._new(self.step.rows((), run), set(found))\n")],
    "adds_up_again": [("operators.py", '''\
        target, done, result = accumulator(self.name, False), 0, None
        for start, end in frames:
            if self.start is not None:
                target, done = accumulator(self.name, False), start
            # A frame that begins with the partition only grows.
            fresh = done <= end or done == start
            while done <= end:
                aggregate.feed(target, rows[done], args, run)
                done += 1
            if fresh:
                result = target.result()
            yield result
''', '''\
        for start, end in frames:
            target = accumulator(self.name, False)
            for position in range(start, end + 1):
                aggregate.feed(target, rows[position], args, run)
            yield target.result()
''')],
    "only_from_left_to_right": [("planner.py", '''\
                sides = _side(part.left, tree), _side(part.right, tree)
                if sides in (("left", "right"), ("right", "left")):
                    first, second = (part.left, part.right) if sides[0] == "left" else (part.right, part.left)
                    left_key.append(compile_expression(moved(first, -tree.left.start)))
                    right_key.append(compile_expression(moved(second, -tree.right.start)))
''', '''\
                if (_side(part.left, tree), _side(part.right, tree)) == ("left", "right"):
                    left_key.append(compile_expression(moved(part.left, -tree.left.start)))
                    right_key.append(compile_expression(moved(part.right, -tree.right.start)))
''')],
    "opposite_comparison": [("planner.py", '_MIRRORED = {"=": "=", "<": ">", "<=": ">=", ">": "<", ">=": "<="}\n',
                             '_MIRRORED = {"=": "=", "<": ">=", "<=": ">", ">": "<=", ">=": "<"}\n')],
    # Rows and indexes
    "believes_the_index": [("heap.py", '''\
index has an entry for every key that some version of a row has, so whoever finds a row through an index has to look
whether the version it sees really has this key.
''', '''\
index has an entry for every key that some version of a row has.
'''), ("heap.py", '''\
        chosen = self.indexes[index]
        for key, number in chosen.tree.scan(low, high, reverse):
            values = self.rows[number].seen(transaction, command)
            if values is not None and chosen.key(values) == key:
''', '''\
        for _, number in self.indexes[index].tree.scan(low, high, reverse):
            values = self.rows[number].seen(transaction, command)
            if values is not None:
''')],
    "wrong_bound_goes": [("tree.py", "                del branch.bounds[max(position - 1, 0)]\n",
                          "                del branch.bounds[position - 1]\n")],
    "last_version_is_enough": [("heap.py", '''\
        """Remove the versions that nobody can see who sees everything up to this commit."""
''', '''\
        """Remove the versions that have been replaced, and rows that are gone."""
'''), ("heap.py", '''\
                     if row.versions[position].writer.commit is not None
                     and row.versions[position].writer.commit <= horizon), 0)
''', '''\
                     if row.versions[position].writer.commit is not None), 0)
''')],
    "asks_the_newest_version": [("heap.py", '''\
            if key is not None and all(index.key(other.values) != key for other in row.versions):
''', '''\
            if key is not None and (not row.versions or index.key(row.versions[-1].values) != key):
''')],
    "sees_its_own_command": [("heap.py", '''\
        """What the transaction sees, of its own changes only those before the command."""
''', '''\
        """What the transaction sees."""
'''), ("heap.py", "                if version.command < command:\n", "                if version.command <= command:\n")],
    "new_column_is_null": [("heap.py", "        self._fillers = table.fillers\n", "        self._width = table.width\n"),
                           ("heap.py", '''\
        if len(values) < len(self._fillers):
            values = values + self._fillers[len(values):]
''', '''\
        if len(values) < self._width:
            values = values + (None,) * (self._width - len(values))
''')],
    # Transactions
    "only_open_ones_conflict": [("writer.py", '''\
            if not transaction.sees(row.versions[-1].writer):
                raise Conflict(f"another transaction has changed the row of table {table.name}")
''', '''\
            writer = row.versions[-1].writer
            if writer is not transaction and writer.commit is None:
                raise Conflict(f"another transaction is changing the row of table {table.name}")
''')],
    "key_of_the_newest_version": [("writer.py", '''\
            if any(not transaction.sees(version.writer) and index.key(version.values) == key
                   for row in others for version in row.possible()):
                raise Conflict(f"another transaction has used the key for table {table.name}")
''', '''\
            newest = [row.versions[-1] for row in others]
            if any(not transaction.sees(version.writer) and index.key(version.values) == key for version in newest):
                raise Conflict(f"another transaction has used the key for table {table.name}")
''')],
    "savepoint_used_once": [("session.py", '''\
            # The savepoint itself stays, those after it are gone.
            place = self._savepoint(transaction, statement.savepoint)
            del transaction.savepoints[place + 1:]
            self._database.return_to(transaction, transaction.savepoints[place][1])
''', '''\
            place = self._savepoint(transaction, statement.savepoint)
            _, mark = transaction.savepoints[place]
            del transaction.savepoints[place:]
            self._database.return_to(transaction, mark)
''')],
    "only_queries_read": [("session.py", '''\
        transaction.read |= tables
        if isinstance(plan, Plan):
''', '''\
        if isinstance(plan, Plan):
            transaction.read |= tables
''')],
    "references_forgotten": [("writer.py", '''\
        return bool(row.referrers - {self._transaction}) or row.referred > self._transaction.snapshot
''', '''\
        return bool(row.referrers - {self._transaction})
'''), ("heap.py", '    __slots__ = ("referrers", "referred", "versions")\n', '    __slots__ = ("referrers", "versions")\n'),
                             ("heap.py", "        self.referred = 0  # The last commit of such a transaction.\n", ""),
                             ("database.py", '''\
            for row in transaction.targets:
                if transaction in row.referrers:
                    row.referred = self.commits
''', "")],
    "cleans_after_changes": [("database.py", '''\
                self._replace_catalog(transaction.catalog)
        self._end(transaction)
''', '''\
                self._replace_catalog(transaction.catalog)
        self._end(transaction)
        if transaction.changes:
            self.vacuum()
'''), ("database.py", '''\
            self.schema_owner = None
        self.vacuum()
''', '''\
            self.schema_owner = None
''')],
    # Constraints
    "unique_row_by_row": [("writer.py", '"""The changes of one statement. Constraints are checked when all of them are made."""',
                           '"""The changes of one statement, and the constraints."""'),
                          ("writer.py", '''\
        transaction.changes.append(Change(lambda: data.undo(number), table.id, number))
''', '''\
        transaction.changes.append(Change(lambda: data.undo(number), table.id, number))
        if values is not None:
            self._check_unique(table, number, values)
'''), ("writer.py", '''\
                self._check_row(table, values)
                self._check_unique(table, number, values)
''', '''\
                self._check_row(table, values)
''')],
    "follows_once": [("writer.py", '''\
        while self._steps:
            steps, self._steps = self._steps, []
            self._follow(steps)
''', '''\
        steps, self._steps = self._steps, []
        self._follow(steps)
''')],
    "leaves_changed_rows": [("writer.py", '''\
            before = self._before.get((child.id, number))
            if before is not None and _part(before, reference.slots) != _part(values, reference.slots):
                continue  # The statement itself has given it a new reference.
''', '''\
            if (child.id, number) in self._before:
                continue  # The statement itself has changed it.
''')],
    "one_null_is_compared": [("writer.py", '''\
            if key is None or (0,) in key:
                continue
            others =''', '''\
            if key is None or all(part == (0,) for part in key):
                continue
            others =''')],
    "check_needs_true": [("writer.py", "            if holds(values) is False:  # NULL is fine.\n",
                          "            if not holds(values):\n")],
    "looks_before_it_writes": [("changes.py", '''\
        count, returned = 0, []
        for row in given:
''', '''\
        count, returned, rows = 0, [], []
        for row in given:
'''), ("changes.py", '''\
            other = None if self.target is None else self._other(tuple(values), run)
            if other is None:
''', '''\
            rows.append((values, None if self.target is None else self._other(tuple(values), run)))
        for values, other in rows:
            if other is None:
'''), ("changes.py", '''\
        """The row that is in the way, also if this statement has just inserted it."""
''', '''\
        """The row that is in the way."""
''')],
    "checks_keep_the_name": [("schema.py", '''\
            indexes=tuple(replace(index, where=changed(index.where)) for index in table.indexes),
            checks=tuple(changed(check) for check in table.checks)))
''', '''\
            indexes=tuple(replace(index, where=changed(index.where)) for index in table.indexes)))
''')],
    # Files
    "takes_one_back": [("storage.py", '''\
            while changes and changes[-1].number > content["to"]:
                changes.pop()
''', '''\
            if changes and changes[-1].number > content["to"]:
                changes.pop()
''')],
    "writes_behind_the_rest": [("log.py", '''\
        """Continue the file after its first bytes, which are sound."""
        if size < len(MAGIC):
            self._path.write_bytes(MAGIC)
            size = len(MAGIC)
        self._file = open(self._path, "r+b")
        self._file.truncate(size)
        self._file.seek(size)
''', '''\
        if size < len(MAGIC):
            self._path.write_bytes(MAGIC)
        self._file = open(self._path, "ab")
''')],
    "every_gap_is_the_end": [("log.py", '''\
    """All records up to the end, which a crash may have damaged. Damage in the middle is an error."""
''', '''\
    """All records up to the end, which a crash may have damaged."""
'''), ("log.py", '''\
        if record is None:
            if any(_record(data, later, last) for later in range(position + 1, len(data))):
                raise Corrupt(f"the log is damaged at {position}")
            return
''', '''\
        if record is None:
            return
''')],
    "number_used_again": [("storage.py", '''\
        state.transaction = max(state.transaction, number + 1)
        last, size =''', '''\
        last, size ='''), ("storage.py", '''\
                    _apply(state, change.content)
            del pending[number]
''', '''\
                    _apply(state, change.content)
            state.transaction = max(state.transaction, number + 1)
            del pending[number]
''')],
    "checkpoint_clears_the_log": [("database.py", '''\
        """Write everything that is committed into one file and shorten the log."""
''', '''\
        """Write everything that is committed into one file. The log begins again."""
'''), ("database.py", '''\
        numbers = {transaction.number for transaction in self.active}
        self.log.shorten(lambda content: content["transaction"] in numbers)
''', '''\
        self.log.clear()
'''), ("log.py", '''\
    def shorten(self, keep: Callable[[dict[str, Any]], bool]) -> None:
        """Replace the file by one with only some of its records."""
        self.flush()
        data = self._path.read_bytes()
        kept = [data[record.start:record.stop] for record in read(data) if keep(record.content)]
        replace(self._path, MAGIC + b"".join(kept))
''', '''\
    def clear(self) -> None:
        """Replace the file by an empty one."""
        replace(self._path, MAGIC)
'''), ("log.py", "from collections.abc import Callable, Iterator\n", "from collections.abc import Iterator\n")],
    "records_from_one": [("storage.py", "    last, size = state.record, 0\n", "    last, size = 0, 0\n")],
    "fewer_brackets": [("render.py", '''\
_PLAIN = re.compile(r"[a-z_][a-z0-9_]*")
''', '''\
_PLAIN = re.compile(r"[a-z_][a-z0-9_]*")
# From loose to tight. An operand that binds as tightly as its operator needs no parentheses.
_LEVELS = {"or": 0, "and": 1, "=": 2, "<>": 2, "<": 2, "<=": 2, ">": 2, ">=": 2, "+": 3, "-": 3, "*": 4, "/": 4,
           "%": 4, "||": 5}
'''), ("render.py", '''\
        return f"{_operand(node.left)} {node.operator.upper()} {_operand(node.right)}"
''', '''\
        level = _LEVELS[node.operator]
        return f"{_operand(node.left, level)} {node.operator.upper()} {_operand(node.right, level)}"
'''), ("render.py", '''\
def _operand(node: n.Expression) -> str:
    text = expression(node)
''', '''\
def _operand(node: n.Expression, level: int | None = None) -> str:
    text = expression(node)
    if level is not None and isinstance(node, n.Binary) and _LEVELS[node.operator] >= level:
        return text
''')],
    "numbers_from_the_rows": [("storage.py", '''\
            self.rows[key][number] = values
            slot = self.tables[key].number_slot
            if slot is not None and values[slot] is not None:
                self.next_numbers[key] = max(self.next_numbers[key], values[slot] + 1)
''', '''\
            self.rows[key][number] = values
'''), ("storage.py", '''\
        table.next_row, table.next_number = state.next_rows[key], state.next_numbers[key]
''', '''\
        table.next_row, table.next_number = state.next_rows[key], state.next_numbers[key]
        slot = state.tables[key].number_slot
        if slot is not None:
            table.next_number = max([table.next_number, *(values[slot] + 1 for values in rows.values())])
''')],
    "keywords_without_quotes": [("render.py", "    if _PLAIN.fullmatch(text) and text not in RESERVED:\n",
                                 "    if _PLAIN.fullmatch(text):\n"),
                                ("render.py", "from .lexer import RESERVED\n", "")],
    # The interface
    "one_row_at_a_time": [("dump.py", '''\
            # One statement for all rows, because they may reference each other.
            values = ",\\n".join("(" + ", ".join(render.value(row[column.slot]) for column in table.columns) + ")"
                                for row in rows)
            lines.append(f"INSERT INTO {render.name(table.name)} ({columns}) VALUES\\n{values};")
''', '''\
            for row in rows:
                values = ", ".join(render.value(row[column.slot]) for column in table.columns)
                lines.append(f"INSERT INTO {render.name(table.name)} ({columns}) VALUES ({values});")
''')],
    "every_line_with_a_dot": [("__main__.py", '''\
    """Reads lines. One that begins with a dot, outside of a statement, is a command of the shell."""
''', '''\
    """Reads lines. One that begins with a dot is a command of the shell."""
'''), ("__main__.py", '            if not text and line.startswith("."):\n', '            if line.startswith("."):\n')],
}

FAULTS = {name: [(f"dunlin/{path}", right, wrong) for path, right, wrong in parts] for name, parts in FAULTS.items()}
