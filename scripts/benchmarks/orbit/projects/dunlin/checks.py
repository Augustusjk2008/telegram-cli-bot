"""The hidden checks. Each returns what it observes and says nothing about what is right."""

import base64
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import zlib
from random import Random


def _open(path="db"):
    for name in ("sqlite3", "_sqlite3"):
        sys.modules[name] = None  # The project has to work without it.
    from dunlin import Database

    return Database(path)


def _do(session, sql, *parameters):
    """The rows of the result, or the code of the error."""
    from dunlin import DunlinError

    try:
        return [list(row) for row in session.execute(sql, parameters).rows]
    except DunlinError as problem:
        return {"error": problem.code}


def _each(session, *statements):
    return [_do(session, sql) for sql in statements]


def _new(*statements, path="db"):
    """A database in which these statements have been executed, and the session."""
    database = _open(path)
    session = database.session()
    for sql in statements:
        session.execute(sql)
    return database, session


def _values(*expressions):
    _, session = _new()
    found = _each(session, *(f"SELECT {text}" for text in expressions))
    return [item if isinstance(item, dict) else item[0][0] for item in found]


def _place(value):
    return (0,) if value is None else (2, value) if isinstance(value, str) else (1, value)


def _sorted(rows):
    return rows if isinstance(rows, dict) else sorted(rows, key=lambda row: [*map(_place, row)])


def _sets(session, *queries):
    """Results of queries that say nothing about the order."""
    return [_sorted(rows) for rows in _each(session, *queries)]


def _column(session, sql, *parameters):
    rows = _do(session, sql, *parameters)
    return rows if isinstance(rows, dict) else [row[0] for row in rows]


def _copy(path, other):
    """What a crash at this moment would leave."""
    shutil.rmtree(other, ignore_errors=True)
    shutil.copytree(path, other)
    return other


def _cut(path, size):
    with open(os.path.join(path, "log"), "r+b") as file:
        file.truncate(size)


def _log_size(path):
    return os.path.getsize(os.path.join(path, "log"))


def _start(path, *statements):
    """What the statements give after a new start with these files."""
    from dunlin import DunlinError

    try:
        database = _open(path)
    except DunlinError as problem:
        return {"error": problem.code}
    found = _each(database.session(), *statements)
    database.close()
    return found


def _loaded(text, path):
    """A new database made by a dump, or the code of the error."""
    from dunlin import DunlinError

    database, session = _new(path=path)
    try:
        session.script(text)
    except DunlinError as problem:
        return {"error": problem.code}
    return database


def _without_repeats(items):
    return [item for place, item in enumerate(items) if place == 0 or items[place - 1] != item]


# Values


def operators():
    return _values("NOT 2 = 3", "NOT 0 + 1", "NOT NULL IS NULL", "NOT 1 IN (2, 3)", "NOT 0 AND 0", "1 OR 1 AND 0",
                   "2 + 3 * 4 % 5", "3 - 2 - 1", "100 / 10 / 5", "-2 || 3", "2 * 3 || 4", "1 < 2 = 1", "3 > 2 > 1",
                   "5 BETWEEN 1 AND 3 + 3 AND 0")


def division():
    return _values("-7 / 2", "-7 % 2", "7 / -2", "7 % -2", "-7 / -2", "-7 % -2", "9223372036854775807 / 10",
                   "-9223372036854775807 / 10", "9223372036854775807 % 10", "5 / 0", "5 % 0", "5.0 / 0", "-7.5 / 2",
                   "7 / 2.0", "5 % 2.0")


def largest_integers():
    return _values("9223372036854775807", "-9223372036854775808", "9223372036854775807 + 1",
                   "-9223372036854775808 - 1", "4611686018427387904 * -2", "4611686018427387904 * 2",
                   "-9223372036854775808 / -1", "-9223372036854775808 % -1", "-(-9223372036854775808)",
                   "abs(-9223372036854775808)", "abs(-9223372036854775807)", "1e308 * 10", "-(-1e308)")


def exact_comparisons():
    _, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, r REAL)",
                      "INSERT INTO t VALUES (9007199254740992, 9007199254740992), (9007199254740993, 9007199254740992)")
    return [
        _values("9007199254740993 = 9007199254740992.0", "9007199254740993 > 9007199254740992.0",
                "9007199254740992 = 9007199254740992.0", "9223372036854775807 < 9223372036854775808.0", "1 = 1.0",
                "9007199254740993 IN (9007199254740992.0)", "9007199254740993 IS 9007199254740992.0",
                "nullif(9007199254740993, 9007199254740992.0)", "max(9007199254740992.0, 9007199254740993)",
                "'1' > 1e300", "'B' < 'a'"),
        _each(session, "SELECT id FROM t WHERE id = r", "SELECT id FROM t WHERE id > r"),
    ]


def rounding():
    return _values("round(2.5)", "round(-2.5)", "round(0.5)", "round(3.5)", "round(0.125, 2)", "round(-0.375, 2)",
                   "round(1.005, 2)", "round(2.675, 2)", "round(5)", "round(0.1 + 0.2, 1)", "round(NULL)",
                   "round(123456789.0625, 3)", "round(1e300)")


def trimming():
    return _values("trim('  \tx \n ')", "ltrim('  x  ')", "rtrim('  x\n')", "rtrim('  x  ')", "trim('abcba', 'ab')",
                   "ltrim('xxy', 'x')", "rtrim('axyx', 'xy')", "trim('')", "trim(NULL)")


def parts_of_texts():
    return _values("substr('dunlin', 0, 3)", "substr('dunlin', -8, 3)", "substr('dunlin', 2, 3)", "substr('dunlin', 5)",
                   "substr('dunlin', -2)", "substr('dunlin', -3, 2)", "substr('dunlin', 0)", "substr('dunlin', 9)",
                   "substr('dunlin', 4, 0)", "substr(12345, 2, 2)", "instr('dunlin', 'n')", "instr('dunlin', 'x')",
                   "length('五月')", "length(12.50)", "upper('äbC')", "lower('ÄBc')", "replace('aaa', 'aa', 'b')")


def patterns():
    return _values("'a\nb' LIKE 'a%b'", "'a\nb' LIKE 'a_b'", "'ABC' LIKE 'abc'", "'É' LIKE 'é'", "'a.c' LIKE 'abc'",
                   "'abc' LIKE 'a.c'", "'[a]' LIKE '[a]'", "'50%' LIKE '50!%' ESCAPE '!'",
                   "'500' LIKE '50!%' ESCAPE '!'", "'x\n' LIKE 'x'", "12 LIKE '1_'", "'' LIKE '%'", "NULL LIKE '%'",
                   "'x' NOT LIKE NULL", "'abc' NOT LIKE '%c'")


def and_or_with_null():
    return _values("NULL AND 0", "0 AND NULL", "NULL AND 1", "1 AND NULL", "NULL OR 1", "1 OR NULL", "NULL OR 0",
                   "NOT NULL", "NOT (NULL AND 0)", "NOT (NULL OR 1)", "NULL = NULL", "NULL IS NULL", "1 IS NOT NULL",
                   "1 + NULL", "'a' || NULL", "coalesce(NULL AND 0, 7)", "'a' AND 1")


def in_with_null():
    return _values("1 IN (1, NULL)", "2 IN (1, NULL)", "2 NOT IN (1, NULL)", "NULL IN (1)", "NULL IN ()",
                   "NULL NOT IN ()", "NULL IN (SELECT 1 WHERE 0)", "NULL NOT IN (SELECT 1 WHERE 0)",
                   "2 NOT IN (SELECT 1 UNION ALL SELECT NULL)", "1 IN (SELECT 1 UNION ALL SELECT NULL)",
                   "NULL IN (SELECT 1)", "2 NOT IN (SELECT 1)", "2 IN (SELECT 1 WHERE 0)")


def between_with_null():
    return _values("5 BETWEEN NULL AND 3", "5 NOT BETWEEN NULL AND 3", "2 BETWEEN NULL AND 3", "2 BETWEEN 3 AND NULL",
                   "2 NOT BETWEEN 3 AND NULL", "2 BETWEEN 1 AND NULL", "NULL BETWEEN 1 AND 2", "2 BETWEEN 1 AND 2",
                   "3 BETWEEN 5 AND 1")


def branches():
    return _values("CASE NULL WHEN NULL THEN 'a' ELSE 'b' END", "CASE 1 WHEN NULL THEN 'a' WHEN 1.0 THEN 'c' END",
                   "CASE WHEN NULL THEN 'a' WHEN 0 THEN 'b' END",
                   "CASE WHEN 1 THEN 'a' ELSE abs(-9223372036854775808) END",
                   "CASE 2 WHEN 2 THEN 'a' WHEN abs(-9223372036854775808) THEN 'b' END",
                   "CASE 3 WHEN 2 THEN 1 / 0 ELSE CASE WHEN 0.5 THEN 'c' END END", "nullif(NULL, 1)", "nullif(2, 2.0)")


def numbers_as_text():
    return _values("CAST(0.1 + 0.2 AS TEXT)", "CAST(1.0 AS TEXT)", "CAST(1e20 AS TEXT)", "(1 / 3.0) || ''",
                   "CAST(CAST(0.1 + 0.2 AS TEXT) AS REAL) = 0.1 + 0.2", "CAST(1e15 AS TEXT)", "-0.5 || 'x'",
                   "length(1234567.12345678)", "CAST(123456789012345678 AS TEXT)")


def text_as_numbers():
    return _values("CAST(' 42 ' AS INTEGER)", "CAST('-4.9' AS INTEGER)", "CAST('1e3' AS INTEGER)",
                   "CAST('.5' AS REAL)", "CAST('7' AS REAL)", "CAST('abc' AS INTEGER)", "CAST('' AS REAL)",
                   "CAST('1 2' AS INTEGER)", "CAST('9223372036854775808' AS INTEGER)", "CAST(-2.7 AS INTEGER)",
                   "CAST(NULL AS TEXT)", "'2' + 1")


# Queries


def combined_queries():
    _, session = _new()
    return _sets(session, "SELECT 1 UNION SELECT 2 INTERSECT SELECT 3", "SELECT 1 UNION ALL SELECT 1 INTERSECT SELECT 1",
                 "SELECT 1 UNION SELECT 2 UNION ALL SELECT 2", "SELECT 1 EXCEPT SELECT 1 UNION SELECT 1",
                 "SELECT 3 INTERSECT SELECT 3 UNION SELECT 4", "SELECT 1 EXCEPT SELECT 2 INTERSECT SELECT 1",
                 "SELECT NULL UNION SELECT NULL", "SELECT count(*) FROM (SELECT 1 UNION SELECT 1.0) AS q",
                 "VALUES (3), (1), (2) EXCEPT SELECT 1 ORDER BY 1 DESC LIMIT 1", "SELECT 1, 2 UNION SELECT 1")


_FAMILY = (
    "CREATE TABLE a (id INTEGER PRIMARY KEY, x INTEGER)",
    "CREATE TABLE b (id INTEGER PRIMARY KEY, a INTEGER, y INTEGER)",
    "INSERT INTO a VALUES (1, 10), (2, 20), (3, NULL)",
    "INSERT INTO b VALUES (1, 1, 5), (2, 1, NULL), (3, 2, 7), (4, 9, 5)",
)


def where_after_outer_join():
    _, session = _new(*_FAMILY)
    return _sets(
        session,
        "SELECT a.id FROM a LEFT JOIN b ON b.a = a.id WHERE b.id IS NULL",
        "SELECT a.id, b.id FROM a LEFT JOIN b ON b.a = a.id WHERE b.y IS NULL",
        "SELECT a.id, b.id FROM a LEFT JOIN b ON b.a = a.id WHERE coalesce(b.y, 5) = 5",
        "SELECT a.id, b.id FROM a LEFT JOIN b ON b.a = a.id WHERE b.y = 5",
        "SELECT a.id, b.id FROM b RIGHT JOIN a ON b.a = a.id WHERE b.id IS NULL",
        "SELECT a.id, b.id FROM a FULL JOIN b ON b.a = a.id WHERE b.y IS NULL",
        "SELECT a.id, b.id FROM a FULL JOIN b ON b.a = a.id WHERE a.x IS NULL",
        "SELECT a.id, b.id, c.id FROM a LEFT JOIN b ON b.a = a.id LEFT JOIN b AS c ON c.a = b.id WHERE c.id IS NULL",
    )


def on_of_outer_join():
    _, session = _new(*_FAMILY)
    return _sets(
        session,
        "SELECT a.id, b.id FROM a LEFT JOIN b ON b.a = a.id AND a.x = 10",
        "SELECT a.id, b.id FROM a LEFT JOIN b ON b.a = a.id AND b.y = 5",
        "SELECT a.id, b.id FROM b RIGHT JOIN a ON b.a = a.id AND a.id = 2",
        "SELECT a.id, b.id FROM a FULL JOIN b ON b.a = a.id AND a.id = 1 AND b.y = 5",
        "SELECT a.id, b.id FROM a LEFT JOIN b ON a.id = 3",
        "SELECT a.id, b.id FROM a LEFT JOIN b ON 0",
        "SELECT a.id, b.id FROM a JOIN b ON b.a = a.id AND a.x = 10",
    )


