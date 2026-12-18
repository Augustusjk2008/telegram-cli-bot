from bot.models import UserSession
from bot.web.api_service import _apply_codex_exec_prompt


def _injected(session: UserSession, text: str = "hello") -> bool:
    prompt = _apply_codex_exec_prompt(session, text)
    assert prompt.endswith(text)
    return "request_user_input_async" in prompt


def test_codex_exec_prompt_is_sent_once_per_thread() -> None:
    session = UserSession(bot_id=1, bot_alias="main", user_id=1001, working_dir="/workspace")

    # A new thread gets it on its first turn; Codex then assigns the thread ID.
    assert _injected(session)
    session.codex_session_id = "thread-1"
    assert not _injected(session)

    # A thread this process has not prompted (another conversation, or after a restart).
    session.codex_session_id = "thread-2"
    assert _injected(session)
    assert not _injected(session)

    session.codex_session_id = None
    assert _injected(session)


def test_codex_exec_prompt_leaves_subcommands_alone() -> None:
    session = UserSession(bot_id=1, bot_alias="main", user_id=1001, working_dir="/workspace")

    assert _apply_codex_exec_prompt(session, "/status") == "/status"
    assert _injected(session, "/status please")
