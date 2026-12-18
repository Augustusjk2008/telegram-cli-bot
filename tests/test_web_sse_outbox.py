"""The chat SSE writer never makes the turn wait for a slow or dead viewer."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from aiohttp import web
from aiohttp.streams import StreamReader
from aiohttp.test_utils import make_mocked_request

from bot.manager import MultiBotManager
from bot.models import BotProfile
from bot.web import server as server_module
from bot.web.api_common import AuthContext
from bot.web.auth_store import CAP_CHAT_SEND
from bot.web.server import WebApiServer, _SseOutbox, _sse_status_coalesce_key


class FakeTransport:
    def __init__(self) -> None:
        self.aborted = asyncio.Event()

    def abort(self) -> None:
        self.aborted.set()

    def close(self) -> None:
        self.aborted.set()

    def is_closing(self) -> bool:
        return self.aborted.is_set()

    def get_extra_info(self, _name, default=None):
        return default


class FakeSocket:
    """Records frames; ``gate`` holds every write after ``: ready`` until it is set."""

    def __init__(self, transport: FakeTransport, *, block_after_ready: bool = False) -> None:
        self.transport = transport
        self.frames: list[bytes] = []
        self.gate = asyncio.Event()
        if not block_after_ready:
            self.gate.set()
        self.write_started = asyncio.Event()
        self.eof = False

    async def write(self, chunk: bytes) -> None:
        if chunk != b": ready\n\n":
            self.write_started.set()
            gate = asyncio.create_task(self.gate.wait())
            aborted = asyncio.create_task(self.transport.aborted.wait())
            await asyncio.wait({gate, aborted}, return_when=asyncio.FIRST_COMPLETED)
            gate.cancel()
            aborted.cancel()
            if self.transport.aborted.is_set():
                raise ConnectionResetError("aborted")
        self.frames.append(chunk)

    async def write_eof(self, _data: bytes = b"") -> None:
        self.eof = True

    @property
    def body(self) -> bytes:
        return b"".join(self.frames)


def sse_events(body: bytes) -> list[dict]:
    events = []
    for block in body.decode("utf-8").split("\n\n"):
        data = [line[5:].strip() for line in block.split("\n") if line.startswith("data:")]
        if data:
            events.append(json.loads("\n".join(data)))
    return events


@pytest.fixture
def harness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    storage = tmp_path / "managed_bots.json"
    storage.write_text(json.dumps({"bots": []}), encoding="utf-8")
    manager = MultiBotManager(BotProfile(alias="main", cli_type="codex", cli_path="codex", working_dir=str(tmp_path)), str(storage))
    server = WebApiServer(manager, host="127.0.0.1", port=8765, tunnel_service=Mock(should_autostart=lambda: False))

    async def chat_send(_request, _capability):
        return AuthContext(user_id=123, token_used=True, capabilities={CAP_CHAT_SEND})

    notify = Mock()
    monkeypatch.setattr(server, "_with_capability", chat_send)
    monkeypatch.setattr(server, "_schedule_chat_terminal_event", notify)

    async def prepare(_response, _request):
        return None

    monkeypatch.setattr(web.StreamResponse, "prepare", prepare)

    def start(events, *, block_after_ready: bool = False, body: dict | None = None):
        transport = FakeTransport()
        socket = FakeSocket(transport, block_after_ready=block_after_ready)

        async def write(_response, chunk: bytes) -> None:
            await socket.write(chunk)

        async def write_eof(_response, data: bytes = b"") -> None:
            await socket.write_eof(data)

        monkeypatch.setattr(web.StreamResponse, "write", write)
        monkeypatch.setattr(web.StreamResponse, "write_eof", write_eof)
        monkeypatch.setattr(server_module, "stream_chat", lambda *_args, **_kwargs: events())
        encoded = json.dumps(body or {"message": "hello"}).encode()
        payload = StreamReader(Mock(), limit=65536)
        payload.feed_data(encoded)
        payload.feed_eof()
        request = make_mocked_request(
            "POST", "/api/bots/main/chat/stream",
            headers={"Content-Type": "application/json", "Content-Length": str(len(encoded))},
            match_info={"alias": "main"}, payload=payload, transport=transport,
        )
        handler = asyncio.create_task(server.post_chat_stream(request))
        return SimpleNamespace(handler=handler, socket=socket, transport=transport)

    async def turns_finished() -> None:
        await asyncio.wait_for(asyncio.gather(*server._chat_stream_tasks, return_exceptions=True), 2)

    return SimpleNamespace(server=server, notify=notify, start=start, turns_finished=turns_finished)


def status(elapsed: int, **extra) -> dict:
    return {"type": "status", "turn_id": "t1", "assistant_message_id": "a1", "elapsed_seconds": elapsed, **extra}


def test_outbox_replaces_only_pending_snapshot_status_and_keeps_order() -> None:
    outbox = _SseOutbox(max_bytes=1 << 20, max_events=100)

    def put(name: str, event: dict) -> None:
        outbox.put(name.encode() + b"|", coalesce_key=_sse_status_coalesce_key(event), is_status=event["type"] == "status")

    put("s1", status(1, preview_text="a"))
    put("trace1", {"type": "trace"})
    put("s2", status(2, preview_text="ab"))
    put("s3", status(3, preview_text="abc"))
    # A status carrying more than a snapshot is never dropped, and a later snapshot
    # does not jump over it.
    put("translation", status(3, user_translation={"state": "pending"}, status="正在翻译提问"))
    put("s4", status(4, preview_text="abcd"))
    put("s5", status(5, preview_text="abcde", context_usage={"used": 1}))
    put("done", {"type": "done"})

    assert outbox.take() == b"trace1|s3|translation|s4|s5|done|"
    assert outbox.coalesced_count == 2
    assert not outbox.has_frames


@pytest.mark.asyncio
async def test_slow_viewer_does_not_block_the_turn_and_receives_everything_in_order(harness) -> None:
    produced_all = asyncio.Event()

    async def events():
        yield {"type": "meta", "turn_id": "t1", "assistant_message_id": "a1"}
        for index in range(50):
            yield {"type": "trace", "sequence": index + 1, "event": {"kind": "tool_call", "summary": f"step {index}"}}
            await asyncio.sleep(0)
        yield {"type": "done", "output": "ok", "turn_id": "t1", "assistant_message_id": "a1"}
        produced_all.set()

    run = harness.start(events, block_after_ready=True)
    await asyncio.wait_for(run.socket.write_started.wait(), 2)
    # The socket is stuck on its first frame, yet the turn runs to its end.
    await asyncio.wait_for(produced_all.wait(), 2)
    await harness.turns_finished()
    assert not run.handler.done()
    run.socket.gate.set()
    await asyncio.wait_for(run.handler, 2)

    written = sse_events(run.socket.body)
    assert [event["type"] for event in written] == ["meta", *["trace"] * 50, "done"]
    assert [event["sequence"] for event in written if event["type"] == "trace"] == list(range(1, 51))
    assert b"id: 50\n" in run.socket.body
    assert run.socket.eof
    assert harness.notify.call_count == 1


@pytest.mark.asyncio
async def test_pending_status_events_collapse_to_the_latest_snapshot(harness) -> None:
    async def events():
        yield {"type": "meta", "turn_id": "t1", "assistant_message_id": "a1"}
        await asyncio.sleep(0.01)
        for elapsed in range(1, 6):
            yield status(elapsed, preview_text="x" * elapsed)
        yield {"type": "done", "output": "ok", "turn_id": "t1", "assistant_message_id": "a1"}

    run = harness.start(events, block_after_ready=True)
    await asyncio.wait_for(run.socket.write_started.wait(), 2)
    await harness.turns_finished()
    run.socket.gate.set()
    await asyncio.wait_for(run.handler, 2)

    written = sse_events(run.socket.body)
    assert [event["type"] for event in written] == ["meta", "status", "done"]
    assert written[1]["elapsed_seconds"] == 5 and written[1]["preview_text"] == "xxxxx"


@pytest.mark.asyncio
async def test_overflow_drops_a_stuck_viewer_while_the_turn_completes(harness, monkeypatch) -> None:
    monkeypatch.setattr(server_module, "SSE_OUTBOX_MAX_EVENTS", 5)
    monkeypatch.setattr(server_module, "SSE_WRITER_GRACE_SECONDS", 0.05)
    finished = asyncio.Event()

    async def events():
        yield {"type": "meta", "turn_id": "t1", "assistant_message_id": "a1"}
        await asyncio.sleep(0.01)
        for index in range(20):
            yield {"type": "trace", "sequence": index + 1, "event": {"kind": "tool_call", "summary": str(index)}}
        yield {"type": "done", "output": "ok", "turn_id": "t1", "assistant_message_id": "a1"}
        finished.set()

    run = harness.start(events, block_after_ready=True)
    # The stuck write is aborted after the grace period and the handler returns.
    await asyncio.wait_for(run.handler, 2)
    await asyncio.wait_for(finished.wait(), 2)
    await harness.turns_finished()
    assert run.transport.aborted.is_set()
    assert b"event: done" not in run.socket.body
    # The dropped viewer counts as disconnected: the result still notifies the account.
    assert harness.notify.call_count == 1
    assert harness.notify.call_args.kwargs["data"]["type"] == "done"


@pytest.mark.asyncio
async def test_overflow_with_a_free_socket_ends_the_stream_cleanly(harness, monkeypatch) -> None:
    monkeypatch.setattr(server_module, "SSE_OUTBOX_MAX_EVENTS", 3)
    release = asyncio.Event()

    async def events():
        # No await between these frames: they all reach the outbox before the writer runs.
        yield {"type": "meta", "turn_id": "t1", "assistant_message_id": "a1"}
        for index in range(5):
            yield {"type": "trace", "sequence": index + 1, "event": {"kind": "tool_call", "summary": str(index)}}
        await release.wait()
        yield {"type": "done", "output": "ok", "turn_id": "t1", "assistant_message_id": "a1"}

    run = harness.start(events)
    await asyncio.wait_for(run.handler, 2)
    assert run.socket.eof
    assert not run.transport.aborted.is_set()
    assert sse_events(run.socket.body) == []
    release.set()
    await harness.turns_finished()
    assert harness.notify.call_count == 1


@pytest.mark.asyncio
async def test_stuck_writer_is_aborted_after_the_turn_ends(harness, monkeypatch) -> None:
    monkeypatch.setattr(server_module, "SSE_WRITER_GRACE_SECONDS", 0.05)

    async def events():
        yield {"type": "meta", "turn_id": "t1", "assistant_message_id": "a1"}
        yield {"type": "done", "output": "ok", "turn_id": "t1", "assistant_message_id": "a1"}

    run = harness.start(events, block_after_ready=True)
    await asyncio.wait_for(run.handler, 2)
    assert run.transport.aborted.is_set()
    assert harness.notify.call_count == 1


@pytest.mark.asyncio
async def test_keepalive_comment_is_written_during_silence(harness, monkeypatch) -> None:
    monkeypatch.setattr(server_module, "SSE_KEEPALIVE_INTERVAL_SECONDS", 0.05)

    async def events():
        yield {"type": "meta", "turn_id": "t1", "assistant_message_id": "a1"}
        await asyncio.sleep(0.25)
        yield {"type": "done", "output": "ok", "turn_id": "t1", "assistant_message_id": "a1"}

    run = harness.start(events)
    await asyncio.wait_for(run.handler, 2)
    body = run.socket.body
    assert body.startswith(b": ready\n\n")
    assert b": ping\n\n" in body
    assert body.index(b"event: meta") < body.index(b": ping") < body.index(b"event: done")
    assert [event["type"] for event in sse_events(body)] == ["meta", "done"]


@pytest.mark.asyncio
async def test_turn_error_still_propagates_after_frames_are_written(harness) -> None:
    async def events():
        yield {"type": "meta", "turn_id": "t1", "assistant_message_id": "a1"}
        raise RuntimeError("turn failed")

    run = harness.start(events)
    with pytest.raises(RuntimeError, match="turn failed"):
        await asyncio.wait_for(run.handler, 2)
    assert [event["type"] for event in sse_events(run.socket.body)] == ["meta"]
