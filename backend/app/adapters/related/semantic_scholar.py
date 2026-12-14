"""Related papers from the Semantic Scholar Recommendations API (optional).

Off unless SEMANTIC_SCHOLAR_API_KEY is set: the keyless shared pool answers 429 too often to
rely on, and a free key (about 1 request a second) comes from Semantic Scholar's request form.
The key is sent only in the x-api-key header. Calls are paced to one a second and counted
against a daily cap.
"""

from dataclasses import dataclass

import httpx

from app.adapters.collectors.http import DEFAULT_USER_AGENT, RateGate
from app.application.quota import Allowance
from app.domain.text import normalize_ws

S2_RECOMMENDATIONS = "https://api.semanticscholar.org/recommendations/v1/papers/forpaper"
S2_FIELDS = "title,url,year,citationCount,tldr"


@dataclass(frozen=True)
class RelatedPaper:
    title: str
    url: str
    year: int | None = None
    citations: int | None = None
    tldr: str = ""


class SemanticScholarClient:
    def __init__(
        self,
        api_key: str,
        allowance: Allowance,
        timeout_seconds: float = 8.0,
        gate: RateGate | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self._allowance = allowance
        self._timeout = timeout_seconds
        self._gate = gate or RateGate(1.1)  # free key: 1 request per second
        self._transport = transport

    async def related(self, arxiv_id: str, limit: int = 5) -> list[RelatedPaper]:
        await self._allowance.take(1)  # raises QuotaExceededError at the cap
        await self._gate.wait()
        async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
            response = await client.get(
                f"{S2_RECOMMENDATIONS}/arXiv:{arxiv_id}",
                params={"limit": limit, "fields": S2_FIELDS},
                headers={"x-api-key": self._api_key, "User-Agent": DEFAULT_USER_AGENT},
            )
        if response.status_code == 404:
            return []  # Semantic Scholar does not know this paper (yet)
        response.raise_for_status()
        return parse_related(response.json(), limit)


def parse_related(payload: dict, limit: int) -> list[RelatedPaper]:
    papers: list[RelatedPaper] = []
    for row in (payload or {}).get("recommendedPapers") or []:
        title = normalize_ws(str(row.get("title") or ""))
        url = str(row.get("url") or "").strip()
        if not title or not url.startswith("https://"):
            continue
        tldr = row.get("tldr")
        year = row.get("year")
        citations = row.get("citationCount")
        papers.append(
            RelatedPaper(
                title=title,
                url=url,
                year=year if isinstance(year, int) else None,
                citations=citations if isinstance(citations, int) else None,
                tldr=normalize_ws(str(tldr.get("text") or "")) if isinstance(tldr, dict) else "",
            )
        )
        if len(papers) >= limit:
            break
    return papers
