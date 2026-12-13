from app.domain.metadata import extract_keywords, with_keywords


def test_extracts_models_orgs_topics_and_owner():
    keywords = extract_keywords(
        "Meta releases Llama 4 with a RAG cookbook",
        "Benchmarks against Qwen3 and GPT-4o; stores vectors in pgvector.",
        "https://huggingface.co/meta-llama/Llama-4-Scout",
        ["license:llama4", "text-generation"],
    )
    for expected in (
        "llama-4",
        "qwen3",
        "gpt-4o",
        "meta",
        "rag",
        "evaluation",
        "pgvector",
        "vector-db",
        "meta-llama",
        "license:llama4",
    ):
        assert expected in keywords, expected


def test_github_and_dataset_owners():
    assert "ollama" in extract_keywords("ollama/ollama", url="https://github.com/ollama/ollama")
    owner = extract_keywords("x", url="https://huggingface.co/datasets/allenai/dolma")
    assert "allenai" in owner


def test_with_keywords_keeps_extra_and_skips_empty():
    assert with_keywords({"a": "1"}, "Untitled note", "", "", []) == {"a": "1"}
    extra = with_keywords({"a": "1"}, "Claude agents", "", "", [])
    assert extra["a"] == "1" and "claude" in extra["keywords"].split(",")
