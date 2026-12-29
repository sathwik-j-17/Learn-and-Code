"""Dense and IDF-weighted sparse retrieval over versioned public items and passages."""

import hashlib
import re
from collections import Counter
from datetime import timedelta, timezone
from uuid import NAMESPACE_URL, uuid5

from qdrant_client import AsyncQdrantClient
from qdrant_client import models as m

from app.adapters.embeddings.gateway import GatewayEmbedder
from app.adapters.embeddings.local import LocalEmbedder
from app.application.embeddings import embedding_text, passages, revision
from app.core.settings import Settings
from app.domain.entities import RawItemRecord, utc_now
from app.domain.enums import kind_for
from app.domain.ports import Embedder
from app.domain.query import STOP_WORDS


def sparse(text: str, query: bool = False) -> m.SparseVector:
    tokens = re.findall(r"[\w]+(?:[.+-]\w+)*", text.casefold())
    if query:
        tokens = [t for t in tokens if t not in STOP_WORDS and len(t) > 1]
    counts = Counter(
        int.from_bytes(hashlib.blake2s(t.encode(), digest_size=4).digest(), "big") for t in tokens
    )
    norm = 1.2 * (0.25 + 0.75 * len(tokens) / 300)
    return m.SparseVector(
        indices=list(counts),
        values=[1.0 if query else n * 2.2 / (n + norm) for n in counts.values()],
    )


def match(key: str, value: str) -> m.FieldCondition:
    return m.FieldCondition(key=key, match=m.MatchValue(value=value))