def null_in_joins():
    _, session = _new("CREATE TABLE l (id INTEGER, k INTEGER, m INTEGER)",
                      "CREATE TABLE r (id INTEGER, k INTEGER, m INTEGER)",
                      "INSERT INTO l VALUES (1, 1, 1), (2, NULL, 1), (3, 2, NULL)",
                      "INSERT INTO r VALUES (1, 1, 1), (2, NULL, 1), (3, 2, NULL)")
    return _sets(
        session,
        "SELECT l.id, r.id FROM l JOIN r ON l.k = r.k",
        "SELECT l.id, r.id FROM l JOIN r ON l.k = r.k AND r.m = l.m",
        "SELECT l.id, r.id FROM l LEFT JOIN r ON l.k = r.k AND l.m = r.m",
        "SELECT l.id, r.id FROM l FULL JOIN r ON l.k = r.k",
        "SELECT l.id, r.id FROM l, r WHERE l.m = r.m",
        "SELECT l.id, r.id FROM l JOIN r ON l.k IS r.k",
    )


def null_when_sorting():
    _, session = _new("CREATE TABLE t (id INTEGER, k INTEGER, v INTEGER)",
                      "INSERT INTO t VALUES (1, 1, 2), (2, 1, 1), (3, NULL, 5), (4, 2, NULL), (5, 2, 3), (6, NULL, 4)")
    queries = [f"SELECT id FROM t {rest}" for rest in (
        "ORDER BY k, v", "ORDER BY k DESC, v DESC", "ORDER BY k, v DESC", "ORDER BY k DESC, v",
        "ORDER BY k NULLS LAST, v",
        "ORDER BY k DESC NULLS FIRST, v DESC", "ORDER BY k, v NULLS LAST", "WHERE k = 2 ORDER BY v NULLS LAST",
        "WHERE k = 2 ORDER BY v DESC LIMIT 1", "ORDER BY k NULLS LAST, v LIMIT 2", "ORDER BY k DESC, v LIMIT 1 OFFSET 2")]
    before = [_column(session, sql) for sql in queries]
    session.execute("CREATE INDEX i ON t (k, v)")
    return [before, [_column(session, sql) for sql in queries]]


def order_with_in():
    _, session = _new("CREATE TABLE t (a INTEGER, b INTEGER)", "CREATE INDEX i ON t (a, b)",
                      "INSERT INTO t VALUES (1, 5), (1, 1), (2, 4), (2, 2), (3, 3), (3, 0)")
    return [_column(session, f"SELECT b FROM t WHERE {rest}") for rest in (
        "a IN (1, 2) ORDER BY b", "a IN (2, 1) ORDER BY b DESC LIMIT 3", "a IN (3, 1) ORDER BY a, b",
        "a IN (2) ORDER BY b", "a = 2 ORDER BY b DESC", "a IN (3, 2) ORDER BY b LIMIT 1", "a > 1 ORDER BY b")]


def names_in_order_by():
    _, session = _new("CREATE TABLE t (x INTEGER, y INTEGER)", "INSERT INTO t VALUES (1, 30), (2, 10), (3, 20)",
                      "CREATE TABLE u (x INTEGER)", "INSERT INTO u VALUES (3), (1)")
    return _each(session, "SELECT t.x FROM t JOIN u ON u.x = t.x ORDER BY x", "SELECT -x AS x FROM t ORDER BY x",
                 "SELECT -x AS x FROM t ORDER BY x + 0",
                 "SELECT x AS y, y AS x FROM t ORDER BY x", "SELECT x AS y, y AS x FROM t ORDER BY t.x",
                 "SELECT y AS n FROM t ORDER BY n DESC", "SELECT x, y FROM t ORDER BY 2", "SELECT x FROM t ORDER BY y",
                 "SELECT x AS n, y AS n FROM t ORDER BY n", "SELECT x FROM t ORDER BY 2", "SELECT x FROM t ORDER BY z")


def names_in_group_by():
    _, session = _new("CREATE TABLE t (a INTEGER, b INTEGER)",
                      "INSERT INTO t VALUES (1, 1), (3, 10), (2, 100), (4, 1000), (1, 5)")
    return _sets(session, "SELECT a % 2 AS a, sum(b) FROM t GROUP BY a",
                 "SELECT a % 2 AS odd, sum(b) FROM t GROUP BY odd",
                 "SELECT a % 2 AS a, sum(b) FROM t GROUP BY 1", "SELECT a % 2 AS a, count(*) FROM t GROUP BY a % 2",
                 "SELECT a, sum(b) AS total FROM t GROUP BY a HAVING total > 50", "SELECT a AS b FROM t GROUP BY b",
                 "SELECT max(a) AS b FROM t GROUP BY a HAVING b > 2", "SELECT a, b FROM t GROUP BY a")


def ambiguous_names():
    _, session = _new("CREATE TABLE a (id INTEGER, x INTEGER)", "CREATE TABLE b (id INTEGER, y INTEGER)",
                      "INSERT INTO a VALUES (1, 10), (2, 20)", "INSERT INTO b VALUES (2, 7), (1, 8)")
    return _each(session, "SELECT id FROM a JOIN b ON a.id = b.id", "SELECT x FROM a JOIN b ON a.id = b.id WHERE id = 1",
                 "SELECT x, y FROM a JOIN b ON a.id = b.id ORDER BY y",
                 "SELECT q.id FROM (SELECT * FROM a, b) AS q", "SELECT 1 FROM a JOIN a ON 1",
                 "SELECT (SELECT id) FROM a, b", "SELECT count(*) FROM a, b GROUP BY id", "SELECT c.id FROM a",
                 "SELECT nothing FROM a")


def recursion():
    _, session = _new("CREATE TABLE edge (src INTEGER, dst INTEGER)",
                      "INSERT INTO edge VALUES (1, 2), (2, 3), (3, 1), (3, 4), (5, 6)")
    return _each(
        session,
        "WITH RECURSIVE f(n, v) AS (SELECT 1, 1 UNION ALL SELECT n + 1, v * (n + 1) FROM f WHERE n < 6) "
        "SELECT v FROM f ORDER BY n",
        "WITH RECURSIVE r(n) AS (VALUES (1), (1) UNION ALL SELECT n + 1 FROM r WHERE n < 3) "
        "SELECT n, count(*) FROM r GROUP BY n ORDER BY n",
        "WITH RECURSIVE r(n) AS (VALUES (1), (1) UNION SELECT n % 3 + 1 FROM r) SELECT n FROM r ORDER BY n",
        "WITH RECURSIVE r(n) AS (SELECT 1 UNION SELECT dst FROM edge JOIN r ON src = n) SELECT n FROM r ORDER BY n",
    )


_SCORES = (
    "CREATE TABLE t (id INTEGER PRIMARY KEY, g TEXT, v INTEGER)",
    "INSERT INTO t VALUES (1, 'a', 10), (2, 'a', 20), (3, 'a', 20), (4, 'a', 30), (5, 'b', 5), (6, 'b', 5)",
)


def _windows(*calls):
    _, session = _new(*_SCORES)
    return [_column(session, f"SELECT {call} FROM t ORDER BY id") for call in calls]


def window_without_frame():
    return _windows("sum(v) OVER (PARTITION BY g ORDER BY v)", "count(*) OVER (ORDER BY v)",
                    "count(*) OVER (ORDER BY g)", "sum(v) OVER (PARTITION BY g)", "max(id) OVER (ORDER BY v DESC)")


def window_frames():
    return _windows("sum(v) OVER (ORDER BY id ROWS BETWEEN 1 PRECEDING AND 1 FOLLOWING)",
                    "sum(v) OVER (ORDER BY id ROWS BETWEEN 2 FOLLOWING AND 3 FOLLOWING)",
                    "count(*) OVER (ORDER BY id ROWS BETWEEN 3 PRECEDING AND 2 PRECEDING)",
                    "sum(v) OVER (ORDER BY v, id ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)",
                    "sum(v) OVER (ORDER BY v RANGE BETWEEN CURRENT ROW AND UNBOUNDED FOLLOWING)",
                    "first_value(id) OVER (ORDER BY id DESC)",
                    "last_value(id) OVER (PARTITION BY g ORDER BY id ROWS BETWEEN CURRENT ROW AND UNBOUNDED FOLLOWING)")


def window_ranks():
    _, session = _new(*_SCORES, path="other")
    return [
        _windows("row_number() OVER (PARTITION BY g ORDER BY id DESC)", "rank() OVER (ORDER BY v)",
                 "dense_rank() OVER (ORDER BY v)", "lag(id) OVER (PARTITION BY g ORDER BY id)",
                 "lead(v, 2, -1) OVER (ORDER BY id)", "sum(v) FILTER (WHERE id % 2 = 0) "
                 "OVER (PARTITION BY g ORDER BY id ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING)"),
        _do(session, "SELECT g, sum(v), rank() OVER (ORDER BY sum(v) DESC) FROM t GROUP BY g ORDER BY g"),
    ]


def exact_sums():
    _, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, r REAL, n INTEGER)",
                      "INSERT INTO t VALUES (1, 1e16, 9223372036854775807), (2, 1, 1), (3, -1e16, -1), (4, 1, NULL)",
                      "CREATE TABLE tenth (x REAL)",
                      "INSERT INTO tenth WITH RECURSIVE i(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM i WHERE n < 10) "
                      "SELECT 0.1 FROM i")
    return _each(session, "SELECT sum(r), avg(r) FROM t", "SELECT sum(r) FROM t WHERE id < 4", "SELECT sum(n) FROM t",
                 "SELECT sum(n) FROM t WHERE id < 3", "SELECT avg(n) FROM t", "SELECT sum(x) FROM tenth",
                 "SELECT sum(r) OVER (ORDER BY id) FROM t ORDER BY id",
                 "SELECT sum(q.x) FROM (VALUES (1), (0.5), (2)) AS q (x)")


def aggregates_of_nothing():
    _, session = _new("CREATE TABLE t (g INTEGER, x INTEGER)")
    whole = "SELECT count(*), count(x), sum(x), avg(x), min(x), max(x), group_concat(x) FROM t"
    before = _each(session, whole, f"{whole} GROUP BY g", "SELECT 1 FROM t HAVING count(*) = 0",
                   "SELECT sum(x) + 1 FROM t")
    session.execute("INSERT INTO t VALUES (1, NULL), (1, NULL), (2, 3), (2, 3), (2, 3)")
    return [before, _each(session, f"SELECT g, {whole[7:]} GROUP BY g ORDER BY g",
                          "SELECT count(DISTINCT x), sum(DISTINCT x), sum(x) FILTER (WHERE x > 3), count(DISTINCT g) FROM t",
                          "SELECT sum(count(*)) FROM t", "SELECT g FROM t WHERE count(*) > 1")]


def subqueries():
    _, session = _new(*_FAMILY)
    return _each(
        session,
        "SELECT id, (SELECT count(*) FROM b WHERE b.a = a.id), (SELECT y FROM b WHERE b.a = a.id AND b.y > 6) FROM a ORDER BY id",
        "SELECT id FROM a WHERE EXISTS (SELECT 1 FROM b WHERE b.a = a.id AND (SELECT max(x) FROM a AS c WHERE c.id <= b.id) >= a.x) "
        "ORDER BY id",
        "SELECT (SELECT id FROM b)", "SELECT (SELECT id FROM b WHERE id > 9)", "SELECT (SELECT 1, 2)",
        "SELECT id FROM a WHERE id IN (SELECT a FROM b WHERE y = 5 OR b.id = a.id) ORDER BY id",
        "WITH n(v) AS (SELECT max(id) FROM a), m AS (SELECT v + 1 AS w FROM n) SELECT v, w FROM n, m",
        "SELECT q.id FROM a, (SELECT b.id FROM b WHERE b.a = a.id) AS q",
    )


def repeated_statements():
    _, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, x INTEGER)", "INSERT INTO t VALUES (1, 1), (2, 2)")
    queries = ("SELECT id FROM t WHERE x = (SELECT max(x) FROM t) ORDER BY id",
               "SELECT EXISTS (SELECT 1 FROM t WHERE x > 5), 7 IN (SELECT x FROM t)",
               "WITH n AS (SELECT count(*) AS c FROM t) SELECT c FROM n")
    found = []
    for change in ("DELETE FROM t WHERE id > 5", "INSERT INTO t VALUES (3, 7)", "DELETE FROM t WHERE id > 1",
                   "UPDATE t SET x = 9"):
        session.execute(change)
        found.append(_each(session, *queries))
    asked = "SELECT (SELECT ? * 2), 3 IN (SELECT ? + 1)"
    return [found, [_do(session, asked, value, value) for value in (1, 2, 5)]]


def values_of_two_types():
    _, session = _new()
    return _sets(session,
                 "SELECT (SELECT typeof(q.v)), (SELECT q.v || '!') FROM (VALUES (1), (1.0), ('1'), (2.0)) AS q (v)",
                 "SELECT typeof(q.v), (SELECT q.v / 2) FROM (VALUES (3.0), (3), (3.0)) AS q (v)")


