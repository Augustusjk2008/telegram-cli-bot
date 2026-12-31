"""Check every corrected grader with independent reference and mutant submissions."""

from __future__ import annotations

import json
import re

from bot.benchmarks.bank import QuestionBank
from bot.benchmarks.contracts import GradingMaterial
from bot.benchmarks.graders import grade, grade_worker_results
from bot.benchmarks.graders.fields import model_answer

from .reference_mesh import reference_obj
from .reference_programs import expression_outputs, ledger_outputs


def _examples(material: GradingMaterial):
    kind = material.question.grader.kind
    if kind == "solid":
        part = json.loads(material.reference)
        return grade, reference_obj(part), reference_obj({**part, "rot": 90 - part["rot"]})
    if kind in ("exprlang", "ledger"):
        arguments = [arg for arg, _ in json.loads(material.parameters)]
        if kind == "exprlang":
            oracle = expression_outputs
            mutant = material.prompt.replace("right-associative", "left-associative")
        else:
            oracle = ledger_outputs
            mutant = re.sub(r"n\*\d+/1000", "n*0/1000", material.prompt)
        good = json.dumps(oracle(material.prompt, arguments)).encode()
        bad = json.dumps(oracle(mutant, arguments)).encode()
        return grade_worker_results, good, bad

    if kind == "fields":
        good = model_answer(material.reference)
        answer = json.loads(good.removeprefix("ANSWER: "))
        answer[next(iter(answer))] = "wrong"
        return grade, good, "ANSWER: " + json.dumps(answer)

    if kind == "project":
        checks = json.loads(material.reference)["checks"]
        good = {check["id"]: {"value": check["expected"]} for check in checks}
        first = next(check["id"] for check in checks if check["broken"])
        return grade_worker_results, json.dumps(good).encode(), json.dumps({**good, first: {"error": "wrong"}}).encode()

    if kind == "scales":
        spec = json.loads(material.reference)
        good, bad = {}, {}
        for check, case in zip(spec["checks"], spec["cases"], strict=True):
            # The largest one always goes where most is missing. Everything on one truck is a loading as well.
            load, trucks = [0.0] * len(case["shares"]), {}
            for i in sorted(range(len(case["weights"])), key=lambda i: -case["weights"][i]):
                trucks[i] = min(range(len(load)), key=lambda t: load[t] - sum(case["weights"]) * case["shares"][t] / sum(case["shares"]))
                load[trucks[i]] += case["weights"][i]
            good[check["id"]] = {"value": [trucks[i] for i in range(len(trucks))]}
            bad[check["id"]] = {"value": [0] * len(trucks)}
        return grade_worker_results, json.dumps(good).encode(), json.dumps(bad).encode()

    if kind in ("part", "cubes", "outlines", "pieces", "chain", "turn", "facts", "diagnostics", "kiln", "census", "crossword"):
        good = model_answer(material.reference)
        answer = json.loads(good.removeprefix("ANSWER: "))
        if kind == "chain":
            # Back onto the cube before.
            answer["steps"] = answer["steps"][:-1] + dict(zip("RLBFUD", "LRFBDU"))[answer["steps"][-2]]
        elif kind == "turn":
            answer["z"] += 90
        elif kind == "facts":
            answer |= {name: None for name in list(answer)[:len(answer) // 2]}
        elif kind == "diagnostics":
            answer["faulty"].pop()
        elif kind == "kiln":
            answer["cost"] += 1
        elif kind == "crossword":
            # The first letter of the grid is another one.
            answer["grid"] = json.loads(re.sub(r'[a-z]', lambda c: "x" if c[0] != "x" else "y", json.dumps(answer["grid"]), count=1))
        else:
            next(iter(answer.values())).pop()
        return grade, good, "ANSWER: " + json.dumps(answer)

    good = material.reference.decode()
    if kind == "lines":
        bad = good.replace(",", "", 1)
    elif kind == "relevance":
        obj = json.loads(good)
        obj["ids"].reverse()
        bad = json.dumps(obj)
    else:
        values = good.removeprefix("ANSWER: ").split(",")
        if kind == "tangle":
            values[0], values[1] = values[1], values[0]
        elif kind == "dials":
            values[0] = "0"
        else:
            values[0] = str(int(values[0]) + 1)
        bad = "ANSWER: " + ",".join(values)
    return grade, good, bad


def verify_graders() -> dict[str, int]:
    bank = QuestionBank()
    bank.verify()
    counts = {}
    verified = set()
    for suite in bank.suite_ids:
        questions = bank.suite(suite)
        for question in questions:
            # Many suites share their questions.
            if question.instance_digest in verified:
                continue
            verified.add(question.instance_digest)
            material = bank.grading(question)
            if question.grading_mode == "manual":
                if [grade(material, page).status for page in (b"<svg/>", b"")] != ["submitted", "format_error"]:
                    raise ValueError(f"{suite}/{question.question_id}: a page is not taken as it should be")
                continue
            check, good, bad = _examples(material)
            accepted, rejected = check(material, good), check(material, bad)
            if (not accepted.passed or rejected.status not in ("incorrect", "partial")
                    or accepted != check(material, good) or rejected != check(material, bad)):
                raise ValueError(f"{suite}/{question.question_id}: {accepted} / {rejected}")
        counts[suite] = len(questions)
    return counts


if __name__ == "__main__":
    for name, count in verify_graders().items():
        print(f"{name}  {count} reference and mutant pairs verified")
