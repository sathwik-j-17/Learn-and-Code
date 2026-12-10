"""Pure text helpers: HTML stripping, extractive snippets, AI-relevance keywords.

No network, no LLM. Used by collectors (to normalise source text), by the feed
(card snippets) and by chat grounding (chunking).
"""

import html
import re
from html.parser import HTMLParser

_WS = re.compile(r"\s+")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


class _TextExtractor(HTMLParser):
    _SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "form"}
    _BLOCK = {"p", "div", "li", "br", "h1", "h2", "h3", "h4", "h5", "h6", "section", "tr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):  # noqa: ANN001
        if tag in self._SKIP:
            self._skip_depth += 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):  # noqa: ANN001
        if tag in self._SKIP and self._skip_depth:
            self._skip_depth -= 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):  # noqa: ANN001
        if not self._skip_depth:
            self.parts.append(data)


def strip_html(value: str) -> str:
    """Convert an HTML fragment to readable plain text (paragraph breaks kept)."""
    if not value:
        return ""
    if "<" not in value:
        return normalize_ws(html.unescape(value))
    parser = _TextExtractor()
    try:
        parser.feed(value)
        parser.close()
    except Exception:  # noqa: BLE001 - malformed HTML falls back to regex strip
        return normalize_ws(re.sub(r"<[^>]+>", " ", html.unescape(value)))
    text = "".join(parser.parts)
    lines = [normalize_ws(line) for line in text.split("\n")]
    return "\n".join(line for line in lines if line)


def normalize_ws(value: str) -> str:
    return _WS.sub(" ", value or "").strip()


def make_snippet(text: str, max_chars: int = 280) -> str:
    """Extractive teaser: first sentences of the source text, cut at a word boundary."""
    clean = normalize_ws(text)
    if len(clean) <= max_chars:
        return clean
    out = ""
    for sentence in _SENTENCE_END.split(clean):
        candidate = f"{out} {sentence}".strip()
        if len(candidate) > max_chars:
            break
        out = candidate
    if not out:
        out = clean[:max_chars].rsplit(" ", 1)[0]
        return out.rstrip(",;:") + "…"
    return out


STRONG_AI_KEYWORDS = (
    "ai",
    "a.i.",
    "llm",
    "llms",
    "gpt",
    "genai",
    "generative",
    "machine learning",
    "deep learning",
    "transformer",
    "transformers",
    "diffusion",
    "agentic",
    "ai agent",
    "ai agents",
    "rag",
    "embedding",
    "embeddings",
    "fine-tune",
    "fine-tuning",
    "finetune",
    "finetuning",
    "openai",
    "anthropic",
    "claude",
    "chatgpt",
    "gemini",
    "gemma",
    "llama",
    "mistral",
    "qwen",
    "deepseek",
    "hugging face",
    "huggingface",
    "mcp",
    "chatbot",
    "multimodal",
    "reinforcement learning",
    "language model",
    "language models",
    "vision-language",
    "copilot",
    "neural network",
    "neural networks",
)
WEAK_AI_KEYWORDS = (
    "model",
    "models",
    "agent",
    "agents",
    "inference",
    "reasoning",
    "retrieval",
    "prompt",
    "prompts",
    "neural",
    "training",
    "dataset",
    "benchmark",
    "gpu",
    "robotics",
)


def _keyword_re(words: tuple[str, ...]) -> re.Pattern[str]:
    alternatives = "|".join(re.escape(k) for k in sorted(words, key=len, reverse=True))
    return re.compile(r"(?<![a-z0-9])(" + alternatives + r")(?![a-z0-9])")


_STRONG_RE = _keyword_re(STRONG_AI_KEYWORDS)
_WEAK_RE = _keyword_re(WEAK_AI_KEYWORDS)


def ai_relevance(*texts: str) -> float:
    """Cheap 0..1 AI-relevance score from keyword hits (no LLM).

    One strong keyword (``llm``, ``openai``, ``machine learning``...) scores 0.5;
    generic words such as ``model`` or ``agent`` only add 0.2 each, so a
    "business model" story alone stays below the 0.4 relevance gate.
    """
    blob = " ".join(t for t in texts if t).lower()
    if not blob:
        return 0.0
    strong = {m.group(1) for m in _STRONG_RE.finditer(blob)}
    weak = {m.group(1) for m in _WEAK_RE.finditer(blob)}
    return round(min(1.0, 0.5 * len(strong) + 0.2 * len(weak)), 2)


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def chunk_text(text: str, chunk_chars: int = 3200, overlap_chars: int = 400) -> list[str]:
    """Split text into overlapping chunks (~800 tokens at ~4 chars/token)."""
    clean = (text or "").strip()
    if not clean:
        return []
    if len(clean) <= chunk_chars:
        return [clean]
    chunks: list[str] = []
    start = 0
    step = max(1, chunk_chars - overlap_chars)
    while start < len(clean):
        end = min(len(clean), start + chunk_chars)
        if end < len(clean):
            space = clean.rfind(" ", start + step // 2, end)
            if space > start:
                end = space
        chunks.append(clean[start:end].strip())
        if end >= len(clean):
            break
        start = max(end - overlap_chars, start + 1)
    return [c for c in chunks if c]
