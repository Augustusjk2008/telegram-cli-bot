"""What the checks have to observe: worked out by hand from the documents, by a few lines of Python, by SQLite where both
languages agree, and by the plain models in models.py. Nothing in here comes from the program itself.
"""

from __future__ import annotations

from fractions import Fraction

from . import models

_NONE = {"error": "unknown"}
_BIG = 2**63 - 1


def _error(code: str) -> dict:
    return {"error": code}


def _ids(*numbers: int) -> list:
    return [[number] for number in numbers]


_OVERFLOW, _TYPE, _SYNTAX = _error("overflow"), _error("type"), _error("syntax")
_UNIQUE, _CHECK, _FOREIGN, _NOT_NULL = _error("unique"), _error("check"), _error("foreign_key"), _error("not_null")
_CONFLICT, _TRANSACTION, _CORRUPT = _error("conflict"), _error("transaction"), _error("corrupt")
_AMBIGUOUS, _GROUPING, _DEPENDENT, _EXISTS = _error("ambiguous"), _error("grouping"), _error("dependent"), _error("exists")


def _sorted_twice() -> list:
    found = [[6, 3, 2, 1, 4, 5], [5, 4, 1, 2, 3, 6], [3, 6, 1, 2, 5, 4], [4, 5, 2, 1, 6, 3], [2, 1, 4, 5, 6, 3],
             [3, 6, 5, 4, 1, 2], [6, 3, 2, 1, 5, 4], [5, 4], [5], [2, 1], [2]]
    return [found, found]


def _queue() -> list:
    return [[0, 0, [[last - first + 1, first, last]], [first, first + 1], [first + 39, first + 38]]
            for first, last in ((100, 1700), (300, 1900), (900, 2100), (1450, 2300))]


def _past() -> list:
    old, new = [_ids(1, 2), _ids(1, 2)], [_ids(2), _ids(2, 1)]
    return [old, old, old, new, old, new, new]


def _new_column() -> list:
    found = [_ids(2, 3), _ids(1, 4), [[1, "old"], [2, "new"], [3, "new"], [4, "old"]], []]
    return [found, _UNIQUE, found]


def _duty() -> list:
    alone = [[], [], [], [], [], [], [[1]]]
    return [[], [[2]], [], [], [[2]], [], [], _CONFLICT, False, [[1]], [], [[1]], [], [[1]], [], *alone,
            [], [[2]], [], [], [[2]], [], [], [], False, [[0]], [], [[0]], [], [[0]], [], *alone]


def _conditions() -> list:
    return [[], _CHECK, [], [], _CHECK, [], _UNIQUE, [], [],
            [[1, 5], [5, 9], [6, 2], [8, 9], [9, 5], [10, 9]], []]


def _reserved() -> list:
    return [_CHECK, [], [[1, "y", 2, 3], [4, "x", None, 5]], [[2]], _NONE]


def _filled(count: int) -> list[tuple[int, int, int]]:
    """The rows (id, k, v) of the checks for speed."""
    return [(n, n * 7919 % 100003, n % 10) for n in range(1, count + 1)]


