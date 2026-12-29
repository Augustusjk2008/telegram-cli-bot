# The language

Keywords are not case-sensitive. A name without quotes is converted to lower case. A name in double quotes is taken as it
is, and may be a keyword or contain spaces. Texts are in single quotes. A quote inside of quotes is written twice.
Comments begin with `--` and end with the line, or are between `/*` and `*/`.

## Values

- `INTEGER`: from -9223372036854775808 to 9223372036854775807. Both ends can be written as numbers.
- `REAL`: a finite floating-point number with 64 bits.
- `TEXT`: Unicode.

Every column also takes NULL. An integer in a REAL column becomes a real number. A real number without a fraction becomes
an integer in an INTEGER column. Any other value of the wrong type is an error (`type`).

There is no type for truth values: conditions are 1, 0 or NULL, and `TRUE` and `FALSE` mean 1 and 0. As a condition, every
number except 0 is true, and a text is an error (`type`).

## Operators

From loose to tight:

| | |
|---|---|
| `OR` | |
| `AND` | |
| `NOT` | |
| `=` `<>` `!=` `<` `<=` `>` `>=` `IS` `IN` `LIKE` `BETWEEN` | from left to right |
| `+` `-` | |
| `*` `/` `%` | |
| `\|\|` | |
| `-` `+` before a value | |

- `NOT a = b` therefore means `NOT (a = b)`.
- `AND`, `OR` and `NOT` know three values: `NULL AND 0` is 0, `NULL OR 1` is 1, and otherwise NULL stays NULL.
- Arithmetic with NULL is NULL. With two integers, the result is an integer. `/` then rounds towards zero, and the result
  of `%` has the sign of the left side: `-7 / 2` is `-3`, and `-7 % 2` is `-1`. `%` needs integers. A division by zero is
  NULL. A result that INTEGER or REAL cannot hold is an error (`overflow`).
- `||` joins texts. A number is first converted as by `CAST(x AS TEXT)`.
- A comparison with NULL is NULL. Numbers are compared by their exact values, whatever their types are: `1 = 1.0` is true,
  and `9007199254740993 = 9007199254740992.0` is false. Texts are compared by code points. A number is always less than a
  text.
- `a IS b` and `a IS NOT b` compare like `=` and `<>`, but NULL is equal to NULL, so the result is never NULL.
- `x BETWEEN a AND b` is `x >= a AND x <= b`, also with NULL: `5 BETWEEN NULL AND 3` is 0.
- `x IN (...)` is 1 if a value is equal to `x`. Otherwise it is NULL if `x` or one of the values is NULL, and else 0.
  Nothing is in an empty list or in the empty result of a subquery, not even NULL. `x NOT IN (...)` is `NOT x IN (...)`.
- `x LIKE pattern`: `%` stands for any number of characters and `_` for one, including line feeds. The letters A to Z are
  equal to a to z, all other characters only to themselves. After `ESCAPE 'c'`, the character `c` takes the special
  meaning from the one that follows it.
- `CASE` evaluates only the branches it needs. In `CASE x WHEN y`, the branch is taken if `x = y` is true, so never if `x`
  is NULL.
- `CAST(x AS type)`: a number becomes a text that is read as the same number. A real number is written as by Python's
  `repr`, so always with a point or an exponent (`1.0`, `0.1`, `1e+20`). A text becomes a number if it is one, with an optional sign and
  spaces around it, otherwise it is an error (`type`). A real number loses its fraction when it becomes an integer. A
  number that does not fit is an error (`overflow`).

## Functions

If an argument is NULL, the result is NULL, except for the functions with an asterisk. Functions of texts convert numbers
as by `CAST(x AS TEXT)`. Positions in texts count characters, beginning with 1.

| | |
|---|---|
| `abs(x)`, `sign(x)` | |
| `round(x[, digits])` | A real number. Halves are rounded away from zero. The exact value counts: `round(1.005, 2)` is `1.0`, because the closest REAL to 1.005 is a little smaller. |
| `min(x, y, ...)`, `max(x, y, ...)` | With one argument, these are aggregates. |
| `coalesce(x, y, ...)`\*, `ifnull(x, y)`\* | The first value that is not NULL. |
| `nullif(x, y)`\* | NULL if `x = y`, otherwise `x`. |
| `typeof(x)`\* | `null`, `integer`, `real` or `text` |
| `length(x)`, `lower(x)`, `upper(x)` | `lower` and `upper` only change the letters A to Z. |
| `trim(x[, characters])`, `ltrim`, `rtrim` | Removes these characters at both ends, or at one. Without them, it removes spaces and nothing else. |
| `replace(x, old, new)`, `instr(x, part)` | `instr` is 0 if the part is not in `x`. |
| `substr(x, start[, count])` | The characters at the positions from `start` on, `count` of them. -1 is the last position. Positions outside of the text count as well: `substr('dunlin', 0, 3)` is `du`, and `substr('dunlin', -8, 3)` is `d`. |

