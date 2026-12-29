# dunlin

A small SQL database, written for Orbit: a parser, a planner, transactions with snapshots, constraints, indexes, a log with
recovery, dumps and a command line. `project/` is the correct program.

- `faults.py`: what is wrong in the program that a model gets. Each fault contradicts a sentence of `project/docs`, each is
  found by a check of its own, and repairing one turns that check green whatever is still broken elsewhere.
- `expected.py`: the values were worked out by hand from the documents. For the random checks they come from SQLite, where
  both languages agree, and from the plain models in `models.py`. No value comes from the program itself.
- `project/docs/REPORTS.md` names a dozen of the faults in the words of users, and a few things that are as they should be.
- The checks run without the `sqlite3` module, which the project must not use.