# Indexes


def repeated_values_with_index():
    _, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, k INTEGER, v INTEGER)", "CREATE INDEX i ON t (k)",
                      "INSERT INTO t VALUES (1, 1, 0), (2, 3, 0), (3, 3, 0), (4, 5, 0), (5, NULL, 0)")
    found = _each(session, "SELECT id FROM t WHERE k IN (3, 1, 3, 1.0, NULL) ORDER BY id",
                  "SELECT count(*) FROM t WHERE id IN (2, 2, 9)", "SELECT id FROM t WHERE k IN (5, 5) ORDER BY k")
    changes = ("UPDATE t SET v = v + 1 WHERE k IN (1, 1, 3)", "DELETE FROM t WHERE id IN (4, 4)")
    counts = [session.execute(sql).count for sql in changes]
    return [found, counts, _do(session, "SELECT id, v FROM t ORDER BY id")]


def value_before_column():
    _, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, k INTEGER)", "CREATE INDEX i ON t (k)",
                      "INSERT INTO t VALUES (1, 3), (2, 4), (3, 5), (4, 6), (5, 7), (6, NULL)",
                      "CREATE TABLE a (lo INTEGER, hi INTEGER)", "INSERT INTO a VALUES (3, 5), (5, 5), (7, 9)")
    return [
        [_column(session, f"SELECT k FROM t WHERE {condition} ORDER BY k") for condition in (
            "5 <= k", "5 >= k", "5 < k", "5 > k", "5 = k", "4 <= k AND 6 >= k", "4 < k AND k < 7", "NULL < k")],
        _do(session, "SELECT lo, (SELECT count(*) FROM t WHERE a.lo <= t.k AND a.hi >= t.k) FROM a ORDER BY lo"),
    ]


def partial_index():
    _, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, a INTEGER, b INTEGER, c INTEGER)",
                      "CREATE INDEX i ON t (c) WHERE a > 0 AND b = 1",
                      "INSERT INTO t VALUES (1, 1, 1, 7), (2, 1, 2, 7), (3, 0, 1, 7), (4, NULL, 1, 7), (5, 2, 1, 8)")
    conditions = ("c = 7", "c = 7 AND a > 0", "c = 7 AND b = 1", "c = 7 AND a > 0 AND b = 1", "b = 1 AND c = 7 AND 0 < a",
                  "c > 6 AND a > 0", "c = 7 AND (b = 1 OR a > 0)")
    found = [[_column(session, f"SELECT id FROM t WHERE {condition} ORDER BY id") for condition in conditions]]
    session.execute("UPDATE t SET a = 1 - a WHERE id < 4")
    found.append([_column(session, f"SELECT id FROM t WHERE {condition} ORDER BY id") for condition in conditions])
    return found


def index_after_update():
    database, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, k INTEGER)", "CREATE INDEX i ON t (k)",
                             "INSERT INTO t VALUES (1, 1), (2, 2), (3, 3)")
    other = database.session()
    queries = ("SELECT id, k FROM t WHERE k > 0 ORDER BY id", "SELECT count(*) FROM t WHERE k BETWEEN 1 AND 20",
               "SELECT k FROM t WHERE k > 1 ORDER BY k LIMIT 2", "SELECT k FROM t WHERE id > 0 ORDER BY k DESC")
    session.execute("BEGIN")
    session.execute("UPDATE t SET k = k + 10")
    session.execute("UPDATE t SET k = 2 WHERE id = 3")
    found = [_each(session, *queries), _each(other, *queries)]
    session.execute("COMMIT")
    return [*found, _each(other, *queries)]


def queue_with_index():
    """The oldest entries go, new ones come."""
    _, session = _new("CREATE TABLE q (id INTEGER PRIMARY KEY, job INTEGER)", "CREATE INDEX i ON q (job)")
    numbers = "WITH RECURSIVE i(n) AS (SELECT {} UNION ALL SELECT n + 1 FROM i WHERE n < {}) SELECT n, n * 10 FROM i"
    session.execute(f"INSERT INTO q {numbers.format(1, 1500)}")
    found, last = [], 1500
    for first in (100, 300, 900, 1450):
        session.execute("DELETE FROM q WHERE id < ?", (first,))
        session.execute(f"INSERT INTO q {numbers.format(last + 1, last + 200)}")
        last += 200
        wanted = range(first, last + 1)
        found.append([
            sum(_do(session, "SELECT job FROM q WHERE id = ?",
                    number) == [[number * 10]] for number in wanted) - len(wanted),
            sum(_do(session, "SELECT id FROM q WHERE job = ?",
                    number * 10) == [[number]] for number in wanted) - len(wanted),
            _do(session, "SELECT count(*), min(id), max(id) FROM q WHERE id > 0"),
            _column(session, "SELECT id FROM q ORDER BY id LIMIT 2"),
            _column(session, "SELECT id FROM q WHERE id < ? ORDER BY id DESC LIMIT 2", first + 40),
        ])
    return found


def index_of_the_past():
    database, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, k INTEGER)", "CREATE INDEX i ON t (k)",
                             "INSERT INTO t VALUES (1, 1), (2, 1)")
    past, open_ = database.session(), database.session()
    queries = ("SELECT id FROM t WHERE k = 1 ORDER BY id", "SELECT id FROM t ORDER BY k, id")
    past.execute("BEGIN")
    found = [_each(past, *queries)]
    session.execute("UPDATE t SET k = 2 WHERE id = 1")
    open_.execute("BEGIN")
    open_.execute("UPDATE t SET k = 1 WHERE id = 1")
    found += [_each(past, *queries), _each(open_, *queries), _each(session, *queries)]
    open_.execute("ROLLBACK")
    found += [_each(past, *queries), _each(session, *queries)]
    past.execute("COMMIT")
    return [*found, _each(past, *queries)]


def index_on_new_column():
    database, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY)", "INSERT INTO t VALUES (1), (2), (3)",
                             "ALTER TABLE t ADD COLUMN s TEXT DEFAULT 'new'", "CREATE INDEX i ON t (s)",
                             "INSERT INTO t VALUES (4, 'old')", "UPDATE t SET s = 'old' WHERE id = 1")
    queries = ("SELECT id FROM t WHERE s = 'new' ORDER BY id", "SELECT id FROM t WHERE s = 'old' ORDER BY id",
               "SELECT id, s FROM t WHERE s > 'a' ORDER BY id", "SELECT id FROM t WHERE s IS NULL")
    found = [_each(session, *queries), _do(session, "CREATE UNIQUE INDEX u ON t (s)")]
    database.close()
    _, session = _new()
    return [*found, _each(session, *queries)]


# Constraints


def unique_at_the_end():
    _, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, u TEXT UNIQUE)",
                      "INSERT INTO t VALUES (1, 'a'), (2, 'b'), (3, 'c')")
    everything = "SELECT id, u FROM t ORDER BY id"
    return _each(session, "UPDATE t SET id = id + 1", everything, "UPDATE t SET id = 6 - id", everything,
                 "UPDATE t SET u = CASE u WHEN 'a' THEN 'b' WHEN 'b' THEN 'a' ELSE u END", everything,
                 "UPDATE t SET id = 7", "UPDATE t SET u = 'a' WHERE id = 2", everything,
                 "INSERT INTO t VALUES (9, 'x'), (8, 'x')", everything)


def null_in_keys():
    _, session = _new("CREATE TABLE t (a INTEGER, b INTEGER, c TEXT, UNIQUE (a, b))")
    return _each(session, "INSERT INTO t VALUES (1, NULL, 'x'), (1, NULL, 'x')", "INSERT INTO t VALUES (NULL, 1, 'x')",
                 "INSERT INTO t VALUES (NULL, 1, 'y'), (NULL, NULL, 'y'), (NULL, NULL, 'y')",
                 "INSERT INTO t VALUES (1, 2, 'y')",
                 "INSERT INTO t VALUES (1, 2, 'z')", "UPDATE t SET b = 2 WHERE a = 1 AND b IS NULL",
                 "SELECT count(*) FROM t", "CREATE UNIQUE INDEX i ON t (b, a)", "CREATE UNIQUE INDEX j ON t (c)",
                 "INSERT INTO t VALUES (2, 1, 'z') ON CONFLICT DO NOTHING", "SELECT count(*) FROM t")


def null_in_checks():
    _, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, x INTEGER CHECK (x > 0), y INTEGER NOT NULL, CHECK (x < y))")
    return _each(session, "INSERT INTO t VALUES (1, NULL, 5)", "INSERT INTO t VALUES (2, 0, 5)",
                 "INSERT INTO t VALUES (2, 1, NULL)",
                 "INSERT INTO t VALUES (2, 6, 5)", "INSERT INTO t VALUES (2, 4, 5)",
                 "UPDATE t SET y = y - 1 WHERE id = 1",
                 "UPDATE t SET y = y - 1", "UPDATE t SET x = x - 1, y = y - 1", "INSERT INTO t (y) VALUES ('five')",
                 "SELECT * FROM t ORDER BY id")


def chain_of_references():
    _, session = _new(
        "CREATE TABLE a (id INTEGER PRIMARY KEY)",
        "CREATE TABLE b (id INTEGER PRIMARY KEY REFERENCES a ON DELETE CASCADE ON UPDATE CASCADE)",
        "CREATE TABLE c (id INTEGER PRIMARY KEY REFERENCES b ON DELETE CASCADE ON UPDATE CASCADE)",
        "CREATE TABLE d (n INTEGER, c INTEGER REFERENCES c ON DELETE SET NULL ON UPDATE CASCADE)",
        "INSERT INTO a VALUES (1), (2), (3)", "INSERT INTO b VALUES (1), (2)", "INSERT INTO c VALUES (1), (2)",
        "INSERT INTO d VALUES (1, 1), (2, 2), (3, 2)",
        "CREATE TABLE tree (id INTEGER PRIMARY KEY, up INTEGER REFERENCES tree ON DELETE CASCADE)",
        "INSERT INTO tree VALUES (1, NULL), (2, 1), (3, 2), (4, 3), (5, 4), (6, NULL), (7, 6)")
    found = [session.execute("UPDATE a SET id = id + 10 WHERE id < 3").count]
    found += _sets(session, "SELECT id FROM a", "SELECT id FROM b", "SELECT id FROM c", "SELECT * FROM d")
    found.append(session.execute("DELETE FROM a WHERE id = 12").count)
    found += _sets(session, "SELECT id FROM b", "SELECT id FROM c", "SELECT * FROM d")
    found.append(session.execute("DELETE FROM tree WHERE id = 1").count)
    return [*found, _sorted(_do(session, "SELECT * FROM tree"))]


def exchanged_keys():
    _, session = _new("CREATE TABLE p (id INTEGER PRIMARY KEY)", "INSERT INTO p VALUES (1), (2), (3)",
                      "CREATE TABLE c (n INTEGER, p INTEGER REFERENCES p ON UPDATE CASCADE)",
                      "INSERT INTO c VALUES (1, 1), (2, 2), (3, 3), (4, 1)",
                      "CREATE TABLE tree (id INTEGER PRIMARY KEY, up INTEGER REFERENCES tree ON UPDATE CASCADE)",
                      "INSERT INTO tree VALUES (1, 2), (2, 3), (3, NULL), (4, 1)",
                      "CREATE TABLE q (id INTEGER PRIMARY KEY)", "INSERT INTO q VALUES (1), (3)",
                      "CREATE TABLE r (q INTEGER REFERENCES q)", "INSERT INTO r VALUES (1)")
    children = "SELECT n, p FROM c ORDER BY n"
    return _each(session, "UPDATE p SET id = 3 - id WHERE id < 3", children, "UPDATE p SET id = id + 1", children,
                 "UPDATE p SET id = CASE id WHEN 2 THEN 3 WHEN 3 THEN 4 ELSE 2 END", children,
                 "UPDATE tree SET id = id + 1", "SELECT * FROM tree ORDER BY id",
                 "UPDATE tree SET id = 9 - id, up = 4 WHERE id > 3", "SELECT * FROM tree ORDER BY id",
                 "UPDATE q SET id = 4 - id", "UPDATE q SET id = id + 2")


def references_in_changed_rows():
    _, session = _new("CREATE TABLE tree (id INTEGER PRIMARY KEY, up INTEGER REFERENCES tree ON DELETE SET NULL ON UPDATE CASCADE, "
                      "n INTEGER)", "INSERT INTO tree VALUES (1, NULL, 0), (2, 1, 0), (3, 1, 0), (4, 2, 0)")
    everything = "SELECT * FROM tree ORDER BY id"
    return _each(session, "UPDATE tree SET id = id + 10, n = id", everything,
                 "UPDATE tree SET id = id + 10, up = 13 WHERE id = 12", everything,
                 "UPDATE tree SET id = id + 20, up = 34 WHERE id < 15", everything, "DELETE FROM tree WHERE id = 34",
                 everything)


