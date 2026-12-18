"""Local CLI stand-ins for named chat execution tests. The launcher supplies its identity."""

import json
import os
from pathlib import Path
import sys
import time


def emit(**event):
    print(json.dumps(event), flush=True)


def main():
    cli, *args = sys.argv[1:]
    if cli == "antigravity":
        prompt = args[args.index("-p") + 1]
    else:
        prompt = sys.stdin.read().split("\n\nHost completion protocol:", 1)[0].strip()
    # A Codex exec thread's first turn starts with the host's note on unanswerable questions.
    if prompt.startswith("<tcb_codex_exec>"):
        prompt = prompt.split("</tcb_codex_exec>", 1)[1].strip()
    # A cluster turn prefixes the host's delegation instructions.
    cluster_prompt = prompt.startswith("<tcb_cluster_mode>")
    if cluster_prompt:
        prompt = prompt.split("</tcb_cluster_mode>", 1)[1].strip()
    assert prompt and all(c.isalnum() or c in "- " for c in prompt), repr(prompt)
    record = {
        "cli": cli, "args": args, "cluster_prompt": cluster_prompt,
        "tier_editor": bool(os.environ.get("TCB_CLUSTER_TIER_EDITOR")),
    }
    if cli == "antigravity":
        record["telemetry"] = os.environ["TCB_ANTIGRAVITY_STATUSLINE_PATH"]
    Path(f"{prompt}.json").write_text(json.dumps(record), encoding="utf-8")
    if prompt.startswith("hold-"):
        Path(f"{prompt}.started").touch()
        deadline = time.monotonic() + 20
        while not Path(f"{prompt}.finish").exists():
            assert time.monotonic() < deadline, prompt
            time.sleep(0.02)

    if cli == "codex":
        assert args[0] == "exec" and "--json" in args
        thread = args[args.index("resume") + 1] if "resume" in args else f"native-{prompt}"
        emit(type="thread.started", thread_id=thread)
        emit(type="item.completed", item={"type": "assistant_message", "text": prompt})
        emit(type="turn.completed")
    elif cli == "claude":
        assert args[0] == "-p" and args[args.index("--output-format") + 1] == "stream-json"
        flag = "-r" if "-r" in args else "--session-id"
        thread = args[args.index(flag) + 1]
        emit(type="system", subtype="init", session_id=thread)
        if prompt.startswith("denied-"):
            # Claude Code announces a refused tool call before the tool result that reports it.
            denial = "ls in '/etc' was blocked."
            emit(type="assistant", session_id=thread, message={"role": "assistant", "content": [
                {"type": "tool_use", "id": "toolu_denied", "name": "Bash", "input": {"command": "ls /etc"}},
            ]})
            emit(type="system", subtype="permission_denied", tool_name="Bash", tool_use_id="toolu_denied",
                 message=denial, session_id=thread)
            emit(type="user", session_id=thread, message={"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "toolu_denied", "content": denial, "is_error": True},
            ]})
        emit(type="result", subtype="success", result=prompt, session_id=thread,
             model_usage_since_last_result={"test-claude": {"costUSD": 0.25}})
    elif cli == "antigravity":
        native = f"agy-{prompt}"
        remaining = int(prompt.split("-")[-1])
        payload = {"conversation_id": native, "context_window": {
            "context_window_size": 1000, "remaining_percentage": remaining,
            "used_percentage": 100 - remaining,
        }}
        path = Path(record["telemetry"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload) + "\n", encoding="utf-8")
        emit(event="init", conversation_id=native, init={})
        emit(event="result", result={"conversation_id": native, "status": "SUCCESS", "response": prompt})
    else:
        raise AssertionError(cli)


if __name__ == "__main__":
    main()
