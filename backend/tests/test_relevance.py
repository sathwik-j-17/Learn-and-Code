from datetime import timedelta

import pytest

from app.domain.entities import RawItemRecord, utc_now
from app.domain.enums import ProcessingStatus, SourceType
from app.domain.query import parse_query
from app.domain.relevance import rank_candidates, stem, token_quality

NOW = utc_now()


def _item(
    item_id: str,
    title: str,
    extract: str = "",
    *,
    source=SourceType.ARXIV,
    days_old: float = 1,
    tags=(),
) -> RawItemRecord:
    return RawItemRecord(
        id=item_id,
        source_name="s",
        source_type=source,
        title=title,
        url=f"https://e.com/{item_id}",
        extracted_content=extract,
        content_hash=item_id,
        processing_status=ProcessingStatus.COLLECTED,
        collected_at=NOW - timedelta(days=days_old),
        published_at=NOW - timedelta(days=days_old),
        tags=list(tags),
    )


def _ids(query: str, items, **kwargs) -> list[str]:
    hits = rank_candidates(parse_query(query), items, now=NOW, **kwargs)
    return [h.record.id for h in hits]


FILLER = [
    _item(f"f{i}", f"Generation of thing {i}", "Image generation with diffusion.")
    for i in range(8)
]


def test_a_question_finds_the_topic_not_the_filler_words():
    items = [
        _item(
            "rag-repo",
            "acme/rag-toolkit",
            "A RAG pipeline you can run locally.",
            source=SourceType.GITHUB_SEARCH,
        ),
        _item("rag-paper", "Better retrieval", "We improve RAG with reranking."),
        _item("tree", "Anatomical tree modelling", "How the airway tree works in practice."),
    ]
    assert _ids("how does RAG work", items) == ["rag-repo", "rag-paper"]


def test_all_terms_come_before_some_terms_and_one_common_word_is_not_a_match():
    items = [
        _item("exact", "Retrieval augmented generation survey", "A survey."),
        _item("some", "Retrieval for chatbots", "Uses retrieval only."),
        *FILLER,
    ]
    ids = _ids("retrieval augmented generation", items)
    assert ids[0] == "exact"
    assert "some" in ids  # matches the rare term
    assert not any(i.startswith("f") for i in ids)  # 'generation' alone does not count


def test_part_of_a_name_matches():
    items = [
        _item("med", "MedGemma 2 from Google Research", "Medical model."),
        _item("x", "Unrelated"),
    ]
    assert _ids("gemma", items) == ["med"]


def test_matching_is_not_fooled_by_short_substrings():
    items = [_item("a", "Storage tricks", "How to use storage."), _item("b", "RAG basics", "")]
    assert _ids("rag", items) == ["b"]


def test_newer_beats_older_for_the_same_match_and_recent_intent_widens_the_gap():
    old = _item("old", "Qdrant tips", days_old=1318, source=SourceType.HACKER_NEWS)
    new = _item("new", "Qdrant 2 released", days_old=2, source=SourceType.HACKER_NEWS)
    assert _ids("qdrant", [old, new]) == ["new", "old"]
    hits = rank_candidates(parse_query("latest qdrant"), [old, new], now=NOW)
    plain = rank_candidates(parse_query("qdrant"), [old, new], now=NOW)
    assert hits[0].score - hits[1].score > plain[0].score - plain[1].score


def test_popularity_breaks_ties_more_with_popular_intent():
    a = _item("a", "Open model a", days_old=3)
    b = _item("b", "Open model b", days_old=3)
    engagement = {"a": 0.0, "b": 1.0}
    assert _ids("best open model", [a, b], engagement=engagement) == ["b", "a"]


def test_phrase_in_title_wins():
    items = [
        _item("p", "Notes on a vector database", ""),
        _item("t", "vector and database ideas", "vector database"),
    ]
    assert _ids('"vector database"', items)[0] == "p"


def test_hits_report_what_matched_and_where():
    items = [_item("m", "RAG toolkit", "retrieval", tags=["rag", "search"])]
    hit = rank_candidates(parse_query("rag retrieval"), items, now=NOW)[0]
    assert hit.full and set(hit.matched) == {"rag", "retrieval"}
    assert hit.matched_in == ["title", "tags", "text"]


def test_stemming_and_quality_helpers():
    assert stem("models") == "model" and stem("studies") == "study"
    assert token_quality("model", "models") == pytest.approx(0.9)
    assert token_quality("rag", "storage") == 0.0
    assert token_quality("gemma", "medgemma") == pytest.approx(0.6)
