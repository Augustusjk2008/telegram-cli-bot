# Open reports

What users have written, in the order in which it arrived. Nobody has looked into any of it yet. Some of it may be as it
should be: [SQL.md](SQL.md), [TRANSACTIONS.md](TRANSACTIONS.md), [STORAGE.md](STORAGE.md) and [API.md](API.md) decide. And
the list is far from complete. Most mistakes have not been noticed by anyone yet.

1. **Seats.** We wanted to add a seat at the front, so `UPDATE seat SET number = number + 1`. It fails with `unique`, although
   all numbers are different afterwards.
2. **Job queue.** Finished jobs are deleted, new ones added, all day long. After some hours there are jobs that a query by
   number does not find. `SELECT count(*) FROM job` still counts them.
3. **Laptop.** The battery died while it was saving. The next start was fine, and we worked with it all day. The day after,
   everything from that day was gone.
4. **Rounding.** `round(2.675, 2)` gives 2.67. My pocket calculator says 2.68.
5. **Staff.** Everybody in the table `staff` has a boss, who is in `staff` too. `.dump` works, but the dump cannot be loaded.
6. **Two clerks, one ticket.** Both began a transaction, both saw one free ticket, both sold it with
   `UPDATE event SET free = free - 1`. Neither got an error, and `free` is 0, not -1.
7. **Dashboard.** `SELECT name FROM team WHERE points = (SELECT max(points) FROM team)` shows the leader of this morning. If I
   add a space to the query, it is right for a while.
8. **Trains.** The query that finds all stations we can reach never ends since the line became a circle.
9. **Cash.** The sum of a day depends on the order in which the bookings were made. It is only the last digit, but our auditor
   has seen it.
10. **Numbers.** We deleted the last customer. The next one got a number with a gap before it. The number of the deleted one
    is free now, isn't it?
11. **Weekly routine.** We execute `CHECKPOINT` every Sunday evening and start dunlin every morning. On Tuesday morning,
    everything that we had entered on Monday was gone.
12. **Report.** A running balance over 20,000 bookings takes longer than my coffee. The same without `OVER` is there at once.
13. **Orders and invoices.** A `FULL JOIN` of both, `WHERE invoice.paid IS NULL`: it lists orders that have a paid invoice.
14. **Memory.** One session writes, another one only reads. Even when both have finished their transactions, `versions` in
    the statistics stays much greater than `rows`.
15. **Order.** After an UPDATE, `SELECT * FROM item` gives the rows in another order than last year's version did.
