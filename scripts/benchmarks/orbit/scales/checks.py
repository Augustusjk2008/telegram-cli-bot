"""Plays the cases with the program of an answer. It runs inside a container, and the program in a process of its own.

A check returns the truck of every parcel. What that is worth is decided by the host.
"""

import json
import signal
import subprocess
import sys
import tempfile

CASES = {}  # Filled in by the generator.
SECONDS = 10

PLAYER = """
import json, resource, sys, types
resource.setrlimit(resource.RLIMIT_CPU, (%d, %d))
talk, sys.stdout = sys.stdout, sys.stderr
case = json.loads(sys.stdin.readline())
def weigh(left, right):
    print(json.dumps([[int(i) for i in left], [int(i) for i in right]]), file=talk, flush=True)
    return json.loads(sys.stdin.readline())
answer = sys.modules["answer"] = types.ModuleType("answer")
exec(compile(open(sys.argv[1], encoding="utf-8").read(), "answer.py", "exec"), answer.__dict__)
trucks = answer.solve(case["n"], case["shares"], case["limit"], weigh)
print(json.dumps({"trucks": [int(t) for t in trucks]}), file=talk, flush=True)
""" % (SECONDS, SECONDS + 1)


def play(weights, shares, limit):
    # Whatever the program prints lands in the file with its errors.
    printed = tempfile.TemporaryFile("w+", errors="replace")
    player = subprocess.Popen([sys.executable, "-I", "-c", PLAYER, PROJECT + "/answer.py"],  # noqa: F821
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=printed, text=True)
    with printed, player:
        try:
            print(json.dumps({"n": len(weights), "shares": shares, "limit": limit}), file=player.stdin, flush=True)
            for line in player.stdout:
                said = json.loads(line)
                if isinstance(said, dict):
                    return said["trucks"]
                left, right = said
                if not left or not right or len({*left, *right}) < len(left) + len(right) or not all(
                        0 <= i < len(weights) for i in (*left, *right)):
                    raise ValueError("a weighing needs two groups of different parcels")
                if limit == 0:
                    raise ValueError("too many weighings")
                limit -= 1
                more = sum(weights[i] for i in left) - sum(weights[i] for i in right)
                print((more > 0) - (more < 0), file=player.stdin, flush=True)
            if player.wait() == -signal.SIGXCPU:
                raise ValueError(f"more than {SECONDS} seconds of computing time")
            printed.seek(0)
            raise ValueError((printed.read().strip().splitlines() or ["the program ended without a result"])[-1])
        finally:
            player.kill()


globals().update({name: lambda case=case: play(*case) for name, case in CASES.items()})