def references_without_action():
    _, session = _new("CREATE TABLE p (id INTEGER PRIMARY KEY, a INTEGER, b TEXT, UNIQUE (a, b))",
                      "INSERT INTO p VALUES (1, 1, 'x'), (2, 1, 'y'), (3, NULL, NULL)",
                      "CREATE TABLE c (id INTEGER PRIMARY KEY, p INTEGER REFERENCES p, b TEXT, a INTEGER, "
                      "FOREIGN KEY (b, a) REFERENCES p (b, a))",
                      "CREATE TABLE tree (id INTEGER PRIMARY KEY, up INTEGER REFERENCES tree)")
    return _each(session, "INSERT INTO c VALUES (1, 1, 'x', 1), (2, NULL, 'z', NULL)",
                 "INSERT INTO c VALUES (3, 9, NULL, NULL)",
                 "INSERT INTO c VALUES (3, 1, 'z', 1)", "DELETE FROM p WHERE id = 1", "DELETE FROM p WHERE id = 2",
                 "UPDATE p SET id = 4 WHERE id = 1", "UPDATE c SET p = 3 WHERE id = 1",
                 "INSERT INTO tree VALUES (1, 2), (2, 1), (3, 3)", "DELETE FROM tree WHERE id = 1",
                 "DELETE FROM tree WHERE id < 3", "SELECT * FROM tree", "SELECT id FROM p ORDER BY id",
                 "CREATE TABLE d (x INTEGER REFERENCES c (b))", "DROP TABLE p", "DROP TABLE c", "DROP TABLE p")


def conflict_within_statement():
    _, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    counts = [session.execute(sql).count for sql in (
        "INSERT INTO t VALUES (1, 'a'), (1, 'b'), (2, 'c'), (1, 'd') ON CONFLICT (id) DO UPDATE SET v = t.v || excluded.v",
        "INSERT INTO t VALUES (3, 'e'), (3, 'f'), (2, 'g') ON CONFLICT DO NOTHING",
        "INSERT INTO t VALUES (4, 'h'), (4, 'i') ON CONFLICT (id) DO UPDATE SET id = excluded.id + 10")]
    return [counts, _do(session, "SELECT * FROM t ORDER BY id"), _do(session, "INSERT INTO t VALUES (6, 'x'), (6, 'y')")]


def conflict_handling():
    _, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, u INTEGER UNIQUE, n INTEGER DEFAULT 5)",
                      "INSERT INTO t VALUES (1, 10, 0), (2, 20, 0)")
    found = _each(
        session,
        "INSERT INTO t (id, n) VALUES (1, 3) ON CONFLICT (id) DO UPDATE SET n = n + excluded.n WHERE t.n < 3 RETURNING id, n",
        "INSERT INTO t (id, n) VALUES (1, 3) ON CONFLICT (id) DO UPDATE SET n = n + excluded.n WHERE t.n < 3 RETURNING id, n",
        "INSERT INTO t (id, u) VALUES (7, 20) ON CONFLICT (id) DO NOTHING",
        "INSERT INTO t (id, u) VALUES (7, 20) ON CONFLICT DO NOTHING RETURNING id",
        "INSERT INTO t (id, u) VALUES (7, 70), (2, 21) ON CONFLICT (id) DO UPDATE SET u = excluded.u RETURNING *",
        "INSERT INTO t (id, u) VALUES (2, 10) ON CONFLICT (id) DO UPDATE SET u = excluded.u",
        "INSERT INTO t (id, u) VALUES (2, 10) ON CONFLICT (n) DO NOTHING",
        "UPDATE t SET n = n + 1 WHERE id > 1 RETURNING id, n - 1 AS before", "DELETE FROM t WHERE id = 7 RETURNING u, n",
        "SELECT * FROM t ORDER BY id")
    return [_sorted(rows) for rows in found]


def automatic_numbers():
    _, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, x TEXT)")
    found = []
    for sql in ("INSERT INTO t (x) VALUES ('a'), ('b') RETURNING id", "INSERT INTO t VALUES (10, 'c')",
                "INSERT INTO t VALUES (NULL, 'd') RETURNING id", "DELETE FROM t WHERE id > 2",
                "INSERT INTO t (x) VALUES ('e') RETURNING id", "UPDATE t SET id = 40 WHERE x = 'a'",
                "UPDATE t SET id = 1 WHERE x = 'a'", "INSERT INTO t DEFAULT VALUES RETURNING id",
                "INSERT INTO t VALUES (-5, 'f')", "INSERT INTO t VALUES (NULL, 'g') RETURNING id",
                "INSERT INTO t VALUES (9223372036854775807, 'h')",
                "INSERT INTO t (x) VALUES ('i')", "SELECT count(*) FROM t"):
        found.append(_sorted(_do(session, sql)))
    return found


def failed_statements():
    database, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, x INTEGER CHECK (x < 9))",
                             "CREATE INDEX i ON t (x)",
                             "INSERT INTO t VALUES (1, 1), (2, 2)")
    everything = "SELECT id, x FROM t WHERE x > 0 ORDER BY id"
    found = _each(session, "INSERT INTO t VALUES (3, 3), (4, 4), (5, 9)", "INSERT INTO t VALUES (3, 3), (2, 4)",
                  "UPDATE t SET x = x + 7", "UPDATE t SET x = x * 8", "UPDATE t SET x = 'a' WHERE id = 2", everything,
                  "BEGIN", "INSERT INTO t VALUES (3, 3)", "INSERT INTO t VALUES (4, 4), (3, 5)", "DELETE FROM missing",
                  "UPDATE t SET x = x + 6", everything)
    found += [session.in_transaction, *_each(session, "COMMIT", everything), session.in_transaction]
    return [*found, {key: value for key, value in database.statistics().items() if key != "log"}]


def renamed_columns():
    _, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, a INTEGER, CHECK (a > 0 OR t.a = -1))",
                      "CREATE UNIQUE INDEX i ON t (id) WHERE a > 5", "INSERT INTO t VALUES (1, 9)",
                      "CREATE TABLE c (t INTEGER REFERENCES t ON UPDATE CASCADE)", "INSERT INTO c VALUES (1)")
    return _each(session, "ALTER TABLE t RENAME COLUMN a TO b", "INSERT INTO t VALUES (2, 7)",
                 "INSERT INTO t VALUES (3, 0)",
                 "INSERT INTO t VALUES (3, -1)", "SELECT id FROM t WHERE b > 5 AND id = 2", "SELECT a FROM t",
                 "ALTER TABLE t RENAME COLUMN b TO id", "ALTER TABLE t RENAME TO s", "UPDATE s SET id = 5 WHERE id = 1",
                 "SELECT t FROM c", "INSERT INTO s VALUES (6, 0)", "SELECT * FROM t", "ALTER TABLE s DROP COLUMN b",
                 "ALTER TABLE c RENAME TO s", "SELECT id, b FROM s ORDER BY id")


def changed_columns():
    _, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, a INTEGER, b TEXT)",
                      "INSERT INTO t VALUES (1, 1, 'x'), (2, 2, 'y')")
    found = _each(session, "ALTER TABLE t ADD COLUMN c REAL NOT NULL DEFAULT 2", "ALTER TABLE t ADD d TEXT",
                  "ALTER TABLE t ADD e INTEGER NOT NULL", "ALTER TABLE t ADD a INTEGER", "INSERT INTO t (id) VALUES (3)",
                  "ALTER TABLE t DROP COLUMN a", "ALTER TABLE t ADD COLUMN a INTEGER DEFAULT ((1 + 2) * 3)",
                  "ALTER TABLE t DROP COLUMN id", "UPDATE t SET d = 'z' WHERE id = 1", "SELECT * FROM t ORDER BY id")
    return [found, list(session.execute("SELECT * FROM t").columns)]


# Transactions


def snapshot():
    database, a = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, x INTEGER)", "INSERT INTO t VALUES (1, 1), (2, 2)")
    b, everything = database.session(), "SELECT * FROM t ORDER BY id"
    found = [a.in_transaction, *_each(a, "COMMIT", "ROLLBACK", "BEGIN", "BEGIN"), a.in_transaction]
    found += [_do(b, "INSERT INTO t VALUES (3, 3)"), _do(a, everything), _do(a, "UPDATE t SET x = 5 WHERE id = 1")]
    found += [_do(a, everything), _do(b, everything), _do(a, "COMMIT"), _do(a, everything), _do(b, everything)]
    found += [*_each(a, "BEGIN", "DELETE FROM t", everything), _do(b, everything), _do(a, "ROLLBACK"), _do(a, everything)]
    b.execute("BEGIN")
    b.execute("DELETE FROM t WHERE id = 1")
    b.close()
    return [*found, _do(a, everything), _do(b, everything)]


def reader_keeps_its_view():
    database, writer = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, x INTEGER)",
                            "INSERT INTO t VALUES (1, 1), (2, 2), (3, 3)")
    first, second = database.session(), database.session()
    queries = ("SELECT * FROM t ORDER BY id", "SELECT id FROM t WHERE x = 2 ORDER BY id",
               "SELECT count(*) FROM t WHERE x > 0")
    first.execute("BEGIN")
    found = []
    for sql in ("UPDATE t SET x = x + 1", "DELETE FROM t WHERE id = 3", "INSERT INTO t VALUES (4, 2)", "VACUUM"):
        writer.execute(sql)
        found.append(_each(first, *queries))
    second.execute("BEGIN")
    writer.execute("UPDATE t SET x = 9 WHERE id < 3")
    found.append(_each(first, *queries))
    first.execute("COMMIT")
    writer.execute("VACUUM")
    found.append(_each(second, *queries))
    second.execute("COMMIT")
    return [found, _each(second, *queries)]


def own_changes():
    _, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, x INTEGER)", "INSERT INTO t VALUES (1, 1), (2, 2), (3, 3)")
    return [_sorted(rows) for rows in _each(
        session,
        "INSERT INTO t SELECT id + 10, (SELECT count(*) FROM t) FROM t", "SELECT * FROM t",
        "INSERT INTO t VALUES (20, 0), (21, 0) RETURNING id, (SELECT count(*) FROM t)",
        "UPDATE t SET x = (SELECT max(id) FROM t) WHERE id = 1 RETURNING x, (SELECT x FROM t WHERE id = 1)",
        "INSERT INTO t VALUES (1, 0), (2, 0), (30, 0) ON CONFLICT (id) DO UPDATE SET x = (SELECT count(*) FROM t)",
        "SELECT * FROM t WHERE id < 4 OR id = 30", "UPDATE t SET x = id, id = -x WHERE id = 2 RETURNING *",
        "DELETE FROM t WHERE id > 3 RETURNING (SELECT count(*) FROM t)")]


def concurrent_changes():
    database, a = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, n INTEGER)",
                       "INSERT INTO t VALUES (1, 0), (2, 0), (3, 0)")
    b, everything = database.session(), "SELECT * FROM t ORDER BY id"
    found = _each(a, "BEGIN", "SELECT n FROM t WHERE id = 1")
    found += _each(b, "UPDATE t SET n = n + 1 WHERE id = 1", "DELETE FROM t WHERE id = 3", "INSERT INTO t VALUES (4, 0)")
    found += _each(a, "UPDATE t SET n = n + 1 WHERE id = 1", "DELETE FROM t WHERE id = 1", "UPDATE t SET n = n + 1",
                   "UPDATE t SET n = 7 WHERE id = 3", "UPDATE t SET n = 5 WHERE id = 2")
    found += _each(b, "UPDATE t SET n = 6 WHERE id = 2", "UPDATE t SET n = 6 WHERE id = 4", everything)
    found += _each(a, everything, "COMMIT", everything, "UPDATE t SET n = n + 1 WHERE id = 1")
    return [*found, _do(b, everything)]


def keys_of_open_transactions():
    database, a = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, k INTEGER UNIQUE)", "INSERT INTO t VALUES (1, 1)")
    b = database.session()
    found = _each(a, "BEGIN", "UPDATE t SET k = 10 WHERE id = 1", "INSERT INTO t VALUES (2, 2)")
    found += _each(b, "INSERT INTO t VALUES (7, 1)", "INSERT INTO t VALUES (7, 10)", "INSERT INTO t VALUES (2, 7)",
                   "INSERT INTO t VALUES (8, NULL)", "INSERT INTO t VALUES (9, 2) ON CONFLICT DO NOTHING", "BEGIN")
    found += _each(a, "INSERT INTO t VALUES (8, 8)", "COMMIT")
    found += _each(b, "INSERT INTO t VALUES (7, 2)", "INSERT INTO t VALUES (7, 1)", "ROLLBACK",
                   "INSERT INTO t VALUES (7, 1)")
    return [*found, _do(b, "SELECT * FROM t ORDER BY id")]


