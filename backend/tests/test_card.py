import pytest

from app.domain.card import card_tags_for, known_facts, read_minutes_for, tldr_for
from app.domain.entities import RawItemRecord, utc_now
from app.domain.enums import ItemKind, ProcessingStatus, SourceType


def _raw(source_type=SourceType.ARXIV, title="A title", extract="", **kwargs) -> RawItemRecord:
    return RawItemRecord(
        id="r1",
        source_name="Src",
        source_type=source_type,
        title=title,
        url="https://example.com/x",
        extracted_content=extract,
        content_hash="h",
        processing_status=ProcessingStatus.COLLECTED,
        collected_at=utc_now(),
        **kwargs,
    )


def test_paper_tldr_prefers_the_hf_ai_summary():
    raw = _raw(
        SourceType.HF_DAILY_PAPERS,
        extract="Long abstract. It goes on. And on.",
        extra={"hf_ai_summary": "A new way to train agents that halves the compute."},
    )
    assert tldr_for(raw) == "A new way to train agents that halves the compute."


def test_other_items_use_the_first_sentence_capped_at_25_words():
    raw = _raw(extract="We present a small model. It is fast and cheap to run on a laptop.")
    assert tldr_for(raw) == "We present a small model."
    long = _raw(extract=" ".join(["word"] * 60) + ".")
    out = tldr_for(long)
    assert out.endswith("…") and len(out.split()) == 25


@pytest.mark.parametrize(
    "extract",
    ["", "Link to https://example.com/story", "Short.", "A title."],
)
def test_no_tldr_when_the_text_says_nothing(extract):
    assert tldr_for(_raw(extract=extract)) == ""


def test_read_minutes_is_words_over_200_and_at_least_one():
    assert read_minutes_for(_raw(extract="word " * 10)) == 1
    assert read_minutes_for(_raw(extract="word " * 450)) == 3


def test_card_tags_drop_noise_and_cap_at_three():
    raw = _raw(
        SourceType.HF_MODELS,
        tags=["transformers", "safetensors", "license:mit", "qwen", "moe", "vision", "extra"],
        extra={"pipeline_tag": "image-text-to-text"},
    )
    assert card_tags_for(raw) == ["image-text-to-text", "qwen", "moe"]


def test_known_facts_come_from_the_items_own_metadata():
    paper = _raw(
        SourceType.HF_DAILY_PAPERS,
        metrics={"upvotes": 14.0},
        extra={"authors": "A, B", "github_repo": "https://github.com/x/y"},
    )
    assert known_facts(paper) == {
        "Authors": "A, B",
        "Upvotes": "14",
        "Code": "https://github.com/x/y",
    }
    repo = _raw(SourceType.GITHUB_SEARCH, metrics={"stars": 12345.0}, tags=["rag", "llm"])
    assert known_facts(repo, ItemKind.REPO) == {"Stars": "12,345", "Topics": "rag, llm"}
