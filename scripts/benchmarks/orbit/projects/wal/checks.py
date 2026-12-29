"""The hidden checks. Each returns what it observes and says nothing about what is right."""

import copy
import threading
import time
from random import Random


def _entry(lsn, key="k", value=None, segment=0, **more):
    return {"segment_id": segment, "lsn": lsn, "key": key, "value": lsn if value is None else value, **more}


def _segment(name, entries, durable=None, **more):
    return {"segment_id": name, "entries": entries, "durable_count": len(entries) if durable is None else durable,
            "closed": True, **more}


def _recover(*segments, **more):
    from app import recover_engine

    return recover_engine({"segments": list(segments), **more})


def _lsns(entries):
    return [entry["lsn"] for entry in entries]


def recovers_the_state():
    state, replayed, _ = _recover(_segment(0, [_entry(1, "a", 1), _entry(2, "b", {"x": [1, 2]})]),
                                  _segment(1, [_entry(3, "a", None, 1), _entry(4, "c", "d", 1)]))
    return [state, _lsns(replayed)]


def nothing_to_recover():
    return [_recover(), _recover(_segment(0, []))]


def names_the_last_lsn():
    return [_recover(_segment(0, [_entry(1), _entry(2)]), _segment(1, [_entry(3, segment=1)], 0), _segment(2, []))[2],
            _recover(_segment(0, [_entry(1)]))[2]]


def ignores_what_is_not_durable():
    state, replayed, _ = _recover(_segment(0, [_entry(1, "a"), _entry(2, "b"), _entry(3, "c")], 2))
    return [state, _lsns(replayed)]


def no_count_means_nothing_durable():
    first, second = _segment(0, [_entry(1, "a")]), _segment(1, [_entry(2, "b", segment=1)])
    del second["durable_count"]
    other = {"segment_id": 7}
    return [_recover(first, second, other)[0], _recover(second)[:2]]


def stops_at_the_first_gap():
    state, replayed, stats = _recover(_segment(0, [_entry(1, "a"), _entry(2, "b"), _entry(4, "a")]), _segment(1, [_entry(5, "c", segment=1)]))
    return [state, _lsns(replayed), stats["replayed_entries"]]


def begins_with_the_first():
    state, replayed, _ = _recover(_segment(3, [_entry(2, "a", segment=3), _entry(3, "b", segment=3)]))
    return [state, replayed]


def lowest_segment_wins():
    seen = []
    for order in ((0, 1, 2), (2, 1, 0), (1, 2, 0)):
        segments = [_segment(4, [_entry(1, "a", "four", 4), _entry(2, "b", "four", 4)], max_lsn=9),
                    _segment(6, [_entry(1, "a", "six", 6), _entry(2, "b", "six", 6), _entry(3, "c", "six", 6)], max_lsn=3),
                    _segment(9, [_entry(3, "c", "nine", 9), _entry(1, "a", "nine", 9)], max_lsn=1)]
        state, replayed, _ = _recover(*(segments[i] for i in order))
        seen.append([state, [entry["segment_id"] for entry in replayed]])
    return seen


def segment_names_its_entries():
    state, replayed, _ = _recover(_segment(2, [_entry(1, "a", "right", 8), _entry(2, "b", "right", 0)]),
                                  _segment(5, [_entry(1, "a", "wrong", 1), _entry(2, "b", "wrong", 1)]))
    return [state, [entry["segment_id"] for entry in replayed]]


def drops_other_fields():
    _, replayed, _ = _recover(_segment(0, [_entry(1, checksum=99, written_at=1.5), _entry(2, note={"x": 1})]))
    return replayed


def leaves_the_snapshot_alone():
    snapshot = {"segments": [{"segment_id": 1, "entries": [_entry(2, value=[1])]}, {"segment_id": 0},
                             _segment(5, [_entry(3, segment=1), _entry(1)])]}
    before = copy.deepcopy(snapshot)
    from recovery import recover_from_snapshot

    recover_from_snapshot(snapshot)
    return [snapshot == before, [sorted(segment) for segment in snapshot["segments"]], _lsns(snapshot["segments"][2]["entries"])]


