"""Understand a search box entry without any model: pure rules, no network.

"how does RAG work" -> terms [rag] (the filler words are ignored and reported back).
"latest "vector database" papers" -> phrase, recent intent, soft preference for papers.
"""

import re
from dataclasses import dataclass, field

from app.domain.text import tokenize

MAX_TERMS = 8
MAX_PHRASES = 2

# Words that say how the reader is asking, not what they are looking for. "model", "ai",
# "agent" and similar content words are deliberately NOT here: they are handled by IDF
# weighting at ranking time, because in a library of AI posts they carry little weight.
STOP_WORDS = frozenset(
    """
    a an the and or but nor so of to in on at by for from with without about into over under
    as is are was were be been being am do does did done doing have has had having can could
    should would will shall may might must i me my we our you your he she it its they them
    their this that these those there here what which who whom whose when where why how
    show tell give find get want need looking look please me us any some more most much many
    very really just also than then too not no yes if else up down out off again once
    work works working use used using explain explained vs versus etc
    """.split()
)

RECENT_WORDS = frozenset(
    {"latest", "new", "newest", "recent", "recently", "today", "current", "now", "fresh"}
)
POPULAR_WORDS = frozenset({"best", "top", "popular", "trending", "famous", "hot"})
QUESTION_STARTS = frozenset(
    {"what", "why", "how", "when", "where", "who", "which", "can", "could", "does", "do", "is",
     "are", "should", "explain", "compare", "difference"}
)  # fmt: skip

# Words that hint at a type. Soft: they raise matching items, they never filter.
KIND_WORDS = {
    "paper": "paper", "papers": "paper", "arxiv": "paper", "research": "paper",
    "model": "model", "models": "model", "checkpoint": "model", "checkpoints": "model",
    "repo": "repo", "repos": "repo", "repository": "repo", "repositories": "repo",
    "github": "repo", "library": "repo", "libraries": "repo",
    "news": "news", "blog": "news", "announcement": "news", "announcements": "news",
    "discussion": "discussion", "discussions": "discussion", "hn": "discussion",
}  # fmt: skip

_PHRASE = re.compile(r'"([^"]{2,80})"')


@dataclass(frozen=True)
class ParsedQuery:
    raw: str
    terms: tuple[str, ...]
    phrases: tuple[str, ...] = ()
    ignored: tuple[str, ...] = ()
    recent: bool = False
    popular: bool = False
    is_question: bool = False
    preferred_kinds: frozenset[str] = field(default_factory=frozenset)

    @property
    def search_text(self) -> str:
        """What to hand a text index: the terms plus the words of any phrases."""
        words = list(self.terms)
        for phrase in self.phrases:
            words.extend(w for w in tokenize(phrase) if w not in words)
        return " ".join(words)

    @property
    def is_empty(self) -> bool:
        return not self.terms and not self.phrases


def parse_query(raw: str) -> ParsedQuery:
    text = (raw or "").strip()[:200]
    phrases = tuple(
        dict.fromkeys(" ".join(tokenize(m)) for m in _PHRASE.findall(text) if tokenize(m))
    )[:MAX_PHRASES]
    rest = _PHRASE.sub(" ", text)
    words = tokenize(rest)
    first = words[0] if words else ""
    is_question = text.rstrip().endswith("?") or (len(words) >= 3 and first in QUESTION_STARTS)

    terms: list[str] = []
    ignored: list[str] = []
    recent = popular = False
    kinds: set[str] = set()
    for word in words:
        if word in RECENT_WORDS:
            recent = True
            ignored.append(word)
            continue
        if word in POPULAR_WORDS:
            popular = True
            ignored.append(word)
            continue
        if word in STOP_WORDS or len(word) == 1:
            ignored.append(word)
            continue
        if word in KIND_WORDS:
            kinds.add(KIND_WORDS[word])
        if word not in terms:
            terms.append(word)

    if not terms and not phrases:
        # Nothing but filler ("how does it work"): fall back to the plain words.
        terms = list(dict.fromkeys(w for w in words if len(w) > 1))
        ignored = []
        recent = popular = False
    return ParsedQuery(
        raw=text,
        terms=tuple(terms[:MAX_TERMS]),
        phrases=phrases,
        ignored=tuple(dict.fromkeys(ignored)),
        recent=recent,
        popular=popular,
        is_question=is_question,
        preferred_kinds=frozenset(kinds),
    )
