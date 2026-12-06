from app.adapters.persistence.documents import DiscoveryDocument, RawItemDocument
from app.domain.entities import RankedDiscovery, RawItemRecord


def raw_doc_to_entity(doc: RawItemDocument) -> RawItemRecord:
    return RawItemRecord(
        id=str(doc.id),
        source_name=doc.source_name,
        source_type=doc.source_type,
        title=doc.title,
        url=doc.url,
        extracted_content=doc.extracted_content,
        content_hash=doc.content_hash,
        processing_status=doc.processing_status,
        collected_at=doc.collected_at,
        published_at=doc.published_at,
        external_id=doc.external_id,
    )


def discovery_doc_to_entity(doc: DiscoveryDocument) -> RankedDiscovery:
    return RankedDiscovery(
        id=str(doc.id),
        raw_item_id=doc.raw_item_id,
        title=doc.title,
        summary_30s=doc.summary_30s,
        problem=doc.problem,
        how_it_works=doc.how_it_works,
        why_it_matters=doc.why_it_matters,
        who_should_care=doc.who_should_care,
        category=doc.category,
        deep_dive=doc.deep_dive,
        uncertainty_notes=doc.uncertainty_notes,
        relevance_score=doc.relevance_score,
        rank_score=doc.rank_score,
        source_name=doc.source_name,
        source_type=doc.source_type,
        source_url=doc.source_url,
        source_links=list(doc.source_links),
        model=doc.model,
        prompt_version=doc.prompt_version,
        generated_at=doc.generated_at,
        published_at=doc.published_at,
    )
