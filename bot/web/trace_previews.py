"""Versioned SQLite projections for trace lists and single-event selection."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import logging
import re
import sqlite3
import struct
import zlib
from contextlib import closing
from functools import lru_cache
from typing import Any, NamedTuple

from bot.web.trace_compaction import compact_trace_event, estimate_json_chars


VERSION = 1
SCHEMA = """
BEGIN;
CREATE TABLE IF NOT EXISTS trace_event_previews (
    event_id TEXT PRIMARY KEY REFERENCES trace_events(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    raw_type TEXT, title TEXT, tool_name TEXT, summary TEXT, payload_json TEXT,
    summary_chars INTEGER, payload_chars INTEGER,
    priority INTEGER NOT NULL, weight INTEGER NOT NULL, message_id TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS trace_preview_insert AFTER INSERT ON trace_events BEGIN
    DELETE FROM trace_event_previews WHERE event_id=NEW.id;
    DELETE FROM trace_stats WHERE turn_id=NEW.turn_id;
END;
CREATE TRIGGER IF NOT EXISTS trace_preview_update AFTER UPDATE ON trace_events BEGIN
    DELETE FROM trace_event_previews WHERE event_id IN (OLD.id, NEW.id);
    DELETE FROM trace_stats WHERE turn_id IN (OLD.turn_id, NEW.turn_id);
END;
CREATE TRIGGER IF NOT EXISTS trace_preview_delete AFTER DELETE ON trace_events BEGIN
    DELETE FROM trace_event_previews WHERE event_id=OLD.id;
    DELETE FROM trace_stats WHERE turn_id=OLD.turn_id;
END;
CREATE TABLE IF NOT EXISTS trace_blobs (
    sha256 TEXT PRIMARY KEY, media_type TEXT NOT NULL, data BLOB NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trace_blob_refs (
    event_id TEXT NOT NULL REFERENCES trace_events(id) ON DELETE CASCADE,
    sha256 TEXT NOT NULL,
    PRIMARY KEY (event_id, sha256)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS idx_trace_blob_refs_sha256 ON trace_blob_refs(sha256);
CREATE TRIGGER IF NOT EXISTS trace_blob_release AFTER DELETE ON trace_blob_refs
WHEN NOT EXISTS (SELECT 1 FROM trace_blob_refs WHERE sha256=OLD.sha256) BEGIN
    DELETE FROM trace_blobs WHERE sha256=OLD.sha256;
END;
COMMIT;
"""

MIN_BODY_BYTES = 64 * 1024
logger = logging.getLogger(__name__)

# The v1 checksum covers the version, byte boundaries and both UTF-8 strings.
BODY_MAGIC = b"\x00OTR"
BODY_LENGTHS = struct.Struct(">BQq")  # version, summary bytes, payload bytes (-1 = NULL)
BODY_COLUMNS = "id, ordinal, kind, raw_type, title, tool_name, call_id, summary, payload_json, created_at"


def _rle_deflate(data) -> bytes:
    compressor = zlib.compressobj(level=1, strategy=zlib.Z_RLE)
    return compressor.compress(data) + compressor.flush()


def _compress_body(body: bytes) -> bytes:
    # Large encoded tool output can spend most of the write searching for distant matches.
    # Compare one DEFLATE window before choosing a strategy for the full body.
    if len(body) >= 1024 * 1024:
        middle = len(body) // 2
        sample = memoryview(body)[middle:middle + 32768]
        if len(_rle_deflate(sample)) <= len(zlib.compress(sample, level=3)):
            return _rle_deflate(body)
    return zlib.compress(body, level=3)


@lru_cache(maxsize=1)
def _compiled_length_limit() -> int:
    # Python 3.10 exposes the compile option but not Connection.getlimit().
    with closing(sqlite3.connect(":memory:")) as conn:
        for (option,) in conn.execute("PRAGMA compile_options"):
            if option.startswith("MAX_LENGTH="):
                return int(option.partition("=")[2])
    return 1_000_000_000


def _plaintext_fits(conn: sqlite3.Connection, fields: tuple) -> bool:
    # A compressed insert must also be restorable as an ordinary SQLite record.
    limit = conn.getlimit(sqlite3.SQLITE_LIMIT_LENGTH) if hasattr(conn, "getlimit") else _compiled_length_limit()
    overhead = 128  # Record header, serial-type varints and the integer ordinal.
    if 4 * sum(len(field) for field in fields) + overhead <= limit:
        return True
    encoding = conn.execute("PRAGMA encoding").fetchone()[0]
    return sum(len(field.encode(encoding)) for field in fields) + overhead <= limit


def encode_body(event_id: str, summary: str, payload_json: str | None) -> tuple[str, str | bytes | None]:
    if (len(summary) + len(payload_json or "")) * 4 < MIN_BODY_BYTES:
        return summary, payload_json
    try:
        summary_bytes = summary.encode("utf-8")
        payload_bytes = (payload_json or "").encode("utf-8")
        size = len(summary_bytes) + len(payload_bytes)
        if size >= MIN_BODY_BYTES:
            lengths = BODY_LENGTHS.pack(1, len(summary_bytes), -1 if payload_json is None else len(payload_bytes))
            body = summary_bytes + payload_bytes
            compressed = _compress_body(body)
            if len(BODY_MAGIC) + len(lengths) + 32 + len(compressed) < size:
                digest = hashlib.sha256(lengths)
                digest.update(body)
                return "", BODY_MAGIC + lengths + digest.digest() + compressed
    except Exception:
        # Projection and the ordinary plaintext write still use the original values.
        logger.warning("Writing trace %s as plaintext after compression failed", event_id)
    return summary, payload_json


def decode_body(event_id: str, summary: str, payload_json: str | bytes | None) -> tuple[str, str | bytes | None]:
    if not isinstance(payload_json, bytes) or not payload_json.startswith(BODY_MAGIC):
        return summary, payload_json
    try:
        checksum_at = len(BODY_MAGIC) + BODY_LENGTHS.size
        version, split, payload_size = BODY_LENGTHS.unpack_from(payload_json, len(BODY_MAGIC))
        checksum = payload_json[checksum_at:checksum_at + 32]
        if version != 1 or summary != "" or payload_size < -1:
            raise ValueError("invalid encoding header")
        size = split + max(0, payload_size)
        decoder = zlib.decompressobj()
        body = decoder.decompress(memoryview(payload_json)[checksum_at + 32:], size + 1)
        digest = hashlib.sha256(payload_json[len(BODY_MAGIC):checksum_at])
        digest.update(body)
        if not decoder.eof or decoder.unused_data or len(body) != size or digest.digest() != checksum:
            raise ValueError("length or checksum mismatch")
        return body[:split].decode("utf-8"), None if payload_size == -1 else body[split:].decode("utf-8")
    except (ValueError, struct.error, zlib.error, OverflowError) as exc:
        raise ValueError(f"Invalid compressed trace body {event_id}: {exc}") from exc


# Tool results often carry screenshots as base64 text; agents re-read the same image, so
# the copies repeat. Each image is stored once per workspace as raw bytes, and the body
# keeps a marker in place of the base64 run. Readers put the exact original text back,
# so every API response is unchanged; an older program shows the marker instead.
BLOB_MARKER_PREFIX = "orbit-trace-blob:v1:"
_BLOB_MARKER_RE = re.compile(r"orbit-trace-blob:v1:([0-9a-f]{64})")
MIN_IMAGE_BASE64_CHARS = 4096
_BASE64_RUN_RE = re.compile(r"[A-Za-z0-9+/]{%d,}={0,2}" % MIN_IMAGE_BASE64_CHARS)


def _image_media_type(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def extract_images(text: str | None) -> tuple[str | None, dict[str, tuple[str, bytes]]]:
    """Replace base64-encoded images in `text` with markers; returns the text and the images."""
    if not isinstance(text, str) or len(text) < MIN_IMAGE_BASE64_CHARS or "base64" not in text:
        return text, {}
    images: dict[str, tuple[str, bytes]] = {}

    def replace(match: re.Match[str]) -> str:
        run = match.group(0)
        if len(run) % 4:
            return run
        try:
            data = base64.b64decode(run, validate=True)
        except (binascii.Error, ValueError):
            return run
        media_type = _image_media_type(data)
        # Only a canonical encoding comes back byte for byte when the image is restored.
        if media_type is None or base64.b64encode(data).decode("ascii") != run:
            return run
        digest = hashlib.sha256(data).hexdigest()
        images[digest] = (media_type, data)
        return BLOB_MARKER_PREFIX + digest

    replaced = _BASE64_RUN_RE.sub(replace, text)
    return (replaced, images) if images else (text, {})


def _marked_blobs(*texts: Any) -> set[str]:
    found: set[str] = set()
    for text in texts:
        if isinstance(text, str) and BLOB_MARKER_PREFIX in text:
            found.update(_BLOB_MARKER_RE.findall(text))
    return found


def _restore_text(text: Any, encoded: dict[str, str]) -> Any:
    if not isinstance(text, str) or BLOB_MARKER_PREFIX not in text:
        return text
    return _BLOB_MARKER_RE.sub(lambda match: encoded.get(match.group(1), match.group(0)), text)


def restore_images(conn: sqlite3.Connection | None, *texts: Any) -> tuple[Any, ...]:
    """Put the original base64 text back in place of image markers."""
    hashes = _marked_blobs(*texts)
    if not hashes or conn is None:
        return texts
    placeholders = ",".join("?" for _ in hashes)
    encoded = {
        str(row[0]): base64.b64encode(bytes(row[1])).decode("ascii")
        for row in conn.execute(f"SELECT sha256, data FROM trace_blobs WHERE sha256 IN ({placeholders})", list(hashes))
    }
    return tuple(_restore_text(text, encoded) for text in texts)


def store_images(conn: sqlite3.Connection, event_id: str, images: dict[str, tuple[str, bytes]], created_at: str) -> None:
    for digest, (media_type, data) in images.items():
        conn.execute(
            "INSERT OR IGNORE INTO trace_blobs (sha256, media_type, data, created_at) VALUES (?,?,?,?)",
            (digest, media_type, data, created_at),
        )
        conn.execute("INSERT OR IGNORE INTO trace_blob_refs (event_id, sha256) VALUES (?,?)", (event_id, digest))


def copy_image_refs(conn: sqlite3.Connection, source_event_id: str, target_event_id: str) -> None:
    """Give a copied trace row its own references, so deleting the source keeps the images."""
    conn.execute(
        "INSERT OR IGNORE INTO trace_blob_refs (event_id, sha256) SELECT ?, sha256 FROM trace_blob_refs WHERE event_id=?",
        (target_event_id, source_event_id),
    )


def externalize_stored_images(
    conn: sqlite3.Connection,
    *,
    after_rowid: int,
    max_rows: int = 16,
) -> tuple[int | None, int, int]:
    """Move base64 images of rows written before image storage into `trace_blobs`.

    Runs inside the caller's write transaction. Returns the last rowid examined (None
    when no rows remain), the number of rows rewritten and the bytes taken out of them.
    A row is rewritten only when restoring its markers gives the original text back.
    """
    # SQLite 3.43+ gets column byte lengths without reading the body.
    if sqlite3.sqlite_version_info >= (3, 43, 0):
        size_filter = "octet_length(payload_json) >= ? OR octet_length(summary) >= ?"
    else:
        size_filter = "length(CAST(payload_json AS BLOB)) >= ? OR length(CAST(summary AS BLOB)) >= ?"
    rows = conn.execute(
        f"""
        SELECT rowid, turn_id, {BODY_COLUMNS} FROM trace_events
        WHERE rowid > ? AND typeof(payload_json) <> 'blob'
          AND ({size_filter})
        ORDER BY rowid LIMIT ?
        """,
        (after_rowid, MIN_IMAGE_BASE64_CHARS, MIN_IMAGE_BASE64_CHARS, max_rows),
    ).fetchall()
    if not rows:
        return None, 0, 0
    rewritten = saved = 0
    for row in rows:
        summary, payload_json = row["summary"], row["payload_json"]
        new_summary, summary_images = extract_images(summary)
        new_payload, payload_images = extract_images(payload_json)
        images = {**summary_images, **payload_images}
        if not images:
            continue
        encoded = {digest: base64.b64encode(data).decode("ascii") for digest, (_media, data) in images.items()}
        if _restore_text(new_summary, encoded) != summary or _restore_text(new_payload, encoded) != payload_json:
            continue
        conn.execute(
            "UPDATE trace_events SET summary=?, payload_json=? WHERE rowid=?",
            (new_summary, new_payload, row["rowid"]),
        )
        store_images(conn, row["id"], images, str(row["created_at"] or ""))
        # The update trigger dropped this event's preview; rebuild it from the original body.
        save(conn, {
            "id": row["id"], "kind": row["kind"], "raw_type": row["raw_type"], "title": row["title"],
            "tool_name": row["tool_name"], "call_id": row["call_id"], "summary": summary,
            "payload": json.loads(payload_json) if payload_json else None,
        }, payload_json=payload_json)
        rewritten += 1
        saved += (len(summary or "") + len(payload_json or "")) - (len(new_summary or "") + len(new_payload or ""))
    return int(rows[-1]["rowid"]), rewritten, saved


def inline_stored_images(conn: sqlite3.Connection, *, after_rowid: int, max_rows: int = 16) -> tuple[int | None, int]:
    """Write image data back into rows (before running a program without image storage)."""
    rows = conn.execute(
        """
        SELECT e.rowid, e.id, e.summary, e.payload_json FROM trace_events AS e
        WHERE e.rowid > ? AND typeof(e.payload_json) <> 'blob'
          AND EXISTS (SELECT 1 FROM trace_blob_refs AS r WHERE r.event_id = e.id)
        ORDER BY e.rowid LIMIT ?
        """,
        (after_rowid, max_rows),
    ).fetchall()
    if not rows:
        return None, 0
    restored = 0
    for row in rows:
        summary, payload_json = decode_body(row["id"], row["summary"], row["payload_json"])
        summary, payload_json = restore_images(conn, summary, payload_json)
        if _marked_blobs(summary, payload_json):
            raise ValueError(f"Trace event {row['id']} refers to a missing image")
        conn.execute("UPDATE trace_events SET summary=?, payload_json=? WHERE rowid=?", (summary, payload_json, row["rowid"]))
        conn.execute("DELETE FROM trace_blob_refs WHERE event_id=?", (row["id"],))
        restored += 1
    return int(rows[-1]["rowid"]), restored


def full_event(row: sqlite3.Row, conn: sqlite3.Connection | None = None) -> dict:
    event = dict(row)
    event["ordinal"] = int(event["ordinal"])
    stored_payload = event.pop("payload_json")
    summary, payload_json = decode_body(event["id"], event["summary"], stored_payload)
    summary, payload_json = restore_images(conn, summary, payload_json)
    event["summary"] = summary
    try:
        event["payload"] = json.loads(payload_json) if payload_json else None
    except ValueError as exc:
        if isinstance(stored_payload, bytes):
            raise ValueError(f"Invalid trace payload {event['id']}: {exc}") from exc
        raise
    return event


def _payload_text(payload: Any) -> str:
    # Lists concatenate their children. An object uses its first field that
    # emits any text. Keep the traversal off Python's stack for deeply nested JSON.
    parts = []
    stack = [(iter([payload]), None)]
    end = object()
    while stack:
        children, first_part = stack[-1]
        if first_part is not None and len(parts) > first_part:
            stack.pop()
            continue
        item = next(children, end)
        if item is end:
            stack.pop()
        elif isinstance(item, list):
            stack.append((iter(item), None))
        elif isinstance(item, dict):
            fields = [item[k] for k in ("output", "result", "content", "text", "message", "summary") if k in item]
            stack.append((iter(fields), len(parts)))
        elif item is not None and item != "":
            parts.append(str(item))
    return "".join(parts)


class Selection(NamedTuple):
    """Original ranking fields used after the transport preview has discarded content."""

    priority: int = 0
    weight: int = 0
    message_id: str = ""


def selection(event: dict, projected: dict | None = None) -> Selection:
    kind = str(event.get("kind") or "").strip()
    payload = event.get("payload")
    fields = payload if isinstance(payload, dict) else {}
    summary = str(event.get("summary") or "")
    if kind == "tool_result":
        state = str(fields.get("state") or fields.get("status") or "").strip().lower()
        terminal = state in {"completed", "done", "finished", "success", "error", "failed"}
        return Selection(int(terminal), max(len(_payload_text(payload).strip()), len(summary.strip())))
    if kind == "tool_call":
        chars = projected.get("payload_chars") if projected else None
        if chars is None:
            chars = estimate_json_chars(payload)
        return Selection(0, chars * 10 + len(summary) * 5)
    if kind == "commentary" and event.get("raw_type") == "message.text.reclassified":
        message_id = next((str(fields[k]).strip() for k in ("messageID", "message_id", "messageId") if fields.get(k)), "")
        switched = str(fields.get("reason") or "").strip() == "assistant-message-switched"
        return Selection(int(not switched), 0, message_id)
    return Selection()


def save(conn: sqlite3.Connection, event: dict, *, payload_json: str | None = None) -> None:
    preview = compact_trace_event(event)
    score = selection(event, preview)
    if preview.get("payload") is not None and (payload_json is None or "payload_chars" in preview):
        payload_json = json.dumps(preview["payload"], ensure_ascii=False)
    conn.execute("""
        INSERT OR REPLACE INTO trace_event_previews
            (event_id,version,raw_type,title,tool_name,summary,payload_json,summary_chars,payload_chars,
             priority,weight,message_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """, (event["id"], VERSION, event["raw_type"], event["title"], event["tool_name"], preview["summary"],
              payload_json, preview.get("summary_chars"), preview.get("payload_chars"), *score))


def write_event(conn: sqlite3.Connection, turn_id: str, ordinal: int, event_id: str, item: dict,
                created_at: str, *, update: bool = False, pilot: bool = False) -> None:
    kind = str(item.get("kind") or "unknown")
    call_id = str(item.get("call_id") or "")
    raw_type, title, tool_name, summary = (str(item.get(k) or "") for k in ("raw_type", "title", "tool_name", "summary"))
    payload = item.get("payload")
    payload_json = json.dumps(payload, ensure_ascii=False) if payload is not None else None
    enrolled = pilot and kind == "tool_result"
    if enrolled and update:
        member = conn.execute("SELECT 1 FROM trace_body_pilot_events WHERE event_id=?", (event_id,)).fetchone()
        enrolled = member is not None
    stored_summary, summary_images = extract_images(summary)
    stored_payload, payload_images = extract_images(payload_json)
    images = {**summary_images, **payload_images}
    if enrolled and _plaintext_fits(conn, (event_id, turn_id, kind, raw_type, title, tool_name, call_id,
                                           stored_summary, stored_payload or "", created_at)):
        stored_summary, stored_payload = encode_body(event_id, stored_summary, stored_payload)
    if update:
        conn.execute("""UPDATE trace_events SET raw_type=?, title=?, tool_name=?, summary=?, payload_json=?, created_at=?
                        WHERE id=?""", (raw_type, title, tool_name, stored_summary, stored_payload, created_at, event_id))
        conn.execute("DELETE FROM trace_blob_refs WHERE event_id=?", (event_id,))
    else:
        conn.execute("""INSERT INTO trace_events
                     (id,turn_id,ordinal,kind,raw_type,title,tool_name,call_id,summary,payload_json,created_at)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                     (event_id, turn_id, ordinal, kind, raw_type, title, tool_name, call_id, stored_summary, stored_payload, created_at))
        if enrolled:
            conn.execute("INSERT INTO trace_body_pilot_events(event_id) VALUES (?)", (event_id,))
    store_images(conn, event_id, images, created_at)
    save(conn, {"id": event_id, "kind": kind, "raw_type": raw_type, "title": title, "tool_name": tool_name,
                "call_id": call_id, "summary": summary, "payload": json.loads(payload_json) if payload_json else None},
         payload_json=payload_json)


def read_body(conn: sqlite3.Connection, turn_id: str, event_id: str) -> dict:
    row = conn.execute(f"SELECT {BODY_COLUMNS} FROM trace_events WHERE turn_id=? AND id=?", (turn_id, event_id)).fetchone()
    if row is None:
        raise KeyError(event_id)
    return full_event(row, conn)


def begin_write(conn: sqlite3.Connection) -> None:
    """Reserve the writer before deriving an ordinal or caching counts from a SELECT."""
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")


def _rows(conn: sqlite3.Connection, turn_id: str, *, call: tuple[str, str] | None = None,
          stats: bool = False) -> list[sqlite3.Row]:
    # The existing covering index supplies identity and order without visiting the body table.
    where = "e.turn_id=?"
    args = [turn_id]
    fields = "e.id, e.ordinal, e.kind, e.call_id, e.created_at, p.version, p.priority, p.weight"
    if call is not None:
        where += " AND e.kind=? AND e.call_id=?"
        args.extend(call)
    else:
        fields += ", p.message_id, p.raw_type"
        if stats:
            # Normalization strips whitespace from kind. Only these kinds use summary for counts.
            fields += ", CASE WHEN instr(e.kind,'commentary') OR instr(e.kind,'reasoning') THEN p.summary END AS summary"
        else:
            fields += ", p.summary, p.title, p.tool_name, p.payload_json, p.summary_chars, p.payload_chars"
    return conn.execute(f"""
        SELECT {fields}
        FROM trace_events AS e INDEXED BY idx_trace_events_turn_kind_call
        LEFT JOIN trace_event_previews AS p ON p.event_id=e.id AND p.version=?
        WHERE {where} ORDER BY e.ordinal, e.created_at, e.id
        """, [VERSION, *args]).fetchall()


def _fill(conn: sqlite3.Connection, turn_id: str, rows: list[sqlite3.Row]) -> None:
    for row in rows:
        if row["version"] is None:
            save(conn, read_body(conn, turn_id, row["id"]))


def read_turn(conn: sqlite3.Connection, turn_id: str, *, stats: bool = False,
              backfill: bool) -> tuple[list[dict], dict[str, Selection]] | None:
    rows = _rows(conn, turn_id, stats=stats)
    if any(row["version"] is None for row in rows):
        if not backfill:
            return None
        _fill(conn, turn_id, rows)
        rows = _rows(conn, turn_id, stats=stats)
    events, scores = [], {}
    for row in rows:
        event = {k: row[k] for k in ("id", "ordinal", "kind", "call_id", "created_at", "raw_type", "summary")}
        event["ordinal"] = int(event["ordinal"])
        if not stats:
            event.update(title=row["title"], tool_name=row["tool_name"],
                         payload=json.loads(row["payload_json"]) if row["payload_json"] else None)
            for field in ("summary_chars", "payload_chars"):
                if row[field] is not None:
                    event[field] = row[field]
                    event["content_truncated"] = True
        scores[row["id"]] = Selection(row["priority"], row["weight"], row["message_id"])
        events.append(event)
    return events, scores


def detail(conn: sqlite3.Connection, turn_id: str, event_id: str, kind: str, call_id: str,
           *, backfill: bool) -> dict | None:
    target = None
    if event_id:
        target = conn.execute("SELECT id, kind, call_id FROM trace_events WHERE turn_id=? AND id=?",
                              (turn_id, event_id)).fetchone()
    if target is not None:
        kind, call_id = target["kind"], target["call_id"]
    if call_id and kind in {"tool_call", "tool_result"}:
        rows = _rows(conn, turn_id, call=(kind, call_id))
        if not rows:
            raise KeyError(event_id or call_id)
        if len(rows) > 1 and any(row["version"] is None for row in rows):
            if not backfill:
                return None  # Re-resolve the reference under a write transaction.
            _fill(conn, turn_id, rows)
            rows = _rows(conn, turn_id, call=(kind, call_id))
        selected = max(rows, key=lambda r: (r["priority"], r["weight"], r["ordinal"]))
        event_id = selected["id"]
    elif target is None:
        raise KeyError(event_id or call_id or turn_id)
    return read_body(conn, turn_id, event_id)
