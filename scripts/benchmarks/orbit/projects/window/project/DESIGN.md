# Session windows

The processor groups the events of each key into sessions, reports the aggregate of a session once it is complete, and
forgets old sessions. Everything runs in one thread, one event after the other. All times and values are integers, and
events may arrive in any order.

`app/types.py` defines the data that the parts exchange. Its fields keep their names and meaning.

## Sessions

- A session covers events of one key. `start` is the earliest and `end` the latest time among them.
- An event belongs to a session if its time is at most `gap` before `start` and at most `gap` after `end`.
- An event that belongs to no session starts one. An event that belongs to one session extends it. An event that belongs
  to two sessions joins them into one.
- `created_at` is what `Clock.now()` returns when the session is started.

When two sessions are joined, the merged session

- reaches from the earliest to the latest event of both, including the event that joins them,
- aggregates every event exactly once, including the event that joins them,
- keeps the emission history (`fired`, `fire_count`, `last_emitted`) of the session that has fired. If both have fired,
  it keeps that of the session that starts first,
- has the later `created_at` of the two, and
- is the only one of them that the `SessionManager` still knows. `process_event` returns it.

## Watermark

- Every source has a watermark: the highest event time it has delivered, or 0 before its first event. Late events leave
  it alone. A source that nobody has registered is registered by its first event.
- A source is idle once the clock has moved by more than 20 ticks since its last event, late or not, or since its
  registration if it has not delivered any. The next event makes it active again.
- The global watermark is the lowest watermark of the sources that are not idle. If all of them are idle, it is the
  highest watermark of any source.
- The global watermark never goes back, whatever happens to the sources.
- It is computed with every event and whenever `advance_time` moves the clock.

## Firing

- A session is complete while the watermark is greater than `end + gap`.
- A complete session that has not fired yet fires: it emits its aggregate.
- A complete session that has fired emits again only if its aggregate differs from the one it emitted last. That emission
  has `is_retraction` set and names the aggregate that it replaces in `retracted_value`.
- `fire_count` counts the emissions of a session, `last_emitted` is the aggregate it emitted last.

## Garbage collection

- A session that has fired is kept for late events until the watermark is greater than `end + gap + retention`.
- A session that has not fired is kept, however far the watermark is.
- Any session, fired or not, is dropped without an emission once the watermark minus its `created_at` is greater than
  `max_lifetime`.

## Processor

`process(event)` hands the event to its source, puts it into a session, lets every complete session fire, and collects
garbage, in this order. `advance_time(ticks)` moves the clock and then fires and collects in the same way. Both return
the emissions, ordered by key and then by the start of the session.