def keys_that_can_come_back():
    database, a = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, k INTEGER UNIQUE)", "INSERT INTO t VALUES (1, 1)")
    b, c, groups = database.session(), database.session(), "SELECT k, count(*) FROM t GROUP BY k ORDER BY k"
    found = [*_each(a, "BEGIN"), *_each(b, "INSERT INTO t VALUES (2, 2)"),
             *_each(c, "BEGIN", "DELETE FROM t WHERE k = 2")]
    found += [*_each(a, "INSERT INTO t VALUES (3, 2)"), *_each(c, "ROLLBACK"),
              *_each(a, "INSERT INTO t VALUES (3, 2)", "COMMIT")]
    found.append(_do(a, groups))
    found += _each(a, "BEGIN", "INSERT INTO t VALUES (4, 4)", "SAVEPOINT s", "UPDATE t SET k = 5 WHERE id = 4")
    found += _each(b, "INSERT INTO t VALUES (6, 4)", "INSERT INTO t VALUES (6, 5)", "INSERT INTO t VALUES (6, 6)")
    found += _each(a, "ROLLBACK TO s", "COMMIT")
    return [*found, _do(b, groups)]


def references_between_transactions():
    database, a = _new("CREATE TABLE p (id INTEGER PRIMARY KEY, x INTEGER)",
                       "INSERT INTO p VALUES (1, 0), (2, 0), (3, 0), (4, 0)",
                       "CREATE TABLE c (p INTEGER REFERENCES p)")
    b = database.session()
    found = [_do(a, "BEGIN"), _do(b, "INSERT INTO c VALUES (1)")]
    found += _each(a, "DELETE FROM p WHERE id = 1", "UPDATE p SET id = 9 WHERE id = 1", "UPDATE p SET x = 1 WHERE id = 1",
                   "DELETE FROM p WHERE id = 2")
    found += _each(b, "INSERT INTO c VALUES (2)", "INSERT INTO c VALUES (1)")
    found += [_do(a, "COMMIT"), *_each(b, "INSERT INTO c VALUES (2)", "BEGIN", "INSERT INTO c VALUES (3)")]
    found += [_do(a, "DELETE FROM p WHERE id = 3"), _do(b, "ROLLBACK"), _do(a, "DELETE FROM p WHERE id = 3")]
    return [*found,
            *_each(a, "SELECT count(*) FROM c", "SELECT count(*) FROM c LEFT JOIN p ON p.id = c.p WHERE p.id IS NULL")]


def savepoints():
    database, a = _new("CREATE TABLE t (id INTEGER PRIMARY KEY)")
    b, everything = database.session(), "SELECT id FROM t ORDER BY id"
    return [
        _each(a, "SAVEPOINT s", "BEGIN", "INSERT INTO t VALUES (1)", "SAVEPOINT s", "INSERT INTO t VALUES (2)",
              "ROLLBACK TO s",
              everything, "INSERT INTO t VALUES (3)", "ROLLBACK TO s", everything, "INSERT INTO t VALUES (4)",
              "SAVEPOINT u",
              "INSERT INTO t VALUES (5)", "SAVEPOINT s", "INSERT INTO t VALUES (6)", "ROLLBACK TO s", everything,
              "RELEASE s",
              "ROLLBACK TO u", everything, "ROLLBACK TO s", everything, "ROLLBACK TO u", "RELEASE s", "RELEASE s",
              "INSERT INTO t VALUES (7)"),
        _each(b, "INSERT INTO t VALUES (4)", "INSERT INTO t VALUES (7)"),
        _each(a, "COMMIT", everything, "ROLLBACK TO s"),
    ]


def serializable_queries():
    found = []
    for begin in ("BEGIN SERIALIZABLE", "BEGIN SNAPSHOT"):
        database, a = _new("CREATE TABLE duty (name TEXT PRIMARY KEY, here INTEGER)", "CREATE TABLE note (x INTEGER)",
                           "INSERT INTO duty VALUES ('ann', 1), ('bob', 1)", path=begin)
        b, here = database.session(), "SELECT count(*) FROM duty WHERE here = 1"
        for session, name in ((a, "ann"), (b, "bob")):
            found += _each(session, begin, here, f"UPDATE duty SET here = 0 WHERE name = '{name}'")
        found += [_do(a, "COMMIT"), _do(b, "COMMIT"), b.in_transaction, _do(b, here)]
        found += [*_each(a, begin, here), _do(b, "UPDATE duty SET here = 1"), *_each(a, here, "COMMIT")]
        found += [*_each(a, begin, "SELECT * FROM note", "UPDATE note SET x = 1", "INSERT INTO note VALUES (1)"),
                  _do(b, "UPDATE duty SET here = 0"), *_each(a, "COMMIT", "SELECT * FROM note")]
    return found


def serializable_changes():
    database, a = _new("CREATE TABLE t (id INTEGER PRIMARY KEY)", "CREATE TABLE log (n INTEGER)",
                       "INSERT INTO log VALUES (0)")
    b, found = database.session(), []
    for number, sql in enumerate((
            "INSERT INTO log SELECT count(*) FROM t", "UPDATE log SET n = (SELECT count(*) FROM t)",
            "DELETE FROM t WHERE id > 1000", "DELETE FROM log WHERE n IN (SELECT id FROM t)",
            "INSERT INTO log VALUES (0) RETURNING (SELECT count(*) FROM t)", "UPDATE t SET id = 0 WHERE id < 0",
            "INSERT INTO t VALUES (1) ON CONFLICT DO NOTHING", "INSERT INTO log VALUES (0)")):
        _each(a, "BEGIN SERIALIZABLE", sql, "INSERT INTO log VALUES (1)")
        b.execute("INSERT INTO t VALUES (?)", (number + 1,))
        found.append(_do(a, "COMMIT"))
    return [*found, _do(a, "SELECT count(*) FROM log")]


def schema_in_transactions():
    database, a = _new("CREATE TABLE t (id INTEGER PRIMARY KEY)", "INSERT INTO t VALUES (1)")
    b, old, everything = database.session(), database.session(), "SELECT * FROM t ORDER BY id"
    old.execute("BEGIN")
    return [
        _each(a, "BEGIN", "ALTER TABLE t ADD COLUMN x INTEGER DEFAULT 4", "CREATE TABLE u (id INTEGER PRIMARY KEY)",
              "INSERT INTO u VALUES (1)", "INSERT INTO t VALUES (2, 2)", "SAVEPOINT s", "DROP TABLE u", "SELECT * FROM u",
              "ROLLBACK TO s", "SELECT * FROM u", everything),
        _each(b, everything, "SELECT * FROM u", "INSERT INTO t VALUES (3)", "CREATE TABLE v (x INTEGER)"),
        _do(a, "COMMIT"), _each(b, everything, "SELECT * FROM u"),
        _each(old, everything, "SELECT * FROM u", "INSERT INTO t VALUES (4)", "CREATE TABLE v (x INTEGER)", "COMMIT",
              "SELECT * FROM u"),
        _each(a, "BEGIN", "DROP TABLE u", "CREATE TABLE u (y TEXT)", "INSERT INTO u VALUES ('z')",
              "CREATE INDEX i ON t (x)",
              "ROLLBACK", "SELECT * FROM u", "DROP INDEX i", "INSERT INTO u VALUES (2)"),
        _each(b, "BEGIN", "INSERT INTO t VALUES (5, 5)"), _do(a, "CREATE TABLE w (x INTEGER)"), _do(b, "COMMIT"),
        _each(a, "CREATE TABLE w (x INTEGER)", "SELECT * FROM w", everything),
    ]


def old_versions():
    database, a = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, x INTEGER)", "CREATE INDEX i ON t (x)",
                       "INSERT INTO t VALUES (1, 1), (2, 2), (3, 3)")
    b = database.session()

    def state():
        return {name: number for name, number in database.statistics().items() if name != "log"}

    found = [state()]
    for end in ("COMMIT", "ROLLBACK"):
        _each(b, "BEGIN", "SELECT * FROM t")
        _each(a, "UPDATE t SET x = x + 1", "UPDATE t SET x = x + 1 WHERE id < 3", "DELETE FROM t WHERE x > 5")
        found.append(state()["versions"] > 3)
        b.execute(end)
        found.append(state())
    _each(a, "BEGIN", "UPDATE t SET x = x + 1", "INSERT INTO t VALUES (9, 9)", "DELETE FROM t WHERE id = 1", "ROLLBACK")
    found.append(state())
    a.execute("DELETE FROM t")
    return [*found, state()]


# Files

_IDS = "SELECT id FROM t ORDER BY id"


def restart():
    database, session = _new(
        "CREATE TABLE p (id INTEGER PRIMARY KEY, name TEXT NOT NULL DEFAULT 'it''s', r REAL, UNIQUE (name, r))",
        "CREATE TABLE c (id INTEGER PRIMARY KEY, p INTEGER REFERENCES p ON DELETE SET NULL ON UPDATE CASCADE, CHECK (coalesce(p, 0) < 90))",
        "CREATE UNIQUE INDEX i ON c (p) WHERE id > 1", "INSERT INTO p (r) VALUES (1), (0.1), (NULL)",
        "INSERT INTO c VALUES (1, 1), (2, 1), (3, 3)", "ALTER TABLE c ADD COLUMN x TEXT DEFAULT 'a\nb'",
        "UPDATE p SET id = 7 WHERE id = 3")
    database.close()
    statements = ("SELECT * FROM p ORDER BY id", "SELECT * FROM c ORDER BY id", "INSERT INTO p VALUES (8, NULL, 1)",
                  "INSERT INTO p (r) VALUES (0.1)", "INSERT INTO p VALUES (95, 'x', 1)", "INSERT INTO c (p) VALUES (95)",
                  "INSERT INTO c (p) VALUES (5)",
                  "INSERT INTO c (p) VALUES (1)", "INSERT INTO c (id, p) VALUES (0, 1)", "DELETE FROM p WHERE id = 1",
                  "SELECT id, p, x FROM c ORDER BY id", "SELECT id FROM c WHERE p = 7 AND id > 1",
                  "CREATE TABLE p (x INTEGER)",
                  "INSERT INTO p (name) VALUES ('new') RETURNING id")
    return [_start("db", *statements), _start("db", *statements[:2])]


def numbers_after_restart():
    database, _ = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, x TEXT)", "INSERT INTO t (x) VALUES ('a'), ('b'), ('c')",
                       "DELETE FROM t WHERE id > 1")
    database.close()
    insert, clear = "INSERT INTO t (x) VALUES ('d') RETURNING id", "DELETE FROM t WHERE id > 1"
    return [_start("db", insert, clear), _start("db", "CHECKPOINT", insert, clear), _start("db", insert)]


def undone_work():
    database, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, x INTEGER)", "INSERT INTO t VALUES (1, 1), (2, 2)")
    everything = "SELECT * FROM t ORDER BY id"
    found = _each(session, "BEGIN", "INSERT INTO t VALUES (3, 3)", "SAVEPOINT s", "UPDATE t SET x = 9",
                  "DELETE FROM t WHERE id = 1",
                  "ROLLBACK TO s", "INSERT INTO t VALUES (4, 4)", "COMMIT", "BEGIN",
                  "INSERT INTO t VALUES (5, 5), (6, 6), (1, 1)",
                  "INSERT INTO t VALUES (7, 7)", "COMMIT", everything)
    database.close()
    return [*found, _start("db", everything)]


def torn_end():
    _new("CREATE TABLE t (id INTEGER PRIMARY KEY)", "INSERT INTO t VALUES (1)", "INSERT INTO t VALUES (2)")
    found = []
    for lost in (1, 5, 20):
        path = _copy("db", f"torn{lost}")
        _cut(path, _log_size(path) - lost)
        found.append([_start(path, _IDS, f"INSERT INTO t VALUES ({number})") for number in (10, 11)])
        found[-1].append(_start(path, _IDS))
    return found


def every_cut():
    """The states that appear when the log ends at each of its bytes."""
    _, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY)")
    first = _log_size("db")
    _each(session, "INSERT INTO t VALUES (1)", "INSERT INTO t VALUES (2), (3)", "BEGIN", "DELETE FROM t WHERE id = 2",
          "SAVEPOINT s", "DELETE FROM t WHERE id = 3", "ROLLBACK TO s", "INSERT INTO t VALUES (4)", "COMMIT",
          "UPDATE t SET id = 5 WHERE id = 1")
    path, size, found = _copy("db", "cut"), _log_size("db"), []
    for end in range(size, first - 1, -1):
        _cut(path, end)
        found.append(_start(path, _IDS))
    return _without_repeats(found)


def _flipped(path, name, place):
    with open(os.path.join(path, name), "r+b") as file:
        file.seek(place)
        value = file.read(1)[0]
        file.seek(place)
        file.write(bytes([value ^ 1]))


def damaged_files():
    """What happens when one byte is wrong, from the first one to the last one."""
    database, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY)",
                             *(f"INSERT INTO t VALUES ({n})" for n in range(1, 5)))
    found = []
    for name in ("log", "checkpoint"):
        if name == "checkpoint":
            session.execute("CHECKPOINT")
        states = []
        for place in range(0, os.path.getsize(os.path.join("db", name)), 3):
            path = _copy("db", "damaged")
            _flipped(path, name, place)
            states.append(_start(path, _IDS))
        found.append(_without_repeats(states))
    return found