## Queries

```
[WITH [RECURSIVE] name [(columns)] AS (query), ...]
SELECT [DISTINCT] items [FROM sources] [WHERE condition] [GROUP BY keys] [HAVING condition]
[ORDER BY x [ASC | DESC] [NULLS FIRST | NULLS LAST], ...] [LIMIT n [OFFSET m]]
```

- Instead of SELECT, `VALUES (...), (...)` gives rows. Its columns are called `column1`, `column2` and so on.
- `UNION [ALL]`, `INTERSECT` and `EXCEPT` combine queries. `INTERSECT` binds more tightly than the others, which are
  executed from left to right. Except for `UNION ALL`, each row is there once in the result. ORDER BY and LIMIT belong to
  the whole. ORDER BY can then only use names and positions of the result.
- Rows without ORDER BY, and rows that are equal in ORDER BY, can come in any order.
- For DISTINCT, GROUP BY, UNION and the like, NULL is equal to NULL, and 1 is equal to 1.0.

**FROM.** Tables, subqueries `(query) [AS] name [(columns)]` and joins: `CROSS JOIN` or a comma, `[INNER] JOIN`, `LEFT`,
`RIGHT` and `FULL [OUTER] JOIN`, all but the first with `ON condition`. The condition decides which rows fit together.
LEFT keeps every row of the left side, RIGHT every row of the right side and FULL both: a row that fits to none of the other
side is completed with NULL. WHERE is applied to the result of the joins. A name that two sources have needs the name of
the table before it, otherwise it is an error (`ambiguous`), and so are two sources with the same name.

**GROUP BY** and **HAVING** can use expressions, positions in the result (only GROUP BY) and names of the result. A column
of the sources comes before a name of the result. Everything that is not in an aggregate has to follow from the keys.
Without GROUP BY, aggregates and HAVING make one group of all rows, even if there are none.

**ORDER BY** can use expressions, positions and names of the result. A name alone means a column of the result, if there is
one. Inside of an expression, names mean columns of the sources. With DISTINCT, only what is selected can be used, everything
else is an error (`unsupported`). NULL is
smaller than everything else, so it comes first, and last with DESC, unless NULLS FIRST or NULLS LAST says something else.

**LIMIT** and **OFFSET** are integers. A negative LIMIT is no limit, and a negative OFFSET is 0.

**Subqueries** can be used as values, with `IN` and with `EXISTS`, and in FROM. As a value, a subquery without a row is
NULL, and one with more than one row is an error (`cardinality`). Subqueries in expressions can use the columns of all
queries around them. Those in FROM and in WITH cannot use the other sources, and those in WITH no columns of other queries
at all.

**WITH RECURSIVE.** `start UNION [ALL] step`: the step is repeated with the rows that the last repetition has found,
until it finds none. With UNION, only rows that have never been there before count. The step reads the name once, in FROM.

## Aggregates and windows

| | |
|---|---|
| `count(*)`, `count(x)` | All rows, or those where `x` is not NULL. |
| `sum(x)`, `avg(x)` | `sum` is an integer if all values are, `avg` is always real. The result is exact and rounded once, so it does not depend on the order of the rows. Only the result has to fit into the type. |
| `min(x)`, `max(x)` | |
| `group_concat(x[, separator])` | The texts with a comma or the separator between them. |

NULL is ignored. Without any other value, `count` is 0 and the others are NULL. `f(DISTINCT x)` takes equal values once.
`FILTER (WHERE condition)` after the brackets takes only the rows for which the condition is true.

`f(...) OVER ([PARTITION BY x, ...] [ORDER BY y, ...] [frame])` gives a value to every row and is evaluated after HAVING.
It can be used in SELECT and ORDER BY.

- Aggregates, `first_value(x)` and `last_value(x)` see the rows of the frame: `ROWS BETWEEN start AND end` with
  `UNBOUNDED PRECEDING`, `n PRECEDING`, `CURRENT ROW`, `n FOLLOWING` and `UNBOUNDED FOLLOWING`. `RANGE` can do the same without
  numbers, and there the current row stands for all rows that are equal to it in ORDER BY. Without a frame, it is
  `RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW`. Without ORDER BY, all rows are equal.