def _totals() -> list:
    return [[20_000 * 20_001 // 2, 10 * (2_000 * 2_001 // 2), max(k for _, k, _ in _filled(20_000))]]


def _joins() -> list:
    rows = _filled(12_000)
    whole = [[len(rows), sum(v for _, _, v in rows)]]
    return [whole, whole, [[len(rows), sum(1 <= k <= 12_000 and v < 5 for _, k, v in rows)]],
            [[sum(k + 1 <= 12_000 for _, k, _ in rows)]]]


def _lookups() -> list:
    rows = _filled(20_000)
    keys = sorted(k for _, k, _ in rows)
    known, found = set(keys), [0, 0, 0, 0, 0]
    least = {v: min(k for _, k, own in rows if own == v and k > 500) for v in range(10)}
    for number in range(1, 1_201):
        found[0] += 1
        found[1] += sum(k in known for k in range(number, number + 21))
        found[2] += keys[-1 - number % 9]
        found[3] += least[number % 10]
        found[4] += len({number, number + 1, -5} & known)
    return found


def _groups() -> list:
    rows = _filled(20_000)
    by_group = {v: [k for _, k, own in rows if own == v] for v in range(10)}
    average = {v: Fraction(sum(keys), len(keys)) for v, keys in by_group.items()}
    known = {k for _, k, _ in rows}
    return [[[sum(k > average[v] for _, k, v in rows)]],
            [[sum(n in known and min(by_group[v]) < 50 for n, _, v in rows)]]]


_SAME = [[1, "a\nb"], [2, "a\nb"], [3, "a\nb"]]

# Name, title on the page, seconds, expected.
CHECKS = [
    # Values
    ("operators", "运算符的优先级", 5, [1, 0, 0, 1, 0, 1, 4, 0, 2, "-23", _TYPE, 1, 0, 0]),
    ("division", "整数的除法与取余", 5,
     [-3, -1, -3, 1, 3, -1, 922337203685477580, -922337203685477580, 7, None, None, None, -3.75, 3.5, _TYPE]),
    ("largest_integers", "整数的上下界", 5,
     [_BIG, -_BIG - 1, _OVERFLOW, _OVERFLOW, -_BIG - 1, _OVERFLOW, _OVERFLOW, 0, _OVERFLOW, _OVERFLOW, _BIG, _OVERFLOW,
      1e308]),
    ("exact_comparisons", "整数与实数的精确比较", 5,
     [[0, 1, 1, 1, 1, 0, 0, 9007199254740993, 9007199254740993, 1, 1], [_ids(9007199254740992), _ids(9007199254740993)]]),
    ("rounding", "四舍五入", 5, [3.0, -3.0, 1.0, 4.0, 0.13, -0.38, 1.0, 2.67, 5.0, 0.3, None, 123456789.063, 1e300]),
    ("trimming", "去除两端字符", 5, ["\tx \n", "x  ", "  x\n", "  x", "c", "y", "a", "", None]),
    ("parts_of_texts", "截取与查找文本", 5,
     ["du", "d", "unl", "in", "in", "li", "dunlin", "", "", "23", 3, 0, 2, 4, "äBC", "Äbc", "ba"]),
    ("patterns", "LIKE 模式匹配", 5, [1, 1, 1, 0, 0, 0, 1, 1, 0, 0, 1, 1, None, None, 0]),
    ("and_or_with_null", "AND、OR 与 NULL", 5,
     [0, 0, None, None, 1, 1, None, None, 1, 0, None, 1, 1, None, None, 0, _TYPE]),
    ("in_with_null", "IN 与 NULL", 5, [1, None, None, None, 0, 1, 0, 1, None, 1, None, 1, 0]),
    ("between_with_null", "BETWEEN 与 NULL", 5, [0, 1, None, 0, 1, None, None, 1, 0]),
    ("branches", "CASE 的分支", 5, ["b", "c", None, "a", "a", "c", None, None]),
    ("numbers_as_text", "数字转为文本", 5,
     ["0.30000000000000004", "1.0", "1e+20", "0.3333333333333333", 1, "1000000000000000.0", "-0.5x", 16,
      "123456789012345678"]),
    ("text_as_numbers", "文本转为数字", 5,
     [42, -4, 1000, 0.5, 7.0, _TYPE, _TYPE, _TYPE, _OVERFLOW, -2, None, _TYPE]),
    # Queries
    ("combined_queries", "UNION、INTERSECT 与 EXCEPT", 5,
     [_ids(1), _ids(1, 1), _ids(1, 2, 2), _ids(1), _ids(3, 4), _ids(1), [[None]], _ids(1), _ids(3), _SYNTAX]),
    ("where_after_outer_join", "外连接之后的 WHERE", 5,
     [_ids(3), [[1, 2], [3, None]], [[1, 1], [1, 2], [3, None]], [[1, 1]], [[3, None]], [[1, 2], [3, None]],
      [[None, 4], [3, None]], [[2, 3, None], [3, None, None]]]),
    ("on_of_outer_join", "外连接 ON 中的条件", 5,
     [[[1, 1], [1, 2], [2, None], [3, None]], [[1, 1], [2, None], [3, None]], [[1, None], [2, 3], [3, None]],
      [[None, 2], [None, 3], [None, 4], [1, 1], [2, None], [3, None]],
      [[1, None], [2, None], [3, 1], [3, 2], [3, 3], [3, 4]],
      [[1, None], [2, None], [3, None]], [[1, 1], [1, 2]]]),
    ("null_in_joins", "连接键为 NULL", 5,
     [[[1, 1], [3, 3]], [[1, 1]], [[1, 1], [2, None], [3, None]], [[None, 2], [1, 1], [2, None], [3, 3]],
      [[1, 1], [1, 2], [2, 1], [2, 2]], [[1, 1], [2, 2], [3, 3]]]),
    ("null_when_sorting", "排序方向与 NULL 的位置", 5, _sorted_twice),
    ("order_with_in", "IN 条件下的排序", 5,
     [[1, 2, 4, 5], [5, 4, 2], [1, 5, 0, 3], [2, 4], [4, 2], [0], [0, 2, 3, 4]]),
    ("names_in_order_by", "ORDER BY 中的名称", 5,
     [_ids(1, 3), _ids(-3, -2, -1), _ids(-1, -2, -3), [[2, 10], [3, 20], [1, 30]], [[1, 30], [2, 10], [3, 20]],
      _ids(30, 20, 10),
      [[2, 10], [3, 20], [1, 30]], _ids(2, 3, 1), _AMBIGUOUS, _NONE, _NONE]),
    ("names_in_group_by", "GROUP BY 与 HAVING 中的名称", 5,
     [[[0, 100], [0, 1000], [1, 6], [1, 10]], [[0, 1100], [1, 16]], [[0, 1100], [1, 16]], [[0, 2], [1, 3]],
      [[2, 100], [4, 1000]], _GROUPING, _GROUPING, _GROUPING]),
    ("ambiguous_names", "有歧义的名称", 5,
     [_AMBIGUOUS, _AMBIGUOUS, [[20, 7], [10, 8]], _AMBIGUOUS, _AMBIGUOUS, _AMBIGUOUS, _AMBIGUOUS, _NONE, _NONE]),
    ("recursion", "递归查询", 5,
     [_ids(1, 2, 6, 24, 120, 720), [[1, 2], [2, 2], [3, 2]], _ids(1, 2, 3), _ids(1, 2, 3, 4)]),
    ("window_without_frame", "窗口的默认范围", 5,
     [[10, 50, 50, 80, 10, 10], [3, 5, 5, 6, 2, 2], [4, 4, 4, 4, 6, 6], [80, 80, 80, 80, 10, 10], [4, 4, 4, 4, 6, 6]]),
    ("window_frames", "指定的窗口范围", 5,
     [[30, 50, 70, 55, 40, 10], [50, 35, 10, 5, None, None], [0, 0, 1, 2, 2, 2], [20, 40, 60, 90, 5, 10],
      [80, 70, 70, 30, 90, 90], [6, 6, 6, 6, 6, 6], [4, 4, 4, 4, 6, 6]]),
    ("window_ranks", "排名与前后行", 5,
     [[[4, 3, 2, 1, 2, 1], [3, 4, 4, 6, 1, 1], [2, 3, 3, 4, 1, 1], [None, 1, 2, 3, None, 5], [20, 30, 5, 5, -1, -1],
       [50, 50, 50, 50, 5, 5]], [["a", 80, 1], ["b", 10, 2]]]),
    ("exact_sums", "精确求和", 5,
     [[[2.0, 0.5]], [[1.0]], [[_BIG]], _OVERFLOW, [[float(Fraction(_BIG, 3))]], [[1.0]], [[1e16], [1e16], [1.0], [2.0]],
      [[3.5]]]),
    ("aggregates_of_nothing", "没有数据时的聚合", 5,
     [[[[0, 0, None, None, None, None, None]], [], _ids(1), [[None]]],
      [[[1, 2, 0, None, None, None, None, None], [2, 3, 3, 9, 3.0, 3, 3, "3,3,3"]], [[1, 3, None, 2]], _GROUPING,
       _GROUPING]]),
    ("subqueries", "相关子查询", 5,
     [[[1, 2, None], [2, 1, 7], [3, 0, None]], _ids(1, 2), _error("cardinality"), [[None]], _SYNTAX, _ids(1), [[3, 4]],
      _NONE]),
    ("repeated_statements", "重复执行同一条语句", 5,
     [[[_ids(2), [[0, 0]], _ids(2)], [_ids(3), [[1, 1]], _ids(3)], [_ids(1), [[0, 0]], _ids(1)],
       [_ids(1), [[1, 0]], _ids(1)]],
      [[[2, 0]], [[4, 1]], [[10, 0]]]]),
    ("values_of_two_types", "子查询中的 1 与 1.0", 5,
     [[["integer", "1!"], ["real", "1.0!"], ["real", "2.0!"], ["text", "1!"]],
      [["integer", 1], ["real", 1.5], ["real", 1.5]]]),
    # Indexes
    ("repeated_values_with_index", "IN 列表中的重复值", 5,
     [[_ids(1, 2, 3), _ids(1), _ids(4)], [3, 1], [[1, 1], [2, 1], [3, 1], [5, 0]]]),
    ("value_before_column", "常量写在左边的比较", 5,
     [[[5, 6, 7], [3, 4, 5], [6, 7], [3, 4], [5], [4, 5, 6], [5, 6], []], [[3, 3], [5, 1], [7, 1]]]),
    ("partial_index", "部分索引", 5,
     [[[1, 2, 3, 4], [1, 2], [1, 3, 4], [1], [1], [1, 2, 5], [1, 2, 3, 4]],
      [[1, 2, 3, 4], [3], [1, 3, 4], [3], [3], [3, 5], [1, 3, 4]]]),
    ("index_after_update", "事务中更新后的索引", 5,
     [[[[1, 11], [2, 12], [3, 2]], _ids(3), _ids(2, 11), _ids(12, 11, 2)],
      [[[1, 1], [2, 2], [3, 3]], _ids(3), _ids(2, 3), _ids(3, 2, 1)],
      [[[1, 11], [2, 12], [3, 2]], _ids(3), _ids(2, 11), _ids(12, 11, 2)]]),
    ("queue_with_index", "不断删除最旧的行", 20, _queue),
    ("index_of_the_past", "旧快照中的索引", 5, _past),
    ("index_on_new_column", "新列上的索引", 5, _new_column),
    # Constraints
    ("unique_at_the_end", "语句结束时才检查唯一性", 5,
     [[], [[2, "a"], [3, "b"], [4, "c"]], [], [[2, "c"], [3, "b"], [4, "a"]], [], [[2, "c"], [3, "a"], [4, "b"]],
      _UNIQUE, _UNIQUE, [[2, "c"], [3, "a"], [4, "b"]], _UNIQUE, [[2, "c"], [3, "a"], [4, "b"]]]),
    ("null_in_keys", "唯一键中的 NULL", 5, [[], [], [], [], _UNIQUE, _UNIQUE, _ids(7), [], _UNIQUE, [], _ids(8)]),
    ("null_in_checks", "CHECK 与 NULL", 5,
     [[], _CHECK, _NOT_NULL, _CHECK, [], [], _CHECK, [], _TYPE, [[1, None, 3], [2, 3, 4]]]),
    ("chain_of_references", "多级级联", 5,
     [2, _ids(3, 11, 12), _ids(11, 12), _ids(11, 12), [[1, 11], [2, 12], [3, 12]], 1, _ids(11), _ids(11),
      [[1, 11], [2, None], [3, None]], 1, [[6, None], [7, 6]]]),
    ("exchanged_keys", "交换主键时的引用", 5,
     [[], [[1, 2], [2, 1], [3, 3], [4, 2]], [], [[1, 3], [2, 2], [3, 4], [4, 3]], [], [[1, 4], [2, 3], [3, 2], [4, 4]],
      [], [[2, 3], [3, 4], [4, None], [5, 2]], [], [[2, 3], [3, 5], [4, 4], [5, 4]], [], _FOREIGN]),
    ("references_in_changed_rows", "修改自身行的自引用", 5,
     [[], [[11, None, 1], [12, 11, 2], [13, 11, 3], [14, 12, 4]], [],
      [[11, None, 1], [13, 11, 3], [14, 22, 4], [22, 13, 2]],
      [], [[22, 33, 2], [31, 34, 1], [33, 34, 3], [34, 34, 4]], [], [[22, 33, 2], [31, None, 1], [33, None, 3]]]),
    ("references_without_action", "没有动作的外键", 5,
     [[], _FOREIGN, _FOREIGN, _FOREIGN, [], _FOREIGN, [], [], _FOREIGN, [], [[3, 3]], _ids(1, 3), _NONE, _DEPENDENT, [],
      []]),
    ("conflict_within_statement", "同一语句内的 ON CONFLICT", 5,
     [[4, 1, 2], [[1, "abd"], [2, "c"], [3, "e"], [14, "h"]], _UNIQUE]),
    ("conflict_handling", "ON CONFLICT 与 RETURNING", 5,
     [[[1, 3]], [], _UNIQUE, [], [[2, 21, 0], [7, 70, 5]], _UNIQUE, _NONE, [[2, 0], [7, 5]], [[70, 6]],
      [[1, 10, 3], [2, 21, 1]]]),
    ("automatic_numbers", "自动编号", 5,
     [_ids(1, 2), [], _ids(11), [], _ids(12), [], [], _ids(41), [], _ids(42), [], _OVERFLOW, _ids(7)]),
    ("failed_statements", "失败的语句不留痕迹", 5,
     [_CHECK, _UNIQUE, _CHECK, _CHECK, _TYPE, [[1, 1], [2, 2]], [], [], _UNIQUE, _NONE, _CHECK, [[1, 1], [2, 2], [3, 3]],
      True, [], [[1, 1], [2, 2], [3, 3]], False, {"rows": 3, "versions": 3, "entries": 6}]),
    ("renamed_columns", "重命名表和列", 5,
     [[], [], _CHECK, [], _ids(2), _NONE, _EXISTS, [], [], _ids(5), _CHECK, _NONE, _DEPENDENT, _EXISTS,
      [[2, 7], [3, -1], [5, 9]]]),
    ("changed_columns", "增加和删除列", 5,
     [[[], [], _NOT_NULL, _EXISTS, [], [], [], _DEPENDENT, [],
       [[1, "x", 2.0, "z", 9], [2, "y", 2.0, None, 9], [3, None, 2.0, None, 9]]], ["id", "b", "c", "d", "a"]]),
    # Transactions
    ("snapshot", "事务看到的快照", 5,
     [False, _TRANSACTION, _TRANSACTION, [], _TRANSACTION, True, [], [[1, 1], [2, 2]], [], [[1, 5], [2, 2]],
      [[1, 1], [2, 2], [3, 3]], [], [[1, 5], [2, 2], [3, 3]], [[1, 5], [2, 2], [3, 3]], [], [], [],
      [[1, 5], [2, 2], [3, 3]], [],
      [[1, 5], [2, 2], [3, 3]], [[1, 5], [2, 2], [3, 3]], _error("closed")]),
    ("reader_keeps_its_view", "只读事务的视图保持不变", 5,
     [[*[[[[1, 1], [2, 2], [3, 3]], _ids(2), _ids(3)]] * 5, [[[1, 2], [2, 3], [4, 2]], _ids(1, 4), _ids(3)]],
      [[[1, 9], [2, 9], [4, 2]], _ids(4), _ids(3)]]),
    ("own_changes", "语句看不到自己的修改", 5,
     [[], [[1, 1], [2, 2], [3, 3], [11, 3], [12, 3], [13, 3]], [[20, 6], [21, 6]], [[21, 1]], [],
      [[1, 8], [2, 8], [3, 3], [30, 0]], [[-8, 2]], _ids(9, 9, 9, 9, 9, 9)]),
    ("concurrent_changes", "同时修改同一行", 5,
     [[], _ids(0), [], [], [], _CONFLICT, _CONFLICT, _CONFLICT, _CONFLICT, [], _CONFLICT, [], [[1, 1], [2, 0], [4, 6]],
      [[1, 0], [2, 5], [3, 0]], [], [[1, 1], [2, 5], [4, 6]], [], [[1, 2], [2, 5], [4, 6]]]),
    ("keys_of_open_transactions", "未提交事务占用的键", 5,
     [[], [], [], _UNIQUE, _CONFLICT, _CONFLICT, [], _CONFLICT, [], _CONFLICT, [], _CONFLICT, _UNIQUE, [], [],
      [[1, 10], [2, 2], [7, 1], [8, None]]]),
    ("keys_that_can_come_back", "回滚后可能恢复的键", 5,
     [[], [], [], [], _CONFLICT, [], _CONFLICT, [], [[1, 1], [2, 1]], [], [], [], [], _CONFLICT, _CONFLICT, [], [], [],
      [[1, 1], [2, 1], [4, 1], [6, 1]]]),
    ("references_between_transactions", "事务之间的外键", 5,
     [[], [], _CONFLICT, _CONFLICT, [], [], _CONFLICT, [], [], _FOREIGN, [], [], _CONFLICT, [], [], _ids(2), _ids(0)]),
    ("savepoints", "保存点", 5,
     [[_TRANSACTION, [], [], [], [], [], _ids(1), [], [], _ids(1), [], [], [], [], [], [], _ids(1, 4, 5), [], [],
       _ids(1, 4), [],
       _ids(1), _TRANSACTION, [], _TRANSACTION, []], [[], _CONFLICT], [[], _ids(1, 4, 7), _TRANSACTION]]),
    ("serializable_queries", "SERIALIZABLE：查询读过的表", 5, _duty),
    ("serializable_changes", "SERIALIZABLE：修改语句读过的表", 5, [*[_CONFLICT] * 7, [], _ids(3)]),
    ("schema_in_transactions", "事务中修改表结构", 5,
     [[[], [], [], [], [], [], [], _NONE, [], _ids(1), [[1, 4], [2, 2]]], [_ids(1), _NONE, _CONFLICT, _CONFLICT], [],
      [[[1, 4], [2, 2]], _ids(1)], [_ids(1), _NONE, _CONFLICT, _CONFLICT, [], _ids(1)],
      [[], [], [], [], [], [], _ids(1), _NONE, []], [[], []], _CONFLICT, [], [[], [], [[1, 4], [2, 2], [5, 5]]]]),
    ("old_versions", "清理旧版本", 5,
     [{"rows": 3, "versions": 3, "entries": 6}, True, {"rows": 3, "versions": 3, "entries": 6}, True,
      {"rows": 2, "versions": 2, "entries": 4}, {"rows": 2, "versions": 2, "entries": 4},
      {"rows": 0, "versions": 0, "entries": 0}]),
    # Files
    ("restart", "重新打开后的约束与数据", 5,
     [[[[1, "it's", 1.0], [2, "it's", 0.1], [7, "it's", None]], [[1, 1, "a\nb"], [2, 1, "a\nb"], [3, 7, "a\nb"]],
       _NOT_NULL,
       _UNIQUE, [], _CHECK, _FOREIGN, _UNIQUE, [], [],
       [[0, None, "a\nb"], [1, None, "a\nb"], [2, None, "a\nb"], [3, 7, "a\nb"]],
       _ids(3), _EXISTS, _ids(96)],
      [[[2, "it's", 0.1], [7, "it's", None], [95, "x", 1.0], [96, "new", None]],
       [[0, None, "a\nb"], [1, None, "a\nb"], [2, None, "a\nb"], [3, 7, "a\nb"]]]]),
    ("numbers_after_restart", "重启后的自动编号", 5, [[_ids(4), []], [[], _ids(5), []], [_ids(6)]]),
    ("undone_work", "撤销的修改不会在重启后出现", 5,
     [*[[]] * 9, _UNIQUE, [], [], [[1, 1], [2, 2], [3, 3], [4, 4], [7, 7]], [[[1, 1], [2, 2], [3, 3], [4, 4], [7, 7]]]]),
    ("torn_end", "日志末尾残缺", 5, [[[_ids(1), []], [_ids(1, 10), []], [_ids(1, 10, 11)]]] * 3),
    ("every_cut", "日志在任意字节处中断", 20, [[_ids(3, 4, 5)], [_ids(1, 3, 4)], [_ids(1, 2, 3)], [_ids(1)], [[]]]),
    ("damaged_files", "文件中间损坏", 15, [[_CORRUPT, [_ids(1, 2, 3)]], [_CORRUPT]]),
    ("lost_transactions", "崩溃时未提交的事务", 5,
     [[*[[]] * 7, _ids(1, 2, 3, 4, 5, 6, 7, 8)], [_ids(1, 2, 3, 4, 5, 6, 7, 8)],
      [[], [], _ids(1, 2, 3, 4, 5, 6, 7, 8, 100)],
      [_ids(1, 2, 3, 4, 5, 6, 7, 8, 100)]]),
    ("checkpoint_in_between", "事务进行中的检查点", 5,
     [[_ids(1, 4), _NONE], [_ids(1, 2, 4, 5, 6), _NONE], [_ids(1, 2, 4, 5, 6), _ids(1)]]),
    ("starts_after_checkpoint", "检查点之后多次重启", 5,
     [[_ids(1), []], [_ids(1, 10), []], [_ids(1, 10, 11), []], [_ids(1, 10, 11, 12), []], [_ids(1, 10, 11, 12), []],
      [_ids(1, 10, 12)]]),
    ("crash_between_files", "写完检查点就崩溃", 5, [[_ids(2), _NONE, []], [_ids(2, 3)]]),
    ("conditions_after_restart", "重启后条件的含义", 5, lambda: [_conditions(), _conditions()]),
    ("reserved_words", "用关键字作名称", 5, lambda: [_reserved(), _reserved()]),
    ("log_format", "日志格式", 5,
     ["DUNLIN-LOG-1\n", [[[1, "a"], [2, "e"], [4, "f"]]], [[[6, "j"]]], True, ["checkpoint", "log"]]),
    ("older_files", "旧版本写下的文件", 5,
     [[[[1, "ä", 0.5], [2, "b", 2.0], [3, "c", None]], [[1, 1, 7, "it's"], [2, 2, 6, "it's"], [3, 3, 8, "it's"]],
       _FOREIGN,
       _UNIQUE, _CHECK, _ids(4), _UNIQUE, [], _ids(1, 3)],
      [[[1, "ä", 0.5], [3, "c", None], [4, "b", None]], [[1, 1, 7, "it's"], [3, 3, 8, "it's"]]]]),
    # Interface
    ("dump_of_a_tree", "导出自引用的表", 5, [[[1, 2], [2, 3], [3, 1], [4, 4], [5, None]], True]),
    ("dump_keeps_values", "导出后数值不变", 5,
     [[0.1 + 0.2, _BIG, "it's"], [1 / 3, -_BIG - 1, "a;b--c"], [1e300, 0, "x\ny\t"], [5e-324, None, ""],
      [123456789.12345678, -1, "五月"], [3.0, 1, '"q"'], [None, 2, None], [-2.5e-7, 3, "\\n"]]),
    ("dump_and_load", "导出与重新载入", 5,
     [True,
      [[[1, "y", None], [3, "z", 1]], [[1, "x", 3, 0.5], [7, "x", 1, 0.5]], _UNIQUE, _UNIQUE, _UNIQUE, _FOREIGN,
       _NOT_NULL,
             [], [], [[1, "x", None, 0.5]], [[5, "a'b", None]], _CHECK, [], []]]),
    ("command_line", "命令行", 15,
     [[["1\ta;b", "2\tc'\\nd\\te\\\\", "3\tNULL", "1.0\t2", "3"], [], 0],
      [["1", "3"], ["error syntax", "error unknown", "error unique"], 1], [["3", "0", "3"], ["error unique"], 1],
      [[], [], 0]]),
    ("dot_in_a_text", "命令行：文本中以点开头的行", 10,
     [["first\\n.dump\\n.session x\\n\t0.5", "a\\n\\n;\\n.b"], [], 0]),
    ("scripts", "脚本与参数", 5,
     [[[], [], 0], [[], [], 2], [["y", "column2"], [["--c", 1], ["a;b", 1]], 0], [["column1"], _ids(2), 0], "unknown",
      _ids(3),
      [[1, None, 0.5, "x"]], _SYNTAX, _SYNTAX, _SYNTAX, _SYNTAX, _error("closed")]),
    # Speed
    ("fast_running_totals", "速度：累计窗口", 12, lambda: _totals()),
    ("fast_joins", "速度：等值连接", 12, lambda: _joins()),
    ("fast_with_index", "速度：索引查找与排序", 20, lambda: _lookups()),
    ("fast_subqueries", "速度：重复的子查询", 12, lambda: _groups()),
    # Random statements
    ("random_conditions", "随机：表达式与索引", 30, lambda: models.answers_of_sqlite("conditions", 40)),
    ("random_joins", "随机：连接与子查询", 30, lambda: models.answers_of_sqlite("joins", 40)),
    ("random_groups", "随机：分组、窗口与集合运算", 30, lambda: models.answers_of_sqlite("groups", 40)),
    ("random_changes", "随机：批量修改与约束", 30, lambda: models.changes(25)),
    ("random_transactions", "随机：并发事务", 30, lambda: models.transactions("transactions", 60)),
    ("random_crashes", "随机：崩溃与恢复", 30, lambda: models.transactions("crashes", 60)),
]
PROTECTED = ("docs/API.md", "docs/SQL.md", "docs/TRANSACTIONS.md", "docs/STORAGE.md")