class KnowledgeIndex:
    def __init__(
        self,
        cfg: Settings,
        client: AsyncQdrantClient | None = None,
        embedder: Embedder | None = None,
    ):
        self.cfg = cfg
        self.db = client or AsyncQdrantClient(
            url=cfg.qdrant_url, api_key=cfg.qdrant_api_key, timeout=15
        )
        self.embedder = embedder or (
            LocalEmbedder(cfg) if cfg.embedding_provider == "fastembed" else GatewayEmbedder(cfg)
        )
        self.items = cfg.qdrant_items_collection
        self.chunks = cfg.qdrant_chunks_collection
        self.tag = (
            f"{self.items}:{self.chunks}:{self.embedder.tag}:"
            f"{cfg.chunk_target_tokens}:{cfg.chunk_overlap_tokens}"
        )

    async def prepare(self) -> None:
        for name in (self.items, self.chunks):
            if not await self.db.collection_exists(name):
                await self.db.create_collection(
                    name,
                    vectors_config={
                        "dense": m.VectorParams(
                            size=self.cfg.embedding_dimensions, distance=m.Distance.COSINE
                        )
                    },
                    sparse_vectors_config={"sparse": m.SparseVectorParams(modifier=m.Modifier.IDF)},
                )
            info = await self.db.get_collection(name)
            params = info.config.params
            dense = params.vectors.get("dense") if isinstance(params.vectors, dict) else None
            if (
                not dense
                or dense.size != self.cfg.embedding_dimensions
                or dense.distance != m.Distance.COSINE
                or "sparse" not in (params.sparse_vectors or {})
            ):
                raise ValueError(f"Incompatible Qdrant collection {name}")
            for key in (
                "item_id",
                "revision",
                "tag",
                "kind",
                "source",
                "visibility",
                "origin",
                "topics",
                "published_at",
            ):
                if key not in info.payload_schema:
                    schema = (
                        m.PayloadSchemaType.DATETIME
                        if key == "published_at"
                        else m.PayloadSchemaType.KEYWORD
                    )
                    await self.db.create_payload_index(name, key, field_schema=schema, wait=True)

    def representations(self, raw: RawItemRecord) -> list[tuple[str, dict]]:
        parts = passages(raw, self.cfg.chunk_target_tokens, self.cfg.chunk_overlap_tokens)
        local = self.embedder if isinstance(self.embedder, LocalEmbedder) else None
        description = embedding_text(raw)
        rows = [(local.trim(description) if local else description, {})]
        for part in parts:
            fragments = (
                local.split(
                    raw.title, part, self.cfg.chunk_target_tokens, self.cfg.chunk_overlap_tokens
                )
                if local
                else [(f"{raw.title[:300]}\n{part.section}\n{part.text}", part)]
            )
            for text, p in fragments:
                rows.append(
                    (
                        text,
                        {
                            "section": p.section,
                            "start": p.start,
                            "end": p.end,
                            "chunk_index": len(rows) - 1,
                        },
                    )
                )
        return rows

    def point_id(self, item_id: str, rev: str, i: int) -> str:
        return str(uuid5(NAMESPACE_URL, f"{item_id}:{self.tag}:{rev}:{i}"))

    async def index(self, raw: RawItemRecord) -> int:
        if raw.origin == "web":
            raise ValueError("Temporary web results are excluded")
        rows = self.representations(raw)
        rev = revision(raw)
        date = raw.published_at or raw.collected_at
        base = {
            "item_id": raw.id,
            "revision": rev,
            "tag": self.tag,
            "kind": kind_for(raw.source_type).value,
            "source": raw.source_type.value,
            "topics": raw.tags,
            "embedding_model": self.embedder.model,
            "embedding_version": self.cfg.embedding_version,
            "visibility": "public",
            "origin": raw.origin,
            "published_at": (
                date if date.tzinfo else date.replace(tzinfo=timezone.utc)
            ).isoformat(),
        }
        for offset in range(0, len(rows), 32):
            batch = rows[offset : offset + 32]
            vectors = await self.embedder.embed_documents([text for text, _ in batch])
            points = []
            for i, ((text, meta), vector) in enumerate(zip(batch, vectors, strict=True), offset):
                point_id = self.point_id(raw.id, rev, i)
                points.append(
                    m.PointStruct(
                        id=point_id,
                        payload={**base, **meta},
                        vector={"dense": vector, "sparse": sparse(text)},
                    )
                )
            if not offset:
                await self.db.upsert(self.items, [points.pop(0)], wait=True)
            if points:
                await self.db.upsert(self.chunks, points, wait=True)
        return len(rows) - 1

    async def query(
        self,
        text: str,
        limit: int,
        *,
        kinds=(),
        sources=(),
        days=None,
        item: RawItemRecord | None = None,
    ) -> list[dict]:
        rules = [
            match("tag", self.tag),
            match("visibility", "public"),
            match("origin", "collected"),
        ]
        if item:
            rules.extend([match("item_id", item.id), match("revision", revision(item))])
        for key, values in (("kind", kinds), ("source", sources)):
            if values:
                rules.append(m.FieldCondition(key=key, match=m.MatchAny(any=list(values))))
        if days:
            rules.append(
                m.FieldCondition(
                    key="published_at", range=m.DatetimeRange(gte=utc_now() - timedelta(days=days))
                )
            )
        scope = m.Filter(must=rules)
        vector = await self.embedder.embed_query(text)
        branches = [
            m.Prefetch(
                query=vector,
                using="dense",
                filter=scope,
                limit=limit,
                score_threshold=self.cfg.semantic_min_similarity,
            )
        ]
        terms = sparse(text, query=True)
        if terms.indices:
            branches.append(m.Prefetch(query=terms, using="sparse", filter=scope, limit=limit))
        result = await self.db.query_points(
            self.chunks if item else self.items,
            prefetch=branches,
            query=m.FusionQuery(fusion=m.Fusion.RRF),
            query_filter=scope,
            limit=limit,
            with_payload=True,
        )
        return [p.payload for p in result.points if p.payload]

    async def evidence(self, raw: RawItemRecord, question: str, budget: int) -> str:
        body = raw.full_text or raw.extracted_content
        rows = await self.query(question, 5, item=raw)
        return "\n\n".join(
            body[r["start"] : r["end"]]
            for r in rows
            if r["item_id"] == raw.id
            and r["revision"] == revision(raw)
            and 0 <= r["start"] < r["end"] <= len(body)
        )[:budget]
