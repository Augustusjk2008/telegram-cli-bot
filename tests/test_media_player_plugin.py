from pathlib import Path

import pytest

from bot.plugins.service import PluginService


PLUGIN = Path(__file__).resolve().parents[1] / "examples/plugins/media-player"


@pytest.mark.asyncio
async def test_media_player_routes_midi_to_browser_synth(tmp_path):
    workspace = tmp_path / "workspace"
    (workspace / "songs").mkdir(parents=True)
    service = PluginService(
        tmp_path,
        tmp_path / "plugins",
        PLUGIN.parent,
        workspace_root_for=lambda _alias: workspace,
    )
    await service.install_plugin(PLUGIN.name)
    try:
        rendered = {}
        for name in ("songs/theme.mid", "songs/LOOP.MIDI", "songs/voice.mp3"):
            (workspace / name).write_bytes(b"MThd")
            handler = service.registry.resolve_file_handler(Path(name).name)
            assert handler.plugin_id == PLUGIN.name
            result = await service.render_view(
                bot_alias="main",
                plugin_id=handler.plugin_id,
                view_id=handler.view_id,
                input_payload={"path": name},
                audit_context={},
            )
            rendered[name] = result["payload"]

        assert rendered == {
            "songs/theme.mid": {"path": "songs/theme.mid", "mediaType": "midi"},
            "songs/LOOP.MIDI": {"path": "songs/LOOP.MIDI", "mediaType": "midi"},
            "songs/voice.mp3": {"path": "songs/voice.mp3", "mediaType": "audio"},
        }
    finally:
        await service.shutdown()
