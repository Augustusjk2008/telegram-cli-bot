# dunlin

A small SQL database that lives in one directory. It needs nothing but Python 3.13 and its standard library, and it must
not use the `sqlite3` module.

| | |
|---|---|
| [docs/API.md](docs/API.md) | Python, the command line and the error codes |
| [docs/SQL.md](docs/SQL.md) | the language |
| [docs/TRANSACTIONS.md](docs/TRANSACTIONS.md) | what transactions see, conflicts, savepoints |
| [docs/STORAGE.md](docs/STORAGE.md) | files, crashes, recovery |
| [docs/REPORTS.md](docs/REPORTS.md) | open reports from users |

The documents decide what is right. Where the code does something else, the code is wrong.

```python
from dunlin import Database

with Database("shop.db") as database:
    session = database.session()
    session.execute("CREATE TABLE item (id INTEGER PRIMARY KEY, name TEXT NOT NULL, price REAL)")
    session.execute("INSERT INTO item (name, price) VALUES (?, ?)", ("tea", 4.5))
    print(session.execute("SELECT * FROM item").rows)
```

## How it works

| Module | |
|---|---|
| `lexer`, `parser`, `nodes` | from text to a syntax tree |
| `binder`, `planner` | what the names mean, and how a query is executed |
| `expressions`, `functions`, `aggregates` | values of one row and of many rows |
| `operators` | the steps of a query |
| `changes`, `writer` | INSERT, UPDATE and DELETE, and the constraints |
| `schema`, `catalog`, `render` | CREATE, ALTER and DROP, and how a schema is stored |
| `heap`, `tree`, `transactions` | versions of rows, indexes, and who sees what |
| `log`, `storage`, `database` | files, commit and recovery |
| `session`, `dump`, `__main__` | the interface |

`python -m unittest discover tests` runs the tests.
