"""Local fake CLIs for adapter tests. They print prepared events and never reach a model."""

from __future__ import annotations

import json
import stat
from pathlib import Path


def _script(path: Path, body: str) -> Path:
    path.write_text("#!/usr/bin/env python3\nimport json, sys, time\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def write_fake_cli(directory: Path, kind: str, *, events: list[dict], sleep: float = 0) -> Path:
    return _script(directory / f"fake-{kind}.py", f"""
for event in json.loads({json.dumps(events)!r}):
    print(json.dumps(event), flush=True)
time.sleep({float(sleep)!r})
""")


ACP = '''
def option(name, value, *others):
    return {"id": name, "currentValue": value, "options": [{"name": v, "value": v} for v in (value, *others)]}

options = [option("model", '["other","small"]', '["official","demo"]'), option("reasoning_effort", "low", "high")]
log = open(__file__ + ".log", "a")

def update(**fields):
    print(json.dumps({"jsonrpc": "2.0", "method": "session/update", "params": {"update": fields}}), flush=True)

for raw in sys.stdin:
    message = json.loads(raw)
    log.write(raw)
    log.flush()
    method, reply = message.get("method"), {"result": {}}
    if method == "initialize":
        reply = {"result": {"agentCapabilities": {"promptCapabilities": {"image": CONFIG["image"]}}}}
    elif method == "session/new":
        reply = {"result": {"sessionId": "acp-session", "configOptions": options}}
    elif method == "session/set_config_option":
        for item in options:
            if item["id"] == message["params"]["configId"]:
                item["currentValue"] = message["params"]["value"]
        reply = {"result": {"configOptions": options}}
    elif method == "session/prompt":
        if CONFIG["permission"]:
            print(json.dumps({"jsonrpc": "2.0", "id": 900, "method": "session/request_permission",
                              "params": {"options": CONFIG["permission"]}}), flush=True)
            log.write(sys.stdin.readline())
            log.flush()
        update(sessionUpdate="agent_message_chunk", messageId="m1", content={"type": "text", "text": "Looking."})
        time.sleep(CONFIG["sleep"])
        update(sessionUpdate="agent_message_chunk", messageId="m2", content={"type": "text", "text": "ANSWER: 1"})
        reply = {"error": {"code": -32603, "message": CONFIG["error"]}} if CONFIG["error"] else {
            "result": {"stopReason": CONFIG["stop"]}}
    elif method is None:
        continue
    print(json.dumps({"jsonrpc": "2.0", "id": message["id"], **reply}), flush=True)
'''


def write_fake_acp_cli(directory: Path, *, image=True, stop="end_turn", error="", permission=(), sleep: float = 0) -> Path:
    config = {"image": image, "stop": stop, "error": error, "permission": list(permission), "sleep": sleep}
    return _script(directory / "fake-dsh-acp.py", f"CONFIG = {config!r}\n{ACP}")


def acp_log(cli: Path) -> list[dict]:
    """What the client sent, in order."""
    return [json.loads(line) for line in Path(f"{cli}.log").read_text(encoding="utf-8").splitlines()]


CHECKED = '''
arguments = sys.argv[1:]
log = open(__file__ + ".log", "a")

def note(entry):
    log.write(json.dumps(entry) + "\\n")
    log.flush()

if "--version" in arguments:
    note("version")
    print("cli " + CONFIG["version"])
elif "--help" in arguments:
    note("help")
    print(CONFIG["help"])
    sys.exit(2 if CONFIG["rejects"] in arguments else 0)
elif "app-server" in arguments:
    for raw in sys.stdin:
        message = json.loads(raw)
        note(message["method"])
        result = {"initialize": {"userAgent": "orbit/0.179.0 (test)"}, "account/read": {"account": CONFIG["account"]},
                  "model/list": {"data": CONFIG["models"]}}.get(message["method"], {})
        if "id" in message:
            print(json.dumps({"id": message["id"], "result": result}), flush=True)
else:
    note("prompt")
    for event in CONFIG["events"]:
        print(json.dumps(event), flush=True)
    sys.exit(0 if CONFIG["events"] else 9)
'''


def write_checked_cli(directory: Path, kind: str, *, models=(), account=None, help_text="", rejects="",
                      events=(), version="1.2.3") -> Path:
    """Answers what a preflight asks, and notes everything it was asked. ``events`` answer a prompt."""
    config = {"models": list(models), "account": account, "help": help_text, "rejects": rejects, "events": list(events),
              "version": version}
    return _script(directory / f"checked-{kind}.py", f"CONFIG = {config!r}\n{CHECKED}")
