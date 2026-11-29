from __future__ import annotations

from mermaid_visio.source_extractor import extract_diagrams


def _extract(markdown: str) -> list[tuple[str, int, str]]:
    return [(item.title, item.start_line, item.code) for item in extract_diagrams("doc.md", markdown)]


def test_mermaid_blocks_follow_commonmark_fence_rules() -> None:
    markdown = "\n".join(
        [
            "# Indented",  # 1
            "",
            "  ```mermaid",  # 3: up to three spaces of indentation is still a fence
            "  flowchart TD",
            "  A --> B",
            "  ```",
            "",
            "# Longer close",  # 8
            "",
            "```mermaid",  # 10
            "flowchart LR",
            "C --> D",
            "`````",  # a longer closing fence closes it
            "",
            "# Literal",  # 15
            "",
            "````markdown",
            "```mermaid",  # an example inside another code block is just text
            "flowchart TD",
            "X --> Y",
            "```",
            "````",
            "",
            "> ```mermaid",  # 24: a fence inside a block quote
            "> flowchart TD",
            "> Q --> R",
            "> ```",
            "",
        ]
    )

    assert _extract(markdown) == [
        ("Indented", 4, "flowchart TD\nA --> B"),
        ("Longer close", 11, "flowchart LR\nC --> D"),
        ("Literal", 25, "flowchart TD\nQ --> R"),
    ]


def test_titles_come_from_real_headings_only() -> None:
    markdown = "\n".join(
        [
            "Setext title",
            "============",
            "",
            "```bash",
            "# not a heading, a shell comment",
            "```",
            "",
            "```mermaid",
            "flowchart TD",
            "A --> B",
            "```",
            "",
            "## Closed **ATX** heading ##",
            "",
            "```mermaid",
            "flowchart TD",
            "C --> D",
            "```",
        ]
    )

    assert [title for title, _line, _code in _extract(markdown)] == ["Setext title", "Closed ATX heading"]


def test_only_blocks_the_preview_draws_as_diagrams_are_exported() -> None:
    # The preview draws a fence when its first info word starts with "mermaid" (case-sensitive).
    markdown = "".join(
        f"```{info}\nflowchart TD\nA --> B\n```\n\n" for info in ("mermaid", "mermaid title=x", "Mermaid", "mmd", "text")
    )

    assert [line for _title, line, _code in _extract(markdown)] == [2, 7]


def test_unclosed_fence_runs_to_the_end_of_the_document() -> None:
    assert _extract("```mermaid\nflowchart TD\nA --> B\n") == [("diagram-1", 2, "flowchart TD\nA --> B")]
