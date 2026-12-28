"""Deterministic local fake CLI producers for adapter tests."""

from __future__ import annotations

import json
import stat
from pathlib import Path


def write_fake_cli(directory: Path, kind: str, *, events: list[dict], sleep: float = 0) -> Path:
    path = directory / f"fake-{kind}.py"
    payload = json.dumps(events, ensure_ascii=False)
    path.write_text(
        "#!/usr/bin/env python3\n"
        "import json,sys,time\n"
        f"events = json.loads({payload!r})\n"
        f"time.sleep({float(sleep)!r})\n"
        "for event in events:\n"
        " print(json.dumps(event, ensure_ascii=False), flush=True)\n",
        encoding="utf-8",
    )
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def write_fake_acp_cli(directory: Path, *, answer: str = "ANSWER: 1", sleep: float = 0) -> Path:
    path = directory / "fake-dsh-acp.py"
    script = f"""
import json, sys, time
time.sleep({float(sleep)!r})
for raw in sys.stdin:
    message = json.loads(raw)
    method = message.get("method")
    if method == "initialize":
        response = {{"jsonrpc": "2.0", "id": message["id"], "result": {{}}}}
    elif method == "session/new":
        response = {{
            "jsonrpc": "2.0", "id": message["id"], "result": {{
                "sessionId": "acp-session",
                "configOptions": [
                    {{"id": "model", "currentValue": "[\\\"official\\\",\\\"demo\\\"]",
                      "options": [{{"name": "official/demo", "value": "[\\\"official\\\",\\\"demo\\\"]"}}]}},
                    {{"id": "reasoning_effort", "currentValue": "high",
                      "options": [{{"name": "high", "value": "high"}}]}}
                ]
            }}
        }}
    elif method == "session/set_config_option":
        response = {{"jsonrpc": "2.0", "id": message["id"], "result": {{}}}}
    elif method == "session/prompt":
        print(json.dumps({{
            "jsonrpc": "2.0", "method": "session/update",
            "params": {{
                "sessionId": "acp-session",
                "update": {{
                    "sessionUpdate": "agent_message_chunk", "messageId": "m1",
                    "content": {{"type": "text", "text": {answer!r}}}
                }}
            }}
        }}), flush=True)
        response = {{"jsonrpc": "2.0", "id": message["id"], "result": {{}}}}
    elif method == "session/close":
        response = {{"jsonrpc": "2.0", "id": message["id"], "result": {{}}}}
    else:
        continue
    print(json.dumps(response), flush=True)
    if method == "session/close":
        break
"""
    path.write_text("#!/usr/bin/env python3\n" + script, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path
