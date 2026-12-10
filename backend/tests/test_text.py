from app.domain.text import ai_relevance, chunk_text, make_snippet, strip_html


def test_strip_html_keeps_text_and_drops_scripts():
    html = "<p>Hello <b>world</b></p><script>alert(1)</script><p>Second &amp; last</p>"
    assert strip_html(html) == "Hello world\nSecond & last"


def test_make_snippet_cuts_at_sentence():
    text = "First sentence here. " * 30
    snippet = make_snippet(text, max_chars=60)
    assert snippet.endswith(".")
    assert len(snippet) <= 60


def test_make_snippet_short_text_unchanged():
    assert make_snippet("  short   text ") == "short text"


def test_ai_relevance_strong_vs_weak():
    assert ai_relevance("New open LLM beats GPT") >= 0.5
    assert ai_relevance("A new business model for bakeries") < 0.4
    assert ai_relevance("") == 0.0


def test_chunk_text_overlaps():
    text = " ".join(f"word{i}" for i in range(2000))
    chunks = chunk_text(text, chunk_chars=1000, overlap_chars=200)
    assert len(chunks) > 1
    assert all(len(c) <= 1000 for c in chunks)
    assert chunks[0][-50:].split()[-1] in chunks[1]
