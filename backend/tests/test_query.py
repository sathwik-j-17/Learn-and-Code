import pytest

from app.domain.query import parse_query


def test_question_words_are_ignored_and_reported():
    parsed = parse_query("how does RAG work")
    assert parsed.terms == ("rag",)
    assert set(parsed.ignored) >= {"how", "does", "work"}
    assert parsed.is_question


def test_quoted_phrases_are_kept_whole():
    parsed = parse_query('latest "vector database" papers')
    assert parsed.phrases == ("vector database",)
    assert parsed.recent and "latest" not in parsed.terms
    assert parsed.terms == ("papers",)
    assert parsed.preferred_kinds == {"paper"}
    assert "vector database" in parsed.search_text


def test_intent_words_become_flags_not_terms():
    parsed = parse_query("best small open model for coding")
    assert parsed.popular and not parsed.recent
    assert parsed.terms == ("small", "open", "model", "coding")
    assert parsed.preferred_kinds == {"model"}


def test_only_filler_falls_back_to_the_plain_words():
    parsed = parse_query("how does it work")
    assert parsed.terms == ("how", "does", "it", "work")
    assert not parsed.is_empty and parsed.ignored == ()


def test_terms_are_capped_and_deduplicated():
    parsed = parse_query("rag rag " + " ".join(f"word{i}" for i in range(20)))
    assert parsed.terms.count("rag") == 1 and len(parsed.terms) == 8


@pytest.mark.parametrize("raw", ["", "  ", "?", '""'])
def test_empty_queries_are_empty(raw):
    assert parse_query(raw).is_empty
