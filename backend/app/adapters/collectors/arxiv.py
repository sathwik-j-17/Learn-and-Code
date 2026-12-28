"""arXiv API collector (Atom). Honors the ToU: at most 1 request every 3 seconds, HTTPS."""

import re
import xml.etree.ElementTree as ET
from collections.abc import Sequence

import httpx

from app.adapters.collectors.http import HttpFetcher, RateGate
from app.adapters.collectors.rss import ATOM, parse_datetime
from app.domain.entities import CollectedItem
from app.domain.enums import SourceType
from app.domain.hashing import content_hash
from app.domain.text import normalize_ws

ARXIV_API = "https://export.arxiv.org/api/query"
ARXIV_NS = "{http://arxiv.org/schemas/atom}"

# Shared across collector instances in this process: one connection, ≥3 s apart.
ARXIV_GATE = RateGate(min_interval_seconds=3.0)


class ArxivCollector:
    name = "arxiv"

    def __init__(
        self,
        http: HttpFetcher,
        categories: Sequence[str] = ("cs.AI", "cs.LG", "cs.CL"),
        limit: int = 15,
        gate: RateGate | None = None,
    ) -> None:
        self._http = http
        self._categories = [c.strip() for c in categories if c.strip()]
        self._limit = limit
        self._gate = gate or ARXIV_GATE

    async def collect(self) -> Sequence[CollectedItem]:
        query = " OR ".join(f"cat:{c}" for c in self._categories)
        await self._gate.wait()
        xml_text = await self._http.get_text(
            ARXIV_API,
            {
                "search_query": query,
                "sortBy": "submittedDate",
                "sortOrder": "descending",
                "max_results": self._limit,
            },
        )
        return self.parse(xml_text)

    def parse(self, xml_text: str) -> list[CollectedItem]:
        root = ET.fromstring(xml_text.encode("utf-8"))
        items: list[CollectedItem] = []
        for entry in root.findall(f"{ATOM}entry"):
            raw_id = (entry.findtext(f"{ATOM}id") or "").strip()
            title = normalize_ws(entry.findtext(f"{ATOM}title") or "")
            if not raw_id or not title:
                continue
            arxiv_id = raw_id.rsplit("/abs/", 1)[-1]
            base_id = re.sub(r"v\d+$", "", arxiv_id)
            url = f"https://arxiv.org/abs/{base_id}"
            abstract = normalize_ws(entry.findtext(f"{ATOM}summary") or "")
            authors = [
                normalize_ws(a.findtext(f"{ATOM}name") or "")
                for a in entry.findall(f"{ATOM}author")
            ]
            categories = [c.get("term", "") for c in entry.findall(f"{ATOM}category")]
            extra = {"arxiv_id": base_id, "pdf_url": f"https://arxiv.org/pdf/{base_id}"}
            if authors:
                extra["authors"] = ", ".join(authors[:6]) + (" et al." if len(authors) > 6 else "")
            items.append(
                CollectedItem(
                    source_name="arXiv",
                    source_type=SourceType.ARXIV,
                    title=title,
                    url=url,
                    extracted_content=abstract,
                    published_at=parse_datetime(entry.findtext(f"{ATOM}published")),
                    content_hash=content_hash(url, title, abstract),
                    external_id=base_id,
                    tags=[c for c in categories if c][:5],
                    extra=extra,
                )
            )
            if len(items) >= self._limit:
                break
        return items


_BASE_ID = re.compile(r"[0-9]{4}\.[0-9]{4,5}")


async def fetch_arxiv_by_id(
    http: HttpFetcher, arxiv_id: str, gate: RateGate | None = None
) -> CollectedItem | None:
    """One paper by its base id. Only the fixed arXiv API is called.

    Returns None when arXiv has no such paper. arXiv reports bad ids as an Atom entry
    titled "Error" whose id is an ``/api/errors`` URL, so only an exact id match counts.
    """
    if not _BASE_ID.fullmatch(arxiv_id):
        raise ValueError("Not a base arXiv id")
    await (gate or ARXIV_GATE).wait()
    try:
        xml_text = await http.get_text(ARXIV_API, {"id_list": arxiv_id, "max_results": 1})
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 400:
            return None
        raise
    for item in ArxivCollector(http, limit=5).parse(xml_text):
        if item.external_id == arxiv_id:
            return item
    return None
