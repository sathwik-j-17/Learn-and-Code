"""Minimal RSS 2.0 / Atom parser (stdlib only) and a generic RSS collector."""

import logging
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from app.adapters.collectors.http import HttpFetcher
from app.domain.entities import CollectedItem
from app.domain.enums import SourceType
from app.domain.hashing import content_hash
from app.domain.text import ai_relevance, strip_html

logger = logging.getLogger(__name__)

ATOM = "{http://www.w3.org/2005/Atom}"
AI_RELEVANCE_GATE = 0.4


@dataclass
class FeedEntry:
    title: str
    link: str
    summary: str = ""
    published: datetime | None = None
    categories: list[str] = field(default_factory=list)
    guid: str = ""


def parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    value = value.strip()
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _text(node: ET.Element | None) -> str:
    return (node.text or "").strip() if node is not None else ""


def parse_feed(xml_text: str) -> list[FeedEntry]:
    root = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    entries: list[FeedEntry] = []
    if root.tag == f"{ATOM}feed":
        for entry in root.findall(f"{ATOM}entry"):
            link = ""
            for link_el in entry.findall(f"{ATOM}link"):
                if link_el.get("rel", "alternate") == "alternate":
                    link = link_el.get("href", "")
                    break
            entries.append(
                FeedEntry(
                    title=_text(entry.find(f"{ATOM}title")),
                    link=link,
                    summary=_text(entry.find(f"{ATOM}summary"))
                    or _text(entry.find(f"{ATOM}content")),
                    published=parse_datetime(
                        _text(entry.find(f"{ATOM}published"))
                        or _text(entry.find(f"{ATOM}updated"))
                    ),
                    categories=[c.get("term", "") for c in entry.findall(f"{ATOM}category")],
                    guid=_text(entry.find(f"{ATOM}id")),
                )
            )
        return entries

    for item in root.iter("item"):
        entries.append(
            FeedEntry(
                title=_text(item.find("title")),
                link=_text(item.find("link")),
                summary=_text(item.find("description")),
                published=parse_datetime(_text(item.find("pubDate"))),
                categories=[_text(c) for c in item.findall("category") if _text(c)],
                guid=_text(item.find("guid")),
            )
        )
    return entries


class RssCollector:
    """Collector for any RSS/Atom feed (lab blogs, HF blog).

    ``require_ai=True`` keeps only entries that pass the keyword AI-relevance gate,
    for mixed-topic feeds such as Google Research or Meta Engineering.
    """

    def __init__(
        self,
        *,
        name: str,
        source_name: str,
        source_type: SourceType,
        feed_url: str,
        http: HttpFetcher,
        limit: int = 15,
        require_ai: bool = False,
    ) -> None:
        self.name = name
        self.source_name = source_name
        self.source_type = source_type
        self.feed_url = feed_url
        self._http = http
        self._limit = limit
        self._require_ai = require_ai

    async def collect(self) -> Sequence[CollectedItem]:
        xml_text = await self._http.get_text(self.feed_url)
        return self.parse(xml_text)

    def parse(self, xml_text: str) -> list[CollectedItem]:
        items: list[CollectedItem] = []
        for entry in parse_feed(xml_text):
            if not entry.title or not entry.link:
                continue
            summary = strip_html(entry.summary)
            # Some feeds (Google Research) put the category name in <description>.
            if summary in entry.categories:
                summary = ""
            if self._require_ai and ai_relevance(
                entry.title, summary, " ".join(entry.categories)
            ) < AI_RELEVANCE_GATE:
                continue
            title = strip_html(entry.title)
            items.append(
                CollectedItem(
                    source_name=self.source_name,
                    source_type=self.source_type,
                    title=title,
                    url=entry.link,
                    extracted_content=summary,
                    published_at=entry.published,
                    content_hash=content_hash(entry.link, title, summary),
                    external_id=entry.guid or entry.link,
                    tags=entry.categories[:6],
                )
            )
            if len(items) >= self._limit:
                break
        return items