def lost_transactions():
    """Some are open when the computer stops. Their records are already in the log."""
    database, first = _new("CREATE TABLE t (id INTEGER PRIMARY KEY)")
    first.execute("BEGIN")
    others = [database.session() for _ in range(5)]
    for number, other in enumerate(others):
        _each(other, "BEGIN", f"INSERT INTO t VALUES ({100 + number})")
    _each(first, "INSERT INTO t VALUES (1)", "COMMIT")
    path = _copy("db", "crash")
    return [_start(path, *(f"INSERT INTO t VALUES ({number})" for number in range(2, 9)), _IDS), _start(path, _IDS),
            _start(path, "CHECKPOINT", "INSERT INTO t VALUES (100)", _IDS), _start(path, _IDS)]


def checkpoint_in_between():
    database, a = _new("CREATE TABLE t (id INTEGER PRIMARY KEY)", "INSERT INTO t VALUES (1)")
    b = database.session()
    _each(a, "BEGIN", "INSERT INTO t VALUES (2)", "SAVEPOINT s", "INSERT INTO t VALUES (3)")
    _each(b, "CHECKPOINT", "INSERT INTO t VALUES (4)")
    _copy("db", "lost")
    _each(a, "ROLLBACK TO s", "INSERT INTO t VALUES (5)", "CHECKPOINT", "INSERT INTO t VALUES (6)", "COMMIT")
    _copy("db", "done")
    _each(a, "BEGIN", "CREATE TABLE u (x INTEGER)", "INSERT INTO u VALUES (1)", "CHECKPOINT", "COMMIT")
    database.close()
    return [_start(path, _IDS, "SELECT * FROM u") for path in ("lost", "done", "db")]


def starts_after_checkpoint():
    database, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY)",
                             *(f"INSERT INTO t VALUES ({n})" for n in range(1, 6)),
                             "DELETE FROM t WHERE id > 1", "CHECKPOINT")
    database.close()
    found = [_start("db", _IDS, f"INSERT INTO t VALUES ({number})") for number in (10, 11, 12)]
    return [*found, _start("db", _IDS, "CHECKPOINT"), _start("db", _IDS, "DELETE FROM t WHERE id = 11"),
            _start("db", _IDS)]


def crash_between_files():
    _, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY)", "CREATE TABLE gone (x INTEGER)",
                      "INSERT INTO t VALUES (1)",
                      "INSERT INTO gone VALUES (1)", "CHECKPOINT", "INSERT INTO gone VALUES (2)",
                      "INSERT INTO t VALUES (2)",
                      "DELETE FROM t WHERE id = 1", "DROP TABLE gone")
    path = _copy("db", "between")
    session.execute("CHECKPOINT")
    shutil.copy(os.path.join("db", "checkpoint"), path)
    return [_start(path, _IDS, "SELECT * FROM gone", "INSERT INTO t VALUES (3)"), _start(path, _IDS)]


def conditions_after_restart():
    database, session = _new(
        "CREATE TABLE t (id INTEGER PRIMARY KEY, a INTEGER, b INTEGER DEFAULT ((1 + 2) * 3), "
        "CHECK ((a + b) * 2 > 10), CHECK (10 - (a - b) > 5))",
        "CREATE UNIQUE INDEX i ON t (b) WHERE (a - 1) * 2 = 8", "INSERT INTO t VALUES (1, 5, 9)")
    probes = [f"INSERT INTO t (a, b) VALUES ({a}, {b})" for a, b in (
        (1, 1), (1, 5), (6, 2), (7, 1), (9, 5), (5, 9), (10, 9))]
    statements = ("BEGIN", *probes, "INSERT INTO t (a) VALUES (8)", "SELECT a, b FROM t ORDER BY a, b", "ROLLBACK")
    found = [_each(session, *statements)]
    database.close()
    return [*found, _start("db", *statements)]


def reserved_words():
    database, session = _new(
        'CREATE TABLE "order" ("group" INTEGER CHECK ("group" > 0), "select" TEXT DEFAULT \'x\', "a b" INTEGER, "Up" INTEGER)',
        'CREATE INDEX "where" ON "order" ("Up") WHERE "Up" > 0', 'INSERT INTO "order" VALUES (1, \'y\', 2, 3)')
    text = database.dump()
    database.close()
    statements = ('INSERT INTO "order" ("group") VALUES (0)', 'INSERT INTO "order" ("group", "Up") VALUES (4, 5)',
                  'SELECT * FROM "order" ORDER BY "group"', 'SELECT "a b" FROM "order" WHERE "Up" = 3',
                  'SELECT up FROM "order"')
    found = [_start("db", *statements)]
    other = _loaded(text, "other")
    return [*found, other if isinstance(other, dict) else _each(other.session(), *statements)]


def _records(path):
    """The log as the documentation describes it: numbers and contents."""
    with open(os.path.join(path, "log"), "rb") as file:
        data = file.read()
    position, found = 13, []
    while position < len(data):
        size, checksum, number = struct.unpack_from("<IIQ", data, position)
        content = data[position + 16:position + 16 + size]
        if zlib.crc32(data[position + 8:position + 16] + content) != checksum:
            raise ValueError("wrong checksum")
        found.append((number, json.loads(content)))
        position += 16 + size
    return data[:13].decode(), found


def _applied(records):
    """The rows that the log describes, by table."""
    pending, tables = {}, {}
    for number, content in records:
        changes = pending.setdefault(content["transaction"], [])
        if content["kind"] == "undo":
            pending[content["transaction"]] = [change for change in changes if change[0] <= content["to"]]
        elif content["kind"] in ("commit", "abort"):
            for _, change in pending.pop(content["transaction"]) if content["kind"] == "commit" else ():
                if change["kind"] == "row":
                    rows = tables.setdefault(change["table"], {})
                    rows[change["row"]] = change["values"]
        else:
            changes.append((number, content))
    return sorted(sorted(values for values in rows.values() if values is not None) for rows in tables.values())


def log_format():
    database, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, x TEXT)", "INSERT INTO t VALUES (1, 'a'), (2, 'é')")
    _each(session, "INSERT INTO t VALUES (3, 'c'), (1, 'd')", "BEGIN", "UPDATE t SET x = 'e' WHERE id = 2", "SAVEPOINT s",
          "DELETE FROM t", "ROLLBACK TO s", "INSERT INTO t VALUES (4, 'f')", "INSERT INTO t VALUES (5, 'g'), (4, 'h')",
          "COMMIT",
          "BEGIN", "DELETE FROM t", "ROLLBACK")
    database.close()
    magic, first = _records("db")
    _start("db", "CHECKPOINT", "INSERT INTO t VALUES (6, 'i')")
    _start("db", "UPDATE t SET x = 'j' WHERE id = 6")
    _, second = _records("db")
    numbers = [number for number, _ in first + second]
    return [magic, _applied(first), _applied(second), numbers == sorted(set(numbers)), sorted(os.listdir("db"))]


# A directory as the first version has written it.
_OLDER = {
    "log":
        "eNpzCfXz8fTT9fF31zXkcmNgYPC1O2vKzwAB1UrZmXkpSlZKRfnlSjpKJUWJecWJySWZ+XlKVuZAfmJSTqqSlaEOWN7KWEepLDGnNLVYySoa"
        "yE5W0skrzcmJrVUEmmTS3VsigG5qcn5ubmYJhsG1HkBFDyZtLRYkwhkWcGcYQ51hiOQMQx1DHaBDM0vUi5Via+2AZuXq3N8hRJa5RghzQf6q"
        "VQeacMJjva4wummleSn52IzLB7oN4rlCBYlvImQ5AjWMjXUs4J4DhXKM5z5eUeJC2aIWABB/jJI=",
    "checkpoint":
        "eNqVUu1K3EAULe2/PkU4f1Lhruxk1ULAgtigoqxl2UIhhJCdjBibncRJgiuLb+Ob+Cw+h70z+9F12x+aH8Odueeee+85+f5zeHE27B2fRsfn"
        "Py7PhuOe+Nz79MF9z8OXj3MYJSuTIxR7hNZkuslkW1Qa4VdCNblRsnVhm01K1SCM54sQ4RyFLSPobMpX1CDcFXl7jXBAkFXZTbUtiC2OwL2j"
        "k2gE6lNrOkW6K0t3JBQvKAjj6NcYJBYA+DPv3scaYxgwio4uQAFdZWWzSZEQCp2rmZswDgh1WuRpbYppZu5BcT/ZaIrVO7MecCHnxTIP433z"
        "BNak8lrJ35aTY6OulFFauh7JA++tZm1qqju3r7vobjpRxt353c0ieB08PfLau/vcL+DhMeEVdvsJc2yJOViLKf+KufdeMetNgPhHKyv3JiL4"
        "H6JZuzFYpuEXre83bAg4aLCluZ3yjZrvW2id6rTTxW2nrPwUvAIvE68cwBfN3vR3vMuRx+Gh1xM72LYltk4K1xsya2SW299qFSXvck3QyrCA"
        "Drg0efgD5oAEHw==",
}


def older_files():
    os.makedirs("old")
    for name, text in _OLDER.items():
        with open(os.path.join("old", name), "wb") as file:
            file.write(zlib.decompress(base64.b64decode(text)))
    everything = ("SELECT * FROM p ORDER BY id", "SELECT * FROM c ORDER BY id")
    return [_start("old", *everything, "INSERT INTO c (p, n) VALUES (9, 1)", "INSERT INTO c (p, n) VALUES (1, 7)",
                   "INSERT INTO c (p, n) VALUES (1, 0)", "INSERT INTO p (name) VALUES ('b') RETURNING id",
                   "INSERT INTO p (name, r) VALUES ('b', 3)", "DELETE FROM p WHERE id = 2",
                   "SELECT id FROM c ORDER BY id"),
            _start("old", *everything)]


# Interface


def dump_of_a_tree():
    database, _ = _new("CREATE TABLE tree (id INTEGER PRIMARY KEY, up INTEGER REFERENCES tree)",
                       "INSERT INTO tree VALUES (1, 2), (2, 3), (3, 1), (4, 4), (5, NULL)")
    other = _loaded(database.dump(), "other")
    if isinstance(other, dict):
        return other
    return [_sorted(_do(other.session(), "SELECT * FROM tree")), other.dump() == database.dump()]


def dump_keeps_values():
    database, session = _new("CREATE TABLE t (id INTEGER PRIMARY KEY, r REAL, n INTEGER, s TEXT)")
    values = [(0.1 + 0.2, 2**63 - 1, "it's"), (1 / 3, -(2**63), "a;b--c"), (1e300, 0, "x\ny\t"), (5e-324, None, ""),
              (123456789.12345678, -1, "五月"), (3.0, 1, '"q"'), (None, 2, None), (-2.5e-7, 3, "\\n")]
    for row in values:
        session.execute("INSERT INTO t (r, n, s) VALUES (?, ?, ?)", row)
    other = _loaded(database.dump(), "other")
    return other if isinstance(other, dict) else _do(other.session(), "SELECT r, n, s FROM t ORDER BY id")


def dump_and_load():
    database, session = _new(
        "CREATE TABLE p (id INTEGER PRIMARY KEY, \"Na me\" TEXT NOT NULL DEFAULT 'a''b', n INTEGER, "
        "m INTEGER CHECK (m IS NULL OR m IN (1, 2)))",
        "CREATE TABLE c (a INTEGER, b TEXT, p INTEGER REFERENCES p ON DELETE CASCADE ON UPDATE SET NULL, PRIMARY KEY (b, a), UNIQUE (p, a))",
        "CREATE UNIQUE INDEX i ON c (a) WHERE a > 5 AND b LIKE 'x%'", "CREATE INDEX j ON c (p, b)",
        "INSERT INTO p VALUES (3, 'z', 9, 1), (1, 'y', NULL, NULL)",
        "INSERT INTO c VALUES (1, 'x', 3), (7, 'x', 1)", "ALTER TABLE c ADD COLUMN d REAL DEFAULT 0.5",
        "ALTER TABLE p DROP COLUMN n",
        "BEGIN", "INSERT INTO p VALUES (9, 'open', 1)")
    other = _loaded(database.dump(), "other")
    if isinstance(other, dict):
        return other
    session = other.session()
    return [other.dump() == database.dump(),
            _each(session, "SELECT * FROM p ORDER BY id", "SELECT * FROM c ORDER BY a",
                  "INSERT INTO c VALUES (7, 'xy', NULL, 1)",
                  "INSERT INTO c VALUES (1, 'x', NULL, 1)", "INSERT INTO c VALUES (1, 'q', 3, 1)",
                  "INSERT INTO c VALUES (4, 'q', 8, 1)",
                  "INSERT INTO c (a, b) VALUES (NULL, 'q')", "UPDATE p SET id = 30 WHERE id = 3",
                  "DELETE FROM p WHERE id = 1",
                  "SELECT * FROM c", "INSERT INTO p (id) VALUES (5) RETURNING *", "INSERT INTO p (m) VALUES (5)",
                  "DROP INDEX j", "DROP INDEX i")]


