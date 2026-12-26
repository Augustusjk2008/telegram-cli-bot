"""
CLI 模块测试

直接导入 bot.cli 中的真实函数进行测试
"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

try:
    import tomllib
except ImportError:  # Python 3.10
    import tomli as tomllib

from bot import config
from bot.cli import (
    AntigravityJsonStreamParser,
    ClaudeJsonStreamParser,
    CodexJsonStreamParser,
    DeepSeekJsonStreamParser,
    build_cli_command,
    parse_antigravity_json_output,
    parse_antigravity_model_options,
    parse_antigravity_statusline_json,
    parse_claude_stream_json_output,
    parse_codex_json_line,
)
from bot.cli_params import (
    CliParamsConfig,
    clamp_unsafe_cli_params,
    coerce_param_value,
    get_cli_model_options,
    get_cli_output_limits,
    get_default_params,
    normalize_codex_project_path,
)
from bot.web.native_history_adapter import (
    consume_stream_trace_chunk,
    create_stream_trace_state,
    load_native_transcript,
)
from bot.web import native_history_builder
from bot.web.native_history_builder import resolve_native_traces_for_turns


ANTIGRAVITY_FIXTURE_DIR = Path(__file__).parent / "fixtures" / "antigravity"


@pytest.mark.parametrize(
    ("parser_type", "event"),
    [
        (CodexJsonStreamParser, {"type": "thread.started", "thread_id": "thread-1"}),
        (ClaudeJsonStreamParser, {"type": "system", "subtype": "init", "session_id": "session-1"}),
        (AntigravityJsonStreamParser, {
            "event": "step_update",
            "step_update": {"step_type": "agent_response", "text_delta": "hello"},
        }),
        (DeepSeekJsonStreamParser, {"type": "session", "sessionId": "session-1"}),
    ],
)
def test_stream_parser_preparsed_event_matches_line_path(parser_type, event) -> None:
    line_parser = parser_type(raw_tail_max_bytes=4096, final_text_max_bytes=4096)
    event_parser = parser_type(raw_tail_max_bytes=4096, final_text_max_bytes=4096)
    line = json.dumps(event) + "\n"

    line_parser.consume_line(line)
    event_parser.consume_line(line, parsed_event=event)

    assert event_parser.result() == line_parser.result()


def test_cli_environment_excludes_removed_anthropic_overrides():
    environment = config.build_cli_environment({
        "PATH": "path",
        "ANTHROPIC_API_KEY": "secret",
        "ANTHROPIC_MODEL": "legacy-model",
        "ANTHROPIC_BASE_URL": "https://relay.example/v1",
    })

    assert environment == {"PATH": "path"}


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        (["first-model", "second-model", "none"], "first-model"),
        (["none", "first-model"], None),
        ([], None),
    ],
)
def test_cli_model_defaults_follow_configured_order(monkeypatch, options, expected):
    cli_type = "codex"
    monkeypatch.setattr("bot.config.CLI_MODEL_OPTIONS", options)
    config = CliParamsConfig.from_dict({cli_type: {"yolo": True}})
    assert config.get_param(cli_type, "model") == expected
    assert get_default_params(cli_type)["model"] == expected
    config.set_param(cli_type, "model", "custom-model")
    config.reset_to_default(cli_type)
    assert config.get_param(cli_type, "model") == expected
    config.set_param(cli_type, "model", "custom-model")
    config.reset_to_default()
    assert config.get_param(cli_type, "model") == expected


@pytest.mark.parametrize("model", ["saved-model", None])
def test_cli_model_defaults_preserve_explicit_saved_choice(monkeypatch, model):
    from bot.models import BotProfile

    cli_type = "codex"

    monkeypatch.setattr("bot.config.CLI_MODEL_OPTIONS", ["first-model", "none"])
    profile = BotProfile.from_dict({"alias": "saved", "cli_params": {cli_type: {"model": model}}})
    restored = BotProfile.from_dict(profile.to_dict())
    assert restored.cli_params.get_param(cli_type, "model") == model


def test_cli_model_options_table_keeps_cli_types_independent(monkeypatch):
    table = {
        "codex": ["codex-model"],
        "codex_server": ["server-model"],
        "claude": ["claude-model"],
        "antigravity": ["agy-model"],
        "deepseek": ["dsh-model"],
    }
    monkeypatch.setattr("bot.config.CLI_MODEL_OPTIONS", table)

    assert get_cli_model_options(table, "codex") == ["codex-model", "none"]
    assert get_cli_model_options(table, "codex_server") == ["server-model", "none"]
    assert get_cli_model_options(table, "claude") == ["claude-model", "none"]
    assert get_cli_model_options(table, "antigravity") == ["agy-model", "none"]
    assert get_cli_model_options(table, "deepseek") == ["dsh-model", "none"]
    assert get_default_params("codex")["model"] == "codex-model"
    assert get_default_params("codex_server")["model"] == "server-model"
    assert get_default_params("claude")["model"] == "claude-model"


class TestBuildCliCommand:
    """测试 build_cli_command"""

    def test_codex_resume_keeps_mcp_and_builtin_config_in_one_argument_scope(self, tmp_path):
        workspace = tmp_path / "项目 2.5d"
        workspace.mkdir()
        params_config = CliParamsConfig()
        params_config.codex.update({
            "reasoning_effort": "high",
            "model": "test-model",
            "json_output": True,
            "extra_args": [
                "--sandbox", "workspace-write",
                "-c", 'mcp_servers.tcb-remote.command="python"',
                "-c", 'mcp_servers.tcb-remote.args=["remote.py"]',
                "-c", 'mcp_servers.tcb-cluster.command="cluster"',
            ],
        })
        kwargs = dict(cli_type="codex", resolved_cli="codex", user_text="hello", env={},
                      params_config=params_config, working_dir=str(workspace))
        fresh, _ = build_cli_command(**kwargs)
        resumed, use_stdin = build_cli_command(**kwargs, session_id="saved-thread", resume_session=True)

        trust_arg, = (
            value for option, value in zip(fresh, fresh[1:])
            if option == "-c" and value.startswith("projects=")
        )
        assert tomllib.loads(trust_arg) == {
            "projects": {normalize_codex_project_path(str(workspace)): {"trust_level": "trusted"}},
        }

        # Codex replaces global -c values across subcommand levels instead of
        # merging them. A resumed turn must retain the fresh turn's option scope.
        resume_index = resumed.index("resume")
        assert resumed[:resume_index] == fresh[:-1]
        assert resumed[resume_index + 1:] == ["saved-thread", "-"]
        assert use_stdin

    def test_claude_stdin_marker_follows_trailing_variadic_option(self):
        # Remote workspaces append `--mcp-config <json>`; Claude's variadic option
        # would otherwise read the stdin marker as a config file named "-".
        params_config = CliParamsConfig()
        mcp_json = json.dumps({"mcpServers": {"tcb-remote": {"command": "python"}}})
        params_config.claude["extra_args"] = ["--mcp-config", mcp_json]

        cmd, use_stdin = build_cli_command(
            cli_type="claude",
            resolved_cli="claude",
            user_text="hello",
            env={},
            params_config=params_config,
        )

        assert cmd[-4:] == ["--mcp-config", mcp_json, "--", "-"]
        assert use_stdin

    def test_claude_plan_mode_overrides_native_plan_permission_mode(self):
        params_config = CliParamsConfig()
        params_config.claude["extra_args"] = [
            "--permission-mode",
            "plan",
            "--keep",
            "--permission-mode=plan",
            "--permission-mode",
            "acceptEdits",
        ]

        cmd, _ = build_cli_command(
            cli_type="claude",
            resolved_cli="claude",
            user_text="hello",
            env={},
            params_config=params_config,
            task_mode="plan",
        )

        assert "--keep" in cmd
        plan_arg_pairs = list(zip(cmd, cmd[1:]))
        assert ("--permission-mode", "plan") not in plan_arg_pairs
        assert "--permission-mode=plan" not in cmd
        permission_mode_index = cmd.index("--permission-mode")
        assert cmd[permission_mode_index + 1] == "default"
        assert cmd.count("--permission-mode") == 1

    def test_cli_yolo_flags_require_explicit_config(self):
        env = {}
        params_config = CliParamsConfig()
        params_config.codex["yolo"] = True
        params_config.claude["yolo"] = True

        codex_cmd, _ = build_cli_command(
            cli_type="codex",
            resolved_cli="codex",
            user_text="hello",
            env=env,
            params_config=params_config,
        )
        claude_cmd, _ = build_cli_command(
            cli_type="claude",
            resolved_cli="claude",
            user_text="hello",
            env=env,
            params_config=params_config,
        )

        assert "--dangerously-bypass-approvals-and-sandbox" in codex_cmd
        assert "--dangerously-skip-permissions" in claude_cmd

    def test_clamp_unsafe_cli_params_filters_extra_args(self):
        params_config = CliParamsConfig()
        params_config.codex["extra_args"] = [
            "--safe",
            "--dangerously-bypass-approvals-and-sandbox",
            "--approval-policy",
            "never",
            "--sandbox=danger-full-access",
            "-c",
            "sandbox_mode=\"danger-full-access\"",
        ]
        params_config.claude["extra_args"] = [
            "--keep",
            "--dangerously-skip-permissions",
            "--permission-mode",
            "bypassPermissions",
        ]
        params_config.deepseek["yolo"] = True

        clamped = clamp_unsafe_cli_params(params_config, allow_unsafe_cli=False)
        allowed = clamp_unsafe_cli_params(params_config, allow_unsafe_cli=True)

        assert clamped.codex["extra_args"] == ["--safe"]
        assert clamped.claude["extra_args"] == ["--keep"]
        assert clamped.deepseek["yolo"] is False
        assert allowed.codex["extra_args"] == params_config.codex["extra_args"]
        assert allowed.deepseek["yolo"] is True


class TestParseCodexJsonLine:
    @pytest.mark.parametrize(
        "line",
        [
            '{"type":"item.completed","item":{"type":"assistant_message","text":"最终答复"}}',
            '{"type":"event_msg","payload":{"type":"agent_message","message":"最终答复"}}',
            '{"type":"response_item","item":{"type":"message","role":"assistant","phase":"final","content":[{"type":"output_text","text":"最终答复"}]}}',
        ],
    )
    def test_terminal_events_are_not_replayed_as_delta(self, line: str):
        parsed = parse_codex_json_line(line)

        assert parsed["completed_text"] == "最终答复"
        assert parsed["delta_text"] is None

    @pytest.mark.parametrize(
        "line",
        [
            '{"type":"event_msg","payload":{"type":"agent_message","phase":"commentary","message":"过程说明"}}',
            '{"type":"item.completed","item":{"type":"assistant_message","phase":"commentary","text":"过程说明"}}',
        ],
    )
    def test_commentary_agent_message_remains_a_delta(self, line: str):
        parsed = parse_codex_json_line(line)

        assert parsed["completed_text"] is None
        assert parsed["delta_text"] == "过程说明"


class TestIncrementalCliParsers:
    @pytest.mark.parametrize(
        ("parser_type", "terminal_type", "last_terminal_type", "cache_usage"),
        [
            (CodexJsonStreamParser, "turn.completed", "turn.failed", {
                "cached_input_tokens": 8,
                "cache_write_input_tokens": 2,
            }),
            (ClaudeJsonStreamParser, "result", "result", {
                "cache_read_input_tokens": 8,
                "cache_creation_input_tokens": 4,
                "cache_creation": {"ephemeral_5m_input_tokens": 1, "ephemeral_1h_input_tokens": 3},
            }),
        ],
    )
    def test_terminal_usage_keeps_last_valid_snapshot_only(
        self, parser_type, terminal_type, last_terminal_type, cache_usage,
    ):
        parser = parser_type(raw_tail_max_bytes=96, final_text_max_bytes=1024)
        usage = {"input_tokens": 100, "output_tokens": 20, **cache_usage}
        parser.consume_line(json.dumps({"type": "assistant", "usage": usage}))
        assert parser.result().terminal_usage is None

        parser.consume_line(json.dumps({"type": terminal_type, "usage": usage}))
        first_result = parser.result()
        final_usage = {**usage, "input_tokens": 200, "output_tokens": 0}
        terminal = json.dumps({
            "type": last_terminal_type,
            "usage": {**final_usage, "unrelated": {"large": "x" * 1000}},
            "modelUsage": {"another-model": {"inputTokens": 9000}},
        })
        parser.consume_line(terminal)
        parser.consume_line(terminal)
        for invalid_usage in (
            None, [], {}, {"input_tokens": 7},
            {"input_tokens": True, "output_tokens": 1},
            {"input_tokens": -1, "output_tokens": 1},
            {"input_tokens": "7", "output_tokens": 1},
            {**final_usage, next(iter(cache_usage)): "invalid"},
        ):
            parser.consume_line(json.dumps({"type": terminal_type, "usage": invalid_usage}))
        parser.consume_line('{"type":')
        parser.consume_line('[]')

        assert first_result.terminal_usage == usage
        assert parser.result().terminal_usage == final_usage
        assert len(parser.result().raw_tail.encode("utf-8")) <= 96

    def test_claude_parser_reads_reported_context_windows(self):
        parser = ClaudeJsonStreamParser(raw_tail_max_bytes=1024, final_text_max_bytes=1024)
        parser.consume_line(json.dumps({
            "type": "result",
            "result": "done",
            "usage": {"input_tokens": 1, "output_tokens": 1},
            "modelUsage": {
                "claude-fable-5-2": {"inputTokens": 1, "contextWindow": 1_000_000},
                "claude-haiku-5-5": {"inputTokens": 1, "contextWindow": True},
                "claude-sonnet-5-5": {"inputTokens": 1},
            },
        }))

        assert parser.result().context_windows == {"claude-fable-5-2": 1_000_000}

    def test_claude_parser_sums_reported_cost_across_result_events(self):
        def result(index, since_last, **extra):
            # total_cost_usd 与 modelUsage 含 --resume 恢复的历史费用，不能当作本轮金额。
            return json.dumps({
                "type": "result", "result": "done", "result_index": index, "total_cost_usd": 99.0,
                "usage": {"input_tokens": 1, "output_tokens": 1},
                "modelUsage": {"claude-fable-5-2": {"costUSD": 99.0}},
                "model_usage_since_last_result": since_last, **extra,
            })

        parser = ClaudeJsonStreamParser(raw_tail_max_bytes=1024, final_text_max_bytes=1024)
        assert parser.result().reported_cost is None
        first = result(0, {"claude-fable-5-2": {"costUSD": 1.25}, "claude-haiku-5-5": {"costUSD": 0.5}})
        parser.consume_line(first)
        parser.consume_line(first)
        # 后台任务通知再次唤醒同一进程，产生第二个 result。
        parser.consume_line(result(1, {"claude-fable-5-2": {"costUSD": 0.25}}))

        assert parser.result().reported_cost == {
            "models": ["claude-fable-5-2", "claude-haiku-5-5"], "total": 2.0,
        }

    @pytest.mark.parametrize("since_last", [
        None, [], {"claude-fable-5-2": {}}, {"claude-fable-5-2": {"costUSD": True}},
        {"claude-fable-5-2": {"costUSD": -1}}, {"claude-fable-5-2": {"costUSD": "1"}},
    ])
    def test_claude_parser_drops_reported_cost_when_any_result_lacks_it(self, since_last):
        parser = ClaudeJsonStreamParser(raw_tail_max_bytes=1024, final_text_max_bytes=1024)
        for index, usage in enumerate(({"claude-fable-5-2": {"costUSD": 1.0}}, since_last)):
            # No modelUsage: the cost must be read from the result event on its own.
            parser.consume_line(json.dumps({
                "type": "result", "result_index": index, "total_cost_usd": 1.0,
                "model_usage_since_last_result": usage,
            }))

        assert parser.result().reported_cost is None

    def test_claude_parsers_keep_replies_from_every_background_wake_up(self):
        def assistant(text):
            return json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}})

        def result(index, text):
            return json.dumps({"type": "result", "result": text, "result_index": index})

        lines = [
            assistant("checking the take"),
            assistant("Full report"),
            result(0, "Full report"),
            result(0, "Full report"),
            # 后台任务通知唤醒同一进程，产生只回应通知的后续段落。
            assistant("The watcher only timed out; the report above stands."),
            result(1, "The watcher only timed out; the report above stands."),
            # 进程在下一段落尚未产生 result 时结束（例如被停止）。
            assistant("partial follow-up"),
        ]
        expected = "Full report\n\nThe watcher only timed out; the report above stands.\n\npartial follow-up"

        parser = ClaudeJsonStreamParser(raw_tail_max_bytes=4096, final_text_max_bytes=4096)
        for line in lines:
            parser.consume_line(line)
        assert parser.result().final_text == expected
        assert parse_claude_stream_json_output("\n".join(lines))[0] == expected

    def test_claude_parser_leaves_notices_out_of_the_reason_for_a_failure(self):
        parser = ClaudeJsonStreamParser(raw_tail_max_bytes=1024, final_text_max_bytes=1024)
        parser.consume_line("[claude-code:unknown_model] glm-5.4 is not a known model")
        assert parser.result().error_text is None

        parser.consume_line("warning: from the shell")
        parser.consume_line(json.dumps({"type": "result", "is_error": True, "result": "API Error: 401 invalid token"}))

        assert (parser.result().final_text, parser.result().error_text) == ("API Error: 401 invalid token", None)

    def test_codex_parser_shows_the_error_behind_its_retries_once(self):
        parser = CodexJsonStreamParser(raw_tail_max_bytes=1024, final_text_max_bytes=1024)
        reason = "unexpected status 402 Payment Required: Insufficient Balance"
        for attempt in range(1, 6):
            parser.consume_line(json.dumps({"type": "error", "message": f"Reconnecting... {attempt}/5 ({reason})"}))
        assert parser.result().error_text == f"Reconnecting... 5/5 ({reason})"

        parser.consume_line(json.dumps({"type": "turn.failed", "error": {"message": reason}}))

        assert (parser.result().final_text, parser.result().error_text) == (reason, reason)

    def test_codex_parser_keeps_final_text_and_bounded_raw_tail(self):
        parser = CodexJsonStreamParser(raw_tail_max_bytes=96, final_text_max_bytes=1024)

        for index in range(50):
            parser.consume_line(
                f'{{"type":"item.delta","item":{{"type":"assistant_message","delta":"step-{index}"}}}}\n'
            )
        parser.consume_line('{"type":"thread.started","thread_id":"thread-9"}\n')
        parser.consume_line(
            '{"type":"event_msg","payload":{"type":"agent_message","message":"最终答复"}}\n'
        )

        result = parser.result()

        assert result.final_text == "最终答复"
        assert result.session_id == "thread-9"
        assert len(result.raw_tail.encode("utf-8")) <= 96
        assert result.total_bytes > len(result.raw_tail.encode("utf-8"))

    def test_cli_output_limits_are_configurable_and_clamped(self):
        limits = get_cli_output_limits(
            {
                "TCB_CLI_STDOUT_QUEUE_MAX_CHUNKS": "2",
                "TCB_CLI_MAX_LINE_BYTES": "16",
                "TCB_CLI_MAX_TOTAL_BYTES": "8",
                "TCB_CLI_RAW_TAIL_MAX_BYTES": "0",
                "TCB_CLI_FINAL_TEXT_MAX_BYTES": "32",
            }
        )

        assert limits.queue_max_chunks == 2
        assert limits.max_line_bytes == 16
        assert limits.max_total_bytes == 16
        assert limits.raw_tail_max_bytes == 1
        assert limits.final_text_max_bytes == 32

    def test_cli_output_limits_have_no_default_cumulative_cap(self):
        assert get_cli_output_limits({}).max_total_bytes is None


def test_antigravity_command_uses_prompt_stream_json_and_conversation() -> None:
    params = CliParamsConfig.from_dict({
        "antigravity": {
            "model": "gemini-3.8-flash-medium",
            "effort": "high",
            "agent": "reviewer",
            "sandbox": True,
            "yolo": True,
            "print_timeout": 30,
            "extra_args": ["--log-file", "agy.log"],
        },
    })
    command, use_stdin = build_cli_command(
        cli_type="antigravity",
        resolved_cli="agy.exe",
        user_text="hello world",
        env={},
        params_config=params,
        session_id="conversation-1",
    )

    assert use_stdin is False
    assert command == [
        "agy.exe", "-p", "hello world", "--output-format", "stream-json",
        "--model", "gemini-3.8-flash-medium", "--effort", "medium",
        "--agent", "reviewer", "--sandbox", "--dangerously-skip-permissions",
        "--print-timeout", "30s", "--conversation", "conversation-1",
        "--log-file", "agy.log",
    ]


def test_antigravity_model_options_parse_cli_table() -> None:
    raw = """Fetching available models...
