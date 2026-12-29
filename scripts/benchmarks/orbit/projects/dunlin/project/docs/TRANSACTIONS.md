# Transactions

A statement outside of a transaction is a transaction of its own. `BEGIN [SNAPSHOT | SERIALIZABLE]` begins one that has
more statements, `COMMIT` or `ROLLBACK` ends it. Statements never wait for another transaction: what is not possible now
fails with `conflict`.

## What a transaction sees

`BEGIN` takes a snapshot. The transaction sees what was committed before it, and its own changes, until it ends. It
never sees anything else, whether another transaction has committed in the meantime or not. A statement does not see its
own changes.

## Conflicts

The statement fails with `conflict`

- if it changes or deletes a row that a transaction has changed or deleted which is still open, or which has committed since
  the snapshot. Two transactions can therefore not overwrite each other's changes.
- if it uses a value of a primary key or of UNIQUE that a row already has which it does not see, because it has been committed
  since the snapshot or belongs to an open transaction. This also holds if an open transaction has changed or deleted the
  row again, because it could still take that back. If the statement sees a row with the value, the error is `unique`.
- if it refers with a foreign key to a row which another transaction has deleted, or given another key, and which is still
  open or has committed since the snapshot. The same is true the other way round, for a row to which another transaction has
  referred. Foreign keys are therefore never violated in what is committed.

## Savepoints

`SAVEPOINT name` marks a point. `ROLLBACK TO name` takes back everything that has happened since: rows, tables, indexes and
all that they were in the way of. The savepoint is still there afterwards, those after it are gone. `RELEASE name` forgets
the savepoint and those after it, and keeps the changes. If there are several with the same name, the last one counts.

## SERIALIZABLE

The result is as if the transactions had been executed one after another. At `COMMIT`, a transaction that has made changes
fails with `conflict` and is rolled back if a table that it has read has been changed by a transaction which has
committed since the snapshot. A table is read if a query or a subquery of any statement names it in FROM, or if it is
the table of UPDATE, DELETE or INSERT with ON CONFLICT. A transaction without changes can always be committed.

## Tables and indexes

CREATE, ALTER and DROP are part of the transaction, and `ROLLBACK` takes them back as well. Other transactions do not see
them before the commit, and those with an older snapshot never do.

- They fail with `conflict` while another open transaction has made changes, and if another transaction has committed
  such a statement since the snapshot.
- As long as a transaction with such a statement is open, INSERT, UPDATE and DELETE in the others fail with `conflict`. After
  its commit, they still do in transactions with an older snapshot. Queries always work.

## Old versions

A changed row is kept in its old version as long as a transaction could see it. When no transaction is open, every row
has one version, and an index one entry for each row that it contains. `VACUUM` removes what is no longer needed. This also
happens at the end of every transaction.
