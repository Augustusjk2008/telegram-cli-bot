from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

from markdown_it import MarkdownIt

from .models import DiagramSource

# CommonMark, as the app's Markdown preview (react-markdown) parses it: fences may be
# indented up to three spaces, closed by a longer fence, nested in quotes or lists,
# and a fence inside another code block is just text.
MARKDOWN = MarkdownIt("commonmark")
SAFE_NAME_RE = re.compile(r"[^\w.\-]+", re.UNICODE)
WINDOWS_RESERVED_STEMS = frozenset(
    ["CON", "PRN", "AUX", "NUL", *(f"COM{index}" for index in range(1, 10)), *(f"LPT{index}" for index in range(1, 10))]
)
MAX_STEM_BYTES = 120


def safe_stem(value: str, fallback: str) -> str:
    cleaned = SAFE_NAME_RE.sub("_", value.strip()).strip("._")
    encoded = cleaned.encode("utf-8")
    if len(encoded) > MAX_STEM_BYTES:
        cleaned = encoded[:MAX_STEM_BYTES].decode("utf-8", errors="ignore").rstrip("._")
    if not cleaned:
        return fallback
    if cleaned.split(".", 1)[0].upper() in WINDOWS_RESERVED_STEMS:
        cleaned = f"_{cleaned}"
    return cleaned


def unique_filename(filename: str, used: set[str]) -> str:
    """Return `filename`, or `stem-N.ext`, so that no two names in `used` collide.

    Names are compared case-insensitively because Windows and macOS extract
    `Review.vsdx` and `review.vsdx` to the same file.
    """
    suffix = PurePosixPath(filename).suffix
    stem = filename[: len(filename) - len(suffix)]
    candidate = filename
    counter = 2
    while candidate.casefold() in used:
        candidate = f"{stem}-{counter}{suffix}"
        counter += 1
    used.add(candidate.casefold())
    return candidate


def _is_mermaid_fence(info: str) -> bool:
    # The preview renders a fence as a diagram when its class `language-<first word>`
    # contains "language-mermaid", i.e. the first word starts with "mermaid".
    words = info.split()
    return bool(words) and words[0].startswith("mermaid")


def _markdown_diagrams(content: str) -> list[tuple[str, int, str]]:
    """(nearest preceding heading, first body line, code) for each Mermaid fence."""
    found = []
    heading = ""
    tokens = MARKDOWN.parse(content)
    for index, token in enumerate(tokens):
        if token.type == "heading_open" and index + 1 < len(tokens):
            inline = tokens[index + 1]
            heading = "".join(
                " " if child.type in {"softbreak", "hardbreak"} else child.content for child in inline.children or []
            ).strip()
        elif token.type == "fence" and _is_mermaid_fence(token.info) and token.map:
            found.append((heading, token.map[0] + 2, token.content.rstrip()))
    return found


def extract_diagrams(path: str, content: str) -> list[DiagramSource]:
    suffix = Path(path).suffix.lower()
    normalized_content = content.replace("\r\n", "\n").replace("\r", "\n")
    fences = _markdown_diagrams(normalized_content)
    if suffix == ".md" or fences:
        diagrams: list[DiagramSource] = []
        used_filenames: set[str] = set()
        for index, (heading, start_line, code) in enumerate(fences, start=1):
            title = heading or f"diagram-{index}"
            diagrams.append(
                DiagramSource(
                    source_id=f"diagram-{index}",
                    title=title,
                    code=code,
                    start_line=start_line,
                    suggested_filename=unique_filename(f"{safe_stem(title, f'diagram-{index}')}.vsdx", used_filenames),
                )
            )
        return diagrams

    title = Path(path).stem or "diagram-1"
    return [
        DiagramSource(
            source_id="diagram-1",
            title=title,
            code=normalized_content.strip(),
            start_line=1,
            suggested_filename=f"{safe_stem(title, 'diagram-1')}.vsdx",
        )
    ]
