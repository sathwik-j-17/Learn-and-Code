"""Rank search candidates in app code (no LLM, no index tricks).

Why not just trust the database text score: it ORs every word, matches only whole words and
knows nothing about how fresh or popular a post is. Here each query term is weighted by how
rare it is in the candidates (a word in 80% of posts is nearly worthless), matched against
the title, tags and text (whole word, stem, prefix, part of a name such as MedGemma),
and posts that match every term come before posts that match only some.
"""

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.domain.entities import RawItemRecord
from app.domain.enums import kind_for
from app.domain.query import ParsedQuery
from app.domain.text import tokenize

FIELD_WEIGHTS = {"title": 5.0, "tags": 3.0, "text": 1.0}
TEXT_CHARS = 1500
FRESHNESS_HALF_LIFE_DAYS = 30.0
PARTIAL_MIN_SHARE = 0.3  # a partial match must cover this share of the query's weight

_STEM_SUFFIXES = ("ing", "ies", "es", "ed", "s")


def stem(word: str) -> str:
    for suffix in _STEM_SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)] + ("y" if suffix == "ies" else "")
    return word


def token_quality(term: str, token: str) -> float:
    """How well one text token matches one query term (0 = not at all)."""
    if token == term:
        return 1.0
    if len(term) >= 3 and stem(token) == stem(term):
        return 0.9
    if len(term) >= 4:
        if token.startswith(term) or term.startswith(token) and len(token) >= 4:
            return 0.7
        if term in token:  # part of a longer name: gemma -> medgemma
            return 0.6
    return 0.0


@dataclass
class Hit:
    record: RawItemRecord
    score: float
    matched: list[str] = field(default_factory=list)
    matched_in: list[str] = field(default_factory=list)
    full: bool = False
    via: str = "keyword"  # keyword | meaning | both
    similarity: float = 0.0


def _fields(item: RawItemRecord) -> dict[str, list[str]]:
    keywords = item.extra.get("keywords", "").replace(",", " ")
    return {
        "title": tokenize(item.title),
        "tags": tokenize(" ".join(item.tags) + " " + keywords),
        "text": tokenize(item.extracted_content[:TEXT_CHARS]),
    }


def _term_quality(term: str, tokens: list[str]) -> float:
    return max((token_quality(term, t) for t in tokens), default=0.0)


def _age_days(item: RawItemRecord, now: datetime) -> float:
    when = item.published_at or item.collected_at
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, (now - when).total_seconds() / 86400.0)


def rank_candidates(
    parsed: ParsedQuery,
    candidates: Sequence[RawItemRecord],
    *,
    now: datetime,
    engagement: dict[str, float] | None = None,
    tier: dict[str, float] | None = None,
) -> list[Hit]:
    """Order candidates best first. `engagement` and `tier` map item id to a 0..1 signal."""
    if parsed.is_empty or not candidates:
        return []
    engagement = engagement or {}
    tier = tier or {}
    fields = {c.id: _fields(c) for c in candidates}
    terms = list(parsed.terms)

    # IDF over the candidates: rare terms decide, common ones barely count.
    n = len(candidates)
    weight: dict[str, float] = {}
    for term in terms:
        df = sum(
            1
            for c in candidates
            if any(_term_quality(term, toks) > 0 for toks in fields[c.id].values())
        )
        weight[term] = math.log((n + 1) / (df + 1)) + 1.0
    total_weight = sum(weight.values()) or 1.0

    raw_scores: dict[str, float] = {}
    hits: dict[str, Hit] = {}
    for item in candidates:
        per_field = fields[item.id]
        score = 0.0
        matched: list[str] = []
        matched_in: set[str] = set()
        matched_weight = 0.0
        for term in terms:
            qualities = {
                name: _term_quality(term, toks) * FIELD_WEIGHTS[name]
                for name, toks in per_field.items()
            }
            best = max(qualities.values())
            if best <= 0:
                continue
            others = sum(qualities.values()) - best
            score += weight[term] * (best + 0.2 * others)
            matched.append(term)
            matched_weight += weight[term]
            matched_in.update(name for name, q in qualities.items() if q > 0)
        phrase_ok = True
        phrase_hit = False
        title_l, text_l = item.title.lower(), item.extracted_content[:TEXT_CHARS].lower()
        for phrase in parsed.phrases:
            if phrase in title_l:
                score += 8.0
                matched_in.add("title")
                phrase_hit = True
            elif phrase in text_l:
                score += 4.0
                matched_in.add("text")
                phrase_hit = True
            else:
                phrase_ok = False
        if not matched and not phrase_hit:
            continue
        full = len(matched) == len(terms) and phrase_ok
        share = matched_weight / total_weight if terms else 1.0
        if not full and not phrase_hit and share < PARTIAL_MIN_SHARE:
            continue  # one common word out of several is not a match
        raw_scores[item.id] = score
        hits[item.id] = Hit(
            record=item,
            score=0.0,
            matched=matched + [p for p in parsed.phrases if p in title_l or p in text_l],
            matched_in=[f for f in ("title", "tags", "text") if f in matched_in],
            full=full,
        )

    if not hits:
        return []
    best_raw = max(raw_scores.values()) or 1.0
    now_w = {"fresh": 0.2 * (2 if parsed.recent else 1), "eng": 0.1 * (2 if parsed.popular else 1)}
    for item_id, hit in hits.items():
        item = hit.record
        fresh = 0.5 ** (_age_days(item, now) / FRESHNESS_HALF_LIFE_DAYS)
        score = (
            0.65 * (raw_scores[item_id] / best_raw)
            + now_w["fresh"] * fresh
            + now_w["eng"] * engagement.get(item_id, 0.0)
            + 0.05 * tier.get(item_id, 0.5)
        )
        if kind_for(item.source_type).value in parsed.preferred_kinds:
            score += 0.05
        hit.score = round(score + (1.0 if hit.full else 0.0), 4)  # all terms first, then some
    return sorted(hits.values(), key=lambda h: h.score, reverse=True)


_WORD = re.compile(r"[a-z0-9]+")


def highlight_terms(parsed: ParsedQuery) -> list[str]:
    """The words a UI may mark in titles and snippets."""
    words = list(parsed.terms)
    for phrase in parsed.phrases:
        words.extend(w for w in _WORD.findall(phrase) if w not in words)
    return words
