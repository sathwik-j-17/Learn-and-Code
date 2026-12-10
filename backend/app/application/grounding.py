"""Make sure we have enough source text before spending LLM tokens on an item."""

import logging

from app.domain.entities import RawItemRecord
from app.domain.ports import ArticleFetcher, RawItemRepository

logger = logging.getLogger(__name__)


async def ensure_article_text(
    raw: RawItemRecord,
    raw_items: RawItemRepository,
    fetcher: ArticleFetcher | None,
    min_chars: int,
) -> RawItemRecord:
    """Fetch and cache the article body once when the stored extract is too thin.

    Some feeds (HF blog RSS, DeepMind RSS) only give a title. Fetching happens
    lazily, the first time someone opens or chats with the item, never at ingest.
    Failures are logged and ignored: we fall back to whatever extract we have.
    """
    if fetcher is None or raw.full_text or len(raw.extracted_content.strip()) >= min_chars:
        return raw
    try:
        body = (await fetcher.fetch_text(raw.url)).strip()
    except Exception as exc:  # noqa: BLE001
        logger.warning("article_fetch_failed item=%s url=%s error=%s", raw.id, raw.url, exc)
        return raw
    if body:
        await raw_items.set_full_text(raw.id, body)
        raw.full_text = body
    return raw
