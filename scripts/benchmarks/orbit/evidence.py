"""Evidence Reconstruction: several clocks that disagree, a corrected note, and questions without an answer."""

from __future__ import annotations

from .item import Item, chosen, each, ending, rng, value

CLOCKS = ("gate", "camera", "badge", "server")
EVENTS = (
    ("the barrier opened", "gate"), ("the barrier closed", "gate"), ("the lorry left the yard", "gate"),
    ("the crate was moved", "camera"), ("the lights went out", "camera"), ("the crate was gone", "camera"),
    ("Petra badged into the store room", "badge"), ("Petra badged out of the store room", "badge"),
    ("the alarm was switched off", "server"), ("the alarm was switched on again", "server"),
)
PEOPLE = ("Ivo", "Lena", "Rasmus", "Tilda")


def clock(minute: int) -> str:
    return f"{20 + minute // 60}:{minute % 60:02d}"


def verdict(a, b, stamps, possible) -> str | None:
    """Did a happen before b, for every offset that the documents allow? None if they may coincide."""
    gaps = [stamps[b][0] - offsets[stamps[b][1]] - stamps[a][0] + offsets[stamps[a][1]] for offsets in possible]
    if min(gaps) < 0 < max(gaps):
        return "unknown"
    return None if 0 in gaps else "yes" if min(gaps) > 0 else "no"


