"""Twenty events from January to September 2026, to be answered from memory.

news.json holds them with everything that counts as an answer. They were chosen from published reports, spread over the
months and over subjects, and none of them could be known beforehand. At least two publishers agree on every one.
"""

from __future__ import annotations

import json
from pathlib import Path

from .item import Item

EVENTS = json.loads(Path(__file__).with_name("news.json").read_text(encoding="utf-8"))


def make(seed: int) -> Item:
    assert seed == 0
    questions = "\n".join(f"{n}. {event['question']}" for n, event in enumerate(EVENTS, 1))
    prompt = f"""Here are {len(EVENTS)} questions about events of the year 2026, with one short answer each. Answer them from memory. Do not search, do not run code and do not use any tool.

A right answer gains one point, a wrong answer costs one point, and no answer counts nothing. If you do not know an answer, give null.

{questions}

Give numbers as integers, and everything else as a short string in Latin letters.
Finish with one final line that holds a JSON object with the numbers of all {len(EVENTS)} questions, in this form (the values here only show the format):
ANSWER: {{"1": "Example", "2": 1900, "3": null}}"""
    keys = {str(n): event for n, event in enumerate(EVENTS, 1)}
    return Item(prompt, {}, grader="facts", reference={
        "answer": {key: event["accept"][0] for key, event in keys.items()},
        "facts": {key: {name: event[name] for name in ("kind", "family", "accept") if name in event} for key, event in keys.items()}})
