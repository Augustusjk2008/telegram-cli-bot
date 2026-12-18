"""Cache policy of files under front/dist/assets."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from aiohttp.test_utils import TestClient, TestServer

from bot.web.server import (
    STATIC_IMMUTABLE_CACHE_CONTROL,
    STATIC_REVALIDATE_CACHE_CONTROL,
    STATIC_SHARED_CACHE_CONTROL,
    WebApiServer,
)


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    root = tmp_path / "dist"
    assets = root / "assets"
    (root / ".vite").mkdir(parents=True)
    (root / "index.html").write_text("<!doctype html><title>app</title>", encoding="utf-8")
    (root / ".vite" / "manifest.json").write_text(json.dumps({
        "src/main.tsx": {
            "file": "assets/index-ABCDEFGH.js",
            "css": ["assets/index-ABCDEFGH.css"],
            "assets": ["assets/KaTeX_Main-Regular-B22Nviop.woff2", "assets/KaTeX_Caligraphic-Regular-CTRA-rTL.woff"],
            "isEntry": True,
        },
        "node_modules/pdfjs-dist/build/pdf.worker.min.mjs": {"file": "assets/pdf.worker.min-Dswkl-cV.mjs"},
        "src/plain.ts": {"file": "assets/plain.js"},
    }), encoding="utf-8")
    for name, data in {
        "index-ABCDEFGH.js": b"js",
        "index-ABCDEFGH.css": b"css",
        "KaTeX_Main-Regular-B22Nviop.woff2": b"woff2",
        "KaTeX_Caligraphic-Regular-CTRA-rTL.woff": b"woff",
        "pdf.worker.min-Dswkl-cV.mjs": b"identity-worker",
        "pdf.worker.min-Dswkl-cV.mjs.br": b"brotli-worker",
        "plain.js": b"plain",
        "app-logo.svg": b"<svg/>",
        "theme-illustrations/forest-grove/admin-center/background.webp": b"RIFFwebp",
        "tutorial/git/remotes.webp": b"RIFFwebp",
        "soundfonts/GeneralUserGS.sf3": b"0123456789",
        "pdfjs/cmaps/KSCms-UHC-HW-H.bcmap": b"cmap",
        "pdfjs/standard_fonts/LiberationSans-Regular.ttf": b"ttf",
        "pdfjs/iccs/CGATS001Compat-v2-micro.icc": b"icc",
        "pdfjs/wasm/openjpeg.wasm": b"identity-wasm",
        "pdfjs/wasm/openjpeg.wasm.gz": b"gzip-wasm",
    }.items():
        _write(assets / name, data)
    return root


@pytest.mark.asyncio
async def test_static_assets_get_a_cache_policy_by_kind(monkeypatch: pytest.MonkeyPatch, dist: Path) -> None:
    monkeypatch.setattr("bot.web.server.WEB_BASE_PATH", "/node/test-node")
    server = WebApiServer(object(), host="127.0.0.1", port=8768, tunnel_service=Mock(should_autostart=lambda: False))
    monkeypatch.setattr(server, "_get_static_dir", lambda subdir=None: str(dist / subdir) if subdir else str(dist))

    expected = {
        # Every manifest file with a Vite hash, whatever its extension.
        "/assets/index-ABCDEFGH.js": STATIC_IMMUTABLE_CACHE_CONTROL,
        "/assets/index-ABCDEFGH.css": STATIC_IMMUTABLE_CACHE_CONTROL,
        "/assets/KaTeX_Main-Regular-B22Nviop.woff2": STATIC_IMMUTABLE_CACHE_CONTROL,
        "/assets/KaTeX_Caligraphic-Regular-CTRA-rTL.woff": STATIC_IMMUTABLE_CACHE_CONTROL,
        "/node/test-node/assets/pdf.worker.min-Dswkl-cV.mjs": STATIC_IMMUTABLE_CACHE_CONTROL,
        # Unhashed, rarely changing data.
        "/assets/theme-illustrations/forest-grove/admin-center/background.webp": STATIC_SHARED_CACHE_CONTROL,
        "/assets/tutorial/git/remotes.webp": STATIC_SHARED_CACHE_CONTROL,
        "/assets/soundfonts/GeneralUserGS.sf3": STATIC_SHARED_CACHE_CONTROL,
        # Looks hashed, but the manifest does not list it.
        "/assets/pdfjs/cmaps/KSCms-UHC-HW-H.bcmap": STATIC_SHARED_CACHE_CONTROL,
        "/assets/pdfjs/standard_fonts/LiberationSans-Regular.ttf": STATIC_SHARED_CACHE_CONTROL,
        "/assets/pdfjs/iccs/CGATS001Compat-v2-micro.icc": STATIC_SHARED_CACHE_CONTROL,
        # Everything else revalidates; pdf.js wasm must stay in step with the hashed worker.
        "/assets/pdfjs/wasm/openjpeg.wasm": STATIC_REVALIDATE_CACHE_CONTROL,
        "/assets/plain.js": STATIC_REVALIDATE_CACHE_CONTROL,
        "/assets/app-logo.svg": STATIC_REVALIDATE_CACHE_CONTROL,
    }
    app = server._build_app()
    async with TestServer(app) as test_server:
        async with TestClient(test_server, auto_decompress=False) as client:
            for path, cache_control in expected.items():
                response = await client.get(path, headers={"Accept-Encoding": "identity"})
                await response.read()
                assert response.status == 200, path
                assert response.headers["Cache-Control"] == cache_control, path
                assert "accept-encoding" in response.headers["Vary"].lower(), path

            worker = await client.get("/assets/pdf.worker.min-Dswkl-cV.mjs", headers={"Accept-Encoding": "br"})
            worker_body = await worker.read()
            wasm = await client.get("/assets/pdfjs/wasm/openjpeg.wasm", headers={"Accept-Encoding": "gzip"})
            wasm_body = await wasm.read()
            revalidated = await client.get(
                "/assets/pdfjs/wasm/openjpeg.wasm",
                headers={"Accept-Encoding": "gzip", "If-None-Match": wasm.headers["ETag"]},
            )
            ranged = await client.get("/assets/soundfonts/GeneralUserGS.sf3", headers={"Range": "bytes=0-3"})
            ranged_body = await ranged.read()
            font = await client.get("/assets/KaTeX_Main-Regular-B22Nviop.woff2")
            image = await client.get("/assets/tutorial/git/remotes.webp")
            missing = await client.get("/assets/missing-ABCDEFGH.js")
            health = await client.get("/api/health")

    # Precompressed sidecars keep the content type of the file they stand for.
    assert worker.headers["Content-Encoding"] == "br"
    assert worker.headers["Content-Type"].startswith("text/javascript")
    assert worker_body == b"brotli-worker"
    assert wasm.headers["Content-Encoding"] == "gzip"
    assert wasm.headers["Content-Type"] == "application/wasm"
    assert wasm_body == b"gzip-wasm"
    assert revalidated.status == 304
    assert revalidated.headers["Cache-Control"] == STATIC_REVALIDATE_CACHE_CONTROL
    assert ranged.status == 206 and ranged_body == b"0123"
    assert ranged.headers["Cache-Control"] == STATIC_SHARED_CACHE_CONTROL
    assert font.headers["Content-Type"] == "font/woff2"
    assert image.headers["Content-Type"] == "image/webp"
    assert missing.status == 404
    assert "immutable" not in missing.headers.get("Cache-Control", "")
    assert health.headers["Cache-Control"] == "no-store"


@pytest.mark.asyncio
async def test_api_responses_are_not_cached_under_mounted_base_paths(monkeypatch: pytest.MonkeyPatch, dist: Path) -> None:
    # A heuristically cached file download would otherwise return the old body after the file changes.
    monkeypatch.setattr("bot.web.server.WEB_BASE_PATH", "/node/test-node")
    monkeypatch.setattr("bot.web.server.WEB_FIXED_PUBLIC_FORWARD_ENABLED", False)
    monkeypatch.setattr("bot.web.server.WEB_PUBLIC_URL", "https://hub.example/hub/node/test-node")
    server = WebApiServer(object(), host="127.0.0.1", port=8768, tunnel_service=Mock(should_autostart=lambda: False))
    monkeypatch.setattr(server, "_get_static_dir", lambda subdir=None: str(dist / subdir) if subdir else str(dist))

    async with TestServer(server._build_app()) as test_server:
        async with TestClient(test_server) as client:
            for path in ("/api/health", "/node/test-node/api/health", "/hub/node/test-node/api/health"):
                response = await client.get(path)
                await response.read()
                assert response.status == 200, path
                assert response.headers["Cache-Control"] == "no-store", path
