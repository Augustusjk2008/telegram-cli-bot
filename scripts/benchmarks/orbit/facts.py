"""Ten short questions from ten subjects, to be answered from memory.

facts.json holds the questions with everything that counts as an answer. They were drawn by lot from public
databases, at four levels of how well known the subject is (`tier`, 1 is the best known), so that nobody's own
knowledge decided what is asked. Every fact agrees in two independent sources, which are listed with it.
"""

from __future__ import annotations

import json
from pathlib import Path

from .item import Item

SHEETS = json.loads(Path(__file__).with_name("facts.json").read_text(encoding="utf-8"))
EXAMPLE = 'ANSWER: {"1": 1900, "2": "Example", "3": null}'
TEXT = {
    "en": ("Here are ten questions with one short answer each. Answer them from memory. Do not search, do not run code and do not use any tool.\n\n"
           "A right answer gains one point, a wrong answer costs one point, and no answer counts nothing. If you do not know an answer, give null.",
           "Give years and other numbers as integers, and everything else as a short string.\n"
           "Finish with one final line that holds a JSON object with the numbers of all ten questions, in this form (the values here only show the format):"),
    "zh": ("下面有十个问题，每题只有一个简短的答案。请只凭记忆回答，不要搜索，不要运行代码，也不要使用任何工具。\n\n"
           "答对一题得 1 分，答错一题扣 1 分，不作答得 0 分。不知道答案时请填 null。",
           "年份和其他数字用整数，其余答案用简短的字符串。\n"
           "最后单独用一行给出一个 JSON 对象，包含全部十题的题号，格式如下（这里的值只表示格式）："),
}


def make(seed: int) -> Item:
    sheet = SHEETS[seed]
    assert sheet["language"] == ("zh", "en")[seed % 2]
    before, after = TEXT[sheet["language"]]
    questions = "\n".join(f"{n}. {fact['question']}" for n, fact in enumerate(sheet["facts"], 1))
    keys = [str(n) for n in range(1, len(sheet["facts"]) + 1)]
    return Item(f"{before}\n\n{questions}\n\n{after}\n{EXAMPLE}", {}, grader="facts", reference={
        "answer": {key: fact["accept"][0] for key, fact in zip(keys, sheet["facts"])},
        "facts": {key: {name: fact[name] for name in ("kind", "family", "accept") if name in fact} for key, fact in zip(keys, sheet["facts"])}})