def make(seed: int) -> Item:
    r = rng("evidence", seed)
    slack = (2, 3, 4)[seed % 3]
    while True:
        gate, camera = (r.choice([-1, 1]) * r.randint(4, 14) for _ in range(2))
        badge = r.choice([-1, 1]) * r.randint(5, 12)
        # The badge clock is only known to lie in a window of a few minutes.
        low = badge - r.randint(1, slack)
        window = range(low, low + slack + 2)
        if badge not in window or 0 in window or len({gate, camera, badge, 0}) < 4:
            continue
        times = dict(zip((e for e, _ in EVENTS), r.sample(range(15, 60), len(EVENTS))))
        if not (times["the barrier opened"] < times["the barrier closed"]
                and times["the crate was moved"] < times["the crate was gone"]
                and times["the alarm was switched off"] < times["the alarm was switched on again"]
                and times["Petra badged into the store room"] + 5 < times["Petra badged out of the store room"]):
            continue
        offset = {"gate": gate, "camera": camera, "badge": badge, "server": 0}
        stamps = {e: (times[e] + offset[c], c) for e, c in EVENTS}
        possible = [{**offset, "badge": b} for b in window]
        names = [e for e, _ in EVENTS]
        pairs = [(a, b) for a in names for b in names if a != b and stamps[a][1] != stamps[b][1]]
        r.shuffle(pairs)
        # Pairs whose raw stamps mislead come first.
        pairs = [p for p in pairs if verdict(*p, stamps, possible)]
        pairs.sort(key=lambda p: verdict(*p, stamps, possible) == ("yes" if stamps[p[0]][0] < stamps[p[1]][0] else "no"))
        kinds: dict[str, list] = {"yes": [], "no": [], "unknown": []}
        used: set = set()
        misleading = 0
        for a, b in pairs:
            result = verdict(a, b, stamps, possible)
            if frozenset((a, b)) not in used and len(kinds[result]) < (3 if result != "unknown" else 2):
                kinds[result].append((a, b))
                used.add(frozenset((a, b)))
                misleading += result == ("no" if stamps[a][0] < stamps[b][0] else "yes")
        if [len(kinds[k]) for k in ("yes", "no", "unknown")] == [3, 3, 2] and misleading >= 4:
            break
    claims = [("yes", *kinds["yes"][2]), ("no", *kinds["no"][2]), ("unknown", *kinds["unknown"][1])]
    asked = [("yes", *p) for p in kinds["yes"][:2]] + [("no", *p) for p in kinds["no"][:2]] + [("unknown", *kinds["unknown"][0])]
    r.shuffle(asked)
    r.shuffle(claims)
    speakers = r.sample(PEOPLE, 3)
    old = gate + r.choice([-3, -2, 2, 3])

    def drift(minutes):
        return f"{abs(minutes)} minutes {'ahead of' if minutes > 0 else 'behind'} the server clock"

    meeting = r.randint(5, 12)
    first, second = r.randint(5, 12), r.randint(80, 90)
    documents = [
        ("old", f"Note of the caretaker. The gate clock runs {drift(old)}."),
        ("new", None),
        ("photo", f"Delivery slip. The camera photographed the lorry at the barrier at {clock(meeting + camera)} by its own clock. The gate log has this very moment at {clock(meeting + gate)}."),
        ("window", f"Report of the technician. I badged in at the workshop at {clock(first + window[-1])} by the badge clock. Some time before that, the server had sent its message of {clock(first - 1)}. "
                   f"I badged out at {clock(second + window[0])} by the badge clock. Some time after that, the server sent its message of {clock(second + 1)}."),
        ("gate", "Gate log, by the gate clock."), ("camera", "Camera log, by the camera clock."),
        ("badge", "Badge log, by the badge clock."), ("server", "Alarm log, by the server clock."),
        ("noise", f"Purchase list. A new camera was ordered for the yard. It will be installed next month and will run {abs(camera) + 2} minutes fast."),
        ("claims", None),
    ]
    r.shuffle(documents)
    # The correction has to name the note that it replaces.
    number = {key: f"D{i}" for i, (key, _) in enumerate(documents, 1)}
    lines = []
    for key, text in documents:
        if key == "new":
            text = f"Second note of the caretaker. {number['old']} is wrong, I had mixed up my own readings. The gate clock runs {drift(gate)}."
        elif key == "claims":
            text = "Statements. " + " ".join(
                f"{who}: \"{a[0].upper() + a[1:]} before {b}.\"" for who, (_, a, b) in zip(speakers, claims))
        elif key in CLOCKS:
            rows = sorted((stamps[e][0], e) for e in stamps if stamps[e][1] == key)
            text += " " + " ".join(f"{clock(t)} {e}." for t, e in rows)
        lines.append(f"{number[key]}. {text}")
    pair = r.choice([(a, b) for a in stamps for b in stamps if stamps[a][1] == "gate" and stamps[b][1] == "camera"
                     and times[a] < times[b]] or [None])
    if pair is None:
        a, b = "the crate was moved", "the barrier closed"
        pair = (a, b) if times[a] < times[b] else (b, a)
    questions = "\n".join(f"q{i}: {a}, before {b}" for i, (_, a, b) in enumerate(asked, 1))
    prompt = f"""A crate disappeared one evening. These documents exist:

{chr(10).join(lines)}

Every clock runs evenly, so its difference from the server clock is the same all evening. All clocks show whole minutes, and every difference is a whole number of minutes. If one event is described as earlier than another one, at least one minute lies between them. The documents are reliable, except for a document that another one corrects and except for the statements of the witnesses, which may be wrong.

1. answers: for each of these claims write "yes" if the documents prove it, "no" if they prove the opposite order, and "unknown" if both orders remain possible.

{questions}

2. gap: how many minutes passed between the moment when {pair[0]} and the moment when {pair[1]}?
3. false: which witnesses made a statement that the documents disprove?
4. unproven: which witnesses made a statement that the documents neither prove nor disprove?
5. badge: by how many minutes can the badge clock differ from the server clock? Give the smallest and the largest possible difference, badge clock minus server clock, as [smallest, largest].""" + ending(
        {"answers": ["yes"] * 5, "gap": 0, "false": ["Name"], "unproven": ["Name"], "badge": [-1, 1]})
    return Item(prompt, {
        "answers": each(kind for kind, _, _ in asked), "gap": value(times[pair[1]] - times[pair[0]]),
        "false": chosen([who for who, (kind, *_) in zip(speakers, claims) if kind == "no"]),
        "unproven": chosen([who for who, (kind, *_) in zip(speakers, claims) if kind == "unknown"]),
        "badge": value([window[0], window[-1]]),
    })

