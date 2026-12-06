from datetime import datetime, timedelta, timezone

from app.domain.entities import CollectedItem
from app.domain.enums import SourceType
from app.domain.hashing import content_hash


def stub_item(
    *,
    source_name: str,
    source_type: SourceType,
    title: str,
    url: str,
    extracted_content: str,
    hours_ago: int = 6,
    external_id: str = "",
) -> CollectedItem:
    published = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
    digest = content_hash(url, title, extracted_content)
    return CollectedItem(
        source_name=source_name,
        source_type=source_type,
        title=title,
        url=url,
        extracted_content=extracted_content,
        published_at=published,
        content_hash=digest,
        external_id=external_id or url,
    )
