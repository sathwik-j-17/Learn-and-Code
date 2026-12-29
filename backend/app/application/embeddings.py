"""Versioned retrieval representations. Mongo owns original text and passage boundaries."""

import hashlib
import re
from dataclasses import dataclass

from app.domain.entities import RawItemRecord

# The retired demo collectors persisted these URLs alongside real reader content.
DEMO_URLS = (
    "https://github.com/acme/agent-harness",
    "https://www.anthropic.com/news/computer-use-stub",
    "https://openai.com/index/structured-outputs-stub",
    "https://news.ycombinator.com/item?id=stub-mcp-notes",
)


@dataclass(frozen=True)
class Passage:
    section: str
    start: int
    end: int
    text: str


def embedding_text(raw: RawItemRecord) -> str:
    parts = [
        raw.title,
        " ".join(raw.tags),
        raw.extra.get("keywords", ""),
        raw.extracted_content or raw.full_text,
    ]
    return "\n".join(p.strip() for p in parts if p.strip())[:3200]


def revision(raw: RawItemRecord) -> str:
    data = [
        embedding_text(raw),
        raw.full_text or raw.extracted_content,
        raw.source_type.value,
        raw.origin,
        raw.content_hash,
        str(raw.published_at or raw.collected_at),
    ]
    return hashlib.sha256("\0".join(data).encode()).hexdigest()


def passages(raw: RawItemRecord, target: int = 512, overlap: int = 64) -> list[Passage]:
    """Split at headings and paragraphs, counting lexical tokens without remote tokenizers."""
    if not 0 <= overlap < target:
        raise ValueError("overlap must be smaller than target")
    body = raw.full_text or raw.extracted_content
    if len(body) <= 1400:
        return []
    starts = (
        [0]
        + [
            m.start()
            for m in re.finditer(
                r"(?m)^(?:#{1,6} |\d+(?:\.\d+)*\.? [A-Z]|Abstract$|Conclusion$)", body
            )
            if m.start()
        ]
        + [len(body)]
    )
    result = []
    for left, right in zip(starts, starts[1:], strict=False):
        section = body[left:right]
        heading = section.partition("\n")[0].strip("# ")[:120] if "\n" in section else ""
        tokens = list(re.finditer(r"\w{1,32}|[^\w\s]", section))
        i = 0
        while i < len(tokens):
            j = min(i + target, len(tokens))
            while j > i + 1 and tokens[j - 1].end() - tokens[i].start() > 3200:
                j -= 1
            if j < len(tokens):
                for k in range(j, i + (j - i) // 2, -1):
                    if "\n\n" in section[tokens[k - 1].end() : tokens[k].start()]:
                        j = k
                        break
            start, end = left + tokens[i].start(), left + tokens[j - 1].end()
            result.append(Passage(heading, start, end, body[start:end]))
            if j == len(tokens):
                break
            i = j - min(overlap, (j - i) // 3)
    return result
