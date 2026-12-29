# Files

The directory contains `log` and, after the first checkpoint, `checkpoint`. All rows are also in memory while the database
is open. Indexes are only there: they are made when it is opened.

`COMMIT` returns when everything that the transaction has done is in the log. After a crash at any moment, the database
contains exactly the transactions whose `commit` record is completely in the log or that are in the checkpoint. All
others have left nothing, whatever happens afterwards: later transactions, more crashes, checkpoints.

## The log

The file begins with the 13 bytes `DUNLIN-LOG-1\n`. Then there are records:

| | |
|---|---|
| 4 bytes | length of the content |
| 4 bytes | checksum: CRC-32 of the following 8 bytes and the content |
| 8 bytes | number of the record |
| the rest | the content: JSON in UTF-8 |

Numbers are little-endian. The number of a record is always greater than that of the one before it, also after a checkpoint
or a new start. Every content has the `kind` of the record and the number of the `transaction`:

| `kind` | |
|---|---|
| `row` | The `row` of the `table` has these `values`, or is deleted if `values` is null. |
| `table` | There is a new `table`, or it has changed. This is its complete description. |
| `drop` | The `table` is gone. |
| `undo` | The records of this transaction with a number greater than `to` do not count any more. |
| `commit`, `abort` | The transaction has ended. |

A crash can leave a record at the end that is not complete or that has the wrong content. The log then ends before it, and
new records are written in its place. If a complete record with the right checksum and a greater number can be found
anywhere behind such a place, the file is damaged in another way, and opening the database fails with `corrupt`. The same
is true for a checkpoint that is not as it was written.

## Checkpoints

`CHECKPOINT` writes everything that is committed into the file `checkpoint` and then removes what is no longer needed from the
log. It can be executed at any time, also while transactions are open and inside of one. These continue and can be
committed afterwards.

Each of the two files is written under another name first and then renamed. A crash between the two steps leaves the new
checkpoint and the old log. The checkpoint therefore knows the number of the last record at its time, and what was
committed up to there is not applied again.

The files of a version of dunlin can be read by every later one.
