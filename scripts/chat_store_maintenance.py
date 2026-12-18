"""Inspect and compact workspace chat databases.

status          sizes, free pages, stored images and pending work of each workspace database
compact         finish the change-log and image-storage migrations the host also runs in the
                background; with --vacuum, also rewrite each file to return free pages to the
                disk (the host must be stopped)
restore-images  write image data back into trace rows before running a program version
                without image storage (the host must be stopped)
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
from contextlib import closing, nullcontext
from pathlib import Path

# This process does the work itself; the host's background maintenance thread would race it.
os.environ["TCB_CHAT_STORE_MAINTENANCE"] = "0"

from bot.storage_migration import StorageExclusiveGuard
from bot.update_state import FileLock, UpdateConflict, execution_lock_root
from bot.web.chat_store import ChatStore, compact_history_changes, externalize_trace_images, inline_trace_images
from scripts.trace_body_compression import history_root, workspace_database

PROGRAM_ROOT = Path(__file__).resolve().parents[1]


def _databases(root: Path, workspace: str | None) -> list[Path]:
    if workspace:
        return [workspace_database(root, workspace)]
    folder = root / "workspaces"
    return sorted(path for path in folder.glob("*/chat.sqlite") if path.is_file()) if folder.is_dir() else []


def _working_dir(path: Path) -> str:
    try:
        return str(json.loads((path.parent / "workspace.json").read_text(encoding="utf-8")).get("working_dir") or "")
    except (OSError, ValueError):
        return ""


def _host_stopped():
    """Hold the host lease so no host starts while files are rewritten."""
    lock = FileLock(execution_lock_root(PROGRAM_ROOT) / "host.lock", timeout=0)
    try:
        lock.__enter__()
    except UpdateConflict as exc:
        raise RuntimeError("stop the Orbit host first: it is still running") from exc
    return lock


def status(path: Path) -> dict:
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=15)) as conn:
        tables = {str(row[0]) for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        page_size = int(conn.execute("PRAGMA page_size").fetchone()[0])
        info = {
            "database": str(path),
            "working_dir": _working_dir(path),
            "file_bytes": path.stat().st_size,
            "free_bytes": int(conn.execute("PRAGMA freelist_count").fetchone()[0]) * page_size,
        }
        if "history_changes" in tables:
            info["history_change_rows"] = int(conn.execute("SELECT COUNT(*) FROM history_changes").fetchone()[0])
            info["messages"] = int(conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0])
        if "trace_blobs" in tables:
            count, size = conn.execute("SELECT COUNT(*), COALESCE(SUM(length(data)), 0) FROM trace_blobs").fetchone()
            info["stored_images"] = int(count)
            info["stored_image_bytes"] = int(size)
        if "trace_events" in tables:
            scanned = 0
            if "chat_store_maintenance" in tables:
                row = conn.execute("SELECT value FROM chat_store_maintenance WHERE key='trace_images_rowid'").fetchone()
                scanned = int(row[0]) if row else 0
            info["trace_rows_pending_image_scan"] = int(conn.execute(
                "SELECT COUNT(*) FROM trace_events WHERE rowid > ?", (scanned,),
            ).fetchone()[0])
        return info


def _vacuum(path: Path) -> dict:
    before = path.stat().st_size
    free = shutil.disk_usage(path.parent).free
    # VACUUM writes a full copy through the WAL before replacing the file.
    if free < 2 * before:
        raise RuntimeError(f"not enough free disk space to vacuum {path}: need {2 * before} bytes, have {free}")
    with closing(sqlite3.connect(path, timeout=60)) as conn:
        conn.execute("VACUUM")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    return {"bytes_before": before, "bytes_after": path.stat().st_size}


def _ensure_current_schema(path: Path) -> None:
    """Bring a database the host has not opened since upgrading to the current schema."""
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=15)) as conn:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='trace_blobs'").fetchone():
            return
    working_dir = _working_dir(path)
    if not working_dir:
        raise ValueError(f"workspace metadata is missing: {path.parent}")
    store = ChatStore(working_dir)
    if store.db_path.resolve() != path.resolve():
        raise ValueError(f"workspace location changed: {path.parent.name}")
    with closing(store._connect(create=False)):
        pass


def compact(path: Path, *, vacuum: bool) -> dict:
    _ensure_current_schema(path)
    result: dict = {"database": str(path), "working_dir": _working_dir(path)}
    result["history_change_rows_removed"] = compact_history_changes(path)
    moved = externalize_trace_images(path, pause_seconds=0)
    result["trace_rows_with_images_moved"] = moved["rows"]
    result["trace_row_bytes_removed"] = moved["bytes"]
    if vacuum:
        result.update(_vacuum(path))
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("status", "compact", "restore-images"):
        sub = commands.add_parser(action)
        sub.add_argument("--workspace", help="project directory, history key or database path (default: all)")
        if action == "compact":
            sub.add_argument("--vacuum", action="store_true", help="return free pages to the disk; the host must be stopped")
    args = parser.parse_args(argv)
    exclusive = args.action == "restore-images" or getattr(args, "vacuum", False)
    host = _host_stopped() if exclusive else nullcontext()
    try:
        with StorageExclusiveGuard():
            root = history_root()
            results = []
            for path in _databases(root, args.workspace):
                if args.action == "status":
                    results.append(status(path))
                elif args.action == "compact":
                    results.append(compact(path, vacuum=args.vacuum))
                else:
                    results.append({"database": str(path), "trace_rows_restored": inline_trace_images(path)})
            print(json.dumps(results, indent=2, ensure_ascii=False))
    finally:
        if exclusive:
            host.__exit__(None, None, None)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, sqlite3.Error, RuntimeError) as exc:
        sys.exit(str(exc))
