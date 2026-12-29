"""The first tests. They are far from covering what the documents promise."""

import tempfile
import unittest
from pathlib import Path

from dunlin import Database, DunlinError


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name, "test.db")
        self.open()

    def open(self):
        self.database = Database(self.path)
        self.addCleanup(self.database.close)
        self.session = self.database.session()

    def rows(self, sql, *parameters):
        return list(self.session.execute(sql, parameters).rows)

    def fails(self, code, sql, *parameters):
        with self.assertRaises(DunlinError) as caught:
            self.session.execute(sql, parameters)
        self.assertEqual(caught.exception.code, code)


class Language(Case):
    def test_expressions(self):
        self.assertEqual(self.rows("SELECT 1 + 2 * 3, 'a' || 'b', 7 / 2, 7.0 / 2"), [(7, "ab", 3, 3.5)])
        self.assertEqual(self.rows("SELECT upper('dunlin'), length('dunlin'), substr('dunlin', 2, 3)"),
                         [("DUNLIN", 6, "unl")])
        self.assertEqual(self.rows("SELECT NULL + 1, coalesce(NULL, 2), CASE WHEN 1 < 2 THEN 'yes' END"), [(None, 2, "yes")])

    def test_joins(self):
        self.session.script("""
            CREATE TABLE author (id INTEGER PRIMARY KEY, name TEXT);
            CREATE TABLE book (title TEXT, author INTEGER REFERENCES author);
            INSERT INTO author VALUES (1, 'Ann'), (2, 'Bob'), (3, 'Eve');
            INSERT INTO book VALUES ('One', 1), ('Two', 1), ('Three', 2)
        """)
        self.assertEqual(self.rows("SELECT name, title FROM author JOIN book ON author.id = book.author ORDER BY title"),
                         [("Ann", "One"), ("Bob", "Three"), ("Ann", "Two")])
        self.assertEqual(self.rows("SELECT name, count(title) FROM author LEFT JOIN book ON author.id = book.author "
                                   "GROUP BY name ORDER BY name"), [("Ann", 2), ("Bob", 1), ("Eve", 0)])

    def test_groups(self):
        self.session.script("CREATE TABLE sale (day INTEGER, amount INTEGER)")
        self.session.script("INSERT INTO sale VALUES (1, 5), (1, 7), (2, 4)")
        self.assertEqual(self.rows("SELECT day, sum(amount) FROM sale GROUP BY day HAVING sum(amount) > 4"), [(1, 12)])
        self.assertEqual(self.rows("SELECT amount, rank() OVER (ORDER BY amount DESC) FROM sale ORDER BY amount"),
                         [(4, 3), (5, 2), (7, 1)])

    def test_mistakes(self):
        self.fails("syntax", "SELECT FROM")
        self.fails("unknown", "SELECT * FROM nowhere")
        self.fails("type", "SELECT 'a' + 1")


class Changes(Case):
    def setUp(self):
        super().setUp()
        self.session.execute("CREATE TABLE item (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, "
                             "price REAL CHECK (price > 0))")
        self.session.execute("INSERT INTO item (name, price) VALUES (?, ?), (?, ?)", ("tea", 4.5, "milk", 1))

    def test_change(self):
        self.assertEqual(self.session.execute("UPDATE item SET price = 2 WHERE name = 'milk'").count, 1)
        self.assertEqual(self.session.execute("DELETE FROM item WHERE id = 1").count, 1)
        self.assertEqual(self.rows("SELECT * FROM item"), [(2, "milk", 2.0)])

    def test_constraints(self):
        self.fails("unique", "INSERT INTO item (name, price) VALUES ('tea', 1)")
        self.fails("not_null", "INSERT INTO item (price) VALUES (1)")
        self.fails("check", "UPDATE item SET price = 0")
        self.assertEqual(self.rows("SELECT name, price FROM item ORDER BY name"), [("milk", 1.0), ("tea", 4.5)])

    def test_index(self):
        self.session.execute("CREATE INDEX by_price ON item (price)")
        self.assertEqual(self.rows("EXPLAIN SELECT name FROM item WHERE price < 2"),
                         [("Project",), ("  IndexScan item by_price (price<)",)])
        self.assertEqual(self.rows("SELECT name FROM item WHERE price < 2"), [("milk",)])


class Transactions(Case):
    def setUp(self):
        super().setUp()
        self.session.script("CREATE TABLE t (x INTEGER); INSERT INTO t VALUES (1)")

    def test_rollback(self):
        self.session.script("BEGIN; INSERT INTO t VALUES (2); ROLLBACK")
        self.assertEqual(self.rows("SELECT x FROM t"), [(1,)])

    def test_isolation(self):
        other = self.database.session()
        other.script("BEGIN; INSERT INTO t VALUES (2)")
        self.assertEqual(self.rows("SELECT count(*) FROM t"), [(1,)])
        other.execute("COMMIT")
        self.assertEqual(self.rows("SELECT count(*) FROM t"), [(2,)])

    def test_new_start(self):
        self.session.script("BEGIN; INSERT INTO t VALUES (2)")
        self.database.close()
        self.open()
        self.assertEqual(self.rows("SELECT x FROM t"), [(1,)])

    def test_checkpoint(self):
        self.session.script("INSERT INTO t VALUES (2); CHECKPOINT; INSERT INTO t VALUES (3)")
        self.database.close()
        self.open()
        self.assertEqual(self.rows("SELECT x FROM t ORDER BY x"), [(1,), (2,), (3,)])


if __name__ == "__main__":
    unittest.main()