def _shell(text):
    done = subprocess.run([sys.executable, "-B", "-m", "dunlin", os.path.abspath("shell")], input=text.encode(),
                          cwd=PROJECT,  # noqa: F821
                          capture_output=True, env={**os.environ, "PYTHONUTF8": "1"})
    errors = [line.split(":")[0] for line in done.stderr.decode().splitlines()]
    return [done.stdout.decode().splitlines(), errors, done.returncode]


def command_line():
    return [
        _shell("CREATE TABLE t (id INTEGER PRIMARY KEY, x TEXT); INSERT INTO t (x) VALUES ('a;b'), ('c''\nd\te\\'), (NULL); -- a; b\n"
               "SELECT * FROM t\nORDER BY id; /* ; */ SELECT 1.0,\n 2;\nSELECT count(*) FROM t;"),
        _shell("SELECT 1; SELEC 2; SELECT nothing; SELECT 3;\nINSERT INTO t (id) VALUES (1);\n"),
        _shell("BEGIN; DELETE FROM t;\n.session b\nSELECT count(*) FROM t;\nINSERT INTO t (id) VALUES (1);\n.session main\n"
               "SELECT count(*) FROM t; ROLLBACK;\n.session b\nSELECT count(*) FROM t;\n"),
        _shell(""),
    ]


def dot_in_a_text():
    return _shell("CREATE TABLE t (x TEXT);\nINSERT INTO t VALUES ('first\n.dump\n.session x\n');\nSELECT x,\n.5 FROM t;\n"
                  "SELECT 'a\n\n;\n.b' FROM t;\n")


def scripts():
    from dunlin import DunlinError

    database, session = _new()
    results = session.script("CREATE TABLE t (x TEXT); INSERT INTO t VALUES ('a;b'), ('--c'); ; /* ; */ SELECT x AS y, 1 FROM t ORDER BY x;"
                             "SELECT count(*) FROM t -- ;")
    found = [[list(result.columns), [list(row) for row in result.rows], result.count] for result in results]
    try:
        session.script("INSERT INTO t VALUES ('d'); INSERT INTO u VALUES (1); INSERT INTO t VALUES ('e')")
    except DunlinError as problem:
        found.append(problem.code)
    found += [_do(session, "SELECT count(*) FROM t"), _do(session, "SELECT ?, ?, ?, ?", True, None, 0.5, "x"),
              _do(session, "SELECT ?"),
              _do(session, "SELECT 1; SELECT 2"), _do(session, "SELECT 'open"), _do(session, "")]
    database.close()
    return [*found, _do(session, "SELECT 1")]


# Speed


def _filled(count, *more):
    return _new("CREATE TABLE t (id INTEGER PRIMARY KEY, k INTEGER, v INTEGER)", *more,
                f"INSERT INTO t WITH RECURSIVE i(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM i WHERE n < {count}) "
                "SELECT n, n * 7919 % 100003, n % 10 FROM i")


def fast_running_totals():
    _, session = _filled(20_000)
    return _do(session, "SELECT max(q.a), sum(q.b), max(q.c) FROM (SELECT sum(id) OVER (ORDER BY id) AS a, "
                        "count(*) OVER (PARTITION BY v ORDER BY k) AS b, max(k) OVER (ORDER BY id) AS c FROM t) AS q")


def fast_joins():
    _, session = _filled(12_000)
    return _each(session, "SELECT count(*), sum(a.v) FROM t AS a JOIN t AS b ON a.k = b.k AND a.v <= b.v",
                 "SELECT count(*), sum(a.v) FROM t AS a JOIN t AS b ON b.k = a.k",
                 "SELECT count(*), count(b.id) FROM t AS a LEFT JOIN t AS b ON b.k = a.id AND b.v < 5",
                 "SELECT count(*) FROM t AS a, t AS b WHERE b.id = a.k + 1")


def fast_with_index():
    _, session = _filled(20_000, "CREATE INDEX i ON t (k)", "CREATE INDEX j ON t (v, k)")
    found = [0, 0, 0, 0, 0]
    for number in range(1, 1_201):
        found[0] += len(_do(session, "SELECT * FROM t WHERE id = ?", number))
        found[1] += len(_do(session, "SELECT * FROM t WHERE k BETWEEN ? AND ? + 20", number, number))
        found[2] += _do(session, "SELECT k FROM t ORDER BY k DESC LIMIT 1 OFFSET ?", number % 9)[0][0]
        found[3] += _do(session, "SELECT k FROM t WHERE v = ? AND k > 500 ORDER BY k LIMIT 1", number % 10)[0][0]
        found[4] += len(_do(session, "SELECT id FROM t WHERE k IN (?, ?, -5)", number, number + 1))
    return found


def fast_subqueries():
    _, session = _filled(20_000)
    return _each(session, "SELECT count(*) FROM t WHERE k > (SELECT avg(u.k) FROM t AS u WHERE u.v = t.v)",
                 "SELECT count(*) FROM t WHERE id IN (SELECT k FROM t) AND EXISTS (SELECT 1 FROM t AS u WHERE u.v = t.v AND u.k < 50)")


# Random statements, compared with other programs


_TABLES = {"a": (("id", "i"), ("x", "i"), ("y", "i"), ("r", "r"), ("s", "t")),
           "b": (("id", "i"), ("x", "i"), ("z", "i"), ("s", "t")),
           "c": (("id", "i"), ("y", "i"), ("z", "i"), ("r", "r"))}
_KINDS = {"i": "INTEGER", "r": "REAL", "t": "TEXT"}


class _Queries:
    """Random queries that mean the same in dunlin and in SQLite."""

    def __init__(self, random):
        self.random = random
        self.names = 0

    def often(self, share):
        return self.random.random() < share

    def one(self, *choices):
        return self.random.choice(choices)

    def name(self, letter):
        self.names += 1
        return f"{letter}{self.names}"

    def value(self, kind):
        if self.often(0.18):
            return "NULL"
        if kind == "t":
            return self.one("''", "'a'", "'ab'", "'B'", "'abc'", "'b%'", "'Ab'")
        return str(self.random.randint(-3, 6) if kind == "i" else self.random.randint(-8, 12) / 4)

    def column(self, columns, kind):
        found = [name for name, own in columns if own == kind]
        return self.random.choice(found) if found else None

    def number(self, columns, depth=2):
        if depth <= 0 or self.often(0.45):
            return self.often(0.8) and self.column(columns, "i") or self.value("i")
        a, b = self.number(columns, depth - 1), self.number(columns, depth - 1)
        form = self.random.random()
        if form < 0.55:
            return f"({a} {self.one('+', '-', '*', '/', '%')} {b})"
        if form < 0.85:
            return self.one(f"coalesce({a}, {b})", f"nullif({a}, {b})", f"max({a}, {b})", f"abs({a})", f"(- {a})",
                            f"length({self.text(columns, 0)})")
        return f"(CASE WHEN {self.condition(columns, depth - 1)} THEN {a} ELSE {b} END)"

    def text(self, columns, depth=1):
        if depth <= 0 or self.often(0.7):
            return self.often(0.85) and self.column(columns, "t") or self.value("t")
        a, b = self.text(columns, depth - 1), self.text(columns, depth - 1)
        return self.one(f"({a} || {b})", f"upper({a})",
                        f"substr({a}, {self.random.randint(-3, 3)}, {self.random.randint(0, 3)})")

    def real(self, columns):
        return self.often(0.8) and self.column(columns, "r") or self.value("r")

    def condition(self, columns, depth=2, below=0):
        if below and self.often(0.22):
            return self.with_subquery(columns, below)
        if depth > 0 and self.often(0.45):
            return (f"({self.condition(columns, depth - 1, below)} {self.one('AND', 'AND', 'OR')} "
                    f"{self.condition(columns, depth - 1, below)})")
        if depth > 0 and self.often(0.12):
            return f"NOT {self.condition(columns, depth - 1, below)}"
        a, b, test = self.number(columns, 1), self.number(columns, 1), self.one("=", "=", "<>", "<", "<=", ">", ">=")
        plain, inverted = self.number(columns, 0), self.one("", "NOT ")
        form = self.random.random()
        if form < 0.4:
            return f"{a} {test} {b}"
        if form < 0.58:
            return self.one(f"{self.real(columns)} {test} {plain}", f"{self.text(columns)} {test} {self.text(columns)}")
        if form < 0.7:
            return self.one(f"{a} IS {inverted}NULL", f"{a} IS {inverted}NULL",
                            f"{plain} IS {inverted}{self.number(columns, 0)}")
        if form < 0.8:
            return f"{a} {inverted}BETWEEN {plain} AND {self.number(columns, 0)}"
        if form < 0.92:
            return f"{a} {inverted}IN ({', '.join(self.number(columns, 0) for _ in range(self.random.randint(0, 3)))})"
        return f"{self.text(columns)} {inverted}LIKE {self.one(*(chr(39) + p + chr(39) for p in ('%b%', 'a%', '_b', '%', 'A_')), 'NULL')}"

    def source(self, nested=False):
        if nested and self.often(0.25):
            (query, columns), name = self.select(plain=True), self.name("d")
            return f"({query}) AS {name}", [(f"{name}.{column}", kind) for column, kind in columns]
        table, name = self.one(*_TABLES), self.name("t")
        return f"{table} AS {name}", [(f"{name}.{column}", kind) for column, kind in _TABLES[table]]

    def sources(self, nested, most=2):
        text, columns = self.source(nested)
        for _ in range(self.random.randint(0, most)):
            other, more = self.source(nested)
            join = self.one("JOIN", "JOIN", "LEFT JOIN", "LEFT JOIN", "RIGHT JOIN", "FULL JOIN", "CROSS JOIN")
            both = columns + more
            if join != "CROSS JOIN":
                left, right = self.column(columns, "i"), self.column(more, "i")
                other += f" ON {left} = {right}" if left and right and self.often(0.75) else f" ON {self.condition(both, 1)}"
                if self.often(0.5):
                    other += f" {self.one('AND', 'AND', 'OR')} {self.condition(self.one(both, columns, more), 0)}"
            text, columns = f"{text} {join} {other}", both
        return text, columns

    def with_subquery(self, columns, below):
        text, own = self.source()
        column, plain, inverted = self.column(own, "i"), self.number(columns, 0), self.one("", "NOT ")
        where = f"{self.column(own, 'i')} {self.one('=', '=', '<')} {self.column(columns, 'i') or 1}" if self.often(0.6) \
            else self.condition(own, 0)
        if below > 1 and self.often(0.4):
            where += f" AND {self.with_subquery(columns + own, below - 1)}"
        rest = f"FROM {text} WHERE {where})"
        return self.one(f"{inverted}EXISTS (SELECT 1 {rest}", f"{plain} {inverted}IN (SELECT {column} {rest}",
                        f"{plain} {self.one('=', '<', '>=')} (SELECT {self.one('max', 'min', 'count', 'sum')}({column}) {rest}")

    def aggregate(self, columns):
        only = "" if self.often(0.7) else f" FILTER (WHERE {self.condition(columns, 0)})"
        if self.often(0.2):
            return f"count(*){only}"
        value = self.one(self.number(columns, 1), self.real(columns))
        return f"{self.one('count', 'sum', 'sum', 'avg', 'min', 'max')}({'DISTINCT ' * self.often(0.25)}{value}){only}"

    def select(self, plain=False, grouped=0.1, joins=1, below=2):
        text, columns = self.sources(not plain and joins > 1, joins)
        rest = f" FROM {text}" + (f" WHERE {self.condition(columns, 2, 0 if plain else below)}" if self.often(0.6) else "")
        if self.often(grouped):
            keys = [key for key in (self.column(columns, "i") for _ in range(self.random.randint(0, 2))) if key]
            items = [(key, "i") for key in keys]
            items += [(self.aggregate(columns), "r") for _ in range(self.random.randint(1, 3))]
            rest += f" GROUP BY {', '.join(keys)}" if keys else ""
            rest += f" HAVING {self.aggregate(columns)} {self.one('>', '<', '=', '<>')} {self.value('i')}" if self.often(0.3) else ""
        else:
            items = [self.one((self.number(columns), "i"), (self.number(columns), "i"), (self.text(columns), "t"),
                              (self.real(columns), "r"))
                     for _ in range(self.random.randint(1, 3))]
        named = [(item, self.name("c"), kind) for item, kind in items]
        distinct = "DISTINCT " if self.often(0.2) else ""
        return (f"SELECT {distinct}{', '.join(f'{item} AS {name}' for item, name, _ in named)}{rest}",
                [(name, kind) for _, name, kind in named])

    def window(self):
        table = self.one(*_TABLES)
        columns = _TABLES[table]
        keys = [name for name, kind in columns if kind == "i"]
        value, key = self.random.choice(keys), self.random.choice(keys[1:])
        part = f"PARTITION BY {self.random.choice(keys[1:])} " if self.often(0.6) else ""
        order = f"ORDER BY {key}{self.one('', ' DESC', ' NULLS LAST', ' DESC NULLS FIRST')}"
        frame = ""
        if self.often(0.5):
            call = self.one("rank()", "dense_rank()",
                            *(f"{name}({value})" for name in ("sum", "count", "min", "max", "avg")),
                            f"sum({value}) FILTER (WHERE {self.condition(columns, 0)})")
            order = "" if "rank" not in call and self.often(0.2) else order
        else:
            order += ", id"
            call = self.one("row_number()", f"lag({value})", f"lead({value}, 2, -99)", f"first_value({value})",
                            f"last_value({value})", f"sum({value})", "count(*)", f"min({value})")
            if call[0] not in "rl" or call.startswith("last"):
                frame = self.one("", "", *(f" ROWS BETWEEN {bounds}" for bounds in (
                    "1 PRECEDING AND 1 FOLLOWING", "UNBOUNDED PRECEDING AND CURRENT ROW",
                    "CURRENT ROW AND UNBOUNDED FOLLOWING",
                    "2 PRECEDING AND 1 PRECEDING", "1 FOLLOWING AND 2 FOLLOWING", "UNBOUNDED PRECEDING AND 1 PRECEDING")))
        return f"SELECT id, {call} OVER ({part}{order}{frame}) AS w FROM {table} WHERE {self.condition(columns, 0)}"

    def combined(self):
        first, columns = self.select(below=0)
        while True:
            second, others = self.select(below=0)
            if len(others) == len(columns):
                return f"{first} {self.one('UNION', 'UNION ALL', 'INTERSECT', 'EXCEPT')} {second}"

    def in_order(self, query, count):
        """The query with an order that decides about everything, and whether it has got one."""
        terms = [f"{place + 1}{self.one('', ' DESC', ' NULLS LAST', ' DESC NULLS FIRST')}"
                 for place in self.random.sample(range(count), count)]
        limit = ""
        if self.often(0.6):
            limit = f" LIMIT {self.random.randint(0, 6)}" + self.one("", f" OFFSET {self.random.randint(0, 3)}")
        return f"{query} ORDER BY {', '.join(terms)}{limit}"

    def statements(self, theme):
        """Pairs of a kind and a statement. Only dunlin gets those of the kind index."""
        for table, columns in _TABLES.items():
            defined = ", ".join(f"{name} {_KINDS[kind]}{' PRIMARY KEY' * (name == 'id')}" for name, kind in columns)
            yield "change", f"CREATE TABLE {table} ({defined})"
            for _ in range(self.random.randint(0, 2)):
                chosen = self.random.sample([name for name, _ in columns], self.random.randint(1, 3))
                where = f" WHERE {self.condition(columns, 0)}" if self.often(0.3) else ""
                yield "index", f"CREATE INDEX {self.name('i')} ON {table} ({', '.join(chosen)}){where}"
            for number in range(self.one(0, 4, 8, 12, 16)):
                yield "change", f"INSERT INTO {table} VALUES ({', '.join([str(number), *(self.value(kind) for _, kind in columns[1:])])})"
        for _ in range(40):
            if theme == "conditions" and self.often(0.3):
                table = self.one(*_TABLES)
                columns = _TABLES[table]
                name, kind = self.random.choice(columns[1:])
                value = {"i": self.number, "r": self.real, "t": self.text}[kind](columns)
                yield "change", self.one(
                    f"UPDATE {table} SET {name} = {value} WHERE {self.condition(columns, 1)}",
                    f"UPDATE {table} SET {name} = {value} WHERE {self.condition(columns, 1)}",
                    f"DELETE FROM {table} WHERE {self.condition(columns, 1)} AND id % 3 = {self.random.randint(0, 2)}")
            elif theme == "groups" and self.often(0.3):
                yield "query", self.window()
            elif theme == "groups" and self.often(0.3):
                yield "query", self.combined()
            else:
                query, columns = {"conditions": lambda: self.select(grouped=0, joins=0, below=0),
                                  "joins": lambda: self.select(joins=2),
                                  "groups": lambda: self.select(grouped=0.8)}[theme]()
                ordered = self.often(0.35)
                yield "ordered" if ordered else "query", self.in_order(query, len(columns)) if ordered else query