- `row_number()` counts the rows of the partition. `rank()` is the number of the first row that is equal to this one.
  `dense_rank()` counts without gaps.
- `lag(x[, distance[, default]])` and `lead(...)` are the value in the row that is `distance` rows before or after this one.
  Without them, the distance is 1 and the default is NULL.

## Tables

```
CREATE TABLE [IF NOT EXISTS] name (
  column INTEGER | REAL | TEXT [NOT NULL] [DEFAULT value] [PRIMARY KEY] [UNIQUE] [CHECK (condition)] [REFERENCES ...],
  [PRIMARY KEY (columns)], [UNIQUE (columns)], [CHECK (condition)],
  [FOREIGN KEY (columns) REFERENCES table [(columns)] [ON DELETE action] [ON UPDATE action]]
)
```

- **Constraints are checked at the end of a statement**, when all its changes are made. `UPDATE t SET id = id + 1` is
  possible.
- PRIMARY KEY and UNIQUE: no two rows are equal in all of the columns. Rows with NULL in one of them are not compared. The
  columns of a primary key cannot be NULL.
- CHECK is violated if the condition is false. NULL is fine.
- The single INTEGER column of a primary key gets a number if a new row has none or NULL there: 1, or the number after the
  greatest one that the column has ever had, also if that row was deleted or the database was opened again in the meantime.
  Only numbers of rows that were never committed may be left out or used again.
- A default value is a literal or, in parentheses, an expression without columns.

**Foreign keys.** If none of the columns is NULL, the other table must have a row with these values in its primary key or
in the named columns, which must be a primary key or UNIQUE (otherwise `unknown`). The other table can be the same one. The actions apply to
the rows that refer to a row which is deleted, or whose key changes: `NO ACTION` does nothing, so it is an error if such a
row is left and there is no other row with the key. `CASCADE` deletes them as well or gives them the new key, and
`SET NULL` sets the columns to NULL. The rows follow their own row: if a statement exchanges the keys 1 and 2, the
references are exchanged as well. A row whose reference the statement itself has changed stays as it is. The actions can
lead to further ones.

**`ALTER TABLE name`** `ADD [COLUMN] column type [DEFAULT value] [NOT NULL]`, `DROP [COLUMN] column`,
`RENAME [COLUMN] column TO name` and `RENAME TO name`. The rows that are already there get the default value that a new
column has at this moment. A column cannot be dropped as long as a key, an index, a CHECK or a foreign key uses it. After
a new name for a table or a column, everything that uses it still works.

**`DROP TABLE [IF EXISTS] name`** is an error (`dependent`) if another table refers to it.

**`CREATE [UNIQUE] INDEX [IF NOT EXISTS] name ON table (columns) [WHERE condition]`** and `DROP INDEX [IF EXISTS] name`. An
index makes queries faster and never changes their results. With a condition, it only contains the rows for which the
condition is true. UNIQUE then applies to these rows.

## Changes

```
INSERT INTO table [(columns)] VALUES (...), ... | query | DEFAULT VALUES
  [ON CONFLICT [(columns)] DO NOTHING | ON CONFLICT (columns) DO UPDATE SET column = x, ... [WHERE condition]]
UPDATE table [[AS] name] SET column = x, ... [WHERE condition]
DELETE FROM table [[AS] name] [WHERE condition]
```

- A statement sees the database as it was at its beginning, not its own changes. In `SET a = b, b = a`, both sides on the
  right are the old values.
- `ON CONFLICT` handles the rows one after another. If a row with the same key is already there, also one that this
  statement has just inserted, it is left alone or updated, and the new row is not inserted. In SET and WHERE, `excluded` is
  the row that could not be inserted. The columns must be a primary key or UNIQUE (otherwise `unknown`). Without
  them, DO NOTHING applies to every key.
- `RETURNING items` after a change gives the new rows, or the old ones for DELETE, without what follows from foreign keys.

## Speed

- A condition with `=`, `IN`, `IS`, `BETWEEN`, `<`, `<=`, `>` or `>=` between columns of an index and values that are the
  same for all rows of the table reads only the rows it needs: any number of the first columns with `=`, `IN` or `IS`, then
  one column with a range.
- `ORDER BY` with the columns of an index and `LIMIT` reads only the first rows.
- A join with `=` between both sides reads each side once.
- A subquery is executed once for the same values from outside.
- An aggregate with `OVER` whose frame begins with the partition reads each row once.
