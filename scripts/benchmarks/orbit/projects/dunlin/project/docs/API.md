# Interface

## Python

`Database(path)` opens the database in this directory, or makes a new one. Only one process may use a directory at a
time.

- `database.session()` returns a `Session`. Any number of sessions can be open, also in one thread.
- `database.checkpoint()` does the same as the statement `CHECKPOINT`.
- `database.dump()` returns SQL that makes the same tables, rows and indexes when `Session.script` executes it in an empty
  database. It contains what is committed.
- `database.statistics()` returns a dictionary: `rows` is the number of rows in all tables, `versions` the number of
  stored versions of rows, `entries` the number of entries in all indexes, with those of PRIMARY KEY and UNIQUE, and `log` the size of the log in bytes.
- `database.close()` rolls back all open transactions. `with Database(path) as database:` closes it at the end.

`Session`:

- `execute(sql, parameters=())` executes one statement. A semicolon may follow it. Each `?` stands for the next parameter:
  `None`, `int`, `float`, `str` or `bool`, which counts as 1 or 0.
- `script(sql)` executes statements that are separated by semicolons and returns a list of their results. It stops at the
  first error.
- `in_transaction` says whether a transaction is open. `close()` rolls it back.

`Result`:

- `columns`: the names of the columns. A column without a name is called `column1`, `column2` and so on, by its position.
- `rows`: a list of tuples with `None`, `int`, `float` or `str`.
- `count`: how many rows an UPDATE or DELETE has changed or deleted, without what follows from foreign keys. For an INSERT,
  how many of the new rows were inserted or, with ON CONFLICT, have changed another one.

A statement gives the same result however often it is executed before. What dunlin remembers of a statement is only there
to save time.

## Errors

Every error of a statement is a `DunlinError` with a `code`:

| Code | |
|---|---|
| `syntax` | The statement cannot be read, or its parts do not fit together. |
| `unknown` | There is no such table, column, key, index, function or position in the result. |
| `ambiguous` | A name could mean more than one column. |
| `exists` | The name is already used. |
| `dependent` | Something else needs what is to be removed. |
| `unsupported` | dunlin cannot do this. |
| `type` | The value has the wrong type. |
| `overflow` | The number is too large. |
| `cardinality` | A subquery that is used as a value has more than one row. |
| `grouping` | A column that is neither grouped nor in an aggregate, or an aggregate in the wrong place. |
| `not_null`, `unique`, `check`, `foreign_key` | The constraint is violated. |
| `conflict` | Another transaction is in the way ([TRANSACTIONS.md](TRANSACTIONS.md)). |
| `transaction` | There is no transaction or savepoint for the statement, or already a transaction. |
| `corrupt` | The files are damaged ([STORAGE.md](STORAGE.md)). |
| `closed` | The database or the session is closed. |

A statement that fails has changed nothing, whatever the error is. A transaction in which it was executed stays open, with
everything that was done before.

## Command line

`python -m dunlin DIRECTORY` executes the statements from the standard input, each of which ends with a semicolon.

- Every row of a result is one line, with tabs between the values. NULL is written as `NULL`, and in texts, `\\`, `\t`,
  `\n` and `\r` stand for a backslash, a tab, a line feed and a carriage return.
- An error is written to the standard error output as `error CODE: MESSAGE`, and the next statement is executed. The exit
  code is 1 if there was an error, otherwise 0.
- Outside of a statement, a line can begin with a dot. `.session NAME` continues with the session of this name, which is
  made if necessary. The first one is called `main`. `.dump` writes a dump.