def _plain(value):
    return float(value) if isinstance(value, int) else value


def _answers(theme, blocks, opened):
    """A short form of all results, one for each database that has been opened."""
    found = []
    for block in range(blocks):
        execute, results = opened(block), []
        for kind, sql in _Queries(Random(f"{theme} {block}")).statements(theme):
            rows = execute(kind, sql)
            if isinstance(rows, list):
                rows = [[*map(_plain, row)] for row in rows]
                rows = rows if kind == "ordered" else _sorted(rows)
            results.append(rows)
        found.append(hashlib.sha256(json.dumps(results).encode()).hexdigest()[:8])
    return found


def _answered(theme, blocks):
    os.fsync = lambda file: None

    def opened(block):
        _, session = _new(path=f"db{block}")
        return lambda kind, sql: _do(session, sql)

    return _answers(theme, blocks, opened)


def random_conditions():
    return _answered("conditions", 40)


def random_joins():
    return _answered("joins", 40)


def random_groups():
    return _answered("groups", 40)


_ACTIONS = ("NO ACTION", "CASCADE", "SET NULL")
_COLUMNS = {"p": ("id", "u", "n"), "c": ("id", "p", "w"), "tree": ("id", "up", "n")}


def _change(random):
    """One change of several rows: kind, table and details."""
    table = random.choice(("p", "p", "c", "tree"))
    low = random.randint(1, 8)
    ids = random.choice(((low, low), (low, low + 2), (1, 99)))
    kind = random.choice(("insert", "insert", "keep", "merge", "copy", "delete", "shift", "shift", "mirror", "set"))
    if kind in ("insert", "keep", "merge"):
        return kind, table, [[random.randint(1, 9), random.choice((None, 1, 2, 3, 4, 5)), random.randint(0, 9)]
                             for _ in range(random.randint(1, 3))]
    if kind == "copy":
        return kind, table, random.randint(1, 9)
    place = random.choice((0, 0, 1, 2))
    return kind, table, (place, random.choice((None, 1, 2, 3)) if kind == "set" else random.randint(1, 4), *ids)


def _sql_of(kind, table, details):
    names = _COLUMNS[table]
    if kind in ("insert", "keep", "merge"):
        rows = ", ".join("(" + ", ".join("NULL" if value is None else str(value) for value in row) + ")" for row in details)
        rest = {"insert": "", "keep": " ON CONFLICT DO NOTHING",
                "merge": f" ON CONFLICT (id) DO UPDATE SET {names[1]} = excluded.{names[1]}, {names[2]} = {table}.{names[2]} + 1"}[kind]
        return f"INSERT INTO {table} VALUES {rows}{rest}"
    if kind == "copy":
        return f"INSERT INTO {table} SELECT id + {details}, NULL, {names[2]} FROM {table} WHERE id < 5"
    place, value, low, high = details
    if kind == "delete":
        return f"DELETE FROM {table} WHERE id BETWEEN {low} AND {high}"
    name = names[place]
    new = "NULL"
    if value is not None:
        new = {"shift": f"{name} + {value}", "mirror": f"{value + 5} - {name}", "set": value}[kind]
    return f"UPDATE {table} SET {name} = {new} WHERE id BETWEEN {low} AND {high}"


def _courses_of_changes(count):
    """For each course the actions of the references and the changes."""
    for number in range(count):
        random = Random(f"changes {number}")
        yield random.choice(_ACTIONS), random.choice(_ACTIONS), [_change(random) for _ in range(60)]


def random_changes():
    os.fsync = lambda file: None
    from dunlin import DunlinError

    found = []
    for number, (on_delete, on_update, changes) in enumerate(_courses_of_changes(25)):
        actions = f"ON DELETE {on_delete} ON UPDATE {on_update}"
        _, session = _new("CREATE TABLE p (id INTEGER PRIMARY KEY, u INTEGER UNIQUE, n INTEGER CHECK (n < 9))",
                          f"CREATE TABLE c (id INTEGER PRIMARY KEY, p INTEGER REFERENCES p {actions}, w INTEGER, UNIQUE (p, w))",
                          f"CREATE TABLE tree (id INTEGER PRIMARY KEY, up INTEGER REFERENCES tree {actions}, n INTEGER)",
                          path=f"db{number}")
        results = []
        for change in changes:
            try:
                results.append(session.execute(_sql_of(*change)).count)
            except DunlinError:
                results.append("error")
            results += _each(session, *(f"SELECT * FROM {table} ORDER BY id" for table in _COLUMNS))
        found.append(hashlib.sha256(json.dumps(results).encode()).hexdigest()[:8])
    return found


def _course(random, steps, crashes):
    """What three sessions do, one step after another: session, kind and details."""
    marks = [None, None, None]
    for _ in range(steps):
        who = random.randrange(3)
        chance = random.random()
        if chance < 0.13:
            if marks[who] is None:
                marks[who] = []
                yield who, "BEGIN", None
            else:
                marks[who] = None
                yield who, random.choice(("COMMIT", "COMMIT", "ROLLBACK")), None
        elif chance < 0.22 and marks[who] is not None:
            if marks[who] and random.random() < 0.6:
                name = random.choice(marks[who])
                place = len(marks[who]) - 1 - marks[who][::-1].index(name)
                back = random.random() < 0.7
                del marks[who][place + back:]
                yield who, "ROLLBACK TO" if back else "RELEASE", name
            else:
                name = random.choice("ab")
                marks[who].append(name)
                yield who, "SAVEPOINT", name
        elif chance < 0.27:
            yield who, random.choice(("CHECKPOINT", "VACUUM")), None
        elif chance < 0.33 and crashes:
            yield who, "crash", random.random()
        elif chance < 0.5:
            yield who, "look", None
        else:
            table, number = random.choice("ppc"), random.randint(1, 5)
            key = random.choice((None, 1, 2, 3, 4, 5))
            kind = random.choice(("insert", "insert", "delete", "update", "update"))
            if kind == "insert":
                yield who, kind, (table, [number, key, random.randint(0, 9)])
            elif kind == "delete":
                yield who, kind, (table, number)
            else:
                place = random.randrange(3)
                yield who, kind, (table, number, place, random.randint(1, 6) if place == 0 else key)
    for who in range(3):
        if marks[who] is not None:
            yield who, "COMMIT", None
        yield who, "look", None


def _courses(theme, count):
    for number in range(count):
        random = Random(f"{theme} {number}")
        yield random.choice(_ACTIONS), random.choice(_ACTIONS), list(_course(random, 60, theme == "crashes"))


_EVERYTHING = ("SELECT * FROM p ORDER BY id", "SELECT * FROM c ORDER BY id")


def _after_crash(folder, sizes, share):
    """Whether what is left after a crash is what was committed up to there, also after more changes and another start."""
    path = _copy(folder, f"{folder}-crash")
    _, right = sizes[-1]
    if len(sizes) > 1 and share < 0.7:
        (first, right), (last, _) = sizes[-2:]
        _cut(path, first + int((last - first) * share / 0.7))
    found = [_start(path, *_EVERYTHING) == right, _start(path, "INSERT INTO c (w) VALUES (77)", _EVERYTHING[1])]
    return [found[0], _start(path, _EVERYTHING[1]) == found[1][1:]]


def _played(theme, count):
    os.fsync = lambda file: None
    from dunlin import DunlinError

    found = []
    for number, (on_delete, on_update, course) in enumerate(_courses(theme, count)):
        folder = f"db{number}"
        database, watcher = _new("CREATE TABLE p (id INTEGER PRIMARY KEY, u INTEGER UNIQUE, v INTEGER)",
                                 f"CREATE TABLE c (id INTEGER PRIMARY KEY, p INTEGER REFERENCES p ON DELETE {on_delete} ON UPDATE {on_update}, "
                                 "w INTEGER)", "CREATE INDEX i ON c (p, w)", path=folder)
        sessions, results = [database.session() for _ in range(3)], []
        sizes = [(_log_size(folder), _each(watcher, *_EVERYTHING))]
        for who, kind, details in course:
            session, parameters = sessions[who], ()
            if kind == "look":
                results.append(_each(session, *_EVERYTHING))
                continue
            if kind == "crash":
                results.append(_after_crash(folder, sizes, details))
                continue
            if kind == "insert":
                sql, parameters = f"INSERT INTO {details[0]} VALUES (?, ?, ?)", details[1]
            elif kind == "delete":
                sql, parameters = f"DELETE FROM {details[0]} WHERE id = ?", details[1:]
            elif kind == "update":
                table, own, place, value = details
                sql, parameters = f"UPDATE {table} SET {_COLUMNS[table][place] if table == 'c' or place < 2 else 'v'} = ? WHERE id = ?", (value, own)
            else:
                sql = kind if details is None else f"{kind} {details}"
            try:
                results.append(session.execute(sql, parameters).count)
            except DunlinError:
                results.append("error")
            size = _log_size(folder)
            if theme == "crashes" and (kind == "CHECKPOINT" or size != sizes[-1][0]):
                sizes = [*([] if kind == "CHECKPOINT" else sizes[-1:]), (size, _each(watcher, *_EVERYTHING))]
        found.append(hashlib.sha256(json.dumps(results).encode()).hexdigest()[:8])
        database.close()
    return found


def random_transactions():
    return _played("transactions", 60)


def random_crashes():
    return _played("crashes", 60)
