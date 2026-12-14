"""Rules-based metadata for search: model names, organisations and topics (no LLM).

Stored as a comma-separated string in extra["keywords"] so it is covered by the Mongo
text index without a schema change.
"""

import re
from urllib.parse import urlparse

_MODEL = re.compile(
    r"\b(gpt-?(?:oss|4o|4\.1|4|5|3\.5)|o[134](?:-mini)?|llama[\s-]?\d(?:\.\d)?|llama|qwen\d?(?:\.\d)?|"
    r"gemma[\s-]?\d?|gemini(?:[\s-]\d(?:\.\d)?)?|claude|mistral|mixtral|phi-?\d|"
    r"deepseek(?:-[rv]\d)?|grok-?\d?|olmo|falcon|bert|whisper|stable[\s-]diffusion|flux|"
    r"kimi|glm-?\d?)\b",
    re.IGNORECASE,
)
_ORGS = {
    "openai": "OpenAI",
    "anthropic": "Anthropic",
    "google": "Google",
    "deepmind": "DeepMind",
    "meta": "Meta",
    "microsoft": "Microsoft",
    "nvidia": "NVIDIA",
    "mistral": "Mistral AI",
    "hugging face": "Hugging Face",
    "huggingface": "Hugging Face",
    "alibaba": "Alibaba",
    "deepseek": "DeepSeek",
    "xai": "xAI",
    "cohere": "Cohere",
    "apple": "Apple",
    "amazon": "Amazon",
    "ai2": "AI2",
    "allenai": "AI2",
    "stability": "Stability AI",
    "qwen": "Alibaba",
}
_TOPICS = {
    "rag": "rag",
    "retrieval": "rag",
    "agent": "agents",
    "agents": "agents",
    "mcp": "mcp",
    "fine-tuning": "fine-tuning",
    "finetuning": "fine-tuning",
    "lora": "fine-tuning",
    "vector database": "vector-db",
    "embedding": "embeddings",
    "embeddings": "embeddings",
    "benchmark": "evaluation",
    "benchmarks": "evaluation",
    "eval": "evaluation",
    "reasoning": "reasoning",
    "diffusion": "image-generation",
    "speech": "speech",
    "multimodal": "multimodal",
    "quantization": "quantization",
    "inference": "inference",
    "safety": "safety",
}
_VECTOR_DBS = ("qdrant", "weaviate", "milvus", "pgvector", "chroma", "faiss", "pinecone")


def extract_keywords(
    title: str, text: str = "", url: str = "", tags: list[str] | None = None
) -> list[str]:
    blob = f"{title} {text[:1500]}"
    low = blob.lower()
    found: list[str] = []

    def add(value: str) -> None:
        v = value.strip().lower().replace(" ", "-")
        if v and v not in found:
            found.append(v)

    for m in _MODEL.finditer(blob):
        add(m.group(1))
    for key, org in _ORGS.items():
        if re.search(rf"\b{re.escape(key)}\b", low):
            add(org)
    for key, topic in _TOPICS.items():
        if re.search(rf"\b{re.escape(key)}\b", low):
            add(topic)
    for db in _VECTOR_DBS:
        if db in low:
            add(db)
            add("vector-db")
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    path = [p for p in parsed.path.split("/") if p]
    if host in {"huggingface.co", "github.com"} and path:
        owner = path[1] if path[0] in {"datasets", "spaces"} and len(path) > 1 else path[0]
        if owner not in {"papers", "blog", "datasets", "spaces"}:
            add(owner)
    for tag in tags or []:
        if tag.startswith("license:"):
            add(tag)
    return found[:20]


def with_keywords(
    extra: dict[str, str], title: str, text: str, url: str, tags: list[str]
) -> dict[str, str]:
    keywords = extract_keywords(title, text, url, tags)
    return {**extra, "keywords": ",".join(keywords)} if keywords else dict(extra)