gemini-3.8-flash-high\tGemini 3.8 Flash (High)
gemini-3.8-flash-medium\tGemini 3.8 Flash (Medium)
gemini-3.8-flash-medium\tDuplicate
"""
    assert parse_antigravity_model_options(raw) == [
        "gemini-3.8-flash-high",
        "gemini-3.8-flash-medium",
    ]


def test_antigravity_models_without_effort_support_omit_effort_flag() -> None:
    params = CliParamsConfig.from_dict({
        "antigravity": {
            "model": "claude-sonnet-4-6",
            "effort": "low",
        },
    })
    command, _ = build_cli_command(
        cli_type="antigravity",
        resolved_cli="agy.exe",
        user_text="hello",
        env={},
        params_config=params,
    )
    assert "--effort" not in command


def test_antigravity_parser_reads_nested_stream_events_and_usage() -> None:
    raw = (ANTIGRAVITY_FIXTURE_DIR / "success.jsonl").read_text(encoding="utf-8")
    result = parse_antigravity_json_output(raw)

    assert result.final_text == "OK"
    assert result.session_id == "agy-conv-success"
    assert result.terminal_status == "SUCCESS"
    assert result.terminal_usage == {
        "input_tokens": 11,
        "output_tokens": 2,
        "thinking_tokens": 3,
        "cache_read_tokens": 4,
        "total_tokens": 20,
    }
    assert result.error_text is None


def test_antigravity_statusline_parser_rejects_unavailable_window() -> None:
    payload = json.loads((ANTIGRAVITY_FIXTURE_DIR / "context_unavailable.json").read_text(encoding="utf-8"))

    assert parse_antigravity_statusline_json(payload) is None


def test_antigravity_parser_preserves_structured_error() -> None:
    raw = (ANTIGRAVITY_FIXTURE_DIR / "error.jsonl").read_text(encoding="utf-8")
    result = parse_antigravity_json_output(raw)

    assert result.terminal_status == "ERROR"
    assert result.terminal_error == "invalid model selection"
    assert result.error_text == "invalid model selection"


def test_antigravity_tool_step_maps_to_call_and_result_trace() -> None:
    raw = (ANTIGRAVITY_FIXTURE_DIR / "tool.jsonl").read_text(encoding="utf-8")
    state = create_stream_trace_state("antigravity")
    events = []
    for line in raw.splitlines(keepends=True):
        events.extend(consume_stream_trace_chunk("antigravity", line, state))

    assert [event["kind"] for event in events] == ["tool_call", "tool_result"]
    assert events[0]["tool_name"] == "run_command"
    assert events[0]["call_id"] == "agy-conv-tool:4:run_command"
    assert events[1]["call_id"] == events[0]["call_id"]


def test_antigravity_final_response_deltas_are_not_saved_as_process_trace() -> None:
    state = create_stream_trace_state("antigravity")
    raw = (
        '{"event":"step_update","step_update":{"step_index":1,"state":"ACTIVE","step_type":"agent_response","text_delta":"最终"}}\n'
        '{"event":"step_update","step_update":{"step_index":1,"state":"DONE","step_type":"agent_response","text_delta":"输出"}}\n'
        '{"event":"result","result":{"status":"SUCCESS","response":"最终输出"}}\n'
    )

    events = consume_stream_trace_chunk("antigravity", raw, state)

    assert events == []


def test_antigravity_response_before_tool_remains_intermediate_trace() -> None:
    state = create_stream_trace_state("antigravity")
    raw = (
        '{"event":"step_update","step_update":{"step_index":1,"state":"DONE","step_type":"agent_response","text_delta":"先检查"}}\n'
        '{"event":"step_update","step_update":{"step_index":2,"state":"DONE","step_type":"tool","tool_info":{"name":"run_command","parameters":{"CommandLine":"dir"}}}}\n'
    )

    events = consume_stream_trace_chunk("antigravity", raw, state)

    assert [event["kind"] for event in events] == ["commentary", "tool_call"]
    assert events[0]["summary"] == "先检查"


def test_antigravity_agent_steps_produce_process_trace() -> None:
    state = create_stream_trace_state("antigravity")
    raw = (
        '{"event":"step_update","step_update":{"step_index":1,"state":"DONE","step_type":"agent_response"}}\n'
        '{"event":"step_update","step_update":{"step_index":2,"state":"DONE","step_type":"checkpoint"}}\n'
    )
    events = []
    for line in raw.splitlines(keepends=True):
        events.extend(consume_stream_trace_chunk("antigravity", line, state))

    assert [event["kind"] for event in events] == ["process", "process"]


def test_claude_assistant_text_before_tool_is_commentary_not_tool_description() -> None:
    state = create_stream_trace_state("claude")
    raw = "\n".join([
        json.dumps({
            "type": "assistant",
            "message": {
                "content": [{"type": "text", "text": "我先检查当前目录。"}],
            },
        }),
        json.dumps({
            "type": "assistant",
            "message": {
                "content": [{
                    "type": "tool_use",
                    "id": "toolu_1",
                    "name": "Bash",
                    "input": {
                        "command": "pwd",
                        "description": "Print current working directory",
                    },
                }],
            },
        }),
        json.dumps({
            "type": "user",
            "message": {
                "content": [{
                    "type": "tool_result",
                    "tool_use_id": "toolu_1",
                    "content": "/workspace",
                }],
            },
        }),
        json.dumps({
            "type": "assistant",
            "message": {"content": [{"type": "text", "text": "检查完成。"}]},
        }),
    ]) + "\n"

    events = consume_stream_trace_chunk("claude", raw, state)

    assert [event["kind"] for event in events] == ["commentary", "tool_call", "tool_result"]
    assert events[0]["summary"] == "我先检查当前目录。"
    assert all(event["summary"] != "Print current working directory" for event in events)
    assert events[1]["summary"] == "pwd"
    assert events[2]["summary"] == "/workspace"


def test_claude_transcript_keeps_process_text_out_of_final_answer(tmp_path: Path) -> None:
    transcript_path = tmp_path / "claude.jsonl"
    transcript_path.write_text(
        "\n".join([
            json.dumps({
                "type": "user",
                "message": {"content": [{"type": "text", "text": "检查目录"}]},
            }),
            json.dumps({
                "type": "assistant",
                "message": {
                    "content": [{"type": "text", "text": "我先检查当前目录。"}],
                },
            }),
            json.dumps({
                "type": "assistant",
                "message": {
                    "content": [{
                        "type": "tool_use",
                        "id": "toolu_1",
                        "name": "Bash",
                        "input": {
                            "command": "pwd",
                            "description": "Print current working directory",
                        },
                    }],
                },
            }),
            json.dumps({
                "type": "user",
                "message": {
                    "content": [{
                        "type": "tool_result",
                        "tool_use_id": "toolu_1",
                        "content": "/workspace",
                    }],
                },
            }),
            json.dumps({
                "type": "assistant",
                "message": {"content": [{"type": "text", "text": "检查完成。"}]},
            }),
        ]) + "\n",
        encoding="utf-8",
    )

    messages = load_native_transcript("claude", transcript_path, session_id="session-1", include_trace=True)

    assert len(messages) == 1
    assert messages[0]["content"] == "检查完成。"
    trace = messages[0]["meta"]["trace"]
    assert [event["kind"] for event in trace] == ["commentary", "tool_call", "tool_result"]
    assert trace[0]["summary"] == "我先检查当前目录。"
    assert all(event["summary"] != "Print current working directory" for event in trace)


def test_claude_transcript_splits_turns_on_string_prompts_only(tmp_path: Path) -> None:
    def tool_round(call_id: str) -> list[dict]:
        return [
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": call_id, "name": "Read", "input": {}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": call_id, "content": "ok"}]}},
        ]

    lines = [
        {"type": "user", "promptSource": "sdk", "message": {"content": "first prompt"}},
        *tool_round("toolu_1"),
        {"type": "user", "isMeta": True, "message": {"content": "[Image: original 10x10]"}},
        {"type": "user", "isCompactSummary": True, "message": {"content": "This session is being continued"}},
        {"type": "user", "promptSource": "system", "message": {"content": "background task finished"}},
        {"type": "user", "message": {"content": "<task-notification>\n<task-id>t1</task-id>"}},
        *tool_round("toolu_2"),
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "first answer"}]}},
        {"type": "user", "promptSource": "sdk", "message": {"content": "second prompt\n"}},
        *tool_round("toolu_3"),
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "second answer"}]}},
    ]
    transcript_path = tmp_path / "claude.jsonl"
    transcript_path.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")

    turns = load_native_transcript("claude", transcript_path, session_id="session-1", include_trace=True)

    assert [(turn["user_text"], turn["content"], turn["meta"]["tool_call_count"]) for turn in turns] == [
        ("first prompt", "first answer", 2),
        ("second prompt", "second answer", 1),
    ]


def test_resolve_native_traces_for_turns_loads_one_transcript(tmp_path, monkeypatch) -> None:
    transcript_path = tmp_path / "rollout.jsonl"
    transcript_path.write_text(
        "\n".join(
            json.dumps(item)
            for item in (
                {"type": "turn_context", "payload": {"content": "first prompt"}},
                {
                    "type": "response_item",
                    "item": {
                        "type": "message",
                        "role": "assistant",
                        "phase": "final",
                        "content": [{"type": "output_text", "text": "first answer"}],
                    },
                },
                {"type": "turn_context", "payload": {"content": "second prompt"}},
                {
                    "type": "response_item",
                    "item": {
                        "type": "message",
                        "role": "assistant",
                        "phase": "final",
                        "content": [{"type": "output_text", "text": "second answer"}],
                    },
                },
            )
        )
        + "\n",
        encoding="utf-8",
    )
    reference = SimpleNamespace(path=transcript_path, session_id="session-1")
    load_calls = 0
    original_loader = native_history_builder.load_native_transcript

    def counted_loader(*args, **kwargs):
        nonlocal load_calls
        load_calls += 1
        return original_loader(*args, **kwargs)

    monkeypatch.setattr(native_history_builder, "_locate_native_transcript", lambda *_args, **_kwargs: reference)
    monkeypatch.setattr(native_history_builder, "load_native_transcript", counted_loader)

    resolved = resolve_native_traces_for_turns(
        "codex",
        "session-1",
        [
            {"turn_id": "turn-1", "user_text": "first prompt", "assistant_text": "first answer"},
            {"turn_id": "turn-2", "user_text": "second prompt", "assistant_text": "second answer"},
        ],
    )

    assert load_calls == 1
    assert set(resolved) == {"turn-1", "turn-2"}
    assert resolved["turn-1"]["content"] == "first answer"
    assert resolved["turn-2"]["content"] == "second answer"


def test_claude_effort_accepts_xhigh_and_passes_it_to_cli() -> None:
    assert coerce_param_value("claude", "effort", "xhigh") == "xhigh"
    # The listed efforts are suggestions: any plain name is accepted, and empty clears the choice.
    assert coerce_param_value("claude", "effort", " extra ") == "extra"
    assert coerce_param_value("claude", "effort", "") is None

    params = CliParamsConfig.from_dict({"claude": {"effort": "xhigh"}})
    command, _ = build_cli_command(
        cli_type="claude",
        resolved_cli="claude",
        user_text="hello",
        env={},
        params_config=params,
    )
    assert command[command.index("--effort") + 1] == "xhigh"


@pytest.mark.parametrize("cli_type,key", [("codex", "reasoning_effort"), ("claude", "effort"), ("antigravity", "effort")])
def test_custom_reasoning_effort_must_stay_a_plain_word(cli_type: str, key: str) -> None:
    assert coerce_param_value(cli_type, key, "ultra-2.5") == "ultra-2.5"
    # Codex embeds the value in a quoted `-c` argument, so quotes and spaces never get through.
    for unsafe in ('high"', "high low", '"; x="', "-high", "a" * 65):
        with pytest.raises(ValueError):
            coerce_param_value(cli_type, key, unsafe)


def test_cleared_reasoning_effort_adds_no_cli_flag() -> None:
    params = CliParamsConfig.from_dict({"codex": {"reasoning_effort": None}})
    command, _ = build_cli_command(
        cli_type="codex",
        resolved_cli="codex",
        user_text="hello",
        env={},
        params_config=params,
    )
    assert not any("model_reasoning_effort" in str(part) for part in command)