def recovery_shares_nothing():
    snapshot = {"segments": [_segment(0, [_entry(1, "a", {"list": [1]}), _entry(2, "b", [[2]])])]}
    from app import recover_engine

    state, replayed, _ = recover_engine(snapshot)
    state["a"]["list"].append("state")
    replayed[1]["value"][0].append("replayed")
    again = recover_engine(snapshot)
    snapshot["segments"][0]["entries"][0]["value"]["list"].append("input")
    return [replayed[0]["value"], state["b"], again[0], [entry["value"] for entry in again[1]]]


def order_makes_no_difference():
    rng, seen = Random(5), set()
    segments = []
    for name in range(6):
        lsns = sorted(rng.sample(range(1, 40), 18))
        segments.append(_segment(name, [_entry(lsn, f"k{lsn % 7}", [name, lsn], name) for lsn in lsns], max_lsn=rng.randint(0, 50)))
    for _ in range(20):
        rng.shuffle(segments)
        for segment in segments:
            rng.shuffle(segment["entries"])
        state, replayed, stats = _recover(*segments)
        seen.add(repr([sorted(state.items()), [(e["lsn"], e["segment_id"], e["value"]) for e in replayed], sorted(stats.items())]))
    state, replayed, _ = _recover(*segments)
    return [len(seen), [[entry["lsn"], entry["segment_id"]] for entry in replayed]]


def recovers_many_entries():
    rng, count = Random(6), 30_000
    lsns = list(range(1, count + 1))
    rng.shuffle(lsns)
    segments = [_segment(n, [_entry(lsn, f"k{lsn % 100}", segment=n) for lsn in sorted(lsns[n * 30:n * 30 + 30])])
                for n in range(count // 30)]
    state, replayed, stats = _recover(*segments)
    return [len(state), state["k1"], len(replayed), sorted(stats.items())]


def checkpoint_keeps_its_lsn():
    from checkpoint import CheckpointManager

    manager, state = CheckpointManager(), {"a": [1]}
    manager.create_checkpoint(4, state)
    state["a"].append(2)
    manager.create_checkpoint(9, state)
    found = [manager.get_checkpoint_at_or_before(lsn) for lsn in (3, 4, 8, 9, 50)]
    return [cp and [cp.lsn, cp.state] for cp in found]


def _engine(**settings):
    from app import make_engine

    return make_engine(**{"flush_delay": 0, "metadata_delay": 0, **settings})


def _wrap(engine, name, before=None, after=None):
    """Replace a method of the segment manager, as the tools do."""
    manager = engine._segment_manager
    original = getattr(manager, name)

    def wrapper(*args, **kwargs):
        if before:
            before(*args, **kwargs)
        result = original(*args, **kwargs)
        if after:
            after(*args, **kwargs)
        return result

    setattr(manager, name, wrapper)


def _start(function, *args):
    thread = threading.Thread(target=function, args=args, daemon=True)
    thread.start()
    return thread


def _until(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.002)
    return bool(condition())


def _durable(snapshot):
    return [_lsns(segment["entries"][:segment["durable_count"]]) for segment in snapshot["segments"]]


def _replay(snapshot):
    """Recovery without the project: the committed updates that a crash would leave."""
    found = {}
    for segment in sorted(snapshot["segments"], key=lambda s: s["segment_id"]):
        for entry in segment["entries"][:segment["durable_count"]]:
            found.setdefault(entry["lsn"], entry)
    kept = []
    while len(kept) + 1 in found:
        kept.append(found[len(kept) + 1])
    return kept


def commits_and_rotates():
    engine = _engine(max_entries_per_segment=3)
    told = [engine.commit_update(f"k{n % 3}", n) for n in range(7)]
    segments = engine.crash_snapshot()["segments"]
    return [[[e["lsn"], e["key"], e["value"], e["segment_id"]] for e in told], engine.runtime_state(),
            _lsns(engine.committed_entries()), [[s["segment_id"], s["closed"], len(s["entries"])] for s in segments]]


def durable_before_it_returns():
    engine = _engine()
    _wrap(engine, "mark_durable", before=lambda *_: time.sleep(0.03))
    seen = []
    for n in range(5):
        engine.commit_update("k", n)
        seen.append(len(_replay(engine.crash_snapshot())))
    return seen


def hidden_until_durable():
    engine, held, release = _engine(), threading.Event(), threading.Event()
    engine.commit_update("a", 1)
    _wrap(engine, "mark_durable", before=lambda *_: (held.set(), release.wait(5)))
    writer = _start(engine.commit_update, "a", 2)
    reached = held.wait(3)
    time.sleep(0.05)
    seen = [reached, engine.runtime_state(), _lsns(engine.committed_entries()), writer.is_alive()]
    release.set()
    writer.join(3)
    return [seen, engine.runtime_state(), _lsns(engine.committed_entries())]


def _stalled():
    """The writer of LSN 1 is stuck, the others are not."""
    engine, release, stuck = _engine(max_entries_per_segment=2), threading.Event(), threading.Event()

    def stall(*_):
        if not stuck.is_set():
            stuck.set()
            release.wait(5)

    _wrap(engine, "reserve_segment", before=stall)
    done = []

    def write(key, value):
        done.append(engine.commit_update(key, value)["lsn"])

    threads = [_start(write, "k", "old")]
    stuck.wait(3)
    for value in ("new", "newer", "newest"):
        threads.append(_start(write, "k" if value == "new" else value, value))
        _until(lambda: sum(len(s["entries"]) for s in engine.crash_snapshot()["segments"]) == len(threads) - 1)
    return engine, release, threads, done


def stuck_writer_holds_back_the_rest():
    engine, release, threads, done = _stalled()
    time.sleep(0.05)
    seen = [sorted(done), engine.runtime_state(), _lsns(engine.committed_entries())]
    release.set()
    for thread in threads:
        thread.join(3)
    return [seen, sorted(done), _lsns(engine.committed_entries())]


def higher_updates_become_durable():
    engine, release, threads, _ = _stalled()
    reached = _until(lambda: sum(map(len, _durable(engine.crash_snapshot()))) == 3)
    seen = _durable(engine.crash_snapshot())
    release.set()
    for thread in threads:
        thread.join(3)
    return [reached, seen, _durable(engine.crash_snapshot())]


def last_lsn_decides():
    engine, release, threads, _ = _stalled()
    release.set()
    for thread in threads:
        thread.join(3)
    return engine.runtime_state()


def durable_entries_are_sorted():
    engine = _engine()
    manager = engine._segment_manager
    entries = [{"lsn": lsn, "key": "k", "value": lsn, "segment_id": manager.reserve_segment()} for lsn in (3, 5, 1, 4, 2)]
    seen = []
    for entry in entries:
        manager.append_entry(entry["segment_id"], entry)
        manager.mark_durable(entry["segment_id"], entry)
        seen.append(_durable(engine.crash_snapshot())[0])
    return seen


def only_durable_entries_count():
    engine = _engine()
    manager = engine._segment_manager
    low, high, last = ({"lsn": lsn, "key": "k", "value": lsn, "segment_id": manager.reserve_segment()} for lsn in (1, 2, 3))
    manager.append_entry(0, high)
    manager.mark_durable(0, high)
    manager.append_entry(0, last)
    manager.append_entry(0, low)
    seen = [_durable(engine.crash_snapshot())]
    for entry in (low, last):
        manager.mark_durable(0, entry)
        seen.append(_durable(engine.crash_snapshot()))
    return seen


def state_is_detached():
    engine = _engine()
    engine.commit_update("a", {"list": [1]})
    state = engine.runtime_state()
    state["a"]["list"].append(2)
    state["b"] = 3
    return [engine.runtime_state(), engine.committed_entries()[0]["value"]]


def entries_are_detached():
    engine, value = _engine(), {"list": [1]}
    told = engine.commit_update("a", value)
    value["list"].append("argument")
    told["value"]["list"].append("result")
    engine.committed_entries()[0]["value"]["list"].append("entries")
    engine.committed_entries().clear()
    return [engine.committed_entries()[0]["value"], engine.runtime_state(), _replay(engine.crash_snapshot())[0]["value"], value]


def snapshots_are_detached():
    engine = _engine()
    engine.commit_update("a", [1])
    _until(lambda: len(_replay(engine.crash_snapshot())) == 1)
    first = engine.crash_snapshot()
    first["segments"][0]["entries"][0]["value"].append(2)
    first["segments"][0]["closed"] = "changed"
    second = engine.crash_snapshot()
    engine.commit_update("b", 2)
    return [second["segments"][0]["entries"][0]["value"], second["segments"][0]["closed"], len(second["segments"][0]["entries"]),
            engine.runtime_state()["a"]]


def snapshot_names_segments_only():
    engine = _engine()
    engine.commit_update("a", 1)
    snapshot = engine.crash_snapshot()
    return [sorted(snapshot), {"segment_id", "entries", "durable_count", "closed"} <= set(snapshot["segments"][0])]


def value_as_it_was():
    engine, value, reserved = _engine(flush_delay=0.05), {"list": [1]}, threading.Event()
    _wrap(engine, "reserve_segment", after=lambda *_: reserved.set())
    told = []
    writer = _start(lambda: told.append(engine.commit_update("a", value)))
    reserved.wait(3)
    value["list"].append(2)
    writer.join(3)
    return [told[0]["value"], engine.runtime_state(), engine.committed_entries()[0]["value"], _replay(engine.crash_snapshot())[0]["value"]]


def slow_disk():
    engine = _engine(flush_delay=5.3)
    return [engine.commit_update("a", 1)["lsn"], engine.runtime_state()]


def closes_when_done():
    engine, reserved = _engine(flush_delay=0.05), []
    _wrap(engine, "reserve_segment", after=lambda *_: reserved.append(1))
    for n in range(4):
        _start(engine.commit_update, f"k{n}", n)
    _until(lambda: len(reserved) == 4)
    engine.close()
    seen = [len(engine.runtime_state()), len(_replay(engine.crash_snapshot()))]
    try:
        engine.commit_update("late", 1)
        after = "accepted"
    except Exception as exc:
        after = type(exc).__name__
    return [seen, after]


def callbacks_do_no_harm():
    engine, seen = _engine(), []

    def meddle(segment_id, entry):
        seen.append([segment_id, entry["lsn"], sum(map(len, _durable(engine.crash_snapshot())))])
        entry["value"].append("callback")
        raise ValueError("callback")

    engine.register_flush_callback(meddle)
    for n in range(3):
        engine.commit_update("a", [n])
    return [seen, engine.runtime_state(), [entry["value"] for entry in _replay(engine.crash_snapshot())]]


def many_writers():
    engine, rng, lock = _engine(max_entries_per_segment=5), Random(8), threading.Lock()

    def pause(*_):
        with lock:
            seconds = rng.choice((0, 0, 0, 0.001, 0.004))
        time.sleep(seconds)

    _wrap(engine, "reserve_segment", before=pause)
    told = []

    def write(name):
        for n in range(30):
            entry = engine.commit_update(f"k{n % 4}", [name, n])
            state, entries = engine.runtime_state(), engine.committed_entries()
            told.append([entry, entry in entries, _lsns(entries) == list(range(1, len(entries) + 1)),
                         {f"k{i % 4}" for i in range(n + 1)} <= state.keys()])

    threads = [_start(write, name) for name in range(8)]
    for thread in threads:
        thread.join(20)
    state = {}
    for entry in sorted((item[0] for item in told), key=lambda e: e["lsn"]):
        state[entry["key"]] = entry["value"]
    segments = engine.crash_snapshot()["segments"]
    return [len(told), sorted(item[0]["lsn"] for item in told) == list(range(1, 241)), all(all(item[1:]) for item in told),
            engine.runtime_state() == state, len(_replay({"segments": segments})),
            all(lsns == sorted(lsns) for lsns in _durable({"segments": segments})), [len(s["entries"]) for s in segments] == [5] * 48]


def crash_at_any_moment():
    engine, stop, lost = _engine(max_entries_per_segment=4), threading.Event(), []
    _wrap(engine, "mark_durable", before=lambda *_: time.sleep(0.003))

    def look():
        while not stop.is_set():
            entries, state = engine.committed_entries(), engine.runtime_state()
            left = _replay(engine.crash_snapshot())
            try:
                kept = [entry["value"] for entry in left]
                lost.append(entries != left[:len(entries)] or any(value not in kept for value in state.values()))
            except RuntimeError:  # What it handed out has changed meanwhile.
                lost.append(True)

    watcher = _start(look)
    threads = [_start(lambda name=name: [engine.commit_update(f"k{name}", [name, n]) for n in range(12)]) for name in range(5)]
    for thread in threads:
        thread.join(10)
    stop.set()
    watcher.join(3)
    return [len(lost) > 5, any(lost), len(engine.committed_entries())]
